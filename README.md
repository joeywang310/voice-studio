# Voice Studio

[视频旁白与本地 Agent 使用指南](VIDEO-CLI.md) · 支持目标时长、候选试听、按实际录音对齐字幕和自定义人物。运行 `./voice voices` 查看人物，`./voice render --voice yuzu --text '你好，欢迎来到森林。'` 导出旁白和剪辑包。

这是一个本机配音项目，和 Pomelo ABC 可以分别运行。

## 从 GitHub 恢复

仓库包含运行用的甜美桃子和 Dacey 各 18 条参考音频、小柚 5 条样音、沈林人物档案、工作台试听样音及已有的情感微调参数。千问模型权重、虚拟环境、其他个人录音和历史工程不随仓库分发。文档中的历史试听和作品链接仅在恢复相应备份后可用。

在 Apple Silicon Mac 上使用 Python 3.12 和 uv，在仓库根目录执行以下命令。

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-mac.txt
./voice voices
```

## 不加载千问的实验性本地试听

需要 macOS 系统语音 Tingting 和 Samantha。先由系统朗读新台词，再用参考录音的基频中位数和平均频谱做有限的变调、均衡。音高和语速会一起改变，发音、节奏主要来自系统，无法精确复现人物音色。输出文件必须尚不存在。这个独立脚本只用 NumPy、SciPy、SoundFile 和系统 say。

```sh
.venv/bin/python local_match.py peach '清晨的森林里，谁在唱歌呀？' --out audio/demo-cn.wav
.venv/bin/python local_match.py dacey 'Can you hear the birds?' --out audio/demo-en.wav
```

## 恢复完整配音功能

网页配音和 `./voice render` 仍使用本地千问。首次联网下载或从备份恢复 models 目录后即可离线使用。只有按文字描述设计新人物才需要第二条命令。

```sh
.venv/bin/python restore_model.py
.venv/bin/python restore_model.py --design
```

## 配音工作台

双击 **配音工作台.command**，或者在本目录运行 `npm run desk`。页面只监听本机，启动后自动打开。下次启动时端口可能变化。退出时在终端按 Control+C 释放模型。原来的离线配音和视频旁白启动器仍可单独使用。

1. 输入文案，或导入 UTF-8 的 TXT / Markdown 纯文本。默认使用本机 Qwen3-TTS，甜美桃子和 Dacey 是模拟音色，小柚是原创音色。点击「试听音色」听保存在本机的样音。选择「自动识别」后，按标点和关键词为各句选择语气。
2. 调好语速和句间停顿，点击「生成配音」或按 ⌘ Enter。一次最多 6000 字符和 80 句。页面显示进度和耗时，停止后保持文本和参数不变可在当前页续做。页面关闭前请保留未生成的原稿。
3. 波形区始终显示所选录音的标题。首次打开默认载入最近一次录音。拖动波形试听，从「下载音频」选 MP3 或 WAV。本地合成另有 SRT 字幕和剪辑包，保存在 `audio/video`。生成记录的回转箭头可复用文案和首句音色。要精调逐句参数请打开「视频旁白」。
4. 切换为「火山引擎」或「硅基流动」时，在「接口设置」里填对应的语音 API Key。密钥只存在当前页面内存，刷新清除。也可在启动前设置 `VOLC_TTS_API_KEY` 或 `SILICONFLOW_API_KEY`，工作台仅返回是否已设置。云端需要 Node.js 22.13 以上。每次确认生成才会将文案和参数交给所选服务，可能产生费用。一次限 1000 字符，遇到临时错误间隔 10 秒重试，最多重试两次。
5. [火山语音 2.0](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh) 可选甜美桃子、Dacey，复用命令行的本地缓存。[硅基流动 CosyVoice2](https://docs.siliconflow.cn/docs/userguide/capabilities/text-to-speech) 可选 Claire、Diana、Bella、Alex，使用服务端预设音色。云端结果保存在 `audio/cloud`，含原始 MP3、从 MP3 解码的 WAV 和文本参数，不含密钥。备份和共享作品前请留意文案隐私。

使用 `NODE_PATH=../pomelo-abc/node_modules npm run test:desk` 可在临时目录运行浏览器测试，使用真实本地模型和模拟云端响应。

## 视频旁白

双击 **视频旁白.command**。第一次打开可以在左侧的「最近导出」选《光的接力 · 情感版》，点击每句左侧的播放按钮单独听。

1. 点「新建」，选声音、粘贴文案。用换行指定分句，长句会按标点拆分。一次最多 6000 字符和 80 句。
2. 每句可选已保存的人物，也可选普通话的甜美桃子模拟、小柚原创女声或美式英语 Dacey 模拟。工具根据问号、感叹号和关键词建议语气，允许手动覆盖。中文有四组微调，英语沿用原始参考语气。选择「自然」会关闭微调。对音色统一要求高时，可连续使用同一种语气。
3. 点「配音并导出」。生成时可以在当前句完成后暂停。若只有一句不满意，就改这一句或点「重录」换一次随机种子。每句语速范围是 0.8 至 1.2 倍，停顿范围是 0 至 3000 毫秒。这两项只影响混音，重新导出会复用已有声轨。
4. 下载「剪辑包」并解压。在剪映或 Premiere 中导入 voice.wav、captions.srt，把两者放在同一时间点。lines.srt 按整句标记实际时间，精准模式下 captions.srt 按独立录音时间对齐，关闭后在长句内根据停顿和字数估算切点。台词卡点很严格时请做人工校对。
5. 「保存草稿」下载 JSON。日后可导入草稿或 project.json。恢复原样试听时要保留本机 audio/video/takes，否则缺少的句子需要重新生成。每次导出会保留旧版本。关闭网页前请保存未导出的修改。

wav 是从 24 kHz 合成源转换出的 48 kHz、24 位单声道文件，方便放入视频工程。升采样不会补出高频细节。MP3 用于快速试听。作品、逐句缓存和字幕都在 audio/video 下，服务只绑定到本机。用完可在启动窗口按 Control+C 退出，释放模型占用的内存。

- [离线对照试听](audio/comparison/index.html) 内嵌五条音轨，可单独复制这个 HTML。切到「微调对照」查看只改变微调开关的同条件 A/B。
- [微调记录与复现](training/README.md) 记录训练素材来源、参数、验证方法与局限。
- 配音功能本机运行。打开项目需要保留 .venv、models、audio 与 adapters。公开发布或对外提供服务前，应核对相关音色、素材和平台授权范围。火山服务的相关限制见[生成式模型服务专用条款第 3.9 条](https://docs.volcengine.com/docs/doubao-voice/generative-model-service-specific-terms?lang=zh)。

## 用文字设计一种新声音

`tts_example.py` 是独立的命令行与 Python 调用示例，使用本机 MLX。文字描述走 VoiceDesign，选定样音后复用声音走 Base。两个步骤各加载一个模型，单句配音页和视频旁白页继续使用已保存的音色。参考 [Qwen3-TTS 官方用法](https://github.com/QwenLM/Qwen3-TTS#voice-design-then-clone)。

在 Voice Studio 目录执行以下命令。逗号和句号会影响节奏。更换声音描述时音色也可能变化。若要稳定同一位旁白，建议选一个样音，后续每句都引用它。

```sh
.venv/bin/python tts_example.py '快看，山那边的第一颗星星，已经亮起来了！' --instruct '年轻女声，普通话，清甜柔和，像在床边讲睡前故事。轻声慢读，句末温柔收住。' --out audio/offline/我的旁白.wav
.venv/bin/python tts_example.py '再过一会儿，整片天空都会变成闪闪发光的海洋。' --reference audio/offline/我的旁白.wav
```

每次都会保存 WAV 和同名 JSON，后者包含原文和校验信息。自备录音可加 `--ref-text '这段录音中说的原话'`。使用 `--lang english` 选择英语，`--seed 87` 可尝试另一种读法。已存在的成品不会被覆盖，更换 `--out` 可另存。示例的声音描述和参考录音不能在一次模型请求中混用。

也可以在本机的项目 Python 环境中直接调用。

```python
from tts_example import speak
sample = speak('清晨，第一缕阳光穿过树梢。', instruct='温暖的成年男声，普通话，纪录片旁白，沉稳舒缓。')
second = speak('一只小鸟，悄悄地落在枝头。', reference=sample)
```

[轻柔样音](audio/offline/星空-轻柔.wav) · [惊喜样音](audio/offline/星空-惊喜.wav) · [轻柔版续句](audio/offline/星空-续句.wav)

## 在 Mac 上为新台词配音

双击 `离线配音.command`。在浏览器里选中文或英文、参考语气，输入一句话，点「生成配音」。文件会留在 `audio/offline/`，也可以在页面中播放或另存。第一次合成要等模型加载。关闭页面后，在启动窗口按 Control+C 退出并释放内存。

只监听 127.0.0.1，页面不调用云服务。使用 [Qwen3-TTS Base](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit) 在这台 Mac 上结合参考片段和对应文本推理。甜美桃子与 Dacey 各有 18 条参考片段。中文可额外开启本地情感微调，默认关闭。训练只用本机原创语音，不包含豆包模型权重。发音、节奏和情绪与原声会有差异，尤其是单个字母、人名、数字与英文缩写。短句先试听，必要时换参考语气再生成。

### 命令行

在本项目目录执行。用 `--out` 指定文件时，同名文件会被替换。

```sh
.venv/bin/python offline.py peach '小柚子，我们一起数星星吧！' --style warm --out audio/offline/stars.wav
.venv/bin/python offline.py yuzu '你猜，这封信是写给谁的呢？' --style curious --mood wonder --strength 0.75 --out audio/offline/letter.wav
.venv/bin/python offline.py dacey 'Can you count the stars?' --style curious --out audio/offline/count.wav
```

其他项目可直接用绝对路径调用上述 Python 和脚本。批量使用时用 `from offline import load, render`，先运行一次 `model = load()`，再对每句调用 `render(model, text, voice, style, output_path)`。output_path 使用 pathlib.Path，文件格式为 WAV。默认语气为 warm，更多选项见 `studio.py` 中的 STYLES。

## 现有的官方合成录音

用浏览器打开下列文件，可以搜索台词和下载音频。素材在相应目录的 peach、dacey 子目录，manifest.json 包含原文、音色、合成参数和文件校验值。复制整个导出目录可在其他设备离线使用。

| 文件 | 用途 |
| --- | --- |
| audio/try/index.html | 5 条快速试听 |
| audio/pomelo/index.html | Pomelo ABC 课程录音，265 条中文、599 条英文 |
| audio/library/index.html | 426 条故事、问答、鼓励、找图、日常提示等配音 |
| audio/references/index.html | 从素材库选出的 36 条本地模型参考片段 |
| audio/local/index.html | 单独的 macOS 系统语音示例 |

同一份台词可出现在多个目录。参考音频和脚本要同时保留。如需发布、商用或对外提供音色，请先核对有关音色、录音及模型的授权范围。不要把本地模拟配音说成官方原声。

## 为其他项目导出原版音色

使用 Node.js 22.13 或以上版本。运行时不需要安装 npm 依赖。在 examples 下建一个 UTF-8 JSON 文件，参考以下格式。id 仅用英文字母、数字、下划线、短横线，同一音色内不能重复。可选的 rate 为整数，默认中文 0，英语 -10。

```json
[
  {"id":"start","voice":"peach","text":"一起出发吧！"},
  {"id":"start","voice":"dacey","text":"Let's go!"}
]
```

先用 `plan` 查看剩余字符数。已生成的内容可完全离线导出。以下命令只读本地缓存。

```sh
node cli.mjs plan examples/try.json
node cli.mjs export examples/try.json audio/try
```

第一次用官方音色生成新文本需要联网。以下示例用于 macOS zsh，假定已保存 examples/new.json。最后一个参数是本轮预计最多合成的字符数，默认 0。输入 API Key 时终端不回显。核对[试用余额和计费说明](https://docs.volcengine.com/docs/doubao-voice/billing-overview?lang=zh)后再执行。

```sh
node cli.mjs plan examples/new.json
read -rs 'VOLC_TTS_API_KEY?火山引擎语音 API Key: '
export VOLC_TTS_API_KEY
node cli.mjs generate examples/new.json audio/new 500
unset VOLC_TTS_API_KEY
```

仅使用 [TTS 2.0 合成接口](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh) 发送待生成文本与参数。音色配置位于 voices.json。临时网络错误、限流或服务端故障每隔 10 秒重试，最多重试 2 次。遇到权限不足和已知配额不足错误立即停止。每条成功后都写入 .cache，两次执行之间会按音色、参数和台词去重。失败后可重新运行，已缓存的有效音频不会重复生成。用量估算无法感知账号的余额、其他项目的消耗或断连时服务端已处理的请求，最终用量以控制台为准。

火山 2.0 可用 `direction` 逐句指定朗读语气，如「放低声音，轻轻地问」。指令随音色、语速和台词一起进入缓存键，使用接口的 `additions.context_texts`。见 [5 句对照文案](examples/nexus-cloud.json) 和[官方接口文档](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh)。本机视频旁白页独立运行。命令行的 generate 和配音工作台里确认后的火山合成可提交缺失的云端录音。

也可以使用 Mac 内置婷婷和 Samantha 生成 WAV 草稿，运行 `node cli.mjs generate examples/local.json audio/local`。这两种音色不调用火山引擎。

## 本地备份与恢复

- 本机的 Python 3.12 虚拟环境是 .venv，已安装依赖。模型目录 models/Qwen3-TTS-12Hz-1.7B-Base-8bit 约 3.1 GB，模型修订号 e7dd0585652209fa0d7783659aad4e8a324de11c。macOS 26.0 的 M5 会在此 Python 进程内使用兼容的 Metal 运算内核。
- 备份项目时要包含 audio、.cache 和 models，Git 只包含上述运行用音频，不包含后续创建的人物和工程。迁移到另一台 Apple Silicon Mac 时，复制这些文件后用 `uv venv --python 3.12 .venv` 和 `uv pip install --python .venv/bin/python -r requirements-mac.txt` 重建虚拟环境。
- 模型被删除时，可在项目根目录运行 `.venv/bin/python restore_model.py` 重新下载、核对权重。官方语音接口的密钥不参与本地模型运行或恢复。
- `npm test` 和 `npm run test:studio` 测试缓存、重试、分句、适配参数与字幕。可选 `npm run test:editor` 使用 Playwright 和 Chrome 在临时目录运行真实离线配音，测试暂停、单句重录、导入、撤销和下载。本机可用 `NODE_PATH=../pomelo-abc/node_modules npm run test:editor`。

运行 `python3 backup.py` 可生成代码和音频的便携备份。压缩包包含合成录音、视频成品、参考片段、微调参数、原创训练素材和云端缓存，不包含大模型及 Python 虚拟环境。若要在无网络的机器上恢复，另行保存 models 和支持目标环境的安装依赖。
