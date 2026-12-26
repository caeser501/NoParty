r"""Generate ``sessions/testgame`` - a full demo session covering every feature.

Creates:
  * PNG images drawn with Qt (rainbow, sunset, bullseye, video/reveal cards)
  * WAV audio generated with the standard library (two beeps, mystery melody)
  * MP4 videos encoded with ffmpeg (needs ``ffmpeg`` on PATH)
  * ``session.json`` with 3 boards (×1 / ×1.5 / ×2), every question type,
    boost clues (text/image/audio/audio-video-reveal), a deliberately missing
    audio file, and a Final Jeopardy question.

Run from the repo root:

    .\.venv\Scripts\python.exe scripts\make_testgame.py
"""

from __future__ import annotations

import math
import os
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parents[1]
SESSION_DIR = REPO_ROOT / "sessions" / "testgame"
MEDIA_DIR = SESSION_DIR / "media"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PyQt6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
)
from jparty.session import validate_session, write_session_json  # noqa: E402


# ---------------------------------------------------------------- images


_QT_APP = None


def _app():
    global _QT_APP
    _QT_APP = QGuiApplication.instance() or QGuiApplication([])
    return _QT_APP


def _image(w: int, h: int, bg: str) -> tuple[QImage, QPainter]:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(bg))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    return img, painter


def _font(size: int, bold: bool = True) -> QFont:
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def _save(img: QImage, name: str):
    path = MEDIA_DIR / name
    assert img.save(str(path)), f"failed to save {path}"
    print(f"wrote {path} ({path.stat().st_size} bytes)")


def make_rainbow():
    img, p = _image(800, 600, "#1b1033")
    colors = [
        "#e63946", "#f77f00", "#fcbf49", "#52b788",
        "#277da1", "#4d4dff", "#9d4edd",
    ]
    stripe_w = 80
    x0 = (800 - stripe_w * len(colors)) // 2
    for i, c in enumerate(colors):
        p.fillRect(x0 + i * stripe_w, 110, stripe_w, 380, QColor(c))
    p.setPen(QPen(QColor("#fbf6e9"), 4))
    p.drawRect(x0 - 8, 102, stripe_w * len(colors) + 16, 396)
    p.setFont(_font(30))
    p.setPen(QColor("#fbf6e9"))
    p.drawText(
        QRectF(0, 520, 800, 50),
        Qt.AlignmentFlag.AlignCenter,
        "TESTGAME IMAGE CLUE",
    )
    p.end()
    _save(img, "image_rainbow.png")


def make_sunset():
    img, p = _image(800, 600, "#20143a")
    grad = QLinearGradient(0, 0, 0, 600)
    grad.setColorAt(0.0, QColor("#2b1055"))
    grad.setColorAt(0.55, QColor("#7b2cbf"))
    grad.setColorAt(1.0, QColor("#ff9e00"))
    p.fillRect(0, 0, 800, 600, grad)
    # sun with rays
    p.setPen(QPen(QColor("#ffd166"), 8))
    for i in range(12):
        ang = i * math.pi / 6
        x1 = 400 + math.cos(ang) * 170
        y1 = 300 + math.sin(ang) * 170
        x2 = 400 + math.cos(ang) * 235
        y2 = 300 + math.sin(ang) * 235
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ff8c00"))
    p.drawEllipse(QPointF(400, 300), 150, 150)
    p.setBrush(QColor("#ffd166"))
    p.drawEllipse(QPointF(400, 300), 110, 110)
    p.end()
    _save(img, "pixel_sunset.png")


def make_target():
    img, p = _image(800, 600, "#101528")
    pen = QPen(QColor("#f4f1de"), 3)
    p.setPen(pen)
    rings = [
        (250, "#1d3557"),
        (210, "#f4f1de"),
        (170, "#277da1"),
        (130, "#f4f1de"),
        (90, "#e63946"),
    ]
    for r, c in rings:
        p.setPen(QPen(QColor("#0b0f1c"), 4))
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(400, 300), r, r)
    p.end()
    _save(img, "zoom_target.png")


