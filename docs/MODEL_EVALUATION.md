# VoiceTransl 本地模型评测报告（2027-01-01 最终版）

> **评测范围**：VoiceTransl 1.32 内置的 **6 个 ASR（语音识别/听写）模型**与 **8 个离线翻译（MT）模型**，并附本轮参测后移除或未加入软件的模型对比数据。  
> **一句话结论**：多语种默认听写选 **Cohere Transcribe 2.0 Q8_0**，日语对白专精可配 **Haas-ja-v1.5 F16**，英语/轻量首选 **Qwen3-ASR 1.7B Q8_0**；正式多语种翻译选 **PLaMo 3 Translate 8B Q6_K**，动画/对白/歌词场景保留 **Sakura-14B v2.0beta1 IQ4_XS**。

<a id="overview"></a>
## 一、结论摘要

### 1.1 ASR 保留模型一览

| 模型（软件列表短名） | 大小 | 类型 | LibriSpeech WER | FLEURS 英语 WER | FLEURS 日语 CER | FLEURS 韩语 CER | 歌曲 CER | 相对转写速度 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Cohere Transcribe 2.0 Q8_0** | 2.31 GB | 多语言（14 语种） | **1.397%** | 3.318% | **2.285%** | **4.005%** | 10.0% | 84.3% |
| **Qwen3-ASR 1.7B Q8_0** | 2.51 GB | 多语言（30 语种+22 方言） | 1.629% | **3.181%** | 5.333% | 4.497% | 24.3% | 56.3% |
| **faster-whisper large-v3 F16** | 3.09 GB | 多语言 | 2.284% | 3.991% | 4.503% | 4.768% | **8.9%** | 22.3% |
| **faster-whisper large-v3-turbo F16** | 1.62 GB | 多语言 | 1.884% | 4.403% | 4.705% | 4.813% | 10.9% | 88.8% |
| **Haas-ja-v1.5 F16** | 1.24 GB | 日语专精 | — | — | 3.942% | — | 13.1% | **100%** |
| **Haas-ja-v1.0 F16** | 1.23 GB | 日语专精 | — | — | 4.181% | — | 15.6% | 98.4% |

- **综合最强**：**Cohere Transcribe 2.0 Q8_0** — 英语 LibriSpeech、日语 FLEURS、韩语 FLEURS 均排第一，FLEURS 英语仅比 Qwen 低 0.137 个百分点，歌曲也排第二；2.31 GB、速度 84.3%，是多数场景默认首选。
- **英语最强**：**Qwen3-ASR 1.7B Q8_0** — FLEURS 英语 3.181% 第一，LibriSpeech 1.629% 第二，韩语 4.497% 第二；但日语 5.333% 偏弱、唱歌场景 24.3% 明显落后。
- **日语专精/对白稳健**：**Haas-ja-v1.5 F16** — FLEURS 日语 3.942% 仅次于 Cohere，速度快（73.8x 实时）；在 2026-12-23 的 23 分 36 秒日语对白横评中对白完整性最好（见 §6.1）。
- **唱歌场景最强**：**faster-whisper large-v3 F16** — 歌曲 CER 8.9%、行覆盖 92.9%，但速度最慢（16.5x）；要兼顾速度可用 turbo（10.9%，65.6x）或 Cohere（10.0%，62.2x）。
- **速度/显存优先**：**faster-whisper large-v3-turbo F16** — 仅 1.62 GB，相对速度 88.8%，适合长音频批处理与显存紧张环境；对白/歌曲精度略逊于 large-v3 和 Cohere。

### 1.2 离线翻译保留模型一览（FLORES-200 devtest，日/英/韩 → 简体中文，各 1012 句）

| 模型（软件列表短名） | 大小 | 日语 chrF / BLEU | 英语 chrF / BLEU | 韩语 chrF / BLEU | 综合 chrF | 失败句 | 相对生成速度 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **PLaMo 3 Translate 8B Q6_K** | 7.0 GB | **30.00 / 35.02** | **38.46 / 44.46** | **31.01 / 35.33** | **33.16** | 0 | 33.1% |
| **TranslateGemma 12B Q4_K_M** | 7.3 GB | 29.35 / 34.18 | 36.84 / 42.94 | 30.49 / 34.85 | 32.23 | 0 | 29.6% |
| **Hy-MT3 7B Q4_K_M** | 5.1 GB | 28.04 / 32.72 | 37.16 / 43.73 | 29.06 / 33.88 | 31.42 | 1（英） | 42.7% |
| **Qwen3.5 9B Q4_K_M** | 5.7 GB | 27.07 / 31.23 | 35.60 / 41.42 | 28.50 / 32.53 | 30.39 | 0 | 42.8% |
| **Sakura-14B v2.0beta1 IQ4_XS** | 8.2 GB | 27.55 / 31.70 | — | — | 27.55 | 0 | 29.3% |
| **Sakura-14B v1.5 IQ4_XS** | 8.2 GB | 26.65 / 30.73 | — | — | 26.65 | 0 | 29.5% |
| **Hy-MT3 1.8B Q8_0** | 1.9 GB | 26.20 / 30.33 | 36.05 / 42.08 | 24.97 / 28.78 | 29.07 | 80（英 16 / 韩 64） | **100%** |
| **TranslateGemma 4B Q4_K_M** | 2.5 GB | 25.70 / 29.38 | 32.88 / 38.04 | 26.74 / 30.39 | 28.44 | 0 | 73.2% |

