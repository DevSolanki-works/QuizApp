"""
Builds Forge's music and most of its sound effects from scratch. The button
tap, correct, reward and game start sounds are played live by sound.js.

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

# Music files carry this much of the loop's end before it and of its start
# after it, so sound.js can loop inside the file and MP3 padding never shows.
# Must match LOOP_PAD in sound.js.
LOOP_PAD = 0.5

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


def kalimba(f, seconds=1.6):
    """Thumb piano: soft, round, with a short metallic edge."""
    t = t_axis(seconds)
    x = np.sin(2 * np.pi * f * t) * np.exp(-t * 3.2)
    x += 0.25 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t * 6)
    x += 0.10 * np.sin(2 * np.pi * f * 5.8 * t) * np.exp(-t * 22)
    return edges(x, 0.003, 0.1)


def bass(f, seconds):
    t = t_axis(seconds)
    x = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(4 * np.pi * f * t) * np.exp(-t * 4)
    x += 0.3 * np.sin(6 * np.pi * f * t) * np.exp(-t * 6) + 0.15 * np.sin(8 * np.pi * f * t) * np.exp(-t * 9)
    return edges(np.tanh(1.3 * x) * np.exp(-t * 1.6), 0.006, 0.05)


def kick(level=1.0):
    t = t_axis(0.28)
    phase = 2 * np.pi * np.cumsum(48 + 85 * np.exp(-t * 38)) / SR
    return level * edges(np.sin(phase) * np.exp(-t * 13), 0.002, 0.04)


def rim(level=1.0):
    t = t_axis(0.12)
    x = np.sin(2 * np.pi * 820 * t) * np.exp(-t * 70)
    x += 0.5 * bandpass(rng.standard_normal(len(t)), 1200, 5000) * np.exp(-t * 55)
    return level * edges(x, 0.001, 0.02)


def shaker(level=1.0, seconds=0.07):
    t = t_axis(seconds)
    x = bandpass(rng.standard_normal(len(t)), 5000, 11000)
    return level * edges(x * np.sin(np.pi * t / seconds) ** 1.5, 0.004, 0.01)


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


class Loop:
    """A stereo bar grid that wraps, so tails ring over the loop point."""

    def __init__(self, bpm, bars, beats=4):
        self.beat = 60 / bpm
        self.beats = beats
        self.n = int(round(bars * beats * self.beat * SR))
        self.dry = np.zeros((2, self.n))
        self.send = np.zeros((2, self.n))

    def add(self, x, bar, beat, level, pan=0.0, send=0.2):
        start = int(round((bar * self.beats + beat) * self.beat * SR))
        idx = (start + np.arange(len(x))) % self.n
        angle = (pan + 1) * np.pi / 4
        for ch, gain in enumerate((np.cos(angle), np.sin(angle))):
            np.add.at(self.dry[ch], idx, gain * level * x)
            np.add.at(self.send[ch], idx, gain * level * send * x)

    def render(self, size=1.6):
        t = t_axis(size)
        out = np.zeros_like(self.dry)
        for ch in range(2):
            ir = highpass(lowpass(rng.standard_normal(len(t)), 4200), 250) * np.exp(-t * 6.9 / size)
            ir /= np.sqrt(np.sum(ir**2))
            # Circular convolution: the reverb wraps round the loop too.
            wet = np.fft.irfft(np.fft.rfft(self.send[ch]) * np.fft.rfft(ir, self.n), self.n)
            out[ch] = self.dry[ch] + wet
        spec = np.fft.rfft(out)
        f = np.fft.rfftfreq(self.n, 1 / SR)
        # Phones have tiny speakers: trim the lows they can't play, which only
        # eat headroom, and lift the range they can.
        low = 1 / (1 + (f / 170) ** 4)
        high = (f / 1100) ** 2 / (1 + (f / 1100) ** 2)
        spec *= (f / 45) ** 2 / (1 + (f / 45) ** 2) * (1 - 0.45 * low) * (1 + 1.2 * high)
        return np.tanh(np.fft.irfft(spec, self.n) * 0.9)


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


# ── Music ───────────────────────────────────────────────────────────────

def music_menu():
    """Home, lobby and menus: warm, unhurried, easy to leave running."""
    song = Loop(bpm=96, bars=16)
    chords = [  # bass, voicing
        ("D3", "F#4 A4 C#5 E5"), ("B2", "D4 F#4 A4 D5"), ("G2", "B3 D4 F#4 A4"), ("A2", "D4 G4 B4 E5"),
        ("D3", "F#4 A4 C#5 E5"), ("F#2", "C#4 E4 A4 C#5"), ("G2", "B3 D4 F#4 A4"), ("A2", "D4 E4 G4 B4"),
        ("B2", "D4 F#4 A4 D5"), ("F#2", "C#4 E4 A4 C#5"), ("G2", "B3 D4 F#4 A4"), ("F#2", "D4 F#4 A4 D5"),
        ("E3", "G4 B4 D5 F#5"), ("F#2", "C#4 E4 A4 C#5"), ("G2", "B3 D4 F#4 A4"), ("A2", "D4 E4 G4 B4"),
    ]
    tune = [  # (beat, note) per bar
        [(0, "F#5"), (1.5, "E5"), (2, "D5"), (3, "A4")], [(0.5, "B4"), (1.5, "D5"), (2.5, "F#5")],
        [(0, "E5"), (1.5, "D5"), (2, "B4"), (3, "D5")], [(0, "E5"), (2.5, "A4"), (3.5, "D5")],
        [(0, "F#5"), (1.5, "E5"), (2, "D5"), (3, "A4")], [(0.5, "C#5"), (1.5, "E5"), (2.5, "A5")],
        [(0, "F#5"), (1.5, "E5"), (2, "D5"), (3, "B4")], [(0, "A4"), (1.5, "B4"), (2.5, "D5")],
        [(0, "D5"), (0.5, "F#5"), (1.5, "A5"), (3, "F#5")], [(0, "E5"), (1.5, "C#5"), (2.5, "A4")],
        [(0, "B4"), (0.5, "D5"), (1.5, "F#5"), (3, "D5")], [(0, "E5"), (1.5, "D5"), (2.5, "A4")],
        [(0, "G5"), (1.5, "F#5"), (2.5, "E5")], [(0, "E5"), (1.5, "C#5"), (2.5, "E5")],
        [(0, "D5"), (1, "E5"), (2, "F#5"), (3, "A5")], [(0, "B5"), (1.5, "A5"), (2.5, "E5")],
    ]

    def swing(beat):
        return beat + 0.08 if beat % 1 == 0.5 else beat

    for bar, (root, voicing) in enumerate(chords):
        second_half = bar >= 8
        notes = voicing.split()
        for i, n in enumerate(notes):
            pan = (i - 1.5) * 0.22
            song.add(keys(hz(n), 2.0), bar, 0.012 * i, 0.085, pan, 0.35)
            song.add(keys(hz(n), 1.1, 0.7), bar, swing(2.5) + 0.01 * i, 0.055, pan, 0.35)
        song.add(bass(hz(root), 0.95), bar, 0, 0.30, 0, 0.02)
        song.add(bass(hz(root), 0.4), bar, swing(1.5), 0.17, 0, 0.02)
        song.add(bass(hz(root), 0.8), bar, swing(2.5), 0.24, 0, 0.02)

        for beat, n in tune[bar]:
            level = 0.20 if beat == 0 else 0.165
            song.add(marimba(hz(n), 1.0, 0.8), bar, swing(beat), level, 0.12, 0.45)
            if second_half:
                song.add(bell(hz(n), 1.1, 0.3), bar, swing(beat), 0.06, -0.3, 0.6)

        song.add(kick(), bar, 0, 0.36, 0, 0.02)
        song.add(kick(), bar, swing(2.5), 0.25, 0, 0.02)
        for beat in (1, 3):
            song.add(rim(), bar, beat, 0.12, 0.05, 0.4)
        for step in range(8):
            level = 0.065 if step % 2 else 0.04
            song.add(shaker(level * rng.uniform(0.85, 1.1)), bar, swing(step / 2), 1, 0.35, 0.15)
        if bar % 8 == 7:
            for i, n in enumerate(("D5", "E5", "A5")):
                song.add(pluck(hz(n), 0.4), bar, 3 + i / 3, 0.07, 0.4 - 0.4 * i, 0.5)
    return song.render(1.8)


def music_game():
    """Under the questions: pulse and pressure, no tune to pull focus."""
    song = Loop(bpm=120, bars=16)
    chords = [
        ("B2", "B3 D4 F#4 A4"), ("B2", "B3 D4 F#4 A4"), ("G2", "B3 D4 F#4 G4"), ("A2", "A3 C#4 E4 A4"),
        ("B2", "B3 D4 F#4 A4"), ("D3", "A3 D4 F#4 A4"), ("E3", "B3 E4 G4 B4"), ("F#2", "A3 C#4 E4 A4"),
    ] * 2
    order = (0, 2, 1, 3, 2, 1, 3, 2)
    for bar, (root, voicing) in enumerate(chords):
        notes = voicing.split()
        lift = np.sin(np.pi * bar / 16)  # opens up mid-loop, closes for the seam
        for step in range(8):
            n = notes[order[step]]
            level = 0.13 if step % 4 == 0 else 0.095
            song.add(pluck(hz(n), 0.32, 2400 + 2400 * lift), bar, step / 2, 1.5 * level, -0.35 if step % 2 else 0.35, 0.3)
            song.add(shaker(0.06 if step % 2 else 0.03), bar, step / 2, 1, -0.2, 0.1)
        for beat in (0, 0.5, 1.5, 2, 2.5, 3.5):
            song.add(bass(hz(root), 0.22), bar, beat, 0.17 if beat in (0, 2) else 0.11, 0, 0.02)
        song.add(kick(), bar, 0, 0.28, 0, 0.02)
        song.add(kick(), bar, 2, 0.24, 0, 0.02)
        song.add(rim(), bar, 1, 0.05, 0.1, 0.3)
        song.add(rim(), bar, 3, 0.06, 0.1, 0.3)
        for i, n in enumerate(notes[1:]):
            song.add(keys(hz(n), 1.9, 0.5), bar, 0, 0.035 + 0.02 * lift, (i - 1) * 0.5, 0.6)
        if bar >= 8 and bar % 2 == 0:
            song.add(bell(hz(notes[3]) * 2, 1.4, 0.3), bar, 3, 0.03, 0.5, 0.8)
    return song.render(1.4)


def music_dawn():
    """Menus: slow and open. Held chords, a few piano notes, no drums."""
    song = Loop(bpm=72, bars=12)
    chords = [
        ("D3", "A3 D4 F#4 A4"), ("D3", "A3 C#4 F#4 A4"), ("G2", "B3 D4 F#4 A4"), ("G2", "B3 D4 E4 A4"),
        ("B2", "A3 D4 F#4 B4"), ("F#2", "A3 C#4 E4 A4"), ("G2", "B3 D4 F#4 B4"), ("A2", "B3 D4 E4 A4"),
        ("G2", "B3 D4 F#4 A4"), ("F#2", "A3 C#4 E4 A4"), ("E3", "B3 D4 G4 B4"), ("A2", "B3 D4 E4 A4"),
    ]
    tune = [
        [(0, "F#5"), (2, "A5")], [(1, "E5"), (2.5, "C#5")], [(0, "D5"), (2, "F#5")], [(1, "E5")],
        [(0, "D5"), (1.5, "F#5"), (3, "B5")], [(1, "A5"), (2.5, "E5")], [(0, "F#5"), (2, "D5")], [(1, "E5")],
        [(0, "B4"), (1.5, "D5"), (3, "F#5")], [(1, "E5"), (2.5, "C#5")], [(0, "D5"), (2, "G5")], [(0, "E5"), (2.5, "A4")],
    ]
    bar_s = 4 * song.beat
    for bar, (root, voicing) in enumerate(chords):
        notes = voicing.split()
        song.add(bass(hz(root), 2.4), bar, 0, 0.17, 0, 0.05)
        for i, n in enumerate(notes):
            pan = (i - 1.5) * 0.4
            song.add(pad(hz(n), bar_s * 1.6), bar, -0.8, 0.075, pan, 0.5)
            song.add(keys(hz(n), 2.4, 0.5), bar, 0.5 * i, 0.07, -pan, 0.5)
        for beat, n in tune[bar]:
            song.add(keys(hz(n), 2.6, 0.8), bar, beat, 0.12, 0.15, 0.7)
            song.add(bell(hz(n), 1.6, 0.25), bar, beat, 0.035, -0.35, 0.9)
    return song.render(2.6)


def music_drift():
    """Menus: a gentle thumb-piano waltz."""
    song = Loop(bpm=96, bars=24, beats=3)
    chords = [
        ("D3", "D4 A4 D5 F#5"), ("A2", "C#4 A4 C#5 E5"), ("B2", "D4 F#4 B4 D5"), ("F#2", "C#4 F#4 A4 C#5"),
        ("G2", "D4 G4 B4 D5"), ("D3", "D4 F#4 A4 D5"), ("G2", "D4 G4 B4 E5"), ("A2", "E4 A4 B4 E5"),
    ]
    tune = [  # the middle eight bars only, so the tune comes and goes
        [(0, "A5")], [(0, "E5"), (2, "F#5")], [(0, "D5")], [(0, "E5"), (2, "C#5")],
        [(0, "B4"), (2, "D5")], [(0, "F#5")], [(0, "E5"), (1, "D5"), (2, "B4")], [(0, "A4")],
    ]
    picking = (0, 1, 2, 3, 2, 1)
    for bar in range(24):
        root, voicing = chords[bar % 8]
        notes = voicing.split()
        song.add(bass(hz(root), 1.5), bar, 0, 0.17, 0, 0.05)
        for step, which in enumerate(picking):
            level = 0.13 if step == 0 else 0.085
            song.add(kalimba(hz(notes[which])), bar, step / 2, level * rng.uniform(0.9, 1.05), 0.3 - 0.12 * step, 0.4)
        if bar >= 16:
            for n in notes[1:]:
                song.add(pad(hz(n), 3.2), bar, -0.6, 0.045, 0, 0.6)
        if 8 <= bar < 16:
            for beat, n in tune[bar - 8]:
                song.add(keys(hz(n), 2.2, 0.8), bar, beat, 0.13, -0.15, 0.6)
        for beat in (1, 2):
            song.add(shaker(0.025), bar, beat, 1, 0.3, 0.3)
    return song.render(2.0)


def music_focus():
    """Questions: barely there. Held chords and a slow heartbeat."""
    song = Loop(bpm=84, bars=14)
    chords = [
        ("B2", "B3 D4 F#4 A4"), ("B2", "B3 D4 E4 A4"), ("G2", "B3 D4 F#4 G4"), ("G2", "B3 D4 E4 A4"),
        ("D3", "A3 D4 F#4 A4"), ("A2", "A3 C#4 E4 B4"), ("E3", "B3 E4 G4 B4"),
    ] * 2
    bar_s = 4 * song.beat
    for bar, (root, voicing) in enumerate(chords):
        notes = voicing.split()
        for i, n in enumerate(notes):
            song.add(pad(hz(n), bar_s * 1.6), bar, -0.8, 0.09, (i - 1.5) * 0.45, 0.5)
        song.add(bass(hz(root), 1.6), bar, 0, 0.16, 0, 0.05)
        song.add(bass(hz(root), 0.8), bar, 2.5, 0.10, 0, 0.05)
        song.add(kick(), bar, 0, 0.14, 0, 0.05)
        song.add(kick(), bar, 0.5, 0.08, 0, 0.05)
        for i, beat in enumerate((1, 2, 3.5)):
            n = notes[(bar + 2 * i) % 4]
            song.add(kalimba(hz(n) * 2), bar, beat, 0.05, 0.4 - 0.4 * i, 0.8)
    return song.render(2.4)


def music_glow():
    """Questions: soft piano chords on the beat, steady but easy."""
    song = Loop(bpm=96, bars=16)
    chords = [
        ("G2", "B3 D4 F#4 A4"), ("A2", "A3 C#4 E4 A4"), ("B2", "A3 D4 F#4 B4"), ("B2", "A3 D4 F#4 A4"),
        ("G2", "B3 D4 F#4 A4"), ("A2", "A3 C#4 E4 A4"), ("D3", "A3 D4 F#4 A4"), ("F#2", "A3 C#4 E4 A4"),
    ] * 2
    for bar, (root, voicing) in enumerate(chords):
        notes = voicing.split()
        song.add(bass(hz(root), 1.3), bar, 0, 0.17, 0, 0.03)
        song.add(bass(hz(root), 0.6), bar, 2.5, 0.11, 0, 0.03)
        for beat in range(4):
            level = 0.075 if beat == 0 else 0.05
            for i, n in enumerate(notes):
                song.add(keys(hz(n), 0.9, 0.5), bar, beat, level, (i - 1.5) * 0.3, 0.35)
            song.add(shaker(0.03), bar, beat + 0.5, 1, -0.25, 0.2)
        song.add(kick(), bar, 0, 0.16, 0, 0.03)
        if bar >= 8:
            for i, n in enumerate(notes[1:]):
                song.add(kalimba(hz(n) * 2, 1.2), bar, 1.5 + 0.5 * i, 0.045, 0.45 - 0.3 * i, 0.7)
    return song.render(1.8)


# ── Output ──────────────────────────────────────────────────────────────

# Peak level in dB. This is the effects' balance against each other.
EFFECTS = {
    question: -15, tick: -12, spin: -15,
    wrong: -7, timeup: -8, streak: -5, join: -9,
    alert: -4, buy: -8, win: -3, finish: -5, lose: -6,
    fifty: -8, freeze: -8, double: -7, steal: -7,
}
MUSIC = {
    music_menu: "128k", music_dawn: "96k", music_drift: "96k",
    music_game: "128k", music_focus: "96k", music_glow: "96k",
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
    for make, bitrate in MUSIC.items():
        if only and make.__name__ not in only:
            continue
        x = make()
        x *= 0.7 / np.max(np.abs(x))
        pad = int(LOOP_PAD * SR)
        write(make.__name__, np.hstack([x[:, -pad:], x, x[:, :pad]]), bitrate)


if __name__ == "__main__":
    main(set(sys.argv[1:]))
