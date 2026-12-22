"""Voice Studio's unified, loopback-only workspace. The offline launchers stay offline."""

import argparse
import base64
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from http.server import ThreadingHTTPServer
from typing import ClassVar
from uuid import uuid4

import numpy as np
import soundfile as sf

import studio
import video
from voice_studio import bundles, datasets
from voice_studio.diagnostics import check, model_status
from voice_studio.history import projects
from voice_studio.jobs import CharacterJobs, recordings
from voice_studio.paths import DATA, DESIGN, MODEL, ROOT, SAMPLES

CLOUD = DATA / "cloud"
PROVIDERS = {"volc": "VOLC_TTS_API_KEY", "silicon": "SILICONFLOW_API_KEY"}
JOBS = CharacterJobs()
UI = {
    "/": "desk.html",
    "/desk.js": "desk.js",
    "/desk.css": "desk.css",
    "/characters.js": "characters.js",
    "/characters.css": "characters.css",
    "/recording.js": "recording.js",
    "/playback.js": "playback.js",
    "/studio-ui.js": "studio-ui.js",
    "/single": "offline.html",
}


def cloud(body):
    engine = body.get("engine")
    if engine not in PROVIDERS or body.get("confirm") is not True:
        raise ValueError("请先确认云端合成。")
    # Pass only this provider's credential through stdin, never argv, files or logs.
    key = body.get("key") or os.getenv(PROVIDERS[engine], "")
    job = {k: body.get(k) for k in ("engine", "voice", "text", "tempo", "mood")}
    if (
        not isinstance(key, str)
        or not key.strip()
        or not key.isascii()
        or not key.isprintable()
    ):
        raise ValueError("请在接口设置中填写有效的 API Key。")
    if not shutil.which("node"):
        raise ValueError("使用云端需要 Node.js 22.13 或更高版本。")
    result = subprocess.run(
        ["node", str(ROOT / "src/cloud.mjs")],
        input=json.dumps({**job, "key": key.strip()}).encode(),
        capture_output=True,
        check=False,
        env={k: v for k, v in os.environ.items() if k not in PROVIDERS.values()},
        timeout=215,
    )
    if result.returncode:
        # Only known error codes cross the process boundary.
        messages = {
            2: "检查音色、语气与文案长度，云端单次最多 1000 字符。",
            3: "接口鉴权失败，请检查 API Key 和音色权限。",
            4: "额度不足或请求过于频繁，请检查账户用量，稍后再试。",
            5: "云端合成失败，请检查网络、模型权限和文本后重试。",
        }
        raise ValueError(
            messages.get(result.returncode, "云端进程启动失败，请检查 Node.js 版本。")
        )
    uid = uuid4().hex[:16]
    stage = CLOUD / ("." + uid)
    stage.mkdir(parents=True)
    try:
        mp3 = stage / "voice.mp3"
        mp3.write_bytes(result.stdout)
        samples, rate = sf.read(mp3, dtype="float32")
        if len(samples) < rate / 10 or not np.isfinite(samples).all():
            raise ValueError("返回的音频无效。")
        sf.write(stage / "voice.wav", samples, rate, subtype="PCM_24")
        title = job["text"].strip().splitlines()[0][:32]
        meta = dict(**job, title=title, duration=round(len(samples) / rate, 3))
        (stage / "project.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2)
        )
        stage.rename(CLOUD / uid)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return {"id": uid}


