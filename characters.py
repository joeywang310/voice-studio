"""Local immutable character references, shared by the editor and CLI."""

import hashlib
import json
import re
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

HOME = Path(__file__).resolve().parent / "audio/characters"
BUILTIN = {"peach": "甜美桃子 · 模拟", "dacey": "Dacey · 模拟", "yuzu": "小柚 · 原创"}


def folder(key):
    if (
        not isinstance(key, str)
        or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", key)
        or key in BUILTIN
        or key
        in (
            "claire",
            "alex",
            "diana",
            "bella",
            "constructor",
            "local",
            "volc",
            "silicon",
        )
    ):
        raise ValueError(
            "人物 ID 请用小写字母开头，最多 40 位，可含数字、-、_，不能使用内置 ID。"
        )
    return HOME / key


def profile(key):
    base = folder(key)
    try:
        data = json.loads((base / "profile.json").read_text())
        sample = base / "sample.wav"
        if data["sha256"] != hashlib.sha256(sample.read_bytes()).hexdigest():
            raise ValueError("人物参考音频校验失败")
        return data, sample
    except (OSError, KeyError) as exc:
        raise ValueError(f"人物 {key} 不存在或档案不完整") from exc


def catalog():
    names = dict(BUILTIN)
    english = ["dacey"]
    for file in sorted(HOME.glob("*/profile.json")):
        key = file.parent.name
        try:
            data, _ = profile(key)
            names[key] = data["name"] + " · " + key
            if data["lang"] == "english":
                english.append(key)
        except (ValueError, KeyError, TypeError):
            continue
    return {"voices": names, "english": english}


def save(key, name, sample, text, lang):
    base = folder(key)
    if base.exists():
        raise ValueError("该人物 ID 已存在，请换一个。")
    if (
        not isinstance(name, str)
        or not 1 <= len(name.strip()) <= 32
        or lang not in ("chinese", "english")
    ):
        raise ValueError("人物名称或语言无效")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 480:
        raise ValueError("请提供样音的实际台词")
    info = sf.info(sample)
    if not 0.5 <= info.duration <= 30 or info.channels > 2 or info.samplerate > 192000:
        raise ValueError("请使用 0.5 至 30 秒的单声道或双声道样音")
    x, rate = sf.read(sample, always_2d=True, dtype="float32")
    x = x.mean(axis=1)
    if not np.isfinite(x).all() or abs(x).max() < 0.005:
        raise ValueError("参考音频无效或音量过小")
    HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=HOME, prefix=".new-") as tmp:
        wav = Path(tmp) / "sample.wav"
        sf.write(wav, x, rate, subtype="PCM_16")
        data = {
            "id": key,
            "name": name.strip(),
            "text": text.strip(),
            "lang": lang,
            "sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
        }
        (Path(tmp) / "profile.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2)
        )
        Path(tmp).rename(base)
    return {**data, "sample": str(base / "sample.wav")}
