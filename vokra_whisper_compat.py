"""Vokra GGUF Whisper 兼容层：把 Vokra 布局的 Whisper 模型转成 CrispASR whisper 后端可读的旧 GGML。

背景
----
CrispASR 的 whisper 后端（whisper.cpp 分支）只认 whisper.cpp 的旧 ``ggml`` 二进制格式
（magic ``0x67676d6c``），读取顺序是：hparams → mel 滤波器 → 词表 → 命名张量。
它不认 HF/GGUF 张量名，也不能读 Vokra 打包的 GGUF。

``vokra/kotoba-whisper-v2.2`` 提供的 ``kotoba-whisper-v2.2.gguf`` 是 Vokra 自己的格式：
* 只有 ``vokra.model.arch = kotoba-whisper`` 与 ``vokra.whisper.*`` 元数据，没有
  ``general.architecture``，也没有内嵌词表；
* 张量用 HuggingFace/OpenAI Whisper 的原始命名（``model.encoder.layers.N.self_attn.q_proj``
  等），全部是 F32，维度按「行优先」保存（与 whisper.cpp 期望的 ggml 维度顺序相反）；
* 张量集合与 whisper-large-v3 完全相同（539 个：编码器 487 + 解码器顶层 4 + 2 层 × 24）。

转换是无损的布局翻译：
* 按 whisper.cpp ``convert-h5-to-ggml.py`` 的规则改张量名；
* 2D/3D 权重 F32→F16，1D 张量、两个 conv bias 和 positional_embedding 保持 F32；
* 维度列表反过来写（ggml dim0 是最快变化维）；
* mel 滤波器用 librosa 默认的 Slaney mel（128×201，sr=16000, n_fft=400）重新算一份；
* 词表用 Whisper large-v3 的 51866 个 token（含 GPT-2 字节级编码解码），从本机
  faster-whisper 目录读取，缺失时从 hf-mirror/HF 下载 ``vocabulary.json`` 并缓存。

仅当文件带 ``vokra.model.arch`` 且架构为 Whisper 类（kotoba-whisper / whisper）时转换，
其他文件原样返回。转换结果缓存在 ``project/cache/crispasr_models/<stem>.whispercpp.gguf``。
"""

from __future__ import annotations

import json
import math
import os
import struct
import urllib.request
from pathlib import Path

GGUF_MAGIC = b'GGUF'
GGML_MAGIC = 0x67676D6C
N_VOCAB = 51866

_F32, _F16 = 0, 1

_F32_NAMES = {
    'encoder.positional_embedding', 'decoder.positional_embedding',
    'encoder.conv1.bias', 'encoder.conv2.bias',
}

_CONV_MAP = {
    'self_attn.k_proj': 'attn.key',
    'self_attn.q_proj': 'attn.query',
    'self_attn.v_proj': 'attn.value',
    'self_attn.out_proj': 'attn.out',
    'self_attn_layer_norm': 'attn_ln',
    'encoder_attn.q_proj': 'cross_attn.query',
    'encoder_attn.v_proj': 'cross_attn.value',
    'encoder_attn.out_proj': 'cross_attn.out',
    'encoder_attn_layer_norm': 'cross_attn_ln',
    'fc1': 'mlp.0',
    'fc2': 'mlp.2',
    'final_layer_norm': 'mlp_ln',
    'encoder.conv1.weight': 'encoder.conv1.weight',
    'encoder.conv1.bias': 'encoder.conv1.bias',
    'encoder.conv2.weight': 'encoder.conv2.weight',
    'encoder.conv2.bias': 'encoder.conv2.bias',
    'encoder.layer_norm.bias': 'encoder.ln_post.bias',
    'encoder.layer_norm.weight': 'encoder.ln_post.weight',
    'encoder.embed_positions.weight': 'encoder.positional_embedding',
    'decoder.layer_norm.bias': 'decoder.ln.bias',
    'decoder.layer_norm.weight': 'decoder.ln.weight',
    'decoder.embed_positions.weight': 'decoder.positional_embedding',
    'decoder.embed_tokens.weight': 'decoder.token_embedding.weight',
}

