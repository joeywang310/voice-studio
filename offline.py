"""Run a local, reference-conditioned Qwen3-TTS Base model on Apple Silicon."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path

import characters
from emotion import MOODS, tuned
from voice_studio.paths import DATA, MODEL, REFERENCES, ROOT
from voice_studio.speaker import conditioned

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
# macOS 26.0 on M5 rejects the MLX NAX kernel. Select compatible Metal kernels
# only for this Python process on that hardware.
if (
    platform.system() == "Darwin"
    and platform.mac_ver()[0].startswith("26.0")
    and "Apple M5"
    in subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True)
):
    os.environ.setdefault("MLX_METAL_GPU_ARCH", "applegpu_g16g")

LANG = {"peach": "chinese", "dacey": "english", "yuzu": "chinese"}


def render(
    model,
    text,
    voice,
    style,
    output,
    seed=42,
    *,
    mood="natural",
    strength=1.0,
    temperature=0.65,
    reference_only=False,
):
    import mlx.core as mx
    import numpy as np
    import soundfile as sf

    if voice not in LANG:
        ref, sample = characters.profile(voice)
        lang = ref["lang"]
        if ref.get("kind") == "trained" and not reference_only:
            vector = characters.speaker(voice, ref["training"])
            model = conditioned(model, mx.array(vector))
    else:
        lang = LANG[voice]
        library = ROOT / "audio/yuzu" if voice == "yuzu" else REFERENCES
        manifest = json.loads((library / "manifest.json").read_text())
        ref = next(
            (row for row in manifest if row["voice"] == voice and row["id"] == style),
            None,
        )
        if not ref:
            raise ValueError(f"Unknown voice/style combination: {voice}/{style}")
        sample = library / ref["file"]
        if hashlib.sha256(sample.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("Reference file failed integrity check")
    text = text.strip()
    if not text or len(text) > 480 or "\n" in text or "\r" in text:
        raise ValueError("请提供一行 1 到 480 字符的文本，长文分句生成。")
    if not 0.35 <= temperature <= 1.05:
        raise ValueError("采样温度超出范围")
    if lang == "english" and mood != "natural" and strength:
        raise ValueError("英文人物使用参考语气，不应用中文情感微调。")
    mx.random.seed(seed)
    limit = min(1600, max(120, len(text) * (8 if lang != "english" else 3)))
    with tuned(model, mood, strength):
        result = next(
            model.generate(
                text=text,
                lang_code=lang,
                ref_audio=str(sample),
                ref_text=ref["text"],
                temperature=temperature,
                top_k=30,
                max_tokens=limit,
            )
        )
    samples = np.asarray(result.audio, dtype=np.float32).reshape(-1)
    if (
        not np.isfinite(samples).all()
        or samples.size < result.sample_rate * 0.12
        or np.max(np.abs(samples)) < 0.005
    ):
        raise ValueError("没有得到有效语音，请换一个参考片段。")
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(
        output,
        samples / np.max(np.abs(samples)) * 0.88,
        result.sample_rate,
        subtype="PCM_16",
    )
    print(f"{output}   {len(samples) / result.sample_rate:.2f}s", flush=True)


def load():
    if not (MODEL / "model.safetensors").is_file():
        raise ValueError(
            "本地千问 Base 模型缺失。请运行 .venv/bin/python restore_model.py 或从备份恢复。"
        )
    import mlx.core as mx

    mx.set_cache_limit(220 * 1024**2)
    from mlx_audio.tts.utils import load_model

    return load_model(MODEL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Voice Studio · 离线文字转语音")
    parser.add_argument("voice", choices=characters.catalog()["voices"])
    parser.add_argument("text")
    parser.add_argument("--style", default="warm")
    parser.add_argument("--seed", default=42, type=int)
    parser.add_argument("--mood", choices=list(MOODS), default="natural")
    parser.add_argument("--strength", type=float, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    key = hashlib.sha256((args.text + str(args.seed)).encode()).hexdigest()[:12]
    if not args.style.isascii() or not args.style.isalnum():
        parser.error("请选择参考库中的语气")
    if args.mood != "natural":
        key = f"{args.mood}-{args.strength:g}-{key}"
    output = args.out or DATA / "offline" / f"{args.voice}-{args.style}-{key}.wav"
    if output.suffix.lower() != ".wav":
        parser.error("请使用 .wav 输出文件")
    render(
        load(),
        args.text,
        args.voice,
        args.style,
        output,
        args.seed,
        mood=args.mood,
        strength=args.strength,
    )