- **综合/日/英/韩四项全第一**：**PLaMo 3 Translate 8B Q6_K**，三项 chrF 均领先，0 失败，7.0 GB；正式书面语、多语种、长句/专有名词场景首选。
- **英语强且省显存**：**Hy-MT3 7B Q4_K_M**（英语 37.16，仅 5.1 GB，速度 42.7%）；**TranslateGemma 12B** 三项最均衡，适合作为 PLaMo 的稳定备选。
- **速度/质量折中**：**Qwen3.5 9B Q4_K_M**（综合 30.39，速度 42.8%，5.7 GB）。
- **动画/对白/歌词**：**Sakura-14B v2.0beta1 IQ4_XS** 在 FLORES 正式语料排后（27.55），但在 2026-12-23 的对白与歌词横评中语义最自然、最稳定；正式语料与对白语域结论不可直接混用（见 §5.3）。
- **低显存备选**：**TranslateGemma 4B Q4_K_M**（2.5 GB，综合 28.44，0 失败）质量降一档但可用；Hy-MT3 1.8B 仅英语可用，韩语失败 64 句且质量明显差，不建议用于生产。

<a id="env"></a>
## 二、评测环境与软件版本

| 项目 | 配置 / 版本 |
| --- | --- |
| 测试机 | 单机本地推理（无云端 API） |
| CPU | Intel Core i7-14700KF，20 核 / 28 线程 |
| 内存 | 32 GB |
| GPU | NVIDIA GeForce RTX 4080 SUPER，16 GB（16376 MiB） |
| 显卡驱动 | NVIDIA 621.47（Windows 驱动版本 32.0.16.2147） |
| 操作系统 | Windows 11 专业版 |
| 评测软件 | VoiceTransl 1.32（经 PyInstaller 打包的安装版） |
| ASR 运行时 | CrispASR v0.8.60（`crispasr.exe`）；faster-whisper 为独立 `fw_asr` worker（CTranslate2，CUDA float16） |
| 翻译运行时 | `translate.exe`（GalTransl）+ 随包 `llama-server.exe`（llama.cpp **b13799**，CUDA 12 构建） |
| 评测脚本环境 | Python 3.11.9；sacreBLEU 2.6.0；Whisper `EnglishTextNormalizer`；numpy bootstrap |
| 说明 | 精度类分数在同一模型/数据下可复现；速度类数值只代表本机 RTX 4080 SUPER 16 GB 环境，换硬件会变化，但相对排名基本稳定 |

> 所有模型均为本地量化版本（GGUF Q8_0 / Q6_K / Q4_K_M / IQ4_XS / F16 或 CT2 f16），未使用联网翻译或云端 ASR。

<a id="method"></a>
## 三、测试数据、流程与指标

### 3.1 ASR 测试集

| 数据集 | 语言 | 样本量 | 音频时长 | 内容/语域 | 指标 |
| --- | --- | ---: | ---: | --- | --- |
| LibriSpeech `test-clean` | 英语 | 2620 句 | 5.40 h | 单人朗读有声书，干净语音 | 词级 WER |
| FLEURS `en_us` test | 英语 | 647 句 | 1.77 h | 多说话人、多领域朗读 | 词级 WER |
| FLEURS `ja_jp` test | 日语 | 650 句 | 2.36 h | 日语朗读，偏 Wikipedia 正式体，含拉丁专名/数字 | 字符级 CER |
| FLEURS `ko_kr` test | 韩语 | 382 句 | 1.33 h | 韩语朗读，多领域 | 字符级 CER + 词级 WER |
| 歌曲 LRC 基准 | 日语 | 70 句 | 246.9 s | 歌曲「アイロニ」（majiko），人工 LRC 对照，演唱/带伴奏 | 字符级 CER、行覆盖率、完全命中句数 |

### 3.2 ASR 推理与计分方式

- **CrispASR 系模型**（Cohere 2.0、Qwen3-ASR、Haas-ja v1.0/v1.5）：使用 `crispasr.exe --server` 加载一次，逐条请求 `/v1/audio/transcriptions`；固定 `language=en/ja/ko`，模型默认解码（temperature 0），**不叠加 VAD、强制对齐或额外分句**，测的是模型本体识别能力。
- **faster-whisper 系**（large-v3 / large-v3-turbo）：与 `fw_asr.py` 相同的 CTranslate2 参数：`beam_size=5`、`vad_filter=False`、`condition_on_previous_text=False`、`no_speech_threshold=0.6`、`compression_ratio_threshold=2.4`，CUDA `float16`，一次加载逐条转写。
- **歌曲场景**：对歌曲片段使用安装版 `param.txt` 的原样参数（VAD + 强制对齐 + 分句）跑完整歌曲，再与 70 句 LRC 原文对齐计算 CER。
- **归一化**：英语用 OpenAI Whisper `EnglishTextNormalizer` 后算词级 WER；日语/韩语用 NFKC、小写化、去除空白与标点后的字符级 CER；韩语另附按空格分词的词级 WER。
- **统计**：每项均 `failures=0`（歌曲及正常测试全部有效）；关键指标用 1000 次按句 bootstrap 给出 95% 置信区间，并记录 SER（句错误率）与句完全正确率。

