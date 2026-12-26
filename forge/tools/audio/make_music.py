"""
Builds Forge's background music: three Home loops and three question loops, all
in the "Block party" style Dev picked in December 2026. The tune of the first
one is also in the answer run video, so the app and the ads share a theme.

The notes are written below. They are played by the MuseScore General sound set
(MIT licence, notice in LICENSE-musescore-general.txt) and mixed here.

    apt install fluidsynth musescore-general-soundfont ffmpeg
    pip install numpy scipy mido pyloudnorm
    python make_music.py                -> writes ../../frontend/app/audio/music_*.mp3
    python make_music.py music_hop      -> only that one

It prints each loop's exact length: `seconds` in sound.js must match it.
Everything is in D major / B minor, like the effects in make_audio.py.
"""

import subprocess
import sys
import tempfile
import warnings
import zlib
from pathlib import Path

import mido
import numpy as np
import pyloudnorm
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

SR = 44100
OUT = Path(__file__).resolve().parents[2] / "frontend" / "app" / "audio"
SOUND_SET = "/usr/share/sounds/sf3/MuseScore_General_Full.sf3"

# Must match LOOP_PAD in sound.js: this much of the loop's end is repeated
# before it and of its start after it, so MP3 padding is never heard.
LOOP_PAD = 0.5
LOUDNESS = -17  # LUFS, the same for every track; sound.js sets the level
BARS = 32

NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
KICK, CLAP, HAT, SHAKER = 36, 39, 42, 70

warnings.filterwarnings("ignore", category=wavfile.WavFileWarning)


def midi(name):
    """'F#4' -> 66."""
    return NOTE[name[:-1]] + 12 * (int(name[-1]) + 1)


def band_filter(x, kind, freq, order=2):
    return sosfilt(butter(order, freq, kind, fs=SR, output="sos"), x)


# ── The band ────────────────────────────────────────────────────────────

