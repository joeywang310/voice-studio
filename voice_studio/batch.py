"""Independent, named clips for lessons, UI prompts and other downstream apps."""

import hashlib
import json
import re
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

import mastering
import video

from .spec import BATCH_FIELDS, MAX_ITEMS


def run(
    rows,
    get_model,
    *,
    destination=None,
    fmt="wav",
    dry_run=False,
    notify=lambda *a: None,
):
    if fmt not in ("mp3", "wav"):
        raise ValueError("批量导出格式仅支持 wav 或 mp3。")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ITEMS:
        raise ValueError(f"批量清单请提供 1 至 {MAX_ITEMS} 条 JSON 数组记录。")
    if not destination and not dry_run:
        raise ValueError("请用 --out 指定新的输出目录。")
    if destination:
        dest = Path(destination).expanduser().absolute()
        if dest.exists() or dest.is_symlink():
            raise ValueError(f"输出目录已存在，请指定新目录 {dest}")
    jobs = []
    files, takes = set(), set()
    for i, data in enumerate(rows, 1):
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("id"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", data["id"])
        ):
            raise ValueError(f"第 {i} 条 id 需为 1 至 96 个英文字母、数字、- 或 _。")
        extra = data.keys() - BATCH_FIELDS
        if extra:
            raise ValueError(f"第 {i} 条包含不支持的字段 {', '.join(sorted(extra))}。")
        line = video.validate({"pause": 0, **data})
        name = f"{line['voice']}/{data['id']}.{fmt}"
        if name.lower() in files:
            raise ValueError(f"批量清单中存在重复路径 {name}。")
        files.add(name.lower())
        takes.add(video.take_path(line))
        jobs.append((data["id"], line, name))
    cached = sum(video.cached(p) for p in takes)
    stats = {
        "clips": len(jobs),
        "unique": len(takes),
        "cached": cached,
        "pending": len(takes) - cached,
    }
    if dry_run:
        return {"stats": stats, "files": [name for _, _, name in jobs]}
    dest.parent.mkdir(parents=True, exist_ok=True)
    manifest = []
    # Atomic delivery. All generated takes survive a failed or interrupted batch.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".voice-") as tmp:
        for i, (key, line, name) in enumerate(jobs, 1):
            notify("batch", i, len(jobs))
            item = video.ensure(line, get_model)
            source = video.TAKES / (item["take"] + ".wav")
            path = Path(tmp) / name
            path.parent.mkdir(exist_ok=True)
            x = mastering.ready(source, line["tempo"])
            if line["pause"]:
                x = np.pad(x, (0, 48 * line["pause"]))
            codec = (
                ["-c:a", "pcm_s24le"]
                if fmt == "wav"
                else ["-c:a", "libmp3lame", "-b:a", "160k"]
            )
            mastering.run(
                [
                    "-loglevel",
                    "error",
                    "-f",
                    "f32le",
                    "-ar",
                    str(mastering.RATE),
                    "-ac",
                    "1",
                    "-i",
                    "-",
                    "-af",
                    mastering.LIMITER,
                    *codec,
                    str(path),
                ],
                x.astype("<f4").tobytes(),
            )
            manifest.append(
                {
                    **item,
                    "id": key,
                    "file": name,
                    "duration": round(sf.info(path).duration, 3),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
        (Path(tmp) / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if dest.exists() or dest.is_symlink():
            raise ValueError("输出目录已被占用，请换一个。")
        Path(tmp).rename(dest)
    return {
        "stats": stats,
        "directory": str(dest),
        "manifest": str(dest / "manifest.json"),
    }
