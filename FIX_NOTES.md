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

用出问题的那个文件（`测试片源.PART3_8K.16k.srt`，21473 字节）跑新解码：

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
        测试片源A.PART1_8K.mp4  已完成   [======================]  100%  2分14秒
        测试片源A.PART2_8K.mp4  失败     [===========-----------]   41%    38秒
当前任务：测试片源A.PART3_8K.mp4  语音识别 [========--------------]   27%
        测试片源B.PART1_8K.mp4  翻译中   [==================----]   78%
        测试片源B.PART2_8K.mp4  排队中   [===============-------]   50%
        测试片源C-1.mp4        等待     [                      ]    0%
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
`正在翻译 测试片源D-1.mp4（总进度 0/4）`，通过 `titleChanged` 信号送给 `MainWindow._refresh_window_title()`；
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

### 1.30 字幕输出新增「以目标语言命名字幕文件」开关（默认仍为 `.tg.srt`）+ 程序落地路径改为 `E:\Program\VoiceTransl`

- **来源**：WorkBuddy 文档「修改翻译文件命名规则和目标路径」
  <https://workbuddy.link/p/tClJuCdOPtUeYWAiWgTxSV?shareId=82405568-5c5c-461e-9059-a6de964bc13b&ext2=copy_link>
- **发布状态**：暂不更新到线上（与 1.31 一起累计，等后续改动齐了再统一推送/发版）。
- **现象 / 需求**：
  - 译文原固定输出 `<名>.tg.srt`，多语种并存会互相覆盖。先改过一版强制 `<名>.tg_zh.srt`（`.tg_<语言>`），
    用户觉得太丑；最终要求改为截图红框位置的选项：不勾选保持 `<名>.tg.srt`，勾选后落地名变成
    `<名>.zh.srt`（按目标语言代号），开关文案「以目标语言命名字幕文件」，鼠标悬停显示对应当前选择的示例名。
  - 本机安装版目录迁移到 `E:\Program\VoiceTransl\`，旧目录只剩 `_internal\project` 残留；安装版配置与文档
    路径同步更新。
- **根因 / 约束**：
  - 译文后缀原本写死在 `_generate_output_impl()` 与 `_merge_segment_translations()` 中，且翻译线程没有拿到
    `target_lang`；需要把「目标语言」和「是否按语言命名」两个状态一起传进翻译池与分段合并。
  - 新建开关放在「输入输出」页输出选项两列网格的右列第二行，与「允许同时运行多个实例（多开）」同行右侧；
    该行较短，需避免换行/重叠。
- **改动**：
  - `app.py`：`TARGET_LANG_FILE_CODES`（`zh-cn→zh`、`zh-tw→zh-tw`、`en/ja/ko/ru/fr` 原样）、
    `target_lang_file_code()`、`translated_suffix(target_lang='zh-cn', file_type='.srt', use_target_lang=False)`：
    未开启返回 `.tg.srt` / `.tg.lrc`，开启后返回 `.zh.srt` / `.zh-tw.lrc` 等。
  - `ConcurrentTranslationPool` 新增类变量 `target_lang`、`name_by_target_lang`，由 `MainWorker.run()` 启动翻译池前
    从界面同步；`_translate_one_impl()` 传给 `_generate_output_impl()`；`_merge_segment_translations()` 新增
    `target_lang`、`name_by_target_lang` 可选参数（默认 `zh-cn` / `False` 兼容旧调用），单文件/分段/双语 combine
    右侧文件统一走 `translated_suffix()`；原文 `.srt`、原 LRC `.orig.lrc`、`.combine.*` 名称不变。
  - 界面：新增 `name_by_target_lang_checkbox`（`QCheckBox`），文案三语 key
    `io_name_by_target_lang_label`（zh「以目标语言命名字幕文件」/ en / ja）与 `io_name_by_target_lang_tip`
    （zh「当前命名状态：{example}」/ en / ja）；与 `allow_multi_instance_checkbox` 放入同一 `QHBoxLayout`（中间 stretch）。
    `_update_naming_tooltip()` 跟随勾选、`target_lang` 与 `output_type_combo` 变化刷新 tooltip：未勾选
    `当前命名状态：xxx.tg.srt`，勾选 `当前命名状态：xxx.zh.srt`，切繁中 `当前命名状态：xxx.zh-tw.srt`，切 LRC `当前命名状态：xxx.zh-tw.lrc`。
  - 配置：`gui_settings.yaml` 新增 `name_by_target_lang`（默认 `false`），`save_config()/load_config()` 读写；
    安装版 `_internal\gui_settings.yaml` 的 `output_dir` 改为 `E:\Program\VoiceTransl\_internal\project\cache`。
  - `SKILL.md` 示例命名同步回默认 `source.tg.srt` / `source.tg.lrc`；根 README 构建/部署/速查路径改为新安装目录。
- **证据 / 验证**：
  - `test_translated_filenames_include_target_language_code`：默认 `input.tg.srt`；勾选 `zh-cn → input.zh.srt`；
    双语 LRC 默认 `input.tg.lrc`、勾选 `en → input.en.lrc`；分段合并默认 `final.tg.srt`、勾选 `ja → final.ja.srt`；
    `zh-cn/zh-tw/ja` 代号映射断言通过。
  - `test_issue_regressions` + `test_translation_integration` 18 条通过；全量 173 条仅剩既有环境性失败
    （crispasr 源码树缺二进制/模型、headless skill、缺 tkinter）。
  - 离屏 Qt 960 宽实测：新开关 x=665..877（宽 212），多开 x=386..649（宽 263），间距 16px 不重叠；tooltip 依次
    `当前命名状态：xxx.tg.srt` → `当前命名状态：xxx.zh.srt` → `当前命名状态：xxx.zh-tw.srt` → `当前命名状态：xxx.zh-tw.lrc`。
  - `PyInstaller --clean --noconfirm app.spec --distpath dist_naming` 构建后，`robocopy /E /XD cache project
    /XF gui_settings.yaml` 覆盖 `E:\Program\VoiceTransl`；部署 EXE 与产物 SHA256 均为
    `f3a36fd88a177ec240c1869d7dd49fdcc4e7ae32187e882382d7d02b44ecc2c1`，归档 `app` 已含
    `name_by_target_lang` / `_update_naming_tooltip` / `io_name_by_target_lang_label`；模型与配置保留。
- **补充（19:43，对齐与文案）**：
  - 问题：右列两行原来各是独立 `QHBoxLayout` + stretch 靠右，长文案不同导致「点关闭时最小化到托盘」与
    「以目标语言命名字幕文件」的复选框框体左边缘差十几像素（截图红框处）。
  - 改动：右列改为嵌套 `QGridLayout`，`auto_shutdown`/`allow_multi` 放 col 0，`close_to_tray`/`name_by_target_lang`
    放 col 2（中间 stretch），两复选框同列左对齐；tooltip 文案「示例」改为「当前命名状态」
    （zh「当前命名状态：{example}」/ en「Current naming status: {example}」/ ja「現在の命名状態：{example}」）。
  - 验证：离屏 960 宽实测 `close_to_tray_checkbox` 与 `name_by_target_lang_checkbox` 均 x=665、w=212、h=23
    （y 分别 594/625）；tooltip 实测依次 `当前命名状态：xxx.tg.srt` → `当前命名状态：xxx.zh.srt` →
    `当前命名状态：xxx.zh-tw.srt` → `当前命名状态：xxx.zh-tw.lrc`。`test_issue_regressions` +
    `test_model_settings_sync` 41 条通过。重新打包 `dist_alignopt` 覆盖 `E:\Program\VoiceTransl`，
    部署 EXE 与产物 SHA256 均为 `09c5d94348c97189854f621285b81e189949a4c92c449c17cf1d26f0ea4d7426`，
    归档 `app` 已含 `right_grid` / `_update_naming_tooltip`。

### 1.31 支持 Sakura-14B-Qwen3 v2.0beta1（修复旧请求格式导致的输出 BUG）

- **发布状态**：暂不更新到线上（12-24 改动累计中，等后续一起统一推送/发版）。
- **现象**：把 `sakura-14b-qwen3-v2.0beta1-q6k.gguf` 放进 `llama/` 并在界面选「sakura（日语本地模型）」翻译后，
  日志疯狂刷 `错误的输出：翻译结果行数 与 原文行数 不一致`、反复「单句循环重试 / 拆分重试 / 重置会话」，速度极慢，
  且成片出现 `(Failed)原文`；有的批次直接输出上一批译文（复读）。
  - 真实引擎复现（安装版同一套 77 句听写稿 `9_sivr-204-1_LTX.json`，16 句/批，`contextNum=8`，v2 模型，修复前代码）：
    68 次「翻译结果行数 与 原文行数 不一致」、4 句 `(Failed)`、耗时 **73.1 s**；日志可见 `[test.json:1~16]` 反复
    「单句循环重试2次出错，重置会话 → 连续2次出错，尝试拆分重试 → 单句循环重试5次出错，填充原文」。
- **根因**：Sakura v2.0beta1 官方 README 改了请求约定（GGUF 内置模板也印证：模板里已没有 `enable_thinking` 分支）：
  1. **删除了 system prompt**；
  2. **前文翻译必须同时给原文与译文**，形式为
     `[{"role":"user","content":"前文原文"},{"role":"assistant","content":"前文译文"},{"role":"user","content":"待翻译文本"}]`。
  而 `GalTransl/Backend/SakuraTranslate.py` 沿用 v1.x 的多轮写法：
  `system(Sakura_SYSTEM_PROMPT010)` + `user: "(上轮翻译请求)"` + `assistant: 仅上一批译文` + `user: 新提示词`。
  v2 模型看到「一个没有对应原文的 assistant 回答」时，把上一批译文当作要续写的答案，直接复读上一批译文
  （或把两批内容混在一起），于是输出行数错位 → GalTransl 判定解析错误 → 指数级重试 → 最终填 `(Failed)`。
- **证据**：
  - 抓取 GGUF 元数据：`general.version = v2.0beta1`、`general.architecture = qwen3`；`tokenizer.chat_template` 只剩
    `system/user/assistant/tool` 常规分支，无 `enable_thinking` 预填 ` thinking` 块逻辑。
  - 直接 HTTP 探测（同一批 8 句新输入 + 16 句上一批译文）：
    - v1 风格历史（`user:"(上轮翻译请求)"` + `assistant:"上一批 16 句译文"`）→ 输出 **逐字复读上一批 16 句**；
    - v2 风格历史（`user:前文原文` + `assistant:前文译文`）→ 正常输出新 8 句，且术语/语气沿用上文。
  - 真实引擎同一 77 句语料 A/B（只改请求格式）：
    | 版本 | 行数不一致告警 | `(Failed)` 句数 | 耗时 |
    | --- | --- | --- | --- |
    | 修复前（旧请求格式） | 68 | 4 | 73.1 s |
    | 修复后（v2 成对历史 + 无 system） | 1（ASR 碎片被合并的瞬态，自动拆句恢复） | 0 | 15.2 s（打包后的 `translate.exe` 11.8 s） |
- **改动**：
  - `GalTransl/Backend/SakuraTranslate.py` 新增模块级函数：
    - `is_sakura_v2_model(model_name)`：仅对含 `sakura` 且带 `v2` 段（`-v2` / `-v2.0...` / `_v2` 等）的文件名生效；
    - `format_sakura_input_line(trans)`：统一输入行格式化（说话人包裹 + 换行转义），现输入行与历史原文共用；
    - `build_sakura_messages(...)`：v2 不发 system，历史按 `user(前文原文)` + `assistant(前文译文)` 成对追加；
      v1.x 保持原 `system + "(上轮翻译请求)" + 上一批译文` 写法（`galtransl-v3` 的 `legacy_history=False` 不变）。
  - `CSakuraTranslate.translate()`：对 v2 模型用 `_collect_restore_context_items(trans_list, contextNum)` 取上下文内
    已成功翻译的句子，原文走 `format_sakura_input_line`、译文走 `_format_restore_context_line`（含说话人「」形式，
    与模型实际输出一致），组成成对历史消息；其余流程（解析/重试/缓存）不变。
  - `app.py`：`MODEL_CATALOG` 新增 `sakura-v2-q6k`（`sakura-14b-qwen3-v2.0beta1-q6k.gguf`，12,121,936,160 B）与
    `sakura-v2-iq4xs`（`sakura-14b-qwen3-v2.0beta1-iq4xs.gguf`，8,180,360,480 B），源仓库
    `SakuraLLM/Sakura-14B-Qwen3-v2.0beta1-GGUF`（暂无魔搭镜像，走 hf-mirror 兜底）；`MODEL_LABELS` 与
    `MODEL_DOWNLOAD_GROUPS['translation']` 同步加入（排在 v1.5 两个之后，仍优先推荐 v1.5 q6k/iq4xs）。
  - 测试：新增 `tests/test_sakura_v2_prompt.py` 8 条（v2 识别、v2 无 system + 成对历史、首轮无历史、v1 旧格式回归、
    输入行格式、`translate()` 实际组装消息含说话人与上下文）；`tests/test_model_settings_sync.py` 新增 v2 目录条目断言。
- **验证**：
  - `tests.test_sakura_v2_prompt` 8/8 通过；`tests.test_model_settings_sync` 28/28 通过；全量 `unittest discover`
    182 条仅剩既有环境性失败（`test_crispasr_workflow` 3 error + 1 failure、`test_headless_skill`、`test_utils`）。
  - 修改后 v1.5 回归（同一 77 句、`sakura-14b-qwen3-v1.5-q6k.gguf`）：13 次行数告警、0 句 `(Failed)`、25.4 s；
    v1.x 请求消息在单测里与改动前逐字段一致。
  - 打包：`translate.spec` 重出 `translate.exe`（SHA256 `17de4678b05927ff7bc1f64b7730d7fc68938a16842a3a3785b97255a3b571dd`），
    归档内 `GalTransl.Backend.SakuraTranslate` 已含 `is_sakura_v2_model` / `build_sakura_messages` /
    `format_sakura_input_line`；`app.spec --distpath dist_pt_v2` 重出主程序（SHA256
    `e96431f77196d0be3df14b6345f76be9c18070c686dd14bd04aa68ef34ac7454`），归档 `app` 已含 `sakura-v2-q6k` /
    `v2.0beta1`；`robocopy /E /XD cache project /XF gui_settings.yaml` 覆盖 `E:\Program\VoiceTransl`（3535 文件、
    0 失败），模型 `*.gguf` 与 `gui_settings.yaml` 保留。
  - 打包后的 `translate.exe` 对 v2 模型实跑：`VOICETRANSL_PROGRESS {"done": 77, "total": 77, "seconds": 11}`、
    0 句 `(Failed)`。

### 1.32 最小化改为普通程序任务栏行为（不再自动缩进托盘）

- **发布状态**：暂不更新到线上（12-24 改动累计中，等后续一起统一推送/发版）。
- **现象 / 需求**：点窗口最小化按钮后窗口被藏进托盘并弹气泡「程序已最小化到托盘」，任务栏里没有窗口；
  用户要求最小化按普通 Windows 程序留在任务栏（已经另有「点关闭时最小化到托盘」开关负责关闭行为）。
- **根因**：`app.py` 的 `MainWindow.changeEvent()` 对 `QEvent.WindowStateChange` + `isMinimized()` 无条件
  执行 `QTimer.singleShot(0, self.hide)` 并 `tray_icon.showMessage(..., tray_minimized, ...)`，没有开关。
- **改动**：
  - `app.py`：`changeEvent()` 仅 `super().changeEvent(event)` 后调用拆分出的
    `_handle_window_state_event(event)`；该方法只保留 `ActivationChange` 失焦时 `_schedule_auto_save()`，
    删除最小化隐藏与气泡通知。`closeEvent()`（按 `close_to_tray_checkbox` 开关收进托盘并提示 `tray_close_hint`）、
    `restore_from_tray()` / `quit_from_tray()` 及托盘菜单不变。
  - `i18n.py`：删除 zh/en/ja 三处已无引用的 `tray_minimized` 文案。
  - 测试：新增 `tests/test_minimize_behavior.py` 3 条（最小化事件不 hide / 不弹托盘消息；失焦仍延迟保存；
    `close_to_tray` 勾选走托盘、不勾选真正退出）。
- **验证**：`tests.test_minimize_behavior` 3/3 通过；全量 `unittest discover` 185 条仅剩既有环境性失败
  （crispasr_workflow / headless_skill / test_utils）；`PyInstaller --clean --noconfirm app.spec
  --distpath dist_minimize` 后 `robocopy /E /XD cache project /XF gui_settings.yaml` 覆盖
  `E:\Program\VoiceTransl`；部署 `VoiceTransl.exe` SHA256
  `f77a4dbf120134e25e56df26b6e4e7ee679c8e1f0cdb88d895418d7d18a2acf0`，`translate.exe` 保持
  `17de4678b05927ff7bc1f64b7730d7fc68938a16842a3a3785b97255a3b571dd`；归档 `app` 已含
  `_handle_window_state_event`、已无 `tray_minimized`；模型 `*.gguf` 与 `gui_settings.yaml` 保留。

### 1.33 听写句子长度新增「沿用参数文件」锁 + 输出选项对调/居中 + 输出目标默认「目标」

- **发布状态**：暂不更新到线上（12-24 起改动继续累计，等齐了一次性推送/发版）。
- **现象 / 需求**（2026-12-26 用户四项）：
  1. 「听写句子长度」滑条容易误触，需要一个默认勾选的「沿用参数文件」复选框；勾选后滑条置灰不可拖动。
  2. 「完成后自动关机」与「以目标语言命名字幕文件」位置对调。
  3. 对调后，原来居中的那两项（自动关机/多开 → 命名/多开）明显贴着右列，要整体左移，尽量在左右两列之间视觉居中。
  4. 「输出目标」默认值改为「目标」。
- **根因 / 设计**：
  - 原实现只有滑条值 `0` 才等于「沿用参数文件」，滑条本身始终可拖；而它一旦非 0 就会被换算成
    `--max-len`（1.2 的 3 字碎片教训），误触代价大。新增持久化键 `asr_use_param_file`（默认 `true`）：
    勾选时 `effective_asr_max_chars()` 返回 `0`（`_build_crispasr_command` 不追加 `--max-len`，由
    `crispasr/param.txt` 决定）；只有「取消勾选 **且** 开启听写」时滑条才可调；勾选时隐藏右侧「约 N 字」
    标签，把宽度让给滑条。滑条原始值仍照旧存 `asr_max_chars`，取消勾选即可恢复。
  - 选项区旧布局：`option_layout` 两列（col0 = 用源目录/不保存原始字幕，col1 = 嵌套 `right_grid`：
    col0 自动关机+多开、col2 托盘+命名）。`right_grid` 列宽 263+16+212 已超过分到的 491px，所以中列紧挨右列
    （视觉间隙 16px）而左侧空一大段。改为**三列网格**（列 0 = 左、列 2 = 中、列 4 = 右，行列不变）
    + 两个等权 stretch 间隙列（列 1、列 3），剩余宽度对半分给左右间隙，中列自动落在左右两列
    可见文字的视觉正中；右列仍贴右边缘（与「文件格式」下拉框右端对齐）。
  - 对调后：中列 = 以目标语言命名字幕文件（行 0）/ 允许同时运行多个实例（行 1）；
    右列 = 点关闭时最小化到托盘（行 0）/ 完成后自动关机（行 1）；左列不变。
  - 「输出目标」下拉框初始化由 `setCurrentIndex(0)`（原文）改为 `findData('目标')`；`load_config()`
    在既没有 `output_target` 也没有旧 `output_format` 时的兜底由 `双语SRT` 改为 `目标SRT`。已有保存值不动。
- **改动**：
  - `app.py`
    - `initInputOutputTab()`：长度行 `[听写句子长度][滑条][约 N 字][☑ 沿用参数文件]`，复选框默认勾选，
      接 `toggled → _update_asr_length_controls`；末尾调用 `_update_asr_length_controls()` 初始化灰化状态。
    - 新增 `_update_asr_length_controls()`（转录开关 + 勾选状态共同决定滑条 enabled）与
      `effective_asr_max_chars()`；`_update_asr_length_label()` 在勾选时 `asr_length_value.setVisible(False)`、
      取消勾选时恢复并按值显示「约 N 字 / 沿用参数文件」，并刷新勾选框 tooltip。
    - `update_processing_controls()` 的滑条使能改调 `_update_asr_length_controls()`。
    - 生效值调用点统一改用 `effective_asr_max_chars()`：`MainWindow.run_worker()`（原 `asr_length_slider.value()`）
      与离线自测 `_run_offline_asr_test`（原 `self.master.asr_length_slider.value()`）。
    - `save_config()` 增加 `asr_use_param_file`；`load_config()` 读 `asr_use_param_file`，旧配置缺键时
      按 `asr_max_chars == 0` 推断（0 → 勾选沿用参数文件；>5 的明确自定义值 → 不勾选保持可调），再刷新控件。
    - `_retranslate_ui()` 的 `text_bindings` 增加 `asr_use_param_file_checkbox`。
    - 选项区：删除 `right_grid` 嵌套布局；`option_layout` 改三列 + 列 1/3 各放一个
      `QSpacerItem(0, 0, QSizePolicy.Expanding, QSizePolicy.Minimum)` 并 `setColumnStretch(1)/(3, 1)`；
      控件落位见上；导入列表补 `QSpacerItem`。
    - `output_target_combo` 默认选 `目标`；`load_config()` 旧格式兜底 `目标SRT`。
  - `i18n.py`：三语新增 `asr_use_param_file_checkbox` / `asr_use_param_file_tip`。
  - `tests/test_asr_length_controls.py`：新增 5 条（勾选 → 滑条禁用/生效 0/数值标签隐藏/tooltip 更新；
    取消勾选 → 滑条可调且取滑条值；取消勾选且值 0 → 仍回退参数文件；转录关闭时无论勾选都禁用；三语 key 齐全）。
- **验证**：
  - 单测：`tests.test_asr_length_controls` 5/5；`test_issue_regressions` + `test_model_settings_sync` 合计 47 条通过；
    全量 `unittest discover -s tests` 190 条，仅剩既有环境性失败（`test_crispasr_workflow` 3 error + 1 failure、
    `test_utils` 缺 turtle、`test_headless_skill`）。
  - 离屏 Qt 实测布局（1180×820，字符串宽 = 字体实测，`x` 为窗口坐标）：
    - 输出选项（改后）：左列 x=42..305（最长文字尾 305）；中列 x=368..631（命名/多开）；右列 x=694..889
      （托盘/自动关机，右端 889 与「文件格式」下拉框一致）。行 1 可见间隙 368-305=63 / 694-631=63；
      行 0 为 131 / 114（该行中列文字更短，属正常）。改前：中列 x=398..661、右列 677..889，行 1 间隙
      93 / 16。窗口 960×700：中列 362..625、右列 682..877，行 1 间隙 57 / 57；窗口 1400×820：173 / 173。
      （英文/日文下窗口内容最小宽度已超过 1180，三列取自然宽度，间隙退化为 8px，与改动前一致。）
    - 长度行（1180 宽）：勾选时 `沿用参数文件` 复选框 x=762..889（就在原状态文字位置），滑条 132..756 置灰
      `enabled=False`，数值标签隐藏；取消勾选且值 20：滑条 132..640 可调、数值标签 646..756 显示「约 20 字」、
      复选框仍 762..889。
  - 离屏配置场景（`os.chdir` 打桩指向沙箱配置）：无配置文件/`asr_max_chars: 0` 无键 → checked、滑条禁用、
    effective 0、`output_target=目标`(idx 1)；旧配置 `asr_max_chars: 20` 无键 → unchecked、可调、effective 20；
    `asr_use_param_file: false` + 15 → unchecked、可调、15；`asr_use_param_file: true` + 20 → checked、禁用、0；
    去掉 `output_target`/`output_format` 键 → 目标。
  - 打包部署：`PyInstaller --clean --noconfirm app.spec --distpath dist_ui1226`（113 s，EXIT=0）；
    `robocopy .\dist_ui1226\VoiceTransl E:\Program\VoiceTransl /E /XD cache project /XF gui_settings.yaml`
    → 3535 文件，0 失败；部署 `VoiceTransl.exe` SHA256 `be53614f7a0c802647727e18ee93b550d7203b9e92a122efd5eeb710348a300a`
    （与构建产物一致，该包随后被 1.34 覆盖），`translate.exe` 保持 `17de4678…b571dd`；打包归档 `app` 已含 `effective_asr_max_chars` /
    `_update_asr_length_controls` / `asr_use_param_file_checkbox`，`PYZ` 内 `i18n` 含两个新 key 与中文文案；
    `gui_settings.yaml`、模型与 `param.txt`（与模板逐字相同）保留；dist EXE 离屏启动 10 s 存活、无异常退出。

### 1.34 修复 1.33 两处 UI 缺陷：未勾选时「沿用参数文件」文案重复 + 滑条禁用仍画主题青色

- **发布状态**：同 1.33，仅本地 + 安装版，未推线上。
- **现象**（用户 2026-12-26 13:37 截图）：取消勾选「沿用参数文件」且滑条在 0 时，行内出现
  `沿用参数文件   ☐ 沿用参数文件` 两段相同文字；另外勾选（滑条禁用）时圆点/已填充轨道仍是主题青色，
  看不出已禁用，用户要求勾选后箭头指向的圆点变灰。
- **根因**：
  1. `_update_asr_length_label()` 未勾选分支仍把滑条值 0 显示成 `asr_length_default`（「沿用参数文件」），
     而这段文字此时同时是勾选框标签 → 重复。
  2. qfluentwidgets `Slider.paintEvent` / `SliderHandle.paintEvent` 不看 enabled：`setEnabled(False)`
     只屏蔽鼠标事件；手柄色 `lightHandleColor/darkHandleColor`、轨道 `lightGrooveColor/darkGrooveColor`
     保持无效色，每帧回落 `themeColor()` 仍画主题青色。
- **改动**：
  - `app.py`：新增 `_GrayDisabledSlider(QSlider)`——重写 `setEnabled`，禁用时把圆点与已填充轨道色设为
    `#A6A6A6`，启用时设回无效色 `QColor()`（绘制时继续跟随主题色）；`asr_length_slider` 改用它。
  - `_update_asr_length_label()`：只在「未勾选 **且** 滑条值 > 0」显示「约 N 字」；勾选或值为 0 都隐藏
    数值标签（值为 0 与沿用参数文件等效，已在勾选框 tooltip 注明）。
  - `i18n.py`：删除已无引用的 `asr_length_default`（zh/en/ja），`asr_use_param_file_tip` 三语补
    「滑条停在 0 时仍沿用参数文件」。
  - `tests/test_asr_length_controls.py`：未勾选 0 改为断言数值标签隐藏；新增 `GrayDisabledSliderTests`
    1 条（禁用 → 灰、启用 → 恢复无效色）。
