import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

import characters
import narrate
import video


class Agent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(video, "VIDEO", self.root))
        self.enterContext(patch.object(video, "TAKES", self.root / "takes"))
        self.enterContext(patch.object(characters, "HOME", self.root / "characters"))
        self.enterContext(patch.object(narrate, "model", return_value=None))

        def fake(model, text, voice, style, out, **kw):
            sf.write(out, 0.25 * np.sin(np.arange(24000) * 0.15), 24000)

        self.op = self.enterContext(patch.object(video, "render", side_effect=fake))

    def cli(self, *args):
        with patch.object(sys, "argv", ["voice", *args]):
            return narrate.main(narrate.arguments())

    def test_cast_and_reuse(self):
        wav = self.root / "demo.wav"
        sf.write(wav, 0.2 * np.sin(np.arange(24000) * 0.1), 24000)
        args = ["--name", "旁白", "--reference", str(wav), "--text", "早上好"]
        self.cli("add", "host", *args)
        for key in ("host", "../x", "dacey"):
            with self.assertRaises(ValueError):
                self.cli("add", key, *args)
        self.assertIn("host", self.cli("voices")["voices"])
        script = {
            "lines": [
                {"voice": "host", "text": "风停了。"},
                {"voice": "dacey", "text": "Hello!"},
            ]
        }
        with patch.object(sys, "stdin", io.StringIO(json.dumps(script))):
            a = self.cli(
                "render", "--project", "-", "--variants", "3", "--target", "2.5"
            )
        self.assertEqual(self.op.call_count, 6)
        b = self.cli(
            "render",
            "--project",
            a["files"]["project.json"],
            "--pick",
            "1:3",
            "--target",
            "2.2",
        )
        self.assertEqual(self.op.call_count, 6)
        self.assertEqual(sf.info(b["files"]["voice.wav"]).frames, 105600)
        self.assertEqual(b["previews"][0]["selected"], 3)
        self.assertEqual(b["previews"][0]["files"], a["previews"][0]["files"])
        self.assertEqual(
            Path(b["files"]["captions.srt"]).read_bytes(),
            Path(b["files"]["lines.srt"]).read_bytes(),
        )
        lines = json.loads(Path(b["files"]["project.json"]).read_text())["lines"]
        self.assertEqual(lines[0]["take"], Path(a["previews"][0]["files"][2]).stem)
        self.assertLessEqual(lines[0]["endMs"], lines[1]["startMs"])
        self.assertLessEqual(lines[1]["endMs"], 2200)

    def test_recovery(self):
        for t in ("0.5", "60"):
            error = io.StringIO()
            with (
                self.assertRaises(narrate.DraftSaved),
                contextlib.redirect_stderr(error),
            ):
                self.cli(
                    "render",
                    "--text",
                    "小鸟飞过高高的山峰，终于看到了它日思夜想的故乡。",
                    "--target",
                    t,
                )
            draft = json.loads(error.getvalue())["draft"]
            output = self.cli("render", "--project", draft, "--no-target")
            self.assertEqual(len(output["previews"]), 2)
        self.assertEqual(self.op.call_count, 4)