_VOCAB_URLS = (
    'https://hf-mirror.com/Systran/faster-whisper-large-v3/resolve/main/vocabulary.json',
    'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/main/vocabulary.json',
)


def _decode_token(token: str, byte_decoder: dict) -> bytes:
    out = bytearray()
    for ch in token:
        code = byte_decoder.get(ch)
        if code is None:
            out.extend(ch.encode('utf-8'))
        else:
            out.append(code)
    return bytes(out)


def _bytes_to_unicode() -> dict:
    bs = (
        list(range(ord('!'), ord('~') + 1))
        + list(range(ord('¡'), ord('¬') + 1))
        + list(range(ord('®'), ord('ÿ') + 1))
    )
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return dict(zip(bs, [chr(c) for c in cs]))


def _hz_to_mel_slaney(freq: float) -> float:
    f_sp = 200.0 / 3.0
    if freq < 1000.0:
        return freq / f_sp
    min_log_mel = 1000.0 / f_sp
    return min_log_mel + math.log(freq / 1000.0) / (math.log(6.4) / 27.0)


def _mel_to_hz_slaney(mel: float) -> float:
    f_sp = 200.0 / 3.0
    min_log_mel = 1000.0 / f_sp
    if mel < min_log_mel:
        return mel * f_sp
    return 1000.0 * math.exp((mel - min_log_mel) * (math.log(6.4) / 27.0))


def _mel_filterbank(n_mels: int = 128, n_fft: int = 400, sr: int = 16000):
    """librosa.filters.mel(sr=16000, n_fft=400, n_mels=n_mels) 的纯 Python 实现（Slaney）。"""
    import numpy as np

    n_freqs = 1 + n_fft // 2
    fftfreqs = np.linspace(0.0, sr / 2.0, n_freqs)
    mel_min = _hz_to_mel_slaney(0.0)
    mel_max = _hz_to_mel_slaney(sr / 2.0)
    mels = np.linspace(mel_min, mel_max, n_mels + 2)
    mel_f = np.array([_mel_to_hz_slaney(float(m)) for m in mels], dtype=np.float64)
    fdiff = np.diff(mel_f)
    ramps = np.subtract.outer(mel_f, fftfreqs)
    lower = -ramps[:n_mels] / fdiff[:n_mels, None]
    upper = ramps[2:n_mels + 2] / fdiff[1:n_mels + 1, None]
    weights = np.maximum(0.0, np.minimum(lower, upper))
    enorm = 2.0 / (mel_f[2:n_mels + 2] - mel_f[:n_mels])
    weights *= enorm[:, None]
    return weights.astype(np.float32)


def _read_gguf_header(path: Path):
    with open(path, 'rb') as fh:
        data = fh.read(4 * 1024 * 1024)
    if data[:4] != GGUF_MAGIC:
        raise ValueError('not a GGUF file')
    off = 4

    def u32():
        nonlocal off
        v, = struct.unpack_from('<I', data, off)
        off += 4
        return v

    def u64():
        nonlocal off
        v, = struct.unpack_from('<Q', data, off)
        off += 8
        return v

    def rstr():
        nonlocal off
        n = u64()
        s = data[off:off + n].decode('utf-8', errors='replace')
        off += n
        return s

    def skip_value(vtype):
        nonlocal off
        if vtype == 8:
            rstr()
            return
        if vtype == 9:
            elem_type = u32()
            count = u64()
            if elem_type == 8:
                for _ in range(count):
                    rstr()
            else:
                sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
                off += sizes[elem_type] * count
            return
        sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
        off += sizes[vtype]

    version = u32()
    n_tensors = u64()
    n_kv = u64()
    meta = {}
    for _ in range(n_kv):
        key = rstr()
        vtype = u32()
        if vtype == 0:
            val, = struct.unpack_from('<B', data, off); off += 1
        elif vtype == 1:
            val, = struct.unpack_from('<b', data, off); off += 1
        elif vtype == 2:
            val, = struct.unpack_from('<H', data, off); off += 2
        elif vtype == 3:
            val, = struct.unpack_from('<h', data, off); off += 2
        elif vtype == 4:
            val, = struct.unpack_from('<I', data, off); off += 4
        elif vtype == 5:
            val, = struct.unpack_from('<i', data, off); off += 4
        elif vtype == 6:
            val, = struct.unpack_from('<f', data, off); off += 4
        elif vtype == 7:
            val, = struct.unpack_from('<?', data, off); off += 1
        elif vtype == 8:
            val = rstr()
        elif vtype == 10:
            val, = struct.unpack_from('<q', data, off); off += 8
        elif vtype == 11:
            val, = struct.unpack_from('<Q', data, off); off += 8
        elif vtype == 12:
            val, = struct.unpack_from('<d', data, off); off += 8
        else:
            skip_value(vtype)
            continue
        meta[key] = val
    tensors = []
    for _ in range(n_tensors):
        name = rstr()
        nd = u32()
        dims = tuple(u64() for _ in range(nd))
        ttype = u32()
        offset = u64()
        tensors.append({'name': name, 'dims': dims, 'type': ttype, 'off': offset})
    alignment = int(meta.get('general.alignment', 32) or 32)
    data_start = (off + alignment - 1) // alignment * alignment
    return version, meta, tensors, data_start, alignment


