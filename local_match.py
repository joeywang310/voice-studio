"""Experimental offline macOS speech with reference-based pitch and EQ matching."""

import argparse
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.ndimage import gaussian_filter1d

RATE = 24000
ROOT = Path(__file__).resolve().parent
VOICES = {"peach": ("Tingting", 156), "dacey": ("Samantha", 148)}


def read(path):
    x, rate = sf.read(path, always_2d=True)
    x = x.mean(axis=1)
    return signal.resample_poly(x, RATE, rate) if rate != RATE else x


def pitch(x):
    # Normalized autocorrelation on energetic 50 ms frames.
    frames = np.lib.stride_tricks.sliding_window_view(x, 1200)[::240]
    frames = frames[np.mean(frames**2, axis=1) > np.mean(x**2) * 0.3]
    ac = np.fft.irfft(abs(np.fft.rfft(frames, n=2400)) ** 2)
    ac = ac[:, :240] / (ac[:, :1] + 1e-12)
    lag = 60 + ac[:, 60:].argmax(axis=1)
    voiced = lag[ac[np.arange(len(lag)), lag] > 0.42]
    if not len(voiced):
        raise ValueError("没有检测到稳定的有声段")
    return float(np.median(RATE / voiced))


def envelope(x):
    _, p = signal.welch(x, RATE, nperseg=1024)
    spectrum = 10 * np.log10(p + 1e-12)
    return gaussian_filter1d(spectrum - np.mean(spectrum[12:150]), 8)


def synthesize(voice, text):
    name, rate = VOICES[voice]
    ref = np.concatenate(
        [
            read(ROOT / "audio/references" / voice / (style + ".mp3"))
            for style in ("warm", "story", "gentle")
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "speech.wav"
        subprocess.run(
            [
                "/usr/bin/say",
                "-v",
                name,
                "-r",
                str(rate),
                "-o",
                str(wav),
                "--data-format=LEI16@24000",
                "-f",
                "-",
            ],
            input=text.encode(),
            check=True,
        )
        raw = read(wav)
    source, target = pitch(raw), pitch(ref)
    ratio = round(1000 * np.clip(target / source, 0.93, 1.13))
    x = signal.resample_poly(raw, 1000, ratio)
    hz = np.linspace(0, RATE / 2, 513)
    db = np.clip((envelope(ref) - envelope(x)) * 0.72, -6, 6)
    db *= np.interp(hz, [0, 160, 7000, 10000], [0, 1, 1, 0])
    eq = signal.firwin2(513, hz, 10 ** (db / 20), fs=RATE)
    out = signal.fftconvolve(x, eq, mode="same")
    print(f"{name} {source:.0f} Hz → {pitch(out):.0f} Hz (参考 {target:.0f} Hz)")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("voice", choices=VOICES)
    parser.add_argument("text")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not args.text.strip() or args.out.suffix.lower() != ".wav":
        parser.error("请提供非空台词和 WAV 路径")
    audio = synthesize(args.voice, args.text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("xb") as f:
        sf.write(f, audio * 0.88 / abs(audio).max(), RATE, format="WAV")
