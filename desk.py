"""Voice Studio's unified, loopback-only workspace. The offline launchers stay offline."""

import argparse
import json
import os
import re
import shutil
import subprocess
import webbrowser
from http.server import ThreadingHTTPServer
from uuid import uuid4

import numpy as np
import soundfile as sf

import studio
import video
from offline import MODEL, ROOT

CLOUD = ROOT / "audio/cloud"
PROVIDERS = {"volc": "VOLC_TTS_API_KEY", "silicon": "SILICONFLOW_API_KEY"}
SAMPLES = {
    "peach": ROOT / "audio/offline/peach.wav",
    "yuzu": ROOT / "audio/yuzu/warm.wav",
    "dacey": ROOT / "audio/offline/dacey.wav",
}
UI = {
    "/": "desk.html",
    "/desk.js": "desk.js",
    "/desk.css": "desk.css",
    "/single": "offline.html",
}


def history():
    items = []
    for base in (video.VIDEO, CLOUD):
        for path in base.glob("*/project.json"):
            uid = path.parent.name
            if (
                not re.fullmatch("[a-f0-9]{16}", uid)
                or path.is_symlink()
                or path.parent.is_symlink()
            ):
                continue
            try:
                data = json.loads(path.read_text())
                if base == CLOUD:
                    engine, voice = data["engine"], data["voice"]
                else:
                    engine, voice = "local", data["lines"][0]["voice"]
                items.append(
                    {
                        "id": uid,
                        "engine": engine,
                        "voice": voice,
                        "saved": int(path.stat().st_mtime * 1000),
                        "duration": data["duration"],
                        "title": data["title"],
                    }
                )
            except (OSError, IndexError, KeyError, ValueError, TypeError):
                continue
    return sorted(items, key=lambda row: -row["saved"])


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
            return self.reply(
                {
                    "history": history(),
                    **video.characters.catalog(),
                    "local": (MODEL / "model.safetensors").is_file(),
                    "keys": {k: bool(os.getenv(v)) for k, v in PROVIDERS.items()},
                    "samples": [k for k, p in SAMPLES.items() if p.is_file()],
                }
            )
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
        if match:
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

    def do_POST(self):
        if self.path != "/desk/cloud":
            return super().do_POST()
        host = self.server.host
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(403)
        if not studio.LOCK.acquire(blocking=False):
            return self.reply({"error": "还有任务在生成，请稍后再试。"}, status=409)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                return self.send_error(413)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not isinstance(body.get("engine"), str):
                return self.send_error(400)
            self.reply(cloud(body))
        except ValueError as e:
            self.reply({"error": str(e)}, status=400)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            self.reply(
                {"error": "未能保存云端音频，请检查网络和本机环境。"}, status=502
            )
        finally:
            studio.LOCK.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    options = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", options.port), Desk) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        url = "http://" + server.host + "/"
        print(url, flush=True)
        print(
            "Voice Studio 已启动，仅本机可访问。按 Control+C 退出并释放模型。",
            flush=True,
        )
        if not options.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
