"""Generate NoParty's original synthesized sound cues.

Every ``*.wav`` in ``jparty/data/`` is synthesized from scratch by this
script using only numpy sine/noise generators. No third-party recordings or
samples are used. Run from the repo root:

    .venv\\Scripts\\python.exe scripts\\make_audio.py
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parents[1] / "jparty" / "data"


def midi(note: float) -> float:
    return 440.0 * 2.0 ** ((note - 69) / 12.0)


def envelope(n: int, attack: float = 0.01, release: float = 0.08) -> np.ndarray:
    env = np.ones(n, dtype=np.float64)
    a = min(n, max(1, int(attack * SR)))
    r = min(n, max(1, int(release * SR)))
    env[:a] *= np.sin(np.linspace(0.0, np.pi / 2, a)) ** 2
    env[-r:] *= np.cos(np.linspace(0.0, np.pi / 2, r)) ** 2
    return env


def add_note(
    buf: np.ndarray,
    freq: float,
    start: float,
    dur: float,
    amp: float = 0.2,
    pan: float = 0.0,
    decay: float | None = None,
    harmonics: tuple[float, ...] = (1.0, 0.35, 0.14),
    attack: float = 0.008,
    release: float = 0.08,
) -> None:
    i0 = int(start * SR)
    n = int(dur * SR)
    i1 = min(len(buf), i0 + n)
    if i0 < 0 or i1 <= i0:
        return
    t = np.arange(i1 - i0) / SR
    sig = np.zeros(i1 - i0, dtype=np.float64)
    for k, h in enumerate(harmonics, start=1):
        if freq * k >= SR * 0.45:
            break
        sig += h * np.sin(2.0 * np.pi * freq * k * t + 0.11 * k * k)
    env = envelope(n, attack, release)[: i1 - i0]
    if decay is not None:
        env *= np.exp(-t / decay)
    sig *= env * amp
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * np.pi / 4.0
    buf[i0:i1, 0] += sig * np.cos(angle)
    buf[i0:i1, 1] += sig * np.sin(angle)


def add_noise_burst(
    buf: np.ndarray,
    rng: np.random.Generator,
    start: float,
    dur: float,
    amp: float,
    pan: float,
) -> None:
    i0 = int(start * SR)
    n = int(dur * SR)
    i1 = min(len(buf), i0 + n)
    if i0 < 0 or i1 <= i0:
        return
    t = np.arange(i1 - i0) / SR
    noise = rng.standard_normal(i1 - i0)
    # Soften the very harsh top end a little with a short moving average.
    noise = np.convolve(noise, np.ones(4) / 4.0, mode="same")
    sig = noise * np.exp(-t / (dur * 0.35)) * amp
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * np.pi / 4.0
    buf[i0:i1, 0] += sig * np.cos(angle)
    buf[i0:i1, 1] += sig * np.sin(angle)


def normalize(buf: np.ndarray, peak: float = 0.88) -> np.ndarray:
    top = float(np.max(np.abs(buf))) if buf.size else 0.0
    if top > peak:
        buf *= peak / top
    return buf


def write_wav(name: str, buf: np.ndarray) -> None:
    normalize(buf)
    pcm = np.int16(np.clip(buf, -1.0, 1.0) * 32767.0)
    path = OUT / name
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(pcm.tobytes())
    print(f"wrote {path.name}: {len(buf) / SR:.2f}s")


def make_board_fill() -> np.ndarray:
    buf = np.zeros((int(3.3 * SR), 2), dtype=np.float64)
    # Bright rising arpeggio into a warm major chord.
    melody = [(69, 0.00), (73, 0.10), (76, 0.20), (81, 0.30)]
    for note, at in melody:
        add_note(buf, midi(note), at, 1.4, amp=0.23, decay=0.5, pan=-0.15 + at)
    for note, pan in ((57, -0.35), (64, 0.15), (69, -0.1), (73, 0.3)):
        add_note(
            buf,
            midi(note),
            0.42,
            2.7,
            amp=0.11,
            pan=pan,
            decay=1.2,
            attack=0.05,
            release=0.5,
        )
    add_note(buf, midi(88), 0.72, 2.0, amp=0.06, pan=0.25, decay=0.8)
    return buf


def make_dd() -> np.ndarray:
    buf = np.zeros((int(2.4 * SR), 2), dtype=np.float64)
    # Rising suspense sting with a low pulse under it.
    for i, note in enumerate((50, 57, 62, 66, 69)):
        add_note(
            buf,
            midi(note),
            0.08 + i * 0.16,
            1.5,
            amp=0.22,
            decay=0.48,
            pan=-0.35 + i * 0.17,
            harmonics=(1.0, 0.28, 0.12, 0.06),
        )
    add_note(buf, midi(81), 0.92, 1.3, amp=0.13, pan=0.2, decay=0.55)
    add_note(buf, midi(38), 0.08, 1.8, amp=0.16, decay=0.9, harmonics=(1.0, 0.2))
    return buf


def make_final() -> np.ndarray:
    # Original 10-second thinking arpeggio over a four-chord progression.
    beat = 0.3
    chords = [
        (45, (57, 60, 64, 69)),  # A minor
        (41, (53, 57, 60, 65)),  # F major
        (48, (60, 64, 67, 72)),  # C major
        (43, (55, 59, 62, 67)),  # G major
    ]
    pattern = (0, 1, 2, 3, 2, 1, 2, 3)
    total = beat * 8 * len(chords)
    buf = np.zeros((int((total + 0.5) * SR), 2), dtype=np.float64)
    for bar, (root, tones) in enumerate(chords):
        start = bar * beat * 8
        add_note(
            buf,
            midi(root),
            start,
            beat * 8,
            amp=0.14,
            pan=0.0,
            attack=0.04,
            release=0.3,
            harmonics=(1.0, 0.22, 0.08),
        )
        for step, idx in enumerate(pattern):
            add_note(
                buf,
                midi(tones[idx]),
                start + step * beat,
                beat * 1.8,
                amp=0.115 if step % 2 == 0 else 0.09,
                decay=0.45,
                pan=-0.28 if step % 2 == 0 else 0.28,
                harmonics=(1.0, 0.25, 0.08),
            )
    # Gentle fade in/out so it can loop or cut off cleanly.
    n = len(buf)
    fade_in = int(0.4 * SR)
    fade_out = int(1.2 * SR)
    buf[:fade_in] *= np.linspace(0.0, 1.0, fade_in)[:, None]
    buf[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)[:, None]
    return buf


def make_applause() -> np.ndarray:
    rng = np.random.default_rng(20261224)
    dur = 3.5
    buf = np.zeros((int(dur * SR), 2), dtype=np.float64)
    # Many short noise grains clustered like a small audience clapping.
    count = 520
    starts = rng.beta(2.2, 2.6, size=count) * (dur - 0.15)
    for start in starts:
        add_noise_burst(
            buf,
            rng,
            float(start),
            float(rng.uniform(0.012, 0.045)),
            float(rng.uniform(0.02, 0.075)),
            float(rng.uniform(-0.8, 0.8)),
        )
    # Soft continuous room/crowd bed.
    bed = rng.standard_normal(len(buf))
    bed = np.convolve(bed, np.ones(24) / 24.0, mode="same")
    t = np.arange(len(buf)) / SR
    swell = np.sin(np.pi * np.clip(t / dur, 0.0, 1.0)) ** 0.8
    bed_env = bed * swell * 0.14
    buf[:, 0] += bed_env
    buf[:, 1] += np.roll(bed_env, 137)
    return buf


def make_stumped() -> np.ndarray:
    buf = np.zeros((int(0.8 * SR), 2), dtype=np.float64)
    for i, note in enumerate((64, 59, 55)):
        add_note(
            buf,
            midi(note),
            0.02 + i * 0.19,
            0.45,
            amp=0.24,
            decay=0.2,
            pan=-0.15 + i * 0.15,
            harmonics=(1.0, 0.45, 0.2, 0.08),
        )
    return buf


def make_intro() -> np.ndarray:
    buf = np.zeros((int(4.5 * SR), 2), dtype=np.float64)
    # Short original fanfare cue (the file is not currently triggered in-game).
    motif = [(57, 0.0, 0.42), (64, 0.2, 0.42), (69, 0.4, 0.42), (73, 0.6, 0.8),
             (76, 0.95, 0.5), (81, 1.15, 1.7)]
    for note, at, dur in motif:
        add_note(
            buf,
            midi(note),
            at,
            dur * 2.2,
            amp=0.2,
            decay=0.75,
            pan=-0.25 + (at % 0.8),
        )
    for note, pan in ((45, -0.3), (52, 0.2), (57, -0.15), (64, 0.3)):
        add_note(buf, midi(note), 1.15, 3.1, amp=0.11, pan=pan, decay=1.3, attack=0.05)
    n = len(buf)
    buf[-int(0.8 * SR):] *= np.linspace(1.0, 0.0, int(0.8 * SR))[:, None]
    return buf


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, maker in (
        ("board_fill.wav", make_board_fill),
        ("dd.wav", make_dd),
        ("final.wav", make_final),
        ("applause.wav", make_applause),
        ("stumped.wav", make_stumped),
        ("intro.wav", make_intro),
    ):
        write_wav(name, maker())


if __name__ == "__main__":
    main()
