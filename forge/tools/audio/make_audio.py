"""
Builds most of Forge's sound effects from scratch. The music is made by
make_music.py. The button tap, correct, reward and game start sounds are
played live by sound.js.

Nothing here is sampled or downloaded: each note is calculated below, so the
app owns its audio outright and there is no licence to track.

    pip install numpy scipy        (ffmpeg must be on PATH)
    python make_audio.py           -> writes ../../frontend/app/audio/*.mp3
    python make_audio.py buy win   -> only those

Everything is in D major / B minor, so an effect never clashes with the music
playing under it (the live ones are older and in C). Keep that rule when adding
a sound.
"""

import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

SR = 44100
OUT = Path(__file__).resolve().parents[2] / "frontend" / "app" / "audio"

rng = np.random.default_rng(7)


# ── Building blocks ─────────────────────────────────────────────────────

NOTE = {"C": 0, "C#": 1, "D": 2, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "B": 11}


def hz(name):
    """'F#4' -> frequency."""
    midi = NOTE[name[:-1]] + 12 * (int(name[-1]) + 1)
    return 440.0 * 2 ** ((midi - 69) / 12)


def t_axis(seconds):
    return np.arange(int(seconds * SR)) / SR


def lowpass(x, freq, order=2):
    return sosfilt(butter(order, freq, "low", fs=SR, output="sos"), x)


def highpass(x, freq, order=2):
    return sosfilt(butter(order, freq, "high", fs=SR, output="sos"), x)


def bandpass(x, low, high, order=2):
    return sosfilt(butter(order, [low, high], "band", fs=SR, output="sos"), x)


def edges(x, attack=0.002, release=0.01):
    """Ramp both ends so nothing starts or stops with a click."""
    a, r = max(1, int(attack * SR)), max(1, int(release * SR))
    x = x.copy()
    x[:a] *= np.linspace(0, 1, a)
    x[-r:] *= np.linspace(1, 0, r)
    return x


def sweep(f0, f1, seconds, curve=1.0):
    """Phase of a tone gliding from f0 to f1."""
    t = np.linspace(0, 1, int(seconds * SR)) ** curve
    return 2 * np.pi * np.cumsum(f0 * (f1 / f0) ** t) / SR


# ── Instruments ─────────────────────────────────────────────────────────

def marimba(f, seconds=0.9, hard=0.5):
    """Wooden bar: strong fundamental, quick overtones, soft mallet knock."""
    t = t_axis(seconds)
    decay = 5.0 * (f / 440) ** 0.5
    x = np.sin(2 * np.pi * f * t) * np.exp(-t * decay)
    x += hard * 0.35 * np.sin(2 * np.pi * f * 3.93 * t) * np.exp(-t * decay * 4)
    x += hard * 0.12 * np.sin(2 * np.pi * f * 9.2 * t) * np.exp(-t * decay * 9)
    knock = lowpass(rng.standard_normal(len(t)), 1800) * np.exp(-t * 220)
    return edges(x + 0.25 * hard * knock, 0.0015, 0.05)


def bell(f, seconds=1.4, bright=0.5):
    """Small glassy bell."""
    t = t_axis(seconds)
    x = np.zeros_like(t)
    for ratio, level, rate in ((1, 1, 3.2), (2.0, 0.45, 4.5), (3.01, 0.3, 7), (5.4, 0.16, 12)):
        if f * ratio < 15000:
            level = level if ratio == 1 else level * bright * 1.6
            x += level * np.sin(2 * np.pi * f * ratio * t) * np.exp(-t * rate)
    return edges(x, 0.002, 0.08)


def keys(f, seconds, level=1.0):
    """Mellow electric piano."""
    t = t_axis(seconds)
    mod = 1.1 * level * np.exp(-t * 3.5) * np.sin(2 * np.pi * f * t)
    tine = 0.10 * np.sin(2 * np.pi * f * 7 * t) * np.exp(-t * 16)
    x = (np.sin(2 * np.pi * f * t + mod) + tine) * np.exp(-t * 1.25)
    x *= 1 + 0.06 * np.sin(2 * np.pi * 4.6 * t)
    return edges(x, 0.006, 0.12)


