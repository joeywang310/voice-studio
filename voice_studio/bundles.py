"""Portable local voice profiles, independent of the original training set."""

import io
import json

import characters

from . import archives
from .samples import inspect

MAX_SIZE = 13 * 1024**2


def pack(key):
    if key in characters.BUILTIN:
        raise ValueError("内置预设随项目提供，请选择已建档的人物。")
    _, files = characters.files(key)
    return archives.encode(files)


def export(key, destination):
    return {"id": key, "output": archives.save(destination, pack(key))}


def unpack(raw, *, key=None, name=None):
    files = archives.decode(
        raw,
        label="人物包",
        limits=characters.FILE_LIMITS,
        required={"profile.json", "sample.wav"},
        max_bytes=MAX_SIZE,
    )
    try:
        data = json.loads(files["profile.json"])
        sample, vector = files["sample.wav"], files.get("speaker.npy")
        characters.validate_data(data, sample, vector)
        inspect(io.BytesIO(sample), data["text"])
    except (EOFError, TypeError, OverflowError, OSError, RecursionError) as exc:
        raise ValueError("人物包损坏或文件格式有误。") from exc
    identity = characters.identity(
        key or data["id"], name or data["name"], data["lang"]
    )
    return characters.install({**data, **identity}, sample, vector)


def restore(path, **options):
    return unpack(archives.read(path, MAX_SIZE), **options)
