"""Explicit opt-in export of normalised recordings and ordered transcripts."""

import io
import json
from pathlib import Path

from . import archives, samples

MAX_SIZE = 18 * 1024**2
MANIFEST = "clips.json"
LIMITS = {
    MANIFEST: 131072,
    **{
        f"{i:02}.wav": 44 + 2 * samples.RATE * samples.MAX_SECONDS
        for i in range(1, samples.MAX_CLIPS + 1)
    },
}


def pack(rows):
    clips = samples.dataset(rows)
    files, manifest = {}, []
    for i, clip in enumerate(clips, 1):
        name = f"{i:02}.wav"
        buf = io.BytesIO()
        clip.save(buf)
        files[name] = buf.getvalue()
        manifest.append({"file": name, "text": clip.text})
    files[MANIFEST] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    return archives.encode(files)


def unpack(raw):
    files = archives.decode(
        raw, label="训练集", limits=LIMITS, required={MANIFEST}, max_bytes=MAX_SIZE
    )
    try:
        rows = json.loads(files.pop(MANIFEST))
    except (ValueError, RecursionError) as exc:
        raise ValueError("训练集中的 clips.json 解析失败。") from exc
    if (
        not isinstance(rows, list)
        or not samples.MIN_CLIPS <= len(rows) <= samples.MAX_CLIPS
        or len(rows) != len(files)
    ):
        raise ValueError("训练集清单与录音数量不符。")
    items = []
    for i, row in enumerate(rows, 1):
        name = f"{i:02}.wav"
        if not isinstance(row, dict) or row.get("file") != name or name not in files:
            raise ValueError(f"训练集第 {i} 段文件名无效。")
        items.append(
            {
                "file": io.BytesIO(files[name]),
                "text": samples.single_line(row.get("text")),
            }
        )
    return items


def load(path, read_text):
    if path == "-":
        return samples.manifest(json.loads(read_text(path)), Path.cwd())
    source = Path(path).expanduser().absolute()
    if source.suffix.lower() == ".zip":
        return unpack(archives.read(source, MAX_SIZE))
    return samples.manifest(json.loads(read_text(source)), source.parent)


def export(rows, destination):
    return {"clips": len(rows), "output": archives.save(destination, pack(rows))}
