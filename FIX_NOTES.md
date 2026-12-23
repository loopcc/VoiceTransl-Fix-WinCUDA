# VoiceTransl 修复版 — Sakura + Qwen3 空译文修复

> 本仓库是 [shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl) 的**修改分支**。
> **只提供 Windows CUDA 版**，**不附带任何模型权重**（下载地址见下方[模型](#模型下载与保存路径)）。
> 原项目为 GPL-3.0，本分支作为派生作品遵循同一许可证。
>
> **工作目录**：`E:\workspace\VoiceTransl\vt-final`。同级的 `..\README.md` 记着整个工作目录的
> 布局、构建命令、测试的已知环境性失败和一堆踩过的坑，动手前先看那份。

---

## 为什么单独开这个分支

上游修复该 bug 的节奏比较慢，而这个问题不像一般的"翻译得不好"——它会**整句整句地丢译文**，成片字幕大段变成日文原文，没法等。

所以从源码定位、修复、重新打包，单独发布一版。改动只有 14 行，**欢迎上游直接合并**，合并后本分支即完成使命。

---

## 一、修复了什么

### 总览：修复清单

| # | 问题 | 表现 | 状态 |
| --- | --- | --- | --- |
| 1 | Sakura Qwen3 输出空译文 | 约 13% 句子变成 `(Failed)原文` | ✅ 已修 |
| 2 | 听写被切成 3 字碎片 | 字幕变成「先輩気 / 持ちい / い」，翻译全乱、速度极慢、CrispASR 反复报行数不一致 | ✅ 已修 |
| 3 | VAD 模型缺失 | 每次运行都联网下载 `firered-vad.gguf`，失败时 CrispASR 直接退出（code 1） | ✅ 已内置 + 自动下载 |
| 4 | 原始字幕无法选择不留存 | 听写出的日文 `.srt` 一直堆在视频旁边 | ✅ 新增开关 |
| 5 | 一个字节打死整批 | 报 `'gb18030' codec can't decode byte 0x80`，43 个文件中止在第 38 个 | ✅ 已修 |
| 6 | 看不到任何进度 | 只有一行行日志，不知道哪个文件跑到哪一步 | ✅ 新增进度面板 |

> 第 2 项是「升级后才出现」的坑：`听写句子长度` 滑条在 v1.30 从不传给 CrispASR，历史保存值等于摆设；
> v1.31 起才真正生效，于是旧配置里的 `3` 被换算成 `--max-len 9`（3 个日文字），把字幕剁成碎片。
>
> 第 3 项导致 `[ERROR] CrispASR exited with code 1`：`crispasr/cache/` 里没有 VAD 模型时，CrispASR 会先尝试
> 从 HuggingFace 下载，网络不通就直接失败。本分支的发行包已内置该模型。

### 1.1 Sakura Qwen3 输出空译文

#### 现象

用本地 Sakura 模型（Qwen3 版）翻译日文字幕时，**约 13% 的句子**最后变成 `(Failed)原文`：

```
1
00:00:04,320 --> 00:00:06,160
(Failed)すっごい雨でしたね
```

一个 209 句的样本里挂掉 27 句。日志里堆满两类告警（共 302 次）：

```
[WARNING]...json:1~16]错误的输出：翻译结果行数 与 原文行数 不一致
[WARNING]...json:1]错误的输出：第1句空白
[ERROR]  ...json:1]单句循环重试5次出错，填充原文
```

翻不出来的句子有明显特征——**几乎全是极短句和拟声词**：`ん`、`あ`、`くっ`、`はっ`、`びしょびしょ`、`お疲れ様でした。`

#### 根因

`llama.cpp` 的日志暴露了真相：

```
prompt eval time = 33.72 ms / 1 tokens
      eval time =  0.00 ms / 1 tokens     ← 只生成 1 个 token 就停了
```

**模型第一个 token 就是 EOS**，也就是"什么都不想说"，返回空字符串。程序判定为空 → 重试 5 次 → 每次都是空 → 填回原文。

为什么会这样？链条是这样的：

1. `GalTransl/Thinking.py` 的 `thinking_body()` 对**本地 loopback 接口无条件**注入
   `chat_template_kwargs = {"enable_thinking": false}`（因为 GUI 的"思考模式"开关默认关闭）。
2. Qwen3 系的 chat template 在 `enable_thinking=false` 时，会在 assistant 头后面**预填一个空的 think 块**：

   ```jinja
   {{- '<|im_start|>assistant\n' }}
   {%- if enable_thinking is defined and enable_thinking is false %}
       {{- '<think>\n\n</think>\n\n' }}
   {%- endif %}
   ```

3. **Sakura 14B Qwen3 v1.5 是"直接出译文、不写思考块"的微调模型**。被塞了一个空的 `<think></think>` 之后，它认为"思考已经结束、没什么要输出"，于是立刻 EOS。

**为什么老版本没事**：以前用的 Sakura 是 Qwen2.5 系（`Sakura-14B-Qwen2.5-v1.0`），基座根本没有 thinking 这个概念，模板里也没有这个分支，`enable_thinking` 参数是空转的。换到 Qwen3 系之后才踩中。

#### 证据

同一批 16 句，同一个模型，只改这一个开关：

| 请求 | 结果 |
| --- | --- |
| `enable_thinking=false`（修复前） | 生成 **1 token**，返回 **0 行** ❌ |
| 不注入该参数（修复后） | 生成 **76 token**，返回 **16 行，全部正确** ✅ |

抓包也确认真实请求体里确实带着这个参数：

```json
"temperature":0.1,"top_p":0.8,"chat_template_kwargs":{"enable_thinking":false}
```

#### 代码改动

`GalTransl/Thinking.py`，只动 loopback 分支：

```python
NON_REASONING_MODEL_HINTS = ('sakura', 'galtransl', 'honyaku', 'translate-gemma')


def is_non_reasoning_finetune(model):
    name = str(model or '').lower()
    return any(hint in name for hint in NON_REASONING_MODEL_HINTS)


...
    if is_loopback_endpoint(endpoint):
        if not enabled and is_non_reasoning_finetune(model):
            return {}      # 翻译专模不注入该参数，交给服务端原生模板
        return {'chat_template_kwargs': {'enable_thinking': enabled}}
```

`tests/test_thinking_requests.py` 增加回归测试 `test_loopback_translation_finetune_skips_thinking_switch`。

#### 影响面

| 场景 | 行为 |
| --- | --- |
| 本地 Sakura / GalTransl 等翻译专模 + 关思考 | **不再注入参数**（修的就是这个）✅ |
| 本地 Sakura 等 + 开思考 | 不变，照旧注入 `true` |
| 本地 qwen3 等通用推理模型 + 关思考 | 不变，照旧注入 `false` |
| 远程 DeepSeek / 月之暗面 / 智谱 / 火山 / 硅基流动 / 阿里云 | 一行未动 |
| Ollama | 一行未动 |

只按**模型名**判断，不改变任何上游协议分支。

#### 验证

| 项目 | 结果 |
| --- | --- |
| 209 句完整样本（修复前） | 27 句 `(Failed)` ❌ |
| 209 句完整样本（修复后） | **0 句失败** ✅ |
| 单测 `tests/test_thinking_requests.py` | 3/3 通过 |
| 其它测试文件 | 通过（`test_headless_skill` 的报错是 PowerShell 输出编码问题，与本次改动无关，上游同样存在） |

修复后连原来完全翻不出来的都正常了：

```
ん              → 嗯
あ              → 啊
くっ            → 咕
はっ            → 哈
びしょびしょ      → 湿答答的
お疲れ様でした。   → 辛苦了。
```

---

### 1.2 听写被切成 3 字碎片（升级后「变慢、结果不对」的真凶）

#### 现象

升级后翻译变得极慢，译文也乱七八糟。日志里上千条：

```
[WARNING]...json:626~629]错误的输出：翻译结果行数 与 原文行数 不一致
```

同一个 41 分钟的视频，听写结果从 **209 段暴涨到 639 段**，字幕长这样：

```
1
00:00:42,070 --> 00:00:42,950
先輩気

2
00:00:43,030 --> 00:00:43,350
持ちい

3
00:00:43,350 --> 00:00:43,510
い

4
00:00:42,070 --> 00:00:43,990
ですか
```

「先輩気持ちいいですか」被劈成四段。翻译模型拿到这种碎片必然合并、漏行，
于是触发大量重试，既慢又错。**问题出在听写，不在翻译。**

#### 根因

`app.py` 的 `_build_crispasr_command()` 会按「听写句子长度」滑条拼 `--max-len`：

```python
bytes_per_char = 3 if language in ('ja', 'zh', 'ko') else ...
command = filtered + ['--max-len', str(int(max_chars) * bytes_per_char)]
```

日文按 UTF-8 每字 3 字节换算。配置里的 `asr_max_chars: 3` → `--max-len 9` → **每句最多 3 个字**。

这个滑条 **v1.30 及更早版本从不传给 CrispASR**（老日志里根本没有 `--max-len`），
所以历史保存的 `3` 一直是无害的摆设；v1.31 起它才真正生效，一升级就爆。

#### 实测

同一段 3 分钟音频，只改这一个参数：

| 参数 | 段数 | 输出样例 |
| --- | --- | --- |
| `--max-len 9` | 42 段 | `すっご` / `い固く` / `なった` ❌ |
| 不加 `--max-len` | 10 段 | `すっごい固くなった` ✅ |

#### 改动

加载配置时把 1~5 这种「旧版遗留、语义上不可能是有意设置」的值归零，恢复「沿用参数文件」：

```python
saved_max_chars = int(gui_settings.get('asr_max_chars', 0) or 0)
if 0 < saved_max_chars <= 5:
    saved_max_chars = 0
self.asr_length_slider.setValue(saved_max_chars)
```

> 建议：这个滑条保持 **0（沿用参数文件）**。真要限制，也别低于 20 字，否则会切断句子。

### 1.3 VAD 模型缺失导致 CrispASR 直接退出

#### 现象

第二个视频直接失败：

```
[crispasr] crispasar[vad]: downloading https://huggingface.co/cstr/firered-vad-GGUF/resolve/main/firered-vad.gguf
[crispasr] crispasr: WinHTTP failed, falling back...
[ERROR] CrispASR exited with code 1
```

#### 根因

`_internal/crispasr/cache/` 下没有 `firered-vad.gguf`。CrispASR 启用 `--vad --vad-model firered` 时会先尝试下载，
本机网络不通就直接退出。

#### 改动

发行包已内置 `crispasr/cache/firered-vad.gguf`（2.3 MB，来自
[cstr/firered-vad-GGUF](https://huggingface.co/cstr/firered-vad-GGUF)），开箱即用，不再联网。

同时补回上游的「缺失即自动下载」行为，但换了顺序和通道：

| 顺序 | 源 | 连接方式 |
| --- | --- | --- |
| 1 | `hf-mirror.com/cstr/firered-vad-GGUF` | 直连（挂系统代理时国内镜像反而握手超时） |
| 2 | 同上 | 走系统代理 |
| 3 | `huggingface.co/...` | 走系统代理 |
| 4 | 同上 | 直连 |

- 先写 `.part` 再原子替换，中途失败不会留下半个 gguf 骗过后续检查
- 只有 crispasr 本体存在时才触发下载（否则 `_build_crispasr_command` 会给出更准确的报错）
- 4 个通道全失败时抛出带手动地址的错误，而不是让 CrispASR 静默 `exit(1)`
- 可用环境变量 `VOICETRANSL_VAD_URL` 覆盖首选地址（内网自建镜像）
- 「模型设置 → 语音模型 → 测试听写」也会先补模型，不再单独踩坑

实测（本机挂 v2rayN，系统代理可用但会劫持 HF 直连）：

```
[INFO] 正在从 hf-mirror.com（直连） 下载 VAD 权重（第 1/4 个源）…
[INFO] VAD 权重已就绪：...\crispasr\cache\firered-vad.gguf     # 2357952 bytes
```

### 1.5 一个字节打死整批：`gb18030` 报错是假象

#### 现象

跑到第 38 个文件时整批中止：

```
[crispasr] [00:17:07.810 --> 00:17:15.890]  びちゃびちゃビュービュー
[ERROR] 'gb18030' codec can't decode byte 0x80 in position 44: illegal multibyte sequence
```

听写明明是成功的（`transcribed 1478.9s audio in 56.78s`），日志里 207 条字幕都打出来了。

#### 根因

两个独立问题叠在一起：

1. **CrispASR 偶尔会在字符中间停下**，把 `ー`（`E3 83 BC`）只写出前两个字节 `E3 83`。
   生成的 `xxx.16k.srt` 因此不是合法 UTF-8——但文件其余部分完好，只坏了这一处。
2. **`input_utils.read_subtitle_text()` 的回退链是致命的**：

   ```python
   try:
       return data.decode('utf-8-sig')
   except UnicodeDecodeError:
       return data.decode('gb18030')      # ← 在这里炸
   ```

   日文字幕里满地都是 `…`（U+2026 = `E2 80 A6`），而 `0x80` 不是合法的 GB18030 尾字节。
   所以**只要文件有任何一处 UTF-8 瑕疵，回退必然在第一条字幕的省略号处失败**，
   报错位置永远是 `position 44`，跟真正的坏点（偏移 14833）毫无关系。

   这条异常一路抛到 `error_handler`，直接终止整个批处理。

同一个坑还有第二处：`_decode_subprocess_line()` 用 `utf-8 → gbk → latin-1` 试探，
而 **latin-1 永远不会失败**，于是被管道切断的那一行整行变成 `ã?ã?«ã?ã?` 乱码写进日志。

#### 关键结论：重跑没用

用同一份 `.16k.wav` 加完全相同的参数重跑 CrispASR，输出 **21473 字节，与第一次逐字节相同**，
截断位置也相同。也就是说这个文件在旧流程下 **100% 会失败**，不是偶发。

#### 改动

`input_utils.py` 重写解码层，任何分支都只返回文本、不抛异常：

```
utf-16 BOM → utf-8-sig → utf-8（按行裁掉行尾残缺字节）→ gb18030 → gbk → cp932 → big5 → utf-8/replace
```

- `_repair_utf8_line()`：只有错误位置落在**行尾 4 字节内**才裁，正文中间的损坏不动，交给后面编码试探
- `looks_double_encoded()`：靠 C1 控制符（`\x80-\x9f`）识别 `ã?ã?«` 这类二次编码并还原，
  正常日文/中文不会被误判（有回归测试卡住）
- `decode_stream_line()` 换成同一套逻辑，日志里不再出现 `ã?ã?«`
- `rewrite_as_utf8()`：听写产出复制到视频旁边后**就地修成合法 UTF-8**，留下的文件本身也是干净的
- 修过的地方会在日志里留一行 `[WARNING] ... 的 UTF-8 字节被截断，已自动修复`

#### 验证

用出问题的那个文件（`KAVR-483.PART3_8K.16k.srt`，21473 字节）跑新解码：

```
原坏文件 -> utf-8 修复行数 1
块数 207
第142块: なにきひゅるるれるれりゅるるぅ!びちゃびちゃビュービュー
含替换符 0
```

207 条字幕一条不少，只掉了那半个字符。

### 1.6 新增：任务进度面板（全确定进度，无跑马灯）

常驻在「实时输出信息」上方，切换标签页不消失；**没有任何任务时整块自动隐藏**，不占地方。
列表按任务数伸缩，最多显示 6 行，超出滚动。

```
总进度 2/6  [====================--------------------------]  43%
        KAVR-483.PART1_8K.mp4  已完成   [======================]  100%  2分14秒
        KAVR-483.PART2_8K.mp4  失败     [===========-----------]   41%    38秒
当前任务：KAVR-483.PART3_8K.mp4  语音识别 [========--------------]   27%
        KAVR-484.PART1_8K.mp4  翻译中   [==================----]   78%
        KAVR-484.PART2_8K.mp4  排队中   [===============-------]   50%
        KIWVR-538-1.mp4        等待     [                      ]    0%
```

- 顶部**只有一条全局进度**；正在跑的那条任务在文件名前用<span style="color:red">「当前任务：」红字</span>标出
  （列宽固定占位，不会因为有没有标记而让各行错位）
- 每条任务结束（已完成/失败/已取消/已跳过）后在右侧显示**本条用时**
- 「当前任务：」标记不能用 `setVisible` 切换：父窗口未显示时 `isVisible()` 恒为 False，
  判断会失效（第一版就这么翻车的，4 行同时亮红）。现在改成常驻固定宽度、只切文本。

**每一段进度都来自真实信号，不做假动画：**

| 状态 | 颜色 | 进度来源 |
| --- | --- | --- |
| 等待 | 灰 `#8C9099` | 0%，还没轮到 |
| 准备中 | 蓝 `#2E9BFF` | 0~1%，读文件/已有 SRT |
| 提取音频 | 蓝 `#2E9BFF` | 1~5% |
| 语音识别 | 紫 `#7C4DFF` | **5~50%，来自 CrispASR 的 `--print-progress`** |
| 排队中 | 石板 `#6B7A8F` | 50%，已提交、等翻译线程空位 |
| 启动翻译 | 深橙 `#D9822B` | 50~51%，translate 子进程启动中 |
| 翻译中 | 橙 `#FF9F0A` | **51~95%，来自 `VOICETRANSL_PROGRESS` 的真实句数** |
| 生成字幕 | 青 `#00B8A9` | 95~100% |
| 已完成 | 绿 `#22C55E` | 100% |
| 失败 | 红 `#EF4444` | **冻结在失败那一刻的百分比** |
| 已取消 | 灰 `#A8A8A8` | **冻结在点取消那一刻的百分比** |
| 已跳过 | 浅灰 `#9AA0A6` | 100% |

**语音识别的真实进度**：给 CrispASR 命令补上 `--print-progress`（`_build_crispasr_command()`
里按需追加，参数模板里写了就不重复加），它按 VAD 切片输出

```
crispasr: progress =  42% (10/24 slices)
```

`_stream_proc_to_queue()` 的 `on_line` 回调解析后**把这一行吃掉**，不再刷进日志框。

**取消不再留着跑马灯**：`request_stop()` 发 `{'ev':'cancelled'}`，`MainWindow.cancel_task()` 里
**同时直接调用一次 `progress_board.apply()`**——因为进度事件原来和日志挤在同一个 10000 条上限的队列里，
`stop()` 末尾的 `drain_all()` 会把整个队列清空，取消事件就这么被吞掉了，界面停在「翻译中」一动不动。
现在两条路都走：取消瞬间由 GUI 线程直接刷（不依赖队列），工作线程发的那条也保留。

同一处还有第二个坑：日志队列满了会丢**最旧**的消息，ASR 每片一行日志很容易把队列顶满，
取消事件刚入队就被挤掉。所以进度事件改成走 `UIMessageQueue._progress_queue`（无上限、独立），
`drain_all()` 只清日志队列，`drain_progress()` 单独取进度。回归测试：
`test_progress_events_survive_drain_all`。

取消时的数字也修正了：「已完成」只算真正做完的（已完成/已跳过），取消的任务按它冻结的百分比计入进度条，
所以点取消后条形图停在原处（例：3 个任务都在 40% 被取消 → 总进度停 40%，标签 0/3），
不会再跳到 100% 假装跑完了。

其他细节：

- 阶段区间集中在 `TASK_STAGE_RANGES`，`_stage_percent(stage, fraction)` 负责换算，保证同任务内单调不回退；
  有测试卡住区间不重叠、不留空
- **全局进度**把进行中任务按自身百分比折算进去，所以是连续推进而不是一格一格跳
- 事件走 `UIMessageQueue.put_progress()`，**不写日志文件**，不会把 `log.log` 刷爆
- 出错时 `error_handler` 会把当前那条任务标红

**标题栏跟面板同一句话**：`TaskProgressBoard.title_text()` 生成
`正在翻译 SAVR-316-1.mp4（总进度 0/4）`，通过 `titleChanged` 信号送给 `MainWindow._refresh_window_title()`；
其中「总进度」用的就是面板上那个常量（`progress_global_label`），所以两边数字必然一致。
批次取消后标题显示「任务已取消（总进度 4/4）」，不会误报「任务已全部结束」。
没有任务时面板隐藏，标题退回裸 `VoiceTransl`；批次运行期间的普通状态消息不再抢标题
（`status` 信号先问面板要不要接管）。

### 1.8 点 × 收回托盘（原来直接退出）

#### 现象

「以前点 X 是最小化，现在直接退出了。」

#### 结论：不是设置问题，代码里本来就没有这个分支

`closeEvent()` 只做了三件事：存配置、停定时器清子进程、`event.accept()`——无条件退出。
上游 11/26 的版本逐字节比对过，**完全一致**，所以也不是本分支删掉的。
（容易记混的是标题栏的「最小化」按钮：那个确实会收进托盘，走的是 `changeEvent`。）

#### 改动

补回「点 × 收进托盘」，并且做成**可关的开关**：

- 位置：**工作台 → 输入输出**，和「完成后自动关机」同一行
- 默认：**勾选**（`close_to_tray: true`）
- 勾选时点 ×：`save_config()` 落盘 → `hide()` → 托盘气泡提示「程序仍在后台运行」→ `event.ignore()`，
  定时器与正在跑的任务都不受影响
- 真退出走托盘右键菜单「退出」→ `quit_from_tray()` 置 `_force_quit` 再 `close()`，
  复用原来的 `_exit_application()`（停定时器、`shutdown_children()`、关本地模型）
- 系统没有托盘（`QSystemTrayIcon.isSystemTrayAvailable()` 为假，`tray_icon` 是 None）时**一律真退出**，
  避免出现"窗口没了但进程还在、又无法唤回"的死局

#### 验证

```
托盘可用: True
开关默认: True
勾选时 close() 后 visible=False, _force_quit=False, 定时器仍在=True    ← 只是藏起来
取消勾选后 close() 后 visible=False, 定时器仍在=False                 ← 走了真退出
```

### 1.9 按显存自动推荐并下载本地模型

首次启动（或模型缺失）时按**整卡显存**决定用哪套本地模型，用户点「是」就自动下载并写好配置。

#### 模型目录与国内下载源

| key | 文件 | 体积 | 整卡门槛 | 源仓库（hf-mirror 优先，官方 HF 兜底） |
| --- | --- | --- | --- | --- |
| `sakura-q6k` | sakura-14b-qwen3-v1.5-q6k.gguf | 12.1 GB | ≥ 16 GB | `SakuraLLM/Sakura-14B-Qwen3-v1.5-GGUF` |
| `sakura-iq4xs` | sakura-14b-qwen3-v1.5-iq4xs.gguf | 8.2 GB | ≥ 11 GB | 同上 |
| `asr-q8` | qwen3-asr-1.7b-ja-anime-q8_0.gguf | 2.5 GB | ≥ 13 GB | `cstr/qwen3-asr-1.7b-ja-anime-GGUF` |
| `asr-q4` | qwen3-asr-1.7b-ja-anime-q4_k.gguf | 1.5 GB | — | 同上 |
| `aligner-f16` | qwen3-forced-aligner-0.6b-f16.gguf | 1.8 GB | ≥ 13 GB | `cstr/qwen3-forced-aligner-0.6b-GGUF` |
| `aligner-q4` | qwen3-forced-aligner-0.6b-q4_k.gguf | 0.5 GB | — | 同上 |
| `vad` | firered-vad.gguf | 2.3 MB | — | `cstr/firered-vad-GGUF` |

全部链接用 `curl -r 0-0` 实测 206，`X-Linked-Size` 与本地文件逐字节一致。

#### 推荐规则（`recommend_local_models`）

```
整卡 ≥ 16 GB  → 翻译 sakura-q6k（实测占 15.0 GB）
整卡 ≥ 11 GB  → 翻译 sakura-iq4xs（实测占 10.3 GB）
都不满足      → 返回 None，提示用户自备文件（不再盲目下载 12 GB）
整卡 ≥ 13 GB  → 听写 asr-q8 + 对齐 aligner-f16
否则          → asr-q4 + aligner-q4（长音频对齐峰值 12.4 GB，小卡必须降）
```

#### 交互

- 启动 1.2 秒后 `_check_local_models()`：**只在本地翻译模式下**才检查，在线模式不打扰
- 模型齐备且当前选中项真实存在 → **静默返回**，绝不覆盖用户手选的模型
- 缺文件 → 弹框列出「· 模型名　体积」，给出总下载量，默认「是」
- 确认后 `QProgressDialog` 显示总进度（跨文件，按已下字节折算），下载线程 `_LocalModelSetupThread`
- 完成后刷新三个下拉框、切到 local 模式并选中 Sakura、`save_config()`
- 显存装不下 → 一次性提示「请自备这些文件」并列出应放路径

#### 踩到的坑

- **截断校验**：`_download_to()` 只判断「>128 KB」，12 GB 的模型下到一半被打断也会被当成完整文件。
  `download_catalog_model()` 下载后按 `bytes` 校验，偏差 >1% 直接删掉重试下一个源。
- 自动配置会覆盖用户选择，所以加了 `_current_selection_usable()`：三个下拉框指向的文件都真实存在才不动手。

### 1.7 速度：串行模式下每个文件都重载一次 12 GB 大模型

#### 现象

`max_concurrent = 0`（工具提示原文推荐本地模型用 0）时，每个文件翻译前后各一次：

```
[INFO] 正在启动共享本地模型，端口 8989...
[INFO] 共享本地模型已就绪，端口 8989
...翻译...
[INFO] 正在停止共享本地模型...
```

#### 根因

`ConcurrentTranslationPool.submit()` 的串行分支里，翻译完就调用 `_stop_shared_local_model()`，
下一个文件进来又 `_start_local_model()`。Sakura 14B q6k 是 **12.1 GB**，每加载一次都要
从磁盘读一遍再塞进显存，纯等待。

#### 改动

串行分支不再逐文件停止模型，整批共用一份，批次结束由 `stop()` 统一关闭（它本来就会调用
`_stop_shared_local_model()`）。并发模式本来就在 `start()` 里只加载一次，未受影响。

#### 效果

43 个文件按每个省一次模型加载算，省下 10 分钟以上。**精度完全不变**：模型、量化、采样参数、
请求内容一个字都没动，只是改加载时机。

> 想再快就工作台把「翻译线程数」设成 **1**：那样走并发分支，听写与翻译能流水线重叠
> （`_serial_mode` 只在 `<= 0` 时为真）。工具提示文案已同步改掉，不再推荐 0。

#### 模型常驻的代价：显存（16 GB 卡实测）

常驻和「听写时模型在不在 GPU 上」是同一个问题的两面。实测（RTX 4080 SUPER 16 GB）：

| 组合 | 显存占用 | 听写速度 |
| --- | --- | --- |
| 只有 CrispASR | 约 5 GB | **48.5x 实时**（2115.7s 音频 / 43.6s） |
| Sakura q6k 常驻 + CrispASR 挤进来 | 15.5 GB，只剩约 490 MiB | **32.0x 实时**（2716.9s 音频 / 84.8s） |

Sakura 14B q6k 一套（权重 11.29 GB + KV 约 2.7 GB + 计算缓冲，`n_slots=4 / n_ctx_slot=18688`）
就要 **15.0 GB**，16 GB 卡上根本容不下 ASR 再进来，只能靠 VMM 往共享内存溢出——能跑，但白掉 34% 速度,
比省下的模型加载时间还贵。

所以加了**显存自适应**：`_release_translation_model_for_asr()` 在 CrispASR 启动前查一次
`nvidia-smi`，不够就让 `_stop_shared_local_model()` 先腾地方（下个文件翻译时会自动重新加载）。

**门槛不能按权重大小估**。第二轮观测（3421.8s 的单个文件）拍到的真实曲线是：

```
听写刚开始（q8 权重加载完）   3.7 GB
对齐器工作阶段               12.4 GB   ← 峰值，远超「权重 2.3 + 对齐 1.7」
翻译（Sakura q6k）           15.1 GB
```

对齐缓冲随**词量**线性增长，跟模型体积没多大关系，按 5.4 GB 估会让 20/24 GB 的卡误判为「放得下」然后 OOM。
最终门槛取实测口径：

```python
COEXIST_NEED_MB = 14000          # 对齐阶段实测峰值 12.4 GB + 余量
if total < 24000: need = total   # 16/20 GB 一律分时驻留
if free >= need: 保持常驻
```

结果：16/20 GB 自动退回「分时驻留」，24 GB 以上且余量 14 GB 才保持整批常驻。

### 1.4 新增：翻译完成后不保存原始字幕文件

听写会把日文 `.srt` 写在视频旁边，翻译完其实没用，但会越堆越多。现在给了一个开关：

- 位置：**工作台 → 字幕输出**，`文件格式` 下方
- 默认：**已勾选**（不保存）
- 勾选时：译文 `.tg.srt` 写好后删除听写产出的日文 `.srt`
- 安全策略：**你自己提供的 SRT 输入永远不会被删除**；视频旁边已存在的同名 SRT 也视为你的文件，保留

三种情况实测：

| 场景 | 原文 `.srt` | 译文 `.tg.srt` |
| --- | --- | --- |
| 默认（勾选不保存） | 删除 | 保留 |
| 取消勾选 | 保留 | 保留 |
| 勾选，但 SRT 是用户提供的 | 保留 | 保留 |

### 1.10 支持 Haas-ja-v1.0 日文专用识别模型（CrispASR 升到 0.8.60）

#### 现象

用户把 `haas-ja-v1.0-f16.gguf`（1.23 GB，third-intelligence/Haas-ja-v1.0 的 f16 GGUF）放进
`_internal\crispasr\` 后，旧安装版无法使用：后端下拉框里没有 `haas`，选 `qwen3-1.7b` 会直接崩。

#### 根因

1. 随包发布的 CrispASR 是 **v0.8.28**（2026-08-10），Haas-ja 集成提交
   （`feat(haas): integrate Haas-ja-v1.0 with KDA predictor into parakeet runtime (#561)`）
   2026-10-30 才合入，官方文档写明 `Haas support shipped in v0.8.50`，旧二进制完全不认这个 arch。
2. Haas 走的是 **parakeet 运行时**（FastConformer encoder + Kimi Delta Attention predictor + TDT
   joint），`crispasr.exe --list-backends-json` 不会单列 `haas`（0.8.60 仍然只广告
   `parakeet`/`qwen3-1.7b` 等），但命令行接受 `--backend haas`（官方别名，也接受 `haas-ja`/`haas-asr`），
   不写后端时也能从 GGUF `general.architecture=haas` 自动识别（日志打印 auto-detected 'parakeet'）。
3. 模型与后端错配时 CrispASR **不会温和报错**：`--backend qwen3-1.7b -m haas-ja-v1.0-f16.gguf`
   报一串 `required tensor ... not found in GGUF` 后 `exit 139`（访问冲突）。

#### 证据

- `crispasr.exe --version`：`0.8.28 / git 99e990ae / 2026-08-10` → 升级后 `0.8.60 / git fdbbb53c / 2026-12-15`
- 上游 GitHub API：v0.8.60 是当前最新 release（2026-12-15 发布），最早含 haas 的标签是 v0.8.50+；
  相关修复 `#605`（长音频 30s 切块 + 字节回退丢罕见汉字）在 v0.8.55
- 0.8.60 实测 `assets/offline_model_test/ja.mp3`（6.8 s）：
  - `--backend haas -m haas-ja-v1.0-f16.gguf` → `transcribed 6.8s audio in 0.18s (37.4x realtime)`，
    SRT 为「これは音声認識モデルが正しく動作するか確認するためのテスト音声です」
  - 带 `--vad --vad-model firered --aligner-model ... --force-aligner --split-on-punct` 的完整项目模板
    同样 exit 0，输出带标点
  - `--backend parakeet` 也可用（日志显示实际就是 parakeet 运行时）
  - `--backend qwen3-1.7b` + haas 模型 → exit 139

#### 改动

- **运行时**：用 v0.8.60 的 Windows CUDA 包替换 `_internal\crispasr\` 下的
  `crispasr.exe / crispasr.dll / whisper.dll / crispasr-quantize.exe / ggml*.dll`；
  `cublas64_12.dll / cublasLt64_12.dll / cudart64_12.dll` 经 zip CRC32 比对与 0.8.60 逐字节相同，保留原文件。
  旧 0.8.28 二进制备份在 `archive\crispasr-0.8.28-install-backup\`
- **模型目录**：`MODEL_CATALOG` 新增 `asr-haas-f16`（file `haas-ja-v1.0-f16.gguf`，repo
  `cstr/Haas-ja-v1.0-GGUF`，bytes 1232807488），`MODEL_LABELS` 同步加中文名
- **后端自动匹配**：新增 `_recommended_backend_for_model()`（haas→`haas`、qwen3-asr→`qwen3-1.7b`、
  whisper/parakeet/canary/cohere/granite/voxtral…），GUI 模型下拉框切换时
  `_on_asr_model_changed()` 自动把「识别后端」切到匹配项；`load_config()` 末尾再同步一次，
  纠正历史上保存的错配组合；`_apply_model_plan()` 不再写死 `qwen3-1.7b`
- **后端列表**：`_list_crispasr_backends()` 在二进制 JSON 列表外补 `haas`（fallback 也加），
  否则界面上根本没机会选它的官方别名
- **命令构造**：`_build_crispasr_command()` 在调用方没传 backend 时按模型文件名推断，不再默认 qwen3
- **测试**：`tests/test_crispasr_workflow.py` 新增 `test_haas_model_maps_to_haas_backend`、
  `test_haas_model_command_uses_haas_backend`

#### 验证

- 单元测试两条新增用例通过；`LocalModelPlanTests` 目录完整性检查通过
- 0.8.60 二进制单跑 haas 模型 + 项目完整参数模板通过（见上证据）
- 重新用 `app.spec` 打包（`dist_haas`）并 robocopy 覆盖安装版（保留 gguf/gui_settings/config.yaml/project），
  安装版内 `_list_crispasr_backends()` 含 `haas`、`_list_crispasr_models()` 列出
  `haas-ja-v1.0-f16.gguf`；用 `_build_crispasr_command()` 生成的完整命令在安装版运行时上实测
  exit 0、输出带标点日文字幕；PyInstaller 归档内 `app` 已含 `haas-ja-v1.0-f16.gguf` /
  `_recommended_backend_for_model` / `_on_asr_model_changed`

### 1.11 总进度条后显示批次用时

- **需求**：总进度条后面显示「已用时：X」，任务全部完成时改为「总用时：X」
- **实现**：`TaskProgressBoard` 在 `global_percent_label` 后加 `elapsed_label`（最小宽 118 px，灰字），
  用 1000 ms `QTimer` 调 `_refresh_elapsed()`；`reset(total)` 记录 `_batch_started`（取自 `time()`），
  `_refresh_global()` 末尾同步刷新。判定完成用 `_completed_count() >= total` 且无 `cancelled`；
  有取消则停表冻结为「已用时」。`start_task()` 在未收到 batch 时兜底启动计时
- **i18n**：`progress_elapsed` / `progress_total_elapsed` 三语齐全（英文 Elapsed / Total time，日文 経過時間 / 合計時間）
- **验证**：offscreen Qt 模拟 2 个任务、时间前进 65 秒：运行中「已用时：1分05秒」，
  全部 done 后「总用时：1分05秒」且定时器已停；取消批次停表；新增三语 key 单元测试通过
- **右侧对齐（补）**：原先全局行右侧是 48+8+118、任务行是 42+8+76，且列表右边多 10px，
  两条进度条右端差 36px（实测 706 vs 742）。统一为 `PROGRESS_PERCENT_WIDTH=68`（100% 实测宽 68）、
  `PROGRESS_TIME_WIDTH=192`（「已用时：12小时34分」实测 187），两侧外边距 2px、列表右边距归零；
  超过 6 行出现 14px 滚动条时 `_sync_global_margins()` 让全局行同步让出滚动条宽度。
  offscreen 实测右端：2 行/6 行全局与任务均为 610px，8 行均为 596px，百分比与用时列右端也逐像素对齐
- **压缩时长统计留白（补 2）**：192px 的用时列右对齐时，短文本左侧空出 90px，进度条显得短。
  改为右侧统计统一 9pt：百分比列 56px 居中（100%=52px），用时列 146px 左对齐
  （「已用时：12小时34分」=143px）紧贴百分比；全局行与任务行仍共用同一列宽与 `_sync_global_margins()`。
  900px 面板实测：总进度条宽 440→496px，小进度条 150→194px；右端对齐保持不变（2 行 668/668，8 行 654/654）

### 1.12 窗口左侧软件名后显示版本号

- 需求：标题栏左侧软件名后显示当前版本号
- 改动：`APP_VERSION = '1.32 beta'`（1.31-fix.1 时为 `v1.31-fix.1`）；`_window_title_base()` 返回
  `VoiceTransl 1.32 beta`，替换初始 `setWindowTitle`、`_refresh_window_title()`、
  `_on_progress_title()` 中的裸 `_('window_title')`，这样运行状态标题也保留版本号
- 验证：`test_window_title_base_includes_version` 通过；重新打包并覆盖安装版

### 1.13 自动推荐的听写模型改为 Haas-ja-v1.0 f16（国内镜像直连）

- `recommend_local_models()`：`asr` 固定为 `asr-haas-f16`（原 ≥13 GB → `asr-q8`、否则 `asr-q4`）；
  `aligner` 规则不变（≥13 GB → `aligner-f16`，否则 `aligner-q4`）。Haas 权重仅 1.2 GB，所有能跑
  本地翻译的卡都放得下，不再按显存降级听写模型
- `MODEL_CATALOG['asr-haas-f16']` 增加 `download_url`：
  `https://hf-mirror.com/cstr/Haas-ja-v1.0-GGUF/resolve/main/haas-ja-v1.0-f16.gguf`
  （实测国内直连 302→200，`Content-Length: 1232807488` 与 `bytes` 完全一致）
- `download_catalog_model()` 先取条目自带的 `download_url`，再去重拼接通用 `MODEL_BASE_URLS`
  （hf-mirror → 官方 HF），保持「镜像直连/代理 → 官方代理/直连」的尝试顺序与字节数校验
- 显存不足提示清单里的示例文件由 `asr-q4` 改为 `asr-haas-f16`；单元测试更新并新增国内地址断言

### 1.14 1.32 beta 发布内容

相对 v1.31-fix.1 累积：
- 听写升级：CrispASR 0.8.28 → 0.8.60；支持 Haas-ja-v1.0（默认推荐 `haas-ja-v1.0-f16.gguf`，后端自动切 `haas`）
- 进度面板：总进度 + 每任务彩色进度条/当前任务/单任务用时/批次已用时→总用时；阶段进度映射 5 个阶段
- 自动模型配置：按显存推荐 + hf-mirror 一键下载（带字节校验）、窗口标题显示阶段与版本
- 稳定性：编码容错（任意坏字节不中断批次）、VAD 权重多通道自动补齐、串行模式模型常驻、ASR 前显存护栏
- 交互：点 × 最小化到托盘（默认勾选）、翻译后不保存原始字幕开关、标题栏阶段与版本号

### 1.15 支持 Haas-ja-v1.5（上游 GGUF 布局自动转换为 CrispASR 兼容布局）

#### 现象

用户把官方 `haas-ja-v1.5-f16.gguf`（1,235,063,584 字节）放进 `_internal\crispasr\` 并选中它听写，
任务失败，日志：

```
parakeet: unsupported GGUF architecture/layout for '...\haas-ja-v1.5-f16.gguf':
  no supported transducer predictor or compatible CTC head found.
crispasr[parakeet]: failed to load model ...
crispasr: error: failed to initialise backend 'haas'
[ERROR] CrispASR exited with code 13
```

#### 根因

1. **上游 v1.5 GGUF 不是给 CrispASR 的布局**。Haas-ja-v1.5 官方 GGUF 由
   `third-intelligence/Haas-ASR` 的 `ondevice/gguf/convert.py` 生成，给独立的 `haas-gguf`
   运行时用：超参数是 `haas.encoder.*` / `haas.preprocessor.*` / `haas.prednet.*` / `haas.joint.*`，
   张量沿用 NeMo 名字（`encoder.layers.N.self_attn.linear_q.weight`、
   `decoder.prediction.dec_rnn.layers.N.q_proj.weight`、`joint.joint_net.2.weight`），
   Conformer 卷积的 BatchNorm 已在转换时折进 depthwise 卷积（没有 `conv.bn.*` 张量）。
2. **CrispASR 0.8.60（乃至最新 0.8.61，2026-12-18）只认 Haas-ja-v1.0 的布局**：
   `parakeet.cpp` 先调 `core_parakeet_gguf::has_predictor()`，判据是存在
   `decoder.embed.weight` 或 `decoder.lstm.0.w_ih`；v1.5 里对应张量叫
   `decoder.prediction.embed.weight`，于是判定「没有可用 predictor 也没有兼容 CTC 头」直接失败。
   上游 v0.8.50–v0.8.61 的 release notes 与 `docs/haas-ja.md` 均未包含 v1.5。
3. 两层模型**权重集合与形状完全对应**（24 层 FastConformer d_model=1024 + 2 层 KDA predictor
   pred_hidden=640 + TDT joint hidden=640、vocab 3072 / blank 3072 / durations `[0,1,2,3,4]`），
   差异只在「名字 + 少量 singleton 维度 + BN 是否已折叠 + 元数据键名」，因此无需重编二进制，
   做一次无损布局翻译即可让现有 0.8.60 运行时加载。

#### 证据（本地解析 GGUF 头逐项比对 v1.0 vs v1.5）

- v1.0（CrispASR 可读）：`parakeet.*` 26 个键 + `haas.kda_num_heads=5 / head_dim=64 / conv_size=4 /
  final_norm=true`；张量 `decoder.embed.weight (640,3073)`、`decoder.kda.N.{q_proj,k_proj,v_proj,
  q_conv(4,320),...,a_log,dt_bias,b_proj,...}`、`decoder.kda.norm.N`、`decoder.kda.final_norm`、
  `joint.enc / joint.pred / joint.out (640,3078)`、`encoder.pre.*`、`encoder.layers.N.{norm_ff1,
  ff1.linear1/2,norm_attn,attn.q/k/v/out/pos,attn.pos_bias_u/v,norm_conv,conv.pw1(1,1024,2048),
  conv.pw2(1,1024,1024),conv.dw(9,1,1024),conv.dw.bias,conv.bn.*,norm_ff2,ff2.*,norm_out}`。
- v1.5（上游）：`haas.encoder.d_model=1024, n_layers=24, n_heads=8, ff_expansion_factor=4,
  subsampling_factor=8, conv_kernel_size=9, xscaling=true`、`haas.prednet.pred_hidden=640,
  pred_rnn_layers=2, kda_num_heads=5, kda_head_dim=64, kda_conv_size=4, kda_final_norm=true`、
  `haas.vocab_size=3072, blank_id=3072, decoding.durations=[0,1,2,3,4]`，与 v1.0 数值一致；
  张量一一对应，另多出 `mode_tags.prednet_term (640,1)` 与 `speaker_modulation.proj.0.{weight(192,2048),
  bias(2048)}`（v1.5 新增的 intended 模式与 focus 模式 FiLM；不传说话人向量/用默认 verbatim 时为零效应），
  少 `conv.bn.*` 且卷积权重已折叠。
- v1.0 自带 `tokenizer.ggml.tokens`（3072 条）；v1.5 同样带 `tokenizer.ggml.tokens/scores/token_type`，
  词表可直接复用。

#### 改动

- **新增 `haas_compat.py`（纯标准库，无第三方依赖）**
  - `is_upstream_haas_v15(path)`：只读 GGUF KV，`general.architecture=='haas'` 且有 `haas.encoder.*` 键即判定为上游布局；
  - `convert_upstream_haas_to_crispasr(src, dst)`：
    - 张量改名映射（见上表；`conv.pointwise_conv1/2.weight` 由 `(in,out)` 变 `(1,in,out)`，
      KDA `q/k/v_conv1d.weight` 由 `(k,1,ch)` 变 `(k,ch)`，**只改头信息里的维度、字节顺序不变**）；
    - 写回 v1.0 的 `parakeet.*` 26 个键 + `haas.kda_*`，保留 `general.*`/`tokenizer.*`，丢弃其余 `haas.*`；
    - 每层补 4 个恒等 BN 张量：`conv.bn.weight = sqrt(1+1e-5)`、`bias = 0`、`running_mean = 0`、
      `running_var = 1`。CrispASR 加载时按 `s = bn.weight / sqrt(running_var + 1e-5)` 折叠，恰好 `s = 1`，
      depthwise 权重保持原值；
    - 丢弃 `mode_tags.prednet_term` 与 `speaker_modulation.proj.0.*`；
    - 张量按头信息顺序紧密重排（gguf 读取器会校验 offset 必须等于期望值，不能留原文件里被丢弃张量的空洞）；
    - 写 `.part` 再 `os.replace` 原子落盘；未知张量/截断文件抛 `ValueError`。
  - `ensure_crispasr_compatible_model(path)`：非 GGUF / 不存在 / 非上游布局原样返回；上游 v1.5 转换到
    `project/cache/crispasr_models/<文件名>.crispasr.gguf`，旁车 `.meta.json` 记录源文件大小与 mtime_ns，
    命中缓存直接复用。
- **`app.py`**：顶部 `from haas_compat import ensure_crispasr_compatible_model`；
  `_build_crispasr_command()` 解析出模型绝对路径后调用 `ensure_crispasr_compatible_model()`，
  生成命令里的 `--model` 指向兼容缓存文件（GUI 听写、离线自测、后台任务三条路径共用此函数，全部生效）。
  模型下拉框仍列出原始 `haas-ja-v1.5-f16.gguf`；`_recommended_backend_for_model()` 按文件名含 `haas`
  已自动选 `--backend haas`，无需改动。
- **测试 `tests/test_haas_compat.py`**：自造极小的上游 v1.5 布局 GGUF（d_model=4、1 层），断言改名/维度/
  字节不变/BN 常量/元数据映射/丢弃张量、缓存复用、`_build_crispasr_command` 输出指向转换后模型。

#### 验证

- 单元测试：`tests.test_haas_compat` 3 条全过；全量 `unittest discover` 仅剩 README 已列的环境性失败
  （`test_crispasr_workflow` 3 error+1 failure、`test_utils`、`test_headless_skill`），无新增失败。
- 真实模型转换：`haas-ja-v1.5-f16.gguf` → `haas-ja-v1.5-f16.crispasr.gguf` 耗时 **0.68 s**（1.2 GB），
  文件 1,233,550,368 字节；CrispASR 0.8.60 加载成功：
  `parakeet: vocab=3072 d_model=1024 ... pred=640 joint=640`、`BN folded into conv_dw weights for 24 layers`。
- 6.8 s 日语测试音频（`assets/offline_model_test/ja.mp3`，项目完整参数模板含 VAD/forced aligner/
  split-on-punct）：v1.5 转换模型 exit 0，输出
  「これは、音声認識モデルが正しく動作するか確認するためのテスト音声です。」，
  与 `haas-ja-v1.0-f16.gguf` 逐字一致（标点差异来自两版模型本身）；耗时 1.30 s（5.3x）vs v1.0 的 1.23 s（5.5x）。
- 4 分 07 秒歌曲（`majiko-アイロニ`）对照：两模型均 exit 0，耗时同为 ~9.7 s（约 24x 实时），
  v1.5 输出标点更多、文本连贯。
- `PyInstaller --distpath dist_v15 app.spec` 重新打包并 `robocopy /E /XD cache` 覆盖安装版，
  安装目录 `_internal/project/cache/crispasr_models/` 已预热兼容模型；归档检查 `PYZ.pyz` 内包含 `haas_compat`；
  `crispasr.exe` 直接用该缓存模型复测 exit 0。

### 1.16 默认单实例运行（可勾选多开）+ 关于页仓库链接改到修复版仓库

- **需求**：① 程序默认只允许运行 1 个，用户可在设置里允许同时运行多个实例；② 「查看代码仓库」按钮链接改为
  `https://github.com/loopcc/VoiceTransl-Fix-WinCUDA`（原来指向上游 `shinnpuru/VoiceTransl`）。
- **单实例实现（`app.py`）**：
  - Windows 命名互斥体 `Local\VoiceTransl_SingleInstance_<sha1(程序目录)[:16]>`，按安装目录区分：
    同一目录默认只跑一个，不同目录/副本互不影响；进程退出/句柄关闭自动释放，不会像 lock 文件那样留死锁。
  - `__main__` 在创建 `QApplication` 前读 `gui_settings.yaml` 的 `allow_multi_instance`（缺省/非 `true` 即单实例），
    非多开模式下 `_try_acquire_single_instance()` 失败（`ERROR_ALREADY_EXISTS=183`）时弹出提示框并 `exit(0)`；
    提示框前先按保存的 `ui_language` 切好语言。非 Windows 平台不限制。
  - 界面：「输入输出」页新增复选框「允许同时运行多个实例（多开）」，默认不勾选，`_apply_config_tooltips()` 加
    tooltip，`save_config()/load_config()` 读写 `allow_multi_instance`，`_retranslate_ui()` 三语同步；
    勾选后保存，下次启动生效（已运行的进程不会被踢出）。布局上与「翻译完成后不保存原始字幕文件」同一行：
    `QHBoxLayout` 左放原始字幕复选框、`addStretch()` 后右放多开复选框（离屏实测二者 y 同为 486、
    多开 x=581 > 原始字幕 x=9）。
  - i18n 三语新增 `io_allow_multi_instance_checkbox` / `io_allow_multi_instance_tip` /
    `single_instance_title` / `single_instance_message`。
- **仓库链接**：`app.py` 新增 `REPO_URL = 'https://github.com/loopcc/VoiceTransl-Fix-WinCUDA'`，
  `btn_wiki`（`📖 查看代码仓库`）改为 `open_url(REPO_URL)`。
- **测试 `tests/test_single_instance.py`**：仓库链接常量、`allow_multi_instance` 默认关闭且只认布尔 `true`、
  互斥体名按目录区分、第二次获取被挡且释放后可再获取、三语 key 齐全，共 5 条通过；另用两个子进程验证
  `first: acquired | while running: blocked | after exit: acquired`。
- **验证**：新增测试 5 条通过；全量 `unittest discover`（144 条）仅剩既有环境性失败；重新打包 `dist_v16`
  并覆盖安装版。

### 1.17 子进度条也显示「已用时：」与「总用时：」

- **需求**：任务列表里每个子进度条右侧原来只在结束后显示裸时长（`38秒` / `2分14秒`），希望和总进度条一样带前缀。
- **改动（`app.py`）**：
  - `TaskProgressRow.set_duration(seconds=None, finished=True)`：`finished=True` 用 `progress_total_elapsed`（「总用时：X」），
    `False` 用 `progress_elapsed`（「已用时：X」），`seconds is None` 清空。
  - `TaskProgressBoard._refresh_elapsed()`：每秒 tick 时先把所有未结束且已启动的子任务行刷新为「已用时：X」，
    再做全局计时（全局逻辑不变）。
  - `set_state()` 结束行时：`done` / `skipped` → 冻结为「总用时：X」；`failed` / `cancelled` 属于中途停止 →
    冻结为「已用时：X」（与全局取消时冻结在「已用时」的语义一致）。
- **验证**：新增 `tests/test_progress_rows_elapsed.py`（offscreen Qt + 假时钟）断言：
  运行中 65 秒显示「已用时：1分05秒」；`done` 后「总用时：1分05秒」且后续 tick 不变；
  `cancelled` 冻结在「已用时：30秒」；`skipped` 显示「总用时：5秒」。全量 145 条测试仅剩既有环境性失败；
  重新打包 `dist_v18` 并覆盖安装版。

### 1.18 输入输出页「输出」选项区重排：两列网格对齐

- **现象**：用户截图反馈选项区「乱七八糟」——「输出到源文件目录 / 完成后自动关机 / 点关闭时最小化到托盘」
  三个复选框被 `stretch` 甩到左中右三处；下一行「翻译完成后不保存原始字幕文件 / 允许同时运行多个实例（多开）」
  又被撑到两端，且中间夹着「输出目标 / 文件格式」行，视觉上不成组、对齐凌乱。
- **改动（`app.py` `initInputOutputTab`）**：
  - 顺序调整：输出目录行 → **输出目标 / 文件格式** 行 → 选项网格；不再让复选框行插在输出目录和格式之间。
  - 5 个复选框放进 `QGridLayout` 两列网格（`horizontalSpacing=8`、`verticalSpacing=8`，两列各 `stretch=1`）：
    左列（输出相关）= 输出到源文件目录(row0)、翻译完成后不保存原始字幕文件(row1)；
    右列（程序行为）row0 用嵌套 `QHBoxLayout` 放「完成后自动关机」+ stretch +「点关闭时最小化到托盘」，
    后者推到该行最右端；row1 放「允许同时运行多个实例（多开）」。多开与「不保存原始字幕」保持同行且位于其右侧
    （保留 1.16 的位置关系），托盘复选框与「完成后自动关机」同行并贴右边缘（与「文件格式」下拉框右端对齐）。
  - 顺带补齐 `_retranslate_ui()` 里漏掉的 `discard_original_srt_checkbox` / `close_to_tray_checkbox` 文案绑定，
    并把 `close_to_tray_checkbox` 的 tooltip 加入 `_apply_config_tooltips()`，切换语言后不再残留旧语言。
- **验证**：离屏实测 1180×820：左列 x=9 与「输出目标」标签对齐，右列 x=437 与「文件格式」标签 x=436 对齐；
  行 y=459/490 等距 31px；自动关机 x=437 w=178..615、托盘 x=661 y=459 右端 856（同一行最右，
  与「文件格式」下拉框右端 x=856 对齐），多开 x=437 y=490 右端 856；复选框宽度 420/419、sizeHint 最大 263 不截断；
  全量 145 条测试仅剩既有环境性失败；重新打包 `dist_v21` 并覆盖安装版。

### 1.19 重新打包替换 v1.32-beta 发布包 + 合并重提 PR

- **发布包**：`E://workspace//VoiceTransl//archive//release-1.32-beta//VoiceTransl-v1.32-beta-win-cuda.zip`
  由 `dist_v21` 重新打包（先拷入 `_internal/crispasr/cache/firered-vad.gguf`，共 3540 个文件、2,035,779,085 字节），
  解压后 `VoiceTransl/VoiceTransl.exe` 为 16:46 构建版；先以临时名上传为 GitHub Release 资产 905183125
  （HTTP 201，2GB 上传 5 分钟），再删除旧资产 900958657、重命名为
  `VoiceTransl-v1.32-beta-win-cuda.zip`；GitHub API 返回 `digest: sha256:43bc2c65...de45` 与本地 SHA256 一致。
  版本号 `v1.32-beta`、Release 标题与下载链接不变，Release 说明已按今日更新重写。
- **代码**：修复仓库 `loopcc/VoiceTransl-Fix-WinCUDA` `main` 提交 `da2645b`（含今日 9 个文件 +1502/−36），
  tag `v1.32-beta` 同步移到该提交；仓库 README 更新今日功能说明并把下载地址指向本仓库 Releases。
- **PR**：`loopcc/VoiceTransl` 的 `feat/1.32-beta` 分支基于 `upstream/main`（96fb599）重写为单个干净提交
  `bd41d68`（9 文件 +3307/−48，统一 LF 换行，去掉 fork 专属的版本号与仓库链接），PR #64 标题与说明改为
  「feat: 解码容错、进度面板、本地模型配置与 Haas-ja 听写支持」，内容合并昨日（12-18）与今日（12-19）全部改动。
  在 PR 分支运行 `python -m unittest discover -s tests`：135 项，仅剩仓库既有环境性失败（无 crispasr 二进制/模型、缺 tkinter）。

### 1.20 模型设置页内联下载按钮 + 本地翻译器自动匹配模型 + 窗口居中

- **现象**：
  - 启动约 1.2 秒后自动弹出「本地模型设置」推荐框并询问下载整套模型；
  - 「模型设置」页的识别模型、对齐模型、离线模型下拉框旁没有下载入口；
  - 切换本地翻译器时离线模型不跟着切；刷新语音模型列表后识别后端可能和当前模型不一致；
  - 窗口打开时停在系统默认位置，不在屏幕正中间。
- **根因**：
  - `MainWindow.__init__` 用 `QTimer.singleShot(1200, self._check_local_models)` 保留着首次启动推荐流程；
  - 三个模型下拉框都是直接 `addWidget`，下载能力只存在于旧推荐弹窗的批量流程里；
  - `local_translator_group` 没有连接任何信号，`refresh_speech_model_lists()` 重建后端下拉框后只恢复旧值，
    没有再次调用 `_sync_backend_to_model()`；
  - `_assemble_six_tab_layout()` 里只做了 `resize(1180, 820)`，没有按屏幕可用区域居中。
- **改动**：
  - 删除旧启动推荐链路（定时器、`_gpu_display_name`、`_check_local_models`、旧 `_start_model_download`、
    `_current_selection_usable`、`_apply_model_plan`），不再自动推荐/弹窗下载。
  - 新增 `MODEL_DOWNLOAD_GROUPS`（`asr`: Haas/q8/q4，`aligner`: f16/q4，`translation`: q6k/iq4xs）；
    识别模型、对齐模型、离线模型三个下拉框改为 `QHBoxLayout` 同行放 `下载模型` 按钮。
  - 点击按钮弹出 `QMenu` 推荐模型列表（名称、大小 GB，已存在的带「已下载」标记）：
    选中已存在模型直接选中并同步；未下载则后台线程 `_LocalModelSetupThread([key])` 下载，
    `QProgressDialog` 按 0~1000 显示百分比与已下载 MB；完成后刷新下拉框、选中新模型并同步后端/翻译器、保存配置；
    失败提示原因；同时只允许一个下载任务。
  - 新增 `_model_matches_local_translator()` / `pick_local_model_for_translator()`：
    本地翻译器选 `sakura` 自动匹配 sakura 模型（优先 q6k，已手选匹配项则保持），
    选 `llamacpp` 自动匹配非 sakura 的通用模型（如 `Qwen3.5-9B-Q4_K_M.gguf`）；
    `local_translator_group.currentTextChanged` 连接同步，`load_config()` 末尾统一校正后端与翻译器，
    `refresh_speech_model_lists()` 末尾重新 `_sync_backend_to_model()`。
  - 新增 `_center_widget_on_screen()`：按主屏 `availableGeometry` 居中窗口外框，
    `initUI()` 完成后立即调用一次并在事件循环首轮用 `QTimer.singleShot(0, ...)` 再校正一次。
  - i18n 三语新增 7 个 key（`download_model_btn/item/present_tag/exists/done/busy/failed`），
    按钮加入 `_retranslate_ui()` 文案绑定；离线模型下载按钮随本地模式启用/禁用。
- **验证**：
  - 新增 `tests/test_model_settings_sync.py` 11 条全部通过（模型分组、单模型线程进度、翻译器匹配、
    三语 key、旧自动推荐已移除、窗口居中）；全量 156 条测试仅剩既有环境性失败（crispasr 无二进制/模型 4 条、
    headless skill、缺 tkinter）。
  - 离屏加载安装目录实测：三个按钮与下拉框同行（asr 下拉框 x=10..620、按钮 x=628..710，y 均为 30）；
    菜单项带「（已下载）」；切换翻译器 `sakura`/`llamacpp` 自动选中 q6k / Qwen3.5-9B；
    识别模型切到 whisper / haas 时后端分别自动变为 `whisper` / `haas`；`center_ok=True`。
  - 重新打包 `dist_v22` 并 `robocopy /E` 覆盖安装版（模型、firered-vad、`gui_settings.yaml`、`config.yaml` 保留）；
    确认安装版 EXE 的 PYZ 含 `_center_on_screen` / `_build_model_download_menu` / `_start_model_download`，
    不含 `_check_local_models`，i18n 含 `download_model_btn`；离屏启动安装版进程存活 5 秒无崩溃。

### 1.21 Qwen3.5-9B 通用本地模型加入离线模型推荐列表

- **现象**：离线模型「下载模型」菜单只有 Sakura q6k / iq4xs，`Qwen3.5-9B-Q4_K_M.gguf` 虽已在本机
  （`llama/` 下 5.68 GB，用于 `llamacpp（通用本地模型）` 翻译器）却不在推荐列表里，换机器也下载不到。
- **根因**：`MODEL_CATALOG` / `MODEL_LABELS` / `MODEL_DOWNLOAD_GROUPS['translation']` 只登记了两个 Sakura 模型。
- **改动**：
  - 读取本地 GGUF 元数据确认来源为 `unsloth/Qwen3.5-9B-GGUF`（`general.quantized_by=Unsloth`，
    `general.base_model.0.repo_url=https://huggingface.co/Qwen/Qwen3.5-9B`），文件 `Qwen3.5-9B-Q4_K_M.gguf`。
  - 新增 catalog 项 `llamacpp-qwen35-9b`：`dir=llama`、`repo=unsloth/Qwen3.5-9B-GGUF`、
    `bytes=5680522464`、`download_url=https://hf-mirror.com/unsloth/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf`；
    标签 `Qwen3.5 9B 通用本地模型 · Q4_K_M`（5.7 GB）；加入 `MODEL_DOWNLOAD_GROUPS['translation']` 末尾。
  - 翻译器匹配逻辑不变：`llamacpp` 仍优先选非 sakura 模型，所以新增项不会被 `sakura` 翻译器误选。
- **验证**：hf-mirror 该地址 HEAD 返回 200、`Content-Length=5680522464`（与本地 5680522400 差 64 字节，
  在下载校验容差内）；新增 1 条 catalog/URL 单测，`test_model_settings_sync` 12 条 + `LocalModelPlanTests` 6 条通过；
  重新打包 `dist_v23` 覆盖安装版，离屏菜单实测第三项为
  `Qwen3.5 9B 通用本地模型 · Q4_K_M（5.7 GB）（已下载）`；EXE 内确认含 `llamacpp-qwen35-9b` 与该镜像 URL。

### 1.22 模型下载优先走魔搭（ModelScope）国内 CDN

- **现象**：模型下载速度只有 0.3~0.5 MB/s（12 GB 的 Sakura q6k 要下十几个小时），
  `hf-mirror.com` 已把 `/resolve/main/` 重定向到海外 `cas-bridge.xethub.hf.co`，不再是有效国内加速源。
- **根因**：`download_catalog_model()` 只按 `download_url → hf-mirror → huggingface.co` 顺序试，
  且没有给模型配置 ModelScope 国内镜像地址。
- **改动**：
  - 新增 `MODELSCOPE_BASE_URL = https://www.modelscope.cn/models/{repo}/resolve/master/{file}`
    与 `model_download_urls(key)`：优先级改为 **ModelScope 国内源 → entry['download_url'] → hf-mirror → 官方 HF**
    （自动去重）；新增 `entry['ms_repo']` 记录在魔搭上的对应仓库。
  - 已登记并核对大小/Content-Range 与 catalog 完全一致的魔搭仓库：
    `sakura-q6k` / `sakura-iq4xs` → `sakuraumi/Sakura-14B-Qwen3-v1.5-GGUF`；
    `llamacpp-qwen35-9b` → `unsloth/Qwen3.5-9B-GGUF`；
    `asr-q8` / `asr-q4` → `mysteriov/qwen3-asr-1.7b-ja-anime-GGUF`；
    `aligner-f16` / `aligner-q4` → `cloudlnk/qwen3-forced-aligner-0.6b-GGUF`。
  - `download_catalog_model()` 把 `modelscope.cn` 也视为国内源，直连优先、失败再试代理；
    `asr-haas-f16` 的 GGUF 在魔搭不存在（ModelScope `third-intelligence/Haas-ja-v1.0` 只有 `.nemo`），
    继续保留 hf-mirror 兜底。
- **实测 benchmark**（本机直连，Python urllib Range 8 MB / 4 MB）：
  - 改前 hf-mirror：Qwen3.5 0.35 MB/s、Sakura iq4xs 0.27 MB/s、Haas f16 0.53 MB/s；
  - 改后 ModelScope：Qwen3.5 16.2 MB/s、Sakura iq4xs 16.8 MB/s、Sakura q6k 6.9 MB/s（首包冷）、
    4 连接并发 Qwen3.5 23.2 MB/s（当前实现单连接即可，未引入分片并发）；
  - 所有 7 个魔搭地址实测 `Range` 206 / `GET` 200、`Content-Length` 与 `bytes` 一致、首 4 字节 `GGUF`；
    全地址表见 `model_download_urls()`。
- **验证**：`test_model_settings_sync` 新增“魔搭优先顺序”与“先直连魔搭 URL”2 条测试（共 14 条），
  `LocalModelPlanTests` 6 条通过；全量 159 条仅剩既有环境性失败；重新打包 `dist_v24` 覆盖安装版，
  安装版 EXE 内确认含 `model_download_urls` 与 5 个魔搭仓库名。

### 1.23 模型下载支持中途取消（修复「无法取消下载」）

- **现象**：下载模型时进度对话框没有取消按钮，点击关闭也无法中止，只能等下载完成或强杀进程。
- **根因**：
  - `_start_model_download()` 创建 `QProgressDialog` 时传空取消文案并 `setCancelButton(None)`；
  - `_LocalModelSetupThread` / `download_catalog_model()` / `_download_to()` 都没有取消参数，
    读取循环只在 EOF 时退出，失败还会继续换下一个镜像源重试。
- **改动**：
  - 新增 `_DownloadCancelled` 与 `DownloadCancellation`（`threading.Event` + 锁保存当前 response）：
    `cancel()` 置标志并关闭当前 HTTP 连接，打断阻塞中的 `read()`；`attach/detach` 在打开连接时登记/解除。
  - `_download_to(..., cancel=None)`：下载前/每读一块前后检查取消，异常清理 `.part` 后统一转成
    `_DownloadCancelled`；取消不会留下半截文件或 `.part`。
  - `download_catalog_model(..., cancel=None)`：取消后立即抛出、不再尝试下一个源/代理；
    `_LocalModelSetupThread(keys, state, cancel=None)`：捕获取消写 `phase='cancelled'`，进度回调取消后忽略。
  - GUI：进度对话框改带「取消下载」按钮并连 `canceled → _cancel_model_download()`；点击后立即置
    「正在取消下载…」并禁用取消按钮，轮询看到 `cancelled` 关闭对话框、不弹失败框、写状态
    `[INFO] 已取消下载：<file>`；正常完成/失败时先 `disconnect(canceled)` 再 `close()`。
  - i18n 三语新增 `download_model_cancel_btn` / `download_model_cancelling` / `download_model_cancelled`。
- **验证**：
  - 新增 3 条测试（共 17 条）：本地慢速 HTTP 流下载中途 `cancel()` → worker 3 秒内退出并抛
    `_DownloadCancelled`、目标文件与 `.part` 都不存在；取消前已置位时不发起任何网络调用；
    线程取消后 `state['phase']=='cancelled'`。
  - 离屏 GUI 模拟：假下载 200 步每步 20ms，150ms 取消 → `_model_download_running=False`、对话框清空，
    状态依次为 `正在取消下载…` / `[INFO] 已取消下载：qwen3-forced-aligner-0.6b-q4_k.gguf`；
    正常完成分支只发 `模型下载完成`，不会被 `QProgressDialog.close()` 的 `canceled` 信号带偏。
  - 全量测试仅剩既有环境性失败；重新打包 `dist_v25` 覆盖安装版，EXE 内确认含
    `DownloadCancellation` / `_DownloadCancelled` / `_cancel_model_download` / 取消按钮文案与三语 key。

### 1.24 识别模型推荐列表加入 Whisper large-v3-turbo 与通用 Qwen3-ASR-1.7B

- **需求**：识别模型推荐列表补充用于其他语言的模型：`whisper-large-v3-turbo-f16.gguf`
  和通用版 `Qwen3-ASR-1.7B-GGUF`（现有 `asr-q8/asr-q4` 是日文动画微调版，Haas 是日文专用）。
- **改动**：
  - 新增 catalog 项：
    - `asr-whisper-turbo-f16`：本地文件名 `whisper-large-v3-turbo-F16.gguf`（与安装目录既有文件同名），
      下载源文件名 `ggml-large-v3-turbo.bin`（`url_file`），`ms_repo=mysteriov/whisper.cpp`、
      `repo=ggerganov/whisper.cpp`，`bytes=1624555275`；CrispASR `--backend whisper` 走 whisper.cpp ggml 格式。
    - `asr-qwen3-q4`：`qwen3-asr-1.7b-q4_k.gguf`，`bytes=1490915200`，`ms_repo=mysteriov/qwen3-asr-1.7b-GGUF`；
    - `asr-qwen3-q8`：`qwen3-asr-1.7b-q8_0.gguf`，`bytes=2506723200`，同仓库。
  - `MODEL_DOWNLOAD_GROUPS['asr']` 顺序改为 Haas（日语默认）→ Whisper 多语言 → Qwen3-ASR 通用 q8/q4
    → 日文动画 q8/q4；标签补「多语言」。
  - `model_download_urls()` 支持 `url_file`（源仓库文件名与本地落盘名不同），魔搭/镜像 URL 均按源文件名拼接。
  - `model_present()` 增加大小容差校验（`max(1MB, 1%)`）：既有安装里的旧版
    `qwen3-asr-1.7b-q4_k.gguf`（1,334,415,232 字节，旧未重烘焙版）不再误报为已下载，菜单点击会下载覆盖为新版 1,490,915,200 字节。
- **验证**：
  - ModelScope Range 实测：Whisper 文件 `Content-Range` 总长 1624555275、首 4 字节 `lmgg`（ggml）；
    Qwen3-ASR q4_k 1490915200 / q8_0 2506723200，首 4 字节 `GGUF`，均与 catalog 一致，走 `cdn-lfs-cn-1.modelscope.cn`。
  - `test_model_settings_sync` 新增「多语言模型在推荐列表」与「model_present 拒绝大小不匹配文件」2 条（共 19 条通过）；
    全量 164 条测试仅剩既有环境性失败。
  - 安装目录离屏实测识别模型菜单 6 项：Haas / Whisper F16（已下载）/ Qwen3-ASR 多语言 q8_0 / q4_k /
    Qwen3-ASR 日文动画 q8_0（已下载）/ q4_k（已下载）；切换 whisper / qwen3 文件时后端分别自动为
    `whisper` / `qwen3-1.7b`；重新打包 `dist_v26` 覆盖安装版。

### 1.25 修复离线模型→本地翻译器反向不同步 + 推荐模型语言标注

- **现象**：
  1. 手动把「离线模型」切到 Sakura 后，上面的「本地翻译器」仍停在 llamacpp（之前只做了翻译器→模型单向同步）；
  2. 下载菜单里的离线模型 / 对齐模型没有注明擅长或支持的语言；
  3. `Haas-ja-v1.0` 备注写的是「日文专用」，需求改为「日语专家」。
- **根因**：`initAdvancedSettingTab()` 只连接了 `local_translator_group.currentTextChanged → _on_local_translator_changed`，
  没连接 `sakura_file.currentTextChanged`；`MODEL_LABELS` 里只有识别模型带语言说明，离线模型/对齐模型没写。
- **改动**：
  - 连接 `sakura_file.currentTextChanged → _on_offline_model_changed()`：选 sakura 模型自动切「sakura（日语本地模型）」，
    选非 sakura 模型自动切「llamacpp（通用本地模型）」。
  - 新增 `_syncing_local_model_controls` 防重入标志：程序化改下拉框（双向同步、`refresh_language_model_lists`
    清空重建）时不触发对方；`load_config()` 期间沿用 `_suppress_auto_save` 跳过两个处理器，末尾统一对齐。
  - `MODEL_LABELS` 全面补充语言擅长说明：
    - `asr-haas-f16`：`Haas-ja-v1.0 日语专家 · f16`；
    - Whisper：`… 擅长约 99 种语言（小语种兜底）`；通用 Qwen3-ASR：`擅长 30 种语言+22 种中文方言`；
      日文动画 Qwen3-ASR：`擅长日语动画/游戏`；
    - 离线模型：Sakura `擅长日语→中文`，Qwen3.5 9B `擅长中/英/日等多语言`；
    - 对齐模型：`支持中/英/日等 11 种语言`。
- **验证**：
  - `test_model_settings_sync` 新增「离线模型选择反向同步翻译器」「推荐 label 语言标注/日语专家」2 条（共 21 条通过）；
    全量 166 条仅剩既有环境性失败。
  - 安装目录离屏实测：选 `Qwen3.5-9B-Q4_K_M.gguf` → 本地翻译器变 `llamacpp（通用本地模型）`；
    选 `sakura-14b-qwen3-v1.5-iq4xs.gguf` → 本地翻译器变 `sakura（日语本地模型）`；
    三个菜单语言标注与 Haas「日语专家」显示正确；重新打包 `dist_v27` 覆盖安装版，EXE 内已确认含新代码与文案。

### 1.26 今日功能更新同步到非 CUDA（上游通用）代码分支

- **需求**：原作者另发非 CUDA（Vulkan/win.zip）版本；把今天所有能用（跨平台通用）的功能更新同步过去，
  不在本机打包，只改代码。
- **改动**：同步到 `E:\workspace\VoiceTransl\pr` 仓库 `feat/1.32-beta`（上游通用源码分支），提交
  `a8e8a85` 并推送到 `loopcc/VoiceTransl`，PR #64 自动更新：
  - `app.py`：完整同步 1.20~1.25 的功能更新（去自动推荐、模型设置页下载按钮与可取消进度条、
    ModelScope 国内源、`url_file`、`model_present` 大小校验、Whisper/Qwen3-ASR 通用模型推荐、
    离线模型↔本地翻译器双向同步、窗口居中、语言标注与「日语专家」）；
    保留 PR 分支原有上游风格（不带 fork 专属 `APP_VERSION` / `REPO_URL` / 版本标题，仓库链接仍指
    `shinnpuru/VoiceTransl`，与 `vt-final` 仅剩这 4 处差异）。
  - `i18n.py`：同步 10 个下载/取消三语 key；新增 `tests/test_model_settings_sync.py`（21 条）。
  - `.github/workflows/build.yaml`：`CRISPASR_VERSION` 从 `v0.8.28` 升到 `v0.8.60`，
    否则非 CUDA 的 vulkan 构建仍带旧版 CrispASR，Haas-ja-v1.0/v1.5 会不兼容；
    `v0.8.60` 的 `crispasr-windows-x86_64-vulkan.zip` 资产已确认存在。
- **验证**：`pr` 下 `py_compile` 通过；`test_model_settings_sync` 21 条全过；全量 156 条仅剩仓库既有
  环境性失败；`git diff --ignore-space-at-eol` 确认 `pr/app.py` 与 `vt-final/app.py` 仅差 fork 品牌 4 处；
  推送 `bd41d68..a8e8a85` 成功。未在本地执行任何打包。

### 1.27 v1.32 beta2：识别模型推荐加入 Haas-ja-v1.5 F16 + 打包上传 beta2 发行 + 同步上游 PR

- **需求**：版本号改为 `1.32 beta2`（沿用 v1.32 系列命名）；识别模型推荐下载列表加入
  `haas-ja-v1.5-f16.gguf`；把今天全部更新打包上传到 `loopcc/VoiceTransl-Fix-WinCUDA` 发行 `beta2`；
  原作者只合了最早的 3 项，上一个 PR（#64）仍在审核，把今天所有更新/修改/删除同步到该 PR 分支。
- **改动**：
  - `app.py`：`APP_VERSION = '1.32 beta2'`，`_window_title_base()` → `VoiceTransl 1.32 beta2`（对应测试同步）。
  - `MODEL_CATALOG` 新增 `asr-haas-v15-f16`：
    `file=haas-ja-v1.5-f16.gguf`、`dir=crispasr`、`repo=third-intelligence/Haas-ja-v1.5-GGUF`、
    `ms_repo=third-intelligence/Haas-ja-v1.5-GGUF`、`bytes=1235063584`、hf-mirror 兜底；
    标签 `Haas-ja-v1.5 日语专家 · f16`；放入 `MODEL_DOWNLOAD_GROUPS['asr']` 紧随 v1.0 之后。
    `_recommended_backend_for_model` 自动选 `haas`；官方 v1.5 GGUF 仍由 `haas_compat` 首次转换兼容布局并缓存。
    ModelScope 实测 Range 206 `Content-Range: bytes 0-63/1235063584`、文件头 `GGUF`、首字节一致，与本地
    `_internal/crispasr/haas-ja-v1.5-f16.gguf` 大小完全一致，安装版菜单直接显示已下载。
  - 发行：`dist_v29`（PyInstaller `app.spec`，含 `firered-vad.gguf`）→ ZIP 压缩包
    `archive/release-1.32-beta2/VoiceTransl-v1.32-beta2-win-cuda.zip`
    （2,030,737,729 字节 / 1.891 GiB；SHA256 `646ae3796bf792e44141bcce10a15781d3a3d9cdce79c6d4831ee5795735d7a9`）。
    复用/更新草稿 release `492786092`：tag `v1.32-beta2`、名称 `VoiceTransl 1.32 beta2`、更新说明；
    上传唯一资产 `VoiceTransl-v1.32-beta2-win-cuda.zip` 并发布。
  - 非 CUDA/上游 PR：`pr` 仓库 `feat/1.32-beta` 推送 `a8e8a85`（1.20~1.25 全部功能同步 + CrispASR 工作流
    `CRISPASR_VERSION` v0.8.28→v0.8.60）与 `db28eb7`（Haas-ja-v1.5 推荐），并更新 PR #64 说明；保留上游品牌
    （无 fork 专属版本号/仓库链接），未做任何本地打包。
  - 本机 `E:\Program\VoiceTransl-v1.31-fix` 同步覆盖为 `dist_v29`（模型/配置/缓存保留）。
- **验证**：
  - `test_model_settings_sync` 22 条通过（新增 `test_haas_v15_is_in_recommended_asr_list`）；全量 167 条仅剩
    既有环境性失败（crispasr 源码树无二进制/模型、headless skill、缺 tkinter）。
  - 安装版 EXE 校验含 `1.32 beta2` / `asr-haas-v15-f16` / `haas-ja-v1.5-f16.gguf`，内置 `firered-vad.gguf` 仍在。
  - `pr` 分支 `app.py` 与 `vt-final/app.py` 仅差 fork 品牌 4 处；`pr` 测试 22 条通过。

### 1.28 本地翻译模型扩展：Hy-MT3-1.8B/7B、TranslateGemma-4B/12B（另评估 MADLAD/NLLB）

- **需求**：支持并加入推荐下载：Hy-MT3-1.8B、Hy-MT3-7B、TranslateGemma-4B、TranslateGemma-12B、MADLAD-400-3B、NLLB-200-3.3B。
- **可行性结论（实测/查证）**：
  - **Hy-MT3-1.8B / 7B**：官方 GGUF 架构 `hunyuan-dense`，随包 `llama.cpp b10430` 已支持，直接跑
    `llama-server`（加载 1.5~2.6 秒）。魔搭仓库 `Tencent-Hunyuan/Hy-MT3-*-GGUF`，国内源实测 35~57 MB/s。
  - **TranslateGemma-4B / 12B**：基于 Gemma 3（arch `gemma3`），GGUF 内置模板要求 OpenAI `content` 为
    `{type, source_lang_code, target_lang_code, text}` 结构化数组，普通字符串消息会在加载阶段报
    `User role must provide content as an iterable...` 并退出；启动需加 `--no-jinja --chat-template gemma`。
    另外原生上下文 8.7 万，不限制时 12B 实测占 **15,485 MiB / 16,376 MiB** 显存，16GB 卡几乎被吃满；
    加 `-c 8192` 后降到 **10,011~10,431 MiB**（7B Hy-MT3 为 7,433 MiB）。魔搭 `42ailab/TranslateGemma-*-GGUF`。
  - **MADLAD-400-3B（T5 encoder-decoder）与 NLLB-200-3.3B（M2M100）**：**未加入**。
    `llama.cpp` 主线没有 M2M100/NLLB 架构（随包 llama.dll 无 `m2m100`/`mbart` 字符串，主线 `src/models`
    只有 `t5.cpp`/`t5encoder.cpp`）；T5 编码器-解码器在 `llama-server` 里推理路径不完整（社区只支持用
    `llama-completion` 单次 `llama-completion -p "<2xx> 原文"`），无法直接接 GalTransl 的 OpenAI chat 接口，
    要支持需另做推理服务/改造翻译管线；为避免用户下载 2~10GB 后无法使用，不进推荐列表。
- **改动**：
  - `MODEL_CATALOG` 新增 4 项（均 `dir=llama`，魔搭优先、hf-mirror 兜底）：
    - `hy-mt3-1.8b-q8`：`Hy-MT3-1.8B-Q8_0.gguf`，`Tencent-Hunyuan/Hy-MT3-1.8B-GGUF`（HF `tencent/Hy-MT3-1.8B-GGUF`），1,908,528,448 字节；
    - `hy-mt3-7b-q4`：`Hy-MT3-7B-Q4_K_M.gguf`，`Tencent-Hunyuan/Hy-MT3-7B-GGUF`（HF `tencent/Hy-MT3-7B-GGUF`），5,145,531,232 字节；
    - `translategemma-4b-q4`：`translategemma-4b-it-Q4_K_M.gguf`，`42ailab/TranslateGemma-4B-GGUF`，2,489,909,312 字节；
    - `translategemma-12b-q4`：`translategemma-12b-it-Q4_K_M.gguf`，`42ailab/TranslateGemma-12B-GGUF`，7,300,793,664 字节。
    `MODEL_LABELS` 注明「擅长中/英/日等 102 / 55 种语言」及体积；均加入 `MODEL_DOWNLOAD_GROUPS['translation']`
    （排在 Sakura / Qwen3.5 之后）；下拉框照旧自动发现 `llama/*.gguf`，选中非 Sakura 自动切 `llamacpp`。
  - 新增 `_command_has_option` / `_apply_model_runtime_defaults`，在 `_build_llama_server_command()` 末尾按模型家族补：
    TranslateGemma → `--no-jinja --chat-template gemma`；Hy-MT3 / TranslateGemma → `-c 8192`；
    用户 `param.txt` 里已写 `--chat-template`/`-c` 时不重复、不覆盖。
  - Hy-MT3 / TranslateGemma 的提示词：GalTransl 默认 Ciallo 长提示词会让 Hy-MT3-1.8B 输出空代码块、把
    `dst` 写成 `src` 或输出中文逗号/多余花括号；TranslateGemma-4B 在温度 0.6 偶尔把 `", "name": "` 混进 `dst`。
    新增 `JSONL_PROMPT_TEMPLATE`、`build_jsonl_translation_prompt(target_code)`（目标语言用中文全称）、
    `uses_jsonl_translation_prompt()`；`update_translation_config()` 在「本地 llamacpp + 该系列模型 + 提示词模式=不修改」
    时自动写入 `gpt.change_prompt=OverwritePrompt` 与简化 JSONL 提示词（保留 `[Input]/[Glossary]/[translation_guideline]/[history_result]`
    占位符；用户选追加/覆盖时仍尊重用户设置）。切换回 Sakura/Qwen 后自动恢复默认。
- **验证**：
  - 魔搭 4 个链接 Range 请求均 206、大小与 `bytes` 一致、文件头 `GGUF`；实际下载 35~57 MB/s。
  - 用安装版 `translate.exe` + 随包 `llama-server b10430` 跑真实 4 行日译中批次（4 个模型）：
    Hy-MT3-1.8B Q8 1.4~3.0s、Hy-MT3-7B Q4 2.0s、TranslateGemma-4B 1.7~2.7s、12B 2.6~2.8s，输出均正确且无解析警告。
  - 温度 0.6 压力测试（简化提示词 + Ciallo system + 实际 guideline，每模型 5 次）：4 个模型全部 0/5 解析异常。
    未用简化提示词时：Hy-MT3-1.8B Q8 曾 1/1 出现中文逗号/多余字段；TranslateGemma-4B 曾 1/5 输出污染 `dst`。
  - `test_model_settings_sync` 27 条通过（新增 5 条：目录/来源/大小/语言数、提示词占位与目标语言、
    TranslateGemma 启动参数、Hy-MT3 只限上下文、其他模型与用户自定义参数不被改动）；全量 172 条仅剩既有环境性失败。

### 1.29 v1.32 beta3：打包上传 beta3 发行 + 本地翻译模型扩展

- **需求**：把最新源码（含 12-23 的 Hy-MT3 / TranslateGemma 翻译模型支持）打包上传到
  `loopcc/VoiceTransl-Fix-WinCUDA`，新版本取名 beta3。
- **改动**：
  - 版本号：`APP_VERSION = '1.32 beta3'`（窗口标题 `VoiceTransl 1.32 beta3`），同步 `tests/test_encoding_resilience.py`
    期望、`vt-final/README.md` 当前版本、`.github/workflows/build.yaml` 默认 tag `v1.32-beta3`。
  - 打包：`dist_v31`（PyInstaller `app.spec`，先 `--clean --noconfirm`；补入 `firered-vad.gguf` 到
    `_internal/crispasr/cache/`）→
    `archive/release-1.32-beta3/VoiceTransl-v1.32-beta3-win-cuda.zip`
    （2,030,742,580 字节 / 1.891 GiB；SHA256
    `5c3a46eccb38826fbcc8c6463860d1a88c57e876e7952977287b285039557520`；`zipfile.testzip()` 无坏块，
    含 `VoiceTransl.exe`、`firered-vad.gguf`）。
  - GitHub release：tag `v1.32-beta3`、名称 `VoiceTransl 1.32 beta3`、上传唯一资产
    `VoiceTransl-v1.32-beta3-win-cuda.zip` 并发布；说明列明相对 beta2 的新增（4 个翻译模型、自动启动参数、
    简化 JSONL 提示词、不包含 MADLAD/NLLB 的原因）。
  - 本机 `E://Program//VoiceTransl-v1.31-fix` 覆盖为 `dist_v31`（先备份再恢复 `gui_settings.yaml`、
    `project/config.yaml`、字典、`param.txt`、`.env`，模型文件保留）。
- **验证**：
  - `tests/test_encoding_resilience.py` 版本断言与 `test_model_settings_sync` 27 条通过；全量 172 条仅剩
    既有环境性失败（crispasr 源码树缺二进制/模型、headless skill、缺 tkinter）。
  - `dist_v31` EXE 内校验含 `1.32 beta3`、`hy-mt3-1.8b-q8`、`translategemma-12b-q4`、
    `JSONL_PROMPT_TEMPLATE`、`--no-jinja`；zip 校验无坏块。
  - 安装版更新后 EXE 校验含 `1.32 beta3`，离屏启动 4 秒内无崩溃；安装目录配置/模型保留。
  - GitHub 资产上传后校验 `state=uploaded`、大小与本地一致、digest 与 SHA256 一致。

## 二、下载

到 [Releases](../../releases) 下载 **`VoiceTransl-v1.32-beta-win-cuda.zip`**（约 1.90 GiB）。

- 2026-12-19 重新打包替换（同版本号 `v1.32-beta`、同下载链接），包含 Haas-ja-v1.5 支持、默认单实例 / 多开开关、子进度条用时与输出选项区重排
- 内置 `llama.cpp b10430` CUDA 12.4 版、`CrispASR v0.8.60` CUDA 版、`ffmpeg 9.0.1`
- **不含模型**，首次使用请按下一节放好权重
- SHA256：`43bc2c65ae527419a9022a1b32565d9e27f349356e8de56a3cd40995beedde45`
- 已内置 `crispasr/cache/firered-vad.gguf`，不需要联网下载

解压后目录结构：

```
VoiceTransl/
├─ VoiceTransl.exe
└─ _internal/
   ├─ llama/        ← 翻译模型放这里
   ├─ crispasr/     ← 语音识别模型放这里
   ├─ ffmpeg/
   ├─ translate/
   └─ separate/
```

---

## 三、模型下载与保存路径

> 翻译模型主要来自 [**SakuraLLM**](https://huggingface.co/SakuraLLM)（共 48 个仓库，含 14B/8B/7B/1.5B 各版本），
> 其余 ASR 模型在 HuggingFace 上也都有。

### 3.1 翻译模型 → 放到 `_internal/llama/`

| 文件名 | 大小 | 说明 | 下载 |
| --- | --- | --- | --- |
| `sakura-14b-qwen3-v1.5-q6k.gguf` | 11.3 GB | **推荐**，Q6_K 质量最好，16GB 显存可跑 | [SakuraLLM/Sakura-14B-Qwen3-v1.5-GGUF](https://huggingface.co/SakuraLLM/Sakura-14B-Qwen3-v1.5-GGUF) |
| `sakura-14b-qwen3-v1.5-iq4xs.gguf` | 7.6 GB | 显存紧张时用（12GB 卡） | 同上 |
| `sakura-14b-qwen2.5-v1.0-q6k.gguf` | ~11 GB | 旧 Qwen2.5 版，想对比时用 | [SakuraLLM/Sakura-14B-Qwen2.5-v1.0-GGUF](https://huggingface.co/SakuraLLM/Sakura-14B-Qwen2.5-v1.0-GGUF) |

其它可选（同在 [huggingface.co/SakuraLLM](https://huggingface.co/SakuraLLM)）：

- `Sakura-GalTransl-14B-v3.8` / `Sakura-GalTransl-7B-v3.7` — Galgame 风格
- `Sakura-8B-Qwen3-v1.1-SFT-GGUF` — 更小更快
- `Sakura-1.5B-Qwen2.5-v1.0-GGUF` — 极低配兜底

> 注：本修复针对的是 **Qwen3 系** Sakura。如果你的模型名里不含 `sakura`，判断逻辑不会生效，
> 请把权重文件保持原名（或改 `GalTransl/Thinking.py` 里的 `NON_REASONING_MODEL_HINTS`）。

### 3.2 语音识别模型 → 放到 `_internal/crispasr/`

| 文件名 | 大小 | 用途 | 来源 |
| --- | --- | --- | --- |
| `whisper-large-v3-turbo-F16.gguf` | 1.5 GB | 默认 ASR（whisper） | [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) 系权重，CrispASR 可直接加载 |
| `qwen3-asr-1.7b-ja-anime-q8_0.gguf` | 2.3 GB | **日语动漫/AV 专精**，识别质量最好 | [cstr/qwen3-asr-1.7b-ja-anime-GGUF](https://huggingface.co/cstr/qwen3-asr-1.7b-ja-anime-GGUF)（基座 [jaykwok/Qwen3-ASR-1.7B-JA-Anime-Galgame-hf](https://huggingface.co/jaykwok/Qwen3-ASR-1.7B-JA-Anime-Galgame-hf)） |
| `qwen3-asr-1.7b-ja-anime-q4_k.gguf` | 1.4 GB | 同上，量化版 | 同上 |
| `qwen3-asr-1.7b-q4_k.gguf` | 1.2 GB | 通用 Qwen3-ASR | [Qwen/Qwen3-ASR-1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) |
| `qwen3-forced-aligner-0.6b-f16.gguf` | 1.7 GB | 强制对齐（出精确时间轴，**推荐**） | [Qwen/Qwen3-ForcedAligner-0.6B](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B) |
| `qwen3-forced-aligner-0.6b-q4_k.gguf` | 0.5 GB | 同上，量化版 | 同上 |

### 3.3 VAD 模型 → `_internal/crispasr/cache/`

| 文件名 | 用途 | 说明 |
| --- | --- | --- |
| `firered-vad.gguf` | VAD 语音活动检测 | **本发行包已内置，无需下载**。自己从源码构建时**也不用管**：程序发现缺失会自动从 `hf-mirror.com`（国内直连可用）下载，官方 HF 作后备；4 个通道都失败才报错并给出手动地址。手动地址：[cstr/firered-vad-GGUF](https://huggingface.co/cstr/firered-vad-GGUF) |

### 3.4 模型选择建议

- 翻译：`sakura-14b-qwen3-v1.5-q6k.gguf`（16GB 显存很稳）
- ASR：日文番剧/AV 用 `qwen3-asr-1.7b-ja-anime-q8_0.gguf` + `qwen3-forced-aligner-0.6b-f16.gguf`
- ASR 与翻译不会同时驻留显存，可以都用大个的

---

## 四、安装 / 从旧版升级

### 全新安装
1. 解压 `VoiceTransl-win-cuda-fix.zip`
2. 按第三节把模型放进对应目录
3. 双击 `VoiceTransl.exe`

### 从旧版升级（保留已下好的模型）
模型有几十 G，不用重下。两种方式任选：

**方式 A（推荐）**：把旧目录里的 `*.gguf` 硬链接/复制进新目录
```powershell
# 同盘用硬链接，瞬间完成且不占空间
$old = 'E:\Program\VoiceTransl\_internal'
$new = '<新解压目录>\_internal'
foreach ($d in 'llama','crispasr') {
  Get-ChildItem "$old\$d" -Filter *.gguf | ForEach-Object {
    New-Item -ItemType HardLink -Path "$new\$d\$($_.Name)" -Target $_.FullName -Force
  }
}
```

**方式 B**：直接用新目录覆盖旧目录，但**保留**这些东西：
- `_internal/llama/*.gguf`、`_internal/crispasr/*.gguf`（模型）
- `_internal/gui_settings.yaml`（你的设置）
- `_internal/.env`（API Key）
- `_internal/project/`（字典、缓存）

---

## 五、自己构建

```bash
# Python 3.11
pip install -r requirements.txt

# 运行时二进制：从官方 release 取 llama.cpp / CrispASR / ffmpeg 放进 llama/ crispasr/ ffmpeg/
#   llama.cpp  b10430  cuda-12.4：https://github.com/ggml-org/llama.cpp/releases
#   CrispASR   v0.8.60 cuda      ：https://github.com/CrispStrobe/CrispASR/releases
#   ffmpeg     9.0.1             ：https://github.com/GyanD/codexffmpeg/releases

python -m PyInstaller --clean --noconfirm translate.spec --distpath .
python -m PyInstaller --clean --noconfirm separate.spec  --distpath .
python -m PyInstaller --clean --noconfirm app.spec
# 产物：dist/VoiceTransl/
```

---

## 六、同步上游

```bash
git remote add upstream https://github.com/shinnpuru/VoiceTransl.git
git fetch upstream
git merge upstream/main
```

改动集中在 `GalTransl/Thinking.py`、`app.py`、`input_utils.py`、`i18n.py` 和 `tests/` 下的几个测试文件，冲突面仍然很小；
其中编码修复和进度面板都是**纯增量**，不改变上游既有的函数签名（只加了可选参数）。

---

## 七、许可与致谢

- 原项目：[shinnpuru/VoiceTransl](https://github.com/shinnpuru/VoiceTransl)，GPL-3.0，本分支同样以 GPL-3.0 发布
- 翻译模型：[SakuraLLM](https://huggingface.co/SakuraLLM)，CC BY-NC-SA 4.0（**非商用**）
- 语音识别：[CrispASR](https://github.com/CrispStrobe/CrispASR)、[Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B)
- 推理后端：[llama.cpp](https://github.com/ggml-org/llama.cpp)
