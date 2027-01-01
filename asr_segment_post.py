"""ASR 分句后处理：为 Cohere Transcribe 重建句级字幕，避免词中碎片。

CrispASR 的 ``--split-on-punct`` 在 Cohere 后端上会把日文连续文本按字符/词
时间戳切开，产生「気」「持ちいい。」这类半个词的碎片（强制对齐时更明显）。
方案是：

1. 构建 Cohere 命令时去掉 ``--split-on-punct``，并追加 ``--output-json-full``；
2. 关闭该选项后 CrispASR 会按 VAD 语音段输出，段内可能包含多个句子；
3. 读取 ``--output-json-full`` 的 ``words`` 词级时间戳，按句末标点
   （。！？!? 以及后随引号/括号）重建为句级 SRT，时间取该句首词起点到末词终点。

这样既不会把词切开，也不会让一条字幕横跨几十秒；翻译拿到的就是完整短句。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Dict, Any

SENTENCE_END_RE = re.compile(r'[。！？!?]+[」』”’）)\]]*$')
SENTENCE_PART_RE = re.compile(r'[^。！？!?]*[。！？!?]+[」』”’）)\]]*|[^。！？!?]+$')
SRT_TIME_RE = re.compile(
    r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)'
)


def _word_ms(word: Dict[str, Any], key: str) -> float:
    """Return word start/end in seconds from CrispASR full JSON word entry."""
    offsets = word.get('offsets') or {}
    edge = 'from' if key == 'start' else 'to'
    if edge in offsets and offsets[edge] is not None:
        try:
            return float(offsets[edge]) / 1000.0
        except (TypeError, ValueError):
            pass
    t_key = 't0' if key == 'start' else 't1'
    if t_key in word and word[t_key] is not None:
        try:
            # CrispASR stores t0/t1 in centiseconds.
            return float(word[t_key]) / 100.0
        except (TypeError, ValueError):
            pass
    return 0.0


def _split_word_text(text: str, start: float, end: float) -> List[Dict[str, Any]]:
    """Split one word's text at sentence punctuation, distributing its span."""
    parts = [p for p in SENTENCE_PART_RE.findall(text) if p]
    if len(parts) <= 1:
        return [{'text': text, 'start': start, 'end': end}]
    weights = [max(1, len(p)) for p in parts]
    total = sum(weights)
    duration = max(0.0, end - start)
    out = []
    cur = start
    for i, (part, weight) in enumerate(zip(parts, weights)):
        piece_end = end if i == len(parts) - 1 else cur + duration * weight / total
        out.append({'text': part, 'start': cur, 'end': piece_end})
        cur = piece_end
    return out


