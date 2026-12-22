# 视频旁白与本地 Agent 使用指南

## 第一次使用

双击「视频旁白.command」，点「新建」，选人物、粘贴文案。每行可以指定一个停顿位置。先用一小段听音色，确认后再录全片。已经打开旧版的窗口需要退出并重新启动。普通「配音工作台」的本机模式也能选已保存的人物，时长、选版和精准字幕在「视频旁白」中操作。

1. 勾选「精准字幕」会先把长句拆成短字幕，再逐条录制。短字幕和逐句字幕都用每条实际混音的起止时间，精度到毫秒。可在生成前改字、调整断句，检查数字和专有名词。拆分可能改变语气，喜欢连贯朗读时在新建窗口取消勾选。取消后已拆开的台词不会自动合并。
2. 点「生成三版」给某一句新增三个候选。点 A、B、C 等按钮即选用并试听。已有版本仍在最近六版内时会保留原选择。修改台词、人物、情绪或微调强度会清空该句的候选列表。调整语速、停顿、目标秒数只重新混音。
3. 选好录音后点「存为人物」，输入名字和唯一 ID，将当前选中的原始单句保存为固定参考。新建或逐句选择这个人物即可复用。先核对读音和台词，避免把错误读音作为参考。已有录音不会因保存人物而改变。
4. 「目标时长」留空按自然节奏导出，填 60 得到一分钟 WAV。点击「配音并导出」，再听完整成品。单句试听使用原始版本和手动语速，时长适配后的效果听成品。
5. 下载剪辑包，解压后将 voice.wav 与 captions.srt 放在剪辑软件的同一起点。保留 project.json 以便改稿。未导出前可点「保存草稿」。

## Agent 快速开始

在本机使用项目自带的 Python 环境和 MLX 模型。无需启动网页、配置密钥或调用云端。从任意目录执行，输入文件相对于调用方当前目录。首次加载模型需要时间，长稿按段处理，建议串行运行以减少内存占用。

```sh
VOICE="$HOME/myProject/voice-studio/voice"  # 按实际安装目录调整
"$VOICE" voices
"$VOICE" render --voice shenlin --text '清晨，山谷慢慢醒来。' \
  --title '林间晨光' --seed 82 --variants 3 --target 3.5 > result.json
```

本机已创建示例人物 shenlin（沈林），由文字描述生成。若迁移到另一台机器，先用 voices 确认 ID 存在。内置 yuzu 为小柚中文，peach 为甜美桃子模拟，dacey 为英语模拟。普通文案默认 yuzu。

成功退出码 0，标准输出为一个 JSON 对象。模型加载和进度写入标准错误，请分开捕获。render 输出包含以下字段。

| 字段 | 含义 |
| --- | --- |
| id、duration | 新导出 ID 和 WAV 实际秒数 |
| previews | 按最终字幕顺序排列，每项含 selected（从 1 开始）、files（各版原始 WAV 绝对路径） |
| files | 文件名到绝对路径的映射，含 voice.wav、voice.mp3、captions.srt、lines.srt、project.json、video.zip |

用 Python 从 Agent 选择第一句的第二版，沿用其他行的选择。缓存齐全时不会重新调用模型。

```python
import json
import subprocess
from pathlib import Path

voice = str(Path.home() / "myProject/voice-studio/voice")
previous = json.loads(Path("result.json").read_text())
command = [voice, "render", "--project", previous["files"]["project.json"],
           "--pick", "1:2", "--no-target"]
job = subprocess.run(command, text=True, capture_output=True)
if job.returncode:
    raise RuntimeError(job.stderr.strip().splitlines()[-1])
files = json.loads(job.stdout)["files"]
print(files["voice.wav"], files["captions.srt"])
```

## 角色对白与参数

