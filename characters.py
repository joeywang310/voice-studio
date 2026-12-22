"""Immutable voice profiles. Older reference-only profiles remain readable."""

import hashlib
import io
import json
import math
import re
import tempfile
from pathlib import Path

import numpy as np

from voice_studio import samples
from voice_studio.paths import DATA, MODEL, SAMPLES
from voice_studio.speaker import DIMENSION, FORMAT, check_vector
from voice_studio.spec import ID_PATTERN, LANGUAGES

HOME = DATA / "characters"
BUILTIN = {"peach": "甜美桃子 · 模拟", "dacey": "Dacey · 模拟", "yuzu": "小柚 · 原创"}
RESERVED = {
    "claire",
    "alex",
    "diana",
    "bella",
    "constructor",
    "local",
    "volc",
    "silicon",
}
FILE_LIMITS = {"profile.json": 131072, "sample.wav": 12000000, "speaker.npy": 16384}


def folder(key):
    if (
        not isinstance(key, str)
        or not re.fullmatch(ID_PATTERN, key)
        or key in BUILTIN
        or key in RESERVED
    ):
        raise ValueError(
            "人物 ID 请用小写字母开头，最多 40 位，可含数字、-、_，不能使用内置 ID。"
        )
    return HOME / key


def identity(key, name, lang):
    base = folder(key)
    if base.exists() or base.is_symlink():
        raise ValueError(f"人物 ID {key} 已存在，请换一个。")
    if lang not in LANGUAGES:
        raise ValueError("请选择中文或英文。")
    return {"id": key, "name": samples.single_line(name, "人物名称", 32), "lang": lang}


def _read(path):
    limit = FILE_LIMITS[path.name]
    if not path.is_file() or path.is_symlink() or path.stat().st_size > limit:
        raise ValueError(f"缺失或无效的人物文件 {path.name}")
    return path.read_bytes()


def decode_vector(raw, report):
    if (
        not isinstance(report, dict)
        or report.get("format") != FORMAT
        or report.get("model") != MODEL.name
    ):
        raise ValueError("人物训练参数与本地模型不匹配。")
    scores = report.get("validationLoss")
    if (
        not isinstance(scores, list)
        or not 2 <= len(scores) <= samples.MAX_EPOCHS + 1
        or not all(
            type(value) in (int, float) and math.isfinite(value) and value >= 0
            for value in [*scores, report.get("before"), report.get("after")]
        )
        or type(report.get("bestEpoch")) is not int
        or not 1 <= report["bestEpoch"] < len(scores)
        or not isinstance(report.get("clips"), list)
    ):
        raise ValueError("人物训练报告无效。")
    if report.get("sha256") != hashlib.sha256(raw).hexdigest():
        raise ValueError("人物向量校验失败，请从备份恢复。")
    # Check shape and dtype before allocation, even when the profile comes from a ZIP.
    file = io.BytesIO(raw)
    if np.lib.format.read_magic(file) != (1, 0):
        raise ValueError("人物向量格式不兼容。")
    shape, _, dtype = np.lib.format.read_array_header_1_0(file)
    if shape != (1, DIMENSION) or dtype != np.dtype("float32"):
        raise ValueError("人物向量维度或精度不兼容。")
    return check_vector(np.frombuffer(file.read(), dtype=dtype).reshape(shape))


def speaker(key, report):
    return decode_vector(_read(folder(key) / "speaker.npy"), report)


def validate_data(data, sample, vector):
    if (
        not isinstance(data, dict)
        or data.get("lang") not in LANGUAGES
        or data.get("kind", "reference") not in ("reference", "design", "trained")
    ):
        raise ValueError("人物档案格式无效。")
    folder(data.get("id"))
    samples.single_line(data.get("name"), "人物名称", 32)
    samples.single_line(data.get("text"))
    quality = data.get("quality", {})
    if (
        not isinstance(quality, dict)
        or not isinstance(quality.get("warnings", []), list)
        or not all(isinstance(w, str) for w in quality.get("warnings", []))
    ):
        raise ValueError("人物录音检测信息无效。")
    if data.get("sha256") != hashlib.sha256(sample).hexdigest():
        raise ValueError("人物参考音频校验失败。")
    if data.get("kind") == "trained":
        if vector is None:
            raise ValueError("缺少训练向量。")
        decode_vector(vector, data.get("training"))
    elif vector is not None or "training" in data:
        raise ValueError("参考音色不能包含训练向量。")


