"""Integration server. Every CLI and browser path points to temporary storage."""

import os
import sys
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def serve(directory):
    os.environ["VOICE_STUDIO_HOME"] = directory

    import desk
    import studio

    workbench = "--desk" in sys.argv
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), desk.Desk if workbench else studio.Handler
    ) as server:
        server.cloud_enabled = workbench and "--local" not in sys.argv
        server.host = "127.0.0.1:" + str(server.server_port)
        print("http://" + server.host + ("/" if workbench else "/video"), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="voice-studio-test-") as directory:
        serve(directory)
