"""JSON CLI for local video narration."""

import argparse
import contextlib
import functools
import json
import secrets
import sys
from pathlib import Path
from uuid import uuid4

import characters
import offline
import video

model = functools.cache(offline.load)


def arguments():
    parser = argparse.ArgumentParser(
        description="Voice Studio · 本地旁白，结果输出 JSON"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("voices", help="列出人物")
    add = commands.add_parser("add", help="从录音或描述创建人物")
    add.add_argument("id")
    add.add_argument("--name", required=True)
    add.add_argument("--text", required=True, help="参考音频原文或设计样音的台词")
    add.add_argument("--lang", choices=["chinese", "english"], default="chinese")
    src = add.add_mutually_exclusive_group(required=True)
    src.add_argument("--reference", type=Path)
    src.add_argument("--design")
    run = commands.add_parser("render", help="生成旁白和剪辑包")
    src = run.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--file", help="UTF-8 文案，- 读 stdin")
    src.add_argument("--project", help="工程 JSON，- 读 stdin")
    run.add_argument("--voice", help="人物 ID，显式指定时覆盖全片")
    run.add_argument("--title")
    duration = run.add_mutually_exclusive_group()
    duration.add_argument("--target", type=float, help="目标秒数")
    duration.add_argument("--no-target", action="store_true", help="解除时长限制")
    run.add_argument("--precise", action=argparse.BooleanOptionalAction, default=None)
    run.add_argument("--variants", type=int, choices=range(1, 7), default=1)
    run.add_argument("--pick", action="append", default=[], metavar="LINE:VERSION")
    run.add_argument("--seed", type=int)
    return parser.parse_args()


def read(path):
    return (
        sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
    )


def render(a):
    project = {}
    if a.project:
        project = json.loads(read(a.project))
        rows = project["lines"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= video.MAX_LINES:
            raise ValueError("工程需包含 1 到 80 句")
        if a.voice:
            rows = [dict(row, voice=a.voice) for row in rows]
    else:
        rows = video.split_script(
            a.text if a.text is not None else read(a.file), a.voice or "yuzu"
        )
    precise = a.precise if a.precise is not None else project.get("precise", True)
    target = a.target if a.target is not None else project.get("target")
    if a.no_target:
        target = None
    if target is not None and (
        type(target) not in (int, float) or not 0.5 <= target <= 1800
    ):
        raise ValueError("目标秒数应为 0.5 至 1800")
    if type(precise) is not bool:
        raise ValueError("precise 需为布尔值")
    title = a.title or project.get("title", "未命名旁白")
    if precise:
        rows = video.segment(rows)
    picks = {}
    for pair in a.pick:
        i, n = map(int, pair.split(":"))
        if not 1 <= i <= len(rows) or n < 1:
            raise ValueError("句号与版本号从 1 开始")
        picks[i] = n
    plan = []
    for i, row in enumerate(rows, 1):
        item = video.validate(row)
        if a.seed is not None:
            if not 0 <= a.seed < 2**31:
                raise ValueError("seed 必须是 0 至 2147483647")
            item["seed"] = (a.seed + i - 1) % 2**31
        seeds = list(dict.fromkeys(row.get("variants", []) if a.seed is None else []))
        if item["seed"] not in seeds:
            seeds.insert(0, item["seed"])
        if len(seeds) > 6:
            raise ValueError("每句最多六版")
        while len(seeds) < a.variants:
            val = (
                (item["seed"] + len(seeds) * 104729) % 2**31
                if a.seed is not None
                else secrets.randbits(31)
            )
            if val not in seeds:
                seeds.append(val)
        n = picks.get(i, seeds.index(item["seed"]) + 1)
        if n > len(seeds):
            raise ValueError(f"第 {i} 句没有第 {n} 版")
        plan.append(([video.validate(dict(item, seed=s)) for s in seeds], n))
    selected, previews = [], []
    for variants, n in plan:
        items = [video.ensure(item, model) for item in variants]
        selected.append(dict(items[n - 1], variants=[item["seed"] for item in items]))
        previews.append(
            {
                "selected": n,
                "files": [str(video.TAKES / (item["take"] + ".wav")) for item in items],
            }
        )
    try:
        result = video.export(title, selected, target, precise)
    except ValueError as exc:
        draft = video.VIDEO / "drafts" / (uuid4().hex + ".json")
        draft.parent.mkdir(exist_ok=True, parents=True)
        draft.write_text(
            json.dumps(
                {"title": title, "lines": selected, "precise": precise},
                ensure_ascii=False,
                indent=2,
            )
        )
        print(
            json.dumps({"error": str(exc), "draft": str(draft)}, ensure_ascii=False),
            file=sys.stderr,
        )
        raise DraftSaved from exc
    base = video.VIDEO / result["id"]
    return {
        "id": result["id"],
        "duration": result["duration"],
        "previews": previews,
        "files": {p.name: str(p) for p in sorted(base.iterdir())},
    }


class DraftSaved(Exception):
    pass


def main(a):
    if a.command == "voices":
        return characters.catalog()
    if a.command == "add":
        if characters.folder(a.id).exists():
            raise ValueError("人物 ID 已存在")
        path = a.reference
        if a.design is not None:
            import tempfile

            from tts_example import speak

            with tempfile.TemporaryDirectory() as tmp:
                path = speak(
                    a.text, instruct=a.design, lang=a.lang, out=Path(tmp) / "sample.wav"
                )
                return characters.save(a.id, a.name, path, a.text, a.lang)
        return characters.save(a.id, a.name, path, a.text, a.lang)
    return render(a)


if __name__ == "__main__":
    args = arguments()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = main(args)
        print(json.dumps(result, ensure_ascii=False))
    except DraftSaved:
        sys.exit(1)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 -- structured CLI failure
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
