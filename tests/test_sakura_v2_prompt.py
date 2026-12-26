"""Sakura v2.0（Qwen3 v2.x）请求格式适配测试。

v2.0beta1 官方 README：删除了 system prompt；前文翻译必须是
user(前文原文) + assistant(前文译文) 成对消息。沿用 v1.5 的
"(上轮翻译请求)" 占位历史会让模型复读上一批译文。
"""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from GalTransl.Backend.SakuraTranslate import (
    CSakuraTranslate,
    build_sakura_messages,
    format_sakura_input_line,
    is_sakura_v2_model,
)
from GalTransl.CSentense import CSentense


class _IdentityOpenCC:
    def convert(self, text):
        return text


def _make_sentence(jp, zh='', speaker=''):
    sent = CSentense(jp, speaker=speaker)
    sent.pre_zh = zh
    sent.post_zh = zh
    return sent


def _make_translator(model_name, eng_type='sakura-v1.0'):
    translator = object.__new__(CSakuraTranslate)
    translator.model_name = model_name
    translator.eng_type = eng_type
    translator.system_prompt = 'SYS_PROMPT'
    translator.trans_prompt = '根据以下术语表（可以为空）：\n[Glossary]\n将下面的日文文本根据对应关系和备注翻译成中文：[Input]'
    translator.contextNum = 2
    translator.last_translations = {}
    translator._current_temp_type = None
    translator.temperature = 0.1
    translator.top_p = 0.8
    translator.frequency_penalty = 0.1
    translator.stream = False
    translator.opencc = _IdentityOpenCC()
    translator.pj_config = SimpleNamespace(stop_event=None, non_interactive=True)
    return translator