def pluck(f, seconds=0.35, cutoff=2200):
    """Short muted string."""
    t = t_axis(seconds)
    x = sum(np.sin(2 * np.pi * f * n * t) / n * np.exp(-t * (9 + 5 * n)) for n in range(1, 9))
    return edges(lowpass(x, cutoff), 0.002, 0.03)


def pad(f, seconds):
    """Slow, breathy chord tone that swells in and out."""
    t = t_axis(seconds)
    x = np.zeros_like(t)
    for cents, level in ((-5, 0.5), (0, 0.6), (6, 0.5)):
        g = f * 2 ** (cents / 1200)
        for n in range(1, 6):
            x += level / n**1.6 * np.sin(2 * np.pi * g * n * t + cents + n)
    rise = np.clip(t / (0.35 * seconds), 0, 1)
    fall = np.clip((seconds - t) / (0.4 * seconds), 0, 1)
    return x * np.sin(np.pi / 2 * rise) ** 2 * np.sin(np.pi / 2 * fall) ** 2


def bass(f, seconds):
    t = t_axis(seconds)
    x = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(4 * np.pi * f * t) * np.exp(-t * 4)
    x += 0.3 * np.sin(6 * np.pi * f * t) * np.exp(-t * 6) + 0.15 * np.sin(8 * np.pi * f * t) * np.exp(-t * 9)
    return edges(np.tanh(1.3 * x) * np.exp(-t * 1.6), 0.006, 0.05)


def kick(level=1.0):
    t = t_axis(0.28)
    phase = 2 * np.pi * np.cumsum(48 + 85 * np.exp(-t * 38)) / SR
    return level * edges(np.sin(phase) * np.exp(-t * 13), 0.002, 0.04)


def whoosh(seconds, low, high, rising=True):
    """Noise swept through three bands, for movement without pitch."""
    n = int(seconds * SR)
    noise = rng.standard_normal(n)
    bands = np.geomspace(low, high, 5)
    pos = np.linspace(0, 3, n) if rising else np.linspace(3, 0, n)
    x = np.zeros(n)
    for i in range(4):
        x += bandpass(noise, bands[i], bands[i + 1]) * np.clip(1 - np.abs(pos - i), 0, 1)
    return edges(x * np.sin(np.pi * np.linspace(0, 1, n)) ** 1.2, 0.005, 0.02)


# ── Mixing ──────────────────────────────────────────────────────────────

def mix(seconds, *layers):
    """layers: (start seconds, level, samples)"""
    out = np.zeros(int(seconds * SR))
    for start, level, x in layers:
        i = int(start * SR)
        x = x[: max(0, len(out) - i)]
        out[i : i + len(x)] += level * x
    return out


def room(x, wet=0.12, size=0.35):
    """Short tail so effects sit in a space rather than in the speaker."""
    t = t_axis(size)
    ir = highpass(lowpass(rng.standard_normal(len(t)), 5500), 300) * np.exp(-t * 6.9 / size)
    ir /= np.sqrt(np.sum(ir**2))
    n = len(x) + len(ir)
    tail = np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(ir, n), n)
    dry = np.pad(x, (0, len(ir)))
    return edges(dry + wet * tail, 0.0005, 0.06)


# ── Effects ─────────────────────────────────────────────────────────────

def tap():
    """Part of buy(). The button tap itself is a tone in sound.js."""
    t = t_axis(0.07)
    body = np.sin(sweep(900, 520, 0.07, 0.4)) * np.exp(-t * 75)
    knock = bandpass(rng.standard_normal(len(t)), 1500, 5000) * np.exp(-t * 260)
    return edges(body + 0.35 * knock, 0.001, 0.01)