def _group_sentences(segment: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Group a CrispASR full-JSON segment into sentence rows using word timestamps."""
    text = str(segment.get('text') or '').strip()
    words = segment.get('words') or []
    if not words:
        offsets = segment.get('offsets') or {}
        start = float(offsets.get('from', 0)) / 1000.0
        end = float(offsets.get('to', 0)) / 1000.0
        rows = []
        for item in _split_word_text(text, start, end):
            item['text'] = item['text'].strip()
            if item['text']:
                rows.append(item)
        return rows

    pieces: List[Dict[str, Any]] = []
    for word in words:
        wtext = str(word.get('text') or '')
        if not wtext:
            continue
        wstart = _word_ms(word, 'start')
        wend = _word_ms(word, 'end')
        if wend < wstart:
            wend = wstart
        pieces.extend(_split_word_text(wtext, wstart, wend))

    rows: List[Dict[str, Any]] = []
    current_text = ''
    current_start = None
    current_end = None
    for piece in pieces:
        text_piece = piece['text']
        if not current_text:
            current_start = piece['start']
        current_text += text_piece
        current_end = piece['end']
        if SENTENCE_END_RE.search(current_text.rstrip()):
            sentence = current_text.strip()
            if sentence:
                rows.append({
                    'text': sentence,
                    'start': float(current_start if current_start is not None else piece['start']),
                    'end': float(current_end),
                })
            current_text = ''
            current_start = None
            current_end = None
    tail = current_text.strip()
    if tail:
        rows.append({
            'text': tail,
            'start': float(current_start if current_start is not None else 0.0),
            'end': float(current_end if current_end is not None else 0.0),
        })

    if not rows and text:
        offsets = segment.get('offsets') or {}
        rows.append({
            'text': text,
            'start': float(offsets.get('from', 0)) / 1000.0,
            'end': float(offsets.get('to', 0)) / 1000.0,
        })
    return rows


def segments_from_crispasr_json(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Convert CrispASR ``--output-json-full`` payload into sentence-level rows."""
    segments = payload.get('transcription') if isinstance(payload, dict) else payload
    rows: List[Dict[str, Any]] = []
    for seg in segments or []:
        if isinstance(seg, dict):
            rows.extend(_group_sentences(seg))
    rows.sort(key=lambda r: (r['start'], r['end']))
    # Keep timestamps monotonic and non-overlapping.
    for i, row in enumerate(rows):
        if row['end'] <= row['start']:
            row['end'] = row['start'] + 0.1
        if i + 1 < len(rows) and row['end'] > rows[i + 1]['start']:
            row['end'] = max(row['start'] + 0.05, rows[i + 1]['start'])
    return rows


def split_text_sentences(text: str, start: float, end: float) -> List[Dict[str, Any]]:
    """Fallback when word timestamps are unavailable: split text proportionally."""
    text = ' '.join(str(text).split())
    if not text:
        return []
    parts = [p.strip() for p in SENTENCE_PART_RE.findall(text) if p.strip()]
    if len(parts) <= 1:
        return [{'text': text, 'start': start, 'end': end}]
    weights = [max(1, len(re.sub(r'\s+', '', p))) for p in parts]
    total = sum(weights)
    duration = max(0.0, end - start)
    rows = []
    cur = start
    for i, (part, weight) in enumerate(zip(parts, weights)):
        piece_end = end if i == len(parts) - 1 else cur + duration * weight / total
        rows.append({'text': part, 'start': cur, 'end': piece_end})
        cur = piece_end
    return rows


def parse_srt_rows(text: str) -> List[Dict[str, Any]]:
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    rows = []
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.split('\n')
        if len(lines) < 3 or not lines[0].strip().isdigit():
            continue
        match = SRT_TIME_RE.match(lines[1].strip())
        if not match:
            continue
        g = [int(x) for x in match.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        rows.append({
            'start': start,
            'end': end,
            'text': '\n'.join(lines[2:]).strip(),
        })
    return rows


def format_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, float(seconds)) * 1000))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return f'{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}'


def write_srt(rows: List[Dict[str, Any]], path: str | Path) -> None:
    lines = []
    for i, row in enumerate(rows, 1):
        lines.append(str(i))
        lines.append(f"{format_srt_time(row['start'])} --> {format_srt_time(row['end'])}")
        lines.append(row['text'])
        lines.append('')
    Path(path).write_text('\n'.join(lines), encoding='utf-8')


def rewrite_srt_from_crispasr_json(json_path: str | Path, srt_path: str | Path) -> int:
    """Rewrite SRT from CrispASR full JSON word timestamps; return row count."""
    payload = json.loads(Path(json_path).read_text(encoding='utf-8'))
    rows = segments_from_crispasr_json(payload)
    if not rows:
        return 0
    write_srt(rows, srt_path)
    return len(rows)


def rewrite_srt_by_text_split(srt_path: str | Path) -> int:
    """Fallback: split existing SRT multi-sentence lines without word timestamps."""
    path = Path(srt_path)
    raw = path.read_text(encoding='utf-8-sig', errors='replace')
    rows = []
    for row in parse_srt_rows(raw):
        pieces = split_text_sentences(row['text'], row['start'], row['end'])
        rows.extend({'start': p['start'], 'end': p['end'], 'text': p['text']} for p in pieces)
    if not rows:
        return 0
    write_srt(rows, path)
    return len(rows)


def postprocess_cohere_srt(srt_path: str | Path, json_path: str | Path | None = None) -> int:
    """Rebuild sentence-level subtitles for Cohere output.

    Uses word timestamps from ``--output-json-full`` when present, otherwise
    falls back to proportional text splitting. Returns the number of rows
    written (0 means nothing was changed).
    """
    if json_path and Path(json_path).is_file():
        try:
            count = rewrite_srt_from_crispasr_json(json_path, srt_path)
            if count > 0:
                return count
        except Exception:
            pass
    try:
        return rewrite_srt_by_text_split(srt_path)
    except Exception:
        return 0
