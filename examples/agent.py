"""Run from any directory with Python 3.12. No Python client library required."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def voice(*args, payload=None):
    # Pass argv directly so punctuation, apostrophes and newlines remain data.
    proc = subprocess.run(
        [str(ROOT / "voice"), *args],
        input=json.dumps(payload, ensure_ascii=False) if payload is not None else None,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode:
        message = proc.stderr.strip().splitlines()
        raise RuntimeError(
            message[-1] if message else f"voice exited {proc.returncode}"
        )
    return json.loads(proc.stdout)


def main():
    env = voice("doctor")
    if not env["ready"]:
        raise SystemExit("请运行 ./voice doctor 检查本地模型和环境。")
    plan = voice(
        "plan",
        "--project",
        ROOT / "examples/dialogue.json",
        "--variants",
        "2",
        "--seed",
        "42",
    )
    # Keep the seed list in the plan. Repeating the second request reuses takes.
    result = voice("render", "--project", "-", "--pick", "1:2", payload=plan)
    print(json.dumps(result["files"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
