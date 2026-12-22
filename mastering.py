"""Mix local takes onto one 48 kHz timeline and derive captions from the same clock."""

import json
import re
import subprocess
import zipfile

import imageio_ffmpeg
import numpy as np
import soundfile as sf

RATE = 48000
LIMITER = "alimiter=limit=0.81:attack=5:release=80:level=0:latency=1"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def run(args, data=None):
    return subprocess.run(
        [FFMPEG, "-hide_banner", "-nostdin", "-y", *args],
        input=data,
        capture_output=True,
        check=True,
    )


def levels(file):
    result = run(["-i", str(file), "-af", "ebur128=peak=true", "-f", "null", "-"])
    summary = result.stderr.decode(errors="replace").split("Summary:")[-1]
    return tuple(
        float(re.search(key + r":\s+([\d.\-]+)", summary).group(1))
        for key in ("I", "Peak")
    )


def frames(x):
    size = RATE // 100
    view = x[: len(x) // size * size].reshape(-1, size)
    return 10 * np.log10(1e-12 + np.mean(view**2, axis=1))


def ready(file, tempo):
    if not 0.80 <= tempo <= 1.20:
        raise ValueError("语速应在 0.8 到 1.2 之间")
    effects = ["highpass=f=55"]
    if tempo != 1:
        effects.append(f"atempo={tempo:.4f}")
    r = run(
        [
            "-loglevel",
            "error",
            "-i",
            str(file),
            "-af",
            ",".join(effects),
            "-ar",
            str(RATE),
            "-ac",
            "1",
            "-f",
            "f32le",
            "-",
        ]
    )
    x = np.frombuffer(r.stdout, dtype="<f4").copy()
    if len(x) < RATE // 10 or not np.isfinite(x).all() or np.max(np.abs(x)) < 0.003:
        raise ValueError("声音过短或无声，请重新生成这一句。")
    env = frames(x)
    ids = np.flatnonzero(env > max(-60, np.percentile(env, 95) - 38))
    if not len(ids):
        raise ValueError("无有效声音")
    # Preserve aspirated consonants. Only trim long silence beyond this guard.
    x = x[max(0, int(ids[0]) - 7) * 480 : (ids[-1] + 10) * 480]
    fade = np.linspace(0, 1, 240)
    x[:240] *= fade
    x[-240:] *= fade[::-1]
    loud, _ = levels(file)
    if loud < -45:
        loud = 10 * np.log10(np.mean(x**2) + 1e-10)
    gain = np.clip(-17.8 - loud, -12, 12)
    x *= 10 ** (gain / 20)
    return x


def parts(text):
    """Split subtitles at readable boundaries, preserving all script characters."""
    limit = 20 if re.search(r"[\u3400-\u9fff]", text) else 45
    groups = []
    while len(text) > limit:
        ends = [
            m.end()
            for m in re.finditer(r"[，。！；？、：…,.!?:;]|\s", text[:limit])
            if m.end() >= limit * 0.34
        ]
        cut = ends[-1] if ends else limit
        groups.append(text[:cut])
        text = text[cut:]
    if groups and len(text.strip()) < 3:
        groups[-1] += text
    elif text.strip():
        groups.append(text)
    return groups


def cues(x, text, offset):
    """Look for local minima near punctuation. Fall back to proportional timing."""
    chunks = parts(text)
    weights = [max(1, len(re.sub(r"\W", "", s))) for s in chunks]
    length = round(len(x) * 1000 / RATE)
    env = frames(x)
    marks = [0]
    minimum = min(520, length // (len(chunks) * 2))
    for n, frac in enumerate(np.cumsum(weights)[:-1] / sum(weights), 1):
        target = round(frac * length)
        lo = marks[-1] + minimum
        hi = length - minimum * (len(chunks) - n)
        target = min(hi, max(lo, target))
        zone = np.arange(
            max(0, (max(lo, target - 450) + 9) // 10),
            min(len(env), (min(hi, target + 450) // 10) + 1),
        )
        if len(zone):
            cost = np.maximum(env[zone], -52) + abs(zone * 10 - target) * 0.035
            target = int(zone[np.argmin(cost)] * 10)
        marks.append(target)
    marks.append(length)
    return [
        (offset + a, offset + b, s.strip()) for a, b, s in zip(marks, marks[1:], chunks)
    ]


def timestamp(n):
    sec, ms = divmod(int(n), 1000)
    minute, sec = divmod(sec, 60)
    hour, minute = divmod(minute, 60)
    return f"{hour:02}:{minute:02}:{sec:02},{ms:03}"


def write_caption(path, entries):
    path.write_text(
        "\n\n".join(
            f"{i}\n{timestamp(a)} --> {timestamp(b)}\n{txt}"
            for i, (a, b, txt) in enumerate(entries, 1)
        )
        + "\n",
        encoding="utf8",
    )


class DurationError(ValueError):
    """The requested duration cannot be reached without truncation or long silence."""


def fit(lines, paths, target):
    """Use actual atempo output lengths. Never truncate speech to fit a deadline."""
    if type(target) not in (float, int) or not 0.5 <= target <= 1800:
        raise ValueError("目标秒数应为 0.5 至 1800")
    budget = round(target * 1000) * 48 - 10560
    pauses = np.array([row["pause"] * 48 for row in lines], dtype=float)
    base = np.array([row["tempo"] for row in lines])
    speeds = base.copy()
    cache = {}

    def measure():
        for i, (p, speed) in enumerate(zip(paths, speeds)):
            if i not in cache or cache[i][0] != speed:
                cache[i] = (speed, ready(p, speed))
        return sum(len(a) for _, a in cache.values())

    length = measure()
    # Keep requested gaps where possible. Leave some slack for atempo rounding.
    if length > budget or length + pauses.sum() > budget + RATE * 0.03:
        ratio = length / max(budget - min(pauses.sum(), budget * 0.18), 1)
        speeds = np.clip(base * max(1, ratio), base, 1.2).round(4)
        length = measure()
        if length > budget:
            speeds[:] = 1.2
            length = measure()
        if length > budget:
            raise DurationError(
                f"目标过短，最快语速也需要约 {(length + 10560) / RATE:.3f} 秒，请删减文案或延长时长。"
            )
    elif length + pauses.sum() < budget - RATE * 0.03:
        speeds = np.clip(base * length / (budget - pauses.sum()), 0.8, base).round(4)
        length = measure()
        if length > budget:
            speeds = base
            length = measure()
    slack = budget - length
    if slack > pauses.sum() + len(lines) * RATE * 1.5:
        raise DurationError(
            f"目标过长，放慢后仍需补 {(slack - pauses.sum()) / RATE:.2f} 秒静音，请增加台词或缩短目标。"
        )
    if slack < pauses.sum():
        pauses *= slack / pauses.sum()
    else:
        pauses += (slack - pauses.sum()) / len(lines)
    gaps = np.diff(np.rint(np.r_[0, pauses.cumsum()]).astype(int))
    return [(cache[i][1], int(gaps[i]), float(speeds[i])) for i in range(len(lines))]


def master(
    folder,
    title,
    lines,
    paths,
    source="Voice Studio · 本地 AI 合成",
    bundle=True,
    target=None,
    precise=False,
):
    """Write fresh files into a private staging folder, never overwrite a take."""
    if not lines or len(lines) != len(paths):
        raise ValueError("需要完整的逐句配音。")
    folder.mkdir(parents=True, exist_ok=True)
    wav, mp3 = folder / "voice.wav", folder / "voice.mp3"
    fitted = fit(lines, paths, target) if target is not None else None
    cuts = []
    subtitles = []
    timeline = []
    with sf.SoundFile(
        folder / "mix.part",
        mode="w",
        format="WAV",
        subtype="FLOAT",
        samplerate=RATE,
        channels=1,
    ) as out:
        out.write(np.zeros(int(RATE * 0.12), dtype=np.float32))
        for i, (row, path) in enumerate(zip(lines, paths)):
            pause = int(row.get("pause", 300))
            if not 0 <= pause <= 3000:
                raise ValueError("停顿需在 0 到 3000 毫秒之间")
            speed = float(row.get("tempo", 1))
            if fitted:
                x, gap, speed = fitted[i]
            else:
                gap = 48 * pause
                x = ready(path, speed)
            start = round(out.tell() * 1000 / RATE)
            out.write(x)
            end = round(out.tell() * 1000 / RATE)
            text = row["text"]
            timeline.append(
                {
                    **row,
                    "actualTempo": speed,
                    "actualPauseMs": round(gap / 48, 3),
                    "startMs": start,
                    "endMs": end,
                }
            )
            entries = [(start, end, text)] if precise else cues(x, text, start)
            entries[-1] = (entries[-1][0], end, entries[-1][2])
            subtitles.extend(entries)
            cuts.append((start, end, text))
            out.write(np.zeros(gap, dtype=np.float32))
        out.write(np.zeros(4800, dtype=np.float32))
    meta = ["-metadata", "title=" + title, "-metadata", "artist=" + source]
    run(
        [
            "-loglevel",
            "error",
            "-i",
            str(folder / "mix.part"),
            "-af",
            LIMITER,
            "-ar",
            "48000",
            "-c:a",
            "pcm_s24le",
            *meta,
            str(wav),
        ]
    )
    (folder / "mix.part").unlink()
    run(
        [
            "-loglevel",
            "error",
            "-i",
            str(wav),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "160k",
            *meta,
            str(mp3),
        ]
    )
    write_caption(folder / "captions.srt", subtitles)
    write_caption(folder / "lines.srt", cuts)
    loud, peak = levels(wav)
    meta = {
        "title": title,
        "source": source,
        "target": target,
        "precise": precise,
        "sampleRate": RATE,
        "duration": round(sf.info(wav).duration, 3),
        "lufs": loud,
        "truePeakDb": peak,
        "lines": timeline,
    }
    (folder / "project.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
    )
    if bundle:
        with zipfile.ZipFile(
            folder / "video.zip", "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
        ) as z:
            for name in (
                "voice.wav",
                "voice.mp3",
                "captions.srt",
                "lines.srt",
                "project.json",
            ):
                z.write(folder / name, name)
    return meta