- **验证**：
  - 单测：`test_asr_length_controls` 6/6；全量 191 条仅剩既有环境性失败。
  - 离屏实测（窗口显示后）：勾选 → `handle=#a6a6a6`、`groove=#a6a6a6`、滑条 `enabled=False`、数值标签隐藏、
    `effective=0`；未勾选且值 0 → 数值标签隐藏、手柄为无效色（跟随主题）、`effective=0`；未勾选且值 20 →
    数值标签显示「约 20 字」、`effective=20`；再勾选 → 又变灰、`effective=0`、标签隐藏。
  - 打包部署：`PyInstaller --clean --noconfirm app.spec --distpath dist_ui1226b`（136 s，EXIT=0；旧
    `dist_ui1226` 删除被沙箱安全策略拦下，故改用新目录名）；归档 `app` 含 `_GrayDisabledSlider` /
    `_apply_disabled_style` / `_DISABLED_COLOR` / `effective_asr_max_chars` / `saved_use_param_file`；
    `robocopy .\dist_ui1226b\VoiceTransl E:\Program\VoiceTransl /E /XD cache project /XF gui_settings.yaml`
    → 3536 文件、0 失败；部署 `VoiceTransl.exe` SHA256
    `42ded6b37ac77aef012fc24cf5d460d49c82a16b2a902aecf1c00b1dff6e9a6d`（与构建产物一致），
    `translate.exe` 仍为 `17de4678…b571dd`；dist EXE 离屏启动 8 s 存活。
  - 安装版 `gui_settings.yaml`：用户 13:40 测试时已把 `asr_use_param_file` 写成 `false`，按「默认勾选」
    恢复为 `true`（`asr_max_chars` 仍为 0，下次启动即为勾选+灰滑条状态）。

### 1.35 进度条显示「预估用时（已用时）」+ 模型下载等下载处显示实时速度与预估用时

> 注：其中「进度条预估用时」已于 1.38 按用户要求取消（误差太大）；下载处的速度/预估用时保留。

- **发布状态**：同前，仅本地 + 安装版，未推线上。
- **需求**（2026-12-26 第二轮）：
  1. 进度条「已用时」前面加「预估用时」，例如 `预估用时：1小时3分钟x秒（已用时：5分20秒）`。
  2. 模型下载等 3 处下载显示实时下载速度和预估用时。
- **设计 / 改动**：
  - `app.py` 新增纯函数便于单测：
    - `_estimate_total_seconds(elapsed, percent)`：总用时 ≈ 已用时 × 100 / 百分比；百分比 ≤ 0.5% 或已用时 0
      时返回 `None`（进度太低乘出来全是噪声），结果钳到 ≥ 已用时。
    - `_format_transfer_speed(bps)`：≥1 MB/s 显示 `12.3 MB/s`，否则 `850 KB/s` / `12 B/s`。
    - `_estimate_remaining_seconds(remaining, speed)`；速度未知返回 `None`。
    - `_TransferRateMeter`：按两次采样的字节增量算瞬时速度再做指数平滑（默认 0.4）；字节数回落（换源/重试）
      自动清零重来；`eta(done, total)` 求剩余时间。
  - `TaskProgressRow.set_duration(seconds, finished, percent=None)`：进行中且能估算 → `progress_eta_elapsed`
    「预估用时：E（已用时：X）」；估算不了（进度 0/过低、失败/取消冻结）仍只显示「已用时：X」；正常结束仍
    「总用时：X」。`_refresh_elapsed()` 给每条运行中的子任务传 `percent=row.strip._percent`。
  - `TaskProgressBoard._refresh_elapsed()` 的总进度行同理用 `_overall_percent()`（从 `_refresh_global()` 抽出）
    估算；完成/取消逻辑不变。
  - 列宽：实测 9pt 下最长串「预估用时：12小时34分56秒（已用时：12小时34分56秒）」= 403px，
    `PROGRESS_TIME_WIDTH` 146 → **408**；文件名列受窗口挤压时自适应收窄
    （`TaskProgressRow.resizeEvent`：先按其他固定列 644px + 进度条最小 110px 反算，钳在 150~260），
    避免最小窗口下进度条被挤没。1180 宽实测：面板 1156 时子条 228px、总条 490px，右端对齐 1142；
    960 窗口（面板 936）时文件名收至 158、子条仍有 110px。
  - 模型下载弹窗（`_start_model_download`，听写模型 / 对齐模型 / 离线翻译模型 3 个「下载模型」按钮共用）：
    `tick()` 里用 `_TransferRateMeter` 以 200ms 周期采样，`model_setup_progress` 三语格式改为带
    `{speed}`、`{eta}`（未知时显示 `--`），如「听写模型　42%（已下载 512 MB · 12.3 MB/s · 预估用时 3分05秒）」。
  - VAD 权重自动下载（`_ensure_vad_model_ready`）：进度继续折算进当前任务百分比，另外每 2 秒向日志写一行
    `vad_download_progress`（百分比、MB/总 MB、实时速度、预估用时；新 key 三语齐全）。
  - `i18n.py`：新增 `progress_eta_elapsed`、`vad_download_progress`，`model_setup_progress` 三语加 `{speed}/{eta}`。
- **验证**：
  - 新增 `tests/test_download_speed_eta.py` 7 条（速度单位、剩余时间、总用时估算边界、速度平滑与换源重置、
    三语 key 齐全、用户示例格式逐字比对、下载弹窗/VAD 日志文案）；`tests/test_progress_rows_elapsed.py` 新增
    `test_running_rows_and_global_show_estimated_total_with_elapsed`（0% 只显示已用时 → 25% 显示
    「预估用时：4分20秒（已用时：1分05秒）」→ 回到 0% 退回已用时 → done 恢复「总用时：1分05秒」）。
  - 全量 `unittest discover -s tests` 200 条，仅剩既有环境性失败。
  - 离屏实测（见上列宽数据）；`_estimate_total_seconds(65, 25)=260` 等。
  - 打包 `dist_ui1226c`（`app.spec`，EXIT=0），归档 `app` 含 `_estimate_total_seconds` / `_format_transfer_speed` /
    `_TransferRateMeter` / `_overall_percent` 及两个新 i18n key，`PYZ` 内 `i18n` 含 `{speed}`、`预估用时：{eta}`；
    `robocopy .\dist_ui1226c\VoiceTransl E:\Program\VoiceTransl /E /XD cache project /XF gui_settings.yaml log.log`
    → 3535 复制 / 1 跳过（log.log）/ 0 失败；部署 `VoiceTransl.exe` SHA256
    `6f99672ddeb8420bb8563e324b400221b4e26ac7af8608861c84c42fa804f8c9`（与构建产物一致），`translate.exe` 未变；
    dist EXE 离屏启动 8 s 存活；`gui_settings.yaml` 保留（13:46 用户运行后已自动写入 `asr_use_param_file: true`）。

### 1.36 模型下载进度对话框：居中到主窗口 + 加高 + 文案分多行换行

- **发布状态**：同前，仅本地 + 安装版，未推线上。
- **现象 / 需求**（2026-12-26 第三轮）：1.35 把速度、预估用时拼进同一行后，下载对话框又宽又扁——长模型名
  `Sakura 14B Qwen3 v2.0beta1 · q6k（质量最高）· 擅长日语→中文` + 百分比 + MB + 速度 + 预估全挤在一行，
  对话框被 QLabel 撑得很宽；且 QProgressDialog 未显式定位，没落在主窗口正中。用户要求：整体居中、
  窗口加高、该换行的换行。
- **根因**：`model_setup_progress` 单行文本无 `\n`，`QProgressDialog` 的默认 label 不换行（wordWrap=False），
  `setMinimumWidth(420)` 只是下限，实际宽度由单行文本 sizeHint 决定；没有对对话框调用 move/居中。
- **改动**：
  - `i18n.py`：`model_setup_progress` 三语改为三行模板（`\n` 分隔）并新增 `{total_mb}`：
    zh `正在下载：{label}\n{percent}%　已下载 {mb} / {total_mb} MB\n速度：{speed}　预估用时：{eta}`；
    en `Downloading: {label}\n{percent}%  {mb} / {total_mb} MB downloaded\nSpeed: {speed}  Est. time: {eta}`；
    ja `ダウンロード中：{label}\n{percent}%　{mb} / {total_mb} MB 済み\n速度：{speed}　予想時間：{eta}`。
  - `app.py` `_start_model_download()`：取 `dialog.findChild(QLabel)` 开 `setWordWrap(True)`、
    左上对齐（长模型名在固定宽度内自动折行）；`dialog.setFixedSize(540, 230)` 固定尺寸（替代
    `setMinimumWidth(420)`），`show()` 后调用新增的 `MainWindow._center_dialog_on_main(dialog)`
    （按 `self.frameGeometry().center()` 对齐 `dialog.frameGeometry()` 并 `move`），`tick()` 传 `total_mb`。
  - `tests/test_download_speed_eta.py`：改断言三行格式（第 1 行「正在下载：听写模型」、第 2 行含 MB 进度、
    第 3 行「速度：12.3 MB/s　预估用时：3分05秒」）；新增 `CenterDialogTests` 1 条（对话框中心 == 主窗口中心）。
- **验证**：`tests.test_download_speed_eta` 8/8、`test_progress_rows_elapsed` 3/3；全量 201 条仅既有环境性失败；
  离屏原型（QProgressDialog 540×230 + wordWrap + 模型名/进度/速度三行）实测 label 区 518×157、对话框中心
  (691,491) 与主窗口中心 (691,491) 重合；打包 `dist_ui1226d`（EXIT=0），归档 `app` 含
  `_center_dialog_on_main` / `setFixedSize` / `setWordWrap`，`PYZ` 内 `i18n` 含 `正在下载：{label}\n` 与 `{total_mb}`；
  `robocopy ... /XF gui_settings.yaml log.log` 覆盖安装版 0 失败，部署 `VoiceTransl.exe` SHA256
  `d418f33865edcd0ba89cc008134c6ca0c3e33bd0b37d759ba44895ee5516b8c9`（与构建产物一致），dist EXE 离屏启动 8 s 存活；
  `gui_settings.yaml` 保留（`asr_use_param_file: true`）。

### 1.37 模型下载对话框美化：去掉大片空白 + 已下载数字补单位 MB + 圆角进度条

- **发布状态**：同前，仅本地 + 安装版，未推线上。
- **现象**（用户 14:05 截图）：1.36 固定 540×230 后，文字只占顶部 ~55px，到进度条之间空出约 100px；
  第二行「0% 已下载 0 / 7801 MB」里已下载的数字没有单位；进度条右侧还多出一个 QProgressBar 自带的「0%」
  （和文案里的百分比重复）。
- **改动**（`app.py` `_start_model_download` 与模块级工具）：
  - 高度不再写死 230：`setFixedWidth(540)`，每次 `setLabelText` 后调用 `_center_dialog_on_main(dialog)`
    （内部 `adjustSize()` 按实际行数/换行收缩高度并重新居中）。实测 3 行普通模型 129px、长名换行 143px，
    基本无空白；打开瞬间就用三行 0% 模板填好，不闪短框。
  - 文案单位：`model_setup_progress` 第二行改成 `{percent}%　已下载 {mb} MB / {total_mb} MB`（en/ja 同步）；
    新增 `_format_mb_text(bytes)`：<100 MB 保留 1 位小数（`0.0 MB` / `0.4 MB`），否则取整（`512 MB` / `7801 MB`）。
  - 进度条：`findChild(QProgressBar)` → `setTextVisible(False)` 去掉外部自带的「0%」，`setFixedHeight(14)`，
    QSS 圆角蓝条（边框 #C9C9C9、圆角 4、底色 #F3F3F3、chunk #2E9BFF）；标签 `setContentsMargins(4,8,4,6)` 增加留白；
    速度/预估未知时显示 `…` 而不是 `--`。
  - `tests/test_download_speed_eta.py`：第二行断言改为 `42%　已下载 512 MB / 2048 MB`；新增
    `test_format_mb_text_keeps_decimal_only_when_small`。
- **验证**：真实 Windows 样式渲染（`WA_DontShowOnScreen` + `dialog.grab()`）对比改前 540×230 只剩一条缝：
  改后 3 行 129px / 换行 143px，文案三行贴顶、进度条蓝色圆角、右侧无游离「0%」、取消按钮右下；
  `test_download_speed_eta` 9 条全过，全量 202 条仅既有环境性失败；打包 `dist_ui1226e`（EXIT=0），归档 `app`
  含 `_format_mb_text` / `QProgressBar` / `setTextVisible` 等、`PYZ` 内 `i18n` 含 `已下载 {mb} MB / {total_mb} MB`；
  `robocopy ... /XF gui_settings.yaml log.log` 覆盖安装版 0 失败，部署 `VoiceTransl.exe` SHA256
  `5e589314654775741d7820e192d4b6f470a908882faf77a36a1140c61e08c93f`（与构建产物一致），dist EXE 离屏启动 8 s 存活。

### 1.38 取消进度条「预估用时」+ 修复用时列右侧大片空白

- **发布状态**：同前，仅本地 + 安装版，未推线上。
- **用户反馈**（2026-12-26 14:31 截图）：
  1. 进度条右侧空出很大一块（红框区域）：用时列宽 408~420px，文案「预估用时：6分40秒（已用时：20秒）」只占 ~190px 且左对齐，右边 ~180px 全是空白。
  2. 预估用时误差太大、和总用时完全对不上（20 秒时估 6 分 40 秒，实测听写完成远早于此），要求进度条直接取消预估用时。
- **背景**：14:30 前后源码里还留着一版未接线的「按阶段权重估算」试验代码（`ETA_STAGE_KEYS` / `_TaskEtaTracker`
  / `_normalize_stage_shares` 等，且 `_refresh_elapsed` 调 `set_duration(percent=…)` 而函数签名已改成
  `estimate=`，属于半成品、运行即 TypeError）。根因是进度条百分比由 `TASK_STAGE_RANGES` 阶段区间拼出来
  （刚开始听写就是 5%），拿它反推总时长必然不准。