def question():
    """New question slides in."""
    return room(mix(0.32, (0, 0.5, whoosh(0.2, 500, 5000)), (0.1, 0.4, marimba(hz("A4"), 0.2))), 0.1, 0.2)


def tick():
    t = t_axis(0.09)
    x = np.sin(2 * np.pi * hz("B5") * t) * np.exp(-t * 60)
    x += 0.4 * np.sin(2 * np.pi * hz("B5") * 2.7 * t) * np.exp(-t * 120)
    return edges(x, 0.001, 0.02)


def spin():
    """One peg of a spinning wheel."""
    t = t_axis(0.04)
    x = np.sin(2 * np.pi * 1500 * t) * np.exp(-t * 170)
    x += 0.6 * bandpass(rng.standard_normal(len(t)), 2000, 7000) * np.exp(-t * 260)
    return edges(x, 0.0008, 0.008)


def wrong():
    """Low and short. It says no without telling the player off."""
    return room(mix(
        0.5,
        (0.00, 0.9, lowpass(marimba(hz("F#4"), 0.3, 0.9), 1800)),
        (0.13, 1.0, lowpass(marimba(hz("D4"), 0.37, 0.9), 1400)),
        (0.13, 0.4, kick()),
    ), 0.1, 0.25)


def timeup():
    layers = [(i * 0.13, 0.9 - 0.12 * i, marimba(hz(n), 0.35, 0.6)) for i, n in enumerate(("B4", "A4", "F#4"))]
    return room(mix(0.65, *layers), 0.14)


def streak():
    notes = ("D5", "F#5", "A5", "D6", "F#6")
    layers = [(i * 0.06, 0.65 + 0.07 * i, marimba(hz(n), 0.5, 0.8)) for i, n in enumerate(notes)]
    layers += [(0.0, 0.3, whoosh(0.32, 600, 7000)), (0.24, 0.35, bell(hz("F#6"), 0.7))]
    return room(mix(0.95, *layers), 0.18)


def join():
    return room(mix(0.4, (0, 0.8, marimba(hz("D5"), 0.3)), (0.08, 0.9, marimba(hz("A5"), 0.32))), 0.14)


def alert():
    """Sudden death and final stretch: B minor, low, with a hit."""
    layers = [(0, 1.0, kick()), (0.22, 1.0, kick()), (0.0, 0.35, whoosh(0.5, 200, 3000))]
    for n in ("B3", "F#4", "B4"):
        layers += [(0, 0.5, pluck(hz(n), 0.3)), (0.22, 0.5, pluck(hz(n), 0.3)), (0.44, 0.45, keys(hz(n), 0.8, 1.6))]
    layers += [(0.44, 0.45, marimba(hz("D5"), 0.6, 0.9))]
    return room(mix(1.2, *layers), 0.2, 0.5)


def buy():
    return room(mix(
        0.6,
        (0, 0.6, tap()),
        (0.07, 0.6, bell(hz("F#6"), 0.35, 0.7)),
        (0.15, 0.75, bell(hz("B6"), 0.45, 0.6)),
    ), 0.12)


def win():
    run = (("D5", 0), ("F#5", 0.12), ("A5", 0.24), ("F#5", 0.42), ("A5", 0.54), ("D6", 0.66))
    layers = [(at, 0.75, marimba(hz(n), 0.7, 0.8)) for n, at in run]
    for n in ("D4", "A4", "D5", "F#5"):
        layers.append((0.66, 0.28, keys(hz(n), 1.7)))
    for i, n in enumerate(("A5", "D6", "F#6", "A6")):
        layers.append((0.78 + i * 0.07, 0.28, bell(hz(n), 1.0)))
    layers += [(0, 0.6, kick()), (0.42, 0.5, kick()), (0.66, 0.9, kick()), (0.66, 0.7, bass(hz("D3"), 1.4))]
    return room(mix(2.3, *layers), 0.2, 0.7)


