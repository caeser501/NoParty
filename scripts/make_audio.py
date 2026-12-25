"""Generate NoParty's four original synthesized sound cues.

Outputs in ``jparty/data/``:
  - ``boost.wav``  — rising boost-question sting
  - ``buzzer.wav`` — short buzzer-test / buzz-in chirp
  - ``right.wav``  — positive chime for correct answers
  - ``wrong.wav``  — descending wrong-answer cue

Every file is synthesized from scratch with numpy sine/noise generators; no
third-party recordings or samples are used. Run from the repo root:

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


def make_right() -> np.ndarray:
    buf = np.zeros((int(2.6 * SR), 2), dtype=np.float64)
    # Bright rising arpeggio resolving into a warm major chord.
    for note, at in ((69, 0.00), (73, 0.10), (76, 0.20), (81, 0.30)):
        add_note(buf, midi(note), at, 1.35, amp=0.23, decay=0.48, pan=-0.15 + at)
    for note, pan in ((57, -0.35), (64, 0.15), (69, -0.1), (73, 0.3)):
        add_note(
            buf,
            midi(note),
            0.40,
            2.1,
            amp=0.11,
            pan=pan,
            decay=1.0,
            attack=0.05,
            release=0.45,
        )
    add_note(buf, midi(88), 0.68, 1.6, amp=0.06, pan=0.25, decay=0.7)
    return buf


def make_wrong() -> np.ndarray:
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


def make_boost() -> np.ndarray:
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


def make_buzzer() -> np.ndarray:
    buf = np.zeros((int(0.26 * SR), 2), dtype=np.float64)
    # Short two-tone chirp designed to stay crisp when spammed in the test page.
    add_note(
        buf, 880.0, 0.0, 0.16, amp=0.30, decay=0.16,
        harmonics=(1.0, 0.45, 0.25, 0.12), attack=0.004, release=0.03,
    )
    add_note(
        buf, 1174.66, 0.055, 0.19, amp=0.27, decay=0.18,
        harmonics=(1.0, 0.35, 0.15), attack=0.004, release=0.04,
    )
    return buf


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, maker in (
        ("right.wav", make_right),
        ("wrong.wav", make_wrong),
        ("boost.wav", make_boost),
        ("buzzer.wav", make_buzzer),
    ):
        write_wav(name, maker())


if __name__ == "__main__":
    main()