class Desk(studio.Handler):
    workbench = True
    limits: ClassVar = {
        **studio.Handler.limits,
        "/desk/cloud": 16384,
        "/desk/unpack": 18 * 1024**2,
        "/desk/dataset/export": 25 * 1024**2,
        "/desk/dataset/import": 25 * 1024**2,
        "/desk/characters": 25 * 1024**2,
        "/desk/cancel": 256,
        "/desk/release": 256,
    }
    serialized = studio.Handler.serialized | {"/desk/release", "/desk/cloud"}

    @property
    def cloud_enabled(self):
        return getattr(self.server, "cloud_enabled", False)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send_error(403)
        path = self.path
        if path in UI:
            file = ROOT / "src" / UI[path]
            kind = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}[
                file.suffix
            ]
            return self.reply(file.read_bytes(), kind + "; charset=utf-8")
        if path == "/desk/info":
            catalog = video.characters.catalog()
            return self.reply(
                {
                    "history": projects(
                        video.VIDEO, CLOUD if self.cloud_enabled else None
                    ),
                    **catalog,
                    "local": model_status(MODEL)["ready"],
                    "design": model_status(DESIGN)["ready"],
                    "cloud": self.cloud_enabled,
                    "keys": {k: bool(os.getenv(v)) for k, v in PROVIDERS.items()}
                    if self.cloud_enabled
                    else {},
                    "samples": [k for k, p in SAMPLES.items() if p.is_file()]
                    + [
                        item["id"]
                        for item in catalog["items"]
                        if item["kind"] != "builtin"
                    ],
                    "job": JOBS.status(),
                }
            )
        match = re.fullmatch(r"/desk/pack/([a-z][a-z0-9_-]{0,39})\.zip", path)
        if match:
            try:
                return self.reply(bundles.pack(match[1]), "application/zip")
            except ValueError as exc:
                return self.reply({"error": str(exc)}, status=400)
        if path == "/desk/example":
            base = ROOT / "audio/yuzu"
            rows = json.loads((base / "manifest.json").read_text())
            return self.reply(
                {"clips": [{"id": row["id"], "text": row["text"]} for row in rows]}
            )
        if re.fullmatch(
            r"/desk/example/(warm|night|curious|adventure|gentle)\.wav", path
        ):
            file = ROOT / "audio/yuzu" / path.rsplit("/", 1)[1]
            if file.is_file() and not file.is_symlink():
                return self.send_file(file, "audio/wav")
            return self.send_error(404)
        if path == "/desk/job":
            return self.reply(JOBS.status())
        if path == "/desk/doctor":
            return self.reply({**check(), "loaded": studio.MODEL is not None})
        if path.startswith("/sample/"):
            file = SAMPLES.get(path[8:])
            if not file:
                try:
                    file = video.characters.profile(path[8:])[1]
                except ValueError:
                    return self.send_error(404)
            if file and file.is_file() and not file.is_symlink():
                return self.send_file(file, "audio/wav")
            return self.send_error(404)
        match = re.fullmatch(
            r"/cloud/([0-9a-f]{16})/(voice\.(?:mp3|wav)|project\.json)", path
        )
        if self.cloud_enabled and match:
            file = CLOUD / match[1] / match[2]
            if (
                file.is_file()
                and not file.is_symlink()
                and not file.parent.is_symlink()
            ):
                kind = {
                    ".wav": "audio/wav",
                    ".mp3": "audio/mpeg",
                    ".json": "application/json",
                }
                return self.send_file(file, kind[file.suffix])
            return self.send_error(404)
        return super().do_GET()

    def action(self, body):
        if self.path == "/desk/dataset/export":
            return datasets.pack(recordings(body.get("clips")))
        if self.path == "/desk/dataset/import":
            rows = datasets.unpack(base64.b64decode(body["bundle"], validate=True))
            return {
                "clips": [
                    {
                        "text": row["text"],
                        "audio": base64.b64encode(row["file"].read()).decode("ascii"),
                    }
                    for row in rows
                ]
            }
        if self.path == "/desk/unpack":
            raw = base64.b64decode(body["bundle"], validate=True)
            data = bundles.unpack(raw, key=body.get("id"), name=body.get("name"))
            return {"id": data["id"]}
        if self.path == "/desk/characters":
            return JOBS.start(body, studio.get_model, studio.release_model)
        if self.path == "/desk/cancel":
            return JOBS.cancel(body.get("task"))
        if self.path == "/desk/release":
            studio.release_model()
            return {"loaded": False}
        if self.path == "/desk/cloud":
            if not self.cloud_enabled:
                raise ValueError("当前仅启用了本地模型。")
            return cloud(body)
        return super().action(body)


def serve(port=0, no_browser=False, enable_cloud=False, *, json_output=False):
    if not 0 <= port <= 65535:
        raise ValueError("端口范围为 0 至 65535。")
    with ThreadingHTTPServer(("127.0.0.1", port), Desk) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.cloud_enabled = enable_cloud
        url = "http://" + server.host + "/"
        if json_output:
            print(json.dumps({"url": url, "cloud": enable_cloud}), flush=True)
        else:
            print(url, flush=True)
        print(
            "Voice Studio 已启动，仅本机可访问。按 Control+C 退出并释放模型。",
            file=sys.stderr,
            flush=True,
        )
        if not no_browser:
            webbrowser.open(url)
        try:
            # Keep the startup URL as the only stdout record, even after MLX loads.
            with contextlib.redirect_stdout(sys.stderr):
                server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--cloud", action="store_true")
    options = parser.parse_args()
    serve(options.port, options.no_browser, options.cloud)