def finish():
    """Game done, result neither won nor lost."""
    layers = [(at, 0.75, marimba(hz(n), 0.6)) for n, at in (("A4", 0), ("D5", 0.13), ("E5", 0.26), ("A5", 0.42))]
    for n in ("G3", "B3", "D4", "F#4"):
        layers.append((0.42, 0.28, keys(hz(n), 1.4)))
    return room(mix(1.8, *layers), 0.2, 0.6)


def lose():
    layers = [(at, 0.8, marimba(hz(n), 0.6, 0.4)) for n, at in (("F#5", 0), ("E5", 0.18), ("D5", 0.36), ("B4", 0.58))]
    for n in ("G3", "B3", "D4"):
        layers.append((0.58, 0.3, keys(hz(n), 1.3, 0.6)))
    return room(mix(1.9, *layers), 0.2, 0.6)


def fifty():
    """Two answers swept away."""
    return room(mix(
        0.5,
        (0.00, 0.8, whoosh(0.18, 700, 7000, False)),
        (0.15, 0.8, whoosh(0.18, 500, 5000, False)),
        (0.05, 0.4, pluck(hz("A4"), 0.2)),
        (0.20, 0.4, pluck(hz("D4"), 0.25)),
    ), 0.1, 0.25)


def freeze():
    notes = ("A6", "F#6", "E6", "D6", "B5", "A5")
    layers = [(i * 0.05, 0.42, bell(hz(n), 1.0, 0.9)) for i, n in enumerate(notes)]
    layers.append((0, 0.3, highpass(whoosh(0.6, 2500, 11000, False), 2500)))
    return room(mix(1.2, *layers), 0.3, 0.8)


def double():
    n = int(0.3 * SR)
    rise = lowpass(np.sign(np.sin(sweep(hz("D4"), hz("D5"), 0.3))), 1500) * np.linspace(0.2, 1, n)
    return room(mix(
        0.9,
        (0.00, 0.22, edges(rise, 0.01, 0.02)),
        (0.29, 0.7, marimba(hz("D6"), 0.45, 0.8)),
        (0.38, 0.8, marimba(hz("D6"), 0.5, 0.8)),
        (0.38, 0.3, bell(hz("A6"), 0.5)),
    ), 0.15)


def steal():
    fall = lowpass(np.sign(np.sin(sweep(hz("B4"), hz("B3"), 0.32))), 1300) * np.linspace(1, 0.4, int(0.32 * SR))
    return room(mix(
        0.65,
        (0.00, 0.5, whoosh(0.32, 400, 6000, False)),
        (0.00, 0.28, edges(fall, 0.01, 0.04)),
        (0.30, 0.8, lowpass(marimba(hz("B3"), 0.35, 0.9), 1500)),
    ), 0.12, 0.25)


# ── Output ──────────────────────────────────────────────────────────────

# Peak level in dB. This is the effects' balance against each other.
EFFECTS = {
    question: -15, tick: -12, spin: -15,
    wrong: -7, timeup: -8, streak: -5, join: -9,
    alert: -4, buy: -8, win: -3, finish: -5, lose: -6,
    fifty: -8, freeze: -8, double: -7, steal: -7,
}


def write(name, x, bitrate):
    x = np.atleast_2d(x)
    pcm = (np.clip(x.T, -1, 1) * 32767).astype("<i2").tobytes()
    path = OUT / f"{name}.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", str(len(x)), "-i", "-",
         "-map_metadata", "-1", "-codec:a", "libmp3lame", "-b:a", bitrate, str(path)],
        input=pcm, check=True)
    print(f"{path.name:16} {x.shape[1] / SR:6.2f}s {path.stat().st_size / 1024:7.1f} KB")


def main(only):
    OUT.mkdir(parents=True, exist_ok=True)
    for make, peak in EFFECTS.items():
        if only and make.__name__ not in only:
            continue
        x = make()
        write(make.__name__, x / np.max(np.abs(x)) * 10 ** (peak / 20), "80k")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