def map_tensor_name(name: str):
    """HF/Vokra whisper 张量名 → whisper.cpp 旧 GGML 名；跳过输出投影（与词嵌入共享）。"""
    if name == 'proj_out.weight':
        return None
    bare = name[len('model.'):] if name.startswith('model.') else name
    if bare in _CONV_MAP:
        return _CONV_MAP[bare]
    parts = bare.split('.')
    if len(parts) >= 5 and parts[1] == 'layers' and parts[0] in ('encoder', 'decoder'):
        system, index = parts[0], parts[2]
        rest = '.'.join(parts[3:-1])
        suffix = parts[-1]
        if rest == 'encoder_attn.k_proj' and system == 'decoder':
            mapped = 'cross_attn.key'
        elif rest in _CONV_MAP:
            mapped = _CONV_MAP[rest]
        else:
            raise KeyError(f'unmapped whisper tensor: {name}')
        return f'{system}.blocks.{index}.{mapped}.{suffix}'
    raise KeyError(f'unmapped whisper tensor: {name}')


def _find_vocab(model_path: Path, cache_dir: Path):
    candidates = [
        model_path.with_name(model_path.name + '.vocab.json'),
        model_path.with_name(model_path.stem + '.vocab.json'),
        Path('crispasr') / 'whisper-large-v3-vocabulary.json',
        Path('crispasr') / 'faster_whisper' / 'models' / 'faster-whisper-large-v3' / 'vocabulary.json',
        Path('crispasr') / 'faster_whisper' / 'models' / 'faster-whisper-large-v3-turbo' / 'vocabulary.json',
        cache_dir / 'whisper-large-v3-vocabulary.json',
    ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _download_vocab(cache_dir: Path, log=None):
    cache_dir.mkdir(parents=True, exist_ok=True)
    dst = cache_dir / 'whisper-large-v3-vocabulary.json'
    errors = []
    for url in _VOCAB_URLS:
        domestic = 'hf-mirror' in url
        for use_proxy in ((False, True) if domestic else (True, False)):
            try:
                opener = (
                    urllib.request.build_opener()
                    if use_proxy
                    else urllib.request.build_opener(urllib.request.ProxyHandler({}))
                )
                req = urllib.request.Request(url, headers={'User-Agent': 'VoiceTransl'})
                with opener.open(req, timeout=30) as resp:
                    data = resp.read()
                if len(data) < 100000:
                    raise IOError(f'vocabulary too small ({len(data)} bytes)')
                tmp = dst.with_suffix(dst.suffix + '.part')
                tmp.write_bytes(data)
                os.replace(tmp, dst)
                if log:
                    log(f'已下载 Whisper large-v3 词表：{dst}')
                return dst
            except Exception as exc:  # noqa: BLE001
                errors.append(f'{url}: {exc}')
    raise RuntimeError('无法获取 Whisper large-v3 词表: ' + '; '.join(errors))


def _load_vocab(model_path: Path, cache_dir: Path, log=None):
    vocab_path = _find_vocab(model_path, cache_dir)
    if vocab_path is None:
        vocab_path = _download_vocab(cache_dir, log=log)
    vocab = json.loads(vocab_path.read_text(encoding='utf-8'))
    if not isinstance(vocab, list) or len(vocab) != N_VOCAB:
        raise ValueError(f'unexpected Whisper vocabulary in {vocab_path}: {len(vocab) if isinstance(vocab, list) else type(vocab)}')
    return vocab


def check_conversion_sources(model_path: Path):
    """返回 (meta, tensors) 用于测试/校验。"""
    _ver, meta, tensors, _data_start, _align = _read_gguf_header(model_path)
    return meta, tensors


def convert_vokra_whisper_to_ggml(src, dst, vocab, log=None):
    """把 Vokra Whisper GGUF 转成 whisper.cpp 旧 GGML（先写 .part 再原子替换）。"""
    import numpy as np

    src = Path(src)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + '.part')

    _version, meta, tensors, data_start, _alignment = _read_gguf_header(src)
    if not str(meta.get('vokra.model.arch', '')).startswith(('kotoba-whisper', 'whisper')):
        raise ValueError(f'{src} is not a Vokra Whisper GGUF')
    for tensor in tensors:
        if tensor['type'] != _F32:
            raise ValueError(f"unsupported source tensor type {tensor['type']} for {tensor['name']}")

    n_vocab = int(meta.get('vokra.whisper.n_vocab', N_VOCAB))
    n_audio_ctx = int(meta.get('vokra.whisper.n_audio_ctx', 1500))
    n_audio_state = int(meta.get('vokra.whisper.n_audio_state', 1280))
    n_audio_head = int(meta.get('vokra.whisper.n_audio_head', 20))
    n_audio_layer = int(meta.get('vokra.whisper.n_audio_layer', 32))
    n_text_ctx = int(meta.get('vokra.whisper.n_text_ctx', 448))
    n_text_state = int(meta.get('vokra.whisper.n_text_state', 1280))
    n_text_head = int(meta.get('vokra.whisper.n_text_head', 20))
    n_text_layer = int(meta.get('vokra.whisper.n_text_layer', 2))
    n_mels = int(meta.get('vokra.whisper.n_mels', 128))

    byte_decoder = {v: k for k, v in _bytes_to_unicode().items()}
    filters = _mel_filterbank(n_mels=n_mels, n_fft=400, sr=16000)

    src_f32 = np.memmap(src, dtype='<f4', mode='r')
    total_elems = len(src_f32)
    try:
        with open(tmp, 'wb') as out:
            out.write(struct.pack('<i', GGML_MAGIC))
            for value in (n_vocab, n_audio_ctx, n_audio_state, n_audio_head, n_audio_layer,
                          n_text_ctx, n_text_state, n_text_head, n_text_layer, n_mels, 1):
                out.write(struct.pack('<i', value))
            out.write(struct.pack('<ii', filters.shape[0], filters.shape[1]))
            out.write(filters.astype('<f4').tobytes())
            out.write(struct.pack('<i', len(vocab)))
            for token in vocab:
                raw = _decode_token(token, byte_decoder)
                out.write(struct.pack('<i', len(raw)))
                out.write(raw)

            written = 0
            for tensor in tensors:
                target = map_tensor_name(tensor['name'])
                if target is None:
                    continue
                dims = tensor['dims']
                if data_start % 4 or tensor['off'] % 4:
                    raise ValueError(f'F32 tensor is not 4-byte aligned: {tensor["name"]}')
                start = (data_start + tensor['off']) // 4
                count = 1
                for d in dims:
                    count *= d
                if start + count > total_elems:
                    raise ValueError(f'{src} is truncated at {tensor["name"]}')
                arr = np.asarray(src_f32[start:start + count])
                shape = tuple(int(d) for d in dims)
                if target in ('encoder.conv1.bias', 'encoder.conv2.bias'):
                    shape = (shape[0], 1)
                is_f32 = len(shape) < 2 or target in _F32_NAMES
                blob = arr.astype('<f4' if is_f32 else '<f2').tobytes()
                encoded = target.encode('utf-8')
                out.write(struct.pack('<iii', len(shape), len(encoded), _F32 if is_f32 else _F16))
                for d in reversed(shape):
                    out.write(struct.pack('<i', d))
                out.write(encoded)
                out.write(blob)
                written += 1
                if log and written % 100 == 0:
                    log(f'  已写入 {written}/{len(tensors)} 个张量')
        os.replace(tmp, dst)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    if log:
        log(f'已将 Vokra Whisper GGUF 转换为 whisper.cpp 兼容格式：{dst}')
    return dst


