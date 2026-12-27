"""VoiceTransl 的 faster-whisper（CTranslate2）听写 worker。

主程序把它当外部进程调用，与 crispasr.exe 并列：

    fw_asr --model <CT2 模型目录> --input <16k 单声道 wav> --output <srt>
           [--language ja|auto] [--max-chars 0] [--beam-size 5]
           [--device auto] [--compute-type auto]

约定：
  * stdout 每行一条状态；进度行格式 ``FWASR_PROGRESS 37%``，主程序据此刷新进度条。
  * 输出的 SRT 为 UTF-8、无 BOM，时间戳与 crispasr 输出同格式，后续翻译流程不用改。
  * 退出码 0 表示成功；出错时错误信息写 stderr 并以非 0 退出。
"""

import argparse
import os
import re
import sys
import time
import wave
from pathlib import Path

from repetition_clean import collapse_repetitions

# 句末/句中断句标点（按优先级从高到低切）
_SENTENCE_ENDS = '。！？!?…'
_SOFT_BREAKS = '、，,；;：:'


def _app_root() -> Path:
    """返回 VoiceTransl.exe 所在目录（即 _internal 的上一级 / fw_asr 的上一级）。"""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent.parent
    return Path(__file__).resolve().parent


def _setup_dll_paths() -> None:
    """让 ctranslate2 能找到主程序自带的 cuBLAS/cuDART（在 crispasr/ 与 llama/ 下）。"""
    root = _app_root()
    candidates = [root / 'crispasr', root / 'llama']
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        candidates.append(Path(meipass))
    path_parts = [os.environ.get('PATH', '')]
    for directory in candidates:
        if not directory.is_dir():
            continue
        try:
            os.add_dll_directory(str(directory))
        except (AttributeError, OSError):
            pass
        path_parts.append(str(directory))
    os.environ['PATH'] = os.pathsep.join(p for p in path_parts if p)


def _read_wav_16k_mono(path: str):
    """读取 16k 单声道 16bit wav，返回 [-1, 1] 的 float32 numpy 数组。"""
    import numpy as np

    with wave.open(path, 'rb') as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2 or channels != 1 or rate != 16000:
        raise RuntimeError(
            f'输入音频必须是 16kHz 单声道 16bit wav（当前 {rate}Hz/{channels}ch/{width * 8}bit）'
        )
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    duration = len(samples) / float(rate)
    return samples, duration


