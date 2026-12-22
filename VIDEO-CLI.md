# Voice Studio · Agent CLI

入口为仓库根目录的 `./voice`。也可在其他目录使用这个脚本的绝对路径。路径相对于调用者的当前目录，训练清单内的录音路径相对于清单目录。命令行本地生成不需要浏览器或网络。

## 接入约定

```sh
./voice --version
./voice schema
./voice doctor
./voice voices
./voice render --help
```

| 命令 | 返回值或用途 |
| --- | --- |
| `schema` | 版本、子命令、参数、互斥组、输入示例、限制和退出码 |
| `doctor [--verify]` | 检查环境、工作目录、模型、资源和 FFmpeg，`--verify` 额外读取权重及资源做 SHA-256 校验 |
| `voices`、`info ID` | 可用 ID、名称、语言、建档方式、异常档案、单个人物的参考文件和训练指标 |
| `add`、`train` | 参考建档、文字设计、多段录音训练 |
| `dataset MANIFEST --out FILE.zip` | 将有序台词和全部录音打包成可重训的本地训练集，无需加载模型 |
| `pack`、`unpack` | 导出或导入人物 ZIP |
| `plan`、`render` | 预检分句与候选、合成和导出完整工程 |
| `batch` | 按清单导出多条有独立文件名的音频 |
| `history [--limit 20]` | 最近导出的本地工程，按时间倒序返回 `total`、`projects`，含 `project`、`wav` 绝对路径和 `saved` 毫秒时间戳 |
| `serve --no-browser [--port 8765]` | 启动本机 UI，首行 JSON 提供 `url` 和 `cloud`，进程持续运行，默认随机端口 |

- 正常结束时退出码为 0，标准输出是单个 UTF-8 JSON 对象。`--help` 和 `--version` 为人读文本。诊断命令执行成功仍要检查 `ready`，可选的文字设计另看 `models.design.ready`。
- stderr 可能含模型日志和进度 JSON，如 `{"stage":"render","current":1,"total":3}`。进度仅供展示，勿将 stderr 合并进 stdout。
- 退出码 1 表示业务或运行失败，2 表示参数用法错误，130 表示手动中断。失败时读取 stderr **最后一行** JSON 的 `code`、`error` 和可选的 `draft`。例如 `busy` 表示另一个任务正在使用本地引擎，等它结束后再试。
- `--file -` 读取 UTF-8 纯文本。`--project -`、`--dataset -` 和 `batch -` 读取标准输入中的 JSON。建议用子进程参数数组传递参数，长文和用户输入放到标准输入。
- 可通过 `VOICE_STUDIO_HOME` 指定独立数据目录。工作台与命令行使用相同值时共享人物和缓存。模型、内置样本和情感参数仍从仓库加载。

## 从文案到成品

```sh
./voice render --voice yuzu --text '沿着小路往前走，就能看见大海。' --seed 42
./voice plan --dialogue --file examples/dialogue.txt --seed 42 --variants 2 \
  | ./voice render --project - --pick 1:2 --out audio/exports/dialogue.wav
./voice history --limit 3
```

只需要预检时执行第一阶段的 `plan`。它不加载 TTS，不创建成品。返回的 `lines` 保留每句种子和候选列表。把这份 JSON 原样存好，就能稍后复用相同的计划。在非交互脚本里请检查每个子进程的退出码，或使用支持 `pipefail` 的 shell。

**输入三选一**

| 参数 | 用法 |
| --- | --- |
| `--text '…'` | 简短文案。默认使用 `yuzu` |
| `--file PATH` | UTF-8 文案，按换行和标点分句 |
| `--project PATH` | 工程 JSON、`plan` 的完整结果、导出的 `project.json` 或失败时保存的草稿 |

`--dialogue` 仅配合文本输入使用。每个非空行写「人物 ID + 全角或半角冒号 + 台词」，如 [dialogue.txt](examples/dialogue.txt)。`--voice ID` 用于指定单一人物，在工程输入中会覆盖全片的人物分配。两者互斥。

### 工程格式

下例可直接送入 `./voice render --project -`。完整文件见 [dialogue.json](examples/dialogue.json)。`lines` 中每句至少包含 `voice` 和 `text`。

```json
{
  "title": "山谷的回声",
  "precise": true,
  "lines": [
    {"voice":"yuzu","text":"你听见了吗？","mood":"wonder","strength":0.75,"seed":42,"pause":450},
    {"voice":"peach","text":"是 2026 年的第一场风。","spokenText":"是二零二六年的第一场风。","tempo":0.95,"seed":43,"pause":200}
  ]
}
```

| 控制项 | 行为 |
| --- | --- |
| `--title` | 工程标题，1 至 72 字。全稿最多 6000 字符，每句最多 240 字符，拆分后最多 80 条 |
| `--mood`、`--strength` | `auto` 按文本建议，或用 `natural`、`wonder`、`spark`、`hush`、`tender`。工程的 `mood` 写具体值。强度 0 至 2，仅中文非自然语气生效 |
| `--tempo`、`--pause` | 语速 0.8 至 1.2，句后停顿 0 至 3000 毫秒。仅影响后期混音 |
| `--reference-only`、`--no-reference-only` | 训练人物可只用参考音，或重新启用训练向量。逐句字段为 `referenceOnly` 布尔值 |
| `--seed` | 0 至 2147483647。指定时从首句起逐句加一，到上限后从 0 开始，重建版本序列 |
| `--variants` | 每句 1 至 6 版，默认为 1。已有候选会保留，不足时按需新增 |
| `--pick 1:2 --pick 3:1` | 选第 1 句第 2 版、第 3 句第 1 版。两个序号均从 1 起，以最终分句为准 |
| `--precise`、`--no-precise` | 按短字幕独立录制或在整句录音内估算切点。CLI 新文案默认开启，工程优先沿用 `precise`。关闭不会合并已经拆开的行 |
| `--target`、`--no-target` | 目标秒数 0.5 至 1800，或解除约束。按毫秒对齐 WAV，允许有限调速和分配停顿，无法满足时会报错 |
| `--out FILE` | `render` 额外复制一份 .wav、.mp3 或 .zip，不覆盖已有文件。原工程始终保留 |

