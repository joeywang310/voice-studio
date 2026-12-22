"""One local creation workflow for CLI files and browser uploads."""

import tempfile
from pathlib import Path

import characters

from . import samples


def create(
    person,
    *,
    reference=None,
    design=None,
    text=None,
    seed=42,
    rows=None,
    epochs=samples.DEFAULT_EPOCHS,
    dry_run=False,
    get_model=None,
    notify=lambda *a, **kw: None,
):
    identity = characters.identity(**person)
    if sum(v is not None for v in (reference, design, rows)) != 1:
        raise ValueError("请选择参考录音、文字设计或多段训练中的一种。")
    if rows is not None:
        clips = samples.dataset(rows, epochs)
        if dry_run:
            return {**identity, "epochs": epochs, "clips": samples.describe(clips)}
        notify("load", 0, epochs)
        from training.speaker import fit

        vector, report = fit(get_model(), clips, identity["lang"], epochs, notify)
        notify("save", 1, 1)
        return characters.publish(
            identity, clips[0], "trained", vector=vector, report=report
        )
    if reference is not None:
        clip = samples.inspect(reference, text)
        notify("save", 1, 1)
        return characters.publish(identity, clip)
    text = samples.single_line(text)
    design = samples.single_line(design, "声音描述", 600)
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("seed 必须是 0 至 2147483647 的整数。")
    from tts_example import speak

    notify("design", 0, 1)
    with tempfile.TemporaryDirectory() as tmp:
        path = speak(
            text,
            instruct=design,
            lang=identity["lang"],
            seed=seed,
            out=Path(tmp) / "sample.wav",
        )
        notify("save", 1, 1)
        return characters.publish(
            identity,
            samples.inspect(path, text),
            "design",
            design={"instruction": design, "seed": seed},
        )