def make_video_frame():
    img, p = _image(800, 450, "#102a43")
    p.fillRect(0, 0, 800, 450, QColor("#102a43"))
    p.setPen(QPen(QColor("#52b788"), 6))
    p.drawRect(20, 20, 760, 410)
    p.setPen(QColor("#fbf6e9"))
    p.setFont(_font(56))
    p.drawText(
        QRectF(40, 130, 720, 90),
        Qt.AlignmentFlag.AlignCenter,
        "TEST VIDEO CLIP",
    )
    p.setFont(_font(26, bold=False))
    p.setPen(QColor("#9fe7c0"))
    p.drawText(
        QRectF(40, 230, 720, 60),
        Qt.AlignmentFlag.AlignCenter,
        "Pause on buzz · Resume / Restart from the moderator panel",
    )
    p.end()
    _save(img, "video_frame.png")


def make_mystery_frame():
    img, p = _image(800, 450, "#24123f")
    p.fillRect(0, 0, 800, 450, QColor("#24123f"))
    p.setPen(QPen(QColor("#f6bd60"), 5))
    p.drawRect(18, 18, 764, 414)
    p.setFont(_font(34))
    p.setPen(QColor("#d0bfff"))
    p.drawText(QRectF(40, 100, 720, 60), Qt.AlignmentFlag.AlignCenter, "ANSWER")
    p.setFont(_font(72))
    p.setPen(QColor("#f6bd60"))
    p.drawText(
        QRectF(40, 170, 720, 110),
        Qt.AlignmentFlag.AlignCenter,
        "MYSTERY SHOW",
    )
    p.setFont(_font(24, bold=False))
    p.setPen(QColor("#fbf6e9"))
    p.drawText(
        QRectF(40, 310, 720, 60),
        Qt.AlignmentFlag.AlignCenter,
        "video reveal after judging",
    )
    p.end()
    _save(img, "mystery_frame.png")


# ---------------------------------------------------------------- audio


