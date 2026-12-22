"""Sentence-level video narration. Only locally rendered takes can enter a mix."""

import hashlib
import json
import re
import secrets
import shutil
from uuid import uuid4

import soundfile as sf

import characters
from emotion import MOODS, version
from mastering import master, parts
from offline import render
from voice_studio.paths import DATA, MODEL, REFERENCES, ROOT
from voice_studio.spec import (
    ID_PATTERN,
    MAX_CHARACTERS,
    MAX_LINE,
    MAX_LINES,
    MAX_VARIANTS,
    RATE,
)

VIDEO = DATA / "video"
TAKES = VIDEO / "takes"
VIDEO_STYLES = {
    "natural": "warm",
    "wonder": "curious",
    "spark": "adventure",
    "hush": "night",
    "tender": "gentle",
}
LABELS = characters.BUILTIN


def guess(text):
    if re.search(
        "嘘|悄悄|小秘密|别出声|屏住|脚步声|低声|whisper|secret|hush",
        text,
        re.IGNORECASE,
    ):
        return "hush"
    if re.search(
        "晚安|温柔|没关系|慢慢|保护谁|轻轻|陪着|抱抱|谢谢|good night|gently|love you",
        text,
        re.IGNORECASE,
    ):
        return "tender"
    if re.search("[？?]|怎么|为什么|猜猜|咦", text):
        return "wonder"
    if re.search("哇|太棒|快看|[!！]|惊喜|出发|wow", text, re.IGNORECASE):
        return "spark"
    return "natural"


def split_script(script, voice, precise=False, *, dialogue=False):
    catalog = characters.catalog()
    if (
        not isinstance(script, str)
        or not script.strip()
        or len(script) > MAX_CHARACTERS
    ):
        raise ValueError("请填写 1 到 6000 字符的旁白。")
    if type(dialogue) is not bool or type(precise) is not bool:
        raise ValueError("dialogue 和 precise 需为布尔值。")
    if not dialogue and (not isinstance(voice, str) or voice not in catalog["voices"]):
        raise ValueError(f"未找到人物 {voice}，请用 ./voice voices 查看可用 ID。")
    rows = []
    for index, line in enumerate(script.strip().splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if dialogue:
            match = re.fullmatch(rf"({ID_PATTERN})\s*[：:]\s*(.+)", line)
            if not match or match[1] not in catalog["voices"]:
                raise ValueError(
                    f"第 {index} 行请按「人物ID：台词」填写，并检查人物是否存在。"
                )
            voice, line = match.groups()
        # Respect manual lines; keep short expressive interjections with the next phrase.
        limit = 42 if re.search(r"[\u3400-\u9fff]", line) else 155
        while line:
            ends = [
                m.end()
                for m in re.finditer(r"[。？！!?]+[”’」]?|(?<!\b[A-Z])\.(?=\s|$)", line)
                if 5 <= m.end() <= limit
            ]
            if ends:
                cut = ends[0]
            elif len(line) <= limit:
                cut = len(line)
            else:
                breaks = [
                    m.end()
                    for m in re.finditer(r"[，、,;；：:…]|\s", line[:limit])
                    if m.end() > limit // 3
                ]
                cut = breaks[-1] if breaks else limit
            text, line = line[:cut].strip(), line[cut:].lstrip()
            if not text:
                continue
            mood = guess(text)
            rows.append(
                {
                    "voice": voice,
                    "text": text,
                    "mood": mood,
                    "seed": secrets.randbits(31),
                    "strength": 0.75
                    if voice not in catalog["english"] and version(mood)
                    else 0,
                    "tempo": {"wonder": 0.98, "hush": 0.94, "tender": 0.94}.get(
                        mood, 1
                    ),
                    "pause": 450 if mood in ("wonder", "hush") else 300,
                }
            )
    if precise:
        rows = segment(rows)
    if not 1 <= len(rows) <= MAX_LINES:
        raise ValueError(f"每次请制作 1 至 {MAX_LINES} 句，可分多段配音。")
    return rows


def segment(rows):
    result = []
    for row in rows:
        item = validate(row)
        if "spokenText" in item:
            # A manual reading may have very different punctuation and length.
            # Keep the supplied audio/subtitle pair together on the timeline.
            result.append(row)
            continue
        phrases = [p.strip() for p in parts(item["text"]) if p.strip()]
        for i, phrase in enumerate(phrases):
            if len(phrases) == 1:
                result.append(row)
            else:
                result.append(
                    dict(
                        item,
                        text=phrase,
                        pause=item["pause"] if i == len(phrases) - 1 else 90,
                    )
                )
    if not 1 <= len(result) <= MAX_LINES:
        raise ValueError("拆分后请保持在 1 到 80 条字幕内。")
    return result


def _line(text, label):
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > MAX_LINE
        or "\n" in text
        or "\r" in text
        or "\0" in text
    ):
        raise ValueError(f"{label}请填写 1 至 240 字符的单行文本。")
    return text.strip()


