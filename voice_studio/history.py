"""Read only complete exported projects. Never follow browser-visible symlinks."""

import json
import re

from .paths import DATA


def recent(limit):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("--limit 请填写 1 至 1000 的整数。")
    directory = DATA / "video"
    history = projects(directory)
    return {
        "total": len(history),
        "projects": [
            {
                **item,
                "project": str(directory / item["id"] / "project.json"),
                "wav": str(directory / item["id"] / "voice.wav"),
            }
            for item in history[:limit]
        ],
    }


def projects(video_dir, cloud_dir=None):
    items = []
    for base in (video_dir, cloud_dir):
        if base is None:
            continue
        for path in base.glob("*/project.json"):
            uid = path.parent.name
            if (
                not re.fullmatch("[a-f0-9]{16}", uid)
                or path.is_symlink()
                or path.parent.is_symlink()
            ):
                continue
            try:
                data = json.loads(path.read_text())
                if base == cloud_dir:
                    engine, voice = data["engine"], data["voice"]
                    if engine not in ("volc", "silicon"):
                        continue
                    voices = [voice]
                else:
                    engine = "local"
                    voices = list(dict.fromkeys(row["voice"] for row in data["lines"]))
                    voice = voices[0]
                if (
                    not all(isinstance(v, str) for v in [*voices, data["title"]])
                    or not 0 < data["duration"] < 86400
                ):
                    continue
                items.append(
                    {
                        "id": uid,
                        "engine": engine,
                        "voice": voice,
                        "voices": voices,
                        "saved": int(path.stat().st_mtime * 1000),
                        "duration": data["duration"],
                        "title": data["title"],
                    }
                )
            except (OSError, IndexError, KeyError, ValueError, TypeError):
                continue
    return sorted(items, key=lambda item: -item["saved"])