**指定读音**　可在行内填写单行 `spokenText`，模型朗读它，字幕仍用 `text`。适合数字、人名和缩写。两份文案都受单句 240 字和全稿 6000 字限制。手动指定读音的句子在精准字幕模式下保持为一条，长句请自行拆成多组。保留相同的实际朗读内容和合成设置时，修改字幕可以复用已录音频。

普通文案会自动推荐每句的语气、速度和停顿，种子默认随机。直接写工程时省略的行字段取 `natural`、强度 0、语速 1、停顿 300 毫秒和种子 42。显式提供 `--mood` 会把适用的中文强度设为 0.75，可用 `--strength` 覆盖。

### 读取结果与重新选版

`plan` 和 `render` 都返回执行前统计 `stats`。其中 `takes` 为各句候选总数，`unique` 为去重后的录音数，`cached` 已命中，`pending` 仍需生成。完成后如需查看最新命中情况，用成品的 `project.json` 再运行一次 `plan`。

| `render` 输出字段 | 含义 |
| --- | --- |
| `id`、`duration` | 成品 ID 和 WAV 秒数。工作台的 `/video#<id>` 可以打开它 |
| `lufs`、`truePeakDb` | 成品综合响度和真峰值 |
| `previews` | 每句的 `selected` 从 1 开始，`files` 是各候选的 24 kHz 原始 WAV 绝对路径 |
| `files` | `voice.wav`、`voice.mp3`、`captions.srt`、`lines.srt`、`project.json`、`video.zip` 到绝对路径的映射 |
| `output` | 指定 `--out` 时额外保存的绝对路径 |

再次选版时，传 `files["project.json"]` 指向的文件，省略 `--seed`。完整 `render` 回执不含台词，不能当作工程。下面的脚本跑通预检、选版和导出。

```sh
.venv/bin/python examples/agent.py
```

[示例源码](examples/agent.py) 通过 Python 标准库调用 CLI。需要重新混音时可复用其中的 `voice` 函数。

```python
from examples.agent import voice

latest = voice("history", "--limit", "1")["projects"][0]
result = voice("render", "--project", latest["project"], "--no-target", "--tempo", "1.05")
print(result["files"]["voice.wav"])
```

更改台词、人物、样音、训练向量、语气、强度或种子可能需要重新合成。语速、停顿、选用已有候选和目标秒数可复用原音。导出工程内的 `actualTempo`、`actualPauseMs`、`startMs`、`endMs` 对应最终时间轴。

**中断恢复**　若渲染失败或按 Control+C，检查错误 JSON 是否有非空 `draft`。用 `./voice render --project "$DRAFT"` 重试，其中 `DRAFT` 取该路径。草稿包含尚未录制的句子和全部种子。目标时长不可满足时，草稿会解除该约束，也可重试时传入新的 `--target`。磁盘不足、强制杀进程等情况可能没有草稿，因此长任务建议先保存 `plan` 结果。

## 批量生成独立音频

```sh
./voice batch examples/try.json --dry-run
./voice batch examples/try.json --format wav --out audio/exports/lessons
```

```json
[
  {"id":"start","voice":"yuzu","text":"现在出发！","mood":"spark","strength":0.6},
  {"id":"start","voice":"dacey","text":"Let's go!","tempo":0.95}
]
```

每批 1 至 5000 条，每条为一个独立单句。必填 `id`、`voice`、`text`，可选 `spokenText`、`seed`、`tempo`、`pause`、`mood`、`strength`、`referenceOnly`。默认使用自然语气、种子 42、语速 1 和零附加停顿。ID 使用 1 至 96 位英文字母、数字、下划线或短横线，同一人物下不区分大小写查重。

`--dry-run` 返回预期文件名和去重统计。正式执行需要全新的 `--out` 目录，格式为 `wav` 或 `mp3`。全部完成后才发布目录。上例的结果包括 `yuzu/start.wav`、`dacey/start.wav` 和含相对路径、秒数、SHA-256 的 `manifest.json`。回执给出 `directory` 和 `manifest`。中断后可对原清单重跑，已完成的原音仍在缓存里。批量结果独立保存，不写入工程历史。

## 人物管理

`train --dataset` 接受 JSON 清单或工作台导出的训练集 ZIP。打包后的训练集只包含归一到 24 kHz 单声道的 WAV 和台词清单。运行 `pack` 导出的是已建档的人物，训练人物包含参考音、档案和向量，两种 ZIP 用途不同。

```sh
./voice dataset audio/yuzu/manifest.json --out audio/exports/yuzu-set.zip
./voice train demo-yuzu --name 小柚试练 --dataset audio/exports/yuzu-set.zip --dry-run
./voice train demo-yuzu --name 小柚试练 --dataset audio/yuzu/manifest.json --epochs 5
./voice info demo-yuzu
./voice pack demo-yuzu --out audio/exports/demo-yuzu.zip
./voice unpack audio/exports/demo-yuzu.zip --id demo-copy --name 小柚副本
```

`add --reference` 接受单段授权录音，`add --design` 按文字描述设计人物。多段训练清单、录音顺序、A/B 试听和指标解释见[人物训练指南](training/VOICES.md)。安装、界面和备份详见[工作台指南](USAGE.md)。
