"""Learn one Qwen3-TTS speaker embedding from an authorised single-speaker set.

Only the 2048 input coefficients are variables. Gradients flow through the frozen
quantized talker. Neither the shared emotion adapters nor the base are written.
"""

import time

import numpy as np

from training.codec import teacher_forcing
from voice_studio.paths import MODEL
from voice_studio.samples import describe
from voice_studio.speaker import DIMENSION, FORMAT, check_vector, conditioned


def _pack(model, reference, clip, lang):
    import mlx.core as mx

    def prefix(value):
        proxy = conditioned(model, mx.full((1, DIMENSION), value, dtype=mx.float32))
        return proxy._prepare_icl_generation_inputs(
            clip.text, mx.array(reference.audio), reference.text, lang
        )

    # Discover the speaker slot from the installed MLX prefix builder. It can
    # move with the language and model version. Fail closed on incompatible MLX.
    blank, _, pad, _ = prefix(0)
    marker = prefix(1)[0]
    positions = np.flatnonzero(np.asarray(mx.any(marker != blank, axis=-1)))
    if len(positions) != 1 or blank.shape[-1] != DIMENSION:
        raise ValueError("当前模型的说话人输入格式不兼容，请检查 mlx-audio 版本。")
    x, y = teacher_forcing(model, blank, pad, clip.audio)
    mask = mx.array((np.arange(x.shape[1]) == positions[0])[None, :, None]).astype(
        x.dtype
    )
    mx.eval(x, y, mask)
    return x, mask, y


def fit(model, clips, lang, epochs, notify):
    import mlx.core as mx
    import mlx.optimizers as optim
    from mlx import nn

    start = time.monotonic()
    if not model.speaker_encoder or not model.speech_tokenizer.has_encoder:
        raise ValueError("需要包含说话人编码器和语音编码器的 Qwen3-TTS Base。")
    vectors, packs = [], []
    for i, clip in enumerate(clips):
        notify("encode", i + 1, len(clips))
        # Never use validation audio to initialise the vector or take gradients.
        if i < len(clips) - 1:
            embedding = model.extract_speaker_embedding(mx.array(clip.audio))
            vectors.append(embedding.astype(mx.float32))
        if i:
            packs.append(_pack(model, clips[0], clip, lang))
    train, validation = packs[:-1], packs[-1]
    initial = mx.mean(mx.stack(vectors), axis=0)
    scale = float(mx.sqrt(mx.mean(initial**2)))
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("样本无法提取有效的说话人特征。")

    def loss(vector, x, mask, y):
        inp = x + mask * vector[:, None, :].astype(x.dtype)
        hidden = model.talker.model(inp)[:, -y.shape[1] :, :]
        logits = model.talker.codec_head(hidden).astype(mx.float32)
        return nn.losses.cross_entropy(logits, y, reduction="mean")

    def measure(vector):
        value = float(loss(vector, *validation))
        if not np.isfinite(value):
            raise ValueError("验证损失异常，请检查录音与台词。")
        return round(value, 6)

    notify("validate", 0, epochs)
    baseline = measure(vectors[0])
    history = [measure(initial)]
    value_grad = mx.value_and_grad(loss)
    optimizer = optim.Adam(learning_rate=scale * 0.015)
    current = initial
    best, chosen, best_epoch = float("inf"), None, 0
    rng = np.random.default_rng(731)
    for epoch in range(1, epochs + 1):
        for part, index in enumerate(rng.permutation(len(train)), 1):
            notify("train", epoch, epochs, part=part, parts=len(train))
            value, gradient = value_grad(current, *train[index])
            update = optimizer.apply_gradients(
                {"speaker": gradient}, {"speaker": current}
            )
            # Bound drift from the multi-clip average on very small datasets.
            delta = update["speaker"] - initial
            rms = mx.sqrt(mx.mean(delta**2))
            current = initial + delta * mx.minimum(1.0, scale * 0.25 / (rms + 1e-8))
            mx.eval(current, optimizer.state, value)
            if not np.isfinite(float(value)):
                raise ValueError("训练损失异常，未保存人物。")
        score = measure(current)
        history.append(score)
        notify("validate", epoch, epochs, loss=score)
        if score < best:
            best, chosen, best_epoch = score, current, epoch
        if epoch - best_epoch >= 3:
            break
    vector = check_vector(np.asarray(chosen, dtype=np.float32))
    report = {
        "format": FORMAT,
        "model": MODEL.name,
        "parameters": DIMENSION,
        "clips": describe(clips),
        "trainFrames": sum(p[-1].shape[1] for p in train),
        "validationFrames": validation[-1].shape[1],
        "epochs": len(history) - 1,
        "bestEpoch": best_epoch,
        "before": baseline,
        "after": best,
        "validationLoss": history,
        "seconds": round(time.monotonic() - start, 2),
    }
    return vector, report
