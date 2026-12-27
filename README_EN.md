<p align="center">
	<img src="avatar.png" alt="VoiceTransl logo" width="160" />
</p>

<h1 align="center">VoiceTransl · Windows CUDA Fix Fork</h1>

<div align="center">
  <a href="https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases"><img src="https://img.shields.io/github/v/release/loopcc/VoiceTransl-Fix-WinCUDA?label=release" alt="Release" /></a>
  <img src="https://img.shields.io/github/release-date/loopcc/VoiceTransl-Fix-WinCUDA" alt="Release date" />
  <img src="https://img.shields.io/github/license/loopcc/VoiceTransl-Fix-WinCUDA" alt="License" />
</div>

<p align="center"><a href="README.md">简体中文</a> | English</p>

> ### Current version: 1.32 beta5
>
> This repository is a fork of [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl), **Windows CUDA only**, with **no model weights bundled**.
>
> Everything the original already provides (audio/video/SRT input, subtitle output, dictionaries, world books, video download, vocal separation, video summarization, etc.) is kept and not repeated here; this page only covers **what this fork fixes, adds and improves over upstream**. Upstream fixes these issues slowly and they directly affect subtitle quality, so this fork is released separately.
>
> Root causes, measurements and verification for every change are documented in **[FIX_NOTES.md](FIX_NOTES.md)**.

## Changes and improvements over upstream

### 1. Upstream bugs fixed

| Upstream issue | Fix in this fork |
| --- | --- |
| Sakura **Qwen3** local models return empty translations for ~13% of sentences (`(Failed)` + source text) | No longer injects `enable_thinking: false` for translation-specialized models with thinking disabled |
| Transcription chopped into 3-character fragments (legacy values 1–5 converted to `--max-len 9`) | Legacy values 1–5 are reset to 0 on config load, restoring `--max-len` from `param.txt` |
| Missing VAD model triggers an online download; on failure CrispASR exits | `firered-vad.gguf` is bundled in the release, and auto-fetched from a China mirror if missing |
| A single file with invalid encoding (e.g. `gb18030`) kills the whole batch | Encoding errors are tolerated; a batch is never aborted by them |
| Sakura-14B-Qwen3 **v2.0beta1** used with the old request format repeats the previous batch's translations | Request format switches automatically by model version (v2 has no system prompt; context must be source+translation pairs) |
| Official Haas-ja-v1.5 GGUF layout is incompatible with CrispASR and must be converted manually | Auto-converted to CrispASR-compatible layout and cached on first use |
| In serial mode, the 12 GB translation model is reloaded for every file | Loaded once per batch; VRAM-aware scheduling also yields the translation model before ASR when VRAM is tight (16/20 GB time-share; 24 GB+ keeps it resident only with enough free VRAM) |

### 2. Speech recognition (ASR)

* **CrispASR upgraded to v0.8.60** (upstream: v0.8.28), adding Haas-ja support.
* **Haas-ja-v1.0 / v1.5 f16** Japanese-specialized ASR models (600M, ~1.2 GB, parakeet runtime) are **bundled and recommended by default**; the backend switches automatically with the selected model.
* **New faster-whisper (CTranslate2) ASR engine**: `faster-whisper-large-v3` and `faster-whisper-large-v3-turbo` are **specifically tuned builds**, not vanilla faster-whisper:
  * Silero VAD is forcibly disabled (upstream enables it by default, which swallows sustained breathy speech/whispers and merges them into multi-minute segments; measured 938 → 451 segments on the test clip);
  * Whole-window silence hallucination cleanup (30-second boilerplate), plus independent re-decoding to recover real dialogue swallowed by hallucinated windows;
  * 1-second-level consecutive repetition merging and compression of extreme intra-line repetition (repeated tokens capped at ≤4);
  * Models live under `crispasr/faster_whisper/models/` and can be downloaded in one click from ModelScope on the model settings page.
* **Old whisper.cpp ggml ASR path retired** (`whisper-large-v3-*.gguf`, same weights as faster-whisper and purely redundant); Haas / Qwen3-ASR and other ASR models remain.
* Recognition model menu expanded: Haas-ja v1.0 / v1.5, faster-whisper large-v3 / turbo, generic and Japanese-anime Qwen3-ASR, each labelled with supported languages.
* Sentence length now has a default-checked **"Follow param file"** checkbox that locks the slider, preventing accidental changes to `--max-len`.

### 3. Translation models and downloads

* **Sakura-14B-Qwen3 v2.0beta1 support** (q6k / iq4xs), one-click downloadable alongside v1.5.
* **Local translation models expanded**: Hy-MT3-1.8B / 7B, TranslateGemma-4B / 12B, Qwen3.5-9B (general). Hy-MT3 / TranslateGemma get automatic launch flags (`--no-jinja --chat-template gemma`, `-c 8192`) and a simplified JSONL prompt to avoid empty output and format corruption; MADLAD / NLLB are not included because llama.cpp lacks those architectures.
* **VRAM-based local model recommendation**: Sakura q6k / iq4xs by total VRAM; Haas f16 plus aligner f16 / q4 by VRAM.
* **Inline download buttons on the model settings page**: next to the ASR / aligner / offline model dropdowns, with file size and "downloaded" tags, cancellable downloads and byte-size verification.
* **Faster downloads**: ModelScope (China CDN) is preferred with hf-mirror as fallback (Sakura v2 has no China mirror yet, hf-mirror only). The download dialog is centered, auto-sized to its rows, three-line layout, with live speed and ETA; VAD downloads log progress / speed / ETA every 2 seconds.
* **Two-way auto-matching** between local translator and offline model: picking Sakura selects the sakura translator, picking a general model selects llamacpp; ASR backend follows the selected model and mismatches in saved configs are corrected on load.