### 3.3 翻译测试集与指标

- **数据集**：**FLORES-200 `devtest`**，源语 `jpn_Jpan` / `eng_Latn` / `kor_Hang`，目标 `zho_Hans`（简体中文）；每个语种 **1012 句**，多领域（新闻、百科、说明文等）官方人工译文。
- **文本长度**：源句平均字符数日语 56.3、英语 130.4、韩语 65.2，参考中文 42.7；最长日语源句 139 字符，属于正式书面长句。
- **主指标 chrF**：sacreBLEU 2.6.0 `corpus_chrf`，字符 n-gram 1–6、beta=2，范围 0–100，**越高越好**。
- **辅指标 BLEU**：sacreBLEU `corpus_bleu(tokenize='zh')`（中文按字切分）。
- **失败句**：空输出或 `(Failed)原文` 记为失败，仍计入 chrF 分母；另记录译文/参考长度比。
- **推理配置（与软件一致）**：
  - Sakura v1.5：`sakura-v1.0` 引擎，带 system prompt；Sakura v2.0beta1：官方 v2 消息格式（无 system，前文按 user=原文 / assistant=译文成对）；本次统一 `contextNum=0`（逐句独立）。
  - PLaMo 3 Translate：`plamo-v1.0` 引擎，PFML3 模板，`/v1/completions`，`temperature=0`，`stop=[<|plamo:tag|>, <|plamo:bos|>]`；本次用同一 prompt 与参数 24 路并发。
  - Hy-MT3 / TranslateGemma：`ForGal-json` + 程序内置简化 JSONL 提示词，`-c 32768`，TranslateGemma 额外 `--no-jinja --chat-template gemma`。
  - Qwen3.5 9B：`ForGal-json` + 默认 GalTransl 提示词。
  - 统一：清空项目字典，`numPerRequestTranslate=16`，温度 0；Sakura 4 worker，其余 8 worker。

### 3.4 速度基准

- **翻译生成速度**：逐模型启动 `llama-server`，参数 `-ngl 100 -np 1 -c 8192`（PLaMo / TranslateGemma 另加程序要求的 `--no-jinja --chat-template`）；同一段日语提示走 `/completion`，`n_predict=96`、`ignore_eos=true`、`temperature=0`、`top_k=1`、`seed=1`；预热 1 次、正式测 3 次，取 `timings.predicted_per_second` 中位数（tok/s）。**单流解码速度**，不是并发吞吐。
- **ASR 转写速度**：取自 FLEURS 日语测试运行时的实时倍率（x 实时 = 音频时长 / 转写耗时），同轮同机测得。
- **软件列表中的「相对速度」**：以同类最快速率为 100%，其余为 `实测速度 ÷ 最快速率 × 100%`，保留 1 位小数。绝对 tok/s 与 x 实时只在本报告记录，避免把本机硬件性能误当成模型通用参数。

<a id="asr"></a>
## 四、ASR 详细结果

### 4.1 英语

**LibriSpeech `test-clean`（2620 句，5.40 h）**

| 模型 | WER% | 95% CI | SER% | 句完全正确率 | 速度参考 |
| --- | ---: | --- | ---: | ---: | ---: |
| **Cohere Transcribe 2.0 Q8_0** | **1.397** | 1.260–1.533 | 17.63 | 82.37 | 17–26x |
| Qwen3-ASR 1.7B Q8_0 | 1.629 | 1.474–1.778 | 20.11 | 79.89 | 33x |
| faster-whisper large-v3-turbo | 1.884 | 1.715–2.045 | 22.90 | 77.10 | 54x |
| faster-whisper large-v3 | 2.284 | 2.116–2.460 | 25.53 | 74.47 | 15x |

**FLEURS `en_us` test（647 句，1.77 h）**

| 模型 | WER% | 95% CI | SER% | 句完全正确率 | 速度参考 |
| --- | ---: | --- | ---: | ---: | ---: |
| **Qwen3-ASR 1.7B Q8_0** | **3.181** | 2.821–3.588 | 38.79 | 61.21 | 39x |
| Cohere Transcribe 2.0 Q8_0 | 3.318 | 2.924–3.727 | 39.41 | 60.59 | 26x |
| faster-whisper large-v3 | 3.991 | 3.596–4.409 | 47.45 | 52.55 | 19x |
| faster-whisper large-v3-turbo | 4.403 | 3.987–4.852 | 50.08 | 49.92 | 63x |

- Cohere 2.0 与 Qwen Q8 在英语上差距极小：LibriSpeech 上 Cohere 领先 0.23 个百分点，FLEURS 上 Qwen 反超 0.14 个百分点；两者都显著优于 Whisper 系。
- faster-whisper turbo 在干净朗读 LibriSpeech 上优于 large-v3（1.884% vs 2.284%），但在更口语/多口音的 FLEURS 上反而略差（4.403% vs 3.991%），符合其蒸馏加速、泛化略降的定位。

