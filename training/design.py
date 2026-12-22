"""Generate an original, local-only performance set. No cloning in the data pipeline."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from offline import ROOT

HERE = Path(__file__).resolve().parent
DATA = ROOT / ".cache" / "emotion" / "performances"
DESIGN = ROOT / "models" / "Qwen3-TTS-12Hz-1.7B-VoiceDesign-4bit"
SOURCE = json.loads((HERE / "lines.json").read_text())
STYLES = tuple(SOURCE["groups"])


def examples():
    yield {
        "id": "anchor",
        "text": SOURCE["anchor"],
        "instruction": SOURCE["voice"] + "用正常语速平静地叙述。",
        "seed": 818,
        "style": "neutral",
        "set": "ref",
    }
    for i in range(20):
        for n, (style, info) in enumerate(SOURCE["groups"].items()):
            yield {
                "id": f"{style}-{i:02d}",
                "text": info["lines"][i],
                "instruction": SOURCE["voice"] + info["direction"],
                "seed": 2010 + 17 * i + n,
                "style": style,
                "set": "train" if i < 16 else "valid",
            }


def path_of(entry):
    tag = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:10]
    return DATA / (entry["id"] + "-" + tag + ".wav")


def produce(limit):
    from shutil import disk_usage

    import mlx.core as mx
    from mlx_audio.tts.utils import load_model

    DATA.mkdir(parents=True, exist_ok=True)
    mx.set_cache_limit(220 * 1024**2)
    model = load_model(DESIGN)
    if model.config.tts_model_type != "voice_design":
        raise ValueError("Expected a VoiceDesign model")
    for j, entry in enumerate(list(examples())[:limit]):
        path = path_of(entry)
        if path.exists():
            continue
        if disk_usage(DATA).free < 4 * 1024**3:
            raise RuntimeError("可用空间过低，暂停。稍后可重新运行，自动跳过成品。")
        start = time.monotonic()
        for k in range(3):
            mx.random.seed(entry["seed"] + k * 10000)
            res = next(
                model.generate(
                    text=entry["text"],
                    instruct=entry["instruction"],
                    lang_code="chinese",
                    temperature=0.76,
                    top_k=40,
                    top_p=0.94,
                    max_tokens=145,
                )
            )
            x = np.asarray(res.audio, dtype=np.float32).reshape(-1)
            sec = len(x) / res.sample_rate
            peak = float(np.max(np.abs(x)))
            if (
                np.isfinite(x).all()
                and peak > 0.01
                and 1.35 < sec < 10.5
                and 1.25 < len(entry["text"]) / sec < 9
            ):
                break
        else:
            print("rejected", entry["id"], flush=True)
            continue
        tmp = path.with_suffix(".writing")
        sf.write(tmp, x * 0.83 / peak, res.sample_rate, format="WAV", subtype="PCM_16")
        tmp.replace(path)
        print(
            j + 1,
            entry["id"],
            "seed",
            entry["seed"] + k * 10000,
            f"{sec:.2f}s, took {time.monotonic() - start:.1f}s",
            flush=True,
        )
        del x, res
        mx.clear_cache()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=81)
    produce(ap.parse_args().limit)