- **改动**：
  - `app.py`：删除 `ETA_STAGE_KEYS`/`DEFAULT_STAGE_SHARES`/`_normalize_stage_shares`/`_stage_fraction`/
    `_TaskEtaTracker` 整块试验代码；`TaskProgressRow.set_duration(seconds=None, finished=True)` 恢复为
    进行中「已用时：X」/ 正常结束「总用时：X」/ 失败取消「已用时：X」；`_refresh_elapsed()` 子任务不再传
    percent、总进度只在 `progress_elapsed` / `progress_total_elapsed` 间切换；`_refresh_global()` 仍用
    `_overall_percent()`（无预估依赖）。
  - 列宽 / 对齐：`PROGRESS_TIME_WIDTH` 420 → **146**（9pt 最长「已用时：12小时34分」143px，
    `PROGRESS_TIME_MIN_WIDTH` 删除）；`name_label` 恢复 `setFixedWidth(300)`、`resizeEvent` 恢复只做 `_elide()`；
    用时列（子任务 `duration_label` 与全局 `elapsed_label`）改为 **右对齐** `Qt.AlignRight | AlignVCenter`，
    文字顶到面板右缘，短文案的空余留在百分比与用时之间而不是右侧（彻底消除截图里的红框空白）。
  - `i18n.py`：删除 `progress_eta_elapsed`（zh/en/ja）。
  - 下载相关不动：模型下载弹窗、VAD 日志的「速度/预估用时」保留（那是按字节÷速度算的，准确）。
  - 测试：`test_progress_rows_elapsed.py` 把预估用例改为 `test_progress_bars_no_longer_show_estimated_total`
    + 新增 `test_time_column_hugs_right_edge_without_trailing_blank`（列宽 146、右对齐、右缘贴面板）；
    `test_download_speed_eta.py` 删除 `_estimate_total_seconds` 用例、key 列表去掉 `progress_eta_elapsed`、
    新增断言三语都不再有该 key。
- **验证**：`test_progress_rows_elapsed` 3 条、`test_download_speed_eta` 9 条通过；全量 202 条仅既有环境性失败；
  离屏实测：面板 1040 宽 → 用时列 x=880..1026（面板右 1040，右边距 14 与原来一致）、进度条 334px；
  1156 → 450px；936 最小宽度 → 230px（不再需要压缩文件名列）。打包 `dist_ui1226f`（EXIT=0），归档 `app`
  已无 `_TaskEtaTracker`/`_estimate_total_seconds`/`progress_eta_elapsed`，`PYZ` 内 `i18n` 无该 key；
  `robocopy ... /XF gui_settings.yaml log.log` 覆盖安装版 0 失败，部署 `VoiceTransl.exe` SHA256
  `17d18754740ac44aaf2010b3978141cb2282b04fb7404e19ac934aa31eb7af3b`（与构建产物一致），dist EXE 离屏启动 8 s 存活。

### 1.39 进度条用时列按文案宽度实时收缩（消除百分比与用时之间的空白）

- **发布状态**：同前，仅本地 + 安装版，未推线上。
- **现象**（用户 14:40 截图）：1.38 把用时列改成 146px 定宽 + 右对齐后，空白从"用时右侧"挪到了"5% 与
  「已用时：1分13秒」之间"（实测约 90px）：文字只有 ~87~117px 宽，定宽 146px 多出 30~60px，加上
  百分比列右对齐留白，看起来仍是一大段空。
- **改动**：
  - `app.py`：新增 `TaskProgressBoard._sync_time_column_width()`——每次 `_refresh_elapsed()` / `reset()` 后，
    取全局行与所有子任务行当前用时文案的最大实测宽度 + 4px，夹在 `[PROGRESS_TIME_MIN_WIDTH=70,
    PROGRESS_TIME_WIDTH=146]`，统一设给 `elapsed_label` 与各 `duration_label` 的 `setFixedWidth`。
    所有行共用同一宽度、右对齐，进度条右端与百分比列位置保持一致，文案变长（9秒→10秒、跨小时）时自动加宽，
    最长仍以 146px 封顶。
  - 不改用时文案本身（仍是「已用时：X」/「总用时：X」）。
  - `tests/test_progress_rows_elapsed.py`：`test_time_column_hugs_right_edge_without_trailing_blank` 改为
    `test_time_column_hugs_text_without_trailing_blank`——短文案列宽 <100px、列宽 − 文字宽 ≤ 8px、
    全局行与子任务行左边缘一致（只隔 8px 布局间距）、12 小时超长文案仍回到 146px。
- **验证**：离屏实测 1079 宽面板（与用户截图同宽）：用时列 x=944..1065、宽 121px（文字 117px + 4），
  百分比列右缘 936，间距仅 8px，进度条 398px；同面板改前分钟级文案下空出约 90px。把文案换成
  「已用时：12小时34分」后列宽回到 146px、进度条 373px。`test_progress_rows_elapsed` 3 条、全量 202 条
  仅既有环境性失败。打包 `dist_ui1226g`（EXIT=0），归档 `app` 含 `_sync_time_column_width` /
  `PROGRESS_TIME_MIN_WIDTH`；`robocopy ... /XF gui_settings.yaml log.log` 覆盖安装版 0 失败，部署
  `VoiceTransl.exe` SHA256 `ca2f319b2ba21e77125f2e0217a818498274f6c4e07a90e824d11f2f8b1b4137`
  （与构建产物一致），dist EXE 离屏启动 8 s 存活。

### 1.40 v1.32 beta4：改名并打包发行 + fork 代码/程序上传 + 上游 PR #64 同步后续更新

- **需求**（2026-12-26 15:00）：
  1. 版本改名 `1.32 beta4`，打包最终落地文件（zip）；
  2. 把今天连同 12-24 起待上传的代码与新程序一起推到我的仓库 `loopcc/VoiceTransl-Fix-WinCUDA`；
  3. 对比原作者仓库的上游 PR（#64 仍 OPEN 未审核），把没提交的后续更新也补进 PR。
- **版本号同步**：`app.py` `APP_VERSION='1.32 beta4'`；`tests/test_encoding_resilience.py` 断言；
  `.github/workflows/build.yaml` `version` 默认值 `v1.32-beta4`；`vt-final/README.md` 当前版本 + 功能列表新增 7~11 条。
- **fork 仓库提交**（`E:\workspace\VoiceTransl\vt-final` → `origin/main`）：
  - `e130afa feat: v1.32 beta4 — Sakura v2 支持、命名开关、界面与下载体验更新`：把 12-24 起一直未提交的工作区
    改动全部纳入（`app.py`、`i18n.py`、`GalTransl/Backend/SakuraTranslate.py`、`SKILL.md`、`FIX_NOTES.md`、
    `README.md`、8 个测试文件 + 4 个新测试文件、`.github/workflows/build.yaml`）；`dist_*`、`build_*.log` 等
    构建产物不提交（`.gitignore` 已列 `dist/`，`dist_*` 为历史命名保持未跟踪）。
  - 随后提交本发行记录并推送（见下），tag `v1.32-beta4` 指到最终提交。
- **打包与发行**：
  - `PyInstaller --clean --noconfirm app.spec --distpath dist_beta4`（EXIT=0），补入
    `_internal/crispasr/cache/firered-vad.gguf`（2,357,952 字节，取自安装版），其余目录与 beta3 打包结构一致（无模型权重）。
  - `archive/release-1.32-beta4/VoiceTransl-v1.32-beta4-win-cuda.zip`：3540 个条目，
    2,035,807,791 字节，SHA256 `31a04dc7efe7161b898ae624233277ba93dd082103ce62313ba80a71e7a3b1ee`，
    `zipfile.testzip()` 无坏块，含 `VoiceTransl/_internal/crispasr/cache/firered-vad.gguf`。
  - EXE 归档校验：`app` 含 `'1.32 beta4'`、`_GrayDisabledSlider`、`_format_mb_text`、`_sync_time_column_width`；
    `translate.exe` 与 beta3 相同（`17de4678…b571dd`）。
  - GitHub release：`v1.32-beta4`（release id `498135100`，标题 `VoiceTransl 1.32 beta4`，说明见
    `archive/release-1.32-beta4/release_notes.md`），上传唯一资产 `VoiceTransl-v1.32-beta4-win-cuda.zip` 并
    设为 latest；发布地址 <https://github.com/loopcc/VoiceTransl-Fix-WinCUDA/releases/tag/v1.32-beta4>。
  - 本机 `E:\Program\VoiceTransl` 覆盖为 `dist_beta4`（`robocopy /E /XD cache project /XF gui_settings.yaml log.log`），
    保留 `gui_settings.yaml`、`project/`、模型与 VAD；部署 `VoiceTransl.exe` SHA256
    `3e0f114f53431958387adbb8752af9f077259b08d9e600d98dfd33241546cfff`（与构建产物一致）。
- **上游 PR #64 同步**（`E:\workspace\VoiceTransl\pr` 分支 `feat/1.32-beta`，base `upstream/main` `96fb599`）：
  - 对比结果：分支原在 `3c0e312`（已含 beta3 的 Hy-MT3 / TranslateGemma 更新），但缺 12-24 ~ 12-26 的全部更新：
    命名开关、Sakura v2 适配与推荐项、最小化行为、听写长度复选框、输出选项区三列、下载弹窗/速度、进度列等。
  - 同步文件（LF 换行，回退 fork 专属内容）：`app.py`（去掉 `APP_VERSION`/`REPO_URL`/`_window_title_base`，
    窗口标题恢复 `_("window_title")`，`btn_wiki` 链接恢复上游仓库）、`i18n.py`、
    `GalTransl/Backend/SakuraTranslate.py`、`tests/test_issue_regressions.py`、`test_model_settings_sync.py`、
    `test_progress_rows_elapsed.py`，新增 `test_asr_length_controls.py`、`test_download_speed_eta.py`、
    `test_minimize_behavior.py`、`test_sakura_v2_prompt.py`；不携带 fork 的 README/FIX_NOTES/版本号/打包产物/
    `test_encoding_resilience` 版本断言与 `test_single_instance` 仓库链接差异。
  - 提交 `d4988bd feat: 命名开关、Sakura v2、听写长度锁定与下载/进度面板体验更新`，推送
    `loopcc/VoiceTransl feat/1.32-beta`；PR #64 仍 `OPEN`、`MERGEABLE`，标题改为
    「feat: 解码容错、进度面板、本地模型配置、Sakura v2 与听写/输出体验更新」，说明顶部新增
    「2026-12-26 更新」段并更新测试统计。
  - pr 克隆下 `python -m unittest discover -s tests`：192 项，仅剩仓库既有环境性失败
    （`test_crispasr_workflow` 3 error + 1 failure、`test_utils` 缺 tkinter/turtle；`test_headless_skill` 为 fork 专属未带入）。