### 4.2 日语

**FLEURS `ja_jp` test（650 句，2.36 h）**

| 模型 | CER% | 95% CI | SER% | 句完全正确率 | 速度参考 |
| --- | ---: | --- | ---: | ---: | ---: |
| **Cohere Transcribe 2.0 Q8_0** | **2.285** | 1.940–2.640 | 39.54 | 60.46 | 62x |
| **Haas-ja-v1.5 F16** | 3.942 | 3.525–4.352 | 61.38 | 38.62 | 74x |
| Haas-ja-v1.0 F16 | 4.181 | 3.760–4.569 | 64.62 | 35.38 | 73x |
| faster-whisper large-v3 | 4.503 | 4.076–4.910 | 63.85 | 36.15 | 16x |
| faster-whisper large-v3-turbo | 4.705 | 4.315–5.130 | 67.08 | 32.92 | 66x |
| Qwen3-ASR 1.7B Q8_0 | 5.333 | 4.859–5.813 | 69.85 | 30.15 | 42x |

**歌曲 LRC（「アイロニ」，70 句，246.9 s）**

| 模型 | CER% | 行覆盖率% | 完全命中 / 70 | 输出句数 |
| --- | ---: | ---: | ---: | ---: |
| **faster-whisper large-v3** | **8.9** | **92.9** | **44/70** | 54 |
| Cohere Transcribe 2.0 Q8_0 | 10.0 | 92.2 | 43/70 | 34 |
| faster-whisper large-v3-turbo | 10.9 | 91.3 | 40/70 | 57 |
| Haas-ja-v1.5 F16 | 13.1 | 89.8 | 37/70 | 48 |
| Haas-ja-v1.0 F16 | 15.6 | 88.1 | 34/70 | 40 |
| Qwen3-ASR 1.7B Q8_0 | 24.3 | 81.2 | 23/70 | 28 |

- FLEURS 日语偏正式朗读（Wikipedia 风格、拉丁专名与数字较多），Cohere 2.0 领先明显，剩余错误主要是把拉丁原词音译成片假名，被参考文本扣分；正文日语几乎不出错。
- 歌曲/演唱场景排序与朗读不同：Whisper 系更稳（large-v3 8.9% 第一），Cohere 10.0% 紧随其后且比 large-v3 快约 4 倍；Haas 系列对唱歌略弱；Qwen 唱歌最弱。

### 4.3 韩语

**FLEURS `ko_kr` test（382 句，1.33 h）**

| 模型 | CER% | 95% CI | 句完全正确率 | 词级 WER% | 速度参考 |
| --- | ---: | --- | ---: | ---: | ---: |
| **Cohere Transcribe 2.0 Q8_0** | **4.005** | 3.103–4.995 | 65.97 | **8.326** | 66x |
| Qwen3-ASR 1.7B Q8_0 | 4.497 | 3.569–5.501 | 58.64 | 10.403 | 36x |
| faster-whisper large-v3 | 4.768 | 3.807–5.801 | 58.90 | 13.279 | 28x |
| faster-whisper large-v3-turbo | 4.813 | 3.845–5.840 | 56.02 | 13.172 | 75x |

- Cohere 2.0 韩语第一（CER 4.01%、词级 WER 8.33%、句完全正确率 66.0%），对第二名 Qwen 有 0.49 个百分点 CER 优势。
- Whisper large-v3 与 turbo 在韩语上几乎同档（4.77 vs 4.81），turbo 的加速没有带来 CER 提升，但速度快约 2.7 倍；韩语首选仍是 Cohere 2.0。

### 4.4 Cohere Transcribe 2.0 F16 对照（未加入软件）

按同一流程补测 `cohere-transcribe-2-f16.gguf`（4.30 GB，对比 Q8_0 的 2.31 GB）：

| 指标 | Q8_0 | F16 | 差值（F16−Q8） | 95% CI |
| --- | ---: | ---: | ---: | --- |
| FLEURS 日语 CER% | 2.285 | 2.306 | +0.021pp | −0.018 ~ +0.071 |
| FLEURS 英语 WER% | 3.318 | 3.304 | −0.014pp | −0.083 ~ +0.041 |
| FLEURS 韩语 CER% | 4.005 | 3.999 | −0.006pp | −0.017 ~ 0.000 |
| 歌曲 LRC CER% | 10.0 | 10.0 | 0（输出完全一致：43/70、34 句） | — |

差异全部在噪声内（配对 bootstrap 95% CI 均跨 0），F16 体积约 1.9 倍、速度约 47–59x（慢于 Q8 的 60–66x）。**结论：不加入软件，继续保留 Q8_0。**

### 4.5 本轮测试后移除 / 未加入的 ASR 模型

