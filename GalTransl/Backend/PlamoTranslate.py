"""PLaMo 3 Translate 本地翻译后端。

PLaMo 3 Translate（pfnet/plamo-3-translate-8b，llama.cpp arch=plamo3）是**翻译专用**
模型而不是对话/指令模型：输入里的指令会被当作待翻译文本本身。官方要求使用 PFML3
模板逐条翻译（参考模型卡与 CrispASR 的 crispasr_plamo_translate.h）：

    <|plamo:tag|>dataset<|plamo:msg|>translation
    [<|plamo:tag|>context<|plamo:msg|>...]
    [<|plamo:tag|>input[<|plamo:key|>lang<|plamo:val|>ja]<|plamo:msg|>前文原文
     <|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>zh-hans<|plamo:msg|>前文译文]*
    (<|plamo:tag|>glossary(<|plamo:index|>源<|plamo:item|>译)+)?
    <|plamo:tag|>input[...]<|plamo:msg|>当前原文
    <|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>{target}<|plamo:msg|>

模型以 <|plamo:tag|> / <|plamo:bos|> 结束生成。这里直接走 llama-server 的
``/v1/completions``（OpenAI 兼容），不依赖 GGUF 里的 jinja chat 模板参数，也不给模型
灌 JSONL 指令。多句按批次并发请求，失败单句回退 ``(Failed)原文``。
"""

from __future__ import annotations

import asyncio
import random
from typing import List, Optional

from GalTransl import LOGGER
from GalTransl.Backend.BaseTranslate import BaseTranslate
from GalTransl.CSentense import CTransList


_PLAMO_LANG_CODES = {
    'Simplified_Chinese': 'zh-hans',
    'Traditional_Chinese': 'zh-hant',
    'English': 'en',
    'Japanese': 'ja',
    'Korean': 'ko',
    'Russian': 'ru',
    'French': 'fr',
}

_PLAMO_STOP = ['<|plamo:tag|>', '<|plamo:bos|>']


def plamo_lang_code(language: str) -> str:
    """把 GalTransl/BaseTranslate 的语言名或界面代号转成 PFML3 语言代码。"""
    text = str(language or '').strip()
    if text in _PLAMO_LANG_CODES:
        return _PLAMO_LANG_CODES[text]
    code = text.lower().replace('_', '-')
    mapping = {
        'zh': 'zh-hans', 'zh-cn': 'zh-hans', 'zh-hans': 'zh-hans', 'cmn': 'zh-hans',
        'zh-tw': 'zh-hant', 'zh-hant': 'zh-hant', 'zh-hk': 'zh-hant',
        'ja': 'ja', 'jp': 'ja', 'ja-easy': 'ja-easy',
        'en': 'en', 'ko': 'ko', 'ru': 'ru', 'fr': 'fr',
    }
    if code in mapping:
        return mapping[code]
    if text in ('zh-cn', 'zh-tw', 'en', 'ja', 'ko', 'ru', 'fr'):
        return mapping[text]
    return code.split('-')[0] if code else ''


def escape_plamo_text(text: str) -> str:
    """转义 PFML3 保留的控制前缀 <|plamo:，避免原文注入控制 token。"""
    value = str(text or '')
    if '<|plamo:' not in value:
        return value
    return value.replace('<|plamo:', '<| plamo:')


def build_pfml3_prompt(
    text: str,
    source_lang: str = 'ja',
    target_lang: str = 'zh-hans',
    context: str = '',
    history: Optional[List[tuple]] = None,
    glossary: Optional[List[tuple]] = None,
    form: str = '',
) -> str:
    """按 PFML3 格式构造单条翻译 prompt（不含 BOS，由 llama-server 自动添加）。"""
    src = plamo_lang_code(source_lang)
    tgt = plamo_lang_code(target_lang)
    input_tag = '<|plamo:tag|>input'
    if src:
        input_tag += f'<|plamo:key|>lang<|plamo:val|>{src}'
    output_tag = f'<|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>{tgt}'
    prompt = '<|plamo:tag|>dataset<|plamo:msg|>translation'
    if context:
        prompt += '<|plamo:tag|>context<|plamo:msg|>' + escape_plamo_text(context)
    for src_text, dst_text in (history or []):
        if not src_text or not dst_text:
            continue
        prompt += input_tag + '<|plamo:msg|>' + escape_plamo_text(src_text)
        prompt += output_tag + '<|plamo:msg|>' + escape_plamo_text(dst_text)
    if glossary:
        prompt += '<|plamo:tag|>glossary'
        for source_term, target_term in glossary:
            if not source_term or not target_term:
                continue
            prompt += '<|plamo:index|>' + escape_plamo_text(source_term)
            prompt += '<|plamo:item|>' + escape_plamo_text(target_term)
    prompt += input_tag + '<|plamo:msg|>' + escape_plamo_text(text)
    prompt += output_tag
    if form:
        prompt += f'<|plamo:key|>form<|plamo:val|>{form}'
    prompt += '<|plamo:msg|>'
    return prompt