- **验证**：fork 全量 202 条仅既有环境性失败；`dist_beta4` 离屏启动 8 s 存活；release 资产上传后核对
  `state=uploaded`、大小 2,035,807,791 与本地一致、digest 与 SHA256 一致。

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
| `sakura-14b-qwen3-v1.5-iq4xs.gguf` | 7.6 GB | **v1.5 唯一保留**（2027-01-01 起；原 Q6_K 因成绩几乎一致且大 4 GB 已移除），12GB 显存可跑 | [SakuraLLM/Sakura-14B-Qwen3-v1.5-GGUF](https://huggingface.co/SakuraLLM/Sakura-14B-Qwen3-v1.5-GGUF) |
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

### 3.5 faster-whisper（CT2）模型 → 放到 `_internal/crispasr/faster_whisper/models/`

| 目录名 | 大小 | 说明 | 来源 |
| --- | --- | --- | --- |
| `faster-whisper-large-v3` | 2.9 GB | large-v3 的 CTranslate2 版（精度优先） | [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) |
| `faster-whisper-large-v3-turbo` | 1.6 GB | turbo 版（速度优先） | [mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) |

目录型模型（含 `model.bin` + 若干 json），由 `fw_asr` worker 执行；模型设置页可一键从魔搭下载。
2026-12-27 起从 `_internal/faster_whisper/models/` 迁到这里，与 gguf 统一管理；旧目录在程序启动时由
`_migrate_legacy_fw_models()` 自动搬过来（只搬新目录里没有的模型，不覆盖已有文件）。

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

### 1.41 新增 faster-whisper（CTranslate2）听写引擎：支持 faster-whisper-large-v3 与 turbo

- **发布状态**：仅本地 + 安装版（已部署并实测），未推线上。
- **需求**（2026-12-26 18:26）：用户实测 ggml-large-v3.bin（whisper.cpp 旧 ggml 版）慢到不可用，要求接入
  faster-whisper-large-v3 和 turbo 两个 CTranslate2 模型，识别速度更快。
- **背景/证据**：
  - 现有 crispasr 0.8.60 的 `--backend whisper` 只吃 whisper.cpp 旧 ggml 格式（文件头 `lmgg`，且连标准 GGUF
    都报 `bad magic`，见 12-26 排查记录）；Systran/faster-whisper-large-v3 的 `model.bin` 是 CTranslate2
    格式（目录型：model.bin + config.json + tokenizer.json + vocabulary.json + preprocessor_config.json），
    必须由 ctranslate2/faster_whisper 运行时执行。
  - 实测本机 RTX 4080S：130s 日语音频，CT2 turbo `float16` transcribe 1.2~1.6s（约 66~86x 实时，含模型
    加载约 40x），CT2 large-v3 约 14.3x 实时（3 小时片约 12~13 分钟）；同片 whisper.cpp turbo 42x、Haas v1.5 只覆盖 15%。
- **改动**：
  - 新增独立 worker `fw_asr.py`（+ `fw_asr.spec` → `fw_asr/fw_asr.exe`，onedir 294 MB）：
    - 读取 16k 单声道 wav → faster_whisper `WhisperModel(..., local_files_only=True)`，按
      `cuda/float16 → cuda/int8_float16 → cuda/int8 → cpu/int8` 逐级回退；默认 `vad_filter=True`
      （用 faster_whisper 自带的 silero VAD，实测 0–60s 纯音乐段不再幻觉「ご視聴ありがとうございました」），
      `condition_on_previous_text=False`，beam_size=5；
    - 输出与 crispasr 同格式 SRT（UTF-8 无 BOM），超长句按标点/最大字数（ja/zh/ko 48，其它 96）切分并按字数比例分配时间；
    - stdout 进度行 `FWASR_PROGRESS 37%`；`_setup_dll_paths()` 把 `crispasr/`（cublas64_12/cublasLt64_12/cudart64_12）
      加入 DLL 搜索目录（ctranslate2 的 `cudnn64_9.dll` 随 wheel 在包目录内）。
  - `app.py`：
    - 新常量 `_FW_ASR_CMD`、`FW_MODEL_ROOT=Path('faster_whisper')/'models'`；新增 `_is_faster_whisper_model()`
      / `_list_faster_whisper_models()` / `_list_asr_models()`，听写模型下拉框与刷新改为 gguf + 目录型模型合集；
    - `_recommended_backend_for_model()` 对目录型模型返回 `'faster-whisper'`（界面自动补进后端下拉框）；
    - `_process_single_audio()` 入口分流：目录型模型走新方法 `_process_single_audio_fw()`（起 `fw_asr/fw_asr`
      子进程、解析 `FWASR_PROGRESS` 折算进度、校验 SRT 非空、`rewrite_as_utf8` + `make_prompt`，下游翻译零改动）；
      不复制音频（Python 原生支持中文路径，省一次 3 小时 wav 拷贝）；显存让位复用 `_release_translation_model_for_asr`，
      `_model_mb()` 支持按目录求和；
    - 「测试听写」也支持目录型模型（跳过对齐器与 firerad VAD 检查）；
    - 模型目录新增 `asr-fw-large-v3`（Systran/faster-whisper-large-v3）与 `asr-fw-turbo`
      （mobiuslabsgmbh/faster-whisper-large-v3-turbo），`MODEL_CATALOG` 新增 `'files': [(文件名, 字节数), ...]`
      多文件 schema；`model_path()` 指向 `<dir>/<name>/model.bin`，`model_present()` 逐文件精确校验；
      `download_catalog_model()` 支持多文件顺序下载（跨文件累计进度、已存在且大小一致则跳过）；
      `model_download_urls(key)` 对多文件模型返回 model.bin 地址，新增 `_download_urls_for_source()`；
    - `_download_to()` 的 128KB 下限只对 `.gguf/.bin/.onnx` 生效（CT2 的 `configuration.json` 仅 64 字节，
      原写法会被误判为断流；小文件由调用方按预期字节数校验）；
    - 前端 `MODEL_LABELS` / `MODEL_DOWNLOAD_GROUPS['asr']` 增加两项（魔搭源国内直下，实测约 40 MB/s）。
  - `app.spec` 运行时目录列表追加 `'fw_asr'`；`fw_asr.spec` excludes 掉 onnxruntime hook 拖进来的
    pandas/scipy/numba/llvmlite/pydantic/hf_xet（体积 515 MB → 294 MB）。
  - `requirements.txt` 追加 `faster-whisper`；新增 `tests/test_faster_whisper.py`（6 条）；同步
    `tests/test_encoding_resilience.py`（多文件目录模型不要求 `.gguf` 后缀）与
    `tests/test_model_settings_sync.py`（asr 类允许 `faster_whisper/models`）。
- **验证**：
  - 单测 208 项，仅剩既有环境性失败 6 项（`test_crispasr_workflow` 3 error+1 failure、`test_headless_skill`、
    `test_utils`），新增 6 条全过。
  - 打包：`fw_asr.spec` → `fw_asr/`（294 MB）；`app.spec --distpath dist_fw` → 3.7 GB；robocopy 覆盖安装版成功
    （`fw_asr/fw_asr.exe` 19.9 MB 已落 `_internalw_asr\`）；模型拷入 `_internalaster_whisper\models\{faster-whisper-large-v3,-turbo}`（2.9 GB + 1.6 GB）。
  - 安装版 `_internalw_asrw_asr.exe` 以相对模型路径跑 130s 样本：58 条，25~49x 实时（含加载），GPU 路径正常。
  - 胶水端到端（`MainWorker._process_single_audio_fw` + 中文带空格路径 wav）：58 条 JSON，3.1s 完成。
  - 某长视频测试片源（2:59:45）全片安装版 worker + turbo：3107 条，用时 185.8s（58.0x 实时），覆盖语音 154.6 分钟（86.2%），
    >10s 空白仅 11 分钟；对照：Haas v1.5 为 916 条/15.0%/133 分钟空白，whisper.cpp turbo 为 5490 条/85.5%（多出重复句）。
    0–60s 纯音乐段无幻觉（直接从 57.33s 起识别）。large-v3 130s 样本 14.3x（推算全片约 12~13 分钟）。
  - 样例字幕：`E://workspace//VoiceTransl//jobs//fwtest//full_turbo.srt`。

---

### 1.42 下线旧 whisper.cpp ggml 听写路径（由同权重、更快的 faster-whisper 取代）

- **发布状态**：仅本地 + 安装版（已部署），未推线上。
- **需求**（2026-12-26 18:52）：用户确认 faster-whisper 与旧 whisper.cpp ggml 精度一致后，要求删掉重复的旧方案。
- **依据**：两者权重完全相同（turbo / large-v3 同一份 OpenAI 权重）；该长视频测试片源全片实测 CT2 turbo 3107 条 / 86.2% 覆盖 /
  185.8s，旧 whisper.cpp turbo 5490 条 / 85.5% / 257s（多出的条目主要是重复与碎片），且旧 ggml-large-v3 慢到不可用。
- **改动**：
  - `app.py`：`MODEL_CATALOG` 删除 `asr-whisper-turbo-f16`（含注释）、`MODEL_LABELS` 与 `MODEL_DOWNLOAD_GROUPS['asr']`
    同步删除；`_recommended_backend_for_model()` 去掉 `if 'whisper' in name: return 'whisper'` 分支
    （旧 ggml whisper 文件即使残留也不会再被自动选成 whisper 后端）。
  - 安装版：删除 `_internal\crispasr\whisper-large-v3-F16.gguf`（3.10 GB）与 `whisper-large-v3-turbo-F16.gguf`（1.62 GB），
    释放 4.7 GB；`crispasr.exe` 与 `whisper.dll` 保留（属 crispasr 发行体，其他后端不依赖它，删文件无副作用）。
  - 保留：Haas-ja v1.0/v1.5、Qwen3-ASR、强制对齐器、crispasr 其余后端与参数模板；faster-whisper 两个模型不变。
  - 测试：`tests/test_model_settings_sync.py` 移除/改写 whisper ggml 断言，改为断言该条目已不在目录/分组/标签中，
    且 `_recommended_backend_for_model('whisper-large-v3-turbo-F16.gguf')` 返回 None。
- **验证**：单测 208 项仅剩既有 6 项环境性失败；重新打包 `dist_fw2`（3.7 GB）并 robocopy 覆盖安装版，
  `VoiceTransl.exe` 与构建产物 SHA256 一致；安装版 `crispasr\*.gguf` 已无 whisper 旧模型，其余模型齐全；
  `gui_settings.yaml` 仍为 `faster-whisper-large-v3-turbo` / `faster-whisper`。

---

### 1.43 faster-whisper 改动上线：重打 beta4 包替换资产 + 推 fork/tag + PR #64 补交

- **需求**（2026-12-26 19:07）：把新修改（faster-whisper 听写引擎）与删除（旧 whisper.cpp ggml 路径）的代码上传；
  版本仍用 `1.32 beta4`；补充功能/删除/更新描述与测试结果；PR 也补充提交，原作者没有 faster-whisper 支持，注意与上游源码兼容。
- **精简与打包**：
  - `fw_asr.py`：新增 `_ensure_av_stub()`（worker 只喂 numpy，不调用 PyAV 解码；排除 av 后 import 期用占位模块兜底）；
    `fw_asr.spec` excludes 增加 `av`/`pydantic_core`，并在 Analysis 后过滤 `onnxruntime-directml` 残留的 `DirectML.dll`；
    运行包 294 MB → **194 MB**（压缩后约 83 MB）。
  - 重新构建 `fw_asr` 与主程序 `dist_fw3`（3.6 GB），补入 `_internal\crispasr\cache\firered-vad.gguf`（2,357,952 字节）。
  - 发行包 `VoiceTransl-v1.32-beta4-win-cuda.zip`：4,965 个条目、**2,119,153,242 字节**、
    SHA256 `298c24e19ca74da1d5100c888ffc2c6bd97e8048808b8aacb2d8a2de270daea2`（旧包 2,035,807,791 字节改名为
    `...-20261226-1456.zip.bak` 留档）；小于 GitHub 单资产 2 GiB（2,147,483,648）上限（余量约 28 MB）。
  - Release 498135100：删除旧资产 944989069 → 上传新包（同名 `VoiceTransl-v1.32-beta4-win-cuda.zip`）；
    release 正文与 `release_notes.md` 追加「2026-12-26 晚追加（版本仍为 1.32 beta4）」段：新增 2 个 CT2 模型与下载项、
    下线旧 whisper ggml、实测数据（turbo 3107 条/185.8s/86.2%、large-v3 14.3x 对照 Haas 916 条/15%）、测试结果与新包校验值。
- **代码推送**：
  - `vt-final` 先 rebase 到 `origin/main`（用户 15:00/16:42 在 GitHub 上改过 README 两处，保留其改动并在 README 主要改动
    新增第 12 条、特色列表更新 faster-whisper）；提交序列 `107e036`（新增引擎）→ `9dce521`（下线旧 whisper）→
    `a2bbd6e`（精简包体）→ `1acf933`（README）；`git push origin main` 成功；`v1.32-beta4` tag 强制更新到 `1acf933` 并推送。
- **PR #64 补交**（`E://workspace//VoiceTransl//pr` 分支 `feat/1.32-beta`）：
  - 从 `vt-final` 同步 `app.py`（按基线差异还原 fork 专属 6 处：去掉 `APP_VERSION`/`REPO_URL`/`_window_title_base`，
    窗口标题与 `btn_wiki` 链接恢复上游写法）、`app.spec`、`requirements.txt`（+faster-whisper）、新增 `fw_asr.py`/`fw_asr.spec`/
    `tests/test_faster_whisper.py`、更新 `tests/test_model_settings_sync.py` 与 `tests/test_encoding_resilience.py`（保留上游版，仅去掉 fork 专属的窗口标题版本测试）；
    与 `vt-final` 的 app.py 差异经 diff 确认只剩上述 6 处 fork 专属行。
  - 提交 `afdbf86 feat: 新增 faster-whisper(CTranslate2) 听写引擎，下线重复的 whisper.cpp ggml 路径` 并推送
    `origin feat/1.32-beta`；PR #64 仍 OPEN，正文顶部新增「2026-12-26 晚更新」段（新增/删除/上游兼容性/实测/测试），
    并把旧描述里后端自动切换的 `whisper` 示例改为 `faster-whisper`。
  - PR 分支测试：`python -m unittest discover -s tests` 共 198 项，仅剩仓库既有环境性失败 5 项
    （`test_crispasr_workflow` 3 error + 1 failure、`test_utils` 缺 tkinter/turtle），无新增失败。
- **安装版说明**：用户 18:59 起正在跑长视频测试片源翻译任务，`VoiceTransl.exe` 被占用，未在任务运行中覆盖安装目录；
  安装目录当前是 18:57 部署的 `dist_fw2`（功能与最终版一致，仅 `fw_asr` 为 294 MB 旧包体），待任务结束/关闭程序后可再同步 `dist_fw3`。

### 1.44 4K 300% 缩放下窗口超出屏幕、进度行「当前任务/文件名」字号过小

- **现象**（2026-12-26 20:31）：用户在 4K 屏上报「当前任务和文件名显示太小，界面又太大，窗口上面都点不到」。
- **根因**：
  1. 这台 4K 屏是 **300% 缩放**，Qt 看到的逻辑屏只有 1280×720、可用区域 1280×672；`_assemble_six_tab_layout()`
     写死 `setMinimumSize(960, 700)` + `resize(1180, 820)`，`_center_widget_on_screen()` 又按 820 高居中，
     结果外框落在 `y=-74`（顶部 74px 跑出屏幕），自绘标题栏点不到；Qt 随后把窗口压到 733 高但位置没修正。
  2. 高 DPI 下 Qt 算出的 `QApplication` 默认字体实测只有 **3.0pt / 行高 4px**（`font()` 报 SimSun 3.0，
     普通 QLabel 继承它）；进度行里 `current_tag`（当前任务：）和 `name_label`（文件名）没单独设字体，
     继承后几乎看不见。旁边 `state_label` / 百分比 / 用时写了 `9pt`（行高 12px）、全局标签用 qfluentwidgets
     `BodyLabel`（14px / 行高 19px），所以只有这两处特别小。
- **证据**（本机实测，`screen availableGeometry=1280x672, dpr=3.0`）：
  - 改前：`window size 1180x733, frame (50,-74,1180,733)`；`current_tag/name_label pt=3.0 fmh=4`。
  - 改后：`window size 1180x648, frame (50,12,1180,648)`；`current_tag/name_label px=14 fmh=19`；
    安装版 `VoiceTransl.exe` 实跑物理窗口 `(150,36)-(3690,1980)` / 3540×1944，顶边 36px 在屏内。
- **改动**（`app.py`）：
  - 新增 `_available_screen_geometry()` / `_fit_window_to_screen()`：按所在屏可用区域（扣任务栏和 12px 边距）
    收紧初始尺寸与最小尺寸（4K300% 下 1180×820 → 1180×648，最小 960×700 → 960×560），
    `_assemble_six_tab_layout()` 与 `_center_on_screen()` 都调用；`_center_widget_on_screen()` 追加越界夹取，
    窗口比屏幕大时也把上/左边缘拉回可用区域。
  - 新增 `_ensure_readable_default_font()`：默认字体行高 < 10px 时改成 qfluentwidgets 正文同款 14px
    （Segoe UI / Microsoft YaHei UI / Microsoft YaHei），在 `MainWindow.__init__` 与 `main()` 各调一次。
  - `TaskProgressRow`：`current_tag` 用 `getFont(14, Bold)`、`name_label` 用 `getFont(14)`，标签宽 74→78；
    行高常量 `PROGRESS_ROW_HEIGHT=26`（`_fit_list_height` 按它算滚动区高度，行 `setMinimumHeight`）。
  - 欢迎页 `_make_split_tab(..., scrollable=False)` 改回可滚动，窗口变矮后右侧按钮不再被截断。
- **验证**：
  - 新增 `tests/test_model_settings_sync.py` 3 条（超大窗口被收进可用区域、越界时顶/左边缘在屏内、
    3pt 小字体被换成可读字体）；全量 211 条仅剩既有 6 条环境性失败。
  - 离屏/实屏截图确认进度行文字与标题同高、全部区块可见。
  - 打包 `dist_dpi`（EXIT=0）→ robocopy `/E /XD cache project /XF gui_settings.yaml` 覆盖安装版
    （4960 文件 0 失败，配置/模型保留）；部署 `VoiceTransl.exe` SHA256
    `2018a91da8194dd0bce8db4e2da14fe454e2bf15533e46b6dcca94b4ea61b387` 与构建产物一致；
    归档含 `_fit_window_to_screen` / `_ensure_readable_default_font` / `PROGRESS_ROW_HEIGHT`，
    安装版启动 12s 存活并实测窗口矩形如上。

### 1.45 faster-whisper 默认关闭 Silero VAD（修复大量漏句）+ CT2 模型迁到 `crispasr/faster_whisper/models/`

- **现象**（2026-12-27）：同一测试片源（5 分钟片段）`faster-whisper-large-v3` 译文 451 条 / 3692 字，`haas-ja-v1.5` 938 条 / 6062 字；
  fw 里 158 条字幕超过 10s（最长一条 236.2s：`05:12 → 09:08` 只有一句极短重复词），230 条纯拟声/语气词只剩 5 条，
  还丢了若干真实台词（含短句对白）；时间轴 94.7% 被字幕覆盖（haas 19.1%）。
- **根因**：`fw_asr.py` 的 `transcribe()` 默认 `vad_filter=True`（Silero VAD）。VAD 把持续气声/低语/带 BGM 的人声当非语音切掉，
  并把连续发声并成几分钟的大 chunk；Whisper 对整块只解出一句台词，segment 起止取 chunk 边界 → 一条字幕横跨数分钟，
  块内其它台词随块一起丢。叠加 Whisper 本身的 `no_speech_threshold=0.6` / `log_prob_threshold=-1.0` 对非语音窗口直接跳过。
  haas-ja-v1.5 是帧对齐 transducer（听到声音就出字、保留静音间隔），所以不丢。翻译阶段只是把漏句结果原样带下来
  （fw 里的「银色的和金色的都来吧」「播放失败了」「引擎变得更猛烈了」是上游错听/幻觉 + 长 chunk 上下文被压扁后的二次错译）。
- **证据**（本机实测）：
  - 两份 SRT 统计：haas 938 条 / 时长中位 1.20s / 最长 23.0s / 纯拟声 230 条 / 6062 字 / 覆盖 19.1%（>1s 间隙 787 处）；
    fw 451 条 / 中位 5.93s / 最长 236.2s / 纯拟声 5 条 / 3692 字 / 覆盖 94.7%（>1s 间隙仅 49 处，几乎条条首尾相接）。
  - 同一 5:00–10:00 片段（300s，安装版 `fw_asr.exe` + large-v3）：默认（VAD 开）只出 5 条，其中一条 `12.12 → 278.94`
    （266.8s）只有一句短词；`--no-vad` 出 25 条，找回多句真实台词（如「あー美味しい」）和「あっ あっ」等拟声（同时多出 2 条「おやすみなさい」幻觉）。
- **改动**：
  - `fw_asr.py`：`vad_filter=False` 固定（无开关），删除 `--no-vad` 参数；文档字符串同步。
  - `fw_asr.spec`：`collect_data_files('faster_whisper')` 保留（onnx 仍打进包，只是默认不用）。
  - `app.py`：`FW_MODEL_ROOT = Path('crispasr') / 'faster_whisper' / 'models'`；`MODEL_CATALOG` 的 `asr-fw-large-v3` /
    `asr-fw-turbo` 的 `dir` 改为 `crispasr/faster_whisper/models`；新增 `FW_MODEL_ROOT_LEGACY` 与
    `_migrate_legacy_fw_models()`（启动时把旧 `faster_whisper/models/<模型>/` 搬到新目录，已存在则跳过，搬完清理空目录），
    在 `__main__` 里 `os.makedirs('project/cache')` 之后调用。
  - `tests/test_faster_whisper.py`：`dir` 断言改为新路径；新增 3 条（旧目录迁移、已有新模型不被覆盖、worker 默认
    `vad_filter=False` 且 parser 无 `--no-vad`）。`tests/test_model_settings_sync.py`：`expected_dirs` 改为
    `{'crispasr', 'crispasr/faster_whisper/models'}`。
- **验证**：
  - 单测：全量 214 条仅剩既有 6 条环境性失败（`test_faster_whisper.py` 9 条全过，新增 3 条全过）。
  - 安装目录模型搬到 `E:\Program\VoiceTransl\_internal\crispasr\faster_whisper\models\{faster-whisper-large-v3,-turbo}`，
    旧 `_internal\faster_whisper` 已删除；重打包 `fw_asr` + `app.spec`（`dist_vadfix`，EXIT=0）后 robocopy
    `/E /XD cache project /XF gui_settings.yaml` 覆盖安装版（4960 文件 0 失败）。
  - 安装版 `fw_asr.exe` 重跑同一 300s 片段（不带任何 VAD 参数）：输出 21 条（不再有一条跨 4 分钟的长条），
    耗时 13.4s（22.3x 实时）；「あー美味しい」「ああ 旦那さん すごい」等都在。
  - 已知残留：VAD 关闭后 Whisper 在纯气声段仍可能幻觉出整句（实测出现 2 次「おやすみなさい」），属 Whisper 本身局限；
    这类日语素材仍建议默认用 haas-ja-v1.5。

### 1.46 faster-whisper 关闭 VAD 后的幻听/复读清理（整窗套话 + 1 秒级连续复读）

- **现象**（2026-12-27，126 分钟日语测试片源 / `faster-whisper-large-v3-turbo` / 关 VAD 后首份产出）：1715 条字幕里
  「ご視聴ありがとうございました」出现 13 次、每条恰好 30.0s（0:00–3:30 七连、1:03:42–1:06:12 五连、2:06:12 片尾 1 条，
  合计约 6.5 分钟静音段被写成套话）；连续相同文本 53 组、多出 126 条，最长「ん?」11 连（0:36:19–0:36:30，每条 1.0s）、
  「ん」10 连、「んー」7 连、「あー」6 连；1.0s 整的条目 165 条。译文 `测试片源.zh.srt` 同样带出 128 条连续重复、
  「嗯」60 次，开场 7 条全译成「感谢您的观看」。对照 12-26 的旧版产物 旧版测试片源字幕（1241 条）只有 3 组连续重复。
- **根因**：关掉 Silero VAD（1.45）后，整段静音/音乐/纯气声都会被送进 Whisper：
  1. 一个 30s 窗口内没有语音时，Whisper 会按训练记忆输出固定套话（日语常见「ご視聴ありがとうございました」/
     「おやすみなさい」/「音楽」），时间戳正好铺满 30.0s 窗口；
  2. 只有气声/复读的窗口里，解码器按 1s 一步重复同一个短 token（「ん?」「ん」「あー」）。
  实测解码参数治不了：同一片段（turbo）加 `repetition_penalty=1.15` 后 6×「ご視聴」照样在（0:00–3:45 片段），
  还多出「ふぅん」3 连；再加 `no_repeat_ngram_size=3` 也还是 6×「ご視聴」；换 large-v3 同样 5×「ご視聴」+「音楽」。
  这两类只能按结构后处理。
- **改动**：
  - `fw_asr.py`：新增 `_normalize_for_compare()`（去空白/标点）、常量与 `_clean_segments(segments)`；
    规则① 丢整窗幻听：`时长 ≥ 25s 且 归一化文本 ≤ 25 字`；或 `时长 ≥ 10s 且命中套话表`
    （ご視聴ありがとうございました / 最後までご視聴ありがとうございました / チャンネル登録(よろしく)お願いします / おやすみなさい）；
    规则② 合并复读：相邻同文且间隔 ≤ 1.5s，≤4 字的 ≥2 连、长句 ≥3 连合并为一条（取首条起点、末条终点、首条文字）。
    `main()` 先收集原始 segment → `_clean_segments()` → 再按 `_split_text()` 切分写 SRT（进度打印仍按原始 segment）。
  - `tests/test_faster_whisper.py`：新增 `FwAsrSegmentCleanTests` 4 条 + worker 端到端 1 条。
- **验证**：
  - 全量单测 219 条：新增 5 条全过；仅剩既有 6 条环境性失败（crispasr 样例模型不在源码树等）。
  - 重打 `fw_asr.spec`（EXIT=0）→ robocopy 覆盖 `_internal\fw_asr`（EXE SHA256 一致 15fa508f…）；
    安装版实跑截段：0:00–3:45 片段 13 条（6×ご視聴）→ 7 条（0×ご視聴，真实台词 7 条完整）；
    1:03:20–1:06:40 片段 9 条（5×ご視聴）→ 3 条（0×ご視聴）。
  - 测试片源全片离线套用：1715 → 1601 条（丢 13 条 30s 幻听；合并 37 组 / 101 条复读）；
    `ご視聴` 剩 0 条，首条真实台词仍在 3:30；36:19–36:30 的 11 连「ん?」合并为一条 `00:36:19,880 --> 00:36:30,880`。
  - 清理版副本：`C:\Users\cmdle\Desktop\测试片源.dedup.srt`（日文）、`I:\LTX破解\测试片源.zh.dedup.srt`（中文，按同一下标映射，
    1715↔1715 时间戳零偏差；原文件未改）。

### 1.47 fw_asr 整窗幻听单独重解码，找回被幻听窗吞掉的真实台词

- **现象**（2026-12-27）：1.46 的清理把整窗幻听连内容一起丢后，测试片源的 0:00–3:30 没有任何字幕、首条落在 3:30；
  对照 haas 在 3:13–3:28 有 4 句实义台词（内容略）。
- **根因**：整片解码时 0:00–3:30 连续 7 个 30s 窗口被「ご視聴ありがとうございました」占满，其中最后一个窗口（180–210s）
  末尾其实压着真实语音；清理按「整窗幻听」把窗口连同真语音一起丢掉。控制实验（`asr_test/exp_recover.py`）：把 180–210s
  切片单独喂给 turbo 能解出数句真实台词（内容略）；单独解码 0–180s 与 1:03:42–1:06:12 各窗仍是套话 → 重试只会丢掉，不会误留。
- **改动**（`fw_asr.py`）：
  - 抽出 `_is_silence_hallucination(start,end,norm)`（整窗/套话两条规则共用）与 `_hallucination_spans(segments)`；
  - 新增 `_recover_hallucinated_spans(model, audio, sample_rate, spans, transcribe_kwargs)`：对每个被丢窗（2s ≤ 时长 ≤ 45s、
    累计重试 ≤ 600s）切出 `audio[first:last]` 调 `model.transcribe(**transcribe_kwargs)`，偏移加回窗起点，再过 `_clean_segments()`；
  - `main()` 用 `transcribe_kwargs` 字典复用参数（vad_filter=False 等），清理后调用恢复，按起点排序并回；日志多一行
    `fw_asr: cleaned hallucination_spans=N recovered=M`。
  - `tests/test_faster_whisper.py`：新增 `FwAsrHallucinationRecoveryTests` 2 条（重解码恢复、span 识别）；
    worker 端到端测试改为 35s wav + FakeModel 按音频长度区分主干/切片，断言恢复的「本物の台詞です」出现。
- **验证**：
  - 全量单测 221 条：新增 2 条全过，仅剩既有 6 条环境性失败。
  - 重打 `fw_asr.spec`（EXIT=0，`fw_asr.exe` SHA256 前缀 `e517a92b…`）→ robocopy 覆盖 `_internal\fw_asr`，哈希一致。
  - 安装版重跑 测试片源全片（`kymi_turbo_v2.srt`）：`hallucination_spans=14 recovered=6`，1603 条（上版 1550），
    首条 3:00（恢复出 6 条真实台词），`ご視聴` 0 条，95.1s（79.7x）；haas 实义句在 turbo 无对应（±5s）5→4 条，
    剩余 4 条均是「呵呵 / 哧溜」拟声。
  - 说明：turbo+float16+beam5 两次解码条数有 ±3% 波动（1550 vs 1603，1603 中 6 条来自恢复），属解码非严格确定性。

### 1.48 单条字幕内部极端重复的压缩（ASR 输入侧 + 最终 SRT 输出侧）

- **现象**（2026-12-27）：测试片源最新 turbo 译文 测试片源的 turbo 译文 中
  `#1317 01:48:06,520 --> 01:48:09,520` 是 191 个重复字；`#1510 02:02:58,280 --> 02:03:02,200` 是「啊啊啊啊啊啊啊啊 啊啊啊啊啊」；
  全片扫出 7 处同字/同词连续 ≥8 次（哈哈×26、啊×8/×9、单字×191 等）。
- **根因**：两层叠加。
  1. ASR 端：Whisper 在持续发声段解码循环，单条吐重复 token（原文 16 字重复短词、
     `ああああああああ あああああ` 14 字）；现有清理只处理跨条连续同文与整窗幻听，单条内部不算。
  2. 翻译端：Sakura 遇到重复短词输入自己进入复读，把 16 字放大成 191 个重复字。
- **改动**：
  - 新增 `vt-final\repetition_clean.py`：`collapse_repetitions(text, max_repeat=4, max_repeat_separated=3)`；
    ① 顿号/逗号/全半角空格分隔的同一短词连续 >3 次压到 3（「あ、あ、あ、あ…」→「あ、あ、あ」）；
    ② 无分隔符的同一 1–6 字单元连续 >4 次压到 4（8 连压成 4 连，重复短词 5 连压成 4 连）；
    4 连的自然表达（呵呵呵呵 / 喂喂喂喂 / 等等等等 / 不行不行不行不行）不动。
  - `fw_asr._clean_segments()` 在幻听检查后、合入 kept 前对每条文本调用 `collapse_repetitions()`（含恢复段）；
  - `prompt2srt.make_srt()` / `make_lrc()` 写盘前调用一次，兜住翻译模型自身复读；
  - `tests/test_faster_whisper.py` 新增 `RepetitionCleanTests` 4 条。
- **验证**：
  - 全量单测 225 条：新增 4 条全过，仅剩既有 6 条环境性失败。
  - 重打 `fw_asr.spec`（EXIT=0，`fw_asr.exe` `f0522bc6…`）→ `app.spec --distpath dist_repfix2`（EXIT=0，`VoiceTransl.exe` `3b5d0880…`）
    → robocopy 覆盖安装版，哈希一致。
  - 修复现有译文：从 `.bak` 重新按新规则处理 测试片源的 turbo 译文，改动 15 条：
    #1317 / #1510 / #672 等 15 条按新规则压到自然长度（≤4 连或按分隔符 ≤3 连）；
    全文件扫「同字/词 ≥5 连」残留 0；原文件已备份为同名 `.bak`。

### 1.49 标题栏图标高 DPI 修复（4K 300% 缩放图标偏右、左侧大片留白）

- **现象**（2026-12-27 用户截图）：4K 300% 缩放下，主窗口原生标题栏最左侧空出约 40px，应用图标很小且靠在标题文字前，
  比下方「欢迎界面」文字的左边（x≈32）还靠右；100% 缩放下正常。
- **根因**：Qt5（PyQt5 的 Qt 5.15）Windows QPA 设置窗口图标时按 96 DPI 生成 `ICON_SMALL/ICON_BIG`，不随屏幕缩放放大；
  Windows 11 在 300% 下按 48/96px 预留标题栏图标槽，QIcon 的 16px HICON 被缩小放进槽里，视觉上又小又偏右。
  另外应用只设了 `AA_EnableHighDpiScaling`，没设 `Qt.AA_UseHighDpiPixmaps`，`QIcon` 的多尺寸 pixmap 不会被 Qt 采用。
- **证据**（本机探针 `asr_test/icon_probe.py`，用 `SendMessageW(WM_GETICON)+GetIconInfo` 量 HICON 实际像素）：
  - `QT_SCALE_FACTOR=3`、单 PNG `QIcon`：`{small:(16,16), big:(32,32)}`；
  - 加上 `AA_UseHighDpiPixmaps`（即便仍是单 PNG）或再加多尺寸 pixmap：`{small:(48,48), big:(96,96)}`；
  - 100% 下两种都是 `{16, 32}`，原有表现不变。
- **改动**：
  - `app.py` 新增 `_enable_high_dpi_attributes()`：在 `QApplication` 创建前同时 `setAttribute(AA_EnableHighDpiScaling)` /
    `setAttribute(AA_UseHighDpiPixmaps)`，`__main__` 改调它；
  - 新增 `_app_icon()`：`QIcon('icon.png')` 逐尺寸 `pixmap` 后 `addPixmap`（16/20/24/32/40/48/64/96/128/256），
    `MainWindow.__init__` 改 `self.setWindowIcon(_app_icon())`（托盘、SplashScreen 共用 `windowIcon()`，一并受益）；
  - `tests/test_model_settings_sync.py` 新增 `AppIconHighDpiTests` 2 条。
- **验证**：全量单测 227 条：新增 2 条全过，仅剩既有 6 条环境性失败；`app.spec --distpath dist_iconfix`（EXIT=0，
  `VoiceTransl.exe` `db955e5e…`）robocopy 覆盖安装版，与安装版哈希一致。视觉终验需用户在 4K 300% 屏重启程序确认；
  若系统标题栏仍保留固定图标槽留白，下一步只能改自绘标题栏（暂未做，改动大）。

### 1.50 标题栏左侧 46px 留白的真正修复（FluentWindow 硬编码 titleBar.move(46,0)）

- **现象**：1.49 的图标高 DPI 改动部署后用户重启，标题栏左侧留白与图标位置「没有任何变化」。
- **根因**：主窗口基类是 `qfluentwidgets.FluentWindow`（别名 `QMainWindow`），标题栏是自绘的 `FluentTitleBar`，不是系统标题栏。
  `qfluentwidgets/window/fluent_window.py` 第 344-346 行：
  `def resizeEvent(self, e): self.titleBar.move(46, 0); self.titleBar.resize(self.width()-46, self.titleBar.height())`
  —— 46px 是给左侧 `NavigationInterface` 预留的。本程序在 `_assemble_six_tab_layout()` 里 `navigationInterface.hide()`
  并改用顶部 TabBar，但 `hide()` 不改变 `FluentWindow.resizeEvent` 的硬编码，标题栏仍从 x=46 开始 → 左侧 46px 空白、
  图标被整体右移到 x=46，而首个 Tab 文字在 x=25。
- **证据**（off-screen 实例化最小 `FluentWindow`，`navigationInterface.hide()` 后量测）：
  - `titleBar.geometry() == (46, 0, 754, 48)`（窗口 800 宽）；`iconLabel.mapTo(window)` x=46、`titleLabel` x=64；
    resize 到 820 后仍是 `(46, 0, 774, 48)`。
  - TabBar 布局：`root_layout` 左边距 10 + `TabBar.itemLayout` 边距 5 → TabItem x=15；`TabItem._drawText` 文字 rect.x=10
    （无图标时 `QRectF(10, 0, ...)`）→ 文字左缘 x=25。
- **改动**（`app.py`）：
  - 新增 `TITLE_BAR_ICON_LEFT = 25` 与 `_align_fluent_title_bar(window)`：`bar.move(0,0)`、`bar.resize(window.width(), bar.height())`、
    `bar.hBoxLayout.setContentsMargins(25, 0, 0, 0)`；
  - `MainWindow.resizeEvent()` 在 `super().resizeEvent(event)` 之后调用它（压掉 FluentWindow 的 46 偏移，且在每次 resize 后保持）；
  - `tests/test_model_settings_sync.py` 新增 1 条（titleBar.x==0、宽度=窗口宽、icon 全局 x==25、resize 后仍对齐）。
  - 1.49 的 `AA_UseHighDpiPixmaps + _app_icon()` 保留（高 DPI 图标更清晰，对任务栏/托盘也有益），但不是留白的原因。
- **验证**：全量单测 228 条，新增 1 条全过，仅剩既有 6 条环境性失败；`app.spec --distpath dist_tbfix`（EXIT=0，
  `VoiceTransl.exe` `7e85217e…`）robocopy 覆盖安装版，哈希一致；离屏预览（tb_preview.py）标题栏图标落在 x=25，
  与 TabItem 文字左缘一致。

### 1.51 v1.32 beta5 发布：faster-whisper large-v3 / turbo 精调版 + 4K/标题栏修复统一上线

- **版本**：`APP_VERSION = '1.32 beta5'`（窗口标题 `VoiceTransl 1.32 beta5`），同步 `tests/test_encoding_resilience.py` 断言、
  `.github/workflows/build.yaml` 默认 tag、`vt-final/README.md` 当前版本与主要改动；`MODEL_LABELS` 中两个 CT2 模型标签改为
  「精调版（无 VAD 吞句/幻听清理）」，`MODEL_CATALOG` 注释强调两个模型经过针对性精调。
- **自 beta4 起的累计改动**（1.44–1.50 合并上线）：4K 300% 窗口收紧 + 字体兜底；faster-whisper 固定关闭 Silero VAD；
  CT2 模型迁 `crispasr/faster_whisper/models/` 并自动迁移旧目录；整窗静音幻听与 1 秒级连续复读清理；幻听窗独立重解码找回真台词；
  单条极端重复压缩（`repetition_clean.py`，fw_asr 与 prompt2srt 两端）；标题栏图标高 DPI 多尺寸与 46px 留白对齐修复。
- **验证**：全量单测 228 条仅剩既有 6 条环境性失败；安装版 `fw_asr.exe` 哈希 `f0522bc6…` 一致；打包 `dist_beta5` 的 PYZ 归档核对含
  `1.32 beta5`、`_align_fluent_title_bar`、`_migrate_legacy_fw_models`、`_app_icon`、`_fit_window_to_screen`、精调版标签与
  `repetition_clean`（`prompt2srt` 引用 `collapse_repetitions`）。`dist_beta5` robocopy 覆盖安装版（`VoiceTransl.exe` `4f2c0663…` 一致）。
- **发行包**：`archive/release-1.32-beta5/VoiceTransl-v1.32-beta5-win-cuda.zip`，4,965 条目 / 2,119,165,172 字节 /
  SHA256 `c592e2188379c63b62c6688cc0060d50193dace74433ef7519e83099eaf53b90`，`testzip` 无坏块，含 `firered-vad.gguf` 与
  `_internal/fw_asr/`，不含模型权重；GitHub Release `v1.32-beta5` 上传该资产。
- **上游 PR #64**：`pr\` 克隆分支 `feat/1.32-beta` 提交 `4834145`（保留上游品牌写法：无 APP_VERSION/REPO_URL，`setWindowTitle`
  仍用 `_('window_title')`，仓库链接指回上游），移植 fw_asr / prompt2srt / repetition_clean / app（4K、图标、标题栏、模型迁移）与测试；
  分支全量 218 项仅剩既有 5 项环境性失败；PR 正文顶部新增 2026-12-27 更新段，状态 OPEN / MERGEABLE。

### 1.52 新增 4 个听写模型与 PLaMo 3 Translate 本地翻译（2026-12-29，仅本机 + 安装版，未上传）

- **需求**：接入 `kotoba-whisper-v2.2.gguf`（Vokra GGUF，日语 Whisper）、
  `reazonspeech-nemo-v2-f16.gguf`（日语 FastConformer-RNNT）、`cohere-transcribe-2.0-Q8_0.gguf`
  （Cohere Transcribe 2.0，多语言）、`cohere-asr-ja-v0.1-q8_0.gguf`（Cohere Transcribe 日语微调）、
  `plamo-3-translate-8b.i1-Q6_K.gguf`（PLaMo 3 Translate 8B，53 语种翻译专用模型）；
  **暂时只在本机使用与记录，不推送/不发布权重**。

- **根因 / 格式差异（逐个实测）**：
  1. **kotoba-whisper-v2.2.gguf 是 Vokra 布局，不是 CrispASR/whisper.cpp 能直接读的格式**：
     GGUF 里只有 `vokra.model.arch=kotoba-whisper`、`vokra.whisper.*`（无 `general.architecture`、无内嵌词表），
     539 个 F32 张量用 HF 命名（`model.encoder.layers.N.self_attn.q_proj` 等）、维度是 torch 行优先；
     CrispASR 的 whisper 后端只认 whisper.cpp 旧 GGML（magic `0x67676d6c`：hparams → mel 滤波器 → 词表 → 张量），
     直接喂 Vokra GGUF 会报 `invalid model data (bad magic)`。
  2. **reazonspeech-nemo-v2-f16.gguf**：`general.architecture=parakeet`，模型卡推荐 `--backend parakeet`
     （CrispASR 的 `reazonspeech` 后端别名也能跑，实测结果一致）；原 `_recommended_backend_for_model`
     没有 reazonspeech 映射会落回 qwen3-1.7b 导致加载失败。
  3. **cohere-asr-ja-v0.1-q8_0.gguf**：`general.architecture=cohere-transcribe`，走 `--backend cohere`。
  4. **handy-computer/cohere-transcribe-2.0-gguf 不能喂 CrispASR 0.8.60**：它是 transcribe.cpp 布局
     （`general.architecture=cohere_v2`、`stt.cohere_v2.*` 元数据、`enc.pre_encode.*` / `enc.blocks.*` / `ts.*`
     张量）；CrispASR 的 cohere_v2 后端（`src/cohere_v2.cpp`）严格要求
     `general.architecture == "cohere-transcribe-v2"` 与 `cohere_transcribe_v2.*` / `enc.pre.conv.N` / `enc.blk.N` /
     `ctc.*` / `wb.*` 布局，加载会直接报架构不匹配。改为取同一模型的 CrispASR 布局仓库
     `cstr/cohere-transcribe-2.0-GGUF` 的 `cohere-transcribe-2-q8_0.gguf`（2,313,732,064 字节，同样是
     Cohere Transcribe 2.0 权重 Q8_0），`--backend cohere_v2` 实测可用。
  5. **llama.cpp b10430 不支持 plamo3 tokenizer**：plamo GGUF 是 `general.architecture=plamo3`、
     `tokenizer.ggml.model=plamo3`；b10430 已有 `llama_model_plamo3` 图实现但加载词表时报
     `error loading model vocabulary: unknown tokenizer: 'plamo3'`。升级到 b13799（2026-12-29 最新）后
     正常加载；另外该 GGUF 的 jinja chat template 以 `target_lang` 为必填且启动阶段解析校验时不会带入
     `--chat-template-kwargs`，直接开服务会报 `Jinja Exception: target_lang is required` 并退出。
     PLaMo 是翻译专用模型（不是指令模型），必须按 PFML3 模板逐句/逐批翻译，不能像 Hy-MT3/TranslateGemma
     那样灌 JSONL 指令。

- **改动**：
  - **新增 `vt-final/vokra_whisper_compat.py`**：检测 Vokra Whisper GGUF 并按需转成 whisper.cpp 旧 GGML，
    缓存在 `project/cache/crispasr_models/<stem>.whispercpp.gguf`（sidecar 记录源文件大小/mtime）：
    按 whisper.cpp `convert-h5-to-ggml.py` 规则改张量名，维度反写，2D/3D 权重 F32→F16
    （1D / conv bias / positional_embedding 保持 F32），重算 librosa Slaney 128×201 mel 滤波器，
    词表用 Whisper large-v3 的 51866 个 GPT-2 字节级 token（优先本机
    `crispasr/faster_whisper/models/faster-whisper-large-v3/vocabulary.json`，缺失时从 hf-mirror/HF 下载并缓存）；
    `_build_crispasr_command()` 中在 haas 兼容转换之后调用；`app.py` 导入该模块。
  - **`MODEL_CATALOG` / `MODEL_LABELS` / `MODEL_DOWNLOAD_GROUPS`** 新增 5 个条目：
    `asr-kotoba-v22`、`asr-reazon-v2-f16`、`asr-cohere-v2-q8`（cstr 布局）、`asr-cohere-ja-q8`、
    `plamo3-translate-8b-q6k`；`MODEL_DOWNLOAD_GROUPS` 同时挂进听写/翻译下载菜单。
  - **`_recommended_backend_for_model()`**：`kotoba-whisper`/`vokra` → `whisper`；
    `reazonspeech` → `parakeet`；`cohere` 且文件名含 `transcribe-2`/`2.0`/`cohere_v2` → `cohere_v2`，否则 `cohere`。
  - **PLaMo 运行时与翻译链路**：
    - `app.py` `_apply_model_runtime_defaults()` 对文件名含 `plamo` 的模型补 `-c 8192`
      与 `--no-jinja --chat-template chatml`（绕过需要 `target_lang` 的 GGUF jinja 模板；chat 接口仅用于
      健康检查/可用性检测，正式翻译不经过 chat 模板）；本地翻译器下拉新增
      `plamo（PLaMo 本地翻译模型）`（映射 `http://localhost:8989`），本地翻译器/离线模型互相匹配逻辑把
      plamo 与 sakura/llamacpp 分开（`plamo` 模型只匹配 plamo 翻译器，不再被 llamacpp 误选）；
      worker 引擎选择为 `plamo-v1.0`；离线翻译测试对 plamo 改发待翻译短句。
    - **新增 `GalTransl/Backend/PlamoTranslate.py`**：引擎 `plamo-v1.0`，按官方 PFML3 模板构造
      `dataset=translation` / `input(lang=ja)` / `output(lang=zh-hans)`（可带前文 input/output 历史对与术语表，
      保留文本空白并转义 `<|plamo:`），直接请求 llama-server `/v1/completions`，`stop=["<|plamo:tag|>", "<|plamo:bos|>"]`，
      逐句翻译（前文最多 4 对历史）、失败重试 3 次后写 `(Failed)原文`；`GalTransl/__init__.py` 注册引擎并加入
      `NEED_OpenAITokenPool`，`LLMTranslate.init_gptapi` 分发到新后端。
  - **llama.cpp 升级**：b10430 → b13799（`ggml-org/llama.cpp` Windows CUDA 12.4 资产，仅替换二进制，
    cublas/cudart 复用；旧二进制备份在 `archive/llama-b10430-backup/`），安装版与源码树 `llama/` 同步。
  - **测试**：新增 `tests/test_new_models.py` 10 条（新目录条目/后端映射/PLaMo 参数与翻译器匹配/
    PFML3 prompt/语言代码/Vokra 转换映射+mel 滤波器+合成 GGUF 转换与缓存）。

- **验证**：
  - 全量单测 `python -m unittest discover -s tests`：238 条，新增 10 条全过，仅剩既有 6 条环境性失败
    （`test_crispasr_workflow` 4、`test_headless_skill` 1、`test_utils` 1）。
  - **kotoba**：3,025,666,304 字节 Vokra GGUF → 1,519,541,319 字节 whisper.cpp GGML，转换 2.6~3.6 s；
    安装版 `crispasr.exe --backend whisper` 识别为 `large v3`（1518.88 MB），6.8 s 样例输出
    「これは音声認識モデルが正しく動作するか確認するためのテスト音声です」；带 `--vad firered --force-aligner`
    全参数 1.21 s (5.6x) exit 0；60 s 片段 3 条字幕 0.29 s (210x)。
  - **reazon**：`--backend parakeet` 6.8 s 样例 0.22 s (31.3x)，全参数 1.12 s (6.1x) exit 0；60 s 片段 3 条。
  - **cohere-ja**：`--backend cohere` 6.8 s 样例 0.21 s (31.9x)，全参数 1.72 s (4.0x) exit 0；60 s 片段 3 条。
  - **cohere 2.0**：`--backend cohere_v2` + cstr Q8_0：6.8 s 样例 0.24 s (28.8x)，全参数 1.25 s (5.4x) exit 0；
    60 s 片段 3 条字幕；架构不匹配的 handy-computer 文件只做头部解析确认，未部署。
  - **PLaMo**：b13799 下 `-c 8192 --no-jinja --chat-template chatml` 4.6 s 就绪、健康 ping 通过；
    PFML3 原始 completion 译文「こんにちは。今日はいい天気ですね。」→「你好。今天天气真不错呢。」（0.2 s），
    8 行批量输入保持 8 行输出（0.82 s），目标 `en` 输出英文；`CPlamoTranslate` 3 句 0.32 s；
    真实 `translate.exe <project> plamo-v1.0` + 本地 llama-server 端到端 5 句全部译出（「你好。/你好吗？/我很好！/今天天气很好呢。/听说明天会下雨。」），
    运行固定使用 `project/cache/` 或临时项目，不写用户 `gt_output`。
  - **旧模型回归**：b13799 下 Sakura v2.0beta1 q6k、Sakura v1.5 iq4xs、Hy-MT3-7B Q4_K_M、TranslateGemma-12B Q4_K_M
    均能加载并返回 chat completion。
  - **落地**：重新构建 `translate.spec`（`translate.exe` SHA256 `f20e0477…`）与 `app.spec --distpath dist_20261229`
    （`VoiceTransl.exe` SHA256 `0c305683b497b6b8c793d7556d42e7ba4c3f244b2da4c7c862bd2f0c1cc21bc0`，3.9 GB），
    robocopy `/E /XD cache project /XF gui_settings.yaml` 覆盖 `E://Program//VoiceTransl`（模型/配置/缓存保留），
    exe 哈希一致；离屏启动 10 s 存活。已安装模型：
    `_internal/crispasr/{kotoba-whisper-v2.2,reazonspeech-nemo-v2-f16,cohere-asr-ja-v0.1-q8_0,cohere-transcribe-2-q8_0}.gguf`、
    `_internal/llama/plamo-3-translate-8b.i1-Q6_K.gguf`；kotoba 兼容缓存预热于
    `_internal/project/cache/crispasr_models/kotoba-whisper-v2.2.whispercpp.gguf`。
  - **未上传**：未 git commit/push、未发 Release、未上传模型权重。

### 1.53 ASR 全量基准补测：Haas / Qwen 补齐、kotoba-whisper-v2.2 官方来源复核替换（2026-12-29，仅本机）

- **现象**：1.52 后的首轮 ASR 基准只测了 Cohere 2.0、Cohere ja、Reazon、kotoba（Vokra GGUF）、large-v3；
  本机已有的 Haas-ja-v1.0 / v1.5、Qwen3-ASR 1.7B（通用 Q4、日语动画 Q8）没有进表；
  且 kotoba 的 GGUF 元数据写 `vokra.provenance.source = kotoba-tech/kotoba-whisper-v2.0`，被标为「来源可疑」。
- **根因 / 核查**：
  1. Haas / Qwen 没测是首轮范围遗漏，不是跑不了：`crispasr.exe --server --backend haas`（v1.5 用兼容缓存
     `project/cache/crispasr_models/haas-ja-v1.5-f16.crispasr.gguf`，v1.0 直接用原文件）与 `--backend qwen3-1.7b`
     均可正常加载逐条转写（server 模式 0 失败）。
  2. kotoba 来源：官方 `kotoba-tech/kotoba-whisper-v2.2` 的 `model.safetensors`（3,025,686,376 B，539 个 F32 张量）
     与 `vokra/kotoba-whisper-v2.2` GGUF 同名张量逐元素比对：539/539 比对，max|diff|=0.0，差异元素 0（逐位相同）。
     官方 v2.2 模型卡写明「based on kotoba-whisper-v2.0 + speaker diarization / punctuation 后处理」，
     官方 config `_name_or_path=kotoba-tech/kotoba-whisper-v2.0`；即 v2.2 的声学权重就是 v2.0，新增的是后处理管线。
     所以 Vokra 的 provenance 标 v2.0 不是错标，旧数据也不是错权重。
  3. 官方权重转 whisper.cpp 旧 GGML 需要另写转换器（Vokra 转换器只读 GGUF）。
- **改动**：
  - 新增 `tools/convert_hf_whisper_to_ggml.py`：读 safetensors header（大端/小端张量切片按 offset），
    复用 `vt-final/vokra_whisper_compat.py` 的命名映射、F32→F16 规则、Slaney mel 滤波器与 large-v3 词表，
    写 whisper.cpp 旧 GGML；官方 v2.2 转出 1,519,541,319 B，SHA256
    `6541811609f7a69edfee9a89383ea24206209c9f7ac0ca87876a004732aac6cb`，与安装版运行时转换缓存完全相同。
  - `jobs/asr-bench/orchestrate_more2.py` / `run_song_extra.py`：补跑 Haas v1.5/v1.0、Qwen 通用 Q4（FLEURS ja/en、
    LibriSpeech）、Qwen 动画 Q8（FLEURS ja），以及歌曲 LRC 的 kotoba 官方 / Haas / Qwen 用例；
    `REPORT.md` 重写：全部模型一张日语表、英语表、歌曲表，kotoba 改用官方来源数据（数值与旧数据逐句相同，7.143%/41.3%）。
  - **模型文件结论**：安装版 `_internal/crispasr/kotoba-whisper-v2.2.gguf`（Vokra）经逐张量校验与官方完全一致，
    且 catalog `bytes=3025666304` 与 `model_present()` 大小校验绑定，**未替换实体文件**；报告数据源改为官方。
- **验证（全部 failures=0）**：
  - 英语：LibriSpeech test-clean（2620）WER — Cohere 2.0 1.397%、Qwen 通用 Q4 1.799%、large-v3 2.284%；
    FLEURS en（647）— Cohere 3.318%、Qwen 3.710%、large-v3 3.991%。
  - 日语：FLEURS ja（650）CER — Cohere 2.285% > Haas v1.5 3.942% > Cohere ja 4.175% ≈ Haas v1.0 4.181%
    > large-v3 4.503% > Qwen 动画 Q8 6.604% > Reazon 6.947% > kotoba 官方 7.143% ≈ Qwen 通用 7.192%。
  - 歌曲 LRC（70 句）：large-v3 8.9% > Cohere 2.0 10.0% > Haas v1.5 13.1% > Haas v1.0 15.6% > Qwen 动画 24.1%
    ≈ Reazon 24.3% > Cohere ja 26.9% > Qwen 通用 31.4% > kotoba 41.3%。
  - kotoba 官方 FLEURS 650 句假设与旧 Vokra 数据 650/650 逐句相同；歌曲相同（41.3%，19/70 完全命中）。
  - 安装版 kotoba 通过 `app._build_crispasr_command` 全参数冒烟 rc=0，输出
    「これは音声認識モデルが正しく動作するか確認するためのテスト音声です」。
  - 未改应用代码/未重打包；仅本机记录，未 commit/push、未上传。

### 1.54 Qwen3-ASR 1.7B 只保留常规版 Q8_0（2027-01-01，仅本机）

- **需求**：只保留常规版 Qwen3-ASR 1.7B Q8；其他版本（日语动画微调 q8/q4、常规 Q4）全部去除，并用常规 Q8 重测更新对比数据。
- **改动**：
  - `vt-final/app.py`：`MODEL_CATALOG` 删 `asr-q8`（ja-anime q8）、`asr-q4`（ja-anime q4）、`asr-qwen3-q4`（qwen3 q4）；
    `MODEL_LABELS` 同步删三条；`MODEL_DOWNLOAD_GROUPS['asr']` 只留 `asr-qwen3-q8`；注释说明只保留常规 Q8。
  - `tests/test_model_settings_sync.py`：keys 元组与 label 断言改用 `asr-qwen3-q8`，新增三键已从 catalog/labels/asr 组移除的断言；
    `tests/test_crispasr_workflow.py`：示例模型文件名改为 `qwen3-asr-1.7b-q8_0.gguf`。
  - 安装版 `_internal/crispasr/` 删除 `qwen3-asr-1.7b-ja-anime-q8_0.gguf`、`qwen3-asr-1.7b-ja-anime-q4_k.gguf`、
    `qwen3-asr-1.7b-q4_k.gguf`；安装 `qwen3-asr-1.7b-q8_0.gguf`（2,506,723,200 B，ModelScope
    `mysteriov/qwen3-asr-1.7b-GGUF` 下载约 28 s）。
  - 清理旧评测产物：`jobs/asr-bench/outputs/qwen_anime_q8_*`、`qwen_generic_q4_*`、`scores_qwen_anime_q8.json`、
    `scores_qwen_generic_q4_*.json`、`outputs/song/qwen_anime_q8.*`、`outputs/song/qwen_generic_q4.*`，song_scores 同步删两键。
  - `jobs/asr-bench/orchestrate_q8.py`、`run_song_extra.py` 改用 Q8；`REPORT.md` 删除 Qwen 动画/Q4 行并写入 Q8 数据。
- **重测结果（都是 `crispasr.exe --server --backend qwen3-1.7b`，failures=0）**：
  - LibriSpeech test-clean（2620）：WER **1.629%**（CI 1.474–1.778）SER 20.11 exact 79.89；
    旧 Q4 为 1.799%；现排在 Cohere 2.0（1.397%）与 large-v3（2.284%）之间。
  - FLEURS en（647）：WER **3.181%**（CI 2.821–3.588）SER 38.79 exact 61.21；**超过 Cohere 2.0（3.318%）排第一**；
    旧 Q4 3.710%。
  - FLEURS ja（650）：CER **5.333%**（CI 4.859–5.813）SER 69.85 exact 30.15；旧 Q4 7.192%、动画 Q8 6.604%；
    现排第六（在 large-v3 4.503% 之后、Reazon 6.947% 之前）。
  - 歌曲 LRC（70 句）：CER **24.3%**，行覆盖 81.2%，完全命中 23/70，输出 28 句；旧 Q4 31.4%。
- **验证/落地**：`DownloadCatalogTests` 18 项全过（其中新增的三键移除断言通过）；重新打包 `app.spec --distpath dist_20270101`
  （`VoiceTransl.exe` SHA256 `fb7d284bb6883885b7a254283929c2b439238ba154d171bacee03a670c5fdfde`），
  robocopy 覆盖 `E://Program//VoiceTransl`（保留 cache/project/gui_settings.yaml），哈希一致，离屏启动 10 s 存活；
  安装版 qwen 文件只剩 `qwen3-asr-1.7b-q8_0.gguf` 与两个 qwen3-forced-aligner；`model_present('asr-qwen3-q8')=True`。
- 未 commit/push、未发版、未上传。

### 1.55 核查：Cohere 日语微调 v0.1 不如 Cohere 2.0 是否异常（2027-01-01，仅本机）

- **疑问**：用户提问「cohere-asr-ja-v0.1-q8_0（CER 4.175%）还不如 cohere-transcribe-2（CER 2.285%），合理吗？测试源有问题？」
- **结论**：合理，测试源与流程无问题，是旧基座社区微调 vs 新一代模型的代差。
- **证据**：
  1. 微调 `TransWithAI/cohere-transcribe-ja-v0.1-GGUF` 的源头 `efwkjn/cohere-asr-ja-v0.1` 模型卡写明
     base = `CohereLabs/cohere-transcribe-03-2026`（"Quick Cohere finetune for Japanese focused on general/anime domains,
     No HPO"）；GGUF 元数据 `general.name = Cohere Transcribe 03-2026`。Cohere 2.0 是新代架构
     （`general.architecture=cohere-transcribe-v2`，支持 14 语种）。
  2. 用同一流程补测旧基座 `cstr/cohere-transcribe-03-2026-GGUF/cohere-transcribe-q8_0.gguf`（FLEURS ja 650 句、
     `--backend cohere`、language=ja、默认解码）：CER **3.942%**（CI 3.551–4.330，SER 57.23%）——微调 v0.1 4.175%
     并没有赢旧基座，两者同处 ~4%；作者模型卡 FLEURS（beam5）cohere-ja 6.8% < 旧基座 8.2%（顺序同档），
     cohere-ja 对旧基座的明显提升在 TEDx（22.0→14.4）等目标域；我们口径 cohere-ja 4.18 < large-v3 4.50 与作者 6.8 < 7.2 一致。
  3. 排除测试偏差：两模型同清单/同音频/同接口/同归一化，failures=0 且无空输出；
     拆分 FLEURS ja：无拉丁数字 402 句 Cohere2 1.69% vs 微调 3.41%；含拉丁数字 248 句 3.11% vs 5.25%；
     歌曲 LRC 10.0% vs 26.9%，方向一致。
  4. 错误形态：v0.1 更多同音汉字错（`地殻→視覚`、`外界→大海`、`EMO→IMO`），句完全正确率 40.0% vs Cohere2 60.5%；
     Cohere2 的错多为把拉丁原词音译成片假名（`civilis→シビリス`）被参考文本扣分，即使如此仍大幅领先。
- **产物**：`jobs/cohere-base/cohere-transcribe-03-2026-q8_0.gguf`（临时对照用，未安装到程序）、
  `outputs/cohere_v1_base_fleurs_ja.json`、`scores_cohere_v1_base.json`；`jobs/asr-bench/REPORT.md` 新增 §3.5。
- 未改应用代码；未 commit/push、未上传。

### 1.56 Cohere 只保留 2.0 Q8、补测 faster-whisper turbo、产出最终 ASR 评测报告（2027-01-01，仅本机）

- **需求**：Cohere 只保留 `Cohere Transcribe 2.0 Q8_0`（历史版不需要了）；把软件里没测试的 ASR 测完；出最终测试报告和对比。
- **清理 Cohere 旧版**：
  - `vt-final/app.py`：`MODEL_CATALOG` / `MODEL_LABELS` / `MODEL_DOWNLOAD_GROUPS['asr']` 删除 `asr-cohere-ja-q8`
    （`cohere-asr-ja-v0.1-q8_0.gguf`）；注释写明 Cohere 只保留 2.0；`_recommended_backend_for_model` 的 cohere 兜底保留。
  - `tests/test_new_models.py`：`NEW_ASR_KEYS` 与 expected 去掉 `asr-cohere-ja-q8`，新增其已从 catalog/labels/asr 组移除的断言；
    删除旧文件名后端断言。
  - 安装版删除 `_internal/crispasr/cohere-asr-ja-v0.1-q8_0.gguf`；清理旧评测产物 `cohere_ja_v01_*`、`cohere_v1_base_*`、
    `scores_cohere_ja.json`、`scores_cohere_v1_base.json`、`outputs/song/cohere_ja_v01.*`、`song_scores.json` 的 `cohere_ja_v01` 键；
    `jobs/cohere-base/`（旧基座 03-2026 对照模型 2.4 GB + 日志）删除。
- **补测唯一未测 ASR：faster-whisper large-v3-turbo**（模型目录 `_internal/crispasr/faster_whisper/models/faster-whisper-large-v3-turbo`，
  同 `fw_asr.py` 的 CT2 参数，`run_fw_eval.py --model ...`；歌曲用 `run_song_turbo.py` 调 `_internal/fw_asr/fw_asr.exe`）：
  - LibriSpeech test-clean（2620）：WER **1.884%**（CI 1.715–2.045）SER 22.90 exact 77.10 speed 53.7x；
  - FLEURS en（647）：WER **4.403%**（CI 3.987–4.852）SER 50.08 exact 49.92 speed 62.6x；
  - FLEURS ja（650）：CER **4.705%**（CI 4.315–5.130）SER 67.08 exact 32.92 speed 65.6x；
  - 歌曲 LRC（70 句）：CER **10.9%**，行覆盖 91.3%，40/70 完全命中，57 句，4.2 s；
  - 对照 large-v3：Libri 2.284（turbo 更好）、FLEURS en 3.991、FLEURS ja 4.503、歌曲 8.9（turbo 均略差）；turbo 约快 3–4 倍。
- **最终报告**：`jobs/asr-bench/FINAL_REPORT.md`（并复制为 `REPORT.md`）：只列当前保留的 8 个 ASR 模型
  （Cohere 2.0 / Qwen Q8 / fw large-v3 / fw turbo / Haas v1.5 / Haas v1.0 / kotoba v2.2 / Reazon v2），
  含 LibriSpeech、FLEURS en、FLEURS ja、歌曲 LRC 四张表与分场景选型建议；旧 Cohere/Qwen 变体仅作移除说明。
  产物：`outputs/fw_turbo_*.json`、`scores_fw_turbo_*.json`、`outputs/song/fw_turbo.srt`、`outputs/song_scores.json` 的 `fw_turbo` 键、
  `orchestrate_turbo.py`、`run_song_turbo.py`。
- **验证/落地**：`tests.test_new_models` + `tests.test_model_settings_sync.DownloadCatalogTests` 28 项全过；
  重新打包 `app.spec --distpath dist_20270101b`（`VoiceTransl.exe` SHA256 `c4d4f78823a61fe37e75d4bd9acd584f17bbd11b142d3b46ae11d10c38f6fad3`），
  robocopy 覆盖 `E://Program//VoiceTransl`（保留 cache/project/gui_settings.yaml），exe 哈希一致，离屏启动 9 s 存活；
  安装版 Cohere 只剩 `cohere-transcribe-2-q8_0.gguf`；catalog ASR 8 个模型全部 `model_present=True`。
- 未 commit/push、未发版、未上传。

### 1.57 去除 Reazon/kotoba、4 个多语言 ASR 补测韩语、最终报告更新（2027-01-01，仅本机）

- **需求**：ReazonSpeech NeMo v2 F16 与 kotoba-whisper-v2.2 在软件里去除；软件现有 4 个多语言 ASR
  （Cohere 2.0 Q8、Qwen3-ASR 1.7B Q8、faster-whisper large-v3、faster-whisper large-v3-turbo）补测韩语；更新最终报告。
- **去除 Reazon / kotoba**：
  - `vt-final/app.py` 的 `MODEL_CATALOG` / `MODEL_LABELS` / `MODEL_DOWNLOAD_GROUPS['asr']` 删除
    `asr-reazon-v2-f16`、`asr-kotoba-v22`；`tests/test_new_models.py` 更新为断言这两键已移除（保留 cohere-v2-q8 与 plamo 断言）。
  - 安装版删除 `reazonspeech-nemo-v2-f16.gguf`、`kotoba-whisper-v2.2.gguf` 与 `project/cache/crispasr_models/` 下 kotoba 转换缓存；
    清理旧评测产物：`outputs/*reazon*`、`outputs/*kotoba*`、`scores_reazon.json`、`scores_kotoba*.json`、`outputs/song/` 对应文件、
    `song_scores.json` 对应键、`jobs/kotoba-official/`。
  - 当前保留 6 个 ASR：Cohere 2.0 Q8、Qwen3-ASR 1.7B Q8、fw large-v3、fw turbo、Haas v1.5、Haas v1.0。
- **韩语补测**（下载 FLEURS `ko_kr` test：382 条 / 1.33 h，`fleurs_ko_test.json`；`score_asr.py` 新增 `ko`：
  NFKC+去空白标点后 CER 主指标，并附按空格分词 word WER；`orchestrate_ko.py` 顺序跑 4 个模型，全部 failures=0）：
  - Cohere 2.0 Q8_0：CER **4.005%**（CI 3.103–4.995）、SER 34.03%、句完全正确 65.97%、word WER 8.326%、66.2x；
  - Qwen3-ASR 1.7B Q8_0：CER **4.497%**（3.569–5.501）、SER 41.36%、58.64%、word WER 10.403%、36.1x；
  - faster-whisper large-v3：CER **4.768%**（3.807–5.801）、SER 41.1%、58.90%、word WER 13.279%、28.4x；
  - faster-whisper large-v3-turbo：CER **4.813%**（3.845–5.840）、SER 43.98%、56.02%、word WER 13.172%、74.9x；
  - 结论：韩语 Cohere 2.0 仍第一，Qwen Q8 第二，Whisper large-v3 与 turbo 同档（CER 4.77 vs 4.81，turbo 词级 WER 略好）。
    产物：`outputs/{cohere_v2,qwen_generic_q8,fw_large_v3,fw_turbo}_fleurs_ko.json`、`scores_{cohere_v2,qwen_generic_q8,fw_large_v3,fw_turbo}_ko.json`。
- **最终报告**：重写 `jobs/asr-bench/FINAL_REPORT.md`（并复制为 `REPORT.md`）：只列 6 个保留模型；
  新增「5. 韩语结果」；英/日/歌曲表去掉 kotoba/Reazon；更新综合选型建议与移除记录。
- **验证/落地**：`tests.test_new_models` + `tests.test_model_settings_sync.DownloadCatalogTests` 28 项全过；
  重新打包 `app.spec --distpath dist_20270101c`（`VoiceTransl.exe` SHA256
  `38d8b0c8e4a4ff53e5156671578fd06d1876268083aa0da17995f542c103060a`），robocopy 覆盖 `E://Program//VoiceTransl`
  （保留 cache/project/gui_settings.yaml），哈希一致，离屏启动 9 s 存活；安装版 ASR 6 个模型全部 `model_present=True`。
- 未 commit/push、未发版、未上传。

### 1.58 ASR 下载列表改为三语 FLEURS 分数表，点击语言按分数排序（2027-01-01，仅本机）

- **需求**：ASR 下载列表按「模型 × 日语/英语/韩语」显示 FLEURS 分数；模型名用短名（Cohere Transcribe 2.0 Q8_0、
  Haas-ja-v1.5 F16、Haas-ja-v1.0 F16、faster-whisper large-v3 F16、faster-whisper large-v3-turbo F16、Qwen3-ASR 1.7B Q8_0）；
  点击表头语言可将该语言 FLEURS 分数最好的模型排到最前。
- **改动**：
  - `vt-final/app.py`：新增 `ASR_FLEURS_SCORES`（ja 2.285/3.942/4.181/4.503/4.705/5.333、
    en 3.318/3.991/4.403/3.181、ko 4.005/4.768/4.813/4.497；Haas 无英/韩成绩）、`ASR_SCORE_LANGUAGES`、
    `ASR_DOWNLOAD_ORDER`、`ASR_MODEL_DISPLAY_NAMES`、`asr_download_keys()`、`asr_download_sorted(lang)`；
    新增 `_ClickableLabel` / `_AsrScoreRow` / `_AsrDownloadPopup`（QDialog + Qt.Popup 卡片表格：表头 日语/英语/韩语可点击，
    激活列高亮 + ↑，分数 `%.3f%%`，缺失显示 `-`，点击行走 `_choose_model_to_download`）；
    `_show_model_download_menu` 对 `asr` 分类改用该弹层并做屏幕边界避让（其他分类保持 QMenu）。
  - `i18n.py`：zh/en/ja 新增 `asr_score_header_{ja,en,ko}`、`asr_score_header_tip`、`asr_score_tooltip`。
  - `tests/test_model_settings_sync.py`：新增 `test_asr_download_list_shows_fleurs_scores_and_sorts_by_language`
    （名称/默认序/三语排序/分数值/无成绩规则）并扩展 i18n 键齐全断言。
- **验证**：`tests.test_new_models` + `tests.test_model_settings_sync.DownloadCatalogTests` 29 项全过；
  离屏构建弹层核对默认/ja/en/ko 排序与单元格：默认与 ja 序 = Cohere 2.0 → Haas v1.5 → Haas v1.0 → large-v3 → turbo → Qwen Q8；
  en 序 = Qwen Q8 第一（3.181%）、Haas 两个 `-` 排最后；ko 序 = Cohere 2.0（4.005%）→ Qwen（4.497%）→ … → Haas 最后。
  注：离屏 Qt 无字体渲染，截图看不到文字，改为直接检查控件文本/顺序验证。
- **落地**：重新打包 `app.spec --distpath dist_20270101d`（`VoiceTransl.exe` SHA256
  `1741acb0c71c311ccc6b92dbff97ce35a06d01a32d653eebf00cbeb3088d7e02`），robocopy 覆盖 `E://Program//VoiceTransl`
  （保留 cache/project/gui_settings.yaml），哈希一致，离屏启动 9 s 存活。
- 未 commit/push、未发版、未上传。

### 1.59 ASR 下载列表默认按综合分数排名、左上角加「综合分数越低越好」备注（2027-01-01，仅本机）

- **需求**：按合并分数重新排名，在弹层左上角红框位置加备注「综合分数越低越好」。
- **综合分数定义**：`asr_combined_score(key)` 取该模型已测试语种的 FLEURS 分数等权平均（日/韩为 CER、英为 WER）；
  Haas 两个模型只有日语成绩，综合分=日语分数。结果：Cohere 2.0 3.203 < Haas v1.5 3.942 < Haas v1.0 4.181
  < Qwen Q8 4.337 < large-v3 4.421 < turbo 4.640。
- **改动**：
  - `vt-final/app.py`：新增 `asr_combined_score`；`asr_download_keys()` 默认按综合分升序（缺分最后，稳定保底）；
    `asr_download_sorted(lang)` 传语言时仍按该语种分数升序，`None` 时按综合分。
    `_AsrDownloadPopup` 左上角原空占位改为可点击 `_combined_note`（文本 `asr_score_combined_note`），
    综合排序时高亮 `asrCombinedNoteActive`，点击恢复综合排序；样式表新增 `asrCombinedNote` / `asrCombinedNoteActive`。
  - `i18n.py` zh/en/ja 新增 `asr_score_combined_note`、`asr_score_combined_tip`。
  - `tests/test_model_settings_sync.py` 更新默认排名（Cohere→Haas v1.5→Haas v1.0→Qwen→large-v3→turbo）、
    综合分数值断言与 i18n 键断言。
- **验证**：`tests.test_new_models` + `DownloadCatalogTests` 29 项全过；离屏弹层验证默认行为/备注文本/切换语言后点击备注恢复综合排序。
  重新打包 `app.spec --distpath dist_20270101e`（`VoiceTransl.exe` SHA256
  `63f8e0b21facada59d0af34ed253654c09a34f26eb5050d9d3c65a35080ae7e9`），robocopy 覆盖 `E://Program//VoiceTransl`，
  哈希一致，离屏启动 9 s 存活。
- 未 commit/push、未发版、未上传。

### 1.60 补测 Cohere Transcribe 2.0 F16：与 Q8_0 差距在噪声内，不加入软件（2027-01-01，仅本机）

- **需求**：按之前测试流程测 `cohere-transcribe-2.0-F16`，更好就加入软件并加测评分；差距不大就算了。
- **测试**：下载 `cstr/cohere-transcribe-2.0-GGUF/cohere-transcribe-2-f16.gguf`（4,304,633,760 B，约 4.30 GB；
  Q8_0 2.31 GB），同一流程 `crispasr.exe --server --backend cohere_v2`、FLEURS ja 650 / en 647 / ko 382 逐条默认解码
  + 歌曲 LRC（`param.txt` 原参数），全部 failures=0（`orchestrate_cohere_f16.py`、`run_song_f16.py`）：
  - FLEURS ja CER：F16 **2.306%**（CI 1.962–2.665）vs Q8 2.285% → +0.021pp（配对 bootstrap CI −0.018~+0.071）
  - FLEURS en WER：F16 **3.304%**（2.914–3.715）vs Q8 3.318% → −0.014pp（CI −0.083~+0.041）
  - FLEURS ko CER：F16 **3.999%**（3.098–4.989）vs Q8 4.005%（word WER 8.361 vs 8.326）→ −0.006pp（CI −0.017~0.000）
  - 歌曲 LRC：F16 **10.0%**（92.2% 覆盖、43/70、34 句）与 Q8 完全相同（逐句一致）
  - 速度约 47–59x，低于 Q8 的 60–66x；体积约 1.9 倍。
- **结论**：全部差异不显著（CI 跨 0），属于量化噪声级别 → 按用户约定**不加入软件**（catalog / 下载列表 / 安装目录均不变，
  仍只保留 Cohere Transcribe 2.0 Q8_0）。4.3 GB 模型文件与歌曲 srt 已删，分数存档：
  `jobs/asr-bench/scores_cohere_f16_{ja,en,ko}.json`、`outputs/cohere_f16_fleurs_{ja,en,ko}.json`、`outputs/song_f16_scores.json`；
  `FINAL_REPORT.md` / `REPORT.md` 新增 §6.1。
- 未改代码、未重新打包、未 commit/push、未发版。

### 1.61 离线翻译模型 FLORES 评测 + 翻译下载列表改为分数表格（2027-01-01，仅本机）

- **需求**：离线翻译模型做专业测评并出报告；软件下载列表像 ASR 一样改短名表格；Sakura 这类日语专精只测日语。
- **方法**：FLORES-200 devtest 1012 句（ja/en/ko → zh-Hans）；`vt-final/translate/translate.exe` + llama-server 同软件链路：
  Sakura=`sakura-v1.0`（v1.5 带 system，v2 无 system）；Hy-MT3/TranslateGemma=`ForGal-json` + 简化 JSONL prompt（`OverwritePrompt`）；
  Qwen3.5=`ForGal-json` 默认 prompt；PLaMo=`plamo-v1.0` PFML3（`run_plamo_direct.py` 同 prompt/参数，24 并发）。
  清空字典、contextNum=0、batch16、workers 4/8、温度 0；sacreBLEU 2.6.0 chrF（主）+ BLEU（`tokenize='zh'`）+ 失败计数；
  未用 COMET（本机无 torch）。Hy-MT3 1.8B/TG-4B 临时下载补测（`jobs/mt-bench/models`，未装进软件）；Sakura v2 IQ4_XS 未测。
- **结果（chrF 综合 = 已测语种平均）**：
  - PLaMo 3 Translate 8B Q6_K 33.16（日 30.00 / 英 38.46 / 韩 31.01，三语第一，0 失败）
  - TranslateGemma 12B Q4_K_M 32.23（29.35/36.84/30.49）
  - Hy-MT3 7B Q4_K_M 31.42（28.04/37.16/29.06，1 句 en 失败）
  - Qwen3.5 9B Q4_K_M 30.39（27.07/35.60/28.50）
  - Hy-MT3 1.8B Q8_0 29.07（26.20/36.05/24.97，en 16 + ko 64 失败）
  - TranslateGemma 4B Q4_K_M 28.44（25.70/32.88/26.74）
  - Sakura v2.0beta1 Q6_K 27.66（仅日）、Sakura v1.5 IQ4_XS 26.65（日）、Sakura v1.5 Q6_K 26.39（日）
  - 语域说明：FLORES 正式书面语对 Sakura 不利；此前对白/LRC 横评 Sakura 最优（`MODEL_EVAL.md`），正式/多语种推荐 PLaMo，动画对白/歌曲保留 Sakura v2 Q6_K。
- **软件改动**：
  - `vt-final/app.py`：`TRANSLATION_CHRF_SCORES`（9 模型）、`TRANSLATION_MODEL_DISPLAY_NAMES`（Sakura-14B v1.5 Q6_K 等 10 个短名）、
    `TRANSLATION_DOWNLOAD_ORDER`、`translation_combined_score`、`translation_download_keys`、`translation_download_sorted`（默认综合降序；
    按语种降序；缺分排最后）；新增 `_MtScoreRow`、`_TranslationDownloadPopup`（弹层样式、表头 日语/英语/韩语、高分在前、
    左上角备注「综合分数越高越好」可点击恢复综合排序）；`_show_model_download_menu('translation')` 走新弹层，抽取 `_exec_score_popup` 共用。
  - `i18n.py`：zh/en/ja 新增 `mt_score_header_tip`、`mt_score_tooltip`、`mt_score_combined_note`、`mt_score_combined_tip`。
  - `tests/test_model_settings_sync.py`：新增 `test_translation_download_list_shows_flores_scores_and_sorts`（综合/各语种顺序、短名、
    分数值、Sakura 仅日语、未测模型为 None）并扩展 i18n 断言。
- **验证/落地**：单测 30 项全过；离屏翻译弹层核对默认/ja/en 排序与 10 行文本；报告 `jobs/mt-bench/FINAL_REPORT.md`（同步 `REPORT.md`）；
  重新打包 `app.spec --distpath dist_20270101f`（`VoiceTransl.exe` SHA256
  `a2ee4f9acea905d02092a71d60d8ad09309d4497a93be3146fb1fc14317c58c5`），robocopy 覆盖安装版，哈希一致，离屏启动 9 s 存活。
- 未 commit/push、未发版、未上传。

### 1.62 下载列表：模型名称前加下载状态列、新增综合分数列，每列最优分数标绿（2027-01-01，仅本机）

- **需求**：模型下载列表在模型名称前面加一列「下载状态」（显示「已下载」/「未下载」，「已下载」用蓝色）；
  另外显示综合评分，并把每一列最好的分数用绿色显示。
- **软件改动（`vt-final/app.py`）**：
  - ASR 与翻译两个弹层 row/header 结构统一：`下载状态`（宽 88）→ `模型名称`（左上备注保持原位置）→ `综合`（62）→ `日语/英语/韩语`（各 62）。
  - 下载状态由既有 `model_present(key)` 实时判断（每次打开弹层重新读取文件）：已下载蓝 `#2563EB`（`asrStatusDownloaded`/`mtStatusDownloaded`，
    9pt 半粗），未下载灰 `#9AA3AF`（`asrStatusMissing`/`mtStatusMissing`）；表头 `下载状态`/`Status`/`取得状況`。
  - 新增综合分列：显示 `asr_combined_score`（`{:.3f}%`）/ `translation_combined_score`（`{:.2f}`），缺分灰 `-`；
    综合列表头 `综合` 可点击按综合排序（与左上备注点击等效，激活时高亮/带箭头）；默认仍为综合排序。
  - 每列最优标绿：`_asr_best_values`（每列取最小）/ `_translation_best_values`（每列取最大），`_is_best_score` 容差 1e-9；
    最优 cell 用 `*Best` 对象名（`#16A34A` 绿色加粗），其余保持深灰；ASR：综合/日/韩最优 Cohere 2.0、英语最优 Qwen Q8；
    翻译：综合/日/英/韩最优全部 PLaMo 3。
  - 抽 `_make_score_label` 生成分数标签（统一格式、tooltip、宽度与对象名）。
- **i18n（`vt-final/i18n.py`）**：zh/en/ja 新增 `download_status_header`、`download_status_downloaded`、
  `download_status_not_downloaded`、`score_header_combined`、`asr_combined_tooltip`、`mt_combined_tooltip`。
- **测试（`tests/test_model_settings_sync.py`）**：新增 `test_download_list_best_values_per_column`（每列最优值断言）、
  `DownloadPopupStatusAndBestScoreTests` 两测（离屏实例化两弹层：状态列在模型名左侧、顺序为状态→名称；已下载/未下载文案与对象名；
  最优标签数量与文本分别为 ASR Cohere 4 列中 3 列最优 + Qwen 英语 1 列、翻译 PLaMo 4 列全优；Sakura v2 IQ4_XS 缺分灰 `-`）；
  i18n 键断言扩展。相关 36 项单测全过（`AppIconHighDpiTests` 单跑为既有离屏环境崩溃，与本次改动无关）。
- **验证/落地**：重新打包 `app.spec --distpath dist_20270101g`（`VoiceTransl.exe` SHA256
  `02ddbc0760a6eec80dcabf736c962eab9003370833479240c507b998258a0b91`）；覆盖前关闭了正在运行的安装版实例（空闲），
  robocopy `/E /XD cache project /XF gui_settings.yaml` 覆盖 `E:\Program\VoiceTransl`，源码包/安装版 exe 哈希一致；
  离屏启动安装版存活约 15 s（160 MB，PID 19996）后停止。模型/配置/缓存未动。
- 未 commit/push、未发版、未上传。

### 1.63 Sakura v1.5 只保留 IQ4_XS、去除 Q6_K；下载列表新增「大小」列（2027-01-01，仅本机）

- **需求**：Sakura-14B v1.5 Q6_K 与 v1.5 IQ4_XS 成绩如此接近，只保留 IQ4_XS；并把模型大小放进下载列表。
- **移除 `sakura-q6k`（v1.5 Q6_K，文件 `sakura-14b-qwen3-v1.5-q6k.gguf`，12.1 GB）**：
  - 依据：FLORES ja chrF6 v1.5 Q6_K 26.39 vs IQ4_XS 26.65；此前本地 LRC 歌曲 v1.5 q6k 35.3 / iq4xs 36.3（iq4xs 略高）；
    两者几乎等价而 iq4xs 少 4 GB。保留 `sakura-iq4xs`（8.2 GB）及 v2.0beta1 两档（未动）。
  - `vt-final/app.py`：删除 `MODEL_CATALOG`/`MODEL_LABELS`/`MODEL_DOWNLOAD_GROUPS['translation']`/`TRANSLATION_CHRF_SCORES`/
    `TRANSLATION_DOWNLOAD_ORDER`/`TRANSLATION_MODEL_DISPLAY_NAMES` 中的 `sakura-q6k`；翻译下载列表剩 9 个模型。
  - `recommend_local_models`：删除 `sakura-q6k` 分支，整卡 ≥ 11 GB 统一推荐 `sakura-iq4xs`（16 GB 卡 aligner 仍 f16，不再因 v1.5 Q6 门槛跳过）；
    `pick_local_model_for_translator` 的 Sakura 优先顺序变为 `sakura-iq4xs` 在前（下载组顺序）。
  - 安装目录删除 `E:\Program\VoiceTransl\_internal\llama\sakura-14b-qwen3-v1.5-q6k.gguf`；其余模型/配置/缓存保留。
- **下载列表新增「大小」列**：ASR/翻译两个弹层的列顺序改为
  `下载状态 | 模型名称 | 大小 | 综合 | 日语 | 英语 | 韩语`；大小取 `MODEL_LABELS[key][1]`，统一显示 `{:.1f} GB`
  （如 Cohere 2.4 GB、PLaMo 7.0 GB、Sakura v1.5 IQ4_XS 8.2 GB）；新表头 i18n `score_header_size`（大小 / Size / サイズ）。
  样式 `asrModelSize`/`mtModelSize`（9pt 深灰）与表头 `asrSizeHeader`/`mtSizeHeader`。
- **测试（`tests/test_model_settings_sync.py`、`tests/test_encoding_resilience.py`）**：
  新增 `test_sakura_v15_q6k_is_removed_and_only_iq4xs_kept`（catalog/labels/groups/scores/display 全无 q6k，iq4xs 保留）；
  更新 Sakura 本地选择/推荐断言（16 GB 也推荐 `sakura-iq4xs`）、翻译列表 9 模型顺序与短名、三语排序末尾 3 个 Sakura；
  弹层测试新增大小表头与 `asrModelSize`/`mtModelSize` 文本断言（9 行翻译列表、无 q6k）；i18n 键断言加 `score_header_size`。
  相关 71 项单测全过。
- **验证/落地**：重新打包 `app.spec --distpath dist_20270101h`（`VoiceTransl.exe` SHA256
  `f770dc6548f94dbe1ab72a6e21922e10c8c9a0e8ff85156d710f86ff3db25989`），robocopy 覆盖 `E:\Program\VoiceTransl`（保留 cache/project/gui 配置），
  源包/安装版 exe 哈希一致；安装目录已删除 v1.5 Q6_K 权重（剩余 llama：v1.5 IQ4_XS 7.7G、v2 Q6_K 12G、Qwen3.5、Hy-MT3、TG12、PLaMo）；
  离屏启动安装版存活验证通过。未 commit/push、未发版、未上传。

### 1.64 补测 Sakura v2.0beta1 IQ4_XS，分数与 Q6_K 接近 → 移除 v2 Q6_K（2027-01-01，仅本机）

- **需求**：测试 `Sakura-14B v2.0beta1 IQ4_XS`；若分数与 v2 Q6_K 非常接近，则去掉 v2 Q6_K。
- **下载**：`sakura-14b-qwen3-v2.0beta1-iq4xs.gguf`（8,180,360,480 B，HF LFS SHA256
  `5598266d5de45630227c9dff0d231a43378485863e9513cc5719dbb2722b5bf0`）。`tools/download_hf_parallel.py` 成功率 100%，
  但组装删分片时被环境安全删除钩子拦截（`SAFE_DELETE_BULK_CONFIRM_REQUIRED`），并非下载损坏；手动把 `.assembling`（0–49 片）
  续接 part50–60，总字节与 SHA256 均与 HF 元数据一致后落盘。
- **评测**：同 §2 FLORES-200 devtest 1012 句，`mt_bench.py --model sakura-v2-iq4xs --langs ja --tag run4`（`sakura-v1.0`、context 0、
  batch16、4 worker、温度 0），155.6 s，0 失败/0 空；`score_mt.py` 更新 `mt_scores.json`。
  - v2 IQ4_XS：**chrF 27.55 / BLEU 31.70**（len_ratio 0.973），去标点 chrF6 29.58（半角标点 1360；风格同 Q6_K）。
  - v2 Q6_K：27.66 / 31.66，去标点 29.78。语料级差 **-0.11**；句级 chrF 平均差 -0.07，配对 bootstrap 2000 次 95% CI
    **[-0.39, +0.26] 跨 0**；体积 8.2 GB vs 12.1 GB。判定“非常接近”。
- **软件改动**：`vt-final/app.py` 删除 `sakura-v2-q6k` 的 catalog/label/下载组/分数/排序/短名；`TRANSLATION_CHRF_SCORES` 新增
  `sakura-v2-iq4xs: {'ja': 27.55}`；翻译列表剩 **8** 个模型（默认序 PLaMo 33.16 → TG12 32.23 → Hy7 31.42 → Qwen 30.39 →
  Hy1.8 29.07 → TG4 28.44 → Sakura v2 IQ4_XS 27.55 → Sakura v1.5 IQ4_XS 26.65）；Sakura 只剩 v1.5/v2 两个 IQ4_XS。
  安装目录删除 `sakura-14b-qwen3-v2.0beta1-q6k.gguf`（12.1 GB），将评测用 IQ4_XS 移入 `_internal\llama\`（两个 Sakura 权重都 7.7 GiB）。
- **测试**：`test_sakura_q6k_variants_removed_only_iq4xs_kept`（两个 Q6_K 全负断言 + 两个 IQ4_XS 在列）、`test_sakura_v2_iq4xs_is_catalogued_with_mirror_url`、
  翻译列表 8 模型排序/短名/分数断言、弹层无分用例（临时移除 iq4xs 分数验证灰 `-`）与 `mtCombinedValue 27.55`；相关 71 项全过。
- **验证/落地**：重新打包 `app.spec --distpath dist_20270101i`（`VoiceTransl.exe` SHA256
  `41f53c5b2be2031e6e8d09a47b3e358a6ad6b2f9b5caa699ec4f79b3e8d19b1e`），robocopy 覆盖安装版，哈希一致；离屏启动安装版存活约 25 s 后停止。
  报告：`jobs/mt-bench/FINAL_REPORT.md`（同步 `REPORT.md`）更新 Sakura 行/结论并新增 §6.1。未 commit/push、未发版、未上传。

### 1.65 去掉综合评分列，默认按日语评分排序（2027-01-01，仅本机）

- **需求**：把「综合」评分那一列去掉，默认按日语评分排序，越好越靠前。
- **改动（`vt-final/app.py`）**：
  - ASR/翻译两个弹层删除「综合」数值列（行内 `asrCombined*`/`mtCombined*` 标签）与「综合」表头；列顺序固定为
    `下载状态 | 模型名称 | 大小 | 日语 | 英语 | 韩语`；行宽减少 62 px。
  - 默认 `_sort_lang = 'ja'`：ASR 按日语 FLEURS 升序、翻译按日语 FLORES chrF 降序；`asr_download_keys()`/
    `asr_download_sorted(None)` 与 `translation_download_keys()`/`translation_download_sorted(None)` 均回落到日语。
    ASR 默认序变化（相较原综合排序，large-v3/turbo 提前、Qwen 排最后）：Cohere 2.285 → Haas v1.5 3.942 → Haas v1.0 4.181 →
    large-v3 4.503 → turbo 4.705 → Qwen 5.333。翻译默认序：PLaMo 30.00 → TG12 29.35 → Hy7 28.04 → Sakura v2 IQ4_XS 27.55 →
    Qwen3.5 27.07 → Sakura v1.5 IQ4_XS 26.65 → Hy1.8 26.20 → TG4 25.70。
  - 左上角综合排序备注改为静态说明 `asrDefaultNote`/`mtDefaultNote`（新 i18n `asr_score_default_note`/`mt_score_default_note`：
    默认按日语评分排序（越低/越高越好））；旧综合排序点击入口、综合表头、combined 最优值逻辑移除
    （`asr_combined_score`/`translation_combined_score` 数据函数保留，但不再参与排序/界面）。
  - 日/英/韩每列最优仍绿色加粗：ASR 日/韩最优 Cohere、英最优 Qwen（共 3 个绿标）；翻译三列均 PLaMo（3 个绿标）。
- **测试（`tests/test_model_settings_sync.py`）**：ASR 默认序与翻译默认序/短名更新，`sorted(None)` 与 `'ja'` 一致；
  最优值仅三语（无 combined）；弹层断言 `_sort_lang == 'ja'`、日语 header active 并带 ↑/↓、备注对象名与文本、
  行内对象名列表精确匹配（无 Combined）与绿标总数 3；i18n 键加两个 default_note。相关 71 项全过。
- **验证/落地**：`app.spec --distpath dist_20270101j` 重新打包（`VoiceTransl.exe` SHA256
  `ffcb541b3988301e1531a4a27407b272b68266c9d969025cce420883bfb1ffa3`），robocopy 覆盖 `E:\Program\VoiceTransl`，哈希一致，
  离屏启动存活验证通过。报告顶部下载列表说明同步更新。未 commit/push、未发版、未上传。

### 1.66 下载列表新增「生成速度/转写速度」列（2027-01-01，仅本机）

- **需求**：加入「生成速度」评分排名，越快越好。
- **翻译生成速度（单流实测）**：`jobs/mt-bench/bench_speed.py` 逐模型单流测速（llama-server `-ngl 100 -np 1 -c 8192`，
  PLaMo/TG 加 `--no-jinja --chat-template`，同一日语提示 `/completion` `n_predict=96`、`ignore_eos`、`temperature=0`、
  `top_k=1`、`seed=1`，预热 1 次 + 3 次取 `predicted_per_second` 中位数）：
  Hy-MT3 1.8B Q8 **239.3 tok/s** > TG4 175.1 > Qwen3.5 9B 102.5 ≈ Hy-MT3 7B 102.3 > PLaMo 3 8B 79.2 > TG12 70.8 >
  Sakura v1.5 IQ4_XS 70.5 ≈ Sakura v2 IQ4_XS 70.1（`translation_speeds.json`、`speed_*_server.log`；报告新增 §6.2）。
- **ASR 转写速度**：既有 `scores_*_fleurs_ja.json` 的 `speed_x_realtime`：Haas v1.5 73.84x、Haas v1.0 72.66x、turbo 65.58x、
  Cohere 62.22x、Qwen 41.54x、large-v3 16.47x。
- **UI 改动（`app.py`/`i18n.py`）**：ASR/翻译弹层末尾加宽 92 的速度列（列序 `下载状态 | 模型名称 | 大小 | 日语 | 英语 | 韩语 | 速度`）：
  翻译表头「生成速度」/单元格 `79.2 tok/s`；ASR 表头「转写速度」/单元格 `62.2x`；表头可点击按速度降序（激活箭头 ↓），默认仍按日语排序；
  最快值绿色（`asrSpeedBest`/`mtSpeedBest`）：ASR Haas v1.5 73.8x、翻译 Hy-MT3 1.8B 239.3 tok/s；缺数据灰色 `-`。
  新增 `ASR_SPEED_SCORES`、`TRANSLATION_SPEED_SCORES`、排序支持 `'speed'`、best 含 speed；`_make_score_label` 增加 width 参数；
  tooltip 与表头三语新增 6 个键。
- **测试**：ASR/翻译速度排序预期、速度数值/最优值、弹层速度列文本与对象名、点击速度表头首行切到最快模型及箭头激活态；
  相关 71 项全过。重新打包 `app.spec --distpath dist_20270101k`（`VoiceTransl.exe` SHA256
  `841f04ee4f4e9b34b10b0a1ad2370dd45c1a2f4e9eee1d9d10d7903593390acc`），robocopy 覆盖安装版哈希一致，离屏启动验证通过。
  未 commit/push、未发版、未上传。

### 1.67 速度列改为相对排名「第 N 名」，绝对速率仅保留在报告（2027-01-01，仅本机）

- **需求**：列表直接显示 tok/s / x 是本机（4080S 16GB）绝对值，别人硬件不同；相对排名才跨环境成立，报告保留测试环境+绝对速率。
- **UI 改动（`app.py`/`i18n.py`）**：两弹层最后一列统一 `速度排名`（`速度排名` / `Speed rank` / `速度順位`），
  单元格显示 `第 N 名` / `#N` / `N 位`（`speed_rank_item`），不再显示绝对 tok/s / x；第 1 名绿色加粗（`asrSpeedBest`/`mtSpeedBest`），
  其余深灰（`*SpeedValue`），缺数据灰 `-`；点击表头按速度排名降序（箭头 ↓ 激活），默认仍按日语评分排序；
  tooltip「第 X 名 / 共 N 个模型，第 1 名最快；绝对速度因硬件而异」。新增 `_speed_ranks`（1-based 排名，缺数据不参与）与
  `_make_speed_rank_label`；`_AsrScoreRow`/`_MtScoreRow` 增加 `speed_rank`/`speed_total` 参数；排序仍用 `'speed'` 按速率降序。
  - 排名：翻译 Hy-MT3 1.8B 1、TG4 2、Qwen3.5 3、Hy-MT3 7B 4、PLaMo 5、TG12 6、Sakura v1.5 7、Sakura v2 8；
    ASR Haas v1.5 1、Haas v1.0 2、turbo 3、Cohere 4、Qwen 5、large-v3 6。
  - 绝对速率与测试环境继续留在 `jobs/mt-bench/FINAL_REPORT.md` §6.2（RTX 4080 SUPER 16 GB 单流 tok/s）与 ASR 报告（x 实时）。
- **验证/落地**：测试改为验证相对名次文本、`_speed_ranks` 排名/缺数据、首行切换仍正确，相关 71 项全过；
  `app.spec --distpath dist_20270101l`（`VoiceTransl.exe` SHA256 `39a69ff3e86bae074dacf700c084dc6f61fc992c6b94b1f738e612dc148101ce`），
  robocopy 覆盖安装版哈希一致，离屏启动验证通过。未 commit/push、未发版、未上传。

### 1.68 速度列改为相对百分比：第一名 100%，其余按比例递减（2027-01-01，仅本机）

- **需求**：按百分比排名，第一名 100%，后面根据比例往下减。
- **UI（`app.py`/`i18n.py`）**：速度列改名「相对速度」（`Rel. speed` / `相対速度`）；新增 `_speed_percentages(keys, scores)`：
  以本组最快模型为 100%，其余按 `score / max_score × 100` 折算；`_make_speed_percent_label` 显示 `100%`（最快，绿色 `*SpeedBest`）
  或一位小数百分比（如 `73.2%`，深灰 `*SpeedValue`），缺数据灰色 `-`；点击速度表头按比例降序（更快在前），默认仍按日语排序。
  行构造参数改为 `speed_pct`；tooltip/表头改为「相对速度：{value}%（以最快模型为 100%；绝对速度因硬件而异）」。
  - 翻译：Hy-MT3 1.8B 100%、TG4 73.2%、Qwen3.5 42.8%、Hy-MT3 7B 42.7%、PLaMo 33.1%、TG12 29.6%、Sakura v1.5 29.5%、Sakura v2 29.3%。
  - ASR：Haas v1.5 100%、Haas v1.0 98.4%、turbo 88.8%、Cohere 84.3%、Qwen 56.3%、large-v3 22.3%。
  - 绝对 tok/s / x 速率与 RTX 4080 SUPER 16 GB 环境仅保留在报告 §6.2 / ASR 报告。
- **测试**：`test_download_list_best_values_per_column` 改测 `_speed_percentages` 比例与缺数据；弹层断言改 `84.3%`、`100%`、`29.3%`、`100%`；
  相关 71 项全过。重新打包 `app.spec --distpath dist_20270101m`（`VoiceTransl.exe` SHA256
  `564d66ed4be1969d9e8f4a7b69d8bd40ea395d2ce91457bdef5e47978ca7510b`），robocopy 覆盖安装版哈希一致，离屏启动验证通过。
  未 commit/push、未发版、未上传。

### 1.69 下载备注链接评测详情页、统一评测报告与 1.32 正式版（2027-01-01）

- **需求**：1）整理 2026-12-29~2027-01-01 所有 ASR 与翻译模型的最终详细测评（测试项目、软件、片源、时长、硬件、分数、场景选型），上传仓库；2）下载列表左上角「默认按日语评分排序（越低/越高越好）」加链接，点击打开对应测评详情网页；3）把之前与今天未提交的更新一起上传到 fork 仓库，发布 **1.32 正式版**，并同步提交上游 PR（不带版本号，由原作者定原版版本号）。
- **统一评测报告**：
  - 新增 `vt-final/docs/MODEL_EVALUATION.md`（完整 Markdown 报告）与 `vt-final/docs/model-evaluation.html`（自包含样式页，GitHub Pages 发布），整合：
    - 评测环境：RTX 4080 SUPER 16 GB / Intel i7-14700KF（20C/28T）/ 32 GB RAM / Windows 11 / NVIDIA 621.47；VoiceTransl 1.32、CrispASR 0.8.60、faster-whisper `fw_asr`（CT2）、llama.cpp b13799、sacreBLEU 2.6.0。
    - ASR：LibriSpeech test-clean（2620 句/5.40 h）、FLEURS en_us（647/1.77 h）、ja_jp（650/2.36 h）、ko_kr（382/1.33 h）、歌曲 LRC（70 句/246.9 s）；保留 6 模型的 WER/CER/CI/SER/句正确率/歌曲覆盖与速度、Cohere F16 对照、移除模型对比。
    - 翻译：FLORES-200 devtest 1012 句 × 日/英/韩→zh-Hans，chrF/BLEU、失败句、长度比、单流 tok/s 与相对速度、10 个模型（含已移除 Q6_K）完整对比、FLORES 与口语域差异说明。
    - 场景选型：默认/英语/日语对白/歌曲/韩语/低显存/长音频，以及听写+翻译组合推荐。
  - 生成脚本 `jobs/mt-bench/render_eval_page.py`（Markdown → 带导航/响应式表格的 HTML）。
- **下载列表备注链接（`app.py` / `i18n.py`）**：
  - 新增常量 `EVAL_REPORT_URL = 'https://loopcc.github.io/VoiceTransl-Fix-WinCUDA/model-evaluation.html'`。
  - `_ClickableLabel` 增加 `WA_Hover`；ASR/翻译弹层的 `_default_note` 由 QLabel 改为 `_ClickableLabel`，对象名沿用 `asrDefaultNote`/`mtDefaultNote`，样式改为蓝色下划线（hover 深蓝），tooltip 用新增三语键 `asr_score_default_note_tip` / `mt_score_default_note_tip`；点击分别打开 `EVAL_REPORT_URL + '#asr'` / `'#mt'`。
  - `APP_VERSION` 从 `'1.32 beta5'` 改为 `'1.32'`（正式版）；`test_encoding_resilience` 版本断言同步。
- **文档/版本**：`vt-final/README.md`、`README_EN.md` 更新为「1.32 正式版」，补充 Cohere 2.0/Qwen Q8/PLaMo 3/模型精简/下载表格/评测链接与 6.1~6.3 分数与场景表；`docs/MODEL_EVALUATION.md`、`docs/model-evaluation.html` 入库。
- **测试**：`DownloadPopupStatusAndBestScoreTests` 新增备注可点击性、链接样式、tooltip 与点击 URL（`#asr`/`#mt`）断言；i18n 键检查加入两条新提示键；相关 77 项单元测试全部通过（含 1.70 新增 Cohere 分句用例）。
- **打包/发布**：`app.spec` 重新打包到 `dist_20270101_release`（`VoiceTransl.exe` SHA256 `13bacfd2e6724519647fc75cdc31c877a9b8fdd6796f9b89b15b447973452324`）；robocopy 覆盖 `E://Program//VoiceTransl`（保留 cache/project/gui_settings.yaml），安装版 exe 哈希一致，离屏启动存活验证通过。
- **仓库/PR**：fork `main` 提交并推送，打 tag `v1.32`，GitHub Release「VoiceTransl 1.32 正式版」已创建（首次资产因超 2GB / 随后修复见 1.70，最终为两包资产）；启用 GitHub Pages（main `/docs`），报告页 `https://loopcc.github.io/VoiceTransl-Fix-WinCUDA/model-evaluation.html`。上游 `pr` 仓库 `feat/1.32-beta` 提交 `00c6b3d9181ba8512f1c4f49a618ebf6194e1e94` 并推送，PR #64 标题/正文更新为不含版本号的本轮说明（原作者自定原版版本号）。未上传任何模型权重。

### 1.70 Cohere 句级字幕重建：关闭 split-on-punct + JSON 词级时间戳分句（2027-01-01，仅本机 + 安装版）

- **现象**：Cohere Transcribe 2.0 Q8_0 + PLaMo 3 的 95 分钟日语对白测试片源输出 781~789 条字幕，其中单字 81 条（10.4%）、≤2 字 276 条（35.3%），大量词被切成「前半字 / 后半词」两三条，PLaMo 只能逐碎片翻译，出现单字输出与未翻译假名；旧组合（Haas 1.5 + Sakura v2）仅 247 条、单字 2 条。
- **根因实测**（原视频 16k 单声道，同一 Cohere 2.0 Q8_0 + 同一 VAD/对齐模型）：
  - 70 s 片段对比：现行参数（`--split-on-punct --force-aligner` + VAD 0.3/200）16 条、单字 3、≤2 字 6；**仅去掉 `--split-on-punct`** 9 条、单字 0、≤2 字 0，被切开的词恢复完整；无强制对齐仍有相同碎片 → 主因是 `--split-on-punct`，不是对齐器。
  - 尝试 `--split-on-punct` 不带/带 `--force-aligner`、带 `--split-on-word`：仍把词切成单字，无法靠调整对齐绕过。
  - 放宽 VAD（0.5/500）全片 391 条、单字 0 但最长字幕 69.3 s、>10 s 51 条，且若干句子误听/漏句——不采用改 VAD 阈值，保留 0.3/200。
  - 全片只关 `--split-on-punct`：439 条、单字 0、≤2 字 1，但出现 137 条多句合并字幕、最长 40.6 s——原因是同一条 VAD 段/对齐段里有多句。
  - 加 `--output-json-full` 后发现 `transcription[].words[]` 带**逐词/逐字 offsets（毫秒）**；按句末标点（`。！？!?` 及后随引号/括号）分组，每句取首词起点→末词终点，可精准恢复真实时间轴（例：18.92-19.00 的短应答、23.72-26.28 的后续句，与原始精确时间一致）。
- **改动**：
  - 新增 `vt-final/asr_segment_post.py`：
    - `segments_from_crispasr_json()`：从 `--output-json-full` 的 `words` 取毫秒 offsets，按句末标点分组重建句级行；单词内含多个句末标点时按字符比例切分；无 words 时按文本比例兜底；保证时间轴单调不重叠。
    - `rewrite_srt_from_crispasr_json()` / `rewrite_srt_by_text_split()` / `postprocess_cohere_srt()`：优先用 JSON 词级时间戳重写 SRT，缺 JSON 时按句末标点比例切分；写出标准 UTF-8 SRT。
  - `vt-final/app.py`：
    - 新增 `_uses_cohere_segment_fix()`（`cohere`/`cohere_v2` 后端或文件名含 `cohere-transcribe`）与 `_strip_command_options()`。
    - `_build_crispasr_command()` 对 Cohere 移除 `--split-on-punct`/`-sp`，追加 `--output-json-full`（已有则不重复）；其他后端（Qwen/Haas/whisper/faster-whisper）命令不变。
    - `_process_single_audio()` 在 CrispASR 产出 SRT 后，若为 Cohere，读取同目录 `transcript.json` 调 `postprocess_cohere_srt()` 重建句级 SRT，再 `make_prompt` 送翻译；同时记一条 detail 日志 `Cohere sentence segmentation: N cues`。
  - 新增 `tests/test_cohere_segment_post.py`：覆盖 Cohere 命令去 split / 加 JSON、其他后端保持 split、词级时间戳分句、单词多句切分、比例兜底、JSON 优先重写 SRT 共 6 条；连同相关测试共 77 条通过。
- **原视频全片验证**（95 分钟日语对白测试片源，Cohere 2.0 Q8_0 + 强制对齐 + VAD 0.3/200）：
  - ASR 原始关闭分句 439 条/单字 0；按 JSON 重建后 **642 条、单字 0、≤2 字 7、中位字数 7、中位时长 1.44 s**；碎片词全部恢复为完整句（「前半字/后半词」消失），长 VAD 段按句拆开（最长 22.3 s，>10 s 仅 14 条）。
  - PLaMo 3 Translate 8B Q6_K 全片翻译（16 并发，36.2 s）：**642/642 成功、0 失败、0 单字、0 残留假名**；对应位置译文完整（短应答/完整句正常，无碎片输出）。
  - 旧组合基线：781 条、单字 81、≤2 字 276、残留假名 10。
- **打包/发布**：`app.spec --distpath dist_20270101_release2`（`VoiceTransl.exe` SHA256 `4fcb69cb85055e7e53001094afdfe8db530ae02db3aa8b4c1fbb2245150db3e3`），robocopy 覆盖安装版哈希一致并离屏启动存活验证；上游 PR `feat/1.32-beta` 追加提交 `eebc874488e130e3f4a1931c3590a9d88d6dce19`，PR #64 说明同步 Cohere 分句修复。
- **发行包拆分为两包**：整包 zip 因 llama.cpp b13799 的 `ggml-cuda.dll` 从 512.9 MB 增至 763.6 MB，合计 2,264,088,755 字节超过 GitHub Release 单资产上限 2 GiB（2,147,483,648）→ 上传返回 HTTP 422 `size must be less than 2147483648`。改为把 `_internal/llama/ggml-cuda.dll` 单独放入补充包（两包均为 deflate zip，需解压到同一目录合并）：
  - 主包 `VoiceTransl-v1.32-win-cuda.zip`：1,891,685,781 字节，SHA256 `878114b19ece49f1e89604dcc35a87cb5172a5a1a2485b7776e7c44ff2980b85`，4967 条目（含 VAD，不含 ggml-cuda.dll）；
  - 补充包 `VoiceTransl-v1.32-win-cuda-part2.zip`：372,385,340 字节，SHA256 `a4ad261f7dccacc0de091460c7d074833b2e6f8b06f6783c819bc7032f63c84d`，仅含 `VoiceTransl/_internal/llama/ggml-cuda.dll`。
- 说明：首次构建的 v1.32 资产因随后修复本问题被替换；模型权重未上传。

## 五、自己构建

```bash
# Python 3.11
pip install -r requirements.txt

# 运行时二进制：从官方 release 取 llama.cpp / CrispASR / ffmpeg 放进 llama/ crispasr/ ffmpeg/
#   llama.cpp  b13799  cuda-12.4：https://github.com/ggml-org/llama.cpp/releases
#   CrispASR   v0.8.60 cuda      ：https://github.com/CrispStrobe/CrispASR/releases
#   ffmpeg     9.0.1             ：https://github.com/GyanD/codexffmpeg/releases

python -m PyInstaller --clean --noconfirm translate.spec --distpath .
python -m PyInstaller --clean --noconfirm separate.spec  --distpath .
python -m PyInstaller --clean --noconfirm fw_asr.spec  --distpath .   # faster-whisper worker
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
