"""Portable project and audio backup. No credentials, raw logs or model downloads."""

import re
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent
patterns = (
    "*.md",
    "*.txt",
    "*.py",
    "voice",
    "voice_studio/*.py",
    "audio/characters/*/profile.json",
    "audio/characters/*/speaker.npy",
    "audio/video/drafts/*.json",
    "*.command",
    ".gitignore",
    "package.json",
    "package-lock.json",
    "voices.json",
    "cli.mjs",
    "src/*.mjs",
    "src/*.js",
    "src/*.css",
    "src/*.html",
    "examples/*.json",
    "examples/*.py",
    "examples/*.txt",
    "test/*.py",
    "test/*.mjs",
    "training/*.py",
    "training/*.json",
    "training/*.md",
    "adapters/*.npz",
    "adapters/report.json",
    ".cache/emotion/performances/*.wav",
    "audio/*/*.json",
    "audio/*/*.html",
    "audio/*/*/*.mp3",
    "audio/*/*/*.wav",
    "audio/*/*/*.srt",
    "audio/*/*/project.json",
    "audio/video/*/video.zip",
    "audio/yuzu/*.wav",
    "audio/offline/*.wav",
    "audio/offline/*.mp3",
    "audio/offline/*.srt",
)


def backup():
    archive = root / (
        "voice-studio-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".zip"
    )
    files = {p for pattern in patterns for p in root.glob(pattern)}
    for path in (root / ".cache").glob("*"):
        if re.fullmatch(r"[0-9a-f]{64}\.(json|wav|mp3)", path.name):
            files.add(path)
    with ZipFile(archive, "x", ZIP_DEFLATED, compresslevel=3) as out:
        for path in sorted(files):
            if (
                not any(
                    part.startswith(".") and part != ".cache"
                    for part in path.relative_to(root).parts[:-1]
                )
                and path.is_file()
                and path.resolve() == path
                and not path.name.endswith(".part.wav")
            ):
                out.write(path, Path("voice-studio") / path.relative_to(root))
    with ZipFile(archive) as z:
        if z.testzip():
            raise ValueError("备份校验失败")
    print(archive)


if __name__ == "__main__":
    backup()
