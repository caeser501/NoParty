"""Tests for resilience guards added after the performance/QA audit."""

from __future__ import annotations

import asyncio
import sys
import time
import types

import pytest


def test_send_media_action_times_out_instead_of_hanging(qapp, monkeypatch):
    from jparty import media as media_mod

    class SlowManager:
        @staticmethod
        async def request_async():
            await asyncio.sleep(5)

    fake = types.ModuleType("winrt.windows.media.control")
    fake.GlobalSystemMediaTransportControlsSessionManager = SlowManager
    monkeypatch.setitem(sys.modules, "winrt.windows.media.control", fake)
    monkeypatch.setattr(media_mod.sys, "platform", "win32")
    monkeypatch.setattr(media_mod, "MEDIA_ACTION_TIMEOUT_SEC", 0.05)
    started = time.monotonic()
    assert media_mod.send_media_action("pause") is False
    assert time.monotonic() - started < 0.5


def test_sound_engine_debounces_identical_cue(qapp, tmp_path, monkeypatch):
    from jparty import audio as audio_mod

    cue = tmp_path / "cue.wav"
    cue.write_bytes(b"RIFF")

    class FakePlayer:
        def __init__(self):
            self.calls = []

        def stop(self):
            self.calls.append("stop")

        def setSource(self, _url):
            self.calls.append("setSource")

        def play(self):
            self.calls.append("play")

    engine = audio_mod.SoundEngine()
    fake = FakePlayer()
    monkeypatch.setattr(engine, "_ensure_player", lambda: fake)
    monkeypatch.setattr(audio_mod, "resource_path", lambda name: str(cue))
    engine._do_play("cue.wav")
    engine._do_play("cue.wav")
    assert fake.calls.count("play") == 1
    engine._last_played["cue.wav"] -= audio_mod.SFX_DEBOUNCE_SEC + 0.01
    engine._do_play("cue.wav")
    assert fake.calls.count("play") == 2
    engine.deleteLater()


def test_fitted_text_layout_is_cached(qapp):
    from jparty.question_widget import _FIT_CACHE, _fit_text_layout

    _FIT_CACHE.clear()
    first = _fit_text_layout("HELLO WORLD", 400, 240, 80, 14, 0.93)
    second = _fit_text_layout("HELLO WORLD", 400, 240, 80, 14, 0.93)
    assert first is second
    assert len(_FIT_CACHE) == 1


def test_app_icon_assets_are_transparent_multi_size_and_wired(qapp):
    from pathlib import Path

    from PyQt6.QtGui import QIcon, QImage

    from jparty.environ import resource_path
    from jparty import theme

    root = Path(__file__).resolve().parents[1]
    png = root / "resources" / "icon.png"
    ico = root / "resources" / "icon.ico"
    assert png.is_file() and ico.is_file()
    assert (root / "jparty" / "data" / "icon.ico").is_file()
    assert (root / "jparty" / "buzzer" / "static" / "favicon.ico").is_file()
    assert resource_path("icon.ico").endswith("icon.ico")
    img = QImage(str(png))
    assert not img.isNull()
    assert img.width() == 512 and img.height() == 512
    assert img.hasAlphaChannel()
    assert img.pixelColor(0, 0).alpha() == 0  # transparent background
    assert img.pixelColor(256, 256).alpha() > 0  # opaque tile content
    icon = QIcon(str(ico))
    assert not icon.isNull()
    sizes = {(size.width(), size.height()) for size in icon.availableSizes()}
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes
    assert "setWindowIcon" in (root / "jparty" / "main.py").read_text(
        encoding="utf-8"
    )


def test_sound_effects_share_the_same_peak_volume():
    import wave
    from pathlib import Path

    import numpy as np

    root = Path(__file__).resolve().parents[1]
    data_dir = root / "jparty" / "data"
    names = ["boost.wav", "buzzer.wav", "right.wav", "wrong.wav"]
    peaks = {}
    for name in names:
        with wave.open(str(data_dir / name), "rb") as w:
            assert w.getframerate() == 44100
            assert w.getnchannels() == 2 and w.getsampwidth() == 2
            raw = w.readframes(w.getnframes())
        samples = np.frombuffer(raw, dtype="<i2")
        peaks[name] = int(np.max(np.abs(samples.astype(np.int32))))
    # All cues peak at -1 dBFS (29204) so no effect is noticeably louder.
    assert set(peaks.values()) == {29204}