def files(key):
    base = folder(key)
    try:
        if base.is_symlink():
            raise ValueError("不支持链接到其他目录的人物档案。")
        raw = {name: _read(base / name) for name in ("profile.json", "sample.wav")}
        data = json.loads(raw["profile.json"])
        # A non-finite number in a manually edited profile must not break
        # the JSON response for the entire library.
        json.dumps(data, allow_nan=False)
        if not isinstance(data, dict) or data.get("id") != key:
            raise ValueError("人物 ID 与档案不符。")
        if data.get("kind") == "trained":
            raw["speaker.npy"] = _read(base / "speaker.npy")
        validate_data(data, raw["sample.wav"], raw.get("speaker.npy"))
        return data, raw
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        EOFError,
        OverflowError,
        RecursionError,
    ) as exc:
        if not base.exists():
            raise ValueError(
                f"人物 {key} 不存在，请用 ./voice voices 查看可用 ID。"
            ) from exc
        raise ValueError(f"人物 {key} 档案不可用，{exc}") from exc


def profile(key):
    data, _ = files(key)
    return data, folder(key) / "sample.wav"


def info(key):
    if key in BUILTIN:
        return {
            "id": key,
            "name": BUILTIN[key].split(" · ")[0],
            "kind": "builtin",
            "lang": "english" if key == "dacey" else "chinese",
            "sample": str(SAMPLES[key]),
        }
    data, sample = profile(key)
    return {"kind": "reference", **data, "sample": str(sample)}


def catalog():
    names = dict(BUILTIN)
    english = ["dacey"]
    items = [info(k) for k in ("yuzu", "peach", "dacey")]
    errors = []
    for directory in sorted(HOME.glob("*")):
        key = directory.name
        if key.startswith(".") or not directory.is_dir():
            continue
        try:
            data, _ = profile(key)
            names[key] = data["name"] + " · " + key
            if data["lang"] == "english":
                english.append(key)
            items.append({"kind": "reference", **data})
        except ValueError as exc:
            errors.append(str(exc))
    # The list is also used by the browser. Keep filesystem paths in CLI info only.
    for item in items:
        item.pop("sample", None)
    return {"voices": names, "english": english, "items": items, "errors": errors}


def install(data, sample, vector=None):
    validate_data(data, sample, vector)
    base = folder(data["id"])
    HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=HOME, prefix=".new-") as tmp:
        stage = Path(tmp)
        (stage / "sample.wav").write_bytes(sample)
        if vector is not None:
            (stage / "speaker.npy").write_bytes(vector)
        meta = (
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode(
                "utf-8"
            )
            + b"\n"
        )
        if len(meta) > FILE_LIMITS["profile.json"]:
            raise ValueError("人物档案过大。")
        (stage / "profile.json").write_bytes(meta)
        if base.exists() or base.is_symlink():
            raise ValueError(f"人物 ID {data['id']} 已存在，请换一个。")
        stage.rename(base)
    return {**data, "sample": str(base / "sample.wav")}


def publish(person, clip, kind="reference", *, vector=None, report=None, design=None):
    """Stage all three files together. Cancellation cannot publish a partial voice."""
    wav = io.BytesIO()
    clip.save(wav)
    sample = wav.getvalue()
    data = {
        **person,
        "kind": kind,
        "text": clip.text,
        "sha256": hashlib.sha256(sample).hexdigest(),
        "quality": clip.stats,
    }
    raw = None
    if kind == "trained":
        weights = io.BytesIO()
        np.save(weights, check_vector(vector), allow_pickle=False)
        raw = weights.getvalue()
        data["training"] = {**report, "sha256": hashlib.sha256(raw).hexdigest()}
    if design:
        data["design"] = design
    return install(data, sample, raw)


def save(key, name, sample, text, lang):
    person = identity(key, name, lang)
    return publish(person, samples.inspect(sample, text))
