<p align="center">
  <img src="avatar.png" alt="VoiceTransl logo" width="160" />
</p>

<h1 align="center">VoiceTransl</h1>

<div align="center">
  <img src="https://img.shields.io/github/v/release/shinnpuru/VoiceTransl" alt="Latest release" />
  <img src="https://img.shields.io/github/license/shinnpuru/VoiceTransl" alt="License" />
  <img src="https://img.shields.io/github/stars/shinnpuru/VoiceTransl" alt="GitHub stars" />
</div>

<p align="center"><a href="README.md">简体中文</a> | English</p>

VoiceTransl is an all-in-one, offline AI application for generating and translating video subtitles on Windows. It provides a complete workflow for translators, including video downloading, audio extraction, transcription and timing, subtitle translation, video rendering, and subtitle summarization. This project is based on [GalTransl](https://github.com/xd2333/GalTransl) and is licensed under the GPLv3.

## 🔬 Local model benchmark: ASR × translation combinations (2026-12-23)

Measured on an RTX 4080 SUPER 16 GB with the stock **v1.32 beta3** build: a Japanese song with a 70-line JP/CN LRC reference, and a 23:36 Japanese dialogue video (no reference subtitles). Full methodology, tables and examples: **[MODEL_EVAL.md](MODEL_EVAL.md)**.

| Scenario | Best ASR | Best translator | Recommended combination |
| --- | --- | --- | --- |
| Singing | Whisper-large-v3-turbo-F16 (CER 12.1%; Haas-v1.5 13.1%) | Sakura-14B-Qwen3-v1.5 q6k / iq4xs | **Whisper + Sakura** |
| Dialogue | Haas-ja-v1.5-f16 (avg CER to other models 12.3% vs. Whisper 14.4%) | Sakura-14B-Qwen3-v1.5 q6k / iq4xs | **Default combination** |

- Translator ranking is the same in both scenarios: **Sakura q6k ≈ iq4xs > Hy-MT3-7B (slightly literal) > TranslateGemma-12B ≈ Qwen3.5-9B (more mistranslations)**.
- On dialogue, Whisper drops short replies ("うん"), merges lines and emits repeated "ん" during silence; Qwen3-ASR splits words mid-token and produces longer subtitle durations.
- Example (song): `情けない本当にな` → reference "这样的自己真是丢人" → Sakura "真是丢人啊" (Qwen3.5-9B mistranslates it as "真是可怜").
- Example (dialogue): `今日も学校に行かないつもりですか?` → "今天也不打算去学校吗？"; `ちょっとお坊ちゃん。` → "喂，少爷。" (Qwen3.5-9B: "稍微听话点，小和尚").

---

## Features

- Supports multiple translation models, including online models through any OpenAI-compatible API and local models through Sakura, GalTransl, Ollama, and llama.cpp.
- Supports AMD, NVIDIA, and Intel GPU acceleration, with configurable VRAM usage for the translation engine.
- Accepts multiple input formats, including audio, video, and SRT subtitle files.
- Produces SRT and LRC subtitles.
- Supports Japanese, English, Korean, Russian, and French.
- Uses CrispASR's Qwen3-ASR and forced alignment workflow to generate timestamped subtitles.
- Supports voice activity detection (VAD) to identify speech segments automatically.
- Supports custom translation dictionaries for input and output replacement.
- Accepts world-book and script content as custom translation reference material.
- Downloads videos directly from YouTube, Bilibili, and other media links.
- Supports batch processing of files and links with automatic file-type detection.
- Includes audio splitting, subtitle merging, and video rendering tools.
- Summarizes video content into concise, timestamped text.
- Separates vocals from accompaniment with support for multiple models.

<div align="center">
  <img src="title.jpg" alt="VoiceTransl interface" width="512" />
</div>

## Online Image

For a ready-to-use cloud environment, VoiceTransl is available on the UCloud-backed Compshare GPU rental platform. Open the [VoiceTransl image](https://www.compshare.cn/images/compshareImage-16qc028dgfoh?referral_code=1RFfR2FQ2FyEVRJMyrOn5d&ytag=GPU_YY-GH_simple) and see the [video tutorial](https://b23.tv/qN9bDHi) for instructions.

Registering through the author's [referral link](https://passport.compshare.cn/register?referral_code=1RFfR2FQ2FyEVRJMyrOn5d&ytag=simple_bilibili) may provide account credits and a discount, subject to the platform's current terms.

## Download

Download the latest version from [GitHub Releases](https://github.com/shinnpuru/VoiceTransl/releases/). Extract the archive, then run `VoiceTransl.exe` on Windows.

## Usage

See the [video tutorial](https://www.bilibili.com/video/BV12FjN6iEmz) for usage instructions.

## Disclaimer

This software is intended only for learning and communication and must not be used for commercial purposes. The authors are not responsible for user conduct and do not guarantee the accuracy of translation results. By using this software, you agree to assume all associated risks, including copyright and legal risks. Follow your local laws and regulations, and do not use this software for unlawful activities.

## Contributors

[@shinnpuru](https://github.com/shinnpuru) [@MurthiNext](https://github.com/MurthiNext)

## If VoiceTransl helps you, please give it a star!

![Star History Chart](https://star-history.dera.page/svg?repos=shinnpuru/VoiceTransl&type=Date)
