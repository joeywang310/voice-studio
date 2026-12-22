"""Loopback-only UI. Only this process can render. No cloud engine or credentials."""

import argparse
import json
import re
import secrets
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import video_server
from emotion import MOODS
from offline import REFERENCES, ROOT, load, render

OUT = ROOT / "audio/offline"
LOCK = threading.Lock()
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


class Handler(BaseHTTPRequestHandler):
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
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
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
        video_route = self.path in (
            "/video/take",
            "/video/export",
            "/video/split",
            "/video/restore",
            "/video/character",
            "/video/segment",
        )
        if (
            (not video_route and self.path != "/generate")
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= (524288 if video_route else 8192):
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise TypeError
            if video_route:
                need_lock = self.path in ("/video/take", "/video/export")
                if need_lock and not LOCK.acquire(blocking=False):
                    return self.reply(
                        {"error": "已有任务正在配音，请稍后再试。"}, status=409
                    )
                try:
                    result = video_server.action(self.path, body, get_model)
                except (ValueError, TypeError, KeyError, AttributeError) as e:
                    return self.reply(
                        {
                            "error": str(e)
                            if isinstance(e, ValueError)
                            else "请检查配音参数。"
                        },
                        status=400,
                    )
                except (Exception, SystemExit):  # noqa: BLE001 -- contain model failures in the request
                    traceback.print_exc()
                    return self.reply(
                        {
                            "error": "本地处理失败，请查看启动窗口。已生成的句子仍可使用。"
                        },
                        status=500,
                    )
                finally:
                    if need_lock:
                        LOCK.release()
                return self.reply(result)
            voice, style = body["voice"], body["style"]
            mood = body.get("mood", "natural")
            if mood not in MOODS or (voice != "peach" and mood != "natural"):
                raise ValueError
            text = body["text"].strip()
            if (
                voice not in ("peach", "dacey")
                or style not in STYLES
                or not 0 < len(text) <= 480
                or "\n" in text
            ):
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.reply(
                {"error": "请选择音色，并输入一行 1 至 480 字符的台词。"}, status=400
            )
        if not LOCK.acquire(blocking=False):
            return self.reply({"error": "上一条还在制作，请稍后再试。"}, status=409)
        try:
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
        except (Exception, SystemExit):  # noqa: BLE001 -- contain model failures in the request
            traceback.print_exc()
            return self.reply(
                {"error": "本地生成失败，请查看启动窗口或换一段较短的文字。"},
                status=500,
            )
        finally:
            LOCK.release()
        self.reply({"file": "/out/" + filename})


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