class CPlamoTranslate(BaseTranslate):
    """走本地 llama-server 的 PLaMo 3 Translate 后端（engine: plamo-v1.0）。"""

    def __init__(self, config, eng_type, proxy_pool=None, token_pool=None):
        super().__init__(config=config, eng_type=eng_type, proxy_pool=proxy_pool, token_pool=token_pool)
        self.init_chatbot(eng_type=eng_type, config=config)
        self.plamo_target = plamo_lang_code(self.target_lang)
        self.plamo_source = plamo_lang_code(self.source_lang)
        self.request_concurrency = 1
        try:
            value = int(config.getKey('plamoConcurrency', 0) or 0)
            if value > 0:
                self.request_concurrency = value
        except Exception:
            pass
        self._semaphore = asyncio.Semaphore(max(1, self.request_concurrency))

    def _clean_translation(self, text: str, source_text: str) -> str:
        value = str(text or '').strip('\r\n')
        # 去掉模型偶尔回显的 PFML3 结束标记 / 启发式空白
        for marker in _PLAMO_STOP:
            if marker in value:
                value = value.split(marker)[0]
        value = value.strip()
        # 还原 GalTransl 在输入前保留的换行转义
        if '\\n' in value and '\n' not in value and '\n' not in source_text:
            value = value.replace('\\n', '\n')
        if hasattr(self, 'opencc') and self.opencc is not None:
            value = self.opencc.convert(value)
        return value

    async def _translate_one(self, text: str, history=None) -> str:
        prompt = build_pfml3_prompt(
            text,
            source_lang=self.plamo_source or 'ja',
            target_lang=self.plamo_target or 'zh-hans',
            history=history,
        )
        client, token = random.choices(self.client_list, k=1)[0]
        async with self._semaphore:
            response = await client.completions.create(
                model=token.model_name,
                prompt=prompt,
                max_tokens=max(64, len(text) * 4 + 32),
                temperature=0,
                top_p=1,
                stream=False,
                stop=list(_PLAMO_STOP),
                extra_body={'add_special_tokens': True},
                timeout=self.api_timeout,
            )
        try:
            result = response.choices[0].text or ''
        except Exception as exc:  # noqa: BLE001
            raise ValueError('PLaMo 响应为空') from exc
        return self._clean_translation(result, text)

    async def translate(self, trans_list: CTransList, gptdict="", proofread=False, filename=""):
        self._check_stop_requested()
        result_list = []
        # 前文（上一句已译）作为 PFML3 历史对，保持上下文一致
        context_items = self._collect_restore_context_items(
            trans_list, min(int(getattr(self, 'contextNum', 2) or 0), 4)
        )
        history = [(item.post_jp, item.pre_zh) for item in context_items if item.pre_zh]
        idx_tip = self._build_idx_tip(trans_list)

        async def translate_at(index: int, trans):
            text = trans.post_jp
            if not text or not text.strip():
                trans.pre_zh = ''
                trans.post_zh = ''
                trans.trans_by = self.eng_type
                return trans
            last_error = ''
            for attempt in range(3):
                self._check_stop_requested()
                try:
                    # 历史：前面已完成的句子 + 外部上下文（最多保留 4 组）
                    local_history = list(history)
                    if local_history:
                        local_history = local_history[-4:]
                    translated = await self._translate_one(text, local_history)
                    if not translated.strip():
                        raise ValueError('空译文')
                    trans.pre_zh = translated
                    trans.post_zh = translated
                    trans.trans_by = self.eng_type
                    return trans
                except Exception as exc:  # noqa: BLE001
                    last_error = str(exc)
                    LOGGER.warning(
                        f'[plamo][{filename}:{idx_tip}] 第 {trans.index} 句第 {attempt + 1} 次失败：{last_error}'
                    )
                    if self._is_stop_requested(self.pj_config):
                        from GalTransl.Service import JobCancelledError
                        raise JobCancelledError()
                    await asyncio.sleep(min(2 ** attempt, 4))
            trans.pre_zh = f'(Failed){text}'
            trans.post_zh = trans.pre_zh
            trans.trans_by = f'{self.eng_type}(Failed)'
            trans.problem = self._merge_problem_message(trans.problem, '翻译失败', append=True)
            return trans

        # 顺序执行（llama-server 默认单槽；可配合 plamoConcurrency 调整并发）
        for index, trans in enumerate(trans_list):
            result_list.append(await translate_at(index, trans))
            if trans.pre_zh and not trans.pre_zh.startswith('(Failed)'):
                history.append((trans.post_jp, trans.pre_zh))
                history = history[-4:]
        return len(result_list), result_list

    async def batch_translate(
        self,
        filename,
        cache_file_path,
        trans_list: CTransList,
        num_pre_request: int,
        retry_failed: bool = False,
        gpt_dic=None,
        proofread: bool = False,
        retran_key: str = "",
        translist_hit: CTransList = [],
        translist_unhit: CTransList = [],
    ) -> CTransList:
        return await self._batch_translate_common(
            filename=filename,
            cache_file_path=cache_file_path,
            translist_unhit=translist_unhit,
            num_pre_request=num_pre_request,
            gpt_dic=gpt_dic,
            proofread=proofread,
            failed_markers=('(Failed)', '(翻译失败)'),
            ensure_last_translations=False,
        )

    def reset_conversation(self, filename=""):
        return None
