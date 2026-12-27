
<p align="center">
	<img src="avatar.png" alt="Logo" width="160" />
</p>

<h1><p align='center' >VoiceTransl 聆译</p></h1>
<div align=center><img src="https://img.shields.io/github/v/release/shinnpuru/VoiceTransl"/>   <img src="https://img.shields.io/github/release-date/shinnpuru/VoiceTransl"/>   <img src="https://img.shields.io/github/stars/shinnpuru/VoiceTransl"/></div>

<p align="center">简体中文 | <a href="README_EN.md">English</a></p>

> ### ⚠️ 这是修改分支，不是原版（当前版本 1.32 beta5）
>
> 本仓库是 [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl) 的派生分支，**只提供 Windows CUDA 版**、**不附带模型权重**。
>
> **主要改动**
> 1. 修复 Sakura **Qwen3** 本地模型约 13% 的句子输出为空（`(Failed)原文`）：翻译专模 + 关闭思考时不再注入 `enable_thinking: false`。
> 2. 修复听写被切成 3 字碎片：加载配置时把 1~5 的旧版遗留值归零，恢复按 `param.txt` 的 `--max-len`。
> 3. **CrispASR 升级到 v0.8.60**，内置并默认推荐 **Haas-ja-v1.0 f16** 日文专用听写模型（600M，1.2 GB；走 parakeet 运行时），
>    后端随模型自动切换；模型可国内直连 `hf-mirror.com` 下载。同时支持 **Haas-ja-v1.5** 官方 GGUF：
>    首次使用时自动转换为 CrispASR 兼容布局并缓存，无需手动转换。
> 4. 新增**任务进度面板**：全局进度条 + 每个任务彩色进度条、当前任务标记、批次与单个任务均显示「已用时 / 总用时」；
>    语音识别进度按 VAD 切片上报，翻译进度按句数上报。
> 5. 按整卡显存**自动推荐/一键下载**本地模型（Sakura 按显存选 q6k/iq4xs，Haas f16 + 对齐按显存选 f16/q4），
>    下载走 hf-mirror 优先、带字节数校验；ASR 前按显存余量自动让位翻译模型。
> 6. 内置 `firered-vad.gguf`（缺失时自动从国内镜像补齐）；新增「翻译完成后不保存原始字幕文件」开关（默认勾选）；
>    点击关闭默认最小化到托盘；**默认单实例运行**（可在「输入输出」页勾选「允许同时运行多个实例（多开）」）；
>    窗口标题显示当前阶段与总进度；编码异常永不中断批次；「查看代码仓库」按钮指向本分支仓库。
> 7. **新增 Sakura-14B-Qwen3 v2.0beta1 支持**（q6k / iq4xs）：v2 无 system prompt、前文须「原文+译文」成对，
>    旧请求格式会让它整批复读上一批译文；本分支按模型版本自动切换请求格式，下载菜单同步加入 v2 两项。
> 8. **字幕命名**：新增「以目标语言命名字幕文件」开关——不勾选保持 `xxx.tg.srt`，勾选后 `xxx.zh.srt` /
>    `xxx.ja.srt`（悬浮显示当前示例名）；「输出目标」默认「目标」。
> 9. **界面与交互**：听写句子长度新增默认勾选的「沿用参数文件」复选框（勾选时滑条变灰锁定，防止误触改坏
>    `--max-len`）；输出选项区三列居中排布，「完成后自动关机」与「以目标语言命名字幕文件」对调位置；
>    最小化按普通窗口留在任务栏（只有点 × 的托盘开关才会收进托盘）。
> 10. **下载体验**：模型下载对话框居中、随行数自适应高度、三行排版并显示实时速度与预估用时；VAD 下载日志每 2 秒
>     报进度/速度/预估用时；模型下载优先魔搭国内源（Sakura v2 暂无国内镜像，仅 hf-mirror）。
> 11. **进度面板**：子任务与总进度用时列按文案宽度自适应并右对齐，不再在右侧留大片空白；
>     进度条只显示「已用时 / 总用时」（阶段区间百分比反推的预估误差太大，已取消）。
> 12. **新增 faster-whisper（CTranslate2）听写引擎，且 `faster-whisper-large-v3` 与 `faster-whisper-large-v3-turbo` 都已经过针对性精调**：
>     模型放 `crispasr/faster_whisper/models/`，模型设置页可一键从魔搭下载；**不是直接套原版 faster-whisper**——
>     在 `fw_asr` worker 里固定关闭 Silero VAD（原版默认开启会吞掉持续气声/低语/气声并并成几分钟长条，测试片源 实测 938 条→451 条）、
>     增加整窗静音幻听清理（30s 套话）、被幻听吞掉的真台词独立重解码恢复、1s 级连续复读合并、单条极端重复压缩
>     （极端重复的字词压到 ≤4 连），默认即干净可用；实测更快、嘈杂带 BGM 素材覆盖更完整。
>     旧的 whisper.cpp ggml 听写路径（`whisper-large-v3-*.gguf`）因同权重、纯属重复已下线，Haas / Qwen3-ASR 等其余听写模型保留。
> 13. **4K 300% 缩放适配**：窗口按屏幕可用区域收紧、越界居中回拉、默认字体兜底 14px、进度行标签显式 14px；
>     标题栏左侧 46px 空白已消除（qfluentwidgets 硬编码偏移），应用图标与首个 Tab 文字左对齐。
>
> 详见 **[FIX_NOTES.md](FIX_NOTES.md)**（含根因、实测数据与模型下载地址/保存路径）。
> 之所以单独发分支：上游修复这些问题的节奏较慢，而它们会直接影响成片字幕质量。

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

