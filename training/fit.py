"""LoRA for the talker's first codec projection, trained on local VoiceDesign speech.

Run as python -m training.fit.  Cache frozen teacher-forced activations on disk
and optimize only two low-rank matrices per style. No provider audio is read.
"""

# Load device-specific Metal settings before importing MLX.
# isort: off
from training.design import examples, path_of, STYLES, ROOT, DATA
import json
import hashlib
import time
import os
import numpy as np
import soundfile as sf
import mlx.core as mx
from mlx import nn
import mlx.optimizers as optim
from offline import load, MODEL
# isort: on

OUT = ROOT / "adapters"
CACHE = DATA.parent / "features-v1"
RANK = 8


def encode(model, path, text, audio, reference):
    """Same ICL prefix as inference. Each output predicts the *following* frame."""
    samples, rate = sf.read(path, dtype="float32")
    if rate != 24000 or samples.ndim != 1 or not np.all(np.isfinite(samples)):
        raise ValueError(path)
    prefix, _, pad, _ = model._prepare_icl_generation_inputs(
        text, audio, reference, "chinese"
    )
    codes = model.speech_tokenizer.encode(mx.array(samples)[None, None, :]).astype(
        mx.int32
    )
    codec = model.talker.get_input_embeddings()(codes[:, 0, :])
    for i, embedding in enumerate(model.talker.code_predictor.codec_embedding):
        codec = codec + embedding(codes[:, i + 1, :])
    # The final reference state predicts target[0]. Exclude the EOS target to
    # avoid pushing the stop probability towards the training phrase lengths.
    inp = mx.concatenate([prefix, (codec + pad)[:, :-1, :]], axis=1)
    x = model.talker.model(inp)[:, prefix.shape[1] - 1 :, :]
    y = codes[:, 0, :]
    assert x.shape[1] == y.shape[1]
    mx.eval(x, y)
    return np.asarray(x[0].astype(mx.float32)), np.asarray(y[0])


def features(model):
    CACHE.mkdir(exist_ok=True)
    ex = list(examples())
    ref = path_of(ex[0])
    audio = mx.array(sf.read(ref, dtype="float32")[0])
    packs = []
    for e in ex[1:]:
        path = path_of(e)
        if not path.exists():
            raise FileNotFoundError(path)
        sha = hashlib.sha256(ref.read_bytes() + path.read_bytes()).hexdigest()
        target = CACHE / (e["id"] + "-" + sha[:16] + ".npz")
        if not target.exists():
            x, y = encode(model, path, e["text"], audio, ex[0]["text"])
            if not np.isfinite(x).all():
                raise ValueError("Nonfinite features")
            tmp = target.with_suffix(".tmp")
            with tmp.open("wb") as f:
                np.savez(f, x=x, y=y)
            os.replace(tmp, target)
            print("encoded", e["id"], len(y), flush=True)
            mx.clear_cache()
        packs.append((e, target, sha))
    return packs


def batches(packs, style, split):
    rows = []
    for e, p, _ in packs:
        if e["style"] == style and e["set"] == split:
            with np.load(p, allow_pickle=False) as z:
                rows.append((z["x"], z["y"]))
    if not rows:
        raise ValueError("empty split")
    return [mx.array(np.concatenate(items)) for items in zip(*rows)]


def fit(head, style, packs):
    start = time.monotonic()
    seed = 731 + STYLES.index(style)
    mx.random.seed(seed)
    rng = np.random.default_rng(seed)
    x, y = batches(packs, style, "train")
    xv, yv = batches(packs, style, "valid")
    # Keep high-precision residuals. The underlying quantized projection is read-only.
    logits = head(x.astype(mx.bfloat16)).astype(mx.float32)
    val = head(xv.astype(mx.bfloat16)).astype(mx.float32)
    mx.eval(val, logits)
    inp, out = x.shape[1], logits.shape[1]
    print("fit", style, x.shape, xv.shape, inp, out, flush=True)
    params = {
        "down": mx.random.normal((inp, RANK)) / inp**0.5,
        "up": mx.zeros((RANK, out)),
    }
    optimizer = optim.AdamW(learning_rate=0.00035, weight_decay=0.05)

    def loss(params, x, base, y):
        delta = (x @ params["down"]) @ params["up"]
        return nn.losses.cross_entropy(
            base + mx.clip(delta, -2.0, 2.0), y, reduction="mean"
        ) + 0.012 * mx.mean(delta**2)

    value_grad = mx.value_and_grad(loss)

    def metric(p, scale):
        delta = (xv @ p["down"]) @ p["up"]
        z = val + mx.clip(scale * delta, -2.0, 2.0)
        return float(nn.losses.cross_entropy(z, yv, reduction="mean").item())

    baseline = metric(params, 0.0)
    history = [baseline]
    best, epoch, chosen = float("inf"), 0, None
    for n in range(1, 41):
        order = rng.permutation(len(y))
        for ids in np.array_split(order, max(1, len(y) // 96)):
            idx = mx.array(ids.astype(np.int32))
            value, grad = value_grad(params, x[idx], logits[idx], y[idx])
            grad, _norm = optim.clip_grad_norm(grad, 1.0)
            params = optimizer.apply_gradients(grad, params)
            mx.eval(params, optimizer.state, value)
            if not np.isfinite(value.item()):
                raise FloatingPointError("loss")
        current = metric(params, 1.0)
        history.append(current)
        if current < best:
            best, epoch, chosen = current, n, dict(params)
        if n - epoch >= 7:
            break
    filename = OUT / (style + ".npz")
    tmp = filename.with_suffix(".tmp")
    with tmp.open("wb") as f:
        np.savez(f, **{k: np.asarray(v, dtype=np.float32) for k, v in chosen.items()})
    tmp.replace(filename)
    summary = {
        "before": baseline,
        "after": best,
        "epoch": epoch,
        "trainFrames": len(y),
        "validFrames": len(yv),
        "parameters": (inp + out) * RANK,
        "history": history,
        "seconds": round(time.monotonic() - start, 2),
        "sha256": hashlib.sha256(filename.read_bytes()).hexdigest(),
        "scales": {
            str(k): metric(chosen, k) for k in [0.25, 0.5, 0.75, 1.0, 1.25, 1.5]
        },
    }
    print(style, baseline, best, epoch, flush=True)
    return summary


def main():
    start = time.monotonic()
    mx.set_cache_limit(200 * 1024**2)
    OUT.mkdir(exist_ok=True)
    m = load()
    packs = features(m)
    head = m.talker.codec_head
    del m
    mx.clear_cache()
    result = {
        "model": MODEL.name,
        "module": "talker.codec_head",
        "rank": RANK,
        "data": "Qwen3-TTS-12Hz-1.7B-VoiceDesign-4bit + training/lines.json",
        "clips": {e["id"]: sha for e, p, sha in packs},
        "scores": {s: fit(head, s, packs) for s in STYLES},
        "elapsed": round(time.monotonic() - start, 2),
    }
    (OUT / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    print("complete", result["elapsed"], flush=True)


if __name__ == "__main__":
    main()
