"""Inspect recordings before touching the model. Work on mono 24 kHz copies."""

import math
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np
import soundfile as sf

from .spec import (
    DEFAULT_EPOCHS,
    MAX_CLIPS,
    MAX_EPOCHS,
    MAX_REFERENCE_SECONDS,
    MAX_SECONDS,
    MIN_CLIPS,
    MIN_SECONDS,
    RATE,
)


@dataclass(frozen=True)
class Clip:
    text: str
    audio: np.ndarray
    stats: dict

    def save(self, path):
        sf.write(path, self.audio, RATE, format="WAV", subtype="PCM_16")


def single_line(value, label="样音台词", limit=480):
    if (
        not isinstance(value, str)
        or not 1 <= len(value.strip()) <= limit
        or any(c in value.strip() for c in "\r\n\0")
    ):
        raise ValueError(f"{label}请填写 1 至 {limit} 个字符的单行文本。")
    return value.strip()


def inspect(source, text, *, maximum=MAX_REFERENCE_SECONDS):
    """source can be a local path or a seekable file-like object from a browser."""
    text = single_line(text)
    try:
        with sf.SoundFile(source) as audio:
            rate = audio.samplerate
            if (
                not 8000 <= rate <= 192000
                or audio.channels not in (1, 2)
                or not MIN_SECONDS <= audio.frames / rate <= maximum
            ):
                raise ValueError(
                    f"请使用 0.5 至 {maximum} 秒、8 至 192 kHz 的单声道或双声道录音。"
                )
            x = audio.read(dtype="float32", always_2d=True).mean(axis=1)
    except (sf.LibsndfileError, OSError, TypeError) as exc:
        raise ValueError("无法读取录音，请检查文件或转换为 WAV 后重试。") from exc
    if (
        len(x) < rate * MIN_SECONDS
        or not np.isfinite(x).all()
        or np.max(np.abs(x)) < 0.005
    ):
        raise ValueError("录音无效、损坏或音量过小，请重新录制。")
    warnings = []
    if rate < 16000:
        warnings.append("原始采样率偏低，建议录制 24 kHz 以上的音频")
    if np.mean(np.abs(x) >= 0.999) > 0.001:
        warnings.append("可能有削波，请降低录音增益")
    if rate != RATE:
        from scipy.signal import resample_poly

        gcd = math.gcd(RATE, rate)
        x = resample_poly(x, RATE // gcd, rate // gcd)
    # Train on the exact same PCM samples that the ICL reference will contain.
    pcm = np.clip(np.floor(x * 32768), -32768, 32767).astype("<i2")
    x = pcm.astype(np.float32) / 32768
    rms = float(np.sqrt(np.mean(x**2)))
    if rms < 0.0005 or np.std(x) < 0.0005:
        raise ValueError("录音几乎无声，请检查麦克风和文件。")
    if rms < 0.015:
        warnings.append("音量偏低，请靠近麦克风")
    frames = x[: len(x) // 480 * 480].reshape(-1, 480)
    active = np.flatnonzero(np.mean(frames**2, axis=1) > max(1e-6, rms**2 * 0.01))
    if len(active) < 8:
        raise ValueError("有效声音太短，请重新录制完整的句子。")
    if active[0] > 35 or len(frames) - active[-1] > 35:
        warnings.append("开头或结尾有较长静音，可先裁剪")
    return Clip(
        text,
        x,
        {
            "duration": round(len(x) / RATE, 3),
            "rate": rate,
            "peakDb": round(20 * math.log10(float(np.max(np.abs(x)))), 1),
            "rmsDb": round(20 * math.log10(rms), 1),
            "sha256": sha256(pcm.tobytes()).hexdigest(),
            "warnings": warnings,
        },
    )


def dataset(rows, epochs=DEFAULT_EPOCHS):
    """The first clip anchors inference, the last is held out for selection."""
    if type(epochs) is not int or not 1 <= epochs <= MAX_EPOCHS:
        raise ValueError(f"训练轮数需为 1 至 {MAX_EPOCHS} 的整数。")
    if not isinstance(rows, list) or not MIN_CLIPS <= len(rows) <= MAX_CLIPS:
        raise ValueError(
            f"请提供 {MIN_CLIPS} 至 {MAX_CLIPS} 段同一人物的不同录音和对应台词。"
        )
    unique = set()
    clips = []
    for i, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or not row.get("file"):
                raise ValueError("需要 file 与 text。")
            clip = inspect(row["file"], row.get("text"), maximum=MAX_SECONDS)
            if clip.stats["sha256"] in unique:
                raise ValueError("录音与前面的样本重复，请更换。")
            unique.add(clip.stats["sha256"])
            clips.append(clip)
        except ValueError as exc:
            raise ValueError(f"第 {i} 段：{exc}") from exc
    return clips


def manifest(rows, directory: Path):
    if not isinstance(rows, list):
        raise TypeError("训练清单应为含 file 和 text 的 JSON 数组。")
    resolved = []
    for i, row in enumerate(rows, 1):
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("file"), str)
            or not row["file"].strip()
        ):
            raise ValueError(f"请检查第 {i} 段的 file 路径。")
        resolved.append({**row, "file": directory / Path(row["file"]).expanduser()})
    return resolved


def describe(clips):
    return [
        dict(
            clip.stats,
            role="reference"
            if i == 0
            else "validation"
            if i == len(clips) - 1
            else "train",
        )
        for i, clip in enumerate(clips)
    ]
