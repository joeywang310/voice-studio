"""Local integration test harness. Writes generated projects only in a temporary folder."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from http.server import ThreadingHTTPServer

import desk
import studio
import video
import video_server

with tempfile.TemporaryDirectory(prefix="voice-studio-test-") as directory:
    video.characters.HOME = Path(directory) / "characters"
    video.VIDEO = video_server.VIDEO = Path(directory)
    video.TAKES = video_server.TAKES = Path(directory) / "takes"
    studio.OUT = Path(directory) / "offline"
    workbench = "--desk" in sys.argv
    if workbench:
        desk.CLOUD = Path(directory) / "cloud"
    try:
        with ThreadingHTTPServer(
            ("127.0.0.1", 0), desk.Desk if workbench else studio.Handler
        ) as server:
            server.host = "127.0.0.1:" + str(server.server_port)
            print(
                "http://" + server.host + ("/" if workbench else "/video"), flush=True
            )
            server.serve_forever()
    except KeyboardInterrupt:
        pass
