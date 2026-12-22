"""Build reusable narration plans, then render or remix the selected takes."""

import json
import secrets
import shutil
from pathlib import Path
from uuid import uuid4

import video
from mastering import DurationError

from .spec import MAX_VARIANTS


def prepare(
    *,
    script=None,
    project=None,
    title=None,
    voice=None,
    dialogue=False,
    precise=None,
    target=None,
    no_target=False,
    mood=None,
    strength=None,
    tempo=None,
    pause=None,
    seed=None,
    reference_only=None,
):
    """Common front end for text, named dialogue, and already edited lines."""
    if project is not None:
        if not isinstance(project, dict) or not isinstance(project.get("lines"), list):
            raise ValueError("工程 JSON 需要包含 lines 数组。")
        if dialogue:
            raise ValueError("人物对白模式仅用于文本输入。")
        rows = project["lines"]
    else:
        project = {}
        if dialogue and voice is not None:
            raise ValueError("对白模式由每行的人物 ID 指定音色，请移除 --voice。")
        rows = video.split_script(script, voice or "yuzu", dialogue=dialogue)
    if precise is None:
        precise = project.get("precise", True)
    if target is None:
        target = project.get("target")
    if no_target:
        target = None
    if title is None:
        title = project.get("title", "未命名旁白")
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**31):
        raise ValueError("seed 必须是 0 至 2147483647 的整数。")
    if not 1 <= len(rows) <= video.MAX_LINES:
        raise ValueError(f"工程需包含 1 到 {video.MAX_LINES} 句。")
    overrides = {
        k: v
        for k, v in {
            "voice": voice,
            "tempo": tempo,
            "pause": pause,
            "referenceOnly": reference_only,
        }.items()
        if v is not None
    }
    changed = []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("每条分句都需为 JSON 对象。")
        item = {**row, **overrides}
        if mood is not None:
            item["mood"] = (
                video.guess(item["text"])
                if mood == "auto" and isinstance(item.get("text"), str)
                else mood
            )
            item["strength"] = 0.75
        if strength is not None:
            item["strength"] = strength
        changed.append(item)
    video.validate_project(title, changed, target, precise)
    if precise:
        changed = video.segment(changed)
    if seed is not None:
        for i, row in enumerate(changed):
            row["seed"] = (seed + i) % 2**31
            row.pop("variants", None)
    return {
        "title": title.strip(),
        "lines": changed,
        "precise": precise,
        "target": target,
    }


def plan(project, variants=1, picks=(), fixed_seed=False):
    if type(variants) is not int or not 1 <= variants <= MAX_VARIANTS:
        raise ValueError("每句可生成 1 至 6 版。")
    selected = {}
    for pair in picks:
        try:
            i, n = map(int, pair.split(":"))
        except (ValueError, AttributeError) as exc:
            raise ValueError("--pick 格式为 句号:版本，例如 1:2。") from exc
        if not 1 <= i <= len(project["lines"]) or n < 1:
            raise ValueError("句号和版本号从 1 开始，不能超过工程范围。")
        selected[i] = n
    lines = []
    paths = set()
    count = 0
    for i, row in enumerate(project["lines"], 1):
        item = video.validate(row)
        seeds = row.get("variants", [])
        if (
            not isinstance(seeds, list)
            or len(seeds) > MAX_VARIANTS
            or any(type(s) is not int or not 0 <= s < 2**31 for s in seeds)
        ):
            raise ValueError(f"请检查第 {i} 句版本列表，每句最多六个整数种子。")
        seeds = list(dict.fromkeys(seeds))
        if item["seed"] not in seeds:
            seeds.insert(0, item["seed"])
        if len(seeds) > MAX_VARIANTS:
            raise ValueError("每句最多六版。")
        candidate = len(seeds)
        while len(seeds) < variants:
            val = (
                (item["seed"] + candidate * 104729) % 2**31
                if fixed_seed
                else secrets.randbits(31)
            )
            candidate += 1
            if val not in seeds:
                seeds.append(val)
        n = selected.get(i, seeds.index(item["seed"]) + 1)
        if n > len(seeds):
            raise ValueError(f"第 {i} 句没有第 {n} 版。")
        lines.append(dict(item, seed=seeds[n - 1], variants=seeds))
        count += len(seeds)
        paths.update(video.take_path(dict(item, seed=s)) for s in seeds)
    cached = sum(video.cached(p) for p in paths)
    return {
        **project,
        "lines": lines,
        "stats": {
            "lines": len(lines),
            "characters": sum(len(row["text"]) for row in lines),
            "takes": count,
            "unique": len(paths),
            "cached": cached,
            "pending": len(paths) - cached,
        },
    }


class RecoverableError(Exception):
    def __init__(self, message, draft, *, interrupted=False):
        self.draft = draft
        self.interrupted = interrupted
        super().__init__(message)


def save_draft(project):
    directory = video.VIDEO / "drafts"
    directory.mkdir(exist_ok=True, parents=True)
    draft = directory / (uuid4().hex + ".json")
    pending = draft.with_suffix(".part")
    try:
        pending.write_text(
            json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        pending.replace(draft)
    finally:
        pending.unlink(missing_ok=True)
    return str(draft)


def render(project, get_model, notify=lambda *args: None):
    lines, previews = [], []
    done = 0
    try:
        for row in project["lines"]:
            seeds = row["variants"]
            n = seeds.index(row["seed"]) + 1
            items = []
            for seed in seeds:
                done += 1
                notify("render", done, project["stats"]["takes"])
                items.append(video.ensure(dict(row, seed=seed), get_model))
            lines.append(dict(items[n - 1], variants=seeds))
            previews.append(
                {
                    "selected": n,
                    "files": [
                        str(video.TAKES / (item["take"] + ".wav")) for item in items
                    ],
                }
            )
        notify("mix", 1, 1)
        result = video.export(
            project["title"], lines, project["target"], project["precise"]
        )
    except (Exception, SystemExit, KeyboardInterrupt) as exc:
        # Include seeds for unrecorded lines too. Retry can re-use all good takes.
        interrupted = isinstance(exc, KeyboardInterrupt)
        message = "配音已停止，已完成的句子可复用。" if interrupted else str(exc)
        try:
            draft = save_draft(
                {**project, "target": None}
                if isinstance(exc, DurationError)
                else project
            )
        except OSError as error:
            draft = None
            message += f" 草稿保存失败，{error}"
        raise RecoverableError(message, draft, interrupted=interrupted) from exc
    base = video.VIDEO / result["id"]
    return {
        "id": result["id"],
        "duration": result["duration"],
        "previews": previews,
        "lufs": result["lufs"],
        "truePeakDb": result["truePeakDb"],
        "stats": project["stats"],
        "files": {p.name: str(p) for p in sorted(base.iterdir())},
    }


def output_file(path):
    path = Path(path).expanduser().absolute()
    name = {".wav": "voice.wav", ".mp3": "voice.mp3", ".zip": "video.zip"}.get(
        path.suffix.lower()
    )
    if not name:
        raise ValueError("--out 请选择 .wav、.mp3 或 .zip 文件名。")
    if path.exists() or path.is_symlink():
        raise ValueError(f"输出已存在，请更换文件名 {path}")
    return path, name


def copy_result(result, path, name):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as out:
        try:
            with Path(result["files"][name]).open("rb") as source:
                shutil.copyfileobj(source, out)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    result["output"] = str(path)
    return result