class Band:
    """Notes for a set of instruments, rendered as one circular loop."""

    def __init__(self, seed, bpm):
        self.rng = np.random.default_rng(zlib.crc32(seed.encode()))
        self.seconds = round(BARS * 240 / bpm * SR / 64) * 64 / SR
        self.beat = self.seconds / BARS / 4
        self.parts = {}
        self.kicks = []
        self.synth = []  # (bar, beat, length, chord, level, cutoff)

    def part(self, name, program, level, pan=0.0, send=0.15, low=60, high=16000, drums=False, pump=False, width=0.6):
        """`send` goes to the reverb; `pump` parts dip under each kick."""
        self.parts[name] = dict(program=program, level=level, pan=pan, send=send, low=low, high=high,
                                drums=drums, pump=pump, width=width, notes=[])

    def play(self, part, bar, beat, length, pitch, loud):
        """Times and loudness are a little uneven, like a player's."""
        pitch = midi(pitch) if isinstance(pitch, str) else pitch
        at = (bar * 4 + beat) * self.beat
        start = at + self.rng.normal(0, 0.006)
        velocity = int(np.clip(loud + self.rng.normal(0, 4), 12, 122))
        self.parts[part]["notes"].append((start, length * self.beat, pitch, velocity))
        if self.parts[part]["drums"] and pitch == KICK:
            self.kicks.append(at)

    def chord(self, part, bar, beat, length, notes, loud):
        for i, name in enumerate(notes.split()):
            self.play(part, bar, beat, length, name, loud - 3 * (i > 0))

    def tune(self, part, bar, line, loud):
        """`line` is 'beat/note/length ...' for one bar."""
        for item in line.split():
            beat, name, length = item.split("/")
            beat = float(beat)
            self.play(part, bar, beat, float(length) * 0.92, name, loud + (6 if beat % 1 == 0 else 0))

    def _stem(self, part):
        """One instrument on its own, starting one second in."""
        channel = 9 if part["drums"] else 0
        events = []
        for start, length, pitch, velocity in part["notes"]:
            events += [(start + 1, 1, pitch, velocity), (start + 1 + max(0.03, length), 0, pitch, 0)]
        events.sort(key=lambda e: e[:2])
        song = mido.MidiFile(ticks_per_beat=9600)
        track = mido.MidiTrack()
        song.tracks.append(track)
        track.append(mido.MetaMessage("set_tempo", tempo=1000000))
        track.append(mido.Message("program_change", program=part["program"], channel=channel))
        now = 0
        for at, on, pitch, velocity in events:
            tick = int(round(at * 9600))
            track.append(mido.Message("note_on" if on else "note_off", note=pitch, velocity=velocity,
                                      time=tick - now, channel=channel))
            now = tick
        with tempfile.TemporaryDirectory() as folder:
            song.save(f"{folder}/part.mid")
            subprocess.run(["fluidsynth", "-ni", "-q", "-R", "0", "-C", "0", "-g", "0.6", "-r", str(SR), "-T", "wav",
                            "-O", "float", "-F", f"{folder}/part.wav", SOUND_SET, f"{folder}/part.mid"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return wavfile.read(f"{folder}/part.wav")[1].T.astype(np.float32)

    def _synth_chords(self, n):
        """Warm synth chords, calculated rather than sampled."""
        out = np.zeros((2, n), np.float32)
        rng = np.random.default_rng(3)
        made = {}
        for bar, beat, length, notes, level, cutoff in self.synth:
            at = int((bar * 4 + beat) * self.beat * SR)
            for i, name in enumerate(notes.split()):
                key = (name, length, cutoff)
                if key not in made:
                    freq = 440 * 2 ** ((midi(name) - 69) / 12)
                    t = np.arange(int((length * self.beat + 0.12) * SR)) / SR
                    saw = sum(((freq * 2 ** (c / 1200) * t + rng.random()) % 1) * 2 - 1 for c in (-8, -3, 3, 8)) / 4
                    shape = np.clip(t / 0.006, 0, 1) * np.exp(-t * 4.5) * np.clip((t[-1] - t) / 0.08, 0, 1)
                    made[key] = band_filter(saw, "low", cutoff) * shape
                x = made[key]
                angle = ((i - 1) * 0.5 + 1) * np.pi / 4
                where = (at + np.arange(len(x))) % n
                out[0, where] += level * np.cos(angle) * x
                out[1, where] += level * np.sin(angle) * x
        return out

    def render(self):
        """Everything is circular: what rings past the end is added to the start."""
        n = int(round(self.seconds * SR))
        steady, pumped, send = (np.zeros((2, n), np.float32) for _ in range(3))

        def wrap(x):
            out = np.zeros(n, np.float32)
            np.add.at(out, (np.arange(len(x)) - SR) % n, x.astype(np.float32))
            return out

        for part in self.parts.values():
            if not part["notes"]:
                continue
            x = self._stem(part)
            mid, side = (x[0] + x[1]) / 2, (x[0] - x[1]) / 2 * part["width"]
            mid = wrap(band_filter(band_filter(mid, "high", part["low"]), "low", part["high"]))
            side = wrap(band_filter(band_filter(side, "high", max(150, part["low"])), "low", part["high"]))
            angle = (part["pan"] + 1) * np.pi / 4
            y = np.stack([(mid + side) * np.cos(angle), (mid - side) * np.sin(angle)]) * 1.414
            y /= np.percentile(np.abs(y[np.abs(y) > 1e-4]), 97) * 4
            y = (y * part["level"]).astype(np.float32)
            if part["pump"]:
                pumped += y
            else:
                steady += y
            send += y * part["send"]
        chords = self._synth_chords(n)
        pumped += chords
        send += 0.35 * chords

        duck = np.ones(n)
        dip = int(0.22 * SR)
        curve = 1 - 0.45 * np.linspace(1, 0, dip) ** 1.5
        for at in self.kicks:
            where = (int(at * SR) + np.arange(dip)) % n
            duck[where] = np.minimum(duck[where], curve)

        out = steady + pumped * duck + self._room(send, 1.4) * (0.6 + 0.4 * duck)
        spectrum = np.fft.rfft(out)
        f = np.fft.rfftfreq(n, 1 / SR)
        # Phone speakers: drop the lows they can't play, lift the top a little.
        spectrum *= (f / 50) ** 2 / (1 + (f / 50) ** 2) * (1 + 0.35 * (f / 2500) ** 2 / (1 + (f / 2500) ** 2))
        return self._level(np.fft.irfft(spectrum, n))

    def _room(self, send, size):
        n = send.shape[1]
        t = np.arange(int(size * SR)) / SR
        out = []
        for channel in send:
            noise = self.rng.standard_normal(len(t))
            ir = band_filter(band_filter(noise, "low", 2600), "high", 250) * np.exp(-t * 6.9 / size)
            ir += 0.5 * band_filter(noise, "high", 2600) * np.exp(-t * 6.9 / (size * 0.45))
            ir *= np.clip(t / 0.012, 0, 1)
            ir /= np.sqrt((ir**2).sum())
            out.append(np.fft.irfft(np.fft.rfft(channel) * np.fft.rfft(ir, n), n))
        return np.stack(out)

    @staticmethod
    def _level(x):
        """Even out loud and quiet moments, then set the loudness."""
        power = (x**2).mean(0)
        slow = sosfilt(butter(1, 6, "low", fs=SR, output="sos"), np.concatenate([power[-2 * SR:], power]))[2 * SR:]
        loud = np.sqrt(slow.clip(1e-9))
        x = x * np.clip((np.percentile(loud, 60) / np.maximum(loud, 1e-6)) ** 0.3, 0.6, 1.15)
        x = np.tanh(x / np.percentile(np.abs(x), 99.8) * 0.8)
        return x * 10 ** ((LOUDNESS - pyloudnorm.Meter(SR).integrated_loudness(x.T)) / 20)


# ── The tunes ───────────────────────────────────────────────────────────
# Each is 32 bars: verse, verse, bridge, verse. Chords are (bass, notes).

D, Fsm = ("D2", "F#4 A4 D5"), ("F#1", "F#4 A4 C#5")
Em, G = ("E2", "E4 G4 B4"), ("G1", "G4 B4 D5")
A, Asus = ("A1", "E4 A4 C#5"), ("A1", "E4 A4 D5")
Bm, D_Fs = ("B1", "F#4 B4 D5"), ("F#1", "F#4 A4 D5")

BLOCKS = dict(
    bpm=112, lead=12,
    verse=[D, A, Bm, G] * 2,
    bridge=[G, A, Fsm, Bm, G, A, D, Asus],
    hook=[
        "0/D5/.5 .5/F#5/.5 1/A5/.75 1.75/B5/.5 2.5/A5/.5 3/F#5/.5 3.5/E5/.5",
        "0/E5/.5 .5/A5/.75 1.25/C#6/.75 2/B5/.5 2.5/A5/.5 3/E5/1",
        "0/D5/.5 .5/F#5/.5 1/B5/.75 1.75/A5/.5 2.5/F#5/.5 3/D5/.5 3.5/E5/.5",
        "0/G5/.5 .5/B5/.75 1.25/D6/.75 2/B5/.5 2.5/A5/.5 3/D5/1",
        "0/D5/.5 .5/F#5/.5 1/A5/.75 1.75/B5/.5 2.5/A5/.5 3/F#5/.5 3.5/E5/.5",
        "0/E5/.5 .5/A5/.75 1.25/C#6/.75 2/B5/.5 2.5/A5/.5 3/E5/1",
        "0/D5/.5 .5/F#5/.5 1/B5/.75 1.75/A5/.5 2.5/F#5/.5 3/D5/.5 3.5/E5/.5",
        "0/G5/.5 .5/A5/.5 1/B5/1 2/A5/1.5",
    ],
    answer=[
        "0/B4/1.5 1.5/D5/.5 2/G5/2", "0/A5/1 1/G5/.5 1.5/E5/2", "0/F#5/1.5 1.5/C#5/.5 2/A5/2", "0/F#5/1 1/E5/.5 1.5/D5/2",
        "0/B4/1.5 1.5/D5/.5 2/G5/2", "0/A5/1 1/B5/.5 1.5/C#6/2", "0/D6/2 2/A5/1 3/F#5/1", "0/E5/3",
    ],
    bass=((0.5, 0), (0.75, 12), (1.5, 0), (2, 0), (2.5, 0), (2.75, 12), (3.5, 0)),
    stabs=(0, 0.75, 1.5, 2.5, 3.5),
    question_bass=(0, 1.5, 2.5),
    pattern=(0, 2, 1, 0, 2, 1, 0, 2),
)

HOP = dict(
    bpm=116, lead=108,
    verse=[G, A, Bm, D_Fs] * 2,
    bridge=[Em, Fsm, G, A, Em, Fsm, G, Asus],
    hook=[
        ".5/D5/.5 1/G5/.5 1.5/B5/1 2.5/A5/.5 3/G5/.5 3.5/F#5/.5",
        "0/E5/1 1.5/C#5/.5 2/E5/.5 2.5/A5/1.5",
        ".5/D5/.5 1/F#5/.5 1.5/B5/1 2.5/A5/.5 3/F#5/.5 3.5/D5/.5",
        "0/A5/1 1.5/F#5/.5 2/D5/1.5",
        ".5/D5/.5 1/G5/.5 1.5/B5/1 2.5/A5/.5 3/G5/.5 3.5/F#5/.5",
        "0/E5/1 1.5/A5/.5 2/B5/.5 2.5/C#6/1.5",
        ".5/D6/.5 1/B5/.5 1.5/F#5/1 2.5/A5/.5 3/B5/.5 3.5/A5/.5",
        "0/D5/1 1/F#5/.5 1.5/E5/.5 2/D5/1.5",
    ],
    answer=[
        "0/G5/1.5 1.5/E5/.5 2/B4/2", "0/A5/1.5 1.5/F#5/.5 2/C#5/2", "0/B5/1.5 1.5/G5/.5 2/D5/2", "0/C#6/1 1/B5/.5 1.5/A5/2",
        "0/G5/1 1/F#5/.5 1.5/E5/2", "0/F#5/1 1/E5/.5 1.5/C#5/2", "0/D5/1 1/E5/.5 1.5/G5/1 2.5/B5/1", "0/A5/3",
    ],
    bass=((0.75, 0), (1.5, 12), (2, 0), (2.75, 0), (3.5, 12)),
    stabs=(0.5, 1.5, 2.5, 3.5),
    question_bass=(0, 0.75, 2),
    pattern=(0, 1, 2, 1, 0, 2, 1, 2),
)

SUNNY = dict(
    bpm=104, lead=11,
    verse=[D, Fsm, G, A, D, Bm, G, A],
    bridge=[Bm, A, G, D, Bm, A, G, Asus],
    hook=[
        "0/F#5/1 1/E5/.5 1.5/D5/1 3/A4/.5 3.5/D5/.5",
        "0/E5/1 1/C#5/.5 1.5/A4/2",
        "0/D5/1 1/E5/.5 1.5/G5/1 3/F#5/.5 3.5/E5/.5",
        "0/E5/2.5",
        "0/F#5/1 1/E5/.5 1.5/D5/1 3/A4/.5 3.5/D5/.5",
        "0/F#5/1 1/D5/.5 1.5/B4/2",
        "0/D5/.5 .5/E5/.5 1/G5/1 2/B5/1 3/A5/1",
        "0/A5/1 1/G5/.5 1.5/E5/2",
    ],
    answer=[
        "0/B5/1.5 1.5/F#5/.5 2/D5/2", "0/C#6/1.5 1.5/A5/.5 2/E5/2", "0/D6/1.5 1.5/B5/.5 2/G5/2", "0/A5/1 1/F#5/1 2/D5/2",
        "0/D5/1 1/F#5/.5 1.5/B5/2", "0/C#6/1 1/B5/.5 1.5/A5/2", "0/G5/1 1/A5/.5 1.5/B5/2", "0/A5/3",
    ],
    bass=((1.5, 0), (2, 0), (3, 7), (3.5, 12)),
    stabs=(0, 1.5, 3),
    question_bass=(0, 1.5),
    pattern=(0, 1, 2, 1, 2, 1, 0, 1),
)


def lay_out(band, tune, bar):
    """The section a bar is in, its chord, and the chord's notes."""
    section = bar // 8
    root, notes = tune["bridge" if section == 2 else "verse"][bar % 8]
    return section, midi(root) + 12, notes, [midi(n) for n in notes.split()]


def home(seed, tune):
    """Home, lobby and menus: the tune, claps and a bouncing bass."""
    band = Band(seed, tune["bpm"])
    band.part("drums", 25, 0.36, 0, 0.05, 45, drums=True, width=0.8)
    band.part("small", 0, 0.10, 0.25, 0.12, 300, drums=True)
    band.part("bass", 38, 0.40, 0, 0, 45, 1600, pump=True, width=0)
    band.part("lead", tune["lead"], 0.40, -0.15, 0.3, 200)
    band.part("glock", 9, 0.10, 0.35, 0.5, 500)
    band.part("pluck", 28, 0.15, 0.4, 0.3, 200)
    band.part("flute", 73, 0.26, 0.1, 0.45, 250)
    band.part("pad", 89, 0.14, 0, 0.4, 250, 3500, pump=True)
    for bar in range(BARS):
        section, root, chord, notes = lay_out(band, tune, bar)
        for beat in range(4):
            band.play("drums", bar, beat, 0.3, KICK, 96)
            if beat % 2:
                band.play("drums", bar, beat, 0.3, CLAP, 72)
            band.play("small", bar, beat + 0.5, 0.1, HAT, 62)
            for step, loud in ((0, 40), (0.25, 30), (0.75, 34)):
                band.play("small", bar, beat + step, 0.1, SHAKER, loud)
        for beat, up in tune["bass"]:
            band.play("bass", bar, beat, 0.18 if up == 12 else 0.3, root + up, 74 if up else 88)
        band.play("bass", bar, 0, 0.4, root, 92)
        for beat in tune["stabs"]:
            if section or beat != 3.5:
                band.synth.append((bar, beat, 0.4, chord, 0.075, 2300 if section == 3 else 1700))
        if section == 2:
            band.tune("flute", bar, tune["answer"][bar % 8], 80)
            band.chord("pad", bar, 0, 3.9, chord, 64)
            for i, beat in enumerate((0.5, 1, 1.5, 2.5, 3, 3.5)):
                band.play("lead", bar, beat, 0.25, notes[i % 3], 56)
            continue
        if section or bar % 4 != 3:
            band.tune("lead", bar, tune["hook"][bar % 8], 88 if section else 78)
        if section == 3:
            band.tune("glock", bar, tune["hook"][bar % 8], 60)
        if section:
            for i, beat in enumerate(np.arange(0.25, 4, 0.5)):
                band.play("pluck", bar, beat, 0.2, notes[i % 3], 58)
    return band


def question(seed, tune):
    """Under the questions: the same band with no tune to pull focus."""
    band = Band(seed, tune["bpm"])
    band.part("drums", 25, 0.30, 0, 0.05, 45, drums=True, width=0.8)
    band.part("small", 0, 0.10, 0.25, 0.12, 300, drums=True)
    band.part("bass", 38, 0.40, 0, 0, 45, 900, pump=True, width=0)
    band.part("lead", tune["lead"], 0.40, -0.15, 0.3, 200)
    band.part("glock", 9, 0.10, 0.35, 0.5, 500)
    band.part("pad", 89, 0.14, 0, 0.4, 250, 3500, pump=True)
    for bar in range(BARS):
        section, root, chord, notes = lay_out(band, tune, bar)
        for beat in range(4):
            if section or beat % 2 == 0:
                band.play("drums", bar, beat, 0.3, KICK, 96)
                if beat % 2:
                    band.play("drums", bar, beat, 0.3, CLAP, 60)
            band.play("small", bar, beat + 0.5, 0.1, HAT, 62)
            if section % 2:
                for step, loud in ((0, 40), (0.25, 30), (0.75, 34)):
                    band.play("small", bar, beat + step, 0.1, SHAKER, loud)
        for beat in tune["question_bass"]:
            band.play("bass", bar, beat, 0.4, root, 84)
        for beat in (0, 1.5, 2.5):
            band.synth.append((bar, beat, 0.4, chord, 0.05, 1100))
        for step, which in enumerate(tune["pattern"]):
            if section % 2 or step % 2 == 0:
                pitch = notes[(which + bar) % 3] - (12 if step % 4 == 2 else 0)
                band.play("lead", bar, step / 2, 0.3, pitch, 62 if step % 2 else 72)
        if section >= 2 and bar % 2:
            band.play("glock", bar, 3, 0.5, notes[2], 50)
        band.chord("pad", bar, 0, 3.9, chord, 60)
    return band


# ── Output ──────────────────────────────────────────────────────────────

MUSIC = {
    "music_blocks": lambda: home("party_menu", BLOCKS),
    "music_hop": lambda: home("hop_menu", HOP),
    "music_sunny": lambda: home("sunny_menu", SUNNY),
    "music_blocks_game": lambda: question("party_game", BLOCKS),
    "music_hop_game": lambda: question("hop_game", HOP),
    "music_sunny_game": lambda: question("sunny_game", SUNNY),
}


def main(only):
    pad = int(LOOP_PAD * SR)
    for name, make in MUSIC.items():
        if only and name not in only:
            continue
        band = make()
        x = band.render()
        x = np.hstack([x[:, -pad:], x, x[:, :pad]])
        pcm = (np.clip(x.T, -1, 1) * 32767).astype("<i2").tobytes()
        path = OUT / f"{name}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-",
                        "-map_metadata", "-1", "-codec:a", "libmp3lame", "-b:a", "96k", str(path)],
                       input=pcm, check=True)
        print(f"{path.name:24} loop {band.seconds:.6f}s  peak {np.abs(x).max():.2f}  {path.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
