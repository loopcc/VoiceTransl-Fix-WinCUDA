"""把单条字幕文本里的极端重复压到自然长度。

Whisper 在持续发声段偶尔会把同一语气词或短句重复几十次（如同一语气词
连续 8 次、同一短词连续重复），翻译模型遇到这种输入还可能自己进入复读
（十几个字的短词被放大成上百个重复字）。这里按「同一短单元连续超过上限 → 压到上限」
处理单条文本内部的重复（连续重复上限 4，顿号/逗号/空格分隔的连续重复上限 3）；
跨条的连续同文合并仍由 fw_asr._clean_segments 负责。
"""
import re

MAX_REPEAT = 4
MAX_REPEAT_SEPARATED = 3
_SEP_SPLIT = re.compile(r'([、，,　\s]+)')
_UNIT_RUN = re.compile(r'(.{1,6}?)\1{2,}', re.DOTALL)


def collapse_repetitions(text, max_repeat=MAX_REPEAT, max_repeat_separated=MAX_REPEAT_SEPARATED):
    """压缩单条文本内的极端重复；正常句子原样返回。"""
    if not text:
        return text
    # 1) 分隔符（顿号/逗号/全角或半角空格）隔开的同一短词连续超过上限
    parts = _SEP_SPLIT.split(text)
    tokens = parts[0::2]
    seps = parts[1::2]
    out = []
    i = 0
    n = len(tokens)
    while i < n:
        j = i
        if tokens[i]:
            while (j + 1 < n and tokens[j + 1] == tokens[i]
                   and j < len(seps) and seps[j] == seps[i]):
                j += 1
        count = j - i + 1
        if count > max_repeat_separated:
            for k in range(max_repeat_separated):
                out.append(tokens[i])
                if k < max_repeat_separated - 1:
                    out.append(seps[i])
            if j < len(seps):
                out.append(seps[j])
        else:
            for k in range(i, j + 1):
                out.append(tokens[k])
                if k < len(seps):
                    out.append(seps[k])
        i = j + 1
    text = ''.join(out)
    # 2) 无分隔符的同一 1–6 字单元连续超过上限
    previous = None
    while previous != text:
        previous = text
        text = _UNIT_RUN.sub(
            lambda m: m.group(1) * min(len(m.group(0)) // len(m.group(1)), max_repeat),
            text,
        )
    return text
