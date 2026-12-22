"""Loopback-only UI. Only this process can render. No cloud engine or credentials."""

import argparse
import contextlib
import gc
import json
import re
import secrets
import sys
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import video_server
from emotion import MOODS
from offline import REFERENCES, ROOT, load, render
from voice_studio.compute import Busy, exclusive
from voice_studio.paths import DATA

OUT = DATA / "offline"
MODEL = None
STYLES = {
    "warm": "日常对话",
    "story": "讲故事",
    "curious": "好奇",
    "cheer": "鼓励",
    "calm": "轻柔",
    "explain": "讲解",
    "intro": "开场",
    "gentle": "耐心提示",
    "question": "提问",
    "neutral": "自然旁白",
    "numbers": "播报",
    "night": "睡前故事",
    "adventure": "探险",
    "guide": "步骤引导",
    "morning": "早晨问候",
    "science": "科普",
    "clean": "生活习惯",
    "help": "新手引导",
}


def get_model():
    global MODEL
    if MODEL is None:
        MODEL = load()
    return MODEL


def release_model():
    global MODEL
    MODEL = None
    gc.collect()
    if "mlx.core" in sys.modules:
        sys.modules["mlx.core"].clear_cache()


class Handler(BaseHTTPRequestHandler):
    workbench = False
    limits: ClassVar = {
        "/generate": 8192,
        **{
            "/video/" + route: 524288
            for route in ("take", "export", "split", "restore", "character", "segment")
        },
    }
    serialized: ClassVar = {"/video/take", "/video/export", "/generate"}

    def end_headers(self):
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def log_message(self, *args):
        pass

    def reply(self, data, mime="application/json", status=200):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, file, mime):
        size = file.stat().st_size
        start, end, status = 0, size - 1, 200
        value = self.headers.get("Range")
        if value:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
            if not match or not any(match.groups()):
                return self.send_error(416)
            lo, hi = match.groups()
            if len(lo) > 14 or len(hi) > 14:
                return self.send_error(416)
            if lo:
                start = int(lo)
                if hi:
                    end = min(end, int(hi))
            else:
                start = max(0, size - int(hi))
            if start > end:
                return self.send_error(416)
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with file.open("rb") as stream:
                stream.seek(start)
                while start <= end:
                    chunk = stream.read(min(65536, end - start + 1))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    start += len(chunk)
        except (ConnectionResetError, BrokenPipeError):
            return

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send_error(403)
        if self.path == "/favicon.ico":
            return self.reply(b"", "image/x-icon", 204)
        if self.path.startswith("/video"):
            return video_server.read(self)
        if self.path == "/":
            return self.reply(
                (ROOT / "src/offline.html").read_bytes(), "text/html; charset=utf-8"
            )
        if self.path == "/styles":
            return self.reply(STYLES)
        if re.fullmatch(r"/ref/(peach|dacey)/[a-z]+\.mp3", self.path):
            file = REFERENCES / self.path[5:]
            if file.is_file():
                return self.reply(file.read_bytes(), "audio/mpeg")
        if re.fullmatch(r"/out/(peach|dacey)-[a-z]+-[a-f0-9]{16}\.wav", self.path):
            file = OUT / self.path[5:]
            if file.is_file():
                return self.reply(file.read_bytes(), "audio/wav")
        self.send_error(404)

    def do_POST(self):
        host = self.server.host
        if (
            self.path not in self.limits
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= self.limits[self.path]:
                return self.reply({"error": "内容为空或超过大小限制。"}, status=413)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise TypeError
            with (
                exclusive()
                if self.path in self.serialized
                else contextlib.nullcontext()
            ):
                result = self.action(body)
        except Busy as exc:
            return self.reply({"error": str(exc)}, status=409)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "请检查输入参数。"
            return self.reply({"error": message}, status=400)
        except (Exception, SystemExit):  # noqa: BLE001 - keep the local HTTP server alive
            traceback.print_exc()
            return self.reply(
                {"error": "本地处理失败，请查看启动窗口。已完成的句子可继续使用。"},
                status=500,
            )
        if isinstance(result, bytes):
            return self.reply(result, "application/zip")
        return self.reply(result)

    def action(self, body):
        if self.path.startswith("/video/"):
            return video_server.action(self.path, body, get_model)
        voice, style = body["voice"], body["style"]
        mood = body.get("mood", "natural")
        text = body["text"].strip()
        if (
            voice not in ("peach", "dacey")
            or style not in STYLES
            or mood not in MOODS
            or (voice != "peach" and mood != "natural")
            or not 0 < len(text) <= 480
            or "\n" in text
        ):
            raise ValueError("请选择音色，并输入一行 1 至 480 字符的台词。")
        filename = f"{voice}-{style}-{secrets.token_hex(8)}.wav"
        render(
            get_model(),
            text,
            voice,
            style,
            OUT / filename,
            seed=secrets.randbelow(2**31),
            mood=mood,
            strength=0.75,
        )
        return {"file": "/out/" + filename}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--video", action="store_true")
    options = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.host = "127.0.0.1:" + str(server.server_port)
        url = "http://" + server.host + "/"
        if options.video:
            url += "video"
        print(url, flush=True)
        print("仅本机可访问。按 Control+C 退出并释放模型内存。", flush=True)
        if not options.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