```sh
"$VOICE" render --project - <<'JSON'
{
  "title": "林间对话",
  "precise": true,
  "lines": [
    {"voice": "yuzu", "text": "你听见了吗？", "mood": "wonder", "strength": 0.75, "pause": 450},
    {"voice": "shenlin", "text": "是风吹过了树林。", "tempo": 0.95, "pause": 200}
  ]
}
JSON
```

- --text、--file、--project 三选一。--file 接受 UTF-8 文案。--file - 和 --project - 从标准输入读取。普通文案最多 6000 字符，工程每行最多 240 字符，拆分后最多 80 条。
- --voice 指定人物 ID。传入工程时省略它可保留逐句人物，显式传入会覆盖全片。--title 设置标题，最多 72 字符。
- --variants 1 至 6，默认 1，复用工程时会保留已有版本并补足到指定数量。--pick 1:2 --pick 3:1 可指定多条，句号和版本号均从 1 开始。--seed 0 至 2147483647 可固定起始种子，传入时重建版本序列。复用导出的版本请只传 --project 和 --pick。
- --precise 与 --no-precise 控制分条录制。新文案默认开启，工程沿用 precise，缺省为开启。关闭后 captions.srt 仍按停顿和字数估算句内时间。精准模式对齐录音片段，包含短的首尾保护区，不做逐字识别、口型同步或外部视频对齐。
- --target 指定 0.5 至 1800 秒，四舍五入到毫秒。工程也可写 target 数字，--no-target 解除限制。最终以 48 kHz WAV 为准。工具在 0.8 至 1.2 倍内调速并重分配停顿，包含片头 120 ms 和片尾 100 ms。超过能力时会报错，避免截断或平均每条增加超过 1.5 秒的空白。project.json 中 actualTempo、actualPauseMs、startMs、endMs 记录成品，tempo 和 pause 保留编辑值。
- JSON 台词需含 voice 和 text。mood 可用 natural、wonder、spark、hush、tender，strength 为 0 至 2，默认 0。自定义人物固定使用同一段样音，中文可加情感微调，英文关闭微调。tempo 默认为 1，pause 单位毫秒，默认 300，范围 0 至 3000。
- 运行错误返回 1，标准错误最后一行为含 error 的 JSON。若混音参数不合适且已生成录音，还会返回 draft 路径，可用 --project 该路径重试并修改 --target。命令格式错误返回 2，查看 ./voice render --help。

## 新建人物

以下两种方法任选其一，使用不同 ID。样音需为本人或有权使用的录音，长度 0.5 至 30 秒，建议用干净的单人 WAV。--text 必须与录音原文一致。--design 会加载本机 VoiceDesign 模型，--text 是它要朗读的样句。

```sh
"$VOICE" add narrator --name 旁白 --reference ./sample.wav --text '今天我们沿着小溪，走进山谷。'
"$VOICE" add star --name 晚星 --lang chinese \
  --design '普通话成年女声，温暖轻柔，像在讲睡前故事。' \
  --text '月亮爬上树梢，小小的村庄渐渐安静下来。'
"$VOICE" render --voice star --file script.txt
```

--lang 可选 chinese（默认）或 english。人物 ID 用小写英文字母开头，最长 40 位，其余可含小写字母、数字、下划线和短横线。已用 ID 不覆盖。创建后刷新网页。每次 add 返回 sample 的绝对路径，先试听再用于正式视频。

## 保存与迁移

人物档案在 audio/characters/人物ID，单句缓存位于 audio/video/takes，每次成功导出都创建新的 audio/video/工程ID。剪辑包包含最终混音、字幕和工程 JSON，未打包所有候选原音、模型或人物档案。换机编辑请同时备份这些目录。完整备份包含人物录音和台词，请注意隐私。相同模型和种子在不同机器上也可能有差异。

测试命令为 npm run test:studio、npm test、NODE_PATH=../pomelo-abc/node_modules npm run test:editor 和 NODE_PATH=../pomelo-abc/node_modules npm run test:desk。后两项需要 Chrome 和本地模型。
