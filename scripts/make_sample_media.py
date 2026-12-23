r"""Generate placeholder media for ``sessions/sample`` — pure Python, no PIL.

PNGs are written with ``zlib`` + ``struct`` (8-bit RGB), the WAV with the
built-in ``wave`` module. Run from the repo root::

    .\.venv\Scripts\python.exe scripts\make_sample_media.py
"""

from __future__ import annotations

import math
import struct
import wave
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MEDIA_DIR = REPO_ROOT / "sessions" / "sample" / "media"

WIDTH = 800
HEIGHT = 600


# ---------------------------------------------------------------- PNG


def _chunk(tag: bytes, data: bytes) -> bytes:
    """One PNG chunk: length, tag, data, CRC32."""
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def write_png(path: Path, pixel) -> None:
    """Write an 800x600 8-bit RGB PNG.

    ``pixel(x, y)`` must return an ``(r, g, b)`` tuple of ints in 0..255.
    """
    raw = bytearray()
    for y in range(HEIGHT):
        raw.append(0)  # filter type 0 (None) for every scanline
        for x in range(WIDTH):
            r, g, b = pixel(x, y)
            raw += bytes((r, g, b))

    ihdr = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)  # 8-bit RGB
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    print(f"wrote {path} ({len(png)} bytes)")


def _lerp(c1, c2, t):
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * t)) for i in range(3))


def make_space() -> None:
    """Deep-space vertical gradient: midnight blue -> nebula purple."""
    top, bottom = (8, 10, 38), (96, 34, 128)

    def pixel(x, y):
        return _lerp(top, bottom, y / (HEIGHT - 1))

    write_png(MEDIA_DIR / "space.png", pixel)


def make_pixel() -> None:
    """Diagonal stripes in warm tones (for the pixel-reveal clue)."""
    a, b = (240, 166, 60), (200, 62, 62)

    def pixel(x, y):
        return a if ((x + y) // 32) % 2 == 0 else b

    write_png(MEDIA_DIR / "pixel.png", pixel)


def make_zoom() -> None:
    """Concentric rings — something interesting to zoom into."""
    dark, light = (18, 60, 96), (120, 200, 230)
    cx, cy = WIDTH / 2, HEIGHT / 2

    def pixel(x, y):
        d = math.hypot(x - cx, y - cy)
        t = (math.sin(d / 18.0) + 1.0) / 2.0
        return _lerp(dark, light, t)

    write_png(MEDIA_DIR / "zoom.png", pixel)


def make_checker() -> None:
    """Classic 8x8 checkerboard (100 px squares)."""
    light, dark = (245, 245, 240), (40, 44, 52)

    def pixel(x, y):
        return light if (x // 100 + y // 100) % 2 == 0 else dark

    write_png(MEDIA_DIR / "checker.png", pixel)


# ---------------------------------------------------------------- WAV


def make_tone(seconds: float = 2.0, rate: int = 44100, freq: float = 440.0) -> None:
    """A short 440 Hz sine tone, 16-bit mono, with 0.1 s fades to avoid clicks."""
    n = int(seconds * rate)
    fade = rate // 10
    frames = bytearray()
    for i in range(n):
        amp = min(1.0, i / fade, (n - 1 - i) / fade)
        value = int(12000 * amp * math.sin(2.0 * math.pi * freq * i / rate))
        frames += struct.pack("<h", value)
    path = MEDIA_DIR / "tone.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    print(f"wrote {path} ({len(frames)} bytes of audio data)")


def main() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    make_space()
    make_pixel()
    make_zoom()
    make_checker()
    make_tone()


if __name__ == "__main__":
    main()