| 模型 | FLEURS 日语 CER | 歌曲 CER | 处理与原因 |
| --- | ---: | ---: | --- |
| Cohere Transcribe 03-2026 旧基座 Q8 | 3.942% | — | 旧基座对照，证实日语微调 v0.1（4.175%）是旧基座水平；旧代际已全部移除，只保留 2.0 Q8_0 |
| Cohere ASR 日语微调 v0.1 Q8_0 | 4.175% | 26.9% | 旧基座社区微调，同音汉字错误多，明显落后 2.0 Q8_0，按要求移除 |
| Qwen3-ASR 1.7B 日语动画微调 Q8_0 | 6.604% | 24.1% | 精度不如常规版 Q8，按要求只保留常规版 Q8_0 |
| Qwen3-ASR 1.7B 通用 Q4_K | 7.192% | 31.4% | 同模型 Q4 精度明显低于 Q8，按要求移除 |
| ReazonSpeech NeMo v2 F16 | 6.947% | 24.3% | 日语精度与速度均不占优，按要求移除 |
| kotoba-whisper-v2.2 | 7.143% | 41.3% | Vokra GGUF 与官方 safetensors 逐张量一致（max\|diff\|=0），确认权重无问题；精度落后，按要求移除 |

<a id="mt"></a>
## 五、离线翻译详细结果

### 5.1 按语种完整成绩（chrF / BLEU，1012 句）

| 模型 | 日语→中文 | 英语→中文 | 韩语→中文 | 综合 chrF | 失败句 |
| --- | ---: | ---: | ---: | ---: | ---: |
| **PLaMo 3 Translate 8B Q6_K** | **30.00 / 35.02** | **38.46 / 44.46** | **31.01 / 35.33** | **33.16** | 0 |
| TranslateGemma 12B Q4_K_M | 29.35 / 34.18 | 36.84 / 42.94 | 30.49 / 34.85 | 32.23 | 0 |
| Hy-MT3 7B Q4_K_M | 28.04 / 32.72 | 37.16 / 43.73 | 29.06 / 33.88 | 31.42 | 1（英） |
| Qwen3.5 9B Q4_K_M | 27.07 / 31.23 | 35.60 / 41.42 | 28.50 / 32.53 | 30.39 | 0 |
| Hy-MT3 1.8B Q8_0 | 26.20 / 30.33 | 36.05 / 42.08 | 24.97 / 28.78 | 29.07 | 80（英 16 / 韩 64） |
| TranslateGemma 4B Q4_K_M | 25.70 / 29.38 | 32.88 / 38.04 | 26.74 / 30.39 | 28.44 | 0 |
| Sakura-14B v2.0beta1 Q6_K（已移除） | 27.66 / 31.66 | — | — | 27.66 | 0 |
| Sakura-14B v1.5 IQ4_XS | 26.65 / 30.73 | — | — | 26.65 | 0 |
| Sakura-14B v1.5 Q6_K（已移除） | 26.39 / 30.23 | — | — | 26.39 | 0 |
| Sakura-14B v2.0beta1 IQ4_XS | 27.55 / 31.70 | — | — | 27.55 | 0 |

**分语种排名（chrF）**

- **日语**：PLaMo 30.00 > TranslateGemma 12B 29.35 > Hy-MT3 7B 28.04 > Sakura v2 Q6_K 27.66 > Sakura v2 IQ4_XS 27.55 > Qwen3.5 27.07 > Sakura v1.5 IQ4_XS 26.65 > Sakura v1.5 Q6_K 26.39 > Hy-MT3 1.8B 26.20 > TranslateGemma 4B 25.70
- **英语**：PLaMo 38.46 > Hy-MT3 7B 37.16 > TranslateGemma 12B 36.84 > Hy-MT3 1.8B 36.05 > Qwen3.5 35.60 > TranslateGemma 4B 32.88
- **韩语**：PLaMo 31.01 > TranslateGemma 12B 30.49 > Hy-MT3 7B 29.06 > Qwen3.5 28.50 > TranslateGemma 4B 26.74 > Hy-MT3 1.8B 24.97

### 5.2 要点分析

1. **PLaMo 3 三项全胜且零失败**：翻译专用 PFML3 模型，长句、专名、数字处理稳定，日/英/韩全部第一；7.0 GB、速度 33.1% 属中档，综合性价比最好。
2. **Hy-MT3 7B 英语很强且体积小**：英语 37.16 仅次 PLaMo，5.1 GB，速度 42.7%；日语/韩语略低，适合英语为主或显存有限场景。
3. **TranslateGemma 12B 最均衡**：三项均第二或第三，比 4B 全面高 2.4–4.0 chrF；7.3 GB，是 PLaMo 的稳妥备选。
4. **Sakura v2 优于 v1.5，量化 IQ4_XS 基本无损**：v2 IQ4_XS 27.55 与 v2 Q6_K 27.66 仅差 0.11（句级配对 bootstrap 95% CI [-0.39, +0.26] 跨 0），体积从 12.1 GB 降到 8.2 GB；v1.5 IQ4_XS 26.65 也略高于 v1.5 Q6_K 26.39。软件最终只保留 v1.5/v2 两个 IQ4_XS。
5. **Hy-MT3 1.8B 只适合英语应急**：英语 36.05 接近 7B，但韩语 24.97 且韩语 64 句、英语 16 句直接失败，输出稳定性不足，不建议用于生产或长字幕。
6. **文档长度比**：各模型长度比 0.94–0.997，无严重扩写/截断；Sakura v1.5 偏短（0.952–0.958），PLaMo 0.963–0.978。

