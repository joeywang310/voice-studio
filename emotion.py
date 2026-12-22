"""Switch rehearsal adapters on for one clip only; keep base weights unchanged."""

import hashlib
import json
import math
from contextlib import contextmanager
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
ADAPTERS = ROOT / "adapters"
MOODS = {
    "natural": "自然",
    "wonder": "好奇",
    "spark": "惊喜",
    "hush": "悄悄话",
    "tender": "温柔",
}


def report():
    path = ADAPTERS / "report.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def version(mood):
    if mood not in MOODS:
        raise ValueError("未知情感")
    if mood == "natural":
        return ""
    return report().get("scores", {}).get(mood, {}).get("sha256", "")


@contextmanager
def tuned(model, mood, strength):
    if not math.isfinite(strength) or not 0 <= strength <= 2 or mood not in MOODS:
        raise ValueError("请检查情感和强度")
    if mood == "natural" or not strength:
        yield
        return
    import mlx.core as mx
    from mlx import nn

    weights = ADAPTERS / (mood + ".npz")
    if not weights.is_file() or hashlib.sha256(
        weights.read_bytes()
    ).hexdigest() != version(mood):
        raise ValueError("情感微调参数缺失或损坏。请恢复 adapters 目录。")
    with np.load(weights, allow_pickle=False) as bundle:
        a, b = bundle["down"], bundle["up"]
    if a.shape != (model.talker.config.hidden_size, 8) or b.shape != (
        8,
        model.talker.config.vocab_size,
    ):
        raise ValueError("情感参数与模型维度不一致")
    base = model.talker.codec_head

    class ExpressiveHead(nn.Module):
        def __init__(self):
            super().__init__()
            self.down = mx.array(a)
            self.up = mx.array(b)

        def __call__(self, x):
            raw = base(x)
            change = ((x.astype(mx.float32) @ self.down) @ self.up) * strength
            return raw + mx.clip(change, -2.0, 2.0).astype(raw.dtype)

    model.talker.codec_head = ExpressiveHead()
    try:
        yield
    finally:
        model.talker.codec_head = base
