"""A cancellable local creation task, independent of the lifetime of a browser tab."""

import base64
import io
import threading
import traceback
from uuid import uuid4

import characters

from . import creation, samples
from .compute import Busy, exclusive


class Cancelled(Exception):
    pass


def upload(encoded):
    # Never accept a browser-supplied file path. The UI converts media to PCM WAV.
    if not isinstance(encoded, str) or not 44 < len(encoded) <= 2_000_000:
        raise ValueError("缺少录音或录音过大。")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise ValueError("无法解析上传的录音。") from exc
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("请使用 WAV 录音。")
    return io.BytesIO(raw)


def recordings(clips):
    if (
        not isinstance(clips, list)
        or not samples.MIN_CLIPS <= len(clips) <= samples.MAX_CLIPS
    ):
        raise ValueError(f"请提供 {samples.MIN_CLIPS} 至 {samples.MAX_CLIPS} 段录音。")
    return [{"file": upload(c["audio"]), "text": c["text"]} for c in clips]


def request(body):
    person = {k: body.get(k) for k in ("name", "lang")}
    person["key"] = body.get("id")
    characters.identity(**person)
    kind = body.get("kind")
    if kind == "design":
        return person, {
            "text": body.get("text"),
            "design": body.get("design"),
            "seed": body.get("seed", 42),
        }
    if kind == "reference":
        return person, {
            "reference": upload(body.get("audio")),
            "text": body.get("text"),
        }
    if kind != "trained":
        raise ValueError("请选择有效的建档方式。")
    rows = recordings(body.get("clips"))
    return person, {"rows": rows, "epochs": body.get("epochs", samples.DEFAULT_EPOCHS)}


class CharacterJobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = {}
        self.stopping = False

    def status(self):
        with self.lock:
            return dict(self.state)

    def cancel(self, task):
        with self.lock:
            if self.state.get("task") != task or self.state.get("status") != "running":
                raise ValueError("任务已结束或不存在。")
            if self.state["stage"] == "save":
                raise ValueError("人物已进入保存阶段。")
            self.stopping = True
            self.state["stopping"] = True
            return dict(self.state)

    def _progress(self, stage, current, total, **extra):
        with self.lock:
            if self.stopping:
                raise Cancelled
            self.state.update(stage=stage, current=current, total=total, **extra)

    def _work(self, person, options, get_model, release):
        try:
            with exclusive():
                if "design" in options:
                    release()
                result = creation.create(
                    person, get_model=get_model, notify=self._progress, **options
                )
            finished = {"status": "done", "id": result["id"]}
        except Cancelled:
            finished = {"status": "cancelled"}
        except (ValueError, Busy) as exc:
            finished = {"status": "failed", "error": str(exc)}
        except (Exception, SystemExit):  # noqa: BLE001 - always complete worker state
            traceback.print_exc()
            finished = {
                "status": "failed",
                "error": "本机任务失败，请检查启动终端中的错误。",
            }
        with self.lock:
            self.state.update(finished)

    def start(self, body, get_model, release):
        person, options = request(body)
        with self.lock:
            if self.state.get("status") == "running":
                raise Busy("人物任务正在运行，请稍后再试。")
            self.stopping = False
            self.state = {
                "task": uuid4().hex,
                "status": "running",
                "stage": "check",
                "name": person["name"],
                "id": person["key"],
                "kind": body["kind"],
            }
            worker = threading.Thread(
                target=self._work,
                args=(person, options, get_model, release),
                name="voice-studio-character",
                daemon=True,
            )
            worker.start()
            return dict(self.state)