def validate(row):
    if not isinstance(row, dict):
        raise TypeError("分句无效")
    text = _line(row.get("text"), "每句")
    spoken = _line(row.get("spokenText", text), "实际朗读内容")
    voice = row.get("voice")
    mood = row.get("mood", "natural")
    if not isinstance(voice, str) or not isinstance(mood, str):
        raise TypeError("请检查人物 ID 和语气。")
    if type(row.get("referenceOnly", False)) is not bool:
        raise ValueError("referenceOnly 需为布尔值。")
    english = voice == "dacey"
    trained = False
    if voice not in LABELS:
        data, _ = characters.profile(voice)
        english = data["lang"] == "english"
        trained = data.get("kind") == "trained"
    if mood not in MOODS:
        raise ValueError("未知的音色或情感。")
    style = VIDEO_STYLES[mood]
    if mood == "natural" and len(spoken) > 20 and voice != "yuzu":
        style = "story"

    def number(key, default, lo, hi, integer=False):
        val = row.get(key, default)
        if (
            type(val) not in (int, float)
            or not lo <= val <= hi
            or (integer and int(val) != val)
        ):
            raise ValueError(f"检查 {key} 的数值。")
        return int(val) if integer else float(val)

    strength = number("strength", 0, 0, 2)
    if mood == "natural" or english:
        strength = 0.0
    if strength and not version(mood):
        raise ValueError("找不到情感微调参数。")
    return {
        "voice": voice,
        **({"referenceOnly": True} if trained and row.get("referenceOnly") else {}),
        "text": text,
        **({"spokenText": spoken} if text != spoken else {}),
        "mood": mood,
        "style": style,
        "seed": number("seed", 42, 0, 2147483647, True),
        "strength": strength,
        "tempo": number("tempo", 1, 0.8, 1.2),
        "pause": number("pause", 300, 0, 3000, True),
    }


def signature(row):
    # Two subtitles may use the same recording. Only hash what is actually read.
    spec = {k: v for k, v in row.items() if k not in ("tempo", "pause", "spokenText")}
    spec["text"] = row.get("spokenText", row["text"])
    ref = REFERENCES / row["voice"] / (row["style"] + ".mp3")
    if row["voice"] == "yuzu":
        ref = ROOT / "audio/yuzu" / (row["style"] + ".wav")
    if row["voice"] not in LABELS:
        data, ref = characters.profile(row["voice"])
        return hashlib.sha256(
            json.dumps(
                [
                    data,
                    MODEL.name,
                    version(row["mood"]) if row["strength"] else "",
                    spec,
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()[:32]
    ref_digest = hashlib.sha256(ref.read_bytes()).hexdigest()
    spec.update(
        model=MODEL.name,
        revision=1,
        reference=ref_digest,
        adapter=version(row["mood"]) if row["strength"] else "",
    )
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:32]


def take_path(row):
    return TAKES / (signature(row) + ".wav")


def cached(path):
    if not path.is_file() or path.is_symlink():
        return False
    try:
        info = sf.info(path)
        return (
            info.format == "WAV"
            and info.channels == 1
            and info.samplerate == RATE
            and info.duration >= 0.12
        )
    except (OSError, RuntimeError, ValueError):
        return False


def ensure(row, get_model):
    row = validate(row)
    path = take_path(row)
    if not cached(path):
        path.parent.mkdir(exist_ok=True, parents=True)
        pending = path.with_name(uuid4().hex + ".part.wav")
        try:
            render(
                get_model(),
                row.get("spokenText", row["text"]),
                row["voice"],
                row["style"],
                pending,
                seed=row["seed"],
                mood=row["mood"],
                strength=row["strength"],
                temperature=0.65,
                reference_only=row.get("referenceOnly", False),
            )
            if not cached(pending):
                raise ValueError("生成的录音格式无效，已跳过缓存，请重试。")
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    return {**row, "take": path.stem}


def choices(row, original):
    seeds = original.get("variants", [])
    if not isinstance(seeds, list) or len(seeds) > MAX_VARIANTS:
        raise ValueError("每句最多保存 6 个版本")
    variants = []
    for seed in seeds:
        variant = validate(dict(row, seed=seed))
        if cached(take_path(variant)) and seed not in variants:
            variants.append(seed)
    return variants


def validate_project(title, lines, target=None, precise=False):
    if (
        not isinstance(title, str)
        or not 0 < len(title.strip()) <= 72
        or re.search(r"[\0\r\n]", title)
    ):
        raise ValueError("标题请填写 1 至 72 个字符。")
    if not isinstance(lines, list) or not 1 <= len(lines) <= MAX_LINES:
        raise ValueError("请先完成分句。")
    if target is not None and (
        type(target) not in (int, float) or not 0.5 <= target <= 1800
    ):
        raise ValueError("目标秒数应为 0.5 至 1800")
    if type(precise) is not bool:
        raise ValueError("precise 需为布尔值")
    rows = [validate(r) for r in lines]
    if sum(len(row["text"]) for row in rows) > MAX_CHARACTERS:
        raise ValueError("工程总字数不能超过 6000 个字符。")
    if sum(len(row.get("spokenText", row["text"])) for row in rows) > MAX_CHARACTERS:
        raise ValueError("实际朗读内容总字数不能超过 6000 个字符。")
    return rows


def export(title, lines, target=None, precise=False):
    rows = validate_project(title, lines, target, precise)
    paths = [take_path(r) for r in rows]
    if any(
        not cached(path) or line.get("take") != path.stem
        for path, line in zip(paths, lines)
    ):
        raise ValueError("台词或语气有改动，请先生成变动的句子。")
    uid = uuid4().hex[:16]
    temp = VIDEO / ("." + uid)
    # Reserve room for the float mix, the WAV and the exported ZIP.
    required = sum(p.stat().st_size for p in paths) * 14 + 128 * 1024**2
    if shutil.disk_usage(VIDEO).free < required:
        raise ValueError("可用空间不足，请释放磁盘空间后再次导出。")
    try:
        details = master(
            temp,
            title.strip(),
            [
                {**r, "take": p.stem, "variants": choices(r, original)}
                for r, p, original in zip(rows, paths, lines)
            ],
            paths,
            target=target,
            precise=precise,
        )
        temp.rename(VIDEO / uid)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return dict(id=uid, **details)