def _format_ts(seconds: float) -> str:
    total_ms = int(round(max(0.0, seconds) * 1000))
    hours, rem = divmod(total_ms, 3600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f'{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}'


def _split_text(text: str, max_chars: int):
    """把过长的单句按标点切成若干段；返回 [(start_ratio, end_ratio, piece), ...]。"""
    text = text.strip()
    if not text:
        return []
    if max_chars <= 0 or len(text) <= max_chars:
        return [(0.0, 1.0, text)]

    pieces = []
    buf = ''
    for ch in text:
        buf += ch
        if ch in _SENTENCE_ENDS and len(buf) >= 2:
            pieces.append(buf)
            buf = ''
        elif ch in _SOFT_BREAKS and len(buf) >= max_chars // 2:
            pieces.append(buf)
            buf = ''
        elif len(buf) >= max_chars:
            # 没有标点可切时硬切
            cut = len(buf)
            for idx in range(len(buf) - 1, 0, -1):
                if buf[idx] in _SOFT_BREAKS + _SENTENCE_ENDS:
                    cut = idx + 1
                    break
            pieces.append(buf[:cut])
            buf = buf[cut:]
    if buf.strip():
        pieces.append(buf)

    pieces = [p.strip() for p in pieces if p.strip()]
    if len(pieces) <= 1:
        return [(0.0, 1.0, text)]

    total = sum(len(p) for p in pieces)
    out = []
    cursor = 0
    for piece in pieces:
        start_ratio = cursor / total
        cursor += len(piece)
        end_ratio = cursor / total
        out.append((start_ratio, end_ratio, piece))
    return out


def _default_max_chars(language: str) -> int:
    return 48 if language in ('ja', 'zh', 'ko', 'yue') else 96


# ---- 关闭 VAD 后的幻听/复读清理 -------------------------------------------------
# Whisper 没有 VAD 时会把整段静音/音乐按 30s 窗口解成固定套话（日语常见
# 「ご視聴ありがとうございました」等），或在只有持续发声的地方按 1s 一步复读
# 同一个语气词（「ん?」×11、「ん」×10 …）。这两类都在转写后按结构规则清掉。
_WINDOW_HALLUCINATION_MIN_DURATION = 25.0   # 接近 30s 窗口的整窗输出
_WINDOW_HALLUCINATION_MAX_CHARS = 25        # 整窗只有很短一句 → 静音幻听
_STOCK_PHRASE_MIN_DURATION = 10.0           # 套话至少占这么长才按幻听丢弃
_STOCK_HALLUCINATION_PHRASES = (
    'ご視聴ありがとうございました',
    '最後までご視聴ありがとうございました',
    'チャンネル登録よろしくお願いします',
    'チャンネル登録お願いします',
    'おやすみなさい',
)
_SHORT_LOOP_MAX_CHARS = 4                   # ≤4 字的连续重复至少 2 次就合并
_LONG_LOOP_MIN_REPEATS = 3                  # 更长的句子连续重复 ≥3 次才合并
_LOOP_MAX_GAP = 1.5                         # 连续重复之间允许的最大间隔（秒）
_SAMPLE_RATE = 16000
_RECOVERY_MAX_SPAN = 45.0                   # 单个幻听窗口单独重解码的长度上限（秒）
_RECOVERY_MAX_TOTAL = 600.0                 # 整片重解码总时长上限（秒），防止长音乐片翻倍耗时


def _normalize_for_compare(text: str) -> str:
    """去掉空白和标点，只留文字，用于比较“是否同一句”。"""
    return re.sub(r'[\s\W_]+', '', text or '', flags=re.UNICODE)


def _is_silence_hallucination(start: float, end: float, norm: str) -> bool:
    """整窗静音幻听：接近 30s 的窗口只吐出很短一句，或长时命中套话表。"""
    dur = end - start
    if not norm:
        return True
    if dur >= _WINDOW_HALLUCINATION_MIN_DURATION and len(norm) <= _WINDOW_HALLUCINATION_MAX_CHARS:
        return True
    if dur >= _STOCK_PHRASE_MIN_DURATION and any(p in norm for p in _STOCK_HALLUCINATION_PHRASES):
        return True
    return False


def _hallucination_spans(segments):
    """找出会被当静音幻听丢掉的原始时间段 [(start, end), ...]。"""
    spans = []
    for start, end, text in segments:
        norm = _normalize_for_compare(text)
        if _is_silence_hallucination(start, end, norm):
            spans.append((start, end))
    return spans


def _clean_segments(segments):
    """清理 faster-whisper（无 VAD）的整窗幻听与连续复读。

    segments: [(start, end, text), ...]（已 strip、非空）。
    返回 [(start, end, text), ...]。
      * 整窗静音幻听：时长 ≥25s 且文字很短（≤25 字），直接丢；
      * 套话幻听：时长 ≥10s 且命中常见 Whisper 日语套话，直接丢；
      * 连续复读：相邻同文（间隔 ≤1.5s），短语气词（≤4 字）2 次起合并为一条，
        更长句子 3 次起合并为一条；保留首条起点与末条终点，文字取首条。
    """
    kept = []
    for start, end, text in segments:
        norm = _normalize_for_compare(text)
        if _is_silence_hallucination(start, end, norm):
            continue
        # 单条内部的极端重复（「ああああ…」「おいっこいっこ…」）先压到自然长度，
        # 否则翻译模型可能被带进复读（实测「おいっこ×5」被翻成 191 个重复字）。
        text = collapse_repetitions(text)
        kept.append((start, end, text, _normalize_for_compare(text)))

    cleaned = []
    index = 0
    total = len(kept)
    while index < total:
        end_index = index
        while (end_index + 1 < total
               and kept[end_index + 1][3] == kept[index][3]
               and kept[end_index + 1][0] - kept[end_index][1] <= _LOOP_MAX_GAP):
            end_index += 1
        repeats = end_index - index + 1
        norm = kept[index][3]
        if repeats > 1 and (len(norm) <= _SHORT_LOOP_MAX_CHARS or repeats >= _LONG_LOOP_MIN_REPEATS):
            cleaned.append((kept[index][0], kept[end_index][1], kept[index][2]))
        else:
            cleaned.extend((s, e, t) for s, e, t, _ in kept[index:end_index + 1])
        index = end_index + 1
    return cleaned


def _recover_hallucinated_spans(model, audio, sample_rate, spans, transcribe_kwargs):
    """整窗幻听单独重解码：有些「静音」窗口其实末尾压着真台词，整片解码时被幻听占满，
    单独把该 30s 切片喂给模型往往能正常听出内容（实测有效）。
    重解码结果仍走 `_clean_segments()`，还是幻听的继续丢。"""
    recovered = []
    retried = 0.0
    for start, end in spans:
        span_len = end - start
        if span_len < 2.0 or span_len > _RECOVERY_MAX_SPAN:
            continue
        if retried + span_len > _RECOVERY_MAX_TOTAL:
            break
        first = max(0, int(round(start * sample_rate)))
        last = min(len(audio), int(round(end * sample_rate)))
        if last - first < sample_rate:
            continue
        retried += span_len
        try:
            sub_segments, _ = model.transcribe(audio[first:last], **transcribe_kwargs)
            sub = []
            for seg in sub_segments:
                text = (seg.text or '').strip()
                if not text:
                    continue
                seg_start = start + max(0.0, float(seg.start))
                seg_end = max(seg_start + 0.01, start + float(seg.end))
                sub.append((seg_start, seg_end, text))
        except Exception:  # noqa: BLE001 - 单段重解码失败不影响主结果
            continue
        sub = _clean_segments(sub)
        if sub:
            recovered.extend(sub)
    return recovered


def _ensure_av_stub() -> None:
    """worker 直接喂 numpy 波形，用不到 PyAV 解码；打包时排除了 av（省 ~77 MB）。

    faster_whisper 在 import 时会 `import av`（仅 decode_audio 函数内部使用），
    这里在 av 缺失时塞一个最小占位模块，保证 import 通过。"""
    try:
        import av  # noqa: F401
        return
    except Exception:
        pass
    import types

    stub = types.ModuleType('av')

    class AvError(Exception):
        pass

    stub.AvError = AvError
    stub.error = types.SimpleNamespace(InvalidDataError=AvError)
    sys.modules['av'] = stub


def _ensure_av_stub() -> None:
    """worker 直接喂 numpy 波形，用不到 PyAV 解码；打包时排除了 av（省 ~77 MB）。

    faster_whisper 在 import 时会 `import av`（仅 decode_audio 函数内部使用），
    这里在 av 缺失时塞一个最小占位模块，保证 import 通过。"""
    try:
        import av  # noqa: F401
        return
    except Exception:
        pass
    import types

    stub = types.ModuleType('av')

    class AvError(Exception):
        pass

    stub.AvError = AvError
    stub.error = types.SimpleNamespace(InvalidDataError=AvError)
    sys.modules['av'] = stub


def _load_model(model_dir: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel

    attempts = []
    if device in ('auto', 'cuda'):
        if compute_type in ('auto', 'float16'):
            attempts.append(('cuda', 'float16'))
        if compute_type in ('auto', 'int8_float16'):
            attempts.append(('cuda', 'int8_float16'))
        attempts.append(('cuda', 'int8'))
    if device in ('auto', 'cpu'):
        attempts.append(('cpu', 'int8' if compute_type == 'auto' else compute_type))
    if not attempts:
        attempts.append((device, compute_type))

    last_error = None
    for dev, ctype in attempts:
        try:
            model = WhisperModel(model_dir, device=dev, compute_type=ctype, local_files_only=True)
            print(f'fw_asr: model loaded device={dev} compute_type={ctype}', flush=True)
            return model, dev, ctype
        except Exception as exc:  # noqa: BLE001 - 逐级回退，最后统一抛错
            last_error = exc
            print(f'fw_asr: load failed on {dev}/{ctype}: {exc}', flush=True)
    raise RuntimeError(f'无法加载 faster-whisper 模型 {model_dir}: {last_error}')


def _build_parser():
    parser = argparse.ArgumentParser(description='VoiceTransl faster-whisper worker')
    parser.add_argument('--model', required=True, help='CTranslate2 模型目录（含 model.bin）')
    parser.add_argument('--input', required=True, help='16k 单声道 wav')
    parser.add_argument('--output', required=True, help='输出 SRT 路径')
    parser.add_argument('--language', default='auto', help='语言代码（ja/zh/en/auto…）')
    parser.add_argument('--max-chars', type=int, default=0, help='单条字幕最大字数，0=自动')
    parser.add_argument('--beam-size', type=int, default=5, help='beam size')
    parser.add_argument('--device', default='auto', help='auto/cuda/cpu')
    parser.add_argument('--compute-type', default='auto', help='auto/float16/int8_float16/int8')
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    _setup_dll_paths()

    _ensure_av_stub()
    _ensure_av_stub()
    model_dir = Path(args.model)
    if not (model_dir / 'model.bin').is_file():
        print(f'fw_asr: 模型目录缺少 model.bin: {model_dir}', file=sys.stderr, flush=True)
        return 2

    audio, duration = _read_wav_16k_mono(args.input)
    language = (args.language or 'auto').strip().lower()
    lang_arg = None if language in ('auto', '') else language
    max_chars = args.max_chars if args.max_chars and args.max_chars > 0 else _default_max_chars(language)

    started = time.time()
    model, device, compute_type = _load_model(args.model, args.device, args.compute_type)

    transcribe_kwargs = dict(
        language=lang_arg,
        task='transcribe',
        beam_size=max(1, args.beam_size),
        # 默认关闭 Silero VAD：它会把持续气声/低语/带 BGM 的人声当非语音切掉，并把连续发声
        # 并成几分钟的大 chunk，整块只剩一句字幕（实测同一 5 分钟片段 5 条 vs 25 条）。
        # 不做开关，直接关掉。
        vad_filter=False,
        condition_on_previous_text=False,
        without_timestamps=False,
        no_speech_threshold=0.6,
        compression_ratio_threshold=2.4,
    )

    segments, info = model.transcribe(
        audio,
        **transcribe_kwargs,
    )

    raw_segments = []
    for seg in segments:
        text = (seg.text or '').strip()
        if not text:
            continue
        seg_start = max(0.0, float(seg.start))
        seg_end = max(seg_start + 0.01, float(seg.end))
        raw_segments.append((seg_start, seg_end, text))
        if duration > 0:
            pct = min(99, int(seg_end / duration * 100))
            print(f'FWASR_PROGRESS {pct}%', flush=True)

    dropped_spans = _hallucination_spans(raw_segments)
    cleaned = _clean_segments(raw_segments)
    recovered = _recover_hallucinated_spans(
        model, audio, _SAMPLE_RATE, dropped_spans, transcribe_kwargs,
    )
    if recovered:
        cleaned = sorted(cleaned + recovered, key=lambda item: item[0])
    if dropped_spans:
        print(
            f'fw_asr: cleaned hallucination_spans={len(dropped_spans)} recovered={len(recovered)}',
            flush=True,
        )

    lines = []
    for seg_start, seg_end, text in cleaned:
        span = seg_end - seg_start
        for start_ratio, end_ratio, piece in _split_text(text, max_chars):
            lines.append((
                seg_start + span * start_ratio,
                max(seg_start + span * start_ratio + 0.05, seg_start + span * end_ratio),
                piece,
            ))

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8', newline='\n') as handle:
        for index, (start, end, text) in enumerate(lines, start=1):
            handle.write(f'{index}\n{_format_ts(start)} --> {_format_ts(end)}\n{text}\n\n')

    elapsed = time.time() - started
    speed = f'{duration / elapsed:.1f}x' if elapsed > 0 and duration > 0 else '?'
    print(
        f'fw_asr: done segments={len(lines)} audio={duration:.1f}s '
        f'elapsed={elapsed:.1f}s speed={speed} device={device} compute_type={compute_type}',
        flush=True,
    )
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - 统一转成非 0 退出码和一行错误
        print(f'fw_asr: ERROR {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
        sys.exit(1)
