# Voice Studio

在 Apple Silicon Mac 上用本地千问 Qwen3-TTS 训练人物音色，再用这些人物制作旁白、多人对白或一批独立音频。浏览器工作台与 `./voice` 命令行共用同一套人物、工程和单句缓存，默认离线运行。

## 打开工作台

已有模型和 Python 环境时，双击 **配音工作台.command**，或在仓库根目录运行以下命令。

```sh
./voice doctor
./voice serve
```

1. **训练一个人物**　进入「人物音色 → 新建人物 → 多段训练」。先点「试用小柚样本」，核对五段样音和台词，点「开始训练」。也可以录制或导入自己的授权录音。需要保留全部素材时，训练前先点「导出训练集」。
2. **听训练效果**　在人物详情输入一句没用过的台词，点「生成训练前后对比」。两版使用相同台词、语气和随机种子。
3. **开始配音**　选用这个人物，粘贴文案，按 ⌘ Enter 生成。需要调整读音、保留原字幕、重新选版或卡时长时，打开播放器旁的「逐句编辑」。
4. **导出成品**　下载 WAV、MP3、字幕或剪辑包。工程保存在本机，可从「生成记录」重新打开。

| 手头的素材 | 建议方式 | 保存的内容 |
| --- | --- | --- |
| 同一人物的 3 至 24 段录音及逐段原文 | 多段训练 | 参考音、专属说话人向量和验证报告 |
| 一段干净录音及原文 | 参考录音 | 参考音与台词，可直接用于新文案 |
| 一段对声音的文字描述 | 文字设计 | VoiceDesign 生成的固定样音与台词 |

训练只更新人物的 2048 维说话人向量。使用时仍需本地 Base 模型和第一段参考录音。模型权重、现有人物和原始素材保持不变。请只使用本人或已获授权的声音。

## 首次安装

在 Apple Silicon Mac 上准备好 uv。在仓库根目录执行，初次安装依赖和下载模型需要联网。

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-mac.txt
.venv/bin/python restore_model.py
./voice doctor --verify
./voice serve
```

仅在需要「文字设计」时再执行 `.venv/bin/python restore_model.py --design`。日常训练和配音无需 Node.js、API Key 或常驻云服务。运行环境、备份迁移和旧版入口详见[安装与工作台指南](USAGE.md)。

## 让 Agent 直接调用

在命令行完成一次「预检 → 训练 → 配音」。下面的 `demo-yuzu` 是新人物 ID，若已存在可换一个。只想配音时，用内置的 `yuzu` 即可。

```sh
./voice schema
./voice train demo-yuzu --name 小柚试练 --dataset audio/yuzu/manifest.json --dry-run
./voice train demo-yuzu --name 小柚试练 --dataset audio/yuzu/manifest.json
./voice render --voice demo-yuzu --text '窗外的风停了，能听见小鸟的歌声吗？' --seed 57
```

```sh
# 多人对白。预检生成的工程可直接交给渲染命令。
./voice plan --dialogue --file examples/dialogue.txt --seed 42 | ./voice render --project -
# 为外部应用批量生成独立文件。输出目录须为新目录。
./voice batch examples/try.json --dry-run
./voice batch examples/try.json --format mp3 --out audio/exports/first-run
```

成功结果从 stdout 读取 JSON，进度与错误走 stderr。工作台的「Agent CLI」按钮可以把当前配音设置转换成命令。

| 继续阅读 | 适合解决的问题 |
| --- | --- |
| [安装与工作台指南](USAGE.md) | 本地启动、录音、调节表演、导出、迁移与排错 |
| [人物训练指南](training/VOICES.md) | 录音和台词怎么准备、如何比较效果和迁移人物 |
| [Agent CLI 参考](VIDEO-CLI.md) · [Python 示例](examples/agent.py) | 标准输入输出、工程格式、批量清单、续做与错误处理 |
| [训练原理与复现](training/README.md) | 人物向量、中文情感参数、指标及实验边界 |
