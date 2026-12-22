"""CLI entry point. Successful jobs emit one JSON value on stdout."""

import contextlib
import functools
import json
import sys

from voice_studio.cli import arguments, read, schema
from voice_studio.compute import Busy, exclusive


@functools.cache
def model():
    from offline import load

    return load()


def progress(stage, current, total, **details):
    print(
        json.dumps(dict(stage=stage, current=current, total=total, **details)),
        file=sys.stderr,
        flush=True,
    )


class DraftSaved(Exception):
    def __init__(self, exit_code):
        self.exit_code = exit_code
        super().__init__(exit_code)


def render(a, notify):
    from voice_studio import projects

    prepared = projects.prepare(
        script=read(a.file) if a.file is not None else a.text,
        project=json.loads(read(a.project)) if a.project is not None else None,
        title=a.title,
        voice=a.voice,
        dialogue=a.dialogue,
        precise=a.precise,
        target=a.target,
        no_target=a.no_target,
        mood=a.mood,
        strength=a.strength,
        tempo=a.tempo,
        pause=a.pause,
        seed=a.seed,
        reference_only=a.reference_only,
    )
    plan = projects.plan(prepared, a.variants, a.pick, a.seed is not None)
    if a.command == "plan":
        return plan
    out = projects.output_file(a.out) if a.out else None
    try:
        with exclusive():
            result = projects.render(plan, model, notify)
    except projects.RecoverableError as exc:
        fail("interrupted" if exc.interrupted else "render", str(exc), draft=exc.draft)
        raise DraftSaved(130 if exc.interrupted else 1) from exc
    return projects.copy_result(result, *out) if out else result


def main(a, notify=lambda *a, **kw: None):
    if a.command == "schema":
        return schema()
    if a.command == "doctor":
        from voice_studio.diagnostics import check

        return check(a.verify)
    if a.command == "serve":
        import desk

        desk.serve(a.port, a.no_browser, a.cloud, json_output=True)
        return
    import characters

    if a.command == "voices":
        return characters.catalog()
    if a.command == "info":
        return characters.info(a.id)
    if a.command == "history":
        from voice_studio.history import recent

        return recent(a.limit)
    if a.command in ("pack", "unpack"):
        from voice_studio import bundles

        if a.command == "pack":
            return bundles.export(a.id, a.out)
        return bundles.restore(a.input, key=a.id, name=a.name)
    if a.command == "dataset":
        from voice_studio import datasets

        return datasets.export(datasets.load(a.input, read), a.out)
    if a.command in ("add", "train"):
        from voice_studio import creation, datasets

        person = {"key": a.id, "name": a.name, "lang": a.lang}
        if a.command == "add":
            if a.reference:
                return creation.create(
                    person, reference=a.reference.expanduser(), text=a.text
                )
            with exclusive():
                return creation.create(
                    person, design=a.design, text=a.text, seed=a.seed, notify=notify
                )
        rows = datasets.load(a.dataset, read)
        with contextlib.nullcontext() if a.dry_run else exclusive():
            return creation.create(
                person,
                rows=rows,
                epochs=a.epochs,
                dry_run=a.dry_run,
                get_model=model,
                notify=notify,
            )
    if a.command == "batch":
        from voice_studio.batch import run

        with contextlib.nullcontext() if a.dry_run else exclusive():
            return run(
                json.loads(read(a.input)),
                model,
                destination=a.out,
                fmt=a.format,
                dry_run=a.dry_run,
                notify=notify,
            )
    return render(a, notify)


def fail(code, message, **details):
    print(
        json.dumps({"code": code, "error": message, **details}, ensure_ascii=False),
        file=sys.stderr,
    )


def entry():
    args = arguments()
    try:
        if args.command == "serve":
            return main(args)
        with contextlib.redirect_stdout(sys.stderr):
            result = main(args, progress)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except DraftSaved as exc:
        return exc.exit_code
    except KeyboardInterrupt:
        fail("interrupted", "已停止，已完成的句子可从缓存复用。")
        return 130
    except Busy as exc:
        fail("busy", str(exc))
        return 1
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - structured CLI boundary
        fail(
            "invalid_input"
            if isinstance(exc, (ValueError, TypeError, FileNotFoundError))
            else "runtime",
            str(exc),
        )
        return 1


if __name__ == "__main__":
    sys.exit(entry())
