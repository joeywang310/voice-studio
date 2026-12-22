"""Public paths for the loopback video editor. All file names are allow-listed."""

import json
import re
from pathlib import Path

from video import (
    MAX_LINES,
    MOODS,
    ROOT,
    TAKES,
    VIDEO,
    characters,
    choices,
    ensure,
    export,
    segment,
    split_script,
    take_path,
    validate,
)


def restore(title, lines):
    if not isinstance(lines, list) or not 1 <= len(lines) <= MAX_LINES:
        raise ValueError("请使用 Voice Studio 导出的 project.json。")
    if not isinstance(title, str) or not 0 < len(title.strip()) <= 72:
        raise ValueError("项目名无效。")
    items = []
    for line in lines:
        item = validate(line)
        path = take_path(item)
        if path.is_file():
            item["take"] = path.stem
        variants = choices(item, line)
        if variants:
            item["variants"] = variants
        items.append(item)
    return {"title": title, "lines": items}


def read(handler):
    path = handler.path
    if path in ("/video", "/video.js", "/video.css"):
        name = "video.html" if path == "/video" else path[1:]
        kind = {"html": "text/html", "js": "application/javascript", "css": "text/css"}[
            name.split(".")[-1]
        ]
        return handler.reply(
            (ROOT / "src" / name).read_bytes(), kind + "; charset=utf-8"
        )
    if path == "/video/info":
        projects = []
        if VIDEO.exists():
            for d in sorted(
                VIDEO.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
            ):
                if (
                    re.fullmatch("[a-f0-9]{16}", d.name)
                    and (d / "project.json").is_file()
                ):
                    try:
                        item = json.loads((d / "project.json").read_text())
                        projects.append(
                            {
                                "title": item["title"],
                                "id": d.name,
                                "duration": item["duration"],
                                "saved": int(d.stat().st_mtime),
                            }
                        )
                    except (OSError, KeyError, ValueError):
                        continue
                    if len(projects) == 40:
                        break
        return handler.reply(
            {**characters.catalog(), "moods": MOODS, "history": projects}
        )
    if re.fullmatch("/video/takes/[a-f0-9]{32}\\.wav", path):
        f = TAKES / Path(path).name
    elif re.fullmatch(
        "/video/[a-f0-9]{16}/(voice\\.(wav|mp3)|captions\\.srt|lines\\.srt|project\\.json|video\\.zip)",
        path,
    ):
        f = VIDEO / path[len("/video/") :]
    else:
        return handler.send_error(404)
    if f.is_file() and not f.is_symlink() and not f.parent.is_symlink():
        kind = {
            ".wav": "audio/wav",
            ".mp3": "audio/mpeg",
            ".srt": "application/x-subrip; charset=utf-8",
            ".zip": "application/zip",
            ".json": "application/json",
        }[f.suffix]
        return handler.send_file(f, kind)
    handler.send_error(404)


def action(path, body, get_model):
    if path == "/video/split":
        return {
            "lines": split_script(
                body.get("script"), body.get("voice"), body.get("precise", False)
            )
        }
    if path == "/video/character":
        row = body["line"]
        path = take_path(validate(row))
        if not path.is_file() or path.stem != row.get("take"):
            raise ValueError("请先生成并选定录音")
        lang = (
            "english" if row["voice"] in characters.catalog()["english"] else "chinese"
        )
        characters.save(body["id"], body["name"], path, row["text"], lang)
        return characters.catalog()
    if path == "/video/segment":
        return {"lines": segment(restore(body["title"], body["lines"])["lines"])}
    if path == "/video/restore":
        return restore(body.get("title"), body.get("lines"))
    if path == "/video/take":
        return ensure(body.get("line"), get_model)
    if path == "/video/export":
        return export(
            body.get("title"),
            body.get("lines"),
            body.get("target"),
            body.get("precise", False),
        )
    raise ValueError("未知操作")
