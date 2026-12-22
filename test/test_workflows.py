"""Exercise local storage, validation, CLI interoperability and failure recovery.

All generated audio is a test tone written to a temporary workspace. Real MLX
training and inference are exercised separately by test/characters.mjs.
"""

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

import backup
import characters
import narrate
import video
import video_server
from voice_studio import (
    batch,
    bundles,
    creation,
    datasets,
    history,
    jobs,
    projects,
    samples,
)
from voice_studio.compute import exclusive
from voice_studio.paths import MODEL, ROOT
from voice_studio.speaker import DIMENSION, FORMAT


def write_tone(
    path, *, rate=24000, channels=1, frequency=320, seconds=1, amplitude=0.25
):
    tone = amplitude * np.sin(
        np.arange(int(rate * seconds)) * (2 * np.pi * frequency / rate)
    )
    sf.write(path, np.column_stack([tone] * channels), rate)


def fake_render(model, text, voice, style, out, **settings):
    write_tone(out)


def archive_bytes(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return stream.getvalue()


class Workspace(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(characters, "HOME", self.root / "characters"))
        self.enterContext(patch.object(video, "VIDEO", self.root / "video"))
        self.enterContext(patch.object(video, "TAKES", video.VIDEO / "takes"))
        self.enterContext(patch.object(history, "DATA", self.root))
        self.person = {"key": "wind", "name": "风声", "lang": "chinese"}
        self.rows = []
        for i, freq in enumerate((335, 450, 660)):
            path = self.root / f"音轨 {i}.wav"
            write_tone(path, rate=44100, channels=2, frequency=freq)
            self.rows.append({"file": path, "text": f"第{i + 1}句"})

    def invoke(self, *args, stdin=None, expected=0):
        result = subprocess.run(
            [str(ROOT / "voice"), *args],
            text=True,
            capture_output=True,
            cwd=self.root,
            env={**os.environ, "VOICE_STUDIO_HOME": str(self.root)},
            input=stdin,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected:
            self.assertEqual(result.stdout, "")
            return json.loads(result.stderr.splitlines()[-1])
        self.assertEqual(len(result.stdout.splitlines()), 1, result.stdout[:300])
        return json.loads(result.stdout)

    def train(self):
        def mock_fit(model, clips, lang, epochs, notify):
            return np.ones((1, DIMENSION), np.float32) * 0.1, {
                "format": FORMAT,
                "model": MODEL.name,
                "parameters": DIMENSION,
                "before": 1.5,
                "after": 1.25,
                "validationLoss": [1.4, 1.25],
                "bestEpoch": 1,
                "epochs": 1,
                "clips": samples.describe(clips),
            }

        with patch("training.speaker.fit", side_effect=mock_fit):
            return creation.create(
                self.person, rows=self.rows, epochs=1, get_model=object
            )


class Inputs(Workspace):
    def test_training_archive_is_portable_and_ordered(self):
        manifest = [dict(row, file=row["file"].name) for row in self.rows]
        result = self.invoke(
            "dataset", "-", "--out", "train-set.zip", stdin=json.dumps(manifest)
        )
        contents = Path(result["output"]).read_bytes()
        restored = datasets.unpack(contents)
        self.assertEqual(
            [row["text"] for row in restored], [row["text"] for row in self.rows]
        )
        original = samples.dataset(self.rows)
        normalized = samples.dataset(restored)
        for a, b in zip(original, normalized, strict=True):
            np.testing.assert_array_equal(a.audio, b.audio)
        with zipfile.ZipFile(io.BytesIO(contents)) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        self.assertEqual(set(files), {"clips.json", "01.wav", "02.wav", "03.wav"})
        for bad in (
            {"../01.wav": b"data"},
            {"clips.json": b"null"},
            {"01.wav": b"0" * 721000},
            {"clips.json": json.dumps(manifest)},
        ):
            with self.assertRaises(ValueError):
                datasets.unpack(archive_bytes({**files, **bad}))
        self.assertFalse(characters.HOME.exists())

    def test_pcm_dry_run(self):
        loader = Mock(side_effect=AssertionError("Model must remain unloaded"))
        report = creation.create(
            self.person, rows=self.rows, epochs=3, dry_run=True, get_model=loader
        )
        loader.assert_not_called()
        self.assertFalse(characters.HOME.exists())
        self.assertEqual(
            [x["role"] for x in report["clips"]], ["reference", "train", "validation"]
        )
        self.assertEqual(report["clips"][0]["rate"], 44100)
        sample = creation.create(
            self.person, reference=self.rows[0]["file"], text="你好。"
        )
        info = sf.info(sample["sample"])
        self.assertEqual(
            (info.channels, info.frames, info.samplerate, info.subtype),
            (1, 24000, 24000, "PCM_16"),
        )
        with self.assertRaisesRegex(ValueError, "已存在"):
            creation.create(self.person, rows=self.rows, get_model=loader)
        with self.assertRaisesRegex(ValueError, "重复"):
            samples.dataset(
                [*self.rows, {"file": sample["sample"], "text": "不同的文字"}]
            )

    def test_invalid_recordings_transcripts_and_limits(self):
        for rows in (
            self.rows[:2],
            self.rows * 9,
            [*self.rows[:2], {}],
            [*self.rows[:2], dict(self.rows[-1], text="one\ntwo")],
        ):
            with self.assertRaises(ValueError):
                samples.dataset(rows)
        for epochs in (-1, 0, True, 1.5, 13):
            with self.assertRaises(ValueError):
                samples.dataset(self.rows, epochs)
        path = self.root / "problem.wav"
        for args in (
            {"seconds": 0.2},
            {"seconds": 15.1},
            {"channels": 3},
            {"amplitude": 0},
            {"rate": 4000},
        ):
            write_tone(path, **args)
            with self.assertRaises(ValueError):
                samples.inspect(path, "test", maximum=15)
        sf.write(path, np.full(24000, np.nan), 24000, subtype="FLOAT")
        with self.assertRaises(ValueError):
            samples.inspect(path, "test")
        write_tone(path, rate=8000, amplitude=0.01)
        self.assertGreaterEqual(len(samples.inspect(path, "test").stats["warnings"]), 2)
        for raw in ("/tmp/f.wav", "!?" * 128, "A" * 120, None):
            with self.assertRaises(ValueError):
                jobs.upload(raw)

    def test_cli_from_another_directory(self):
        spec = self.invoke("schema")
        self.assertTrue(spec["commands"]["render"]["arguments"]["--pick"]["repeatable"])
        self.assertEqual(self.invoke("doctor")["data"], str(self.root))
        manifest = [dict(row, file=row["file"].name) for row in self.rows]
        dataset = self.root / "samples.json"
        dataset.write_text(json.dumps(manifest), encoding="utf-8-sig")
        dry = self.invoke(
            "train", "wind", "--name", "风声", "--dataset", dataset.name, "--dry-run"
        )
        self.assertEqual(len(dry["clips"]), 3)
        self.assertFalse(characters.HOME.exists())
        self.invoke(
            "add",
            "wind",
            "--name",
            "风声",
            "--reference",
            manifest[0]["file"],
            "--text",
            "第一句",
        )
        self.assertIn("wind", self.invoke("voices")["voices"])
        plan = self.invoke(
            "plan",
            "--dialogue",
            "--file",
            "-",
            "--seed",
            "2147483647",
            "--variants",
            "2",
            stdin="wind：晴天。\ndacey: Hello.",
        )
        self.assertEqual([x["seed"] for x in plan["lines"]], [2147483647, 0])
        reused = self.invoke(
            "plan", "--project", "-", "--pick", "2:2", stdin=json.dumps(plan)
        )
        self.assertEqual(reused["lines"][1]["seed"], plan["lines"][1]["variants"][1])
        self.assertEqual(reused["stats"]["pending"], 4)
        self.assertEqual(self.invoke("history")["total"], 0)
        self.assertEqual(
            self.invoke("plan", "--file", "-", "--text", "x", expected=2)["code"],
            "usage",
        )
        self.assertEqual(
            self.invoke("plan", "--text", "no id", "--dialogue", expected=1)["code"],
            "invalid_input",
        )
        with exclusive():
            result = self.invoke("render", "--text", "正在忙。", expected=1)
            self.assertEqual(result["code"], "busy")
        self.assertFalse(video.VIDEO.exists())


class Profiles(Workspace):
    def test_old_reference_and_portable_voice(self):
        shutil.copytree(ROOT / "audio/characters/shenlin", characters.HOME / "shenlin")
        self.assertEqual(characters.info("shenlin")["kind"], "reference")
        self.assertEqual(
            bundles.unpack(bundles.pack("shenlin"), key="lin")["name"], "沈林"
        )
        self.train()
        line = video.validate({"voice": "wind", "text": "早上好"})
        self.assertNotEqual(
            video.signature(line),
            video.signature(video.validate(dict(line, referenceOnly=True))),
        )
        data = bundles.pack("wind")
        with self.assertRaisesRegex(ValueError, "已存在"):
            bundles.unpack(data)
        copied = bundles.unpack(data, key="breeze", name="微风")
        self.assertEqual(copied["name"], "微风")
        for name in ("sample.wav", "speaker.npy"):
            self.assertEqual(
                (characters.HOME / "wind" / name).read_bytes(),
                (characters.HOME / "breeze" / name).read_bytes(),
            )
        bad = characters.HOME / "wind/speaker.npy"
        bad.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "向量"):
            video.validate(line)
        catalog = characters.catalog()
        self.assertIn("breeze", catalog["voices"])
        self.assertNotIn("wind", catalog["voices"])
        self.assertEqual(len(catalog["errors"]), 1)

    def test_bad_bundles_are_not_installed(self):
        self.train()
        profile, raw = characters.files("wind")
        weights = io.BytesIO()
        np.save(weights, np.ones((1, 16), np.float32))
        profile["training"]["sha256"] = hashlib.sha256(weights.getvalue()).hexdigest()
        for bundle in (
            b"broken",
            archive_bytes({**raw, "../outside": b"bad"}),
            archive_bytes({**raw, "sample.wav": b"bad"}),
            archive_bytes({**raw, "speaker.npy": b"wrong checksum"}),
            archive_bytes(
                {
                    **raw,
                    "profile.json": json.dumps(profile),
                    "speaker.npy": weights.getvalue(),
                }
            ),
        ):
            with self.assertRaises(ValueError):
                bundles.unpack(bundle, key="new")
        self.assertEqual(list(characters.HOME.iterdir()), [characters.HOME / "wind"])
        self.assertFalse((self.root / "outside").exists())

    def test_backup_includes_weights_not_links_or_secrets(self):
        self.train()
        root = self.root / "backup"
        shutil.copytree(characters.HOME, root / "audio/characters")
        (root / ".env").write_text("skip")
        (root / "secret.py").symlink_to(root / ".env")
        (root / "audio/characters/.new-x").mkdir()
        (root / "audio/characters/.new-x/profile.json").write_text("{}")
        with (
            patch.object(backup, "root", root),
            contextlib.redirect_stdout(io.StringIO()) as log,
        ):
            backup.backup()
        with zipfile.ZipFile(log.getvalue().strip()) as archive:
            self.assertEqual(
                set(archive.namelist()),
                {
                    "voice-studio/audio/characters/wind/" + name
                    for name in characters.FILE_LIMITS
                },
            )


class Recovery(Workspace):
    def test_separate_reading_preserves_subtitles_and_cache(self):
        line = {
            "voice": "yuzu",
            "text": "今天是2026年12月22日，沿着这条山间小路往前走，一直走到小河边。",
            "spokenText": "今天是二零二六年十二月二十二日，沿着这条山间小路往前走，一直走到小河边。",
        }
        plan = projects.plan(projects.prepare(project={"lines": [line]}))
        self.assertEqual(plan["stats"]["lines"], 1)
        with patch.object(video, "render", side_effect=fake_render) as op:
            result = projects.render(plan, object)
        self.assertEqual(op.call_args.args[1], line["spokenText"])
        self.assertIn(line["text"], Path(result["files"]["captions.srt"]).read_text())
        original = json.loads(Path(result["files"]["project.json"]).read_text())[
            "lines"
        ][0]
        self.assertEqual(original["spokenText"], line["spokenText"])
        changed = video.validate(dict(line, text="12 月 22 日"))
        self.assertEqual(video.take_path(changed).stem, original["take"])
        video_server.action(
            "/video/character", {"id": "date", "name": "日期", "line": original}, object
        )
        self.assertEqual(characters.info("date")["text"], line["spokenText"])
        for bad in ("", None, "a\nb", "long" * 61):
            with self.assertRaises(ValueError):
                video.validate(dict(line, spokenText=bad))

    def test_interrupt_and_restore(self):
        def interrupt(model, text, *args, **kwargs):
            if text == "晚安。":
                raise KeyboardInterrupt
            fake_render(model, text, *args, **kwargs)

        args = ["voice", "render", "--text", "早安。\n晚安。", "--target", "2.6"]
        with (
            patch.object(sys, "argv", args),
            patch.object(video, "render", side_effect=interrupt),
            patch.object(narrate, "model", return_value=None),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            self.assertEqual(narrate.entry(), 130)
        problem = json.loads(err.getvalue().splitlines()[-1])
        self.assertEqual(problem["code"], "interrupted")
        draft = json.loads(Path(problem["draft"]).read_text())
        self.assertEqual(draft["target"], 2.6)
        plan = projects.plan(projects.prepare(project=draft))
        self.assertEqual(plan["stats"]["cached"], 1)
        with patch.object(video, "render", side_effect=fake_render) as op:
            result = projects.render(plan, object)
        self.assertEqual(op.call_count, 1)
        self.assertEqual(
            history.recent(1)["projects"][0]["project"], result["files"]["project.json"]
        )
        self.assertEqual(sf.info(result["files"]["voice.wav"]).frames, 124800)
        self.assertFalse(list(video.TAKES.glob("*.part.wav")))

    def test_invalid_take_and_draft_write_failure(self):
        plan = projects.plan(projects.prepare(script="早安。"))
        line = video.validate(plan["lines"][0])
        path = video.take_path(line)
        video.TAKES.mkdir(parents=True)
        path.write_bytes(b"not a wav")
        self.assertFalse(video.cached(path))
        with (
            patch.object(video, "render"),
            patch.object(projects, "save_draft", side_effect=OSError("disk full")),
            self.assertRaisesRegex(
                projects.RecoverableError, "录音格式.*disk full"
            ) as err,
        ):
            projects.render(plan, object)
        self.assertIsNone(err.exception.draft)
        self.assertFalse(video.cached(path))
        with patch.object(video, "render", side_effect=fake_render):
            video.ensure(line, object)
        self.assertTrue(video.cached(path))

    def test_project_limits_and_malformed_inputs(self):
        line = {"text": "风" * 240, "voice": "yuzu"}
        with self.assertRaisesRegex(ValueError, "6000"):
            video_server.restore("过长", [line] * 26)
        for bad in (
            {"referenceOnly": "yes"},
            {"seed": True},
            {"pause": 1.1},
            {"mood": "fake"},
        ):
            with self.assertRaises(ValueError):
                video.validate({**line, **bad})
        for data in (None, [], {"lines": False}, {"lines": [{"voice": "yuzu"}]}):
            with self.assertRaises(ValueError):
                projects.prepare(project=data)
        for text in ("unknown：你好", "yuzu：", "hello", "yuzu: one\nmissing label"):
            with self.assertRaises(ValueError):
                projects.prepare(script=text, dialogue=True)

    def test_batch_interruption_reuse_and_collision(self):
        dest = self.root / "exports"
        rows = [
            {"id": "line1", "voice": "yuzu", "text": "早安。"},
            {"id": "line2", "voice": "dacey", "text": "Night."},
        ]
        stats = batch.run(rows, object, dry_run=True)
        self.assertEqual(
            stats["stats"], {"clips": 2, "unique": 2, "cached": 0, "pending": 2}
        )
        for bad in (
            dict(rows[0], id="LINE1"),
            dict(rows[0], id="../bad"),
            dict(rows[0], typo=True),
        ):
            with self.assertRaises(ValueError):
                batch.run([rows[0], bad], object, destination=dest)
        self.assertFalse(dest.exists())

        def interrupt(model, text, voice, *args, **kwargs):
            if voice == "dacey":
                raise KeyboardInterrupt
            fake_render(model, text, voice, *args, **kwargs)

        with (
            patch.object(video, "render", side_effect=interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            batch.run(rows, object, destination=dest)
        self.assertFalse(dest.exists())
        self.assertFalse(list(dest.parent.glob(".voice-*")))
        self.assertEqual(batch.run(rows, object, dry_run=True)["stats"]["cached"], 1)
        with patch.object(video, "render", side_effect=fake_render) as op:
            for fmt in ("wav", "mp3"):
                folder = dest / fmt
                result = batch.run(rows, object, destination=folder, fmt=fmt)
                entries = json.loads(Path(result["manifest"]).read_text())
                for row in entries:
                    path = folder / row["file"]
                    self.assertEqual(sf.info(path).samplerate, 48000)
                    self.assertEqual(
                        hashlib.sha256(path.read_bytes()).hexdigest(), row["sha256"]
                    )
                with self.assertRaisesRegex(ValueError, "已存在"):
                    batch.run(rows, object, destination=folder, fmt=fmt)
        self.assertEqual(op.call_count, 1)