### 5.3 为什么与 2026-12-23 的对白/歌词横评排序不同？

此前本地横评（`MODEL_EVAL.md`）在 23 分 36 秒日语对白与 70 句歌词上测得 **Sakura 最好**；本次 FLORES 正式语料上 Sakura 落后约 2.5–6.8 chrF。原因有三类：

1. **语域和句长不同**：歌词/对白是短句口语（歌词源句平均 10.4 日文字、参考 8.6 中文字）；FLORES 是新闻/维基式书面长句（日语源句平均 56.3 字，37% 超过 60 字，专名、数字、修饰从句密集）。Sakura 是动画/Galgame 语料微调，离开对白域优势收窄属正常。
2. **标点计分口径不同**：Sakura v2 常输出半角 `, . ! ?` 与片假名中点「・」（测试中 1392 个半角标点，参考仅 23 个），sacreBLEU 把标点当普通字符计分；去掉标点重算后，Sakura v2 日语 27.66 → **29.78**，PLaMo 30.00 → 29.48，两者基本打平（v2 IQ4_XS 为 29.58）。v1.5 输出基本全角，受影响很小（26.39 → 26.50）。
3. **历史评测口径不同**：旧歌词 `bench_lyrics.py` 是「70 句译文/参考分别拼接成整段、NFKC 去标点空白、字符 1–3 gram」的自定义 chrF；本次使用标准 sacreBLEU chrF6 逐句匹配并保留标点，两者绝对值不可直接比较（同一批旧歌词译文改用新口径后分数整体下降，但 Sakura 仍居前二）。旧评测还开启 `contextNum=8` 上下文，本次 FLORES 统一 `contextNum=0`。

**结论**：正式书面/多语种场景选 **PLaMo 3 Translate 8B Q6_K** 更稳妥；动画对白、视觉小说、歌词等口语场景保留 **Sakura-14B v2.0beta1 IQ4_XS**，并建议用自己的片源做最终 A/B。

### 5.4 生成速度实测（单流，tok/s）

| 模型 | 绝对速度（tok/s） | 相对速度（最快=100%） | 备注 |
| --- | ---: | ---: | --- |
| Hy-MT3 1.8B Q8_0 | **239.3** | **100.0%** | 最快，但质量与稳定性不足 |
| TranslateGemma 4B Q4_K_M | 175.1 | 73.2% | 低显存备选 |
| Qwen3.5 9B Q4_K_M | 102.5 | 42.8% | 速度/质量折中 |
| Hy-MT3 7B Q4_K_M | 102.3 | 42.7% | 英语强 |
| PLaMo 3 Translate 8B Q6_K | 79.2 | 33.1% | 质量第一，中速 |
| TranslateGemma 12B Q4_K_M | 70.8 | 29.6% | 均衡稳定 |
| Sakura-14B v1.5 IQ4_XS | 70.5 | 29.5% | 对白域专精 |
| Sakura-14B v2.0beta1 IQ4_XS | 70.1 | 29.3% | 对白域专精，v2 更新 |

> tok/s 受各模型 tokenizer 影响（每 token 对应汉字数不同），只适合在同类模型间做相对速度参考；绝对速率仅适用于本机 RTX 4080 SUPER 16 GB 环境（`llama-server -np 1 -c 8192`），换显卡后数值会变化，但相对排名基本稳定。软件下载列表因此只显示「相对速度」百分比，不显示绝对 tok/s。

<a id="scenarios"></a>
## 六、按场景选型建议

### 6.1 ASR 选型

| 使用场景 | 首选模型 | 备选 | 说明 |
| --- | --- | --- | --- |
| 默认 / 日英韩混合使用 | **Cohere Transcribe 2.0 Q8_0** | Qwen3-ASR 1.7B Q8_0 | 综合最强：LibriSpeech 1.40%、日语 2.29%、韩语 4.01%，歌曲 10.0%；2.31 GB，速度 84.3% |
| 英语为主 / 要快 / 显存略紧 | **Qwen3-ASR 1.7B Q8_0** | Cohere Transcribe 2.0 Q8_0 | FLEURS 英语 3.18% 第一、LibriSpeech 1.63% 第二；2.51 GB，速度 56.3% |
| 日语正式语音 / 朗读 | **Cohere Transcribe 2.0 Q8_0** | Haas-ja-v1.5 F16 | Cohere 日语 CER 2.29% 断层领先；Haas v1.5 3.94% 是日语专精最佳 |
| 日语动画 / 对白 / 气声短句多 | **Haas-ja-v1.5 F16**（建议用自己片源与 Cohere A/B） | Cohere Transcribe 2.0 Q8_0 | 2026-12-23 对白横评 Haas 完整性最好（保留「うん」等短应答）；仅 1.24 GB，速度 100% |
| 歌曲 / 演唱 / 带伴奏 | **faster-whisper large-v3 F16** | Cohere 2.0 / faster-whisper turbo | 歌曲 CER 8.9% 第一、行覆盖 92.9%；但速度仅 22.3%，要快选 turbo（10.9%，88.8%）或 Cohere（10.0%，84.3%） |
| 长音频批量 / 实时性优先 / 低显存 | **faster-whisper large-v3-turbo F16** | Cohere Transcribe 2.0 Q8_0 | 仅 1.62 GB，相对速度 88.8%；已做无 VAD 吞句、幻听清理与复读压缩，适合长时间批量转写 |
| 韩语为主 | **Cohere Transcribe 2.0 Q8_0** | Qwen3-ASR 1.7B Q8_0 | Cohere 韩语 CER 4.01%、词级 WER 8.33%，均为第一 |
| 仅需日语且显存非常紧张 | **Haas-ja-v1.0 F16** | Haas-ja-v1.5 F16 | 1.23 GB，日语 4.18%，速度 98.4%；比 v1.5 略弱但同档 |

