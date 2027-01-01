<p align="center">
	<img src="avatar.png" alt="Logo" width="160" />
</p>

<h1><p align='center' >VoiceTransl 聆译 · Windows CUDA 修复版</p></h1>
<div align=center><a href="https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases"><img src="https://img.shields.io/github/v/release/loopcc/VoiceTransl-Fix-WinCUDA?label=release" alt="release"/></a>   <img src="https://img.shields.io/github/release-date/loopcc/VoiceTransl-Fix-WinCUDA" alt="release date"/>   <img src="https://img.shields.io/github/license/loopcc/VoiceTransl-Fix-WinCUDA" alt="license"/></div>

<p align="center">简体中文 | <a href="README_EN.md">English</a></p>

> ### 当前版本 1.32 正式版
>
> 本仓库是 [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl) 的派生分支，**只提供 Windows CUDA 版**、**不附带模型权重**。
>
> 原版已有的功能（音视频 / SRT 输入、字幕输出、字典、世界书、视频下载、人声分离、视频总结等）全部保留，本页不再重复介绍；
> 这里只说明**相对原版做了哪些修复、新增与改进**。上游修复这些问题的节奏较慢，而它们会直接影响成片字幕质量，所以单独发版。
>
> 每项改动的根因、实测数据与验证过程见 **[FIX_NOTES.md](FIX_NOTES.md)**。
>
> 本地模型评测完整报告（2027-01-01 最终版）：**[在线网页](https://loopcc.github.io/VoiceTransl-Fix-WinCUDA/model-evaluation.html)** · [Markdown 源文档](docs/MODEL_EVALUATION.md)

## 相对原版的更新与改进

### 一、修复原版的问题

| 原版问题 | 本分支的修复 |
| --- | --- |
| Sakura **Qwen3** 本地模型约 13% 的句子输出为空（`(Failed)原文`） | 翻译专用模型 + 关闭思考时不再注入 `enable_thinking: false` |
| 听写被切成 3 字碎片（旧配置遗留值 1~5 被换算成 `--max-len 9`） | 加载配置时把旧版遗留值归零，恢复按 `param.txt` 的 `--max-len` 执行 |
| 缺少 VAD 模型时联网下载失败，CrispASR 直接退出 | 发行包内置 `firered-vad.gguf`，缺失时自动从国内镜像补齐 |
| 个别文件编码异常（如 `gb18030`）直接打死整批任务 | 编码异常容错，永不中断批次 |
| Sakura-14B-Qwen3 **v2.0beta1** 沿用旧请求格式，整批复读上一批译文 | 按模型版本自动切换请求格式（v2 无 system prompt，前文按「原文+译文」成对） |
| Haas-ja-v1.5 官方 GGUF 布局与 CrispASR 不兼容，需手动转换 | 首次使用时自动转换为 CrispASR 兼容布局并缓存 |
| 串行模式下每个文件都重新加载一次 12 GB 翻译模型 | 整批共用一次加载；并新增显存自适应：听写前按显存余量自动让位翻译模型（16 / 20 GB 分时驻留，24 GB 以上且余量足够才常驻，避免拖慢听写） |

### 二、听写（ASR）

* **CrispASR 升级到 v0.8.60**（原版为 v0.8.28），支持 Haas-ja 系列模型。
* **内置并默认推荐 Haas-ja-v1.0 / v1.5 f16** 日文专用听写模型（600M，约 1.2 GB，走 parakeet 运行时），切换模型时后端自动跟随切换。
* **新增 faster-whisper（CTranslate2）听写引擎**：`faster-whisper-large-v3` 与 `faster-whisper-large-v3-turbo` 均为**针对性精调版**，不是直接套用原版 faster-whisper：
  * 固定关闭 Silero VAD（原版默认开启会吞掉持续气声 / 低语并并成几分钟长条，测试片源实测 938 条 → 451 条）；
  * 整窗静音幻听清理（30 秒套话），被幻听吞掉的真台词单独重解码恢复；
  * 1 秒级连续复读合并、单条字幕极端重复压缩（重复字词压到 ≤4 连）；
  * 模型统一放在 `crispasr/faster_whisper/models/`，模型设置页可一键从魔搭下载。
* **下线旧的 whisper.cpp ggml 听写路径**（`whisper-large-v3-*.gguf`，与 faster-whisper 同权重、纯属重复）；Haas / Qwen3-ASR 等其余听写模型保留。
* **多语种听写模型更新**：新增 **Cohere Transcribe 2.0 Q8_0**（14 语种，LibriSpeech 1.40%、FLEURS 日语 2.29%、韩语 4.01%，综合第一）与 **Qwen3-ASR 1.7B 常规版 Q8_0**（FLEURS 英语 3.18% 第一）；按要求移除旧 Cohere 代际/日语微调、Qwen 动画版与 Q4、ReazonSpeech、kotoba-whisper-v2.2，最终保留 6 个 ASR 模型（另含 Haas-ja v1.5/v1.0、faster-whisper large-v3/turbo）。
* **识别模型下载列表改为评测表格**：列顺序为 `下载状态 | 模型名称 | 大小 | 日语 | 英语 | 韩语 | 相对速度`，FLEURS 分数越低越好、每列最优绿色加粗；默认按日语评分升序，点击表头切换排序；左上角「默认按日语评分排序（越低越好）」可点击打开完整评测详情网页。
* **Cohere 句级字幕重建**：Cohere 后端会自动去掉 CrispASR 的 `--split-on-punct`（该选项会把日文连续词切成单字碎片），改用 `--output-json-full` 的词级时间戳按句末标点重建句级字幕；95 分钟测试片源源字幕单字条 81 → 0、≤2 字条 276 → 7，配合 PLaMo 全片翻译 0 失败、0 单字、0 残留假名。
* 识别模型下载列表：Cohere Transcribe 2.0 Q8_0、Qwen3-ASR 1.7B Q8_0、faster-whisper large-v3 / turbo、Haas-ja v1.0 / v1.5，并标注各自擅长的语言与评测分数。
* 听写句子长度新增默认勾选的**「沿用参数文件」**复选框：勾选时滑条置灰锁定，防止误触改坏 `--max-len`。

### 三、翻译模型与下载

* **新增 PLaMo 3 Translate 8B Q6_K 本地翻译**：走 PFML3 模板与 `/v1/completions` 的专用翻译后端 `plamo-v1.0`，llama.cpp 升级到 b13799 以支持 `plamo3` 架构；本地翻译器下拉新增「plamo（PLaMo 本地翻译模型）」。
* **新增 Sakura-14B-Qwen3 v2.0beta1 支持**（q6k / iq4xs）；评测后按要求精简：仅保留 **v1.5 IQ4_XS** 与 **v2.0beta1 IQ4_XS**，两个 Q6_K 因与 IQ4_XS 分数几乎一致且体积大 4 GB 已移除。
* **本地翻译模型扩展**：新增 Hy-MT3-1.8B / 7B、TranslateGemma-4B / 12B、Qwen3.5-9B（通用）。Hy-MT3 / TranslateGemma 自动补启动参数（`--no-jinja --chat-template gemma`、`-c 8192`）并自动切换简化 JSONL 提示词，避免原提示词下的空输出与格式污染；MADLAD / NLLB 因 llama.cpp 架构不支持未加入。
* **按整卡显存推荐本地模型组合**：Sakura 统一推荐 IQ4_XS（v1.5 / v2），Haas f16 + 对齐模型按显存选 f16 / q4。
* **翻译模型下载列表改为评测表格**：列顺序为 `下载状态 | 模型名称 | 大小 | 日语 | 英语 | 韩语 | 相对速度`，FLORES chrF 越高越好、每列最优绿色加粗；默认按日语评分降序，点击表头切换排序；左上角「默认按日语评分排序（越高越好）」可点击打开同一评测详情网页。
* **模型设置页内联下载**：识别 / 对齐 / 离线模型下拉框旁直接「下载模型」，菜单显示文件大小、已下载标记，支持下载中途取消与字节数校验。
* **下载源与下载体验**：优先魔搭（ModelScope）国内源、hf-mirror 兜底（Sakura v2 暂无国内镜像，仅 hf-mirror）；下载对话框居中、随行数自适应高度、三行排版，显示实时速度与预估用时；VAD 下载日志每 2 秒报告进度 / 速度 / 预估用时。
* **本地翻译器与离线模型双向自动匹配**：选 Sakura 模型自动切 sakura 翻译器，选 PLaMo 模型自动切 plamo，选通用模型自动切 llamacpp；切换识别模型时后端自动匹配，加载配置时自动校正历史错配组合。

### 四、字幕输出与任务处理

* **新增任务进度面板**：全局进度条 + 每个任务彩色进度条、当前任务标记，批次与单个任务均显示「已用时 / 总用时」；语音识别进度按 VAD 切片上报，翻译进度按句数上报；用时列按文案宽度自适应并右对齐。
* **默认单实例运行**，可在「输入输出」页勾选「允许同时运行多个实例（多开）」。
* **新增「翻译完成后不保存原始字幕文件」开关**（默认勾选）：译文写好后删除听写产出的原文 SRT；用户自己提供的 SRT、视频旁已有的同名 SRT 不受影响。
* **新增「以目标语言命名字幕文件」开关**：不勾选保持 `xxx.tg.srt`，勾选后 `xxx.zh.srt` / `xxx.ja.srt`（鼠标悬停显示当前示例名）；「输出目标」默认「目标」。
* 窗口标题栏显示版本号、当前阶段与总进度；「查看代码仓库」按钮指向本分支仓库。

### 五、界面与交互

* **4K 300% 缩放适配**：窗口按屏幕可用区域收紧、越界时居中回拉、窗口启动居中、默认字体兜底 14 px、进度行标签显式 14 px。
* **标题栏左侧 46 px 留白修复**（qfluentwidgets 硬编码偏移），应用图标与首个 Tab 文字左对齐。
* 输出选项区三列居中排布，「完成后自动关机」与「以目标语言命名字幕文件」位置对调。
* **关闭与最小化行为**：点 × 默认最小化到托盘（可开关；无托盘环境自动真退出）；点最小化按钮则按普通窗口留在任务栏。
* 进度条只显示「已用时 / 总用时」（阶段区间百分比反推的预估误差太大，已取消）。

---

## 六、本地模型评测（2027-01-01 最终版）

完整评测报告（测试环境、数据集与时长、指标口径、全部模型分数与分场景选型）：**[在线网页](https://loopcc.github.io/VoiceTransl-Fix-WinCUDA/model-evaluation.html)** · [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md)

测试环境：RTX 4080 SUPER 16 GB / Intel i7-14700KF / 32 GB RAM / Windows 11；ASR 用 LibriSpeech `test-clean`（2620 句，5.40 h）、FLEURS 英/日/韩 test（647 / 650 / 382 句，1.77 / 2.36 / 1.33 h）与歌曲 LRC（70 句，246.9 s）；翻译用 FLORES-200 devtest（日/英/韩→简体中文，各 1012 句，sacreBLEU chrF/BLEU）。

### 6.1 最终保留的 6 个 ASR 模型

| 模型 | 大小 | LibriSpeech WER | FLEURS 英 WER | FLEURS 日 CER | FLEURS 韩 CER | 歌曲 CER | 相对速度 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Cohere Transcribe 2.0 Q8_0** | 2.31 GB | **1.397%** | 3.318% | **2.285%** | **4.005%** | 10.0% | 84.3% |
| **Qwen3-ASR 1.7B Q8_0** | 2.51 GB | 1.629% | **3.181%** | 5.333% | 4.497% | 24.3% | 56.3% |
| **faster-whisper large-v3 F16** | 3.09 GB | 2.284% | 3.991% | 4.503% | 4.768% | **8.9%** | 22.3% |
| **faster-whisper large-v3-turbo F16** | 1.62 GB | 1.884% | 4.403% | 4.705% | 4.813% | 10.9% | 88.8% |
| **Haas-ja-v1.5 F16** | 1.24 GB | — | — | 3.942% | — | 13.1% | **100%** |
| **Haas-ja-v1.0 F16** | 1.23 GB | — | — | 4.181% | — | 15.6% | 98.4% |

### 6.2 最终保留的 8 个离线翻译模型（FLORES-200，日/英/韩 → 中）

| 模型 | 大小 | 日语 chrF / BLEU | 英语 chrF / BLEU | 韩语 chrF / BLEU | 综合 chrF | 相对速度 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **PLaMo 3 Translate 8B Q6_K** | 7.0 GB | **30.00 / 35.02** | **38.46 / 44.46** | **31.01 / 35.33** | **33.16** | 33.1% |
| **TranslateGemma 12B Q4_K_M** | 7.3 GB | 29.35 / 34.18 | 36.84 / 42.94 | 30.49 / 34.85 | 32.23 | 29.6% |
| **Hy-MT3 7B Q4_K_M** | 5.1 GB | 28.04 / 32.72 | 37.16 / 43.73 | 29.06 / 33.88 | 31.42 | 42.7% |
| **Qwen3.5 9B Q4_K_M** | 5.7 GB | 27.07 / 31.23 | 35.60 / 41.42 | 28.50 / 32.53 | 30.39 | 42.8% |
| **Sakura-14B v2.0beta1 IQ4_XS** | 8.2 GB | 27.55 / 31.70 | — | — | 27.55 | 29.3% |
| **Sakura-14B v1.5 IQ4_XS** | 8.2 GB | 26.65 / 30.73 | — | — | 26.65 | 29.5% |
| **Hy-MT3 1.8B Q8_0** | 1.9 GB | 26.20 / 30.33 | 36.05 / 42.08 | 24.97 / 28.78 | 29.07 | **100%** |
| **TranslateGemma 4B Q4_K_M** | 2.5 GB | 25.70 / 29.38 | 32.88 / 38.04 | 26.74 / 30.39 | 28.44 | 73.2% |

### 6.3 按场景选型（听写 + 翻译）

| 使用场景 | 推荐组合 | 说明 |
| --- | --- | --- |
| 默认 / 多语种正式内容 | **Cohere Transcribe 2.0 Q8_0 + PLaMo 3 Translate 8B Q6_K** | 听写综合第一（英/日/韩三项领先）；翻译三语 chrF 全部第一、0 失败 |
| 日语动画 / 对白 / 视觉小说 | **Haas-ja-v1.5 F16 + Sakura-14B v2.0beta1 IQ4_XS** | Haas 对白短句/语气词保留最好；Sakura 对白域译文最自然 |
| 日语歌曲 / 演唱 | **faster-whisper large-v3（或 turbo）+ Sakura-14B v2.0beta1 IQ4_XS** | large-v3 歌曲 CER 8.9% 最低；turbo 更快，CER 10.9% |
| 英语为主 | **Qwen3-ASR 1.7B Q8_0 + PLaMo 3 / Hy-MT3 7B** | Qwen FLEURS 英语 3.18% 第一；Hy-MT3 7B 英语 37.16 且仅 5.1 GB |
| 低显存 / 长音频批量 | **faster-whisper large-v3-turbo F16 + TranslateGemma 4B Q4_K_M（或 Sakura IQ4_XS）** | 听写 1.62 GB、相对速度 88.8%；翻译 2.5 GB，质量降一档但 0 失败 |

> 正式语料（FLORES）与口语语域（对白/歌词）排序不同，原因与详细数据见评测报告 §5.3；Sakura v2 在去掉标点口径下与 PLaMo 日语基本打平（29.78 vs 29.48）。
>
> **口语/对白/歌曲补充（2026-12-23，`MODEL_EVAL.md`）**：23 分 36 秒日语对白横评中 Haas-ja-v1.5 完整性最好，Sakura 译文最自然；歌曲横评中 Whisper large-v3-turbo CER 12.1% 最佳。完整方法与样例见 **[MODEL_EVAL.md](MODEL_EVAL.md)**。

## 下载

到 [Releases](https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases/) 下载最新版 **`VoiceTransl-v1.32-win-cuda.zip`** 与 **`VoiceTransl-v1.32-win-cuda-part2.zip`**（Windows CUDA，两包合计约 2.1 GB，不含模型权重；因 GitHub 单资产上限 2 GB 拆分为两包，请**解压到同一目录合并**后运行 `VoiceTransl.exe`）；模型可在程序内「模型设置」页按显存推荐一键下载。使用前请确保已安装 NVIDIA 显卡驱动（CUDA 12）。

基本操作与原版一致（可参考 [视频教程](https://www.bilibili.com/video/BV12FjN6iEmz)）；通过 Agent 调用打包版命令行工具的技能说明见 [SKILL.md](SKILL.md)。

## 声明与致谢

本项目基于 [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl)（原作者 [shinnpuru](https://github.com/shinnpuru) 及贡献者 [MurthiNext](https://github.com/MurthiNext)、[chenflxs](https://github.com/chenflxs)），基于 [GalTransl](https://github.com/xd2333/GalTransl)，遵循 GPLv3 许可。

本软件仅供学习交流使用，不得用于商业用途。本软件不对任何使用者的行为负责，不保证翻译结果的准确性。使用本软件即代表您同意自行承担使用本软件的风险，包括但不限于版权风险、法律风险等。请遵守当地法律法规，不要使用本软件进行任何违法行为。
