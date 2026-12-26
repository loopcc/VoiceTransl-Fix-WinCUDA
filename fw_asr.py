"""VoiceTransl 的 faster-whisper（CTranslate2）听写 worker。

主程序把它当外部进程调用，与 crispasr.exe 并列：

    fw_asr --model <CT2 模型目录> --input <16k 单声道 wav> --output <srt>
           [--language ja|auto] [--max-chars 0] [--no-vad] [--beam-size 5]
           [--device auto] [--compute-type auto]

约定：
  * stdout 每行一条状态；进度行格式 ``FWASR_PROGRESS 37%``，主程序据此刷新进度条。
  * 输出的 SRT 为 UTF-8、无 BOM，时间戳与 crispasr 输出同格式，后续翻译流程不用改。
  * 退出码 0 表示成功；出错时错误信息写 stderr 并以非 0 退出。
"""

import argparse
import os
import sys
import time
import wave
from pathlib import Path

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
    parser.add_argument('--no-vad', action='store_true', help='关闭内置 Silero VAD 过滤')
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

    segments, info = model.transcribe(
        audio,
        language=lang_arg,
        task='transcribe',
        beam_size=max(1, args.beam_size),
        vad_filter=not args.no_vad,
        condition_on_previous_text=False,
        without_timestamps=False,
        no_speech_threshold=0.6,
        compression_ratio_threshold=2.4,
    )

    lines = []
    for seg in segments:
        text = (seg.text or '').strip()
        if not text:
            continue
        seg_start = max(0.0, float(seg.start))
        seg_end = max(seg_start + 0.01, float(seg.end))
        pieces = _split_text(text, max_chars)
        span = seg_end - seg_start
        for start_ratio, end_ratio, piece in pieces:
            lines.append((
                seg_start + span * start_ratio,
                max(seg_start + span * start_ratio + 0.05, seg_start + span * end_ratio),
                piece,
            ))
        if duration > 0:
            pct = min(99, int(seg_end / duration * 100))
            print(f'FWASR_PROGRESS {pct}%', flush=True)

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