### 6.2 离线翻译选型

| 使用场景 | 首选模型 | 备选 | 说明 |
| --- | --- | --- | --- |
| 正式书面 / 新闻 / 维基 / 长句 / 多语种 | **PLaMo 3 Translate 8B Q6_K** | TranslateGemma 12B Q4_K_M | 日/英/韩三语全部第一（30.00 / 38.46 / 31.01），0 失败；7.0 GB，速度 33.1% |
| 英语为主 / 省显存 / 较快 | **Hy-MT3 7B Q4_K_M** | Qwen3.5 9B Q4_K_M | 英语 37.16 第二，5.1 GB，速度 42.7%；日/韩略低于 TG12 |
| 均衡稳定 / PLaMo 备选 | **TranslateGemma 12B Q4_K_M** | Hy-MT3 7B Q4_K_M | 三项 29.35 / 36.84 / 30.49，全面均衡，0 失败；7.3 GB |
| 动画 / 对白 / Galgame / 歌词 / 轻小说 | **Sakura-14B v2.0beta1 IQ4_XS** | Sakura-14B v1.5 IQ4_XS / PLaMo 3 | 口语域历史横评语义最自然、错译少；v2 比 v1.5 更强，8.2 GB；正式长句不占优，且注意半角标点风格 |
| 低显存（≤ 8 GB 可用）且质量可接受 | **TranslateGemma 4B Q4_K_M** | — | 2.5 GB，综合 28.44，0 失败，速度 73.2%；比 12B 低约 4 chrF，适合短句/低配机 |
| 极速 / 英语短句应急 | Hy-MT3 1.8B Q8_0（仅英语） | TranslateGemma 4B Q4_K_M | 239.3 tok/s 最快，但英/韩失败句多、韩语 24.97；不建议用于生产字幕，优先 TG4 |

### 6.3 推荐组合（听写 + 翻译）

| 使用场景 | 推荐组合 | 理由 |
| --- | --- | --- |
| 默认 / 多语种正式内容 | **Cohere Transcribe 2.0 Q8_0 + PLaMo 3 Translate 8B Q6_K** | 听写综合第一、翻译三语第一，均 0 失败/稳定，适合大多数视频与文档 |
| 日语动画 / 对白 / 视觉小说 | **Haas-ja-v1.5 F16 + Sakura-14B v2.0beta1 IQ4_XS** | Haas 保留对白短句与语气词，Sakura 对白域译文最自然；此即旧版验证组合的升级（v1.5→v2） |
| 日语歌曲 / 演唱 | **faster-whisper large-v3（或 turbo）+ Sakura-14B v2.0beta1 IQ4_XS** | large-v3 歌曲 CER 最低；turbo 可换速度；Sakura 对歌词/口语更自然 |
| 英语为主 | **Qwen3-ASR 1.7B Q8_0 + PLaMo 3 / Hy-MT3 7B** | Qwen FLEURS 英语第一；翻译按显存与质量选 PLaMo 或 Hy-MT3 7B |
| 显存紧张（如 8–12 GB） | **faster-whisper large-v3-turbo F16 + TranslateGemma 4B Q4_K_M**（或 Sakura v2 IQ4_XS） | 听写 1.62 GB、翻译 2.5 GB，显存占用最低；对白场景可保留 Sakura IQ4_XS 8.2 GB |
| 长音频批量 / 速度优先 | **faster-whisper large-v3-turbo F16 + Qwen3.5 9B Q4_K_M / Hy-MT3 7B** | 听写最快档、翻译速度约 43%，适合大批量处理；正式质量要求高仍建议 Cohere/PLaMo |

### 6.4 实测补充：Haas-ja-v1.5 + Sakura v2 与 Cohere 2.0（分句修复）+ PLaMo 3 对照（2027-01-01）

在同一部约 77 分钟日语口语对白片源（有效语音区间约 104–4709 s）上，对比旧版组合与新版组合的**端到端字幕结果**：