def compat_cache_dir() -> Path:
    return Path('project') / 'cache' / 'crispasr_models'


def _is_vokra_whisper(path: Path) -> bool:
    try:
        _ver, meta, _tensors, _start, _align = _read_gguf_header(path)
    except (OSError, ValueError, EOFError, struct.error, KeyError, IndexError):
        return False
    arch = str(meta.get('vokra.model.arch', ''))
    return arch.startswith(('kotoba-whisper', 'whisper'))


def ensure_whisper_compatible_model(model_path, cache_dir=None, log=None) -> Path:
    """返回 CrispASR whisper 后端能加载的模型路径；Vokra GGUF 按需转换并缓存。"""
    try:
        model_path = Path(model_path)
    except TypeError:
        return model_path
    if model_path.suffix.lower() != '.gguf':
        return model_path
    try:
        resolved = model_path.resolve()
        if not resolved.is_file():
            return model_path
        stat = resolved.stat()
    except OSError:
        return model_path

    cache_root = Path(cache_dir).resolve() if cache_dir else compat_cache_dir().resolve()
    dst = cache_root / (resolved.stem + '.whispercpp.gguf')
    sidecar = dst.with_name(dst.name + '.meta.json')
    try:
        cached = json.loads(sidecar.read_text(encoding='utf-8'))
        if (dst.is_file()
                and cached.get('source') == str(resolved)
                and cached.get('source_size') == stat.st_size
                and cached.get('source_mtime_ns') == stat.st_mtime_ns):
            return dst
    except (OSError, ValueError, TypeError):
        pass

    if not _is_vokra_whisper(resolved):
        return model_path

    cache_root.mkdir(parents=True, exist_ok=True)
    if log:
        log(f'检测到 Vokra 布局的 Whisper GGUF，正在转换为 whisper.cpp 格式（通常只需数秒）：{resolved.name}')
    vocab = _load_vocab(resolved, cache_root, log=log)
    convert_vokra_whisper_to_ggml(resolved, dst, vocab, log=log)
    try:
        sidecar.write_text(json.dumps({
            'source': str(resolved),
            'source_size': stat.st_size,
            'source_mtime_ns': stat.st_mtime_ns,
            'target_size': dst.stat().st_size,
        }, ensure_ascii=False), encoding='utf-8')
    except OSError:
        pass
    return dst


def _main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='Convert Vokra Whisper GGUF to whisper.cpp legacy GGML')
    parser.add_argument('input')
    parser.add_argument('output', nargs='?')
    parser.add_argument('--cache-dir')
    parser.add_argument('--vocab')
    args = parser.parse_args(argv)
    if args.output:
        vocab_path = Path(args.vocab) if args.vocab else _find_vocab(Path(args.input), compat_cache_dir())
        if vocab_path is None:
            vocab_path = _download_vocab(compat_cache_dir(), log=print)
        vocab = json.loads(Path(vocab_path).read_text(encoding='utf-8'))
        convert_vokra_whisper_to_ggml(args.input, args.output, vocab, log=print)
    else:
        print(ensure_whisper_compatible_model(args.input, cache_dir=args.cache_dir, log=print))


if __name__ == '__main__':
    _main()