class SakuraV2PromptTests(unittest.TestCase):
    def test_v2_model_detection(self):
        for name in (
            'sakura-14b-qwen3-v2.0beta1-q6k.gguf',
            r'E:\Program\VoiceTransl\_internal\llama\sakura-14b-qwen3-v2.0beta1-q6k.gguf',
            'sakura-14b-qwen3-v2.0-iq4xs.gguf',
            'sakura-14b-qwen3-v2-q4km.gguf',
        ):
            with self.subTest(name=name):
                self.assertTrue(is_sakura_v2_model(name))
        for name in (
            'sakura-14b-qwen3-v1.5-q6k.gguf',
            'galtransl-v4-4b.gguf',
            'Hy-MT3-7B-Q4_K_M.gguf',
            'qwen3-v2.0.gguf',
            '',
            None,
        ):
            with self.subTest(name=name):
                self.assertFalse(is_sakura_v2_model(name))

    def test_v2_messages_drop_system_and_pair_history(self):
        messages = build_sakura_messages(
            'sakura-14b-qwen3-v2.0beta1-q6k.gguf',
            'SYS_PROMPT',
            'PROMPT',
            last_translation='上一批译文',
            history_src='前文原文一\n前文原文二',
            history_zh='前文译文一\n前文译文二',
            legacy_history=True,
        )
        self.assertEqual(
            messages,
            [
                {'role': 'user', 'content': '前文原文一\n前文原文二'},
                {'role': 'assistant', 'content': '前文译文一\n前文译文二'},
                {'role': 'user', 'content': 'PROMPT'},
            ],
        )

    def test_v2_first_batch_has_only_user_prompt(self):
        self.assertEqual(
            build_sakura_messages(
                'sakura-14b-qwen3-v2.0beta1-q6k.gguf',
                'SYS_PROMPT',
                'PROMPT',
                last_translation='',
                history_src='',
                history_zh='',
            ),
            [{'role': 'user', 'content': 'PROMPT'}],
        )

    def test_v1_messages_keep_legacy_format(self):
        messages = build_sakura_messages(
            'sakura-14b-qwen3-v1.5-q6k.gguf',
            'SYS_PROMPT',
            'PROMPT',
            last_translation='上一批译文',
            legacy_history=True,
        )
        self.assertEqual(
            messages,
            [
                {'role': 'system', 'content': 'SYS_PROMPT'},
                {'role': 'user', 'content': '(上轮翻译请求)'},
                {'role': 'assistant', 'content': '上一批译文'},
                {'role': 'user', 'content': 'PROMPT'},
            ],
        )
        # galtransl-v3 不使用多轮历史
        messages = build_sakura_messages(
            'galtransl-v4-4b.gguf', 'SYS_PROMPT', 'PROMPT',
            last_translation='历史翻译：x', legacy_history=False,
        )
        self.assertEqual(
            messages,
            [
                {'role': 'system', 'content': 'SYS_PROMPT'},
                {'role': 'user', 'content': 'PROMPT'},
            ],
        )

    def test_input_line_format_keeps_speaker_and_newline_escape(self):
        plain = _make_sentence('一行目\n二行目')
        self.assertEqual(format_sakura_input_line(plain), '一行目\\n二行目')
        speaker = _make_sentence('おはよう', speaker='美咲')
        self.assertEqual(
            format_sakura_input_line(speaker), '美咲「おはよう」',
        )

    def _run_translate(self, translator, trans_list):
        captured = []

        async def fake_ask_chatbot(messages=None, **kwargs):
            captured.append(messages)
            return '\n'.join(f'译文{i + 1}' for i in range(len(captured_inputs))), SimpleNamespace(model_name=translator.model_name)

        captured_inputs = trans_list
        translator.ask_chatbot = fake_ask_chatbot
        with patch.object(translator, '_record_runtime_success', lambda *a, **k: None):
            result = asyncio.run(translator.translate(trans_list, gptdict='', filename='test.json'))
        return captured, result

    def test_v2_translate_sends_paired_history_without_system(self):
        translator = _make_translator('sakura-14b-qwen3-v2.0beta1-q6k.gguf')
        prev1 = _make_sentence('前文一', '旧译文一')
        prev2 = _make_sentence('前文二', '旧译文二', speaker='美咲')
        batch = [_make_sentence('新しい一文'), _make_sentence('新しい二文')]
        prev2.prev_tran = prev1
        batch[0].prev_tran = prev2
        translator.last_translations['test.json'] = '旧译文一\n美咲「旧译文二」'

        captured, (num, results) = self._run_translate(translator, batch)

        self.assertEqual(num, 2)
        self.assertEqual(len(captured), 1)
        messages = captured[0]
        self.assertNotIn('system', [m['role'] for m in messages])
        self.assertEqual(
            messages,
            [
                {'role': 'user', 'content': '前文一\n美咲「前文二」'},
                {'role': 'assistant', 'content': '旧译文一\n美咲「旧译文二」'},
                {
                    'role': 'user',
                    'content': (
                        '根据以下术语表（可以为空）：\n\n'
                        '将下面的日文文本根据对应关系和备注翻译成中文：新しい一文\n新しい二文'
                    ),
                },
            ],
        )
        self.assertEqual([r.pre_zh for r in results], ['译文1', '译文2'])

    def test_v2_first_batch_has_no_history_messages(self):
        translator = _make_translator('sakura-14b-qwen3-v2.0beta1-q6k.gguf')
        batch = [_make_sentence('最初の一文')]
        captured, _ = self._run_translate(translator, batch)
        messages = captured[0]
        self.assertEqual([m['role'] for m in messages], ['user'])
        self.assertTrue(messages[0]['content'].endswith('最初の一文'))

    def test_v1_translate_keeps_system_and_legacy_history(self):
        translator = _make_translator('sakura-14b-qwen3-v1.5-q6k.gguf')
        prev1 = _make_sentence('前文一', '旧译文一')
        batch = [_make_sentence('新しい一文')]
        batch[0].prev_tran = prev1
        translator.last_translations['test.json'] = '旧译文一'

        captured, _ = self._run_translate(translator, batch)
        messages = captured[0]
        self.assertEqual(
            [(m['role'], m['content']) for m in messages[:3]],
            [
                ('system', 'SYS_PROMPT'),
                ('user', '(上轮翻译请求)'),
                ('assistant', '旧译文一'),
            ],
        )
        self.assertEqual(messages[3]['role'], 'user')


if __name__ == '__main__':
    unittest.main()