- **旧版组合**：Haas-ja-v1.5 F16 听写 + Sakura-14B v2.0beta1 IQ4_XS 翻译；
- **新版组合**：Cohere Transcribe 2.0 Q8_0 听写（关闭 `--split-on-punct`，按 JSON 词级时间戳重建句级字幕后送翻译）+ PLaMo 3 Translate 8B Q6_K 翻译。

| 指标 | 旧版（Haas v1.5 + Sakura v2） | 新版（Cohere 2.0 + PLaMo 3） |
| --- | ---: | ---: |
| 字幕条数 | 441 | 419 |
| 单字字幕 | 29（含「听 / 看 / 还 / 也 / 好」等断词残片） | **0** |
| ≤2 字字幕 | 111 | 143（绝大多数为「啊。」「嗯。」等语气词） |
| 平均字数 / 中位字数 | 5.6 / 5 | 5.4 / 5 |
| 中位字幕时长 | **1.04 s** | 1.36 s |
| >10 秒长字幕 | **1 条（最长 10.24 s）** | 7 条（最长 22.80 s） |
| 残留假名 / 失败句 / 非中文 | 0 / 0 / 2（含 `zzzz` 幻觉） | **0 / 0 / 0** |
| 字幕总时长（覆盖率） | 578.6 s（12.6%） | **853.4 s（18.5%）** |
| 与另一版不重叠的独有句 | 115 条（≥4 字 26 条） | 126 条（≥4 字 27 条） |

**观察与结论**

1. **新版听写/断句质量明显更健康**：单字字幕 29 → **0**；旧版把 `聞こえる?` 切成「听 / 得见吗?」两条，新版为完整「听得到吗？」；旧版的「啾 / 咕」类误译、`zzzz` 幻觉与单字残片在新版中消失，且无假名残留。
2. **新版保留的语音信息更完整**：字幕总覆盖时长约 853 s，比旧版 579 s 多约 47%；旧版漏掉较多短应答与语气词，但两边仍互有独有句（各约 115–126 条），并非新版单方面全包。
3. **翻译风格各有优劣**：旧版 Sakura v2 更口语、更懂语境（如「你可终于来了啊」比「终于来了呢」更自然；「不过，这才刚刚开始哦」比「但还没完呢」更顺）；新版 PLaMo 3 更简洁、直译，个别惯用语/委婉表达会按字面误译，且会把 Cohere 偶尔听岔的句子直接译出。
4. **新版时间轴偏松、语气词偏多**：新版中位时长 1.36 s，7 条超过 10 s、最长 22.8 s；纯语气词字幕约 127/419（30%），更像逐字稿。旧版时间轴更紧凑（中位 1.04 s、仅 1 条 >10 s），连续观看节奏更好。
5. **选型建议**：追求「完整、无碎片、可直接使用」→ 选新版 Cohere 2.0（含分句重建）+ PLaMo 3；追求「口语自然、像字幕组译文」→ 最佳组合是 **Cohere 2.0（新分句修复）听写 + Sakura-14B v2.0beta1 IQ4_XS 翻译**；若继续用 PLaMo 3，建议后续增加单条字幕最大时长限制，并补充对白上下文/惯用语提示以减少字面误译。

<a id="repro"></a>
## 七、可复现性、局限与数据说明

- **可复现**：评测脚本、逐句输出与分数 JSON 位于项目 `jobs/asr-bench/` 与 `jobs/mt-bench/`（`FINAL_REPORT.md`、`scores_*.json`、`mt_scores.json`、`translations/*.json`）。
- **未使用指标**：本机未安装 PyTorch/COMET，未计算 COMET/COMET-Kiwi 语义指标；采用 sacreBLEU chrF（主）+ BLEU（辅）并辅以逐句审读（样例见 §5 对应报告）。COMET 可能在同义改写上给出不同排序，后续可在装好 torch 后复用已保存译文补算。
- **局限**：
  1. FLORES 是正式书面语，不能完全代表动画对白、歌词、口语；本报告已在 §6 按场景给出不同推荐，口语域历史结论来自 2026-12-23 对白/歌词横评。
  2. 速度只在单机 RTX 4080 SUPER 16 GB 测得，受驱动、显存占用、并发影响；软件列表仅显示相对速度，避免误导。
  3. 量化噪声：同一模型不同量化（Q8/Q6_K/Q4_K_M/IQ4_XS）可能带来小幅波动；本报告已验证 Sakura v2 Q6_K 与 IQ4_XS 差异在噪声内、Cohere F16 与 Q8_0 差异在噪声内。
  4. 部分失败句（Hy-MT3 1.8B）按空输出计入分母，实际生产可用性比纸面分数更差。
- **版本记录**：本报告整合 2026-12-29 至 2027-01-01 的 ASR 评测（LibriSpeech、FLEURS 英/日/韩、歌曲 LRC、Cohere F16）与离线翻译评测（FLORES-200 日/英/韩，FLORES chrF/BLEU，单流生成速度），以及 2026-12-23 对白/歌词横评的语域结论。软件最终保留 6 个 ASR 与 8 个离线翻译模型。

---

*报告生成日期：2027-01-01 · 评测环境：RTX 4080 SUPER 16 GB / i7-14700KF / 32 GB RAM / Windows 11 · VoiceTransl 1.32*
