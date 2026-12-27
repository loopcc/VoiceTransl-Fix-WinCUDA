<p align="center">
	<img src="avatar.png" alt="Logo" width="160" />
</p>

<h1><p align='center' >VoiceTransl 聆译 · Windows CUDA 修复版</p></h1>
<div align=center><a href="https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases"><img src="https://img.shields.io/github/v/release/loopcc/VoiceTransl-Fix-WinCUDA?label=release" alt="release"/></a>   <img src="https://img.shields.io/github/release-date/loopcc/VoiceTransl-Fix-WinCUDA" alt="release date"/>   <img src="https://img.shields.io/github/license/loopcc/VoiceTransl-Fix-WinCUDA" alt="license"/></div>

<p align="center">简体中文 | <a href="README_EN.md">English</a></p>

> ### 当前版本 1.32 beta5
>
> 本仓库是 [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl) 的派生分支，**只提供 Windows CUDA 版**、**不附带模型权重**。
>
> 原版已有的功能（音视频 / SRT 输入、字幕输出、字典、世界书、视频下载、人声分离、视频总结等）全部保留，本页不再重复介绍；
> 这里只说明**相对原版做了哪些修复、新增与改进**。上游修复这些问题的节奏较慢，而它们会直接影响成片字幕质量，所以单独发版。
>
> 每项改动的根因、实测数据与验证过程见 **[FIX_NOTES.md](FIX_NOTES.md)**。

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
* 识别模型推荐列表扩充：Haas-ja v1.0 / v1.5、faster-whisper large-v3 / turbo、Qwen3-ASR 通用版与日文动画版，并标注各自擅长的语言。
* 听写句子长度新增默认勾选的**「沿用参数文件」**复选框：勾选时滑条置灰锁定，防止误触改坏 `--max-len`。

### 三、翻译模型与下载

* **新增 Sakura-14B-Qwen3 v2.0beta1 支持**（q6k / iq4xs），与 v1.5 一样可在下载菜单一键获取。
* **本地翻译模型扩展**：新增 Hy-MT3-1.8B / 7B、TranslateGemma-4B / 12B、Qwen3.5-9B（通用）。Hy-MT3 / TranslateGemma 自动补启动参数（`--no-jinja --chat-template gemma`、`-c 8192`）并自动切换简化 JSONL 提示词，避免原提示词下的空输出与格式污染；MADLAD / NLLB 因 llama.cpp 架构不支持未加入。
* **按整卡显存推荐本地模型组合**：Sakura 按显存选 q6k / iq4xs，Haas f16 + 对齐模型按显存选 f16 / q4。
* **模型设置页内联下载**：识别 / 对齐 / 离线模型下拉框旁直接「下载模型」，菜单显示文件大小、已下载标记，支持下载中途取消与字节数校验。
* **下载源与下载体验**：优先魔搭（ModelScope）国内源、hf-mirror 兜底（Sakura v2 暂无国内镜像，仅 hf-mirror）；下载对话框居中、随行数自适应高度、三行排版，显示实时速度与预估用时；VAD 下载日志每 2 秒报告进度 / 速度 / 预估用时。
* **本地翻译器与离线模型双向自动匹配**：选 Sakura 模型自动切 sakura 翻译器，选通用模型自动切 llamacpp；切换识别模型时后端自动匹配，加载配置时自动校正历史错配组合。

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

## 🔬 本地模型实测：听写 × 翻译组合横评（2026-12-23）

RTX 4080 SUPER 16 GB + **v1.32 beta3 安装版原样参数** 实跑：一首带中日对照 LRC 的日语歌曲（70 句）＋ 一段 23 分 36 秒的日语对白视频（无参考字幕）。完整方法、全表与样例见 **[MODEL_EVAL.md](MODEL_EVAL.md)**。

| 场景 | 最准听写模型 | 最准翻译模型 | 推荐组合 |
| --- | --- | --- | --- |
| 对白 / 语音 | Haas-ja-v1.5-f16（到其它模型平均 CER 12.3%，Whisper 14.4%） | Sakura-14B-Qwen3-v1.5 q6k / iq4xs | **Haas + Sakura** |
| 综艺 / 演唱 | Whisper-large-v3-turbo-F16（CER 12.1%，Haas-v1.5 13.1%） | Sakura-14B-Qwen3-v1.5 q6k / iq4xs | **Whisper + Sakura** |

- 翻译模型两场景排序一致：**Sakura q6k ≈ iq4xs（最准、最自然）> Hy-MT3-7B（略直译）> TranslateGemma-12B ≈ Qwen3.5-9B（错译偏多）**；显存紧张选 iq4xs。
- 对白场景 Whisper 的短板：漏「うん」等短句、并句、8 分钟处连续 10 条「ん」疑似静默幻觉；Qwen3-ASR 系词中切碎片、误听更多，单条字幕最长拖到 29.9 s。
- 样例（歌曲）：`情けない本当にな` → 参考「这样的自己真是丢人」→ Sakura「真是丢人啊」（Qwen3.5-9B 误译"真是可怜"）。
- 样例（对白）：`今日も学校に行かないつもりですか?` →「今天也不打算去学校吗？」；`ちょっとお坊ちゃん。` →「喂，少爷。」（Qwen3.5-9B 误译"稍微听话点，小和尚"）。

## 下载

到 [Releases](https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases/) 下载最新版 **`VoiceTransl-v1.32-beta5-win-cuda.zip`**（Windows CUDA，约 1.9 GB，不含模型权重），解压后运行 `VoiceTransl.exe` 即可；模型可在程序内「模型设置」页按显存推荐一键下载。使用前请确保已安装 NVIDIA 显卡驱动（CUDA 12）。

基本操作与原版一致（可参考 [视频教程](https://www.bilibili.com/video/BV12FjN6iEmz)）；通过 Agent 调用打包版命令行工具的技能说明见 [SKILL.md](SKILL.md)。

## 声明与致谢

本项目基于 [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl)（原作者 [shinnpuru](https://github.com/shinnpuru) 及贡献者 [MurthiNext](https://github.com/MurthiNext)、[chenflxs](https://github.com/chenflxs)），基于 [GalTransl](https://github.com/xd2333/GalTransl)，遵循 GPLv3 许可。

本软件仅供学习交流使用，不得用于商业用途。本软件不对任何使用者的行为负责，不保证翻译结果的准确性。使用本软件即代表您同意自行承担使用本软件的风险，包括但不限于版权风险、法律风险等。请遵守当地法律法规，不要使用本软件进行任何违法行为。
