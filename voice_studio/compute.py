"""One MLX task at a time, including separate CLI and GUI processes on macOS."""

import fcntl
import threading
from contextlib import contextmanager

from .paths import ROOT

_LOCK = threading.Lock()


class Busy(RuntimeError):
    pass


@contextmanager
def exclusive():
    message = "已有本地任务正在运行，请等待当前任务结束后重试。"
    if not _LOCK.acquire(blocking=False):
        raise Busy(message)
    try:
        directory = ROOT / ".cache"
        directory.mkdir(exist_ok=True)
        with (directory / "voice.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Busy(message) from exc
            yield
    finally:
        _LOCK.release()
