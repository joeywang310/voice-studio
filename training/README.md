# 本地训练原理与复现

日常操作见[人物训练指南](VOICES.md)。本目录维护两类参数，使用相同的 Qwen3-TTS Base 1.7B 8 位模型和语音编码方式。

| 目标 | 入口 | 可训练参数 | 作用范围 |
| --- | --- | --- | --- |
| 让指定人物学习多段录音的声音特征 | 工作台「多段训练」或 `./voice train` | 每人 2048 个浮点数 | 仅这个人物，保存在其档案内 |
| 调整好奇、惊喜、悄悄话、温柔的表达 | `.venv/bin/python -m training.fit` | 每种情感 40,960 个参数 | 共享中文情感适配器，保存在 `adapters/` |

两条路径都冻结共享基座。日常创建人物无需重训情感适配器。

## 人物音色

### 数据怎样进入模型

1. [录音预处理](../voice_studio/samples.py)检查输入，转换成与档案 WAV 一致的单声道 24 kHz PCM。首段是固定参考，末段保留做验证。用首段和中间段的说话人编码均值初始化，末段不参与初始化或梯度计算。
2. [训练器](speaker.py)调用已安装的 MLX 实现构造与实际推理一致的 ICL 前缀。分别放入零向量和标记向量，确认只有一个说话人位置发生变化。位置数或维度不匹配时停止，避免写入错误参数。
3. [语音编码](codec.py)把目标录音转成 16 层语音编码。给定参考最后一帧的状态预测目标首帧，此后用已知目标帧预测下一帧。损失采用第一码本的平均交叉熵，排除结束符。其他码本参与构造输入。
4. 梯度经过冻结的 talker，只更新说话人输入向量。Adam 学习率为初始向量均方根的 0.015 倍，向量相对初始值的均方根位移上限为初始均方根的 25%。中间样本按固定随机序排列，每轮验证一次，连续三轮没有改善时提前结束。
5. 选择验证损失最低的已训练轮次，保存 `speaker.npy`，形状为 `(1, 2048)`，类型为 float32。档案还包含 `sample.wav` 和记录报告、校验值的 `profile.json`。发布前在临时目录完整写入，最后一次性更名。

[推理入口](../offline.py)读取人物档案，使用共享模型的浅拷贝，在本次请求内将说话人提取结果替换为训练向量。首段参考音的语音编码和转写仍会送入模型。传入 `--reference-only` 可跳过替换。内置人物和旧版参考档案沿用参考合成路径。

### 复现实验

下面的命令使用仓库自带的五段小柚样音，素材由本地 VoiceDesign 生成。临时目录可避免干扰日常人物和工程。退出子 shell 后环境变量自动恢复。

```sh
(
  export VOICE_STUDIO_HOME="$(mktemp -d)"
  echo "$VOICE_STUDIO_HOME"
  ./voice train yuzu-test --name 训练示例 --dataset audio/yuzu/manifest.json --epochs 5
  ./voice info yuzu-test
  ./voice render --voice yuzu-test --text '窗外的风停了，能听见小鸟的歌声吗？' --seed 57 --mood natural --reference-only
  ./voice render --voice yuzu-test --text '窗外的风停了，能听见小鸟的歌声吗？' --seed 57 --mood natural
)
```

2026 年 12 月 22 日在 Apple M5、16 GB 统一内存上实测，五段中一段参考、三段训练、一段验证，共 157 个训练帧和 49 个验证帧。5 轮中选中第 3 轮。

| 验证条件 | 验证交叉熵（nat） |
| --- | ---: |
| 只用第一段提取的说话人向量 | 1.881544 |
| 多段平均向量，尚未训练 | 1.896882 |
| 第 1 轮 | 1.753052 |
| 第 2 轮 | 1.665955 |
| 第 3 轮 | 1.660978 |
| 第 4 轮 | 1.678135 |
| 第 5 轮 | 1.689321 |

指标为固定验证句的第一码本交叉熵，单位为 nat，越低表明该条件下下一帧预测越准。末段参与选轮，不能当成独立测试集。一次合成样本实验无法说明真实录音上的相似度或泛化表现。另选未见台词进行 A/B 试听，检查声线、口音、漏字和停顿。

## 共享中文情感适配器

### 已有参数的来源

2026 年 12 月 21 日在 Apple M5、16 GB 上完成，详细记录和校验值见 [adapters/report.json](../adapters/report.json)。

- [training.design](design.py) 按 [lines.json](lines.json) 的原创台词和描述，使用本地 Qwen3-TTS VoiceDesign 1.7B 4 位生成一条中性参考与 80 条中文表演，共 308.32 秒。原始 WAV 位于 `.cache/emotion/performances/`，需从备份恢复或重新生成。本次情感实验未用真人录音和厂商提供的参考片段训练。
- 每种语气前 16 句训练、后 4 句验证。四组共用中性参考，合计 64 句训练、16 句验证。验证数据用于选择学习率和停止轮次。
- [training.fit](fit.py) 在 `talker.codec_head` 的第一码本输出投影上训练两个低秩矩阵，尺寸 2048 × 8 和 8 × 3072。输出增量限制在 ±2。使用 AdamW，学习率 0.00035，梯度范数上限 1。
- [emotion.tuned](../emotion.py) 校验适配器后按句临时替换输出头，结束后恢复。英语不加载中文适配器，`natural` 或强度 0 也会跳过。

| 语气 | 训练帧 | 验证帧 | 原始损失 | 微调损失 | 选用轮数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 好奇 | 754 | 208 | 2.3115 | 2.1841 | 2 |
| 惊喜 | 636 | 184 | 2.5440 | 2.4103 | 2 |
| 悄悄话 | 874 | 185 | 2.2307 | 2.1555 | 1 |
| 温柔 | 738 | 197 | 1.8962 | 1.8193 | 2 |

上述结果使用强度 1，按 774 个验证帧加权，交叉熵从 2.2418 降到 2.1382。自动配音常用强度 0.75。原实验使用未进入训练、验证的《光的接力》五句台词做过试听对照。若已恢复历史备份，可打开 `audio/comparison/index.html` 查看。

### 重新训练情感

**建议在项目副本中实验。** 下面的 `training.fit` 会更新共享的 `adapters/`，影响全部使用它们的中文人物。设置 `VOICE_STUDIO_HOME` 无法隔离这些共享文件。先备份适配器、素材与缓存。

编辑 `lines.json` 的 `voice`、`anchor` 及四组 `direction`、`lines`，保留每组 20 句。先运行前两步，试听参考和四种语气，再决定是否生成全部素材。

```sh
.venv/bin/python restore_model.py --design
.venv/bin/python -m training.design --limit 5
.venv/bin/python -m training.design
.venv/bin/python -m training.fit
.venv/bin/python -m unittest discover -s test
```

已有完整训练素材时可直接运行 `training.fit`。特征缓存位于 `.cache/emotion/features-v1/`，保存冻结层输出和目标编码。更换基座、转写或编码逻辑时，先归档并移走旧缓存。固定台词、人物、种子和语速，只改情感强度做对照。模型版本和机器差异可能影响结果。

只有需要重建小柚预设时才运行 `.venv/bin/python -m training.presets`。它会覆盖 `audio/yuzu/` 中五个 WAV 和原清单。创建新人物请用 `./voice add` 或 `./voice train`。

[返回首页](../README.md) · [训练与使用人物](VOICES.md) · [CLI 接口](../VIDEO-CLI.md)
