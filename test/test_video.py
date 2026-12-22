import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

import emotion
import mastering
import video
import video_server
from training.design import examples


class Narration(unittest.TestCase):
    def test_split_and_detect(self):
        rows = video.split_script(
            "咦？是雨吗？\n快看，一群小鹿！\n悄悄告诉你，我发现了它们的脚印。\n晚安，明天见。",
            "peach",
        )
        self.assertEqual(
            [row["mood"] for row in rows], ["wonder", "spark", "hush", "tender"]
        )
        self.assertTrue(all(row["strength"] for row in rows))
        rows = video.split_script("It costs 2.5 dollars. What do you think?", "dacey")
        self.assertEqual(
            [row["text"] for row in rows],
            ["It costs 2.5 dollars.", "What do you think?"],
        )
        self.assertTrue(all(row["strength"] == 0 for row in rows))
        script = "一条很长的旁白，" * 35 + "结束了。"
        rows = video.split_script(script, "yuzu")
        self.assertEqual("".join(row["text"] for row in rows), script)
        self.assertLessEqual(max(len(row["text"]) for row in rows), 42)
        for text in ("", "ab\n" * 81, "字" * 6001):
            with self.assertRaises(ValueError):
                video.split_script(text, "peach")

    def test_signature_and_validation(self):
        row = video.validate(
            {"text": "咦，去哪？", "voice": "peach", "mood": "wonder", "strength": 0.75}
        )
        sig = video.signature(row)
        self.assertEqual(sig, video.signature(dict(row, pause=1050, tempo=1.1)))
        for changes in (
            {"text": "换一句"},
            {"strength": 0.5},
            {"seed": 900},
            {"voice": "yuzu"},
        ):
            self.assertNotEqual(sig, video.signature(dict(row, **changes)))
        for changes in (
            {"text": "\n"},
            {"text": "88\r77"},
            {"pause": 3001},
            {"pause": 500.1},
            {"tempo": float("nan")},
            {"voice": "../peach"},
            {"seed": -1},
            {"mood": "../happy"},
            {"strength": float("inf")},
        ):
            with self.assertRaises(ValueError):
                video.validate(dict(row, **changes))

    def test_alignment(self):
        self.assertEqual(mastering.timestamp(3661112), "01:01:01,112")
        text = "今天，我们经过了很长很长的一条小路，终于在小河边找到了失散的伙伴。"
        x = np.ones(240000, np.float32) * 0.2
        x[129600:148800] = 0
        captions = mastering.cues(x, text, 150)
        self.assertGreater(len(captions), 1)
        self.assertEqual("".join(t for _, _, t in captions), text)
        self.assertEqual(captions[-1][1], 5150)
        self.assertTrue(all(a < b for a, b, _ in captions))

    def test_mix_and_resume(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(video, "VIDEO", Path(d)),
            patch.object(video, "TAKES", Path(d) / "takes"),
        ):

            def fake(model, text, voice, style, out, **kw):
                sf.write(out, 0.34 * np.sin(np.arange(24000) * 0.1), 24000)

            with patch.object(video, "render", side_effect=fake) as op:
                a = video.ensure({"voice": "peach", "text": "晚安。"}, lambda: None)
                b = video.ensure(dict(a, pause=1000), lambda: None)
                self.assertEqual(a["take"], b["take"])
                self.assertEqual(op.call_count, 1)
                with self.assertRaises(ValueError):
                    video.export("test", [dict(a, text="stale")])
                r = video.export("名字 / 不作路径", [b, a])
                self.assertEqual(
                    r["lines"][1]["startMs"] - r["lines"][0]["endMs"], 1000
                )
                folder = Path(d) / r["id"]
                info = sf.info(folder / "voice.wav")
                self.assertEqual(
                    (info.samplerate, info.channels, info.subtype), (48000, 1, "PCM_24")
                )
                self.assertTrue(
                    abs(info.duration - sf.info(folder / "voice.mp3").duration) < 0.01
                )
                self.assertLess(r["truePeakDb"], 0)
                with zipfile.ZipFile(folder / "video.zip") as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(
                        set(z.namelist()),
                        {
                            "voice.wav",
                            "voice.mp3",
                            "lines.srt",
                            "captions.srt",
                            "project.json",
                        },
                    )
                    data = json.loads(z.read("project.json"))
                    self.assertEqual(
                        video_server.restore(data["title"], data["lines"])["lines"],
                        [b, a],
                    )
                video.take_path(video.validate(b)).unlink()
                self.assertNotIn("take", video_server.restore("test", [a])["lines"][0])
                self.assertEqual(op.call_count, 1)

    def test_isolation(self):
        report = emotion.report()
        train = [r["text"] for r in examples() if r["set"] == "train"]
        valid = [r["text"] for r in examples() if r["set"] == "valid"]
        test = json.loads((video.ROOT / "examples/nexus-video.json").read_text())
        self.assertEqual((len(set(train)), len(set(valid))), (64, 16))
        self.assertFalse(set(train) & set(valid))
        self.assertFalse((set(train) | set(valid)) & {r["text"] for r in test["lines"]})
        for mood, score in report["scores"].items():
            path = emotion.ADAPTERS / (mood + ".npz")
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(), score["sha256"]
            )
            with np.load(path, allow_pickle=False) as f:
                self.assertEqual(sum(f[k].size for k in f.files), score["parameters"])
                self.assertTrue(np.any(f["up"] != 0))
                self.assertTrue(np.isfinite(f["up"]).all())
                self.assertLess(score["after"], score["before"])


if __name__ == "__main__":
    unittest.main()
