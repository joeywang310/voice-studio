"""Read-only local environment checks. Does not import MLX or download files."""

import importlib.util
import json
import os
import platform
import shutil
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version

import restore_model

from . import __version__
from .paths import DATA, DESIGN, MODEL, ROOT, SAMPLES


def model_status(path, verify=False):
    variant = path.name.split("1.7B-")[-1]
    missing = restore_model.missing(path, variant)
    damaged = []
    if verify and not missing:
        damaged = restore_model.damaged(path, variant)
    return {
        "name": path.name,
        "ready": not (missing or damaged),
        "missing": missing,
        "damaged": damaged,
        "verified": bool(verify and not missing and not damaged),
        "restore": ".venv/bin/python restore_model.py"
        + (" --design" if path == DESIGN else ""),
    }


def resources(verify):
    problems = []
    for path in SAMPLES.values():
        if not path.is_file():
            problems.append(str(path.relative_to(ROOT)))
    for directory in ("audio/yuzu", "audio/references", "adapters"):
        base = ROOT / directory
        try:
            if directory == "adapters":
                entries = json.loads((base / "report.json").read_text())["scores"]
                files = {
                    k + ".npz": entries[k]["sha256"]
                    for k in ("wonder", "spark", "hush", "tender")
                }
            else:
                files = {
                    item["file"]: item["sha256"]
                    for item in json.loads((base / "manifest.json").read_text())
                }
            for name, checksum in files.items():
                path = base / name
                if not path.is_file() or (
                    verify and sha256(path.read_bytes()).hexdigest() != checksum
                ):
                    problems.append(f"{directory}/{name}")
        except (KeyError, OSError, ValueError, TypeError):
            problems.append(directory)
    return problems


def check(verify=False):
    packages = {}
    for name in ("mlx", "mlx-audio", "numpy", "scipy", "soundfile", "imageio-ffmpeg"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    ffmpeg = False
    if importlib.util.find_spec("imageio_ffmpeg"):
        try:
            import imageio_ffmpeg

            ffmpeg = bool(shutil.which(imageio_ffmpeg.get_ffmpeg_exe()))
        except (RuntimeError, OSError, ImportError):
            pass
    base = model_status(MODEL, verify)
    design = model_status(DESIGN, verify)
    machine = platform.machine()
    system = platform.system()
    issues = resources(verify)
    storage = next(p for p in [DATA, *DATA.parents] if p.exists())
    writable = storage.is_dir() and os.access(storage, os.W_OK)
    runtime = system == "Darwin" and machine == "arm64" and all(packages.values())
    return {
        "version": __version__,
        "ready": runtime and base["ready"] and ffmpeg and writable and not issues,
        "system": system,
        "machine": machine,
        "python": platform.python_version(),
        "packages": packages,
        "ffmpeg": ffmpeg,
        "models": {"base": base, "design": design},
        "resourceIssues": issues,
        "data": str(DATA),
        "writable": writable,
        "freeGB": round(shutil.disk_usage(storage).free / 1024**3, 1),
    }
