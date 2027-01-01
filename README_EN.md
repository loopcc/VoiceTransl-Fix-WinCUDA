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

> ### Current version: 1.32 (official)
>
> This repository is a fork of [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl), **Windows CUDA only**, with **no model weights bundled**.
>
> Everything the original already provides (audio/video/SRT input, subtitle output, dictionaries, world books, video download, vocal separation, video summarization, etc.) is kept and not repeated here; this page only covers **what this fork fixes, adds and improves over upstream**. Upstream fixes these issues slowly and they directly affect subtitle quality, so this fork is released separately.
>
> Root causes, measurements and verification for every change are documented in **[FIX_NOTES.md](FIX_NOTES.md)**.
>
> Full local-model benchmark (final, 2027-01-01): **[online report](https://loopcc.github.io/VoiceTransl-Fix-WinCUDA/model-evaluation.html)** · [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md)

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
* **New multilingual ASR models**: **Cohere Transcribe 2.0 Q8_0** (14 languages; LibriSpeech 1.40%, FLEURS Japanese 2.29%, Korean 4.01%; best overall) and **Qwen3-ASR 1.7B Q8_0** (regular build; best FLEURS English 3.18%). Old Cohere generations/Japanese fine-tune, Qwen anime/Q4 variants, ReazonSpeech and kotoba-whisper-v2.2 were removed as requested; 6 ASR models remain (plus Haas-ja v1.5/v1.0 and faster-whisper large-v3/turbo).
* **ASR download list is now a benchmark table**: columns `Status | Model | Size | Japanese | English | Korean | Rel. speed`; lower FLEURS scores are better and the best value in each column is green. Default sort is Japanese score ascending; click a header to re-sort. The note “Sorted by Japanese score by default (lower is better)” links to the online benchmark report.
* **Cohere sentence-level subtitle rebuild**: for the Cohere backend the `--split-on-punct` flag is removed automatically (it split Japanese words into single-character fragments); CrispASR's `--output-json-full` word timestamps are then used to rebuild sentence-level subtitles at sentence-ending punctuation. On a 95-minute test clip, single-character source cues dropped from 81 to 0 and cues ≤2 chars from 276 to 7; full-clip PLaMo translation had 0 failures, 0 single-character lines and 0 leftover kana.
* Recognition/download list: Cohere Transcribe 2.0 Q8_0, Qwen3-ASR 1.7B Q8_0, faster-whisper large-v3 / turbo, Haas-ja v1.0 / v1.5, with supported languages and benchmark scores.
* Sentence length now has a default-checked **"Follow param file"** checkbox that locks the slider, preventing accidental changes to `--max-len`.

### 3. Translation models and downloads

* **New PLaMo 3 Translate 8B Q6_K local translator**: dedicated `plamo-v1.0` backend using the PFML3 template and `/v1/completions`; llama.cpp upgraded to b13799 for the `plamo3` architecture; new “plamo (PLaMo local translator)” entry in the translator dropdown.
* **Sakura-14B-Qwen3 v2.0beta1 support** (q6k / iq4xs). After benchmarking, only **v1.5 IQ4_XS** and **v2.0beta1 IQ4_XS** are kept; both Q6_K builds were removed because they were nearly identical in score to IQ4_XS while ~4 GB larger.
* **Local translation models expanded**: Hy-MT3-1.8B / 7B, TranslateGemma-4B / 12B, Qwen3.5-9B (general). Hy-MT3 / TranslateGemma get automatic launch flags (`--no-jinja --chat-template gemma`, `-c 8192`) and a simplified JSONL prompt to avoid empty output and format corruption; MADLAD / NLLB are not included because llama.cpp lacks those architectures.
* **VRAM-based local model recommendation**: Sakura always recommends IQ4_XS (v1.5 / v2); Haas f16 plus aligner f16 / q4 by VRAM.
* **Translation download list is now a benchmark table**: columns `Status | Model | Size | Japanese | English | Korean | Rel. speed`; higher FLORES chrF is better and the best value in each column is green. Default sort is Japanese score descending; click a header to re-sort. The note “Sorted by Japanese score by default (higher is better)” links to the same benchmark report.
* **Inline download buttons on the model settings page**: next to the ASR / aligner / offline model dropdowns, with file size and "downloaded" tags, cancellable downloads and byte-size verification.
* **Faster downloads**: ModelScope (China CDN) is preferred with hf-mirror as fallback (Sakura v2 has no China mirror yet, hf-mirror only). The download dialog is centered, auto-sized to its rows, three-line layout, with live speed and ETA; VAD downloads log progress / speed / ETA every 2 seconds.
* **Two-way auto-matching** between local translator and offline model: picking Sakura selects the sakura translator, picking PLaMo selects plamo, picking a general model selects llamacpp; ASR backend follows the selected model and mismatches in saved configs are corrected on load.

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

## 6. Local model benchmark (final, 2027-01-01)

Full report (test environment, datasets and durations, metrics, all scores and scenario recommendations): **[online report](https://loopcc.github.io/VoiceTransl-Fix-WinCUDA/model-evaluation.html)** · [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md)

Environment: RTX 4080 SUPER 16 GB / Intel i7-14700KF / 32 GB RAM / Windows 11. ASR datasets: LibriSpeech `test-clean` (2620 utterances, 5.40 h), FLEURS en/ja/ko test (647 / 650 / 382 utterances, 1.77 / 2.36 / 1.33 h) and a 70-line LRC song benchmark (246.9 s). Translation: FLORES-200 devtest (ja/en/ko → Simplified Chinese, 1012 sentences each, sacreBLEU chrF/BLEU).

### 6.1 Final 6 ASR models

| Model | Size | LibriSpeech WER | FLEURS en WER | FLEURS ja CER | FLEURS ko CER | Song CER | Rel. speed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Cohere Transcribe 2.0 Q8_0** | 2.31 GB | **1.397%** | 3.318% | **2.285%** | **4.005%** | 10.0% | 84.3% |
| **Qwen3-ASR 1.7B Q8_0** | 2.51 GB | 1.629% | **3.181%** | 5.333% | 4.497% | 24.3% | 56.3% |
| **faster-whisper large-v3 F16** | 3.09 GB | 2.284% | 3.991% | 4.503% | 4.768% | **8.9%** | 22.3% |
| **faster-whisper large-v3-turbo F16** | 1.62 GB | 1.884% | 4.403% | 4.705% | 4.813% | 10.9% | 88.8% |
| **Haas-ja-v1.5 F16** | 1.24 GB | — | — | 3.942% | — | 13.1% | **100%** |
| **Haas-ja-v1.0 F16** | 1.23 GB | — | — | 4.181% | — | 15.6% | 98.4% |

### 6.2 Final 8 offline translation models (FLORES-200, ja/en/ko → zh-Hans)

| Model | Size | Japanese chrF / BLEU | English chrF / BLEU | Korean chrF / BLEU | Avg chrF | Rel. speed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **PLaMo 3 Translate 8B Q6_K** | 7.0 GB | **30.00 / 35.02** | **38.46 / 44.46** | **31.01 / 35.33** | **33.16** | 33.1% |
| **TranslateGemma 12B Q4_K_M** | 7.3 GB | 29.35 / 34.18 | 36.84 / 42.94 | 30.49 / 34.85 | 32.23 | 29.6% |
| **Hy-MT3 7B Q4_K_M** | 5.1 GB | 28.04 / 32.72 | 37.16 / 43.73 | 29.06 / 33.88 | 31.42 | 42.7% |
| **Qwen3.5 9B Q4_K_M** | 5.7 GB | 27.07 / 31.23 | 35.60 / 41.42 | 28.50 / 32.53 | 30.39 | 42.8% |
| **Sakura-14B v2.0beta1 IQ4_XS** | 8.2 GB | 27.55 / 31.70 | — | — | 27.55 | 29.3% |
| **Sakura-14B v1.5 IQ4_XS** | 8.2 GB | 26.65 / 30.73 | — | — | 26.65 | 29.5% |
| **Hy-MT3 1.8B Q8_0** | 1.9 GB | 26.20 / 30.33 | 36.05 / 42.08 | 24.97 / 28.78 | 29.07 | **100%** |
| **TranslateGemma 4B Q4_K_M** | 2.5 GB | 25.70 / 29.38 | 32.88 / 38.04 | 26.74 / 30.39 | 28.44 | 73.2% |

### 6.3 Scenario recommendations (ASR + translation)

| Scenario | Recommended combination | Why |
| --- | --- | --- |
| Default / multilingual formal content | **Cohere Transcribe 2.0 Q8_0 + PLaMo 3 Translate 8B Q6_K** | Best overall ASR (leads en/ja/ko) + best chrF on all three languages, zero failures |
| Japanese anime / dialogue / visual novels | **Haas-ja-v1.5 F16 + Sakura-14B v2.0beta1 IQ4_XS** | Haas keeps short replies and particles; Sakura is the most natural on dialogue |
| Japanese songs / singing | **faster-whisper large-v3 (or turbo) + Sakura-14B v2.0beta1 IQ4_XS** | large-v3 has the lowest song CER (8.9%); turbo reaches 10.9% at higher speed |
| English-first | **Qwen3-ASR 1.7B Q8_0 + PLaMo 3 / Hy-MT3 7B** | Qwen leads FLEURS English (3.18%); Hy-MT3 7B scores 37.16 at only 5.1 GB |
| Low VRAM / long batch jobs | **faster-whisper large-v3-turbo F16 + TranslateGemma 4B Q4_K_M (or Sakura IQ4_XS)** | 1.62 GB ASR at 88.8% relative speed; 2.5 GB MT with zero failures |

> Formal written text (FLORES) and spoken dialogue/lyrics can rank differently; see report §5.3 for details. After stripping punctuation, Sakura v2 and PLaMo are essentially tied on Japanese (29.78 vs 29.48).
>
> **Spoken dialogue / song supplement (2026-12-23, `MODEL_EVAL.md`)**: on a 23:36 Japanese dialogue clip, Haas-ja-v1.5 was the most complete; on the song benchmark, Whisper large-v3-turbo had the lowest CER (12.1%). See **[MODEL_EVAL.md](MODEL_EVAL.md)** for methodology and examples.

## Download

Get the latest **`VoiceTransl-v1.32-win-cuda.zip`** and **`VoiceTransl-v1.32-win-cuda-part2.zip`** from [Releases](https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases/) (Windows CUDA, ~2.1 GB total, no model weights). GitHub caps a single asset at 2 GB, so the package is split into two zips: **extract both into the same directory** and run `VoiceTransl.exe`; models can be downloaded in one click from the Model Settings page based on your VRAM. An NVIDIA GPU driver (CUDA 12) is required.

Basic usage is the same as upstream (see the [video tutorial](https://www.bilibili.com/video/BV12FjN6iEmz)); for invoking the bundled CLI tools through an Agent, see [SKILL.md](SKILL.md).

## License, credits and disclaimer

Based on [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl) (author [shinnpuru](https://github.com/shinnpuru) and contributors [MurthiNext](https://github.com/MurthiNext), [chenflxs](https://github.com/chenflxs)) and [GalTransl](https://github.com/xd2333/GalTransl), licensed under GPLv3.

This software is intended only for learning and communication and must not be used for commercial purposes. The authors are not responsible for user conduct and do not guarantee the accuracy of translation results. By using this software, you agree to assume all associated risks, including copyright and legal risks. Follow your local laws and regulations, and do not use this software for unlawful activities.