### 4. Subtitle output and task handling

* **New task progress panel**: global progress bar + per-task colored bars, current-task marker, and "elapsed / total" for both batch and each task; ASR progress is reported per VAD segment, translation progress per sentence; time columns auto-size to text and right-align.
* **Single instance by default**, with an "allow multiple instances" checkbox on the Input/Output page.
* **New "Don't keep raw subtitles after translation" option** (checked by default): removes the ASR-produced source SRT once the translation is written; user-provided SRTs and existing same-name SRTs next to the video are never deleted.
* **New "Name subtitle files by target language" option**: unchecked keeps `xxx.tg.srt`, checked produces `xxx.zh.srt` / `xxx.ja.srt` (hover shows the current example); default output target is "Target".
* Window title shows version, current stage and overall progress; the "View repository" button points to this fork.

### 5. UI and interaction

* **4K at 300% scaling support**: window fits the available screen area, recenters if off-screen, centered on startup, fallback 14 px base font, explicit 14 px for progress-row labels.
* **46 px gap on the left of the title bar fixed** (hard-coded offset in qfluentwidgets); app icon aligns with the first tab label.
* Output options are centered in a three-column grid; "Shut down when finished" and "Name subtitle files by target language" swapped positions.
* **Close / minimize behavior**: clicking × minimizes to tray by default (toggleable; exits normally when no tray is available); clicking minimize keeps the window in the taskbar like a normal app.
* Progress bars show only "elapsed / total" (estimates extrapolated from stage percentages were too inaccurate and were removed).

---

## 🔬 Local model benchmark: ASR × translation combinations (2026-12-23)

Measured on an RTX 4080 SUPER 16 GB with stock **v1.32 beta3** settings: a Japanese song with a 70-line JP/CN LRC reference, and a 23:36 Japanese dialogue video (no reference subtitles). Full methodology, tables and examples: **[MODEL_EVAL.md](MODEL_EVAL.md)**.

| Scenario | Best ASR | Best translator | Recommended combination |
| --- | --- | --- | --- |
| Dialogue / speech | Haas-ja-v1.5-f16 (avg CER to other models 12.3% vs. Whisper 14.4%) | Sakura-14B-Qwen3-v1.5 q6k / iq4xs | **Haas + Sakura** |
| Variety / singing | Whisper-large-v3-turbo-F16 (CER 12.1%; Haas-v1.5 13.1%) | Sakura-14B-Qwen3-v1.5 q6k / iq4xs | **Whisper + Sakura** |

- Translator ranking is the same in both scenarios: **Sakura q6k ≈ iq4xs > Hy-MT3-7B (slightly literal) > TranslateGemma-12B ≈ Qwen3.5-9B (more mistranslations)**; choose iq4xs when VRAM is tight.
- On dialogue, Whisper drops short replies ("うん"), merges lines and emits ten consecutive "ん" around 8 minutes (likely silence hallucination); Qwen3-ASR splits words mid-token, mishears more, and stretches one subtitle to 29.9 s.
- Example (song): `情けない本当にな` → reference "这样的自己真是丢人" → Sakura "真是丢人啊" (Qwen3.5-9B mistranslates it as "真是可怜").
- Example (dialogue): `今日も学校に行かないつもりですか?` → "今天也不打算去学校吗？"; `ちょっとお坊ちゃん。` → "喂，少爷。" (Qwen3.5-9B: "稍微听话点，小和尚").

## Download

Get the latest **`VoiceTransl-v1.32-beta5-win-cuda.zip`** from [Releases](https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases/) (Windows CUDA, ~1.9 GB, no model weights). Extract and run `VoiceTransl.exe`; models can be downloaded in one click from the Model Settings page based on your VRAM. An NVIDIA GPU driver (CUDA 12) is required.

Basic usage is the same as upstream (see the [video tutorial](https://www.bilibili.com/video/BV12FjN6iEmz)); for invoking the bundled CLI tools through an Agent, see [SKILL.md](SKILL.md).

## License, credits and disclaimer

Based on [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl) (author [shinnpuru](https://github.com/shinnpuru) and contributors [MurthiNext](https://github.com/MurthiNext), [chenflxs](https://github.com/chenflxs)) and [GalTransl](https://github.com/xd2333/GalTransl), licensed under GPLv3.

This software is intended only for learning and communication and must not be used for commercial purposes. The authors are not responsible for user conduct and do not guarantee the accuracy of translation results. By using this software, you agree to assume all associated risks, including copyright and legal risks. Follow your local laws and regulations, and do not use this software for unlawful activities.