def _write_wav(path: Path, segments, rate: int = 44100, volume: float = 0.55):
    """segments: list of (freq_hz or None, seconds)."""
    frames = bytearray()
    for freq, secs in segments:
        n = int(secs * rate)
        fade = max(1, min(rate // 30, n // 4))
        for i in range(n):
            if freq is None:
                sample = 0
            else:
                env = min(1.0, i / fade, (n - 1 - i) / fade)
                sample = int(32767 * volume * env
                             * math.sin(2 * math.pi * freq * i / rate))
            frames += struct.pack("<h", sample)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    print(f"wrote {path} ({path.stat().st_size} bytes)")


def make_audio():
    _write_wav(
        MEDIA_DIR / "beeps.wav",
        [(None, 0.25), (880, 0.35), (None, 0.35), (880, 0.35), (None, 0.25)],
    )
    _write_wav(
        MEDIA_DIR / "mystery_audio.wav",
        [
            (523.25, 0.45), (659.25, 0.45), (783.99, 0.60), (None, 0.15),
            (659.25, 0.45), (523.25, 0.55),
        ],
    )


# ---------------------------------------------------------------- video


def _ffmpeg_video(frame_png: str, out_name: str, seconds: int, freq: int):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg is required to generate the testgame videos")
    out = MEDIA_DIR / out_name
    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-loop", "1", "-framerate", "24", "-i", str(MEDIA_DIR / frame_png),
        "-f", "lavfi", "-i",
        f"sine=frequency={freq}:sample_rate=44100:duration={seconds}",
        "-t", str(seconds),
        "-vf", "scale=800:450,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-c:a", "aac", "-b:a", "64k", "-shortest",
        "-movflags", "+faststart", str(out),
    ]
    subprocess.run(cmd, check=True)
    print(f"wrote {out} ({out.stat().st_size} bytes)")


def make_videos():
    _ffmpeg_video("video_frame.png", "video_clip.mp4", 6, 330)
    _ffmpeg_video("mystery_frame.png", "mystery_reveal.mp4", 5, 440)


# ---------------------------------------------------------------- session


def spec(type_, question, answer, boost=False, **extra):
    d = {
        "type": type_,
        "question": question,
        "answer": answer,
        "boost": bool(boost),
    }
    d.update(extra)
    return d


def img(question, answer, boost=False, name="image_rainbow.png"):
    return spec("image", question, answer, boost, image=f"media/{name}")


def pixel(question, answer, boost=False, pixel_size=60, duration=10,
          name="pixel_sunset.png"):
    return spec(
        "pixel_image", question, answer, boost,
        image=f"media/{name}", pixel_size=pixel_size, duration=duration,
    )


def zoom(question, answer, boost=False, start_zoom=8, end_zoom=1,
         duration=10, name="zoom_target.png"):
    return spec(
        "zoom_image", question, answer, boost,
        image=f"media/{name}", start_zoom=start_zoom, end_zoom=end_zoom,
        duration=duration,
    )


def audio(question, answer, boost=False, name="beeps.wav"):
    return spec("audio", question, answer, boost, audio=f"media/{name}")


def video(question, answer, boost=False):
    return spec("video", question, answer, boost, video="media/video_clip.mp4")


def reveal(question, answer, boost=False):
    return spec(
        "audio_video_reveal", question, answer, boost,
        audio="media/mystery_audio.wav", video="media/mystery_reveal.mp4",
    )


def image_reveal(question, answer, boost=False):
    return spec(
        "image_video_reveal", question, answer, boost,
        image="media/image_rainbow.png", video="media/mystery_reveal.mp4",
    )


def spotify(question, answer, url):
    return spec("spotify", question, answer, url=url)


def text(question, answer, boost=False):
    return spec("text", question, answer, boost)


def make_boards():
    # ---- board 1: every question type + boosts ---------------------------
    b1_cats = [
        ("Text & Basics", [
            text(
                "This is a plain text clue. It stays visible on the display; "
                "the first buzz pauses any media/effects immediately.",
                "A plain text clue",
            ),
            text(
                "Wrong answers lose the clue's value. A team on 0 misses this "
                "200-point clue - what is their score now?",
                "-200",
            ),
            text(
                "BOOST: assign this clue to a team from the moderator panel; "
                "its captain wagers 0-1000 on the phone, and only that team "
                "can answer.",
                "A boost clue",
                boost=True,
            ),
            img("How many coloured stripes are in this image?", "Seven"),
            img(
                "BOOST image clue: assign it; after the captain's wager that "
                "team has the floor automatically. How many stripes?",
                "Seven",
                boost=True,
            ),
        ]),
        ("Effects", [
            pixel(
                "The image starts heavily pixelated and clears over 10 seconds. "
                "What colour is the big circle in the centre?",
                "Orange",
                pixel_size=60, duration=10,
            ),
            pixel(
                "Quick pixel reveal (small blocks, 5 seconds): what shape is in "
                "the middle?",
                "A circle (the sun)",
                pixel_size=20, duration=5,
            ),
            zoom(
                "This image zooms out over 10 seconds. What is in the centre?",
                "A red bullseye",
                start_zoom=8, end_zoom=1, duration=10,
            ),
            zoom(
                "Faster zoom (6 seconds): what colour is the centre circle?",
                "Red",
                start_zoom=4, end_zoom=1.2, duration=6,
            ),
            pixel(
                "Pause / Restart test: this slow reveal runs for 20 seconds. "
                "What colour is the big circle in the centre?",
                "Orange",
                pixel_size=10, duration=20,
            ),
        ]),
        ("Audio", [
            audio("How many beeps are in this audio clip?", "Two"),
            audio(
                "Buzz while this plays: the audio pauses immediately until "
                "judging or host resume.",
                "Two beeps",
            ),
            audio(
                "This audio file is missing on purpose. The session should "
                "still load with a warning and show 'audio unavailable'.",
                "Audio is optional",
                name="optional_missing_audio.wav",
            ),
            audio(
                "BOOST audio clue: assign to a team, let the captain wager, "
                "then only that team answers. How many beeps?",
                "Two",
                boost=True,
            ),
            audio(
                "Use Pause, Resume, Stop and Restart on this audio clue from "
                "the moderator panel.",
                "Transport controls",
            ),
        ]),
        ("Video & Reveal", [
            image_reveal(
                "Guess the hidden clip from the image. The answer video and "
                "caption appear only after judging or Show answer.",
                "MYSTERY SHOW",
            ),
            video(
                "Watch the clip, then buzz: media pauses immediately at that "
                "frame until judged or resumed.",
                "TEST VIDEO CLIP",
            ),
            video(
                "Try Stop and Restart on the moderator panel while this video "
                "plays.",
                "TEST VIDEO CLIP",
            ),
            reveal(
                "Play the audio only. What is the name of the 'show'? The "
                "answer video appears only after judging.",
                "MYSTERY SHOW",
            ),
            reveal(
                "BOOST audio-video reveal: assign, wager (that team gets the "
                "floor), judge. The answer video reveals after judging or Show "
                "answer.",
                "MYSTERY SHOW",
                boost=True,
            ),
        ]),
        ("Spotify & Controls", [
            spotify(
                "Spotify test: press 'Spotify' on the moderator "
                "panel (opens the link on the host laptop at t=15). Buzz on "
                "this question pauses/resumes the OS media player (Spotify).",
                "Manual Spotify playback",
                "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT?t=15",
            ),
            spotify(
                "Second Spotify link (timestamp 30s). Press 'Spotify' "
                "and control playback manually; buzzing pauses and "
                "judging resumes Spotify.",
                "Manual Spotify playback",
                "https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b?t=30",
            ),
            text(
                "Custom points: set any amount in the moderator panel and "
                "award or deduct it from a team.",
                "Arbitrary points",
            ),
            img(
                "Mixed image question: what are the colours of the outer "
                "stripes?",
                "Red and violet",
            ),
            text(
                "Wrong answer test: buzz, answer wrong - the answer stays "
                "hidden and the other teams can buzz again. Use 'Show answer' "
                "or Close clue to end it.",
                "No score change on close",
            ),
        ]),
    ]

    # ---- board 2: ×1.5, plenty of media and boosts -----------------------
    values = [150, 300, 450, 600, 750]
    b2_cats = [
        ("Multiplier Math", [
            text(
                f"At x1.5 this row is worth {v} points. How many points does a "
                "wrong answer cost?",
                f"-{v}",
            )
            for v in values
        ]),
        ("Media Mix", [
            img("What are the first and last stripe colours?", "Red and violet"),
            pixel(
                "Quick pixel reveal: what shape is in the centre?",
                "An orange circle",
                pixel_size=30, duration=7,
            ),
            zoom(
                "Zoom out: what colour is the centre?",
                "Red",
                start_zoom=6, end_zoom=1.2, duration=8,
            ),
            audio("How many beeps are in this clip?", "Two"),
            video("What words are in the clip?", "TEST VIDEO CLIP"),
        ]),
        ("Boost Bench", [
            text(
                "BOOST (x1.5): assign to a team; its captain wagers 0-1000 "
                "and that team gets the floor automatically (no buzz).",
                "Boost",
                boost=True,
            ),
            text("A plain clue for contrast.", "Plain clue"),
            img(
                "BOOST image (x1.5): how many stripes?",
                "Seven",
                boost=True,
            ),
            text(
                "Use the custom Point adjust box to add 150 points to a team.",
                "150",
            ),
            audio(
                "BOOST audio (x1.5): how many beeps?",
                "Two",
                boost=True,
            ),
        ]),
        ("Reveal & Links", [
            reveal("Guess the show; the answer video reveals after judging.",
                   "MYSTERY SHOW"),
            spotify(
                "Open this Spotify link from the moderator panel (t=30).",
                "Manual Spotify playback",
                "https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b?t=30",
            ),
            video("Pause on buzz and resume after judging.", "TEST VIDEO CLIP"),
            audio("Pause and resume this audio from the moderator panel.",
                  "Two beeps"),
            img("How many stripes are in this image?", "Seven"),
        ]),
        ("Text Only", [
            text("What is 2 + 2?", "4"),
            text("Which direction does the sun rise from?", "East"),
            text("How many sides does a hexagon have?", "Six"),
            text("What is the capital of France?", "Paris"),
            text("How many minutes are in an hour?", "60"),
        ]),
    ]

    # ---- board 3: ×2.0 ----------------------------------------------------
    values3 = [200, 400, 600, 800, 1000]
    b3_cats = [
        ("Double Points", [
            text(
                f"At x2 this clue is worth {v} points. How much for a correct "
                "answer?",
                f"+{v}",
            )
            for v in values3
        ]),
        ("Media Remix", [
            img("What colour is the middle stripe?", "Green"),
            pixel(
                "Pixel reveal (x2): what colour is the big circle?",
                "Orange",
                pixel_size=45, duration=8,
            ),
            zoom(
                "Zoom (x2): what colour is the bullseye centre?",
                "Red",
                start_zoom=10, end_zoom=1, duration=9,
            ),
            audio("How many beeps?", "Two"),
            video("What words are in the clip?", "TEST VIDEO CLIP"),
        ]),
        ("Boost Zone", [
            text(
                "BOOST (x2): assign it, wait for the captain's wager, then "
                "that team has the floor automatically.",
                "Boost",
                boost=True,
            ),
            img(
                "BOOST image (x2): how many stripes?",
                "Seven",
                boost=True,
            ),
            reveal(
                "BOOST audio→video (x2): the answer video reveals after "
                "judging.",
                "MYSTERY SHOW",
                boost=True,
            ),
            text("Normal clue between boosts.", "Normal"),
            text("Another normal clue.", "Normal"),
        ]),
        ("Final Prep", [
            reveal("Name the show from the audio; video reveals on judging.",
                   "MYSTERY SHOW"),
            spotify(
                "Open the Spotify link manually from the host panel.",
                "Manual Spotify playback",
                "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT?t=15",
            ),
            video("Pause this video with a buzz.", "TEST VIDEO CLIP"),
            audio("Missing audio by design (warning only).", "Audio is optional",
                  name="optional_missing_audio.wav"),
            img("How many stripes?", "Seven"),
        ]),
        ("Odd One Out", [
            text("Which is heavier: a kilogram of feathers or a kilogram of steel?",
                 "The same"),
            text("How many continents are there?", "Seven"),
            text("Which planet is known as the Red Planet?", "Mars"),
            text("What is 10 x 10?", "100"),
            text("Name the closest star to Earth.", "The Sun"),
        ]),
    ]

    boards = []
    for bi, (name, mult, cats) in enumerate(
        [
            ("Feature Tour", 1.0, b1_cats),
            ("Double Trouble", 1.5, b2_cats),
            ("Champion Round", 2.0, b3_cats),
        ],
        start=1,
    ):
        cat_data = []
        for ci, (cat_name, clues) in enumerate(cats, start=1):
            assert len(clues) == 5, (name, cat_name, len(clues))
            qs = []
            for qi, clue in enumerate(clues, start=1):
                qd = {"id": f"b{bi}c{ci}q{qi}"}
                qd.update(clue)
                qs.append(qd)
            cat_data.append({"name": cat_name, "questions": qs})
        boards.append({
            "id": f"board-{bi}",
            "name": name,
            "multiplier": mult,
            "categories": cat_data,
        })
    return boards


def make_session():
    data = {
        "schema_version": 1,
        "name": "NoParty Testgame - All Features",
        "teams": [
            {"id": "alpha", "name": "Alpha Testers"},
            {"id": "beta", "name": "Beta Buzzers"},
            {"id": "gamma", "name": "Gamma Gamers"},
        ],
        "boards": make_boards(),
        "final_jeopardy": {
            "category": "Test Finale",
            "question": (
                "What round comes after the last board, where captains wager "
                "0 up to their score (or up to 1000 if negative) and submit an "
                "answer, reviewed in ascending score order?"
            ),
            "answer": "Final Jeopardy",
        },
    }
    return data


def main():
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is required to generate the testgame videos")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    (MEDIA_DIR / "optional_missing_audio.wav").unlink(missing_ok=True)
    _app()
    make_rainbow()
    make_sunset()
    make_target()
    make_video_frame()
    make_mystery_frame()
    make_audio()
    make_videos()
    data = make_session()
    errors = validate_session(data)
    if errors:
        raise SystemExit("testgame session invalid:\n" + "\n".join(errors))
    path = write_session_json(SESSION_DIR, data)
    print(f"wrote {path}")
    n_clues = sum(
        len(c["questions"]) for b in data["boards"] for c in b["categories"]
    )
    print(
        f"testgame: {len(data['teams'])} teams, {len(data['boards'])} boards, "
        f"{n_clues} clues"
    )


if __name__ == "__main__":
    main()