---

VoiceTransl聆译是一站式离线AI视频字幕生成和翻译软件，支持Windows。从视频下载，音频提取，听写打轴，字幕翻译，视频合成，字幕总结各个环节为翻译者提供便利。本项目基于[Galtransl](https://github.com/xd2333/GalTransl)，采用GPLv3许可。

## 特色

* 支持多种翻译模型，包括在线模型（任意OpenAI兼容接口）和本地模型（Sakura、Galtransl及Ollama、Llamacpp）。
* 支持AMD/NVIDIA/Intel GPU加速，翻译引擎支持调整显存占用。
* 支持多种输入格式，包括音频、视频、SRT字幕。
* 支持多种输出格式，包括SRT字幕、LRC字幕。
* 支持多种语言，包括日语，英语，韩语，俄语，法语。
* 使用 faster-whisper（large-v3 / turbo）与 CrispASR 的 Haas-ja / Qwen3-ASR 听写模型生成带时间轴字幕（模型设置自动切换后端）。
* 支持VAD（语音活动检测），自动识别音频中的语音段落。
* 支持字典功能，可以自定义翻译字典，替换输入输出。
* 支持世界书/台本输入，可以自定义翻译参考资料。
* 支持从YouTube/Bilibili及媒体链接直接下载视频。
* 支持文件和链接批量处理，自动识别文件类型。
* 支持音频切分，字幕合并和视频合成。
* 支持视频总结，将视频内容总结为带时间轴简短的文本。
* 支持人声分离，将人声和伴奏分离，支持多种模型。

<div align=center><img src="title.jpg" alt="title" style="width:512px;"/></div>

## 在线镜像

打开即用的AI翻译，与配置环境说拜拜，推荐大家使用优云智算算力租赁平台。万卡4090 超多好玩免费的镜像给大家免费体验,高性价比算力租赁平台,上市公司ucloud旗下，专业有保障。点击链接直达[镜像地址](https://www.compshare.cn/images/compshareImage-16qc028dgfoh?referral_code=1RFfR2FQ2FyEVRJMyrOn5d&ytag=GPU_YY-GH_simple)，使用说明请看
[视频教程](https://b23.tv/qN9bDHi)。使用昕蒲邀请链接注册可得实名20增金+链接注册20+高校企业认证再得10，还可享95折，4090一小时只要1.98 ：[邀请链接](https://passport.compshare.cn/register?referral_code=1RFfR2FQ2FyEVRJMyrOn5d&ytag=simple_bilibili)

## 下载地址

下载最新版本的 [VoiceTransl 修复版](https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases/)（Windows CUDA，不含模型），解压后运行 `VoiceTransl.exe`。

## 使用说明

使用说明请见 [视频教程](https://www.bilibili.com/video/BV12FjN6iEmz)。

### 使用 Agent 完成听写与翻译

下载 [Agent 技能包 voicetransl-cli-skill.zip](https://github.com/shinnpuru/VoiceTransl/releases/download/v1.31/voicetransl-cli-skill.zip)，将其中的 `voicetransl-cli` 文件夹解压到 `%USERPROFILE%\.codex\skills\`，保留完整的 `scripts` 子目录。其他支持技能的 Agent 也可读取包内的 `SKILL.md`，按照其中的流程执行任务。

安装后，可以向 Agent 发送：

```text
使用 $voicetransl-cli，通过 F:\VoiceTransl 听写 D:\Media\sample.mp4，
将日语翻译为简体中文，导出原文、译文和双语 SRT 到 D:\Media\output。
```

Agent 会直接调用打包版中的 FFmpeg、CrispASR、翻译和人声分离等命令行工具，无需启动 GUI。技能包含音频提取、听写打轴、翻译、字幕导出、长音频分段合并和结果检查的完整流程；已有 SRT 可以直接翻译。

辅助脚本需要可用的 Python 3.10+，会检测并缓存已有解释器，后续任务直接复用，**不会每次创建 venv**。PyYAML 已随技能附带，普通本地听写翻译无需安装 Python 包；视频下载和摘要的额外依赖仅在缺失时安装一次。离线使用需准备相应模型，在线翻译需配置接口、模型和密钥。详细命令与环境配置见 [SKILL.md](SKILL.md)。

## 声明

本软件仅供学习交流使用，不得用于商业用途。本软件不对任何使用者的行为负责，不保证翻译结果的准确性。使用本软件即代表您同意自行承担使用本软件的风险，包括但不限于版权风险、法律风险等。请遵守当地法律法规，不要使用本软件进行任何违法行为。

## 贡献者

[shinnpuru](https://github.com/shinnpuru) [MurthiNext](https://github.com/MurthiNext) [chenflxs](https://github.com/chenflxs)

## 如果对你有帮助的话请给一个Star!

![Star History Chart](https://star-history.dera.page/svg?repos=shinnpuru/VoiceTransl&type=Date)
