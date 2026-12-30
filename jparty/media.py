"""Question media engine.

Renders the media of the currently displayed question on the player display
and provides the single transport hook used by the buzz logic and the
moderator panel:

  - :meth:`QuestionMediaWidget.pause`  freezes any playing media *and* any
    running pixelation/zoom effect at its current state (buzz rule 2.3);
  - :meth:`QuestionMediaWidget.resume` continues from exactly that state;
  - ``stop()`` / ``restart()`` reset the effect and playback.

Supported question types (see :mod:`jparty.session`): ``image``,
``pixel_image``, ``zoom_image``, ``video``, ``audio``,
``audio_video_reveal``, ``image_video_reveal`` and ``spotify``. ``text``
questions show no media. On answer reveal, non-text media stays visible and
the answer text is shown in a compact caption beneath it.

All effects are driven by a QTimer on the GUI thread, so pausing is just
stopping the timer - there is no native code to race with.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.session import MAX_PIXEL_SIZE, MAX_ZOOM, Question, Session

logger = logging.getLogger(__name__)

MEDIA_ACTION_TIMEOUT_SEC = 1.0
SPOTIFY_IDENTITY_TIMEOUT_SEC = 0.5
SPOTIFY_SEEK_TIMEOUT_SEC = 6.0

_EFFECT_TICK_MS = 50  # effect animation granularity
_EFFECT_SPEEDS = (1, 2, 3)
_SPOTIFY_KINDS = {
    "track", "album", "playlist", "artist", "episode", "show",
    "audiobook", "user",
}


def _safe_float(value, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return float(default)
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return number if math.isfinite(number) else float(default)


def _clamp_pixel_block(value) -> int:
    try:
        number = int(round(_safe_float(value, 1.0)))
    except (TypeError, ValueError, OverflowError):
        number = 1
    return max(1, min(MAX_PIXEL_SIZE, number))


def _zoom_eased_progress(progress: float, easing: str) -> float:
    u = max(0.0, min(1.0, _safe_float(progress, 0.0)))
    if easing == "linear":
        return u
    return u * u * (3.0 - 2.0 * u)


def sample_zoom_keyframes(
    keyframes: list[dict], progress: float
) -> tuple[float, float, float] | None:
    """Return ``(zoom, focus_x, focus_y)`` at normalized playback progress.

    ``keyframes`` use percent (0..100) and must be sorted by percent. Each
    keyframe's ``easing`` controls the segment leaving it toward the next one.
    Progress before the first or after the last keyframe holds that keyframe.
    """
    if not isinstance(keyframes, (list, tuple)):
        return None
    frames = [k for k in keyframes if isinstance(k, dict)]
    if not frames:
        return None
    p = max(0.0, min(1.0, _safe_float(progress, 0.0))) * 100.0
    first = frames[0]
    first_percent = _safe_float(first.get("percent"), 0.0)
    if p <= first_percent:
        return (
            max(1.0, min(MAX_ZOOM, _safe_float(first.get("zoom"), 1.0))),
            _safe_float(first.get("focus_x"), 0.5),
            _safe_float(first.get("focus_y"), 0.5),
        )
    last = frames[-1]
    last_percent = _safe_float(last.get("percent"), 100.0)
    if p >= last_percent:
        return (
            max(1.0, min(MAX_ZOOM, _safe_float(last.get("zoom"), 1.0))),
            _safe_float(last.get("focus_x"), 0.5),
            _safe_float(last.get("focus_y"), 0.5),
        )
    for a, b in zip(frames, frames[1:]):
        ta = _safe_float(a.get("percent"), 0.0)
        tb = _safe_float(b.get("percent"), 100.0)
        if ta <= p <= tb:
            span = max(1e-9, tb - ta)
            u = (p - ta) / span
            u = _zoom_eased_progress(u, str(a.get("easing", "ease")))
            a_zoom = _safe_float(a.get("zoom"), 1.0)
            b_zoom = _safe_float(b.get("zoom"), 1.0)
            zoom = a_zoom + (b_zoom - a_zoom) * u
            a_fx = _safe_float(a.get("focus_x"), 0.5)
            b_fx = _safe_float(b.get("focus_x"), 0.5)
            fx = a_fx + (b_fx - a_fx) * u
            a_fy = _safe_float(a.get("focus_y"), 0.5)
            b_fy = _safe_float(b.get("focus_y"), 0.5)
            fy = a_fy + (b_fy - a_fy) * u
            return max(1.0, min(MAX_ZOOM, zoom)), fx, fy
    return (
        max(1.0, min(MAX_ZOOM, _safe_float(last.get("zoom"), 1.0))),
        _safe_float(last.get("focus_x"), 0.5),
        _safe_float(last.get("focus_y"), 0.5),
    )


def sample_pixel_keyframes(
    keyframes: list[dict], progress: float
) -> int | None:
    """Return the interpolated pixel block size at normalized progress."""
    if not isinstance(keyframes, (list, tuple)):
        return None
    frames = [k for k in keyframes if isinstance(k, dict)]
    if not frames:
        return None
    p = max(0.0, min(1.0, _safe_float(progress, 0.0))) * 100.0
    first = frames[0]
    if p <= _safe_float(first.get("percent"), 0.0):
        return _clamp_pixel_block(first.get("pixel_size"))
    last = frames[-1]
    if p >= _safe_float(last.get("percent"), 100.0):
        return _clamp_pixel_block(last.get("pixel_size"))
    for a, b in zip(frames, frames[1:]):
        ta = _safe_float(a.get("percent"), 0.0)
        tb = _safe_float(b.get("percent"), 100.0)
        if ta <= p <= tb:
            span = max(1e-9, tb - ta)
            u = (p - ta) / span
            u = _zoom_eased_progress(u, str(a.get("easing", "ease")))
            size = _clamp_pixel_block(a.get("pixel_size")) + (
                _clamp_pixel_block(b.get("pixel_size"))
                - _clamp_pixel_block(a.get("pixel_size"))
            ) * u
            return _clamp_pixel_block(size)
    return _clamp_pixel_block(last.get("pixel_size"))


def render_effect_frame(
    full: QPixmap,
    target,
    qtype: str,
    progress: float,
    *,
    pixel_size: int = 40,
    start_zoom: float = 6.0,
    end_zoom: float = 1.0,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
    keyframes: list[dict] | None = None,
) -> QPixmap:
    """Render one pixelation/zoom frame at an exact target size.

    Both playback and the editor preview call this, so scrubbed previews and
    the player display use identical geometry and focus behaviour.
    """
    if target.isEmpty():
        return QPixmap()
    t = max(0.0, min(1.0, _safe_float(progress, 0.0)))
    if qtype == "pixel_image":
        sampled_block = (
            sample_pixel_keyframes(keyframes, t) if keyframes else None
        )
        if sampled_block is not None:
            block = max(1, int(sampled_block))
        else:
            start_block = max(2, min(MAX_PIXEL_SIZE, _clamp_pixel_block(pixel_size)))
            block = max(
                1,
                min(
                    MAX_PIXEL_SIZE,
                    int(round(start_block + (1 - start_block) * t)),
                ),
            )
        if block <= 1:
            return full.scaled(
                target,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        # Pixel block size is defined in source-image pixels so the preview,
        # fullscreen preview, and player display all show the same mosaic
        # regardless of their rendered size.
        w = max(1, int(round(full.width() / block)))
        h = max(1, int(round(full.height() / block)))
        small = full.scaled(
            w, h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        return small.scaled(
            target,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )

    sampled = sample_zoom_keyframes(keyframes, t) if keyframes else None
    if sampled is not None:
        zoom, fx, fy = sampled
        zoom = max(1.0, min(MAX_ZOOM, _safe_float(zoom, 1.0)))
    else:
        z0 = max(1.0, min(MAX_ZOOM, _safe_float(start_zoom, 6.0)))
        z1 = max(1.0, min(MAX_ZOOM, _safe_float(end_zoom, 1.0)))
        zoom = z0 + (z1 - z0) * t
        fx = _safe_float(focus_x, 0.5)
        fy = _safe_float(focus_y, 0.5)
    iw, ih = float(full.width()), float(full.height())
    sw = max(1.0, min(iw, iw / zoom))
    sh = max(1.0, min(ih, ih / zoom))
    fx = max(0.0, min(1.0, fx))
    fy = max(0.0, min(1.0, fy))
    cx = min(max(fx * iw, sw / 2.0), iw - sw / 2.0)
    cy = min(max(fy * ih, sh / 2.0), ih - sh / 2.0)
    source = QRectF(cx - sw / 2.0, cy - sh / 2.0, sw, sh)
    frame = QPixmap(target)
    frame.fill(Qt.GlobalColor.transparent)
    painter = QPainter(frame)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(
        QRectF(0.0, 0.0, float(target.width()), float(target.height())),
        full,
        source,
    )
    painter.end()
    return frame


def _parse_spotify_time(raw: str) -> int | None:
    """Parse ``15``, ``1m30s``, ``1:30`` or ``0:15`` to seconds."""
    text = str(raw or "").strip().lower()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    # 1h2m3s / 1m30s / 30s
    import re

    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, secs = (int(v or 0) for v in match.groups())
        return hours * 3600 + minutes * 60 + secs
    # 1:30 or 1:02:03
    if ":" in text:
        pieces = text.split(":")
        if 2 <= len(pieces) <= 3 and all(piece.isdigit() for piece in pieces):
            nums = [int(piece) for piece in pieces]
            if len(nums) == 2:
                return nums[0] * 60 + nums[1]
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def spotify_start_seconds(url: str) -> int | None:
    """Return the requested start timestamp from a Spotify web/app link."""
    url = (url or "").strip()
    if url.startswith("spotify:"):
        if "#" not in url:
            return None
        seconds = _parse_spotify_time(url.split("#", 1)[1])
        return seconds if seconds is not None and seconds > 0 else None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host == "open.spotify.com":
        raw = parse_qs(parsed.query).get("t", [None])[0]
        if raw is None:
            return None
        seconds = _parse_spotify_time(raw)
        return seconds if seconds is not None and seconds > 0 else None
    return None


def spotify_uri(url: str) -> str:
    """Convert an open.spotify.com web link to a ``spotify:`` app URI.

    Timestamp fragments are stripped from the URI; the desktop app now seeks
    best-effort through Windows media controls (see spotify_start_seconds).
    """
    url = (url or "").strip()
    if url.startswith("spotify:"):
        base = url.split("#", 1)[0]
        parts = base.split(":")
        if (
            len(parts) >= 3
            and parts[1] in _SPOTIFY_KINDS
            and parts[2]
            and len(parts[2]) <= 64
            and all(c.isalnum() or c in "-_." for c in parts[2])
        ):
            return base
        return ""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host == "open.spotify.com":
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in _SPOTIFY_KINDS:
            kind, spotify_id = parts[0], parts[1]
            uri = f"spotify:{kind}:{spotify_id}"
            if kind == "user" and len(parts) >= 4 and parts[2] in ("playlist", "collection"):
                # open.spotify.com/user/<name>/playlist/<id>
                uri = f"spotify:user:{spotify_id}:playlist:{parts[3]}"
            return uri
    return url


def _spotify_identity_sync() -> tuple[str, str] | None:
    """Best-effort current Spotify title/artist snapshot (bounded)."""
    if sys.platform != "win32":
        return None
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )

        async def run():
            manager = await Manager.request_async()
            session = next(
                (
                    s
                    for s in manager.get_sessions()
                    if "spotify" in (s.source_app_user_model_id or "").lower()
                ),
                None,
            )
            if session is None:
                return None
            props = await session.try_get_media_properties_async()
            if not props or not props.title:
                return None
            return (props.title, props.artist or "")

        return asyncio.run(
            asyncio.wait_for(run(), timeout=SPOTIFY_IDENTITY_TIMEOUT_SEC)
        )
    except Exception:
        return None


def _seek_spotify_position_async(
    seconds: int,
    before: tuple[str, str] | None,
    cancel_event: threading.Event | None,
    timeout: float,
) -> bool:
    async def run() -> bool:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )

        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        target_ticks = int(round(float(seconds) * 10_000_000))
        while loop.time() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                return False
            session = None
            try:
                manager = await asyncio.wait_for(
                    Manager.request_async(), timeout=0.8
                )
                session = next(
                    (
                        s
                        for s in manager.get_sessions()
                        if "spotify" in (s.source_app_user_model_id or "").lower()
                    ),
                    None,
                )
            except Exception:
                session = None
            if session is not None:
                title = artist = None
                try:
                    props = await asyncio.wait_for(
                        session.try_get_media_properties_async(), timeout=0.5
                    )
                    if props is not None:
                        title = props.title
                        artist = props.artist or ""
                except Exception:
                    pass
                changed = (
                    before is None
                    or (title is not None and (title, artist or "") != before)
                )
                if changed:
                    try:
                        ok = await asyncio.wait_for(
                            session.try_change_playback_position_async(
                                target_ticks
                            ),
                            timeout=1.0,
                        )
                        if ok:
                            return True
                    except Exception:
                        pass
            await asyncio.sleep(0.15)
        return False

    try:
        return bool(asyncio.run(run()))
    except Exception:
        return False


def start_spotify_seek(
    seconds: int,
    before: tuple[str, str] | None = None,
    cancel_event: threading.Event | None = None,
    *,
    timeout: float = SPOTIFY_SEEK_TIMEOUT_SEC,
):
    """Seek Spotify to a timestamp in the background (Windows best-effort)."""
    if sys.platform != "win32" or int(seconds) <= 0:
        return None

    def worker() -> None:
        ok = _seek_spotify_position_async(
            int(seconds), before, cancel_event, timeout
        )
        if not ok:
            logger.info(
                "Spotify timestamp seek was not applied (%ss)", int(seconds)
            )

    thread = threading.Thread(
        target=worker, name="NoParty-SpotifySeek", daemon=True
    )
    thread.start()
    return thread


def send_media_action(action: str) -> bool:
    """Send an explicit ``play`` or ``pause`` to the active media session.

    On Windows this uses the Global System Media Transport Controls so it
    never toggles the wrong way if the user paused/played Spotify manually.
    """
    action = (action or "").lower()
    if action not in ("play", "pause"):
        return False
    if sys.platform == "win32":
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
            )

            async def run():
                manager = await Manager.request_async()
                sessions = list(manager.get_sessions())
                session = next(
                    (
                        s
                        for s in sessions
                        if "spotify" in (s.source_app_user_model_id or "").lower()
                    ),
                    None,
                )
                if session is None:
                    session = manager.get_current_session()
                if session is None:
                    return False
                status = int(session.get_playback_info().playback_status)
                if action == "pause":
                    if status == 5:  # already paused: nothing to do
                        return False
                    return bool(await session.try_pause_async())
                if status == 4:  # already playing: never send a toggle
                    return True
                return bool(await session.try_play_async())

            return bool(
                asyncio.run(asyncio.wait_for(run(), timeout=MEDIA_ACTION_TIMEOUT_SEC))
            )
        except TimeoutError:
            logger.warning("timed out sending %s to system media session", action)
            return False
        except Exception:
            logger.warning("could not send %s to system media session", action, exc_info=True)
            return False
    try:
        if sys.platform == "darwin":
            subprocess.run(
                ["osascript", "-e", f'tell application "Spotify" to {action}'],
                check=False,
                timeout=2,
            )
            return True
        if shutil.which("playerctl"):
            subprocess.run(["playerctl", action], check=False, timeout=2)
            return True
    except Exception:
        logger.warning("could not send %s to media player", action, exc_info=True)
    return False


_VIZ_BARS = 13


class _AdaptiveSpectrum:
    """Auto-ranging band normalizer for quiet or loud system audio.

    Each frame is scaled so the strongest band fills the display, while the
    reference peak relaxes toward quieter material and a soft RMS noise gate
    keeps silent playback from amplifying background noise.
    """

    def __init__(
        self,
        bars: int,
        *,
        span_db: float = 40.0,
        release_sec: float = 0.35,
        silence_db: float = -78.0,
        gate_fade_db: float = 6.0,
    ):
        self.bars = int(bars)
        self._span_db = float(span_db)
        self._release_sec = max(0.01, float(release_sec))
        self._silence_db = float(silence_db)
        self._gate_fade_db = max(0.001, float(gate_fade_db))
        self._peak_db = -120.0

    def reset(self) -> None:
        self._peak_db = -120.0

    def levels(self, band_values: list[float], rms: float, dt: float) -> list[float]:
        if not band_values:
            return []
        dt = max(0.001, min(float(dt), 0.25))
        dbs = [
            20.0 * math.log10(max(0.0, float(value)) + 1e-9)
            for value in band_values
        ]
        target_peak = max(dbs)
        if target_peak >= self._peak_db:
            self._peak_db = target_peak
        else:
            alpha = 1.0 - math.exp(-dt / self._release_sec)
            self._peak_db += (target_peak - self._peak_db) * alpha
        self._peak_db = max(self._peak_db, -120.0)

        rms_db = 20.0 * math.log10(max(0.0, float(rms)) + 1e-12)
        floor = self._silence_db - self._gate_fade_db
        if rms_db <= floor:
            return [0.0] * self.bars
        gate = 1.0
        if rms_db < self._silence_db:
            gate = (rms_db - floor) / self._gate_fade_db
        low = self._peak_db - self._span_db
        result = []
        for db in dbs:
            norm = (db - low) / self._span_db
            result.append(max(0.0, min(1.0, norm)) * gate)
        return result


class SystemAudioTap:
    """Captures the default Windows output device (WASAPI loopback) and keeps
    an auto-scaled spectrum for the visualizer, including quiet Spotify or
    system playback."""

    _instance: "SystemAudioTap | None" = None
    _instance_lock = threading.Lock()

    @classmethod
    def instance(cls) -> "SystemAudioTap":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self):
        self._lock = threading.Lock()
        self._levels = [0.0] * _VIZ_BARS
        self._last_update = 0.0
        self._started = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def ensure_started(self):
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return
        if sys.platform != "win32":
            return
        with self._lock:
            if self._started:
                return
            self._started = True
            self._thread = threading.Thread(
                target=self._run, name="system-audio-tap", daemon=True
            )
            self._thread.start()

    def stop(self):
        self._stop.set()

    def levels(self) -> list[float]:
        now = time.monotonic()
        with self._lock:
            if now - self._last_update > 0.25:
                return [0.0] * _VIZ_BARS
            return list(self._levels)

    def _run(self):
        try:
            import numpy as np
            import pyaudiowpatch as pyaudio
        except Exception:
            logger.warning("system audio visualizer unavailable (missing audio dependency)")
            return
        bars = _VIZ_BARS
        while not self._stop.is_set():
            pa = None
            stream = None
            try:
                pa = pyaudio.PyAudio()
                dev = pa.get_default_wasapi_loopback()
                rate = int(dev["defaultSampleRate"])
                channels = max(1, int(dev["maxInputChannels"]))
                state = {"bands": None, "masks": None}
                adaptive = _AdaptiveSpectrum(bars)

                def callback(in_data, frame_count, time_info, status):
                    data = np.frombuffer(in_data, dtype=np.float32)
                    if channels > 1 and data.size >= channels:
                        n = data.size - (data.size % channels)
                        data = data[:n].reshape(-1, channels).mean(axis=1)
                    if data.size == 0:
                        return (None, pyaudio.paContinue)
                    n = data.size
                    if state["bands"] != n:
                        freqs = np.fft.rfftfreq(n, 1.0 / rate)
                        edges = np.geomspace(45.0, min(12000.0, rate * 0.46), bars + 1)
                        state["bands"] = n
                        state["masks"] = [
                            (freqs >= edges[i]) & (freqs < edges[i + 1])
                            for i in range(bars)
                        ]
                    window = data * np.hanning(n) if n > 1 else data
                    spec = np.abs(np.fft.rfft(window)) / max(1, n / 2.0)
                    raw = []
                    for mask in state["masks"]:
                        if not mask.any():
                            raw.append(0.0)
                            continue
                        val = float(spec[mask].mean()) if spec.size > int(mask[-1]) else 0.0
                        raw.append(val)
                    rms = float(np.sqrt(np.mean(np.square(data, dtype=np.float64))))
                    now = time.monotonic()
                    last = state.get("last_t")
                    dt = 0.02 if last is None else now - last
                    state["last_t"] = now
                    levels = adaptive.levels(raw, rms, dt)
                    with self._lock:
                        self._levels = levels
                        self._last_update = now
                    return (None, pyaudio.paContinue)

                stream = pa.open(
                    format=pyaudio.paFloat32,
                    channels=channels,
                    rate=rate,
                    input=True,
                    frames_per_buffer=1024,
                    input_device_index=dev["index"],
                    stream_callback=callback,
                )
                stream.start_stream()
                while not self._stop.is_set():
                    time.sleep(1.0)
                    try:
                        current = pa.get_default_wasapi_loopback()
                        if current.get("index") != dev.get("index"):
                            break
                    except Exception:
                        break
            except Exception:
                logger.warning("system audio loopback unavailable", exc_info=True)
                time.sleep(2.0)
            finally:
                if stream is not None:
                    try:
                        stream.stop_stream()
                        stream.close()
                    except Exception:
                        pass
                if pa is not None:
                    try:
                        pa.terminate()
                    except Exception:
                        pass


def stop_system_audio_tap():
    if SystemAudioTap._instance is not None:
        SystemAudioTap._instance.stop()


class _AudioVisualizer(QWidget):
    """Animated equalizer bars shown inside the tile while audio plays."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setMinimumHeight(60)
        self._phase = 0.0
        self._idle = True
        self._levels = [0.0] * _VIZ_BARS
        self._tap = SystemAudioTap.instance()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._advance)
        self.hide()

    def show_idle(self):
        self._tap.ensure_started()
        self._timer.stop()
        self._idle = True
        self._phase = 0.0
        self._levels = [0.0] * _VIZ_BARS
        self.show()
        self.update()

    def start(self):
        self._tap.ensure_started()
        self._phase = 0.0
        self._idle = False
        self._levels = [0.0] * _VIZ_BARS
        self.show()
        if not self._timer.isActive():
            self._timer.start()

    def pause(self):
        self._timer.stop()
        self.update()

    def resume(self):
        if not self.isHidden() and not self._timer.isActive():
            self._timer.start()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _advance(self):
        now = time.monotonic()
        with self._tap._lock:
            fresh = now - self._tap._last_update < 0.25
            target = list(self._tap._levels) if fresh else [0.0] * _VIZ_BARS
        for i in range(_VIZ_BARS):
            level = target[i] if i < len(target) else 0.0
            current = self._levels[i]
            if level >= current:
                current = current * 0.35 + level * 0.65
            else:
                current = max(level, current * 0.80 - 0.005)
            self._levels[i] = max(0.0, min(1.0, current))
        self._phase += 0.42
        self.update()

    def paintEvent(self, event):
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(0.32 if self._idle else 1.0)
        bars = 13
        gap = max(7.0, width * 0.014)
        bar_width = min(
            80.0,
            max(10.0, (width * 0.58 - gap * (bars - 1)) / bars),
        )
        total_width = bars * bar_width + (bars - 1) * gap
        left = (width - total_width) / 2
        max_height = height * 0.78
        min_height = max(8.0, max_height * 0.14)
        centre = height / 2
        for i in range(bars):
            if self._idle:
                amp = abs(
                    math.sin(i * 0.72) * 0.65 + math.sin(i * 0.37) * 0.35
                )
                amp = max(0.08, min(1.0, amp))
            else:
                amp = self._levels[i] if i < len(self._levels) else 0.0
                amp = max(0.04, min(1.0, amp))
            bar_height = min_height + (max_height - min_height) * amp
            x = left + i * (bar_width + gap)
            rect = QRectF(x, centre - bar_height / 2, bar_width, bar_height)
            if theme.is_fusion():
                colors = theme.CAT_COLORS or [theme.INK]
                painter.fillRect(rect, QColor(colors[i % len(colors)]))
                pen = QPen(QColor(theme.INK))
                pen.setWidthF(max(2.0, bar_width * 0.06))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(rect)
                continue
            radius = bar_width / 2
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0.0, QColor(theme.CARD_TEXT))
            gradient.setColorAt(1.0, QColor(theme.ACCENT_2))
            painter.fillPath(path, gradient)


class _AnswerCaption(QWidget):
    """Compact auto-fitting answer caption shown below revealed media."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._fit_key = None
        self._fit_result = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.hide()

    def text(self) -> str:
        return self._text

    def set_text(self, text: str) -> None:
        value = str(text or "").strip()
        if value != self._text:
            self._text = value
            self._fit_key = None
            self._fit_result = None
        self.setVisible(bool(self._text))
        self.update()

    def paintEvent(self, event):
        if not self._text:
            return
        from jparty.question_widget import _wrap_text

        rect = self.rect().adjusted(10, 3, -10, -3)
        if rect.width() < 2 or rect.height() < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        display = self._text.upper()
        key = (display, rect.width(), rect.height())
        cached = self._fit_result if self._fit_key == key else None
        if cached is not None:
            font, metrics, lines, pitch = cached
        else:
            lo = 12
            hi = max(lo, min(34, int(rect.height() * 0.55)))
            best = None
            while lo <= hi:
                mid = (lo + hi) // 2
                font = theme.display_font(mid)
                metrics = QFontMetrics(font)
                lines = _wrap_text(display, metrics, rect.width())
                pitch = max(
                    1,
                    int(round((metrics.ascent() + metrics.descent()) * 1.0)),
                )
                fits = (
                    all(
                        metrics.horizontalAdvance(line) <= rect.width()
                        for line in lines
                    )
                    and len(lines) * pitch <= rect.height() - 12
                )
                if fits:
                    best = (font, metrics, lines, pitch)
                    lo = mid + 1
                else:
                    hi = mid - 1
            if best is None:
                font = theme.display_font(12)
                metrics = QFontMetrics(font)
                lines = _wrap_text(display, metrics, rect.width())
                pitch = max(
                    1,
                    int(
                        round(
                            (metrics.ascent() + metrics.descent()) * 1.0
                        )
                    ),
                )
                best = (font, metrics, lines, pitch)
            self._fit_key = key
            self._fit_result = best
            font, metrics, lines, pitch = best
        total = len(lines) * pitch
        top = rect.top() + (rect.height() - total) / 2.0
        painter.setFont(font)
        painter.setPen(QColor(theme.CARD_TEXT))
        for i, line in enumerate(lines):
            if not line:
                continue
            line_width = metrics.horizontalAdvance(line)
            x = rect.left() + (rect.width() - line_width) / 2.0
            baseline = (
                top
                + i * pitch
                + metrics.ascent()
                + max(0, (pitch - (metrics.ascent() + metrics.descent())) / 2.0)
            )
            painter.drawText(int(round(x)), int(round(baseline)), line)
        painter.end()


class QuestionMediaWidget(QWidget):
    """Displays the media belonging to one question.

    Call :meth:`load` when a question is shown and :meth:`clear` when it is
    hidden. The transport methods are safe to call at any time.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._question: Question | None = None
        self._session: Session | None = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        # image / effect surface
        self._image_label = QLabel(self)
        self._image_label.setObjectName("mediaMessage")
        self._image_label.setTextFormat(Qt.TextFormat.PlainText)
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setWordWrap(True)
        pal = self._image_label.palette()
        pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.CARD_TEXT))
        self._image_label.setPalette(pal)
        self._image_label.hide()
        self._layout.addWidget(self._image_label, 1)

        # audio visualizer
        self._visualizer = _AudioVisualizer(self)
        self._visualizer.hide()
        self._layout.addWidget(self._visualizer, 2)

        # video surface
        self._video_widget = QVideoWidget(self)
        self._video_widget.hide()
        self._layout.addWidget(self._video_widget, 1)

        # answer caption (shown under media when the answer is revealed)
        self._answer_caption = _AnswerCaption(self)
        self._answer_caption.setFixedHeight(64)
        self._layout.addWidget(self._answer_caption, 0)

        # playback
        self._player: QMediaPlayer | None = None
        self._audio_output: QAudioOutput | None = None
        self._player_broken = False
        self._want_playing = False  # intended playback state (survives loading)
        self._resume_playback = False  # a paused playback should continue
        # Spotify (external app playback): remember whether the host opened
        # the link and whether buzz/manual pause sent the OS pause key.
        self._spotify_started = False
        self._spotify_paused = False
        self._spotify_seek_cancel: threading.Event | None = None
        # (also set in __init__ above; kept in sync after clear())

        # effect state (pixel_image / zoom_image)
        self._full_pixmap: QPixmap | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(_EFFECT_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._effect_elapsed = 0.0  # seconds
        self._effect_duration = 0.0
        self._effect_running = False
        self._effect_speed = 1

        self._paused = False
        self._video_revealed = False
        self._media_available = False

    # ------------------------------------------------------------------
    # loading
    # ------------------------------------------------------------------

    def load(self, question: Question, session: Session) -> None:
        """Show the media for ``question``. Safe to call repeatedly."""
        self.clear()
        self._question = question
        self._session = session
        self._video_revealed = False
        self._media_available = False
        qtype = question.type

        if qtype in (
            "image",
            "pixel_image",
            "zoom_image",
            "image_video_reveal",
        ):
            pixmap = self._load_image(question)
            if pixmap is None:
                self._show_message("Image unavailable")
                return
            self._full_pixmap = pixmap
            self._image_label.show()
            if qtype in ("image", "image_video_reveal"):
                self._render_image_frame()
            else:
                # start the effect from its initial state
                self._effect_duration = max(0.1, question.duration)
                self._effect_elapsed = 0.0
                self._render_effect_frame()
                self._effect_running = True
                self._timer.start()
            # image_video_reveal's transport becomes available when its
            # answer video is revealed.
            if qtype != "image_video_reveal":
                self._media_available = True
        elif qtype in ("video", "audio_video_reveal"):
            player = self._ensure_player()
            if player is None:
                self._show_message("Video unavailable")
                return
            if qtype == "audio_video_reveal":
                # Play the chosen video file for its audio track while the
                # picture stays hidden; reveal() shows and restarts the video.
                path = question.media_path(session, "video")
                if path is None or not os.path.isfile(str(path)):
                    logger.warning(
                        "video file missing for audio_video_reveal question %s",
                        question.id,
                    )
                    self._show_message("Video unavailable")
                else:
                    self._image_label.clear()
                    self._image_label.hide()
                    self._visualizer.start()
                    self._want_playing = True
                    self._media_available = True
                    try:
                        player.setVideoOutput(None)
                    except Exception:
                        pass
                    player.setSource(QUrl.fromLocalFile(str(path)))
                    player.play()
                self._video_widget.hide()
            else:
                path = question.media_path(session, "video")
                if path is None or not os.path.isfile(str(path)):
                    self._show_message("Video unavailable")
                    return
                self._video_widget.show()
                player.setVideoOutput(self._video_widget)
                self._want_playing = True
                self._media_available = True
                player.setSource(QUrl.fromLocalFile(str(path)))
                player.play()
        elif qtype == "audio":
            player = self._ensure_player()
            if player is None:
                self._show_message("Audio unavailable")
                return
            path = question.media_path(session, "audio")
            if path is None or not os.path.isfile(str(path)):
                # audio is optional by design: warn, show a placeholder
                logger.warning("audio file missing for question %s", question.id)
                self._show_message("Audio unavailable")
                return
            self._image_label.clear()
            self._image_label.hide()
            self._visualizer.start()
            self._want_playing = True
            self._media_available = True
            player.setSource(QUrl.fromLocalFile(str(path)))
            player.play()
        elif qtype == "spotify":
            self._spotify_started = False
            self._spotify_paused = False
            self._visualizer.show_idle()
        # "text" and unknown types: nothing to show

    def clear(self) -> None:
        """Tear down the current question's media."""
        if (
            self._question is not None
            and self._question.type == "spotify"
            and self._spotify_started
        ):
            # Closing a Spotify question stops playback; explicit pause is a
            # no-op if the user already paused it manually.
            send_media_action("pause")
        self._spotify_paused = False
        if self._spotify_seek_cancel is not None:
            self._spotify_seek_cancel.set()
            self._spotify_seek_cancel = None
        self._timer.stop()
        self._effect_running = False
        self._effect_elapsed = 0.0
        self._effect_duration = 0.0
        self._effect_speed = 1
        self._full_pixmap = None
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setVideoOutput(None)
                self._player.setSource(QUrl())
            except Exception:
                logger.warning("error stopping media player", exc_info=True)
        self._video_widget.hide()
        self._image_label.hide()
        self._image_label.setPixmap(QPixmap())
        self._answer_caption.set_text("")
        self._visualizer.stop()
        self._question = None
        self._session = None
        self._paused = False
        self._want_playing = False
        self._resume_playback = False
        self._video_revealed = False
        self._spotify_started = False
        self._spotify_paused = False
        self._media_available = False

    # ------------------------------------------------------------------
    # transport (the single hook for buzz rule 2.3 and the moderator panel)
    # ------------------------------------------------------------------

    @property
    def paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        """Freeze media and effects at their current state."""
        if self._paused:
            return
        if self._question is not None and self._question.type == "spotify":
            if not self._spotify_started:
                return
            self._paused = True
            self._visualizer.pause()
            if not self._spotify_paused and send_media_action("pause"):
                self._spotify_paused = True
            return
        self._paused = True
        self._visualizer.pause()
        if self._timer.isActive():
            self._timer.stop()
            self._effect_running = True  # remember to resume the effect
        else:
            self._effect_running = False
        if self._player is not None and not self._player_broken:
            try:
                state = self._player.playbackState()
                # Remember whether playback was in progress so resume() does
                # not restart finished/stopped media. ``_want_playing`` covers
                # the loading window where play() was requested but the state
                # is still StoppedState.
                self._resume_playback = (
                    state != QMediaPlayer.PlaybackState.StoppedState
                    or self._want_playing
                )
                if state != QMediaPlayer.PlaybackState.StoppedState:
                    self._player.pause()
            except Exception:
                logger.warning("error pausing media", exc_info=True)

    def resume(self) -> None:
        """Continue from the frozen state (never restart finished media)."""
        if not self._paused:
            return
        if self._question is not None and self._question.type == "spotify":
            self._paused = False
            if self._spotify_paused:
                send_media_action("play")
                self._spotify_paused = False
            if self._spotify_started:
                self._visualizer.resume()
            return
        self._paused = False
        self._visualizer.resume()
        if self._effect_running:
            self._timer.start()
        should_play = self._resume_playback
        self._resume_playback = False
        if should_play and self._player is not None and not self._player_broken:
            try:
                if (
                    self._player.source().isValid()
                    and self._player.playbackState()
                    != QMediaPlayer.PlaybackState.PlayingState
                ):
                    self._want_playing = True
                    self._player.play()
            except Exception:
                logger.warning("error resuming media", exc_info=True)

    def stop(self) -> None:
        """Stop playback and reset effects to their initial frame."""
        if (
            self._question is not None
            and self._question.type == "spotify"
            and self._spotify_started
        ):
            send_media_action("pause")
        self._spotify_paused = False
        self._paused = False
        self._want_playing = False
        self._resume_playback = False
        self._spotify_started = False
        self._visualizer.pause()
        self._timer.stop()
        self._effect_running = False
        self._effect_elapsed = 0.0
        if self._player is not None and not self._player_broken:
            try:
                self._player.stop()
            except Exception:
                logger.warning("error stopping media", exc_info=True)
        if self._full_pixmap is not None and self._question is not None:
            if self._question.type in ("pixel_image", "zoom_image"):
                self._render_effect_frame()

    def restart(self) -> None:
        """Restart the current question's media/effects from the beginning."""
        if (
            self._question is not None
            and self._question.type == "image_video_reveal"
            and not self._video_revealed
        ):
            return
        self._paused = False
        self._want_playing = True
        self._resume_playback = False
        self._effect_elapsed = 0.0
        if self._question is not None and self._question.type in (
            "pixel_image",
            "zoom_image",
        ):
            if self._full_pixmap is not None:
                self._render_effect_frame()
                self._effect_running = True
                self._timer.start()
        if self._player is not None and not self._player_broken:
            try:
                # stop() guarantees a finished clip rewinds cleanly before
                # play() (some backends ignore setPosition after EndOfMedia).
                self._player.stop()
                self._player.setPosition(0)
                self._want_playing = True
                self._resume_playback = False
                self._player.play()
                if (
                    self._question is not None
                    and self._question.type in ("audio", "audio_video_reveal")
                    and (self._question.type == "audio" or not self._video_revealed)
                    and self._player.source().isValid()
                ):
                    self._image_label.clear()
                    self._image_label.hide()
                    self._visualizer.start()
            except Exception:
                logger.warning("error restarting media", exc_info=True)

    def reveal(self, answer_text: str | None = None) -> None:
        """Show the answer caption and reveal the hidden video of a reveal
        question when the answer resolves."""
        q = self._question
        if q is None or q.type == "text":
            return
        self.set_answer_caption(
            q.answer if answer_text is None else answer_text
        )
        if q.type not in ("audio_video_reveal", "image_video_reveal"):
            return
        if self._video_revealed:
            return
        path = q.media_path(self._session, "video")
        if path is None or not os.path.isfile(str(path)):
            logger.warning(
                "video file missing for %s question %s", q.type, q.id
            )
            return
        player = self._ensure_player()
        if player is None or self._player_broken:
            self._image_label.clear()
            self._show_message("Video unavailable")
            return
        self._video_revealed = True
        self._full_pixmap = None
        self._image_label.clear()
        self._image_label.hide()
        self._visualizer.stop()
        self._video_widget.show()
        try:
            # Resolving the answer lifts the buzz pause: show the video and
            # start it explicitly (setSource resets the player to Stopped).
            self._paused = False
            self._want_playing = True
            self._resume_playback = False
            self._media_available = True
            player.setVideoOutput(self._video_widget)
            player.setSource(QUrl.fromLocalFile(str(path)))
            player.play()
        except Exception:
            logger.warning("error revealing video", exc_info=True)

    def set_answer_caption(self, text: str) -> None:
        """Show the answer text beneath the media, or hide it when empty."""
        caption = str(text or "").strip()
        before = (
            not self._answer_caption.isHidden(),
            self._answer_caption.height(),
        )
        self._answer_caption.set_text(caption)
        self._update_caption_height()
        after = (
            not self._answer_caption.isHidden(),
            self._answer_caption.height(),
        )
        if before == after:
            return
        self._layout.activate()
        if self._full_pixmap is None or self._question is None:
            return
        if self._question.type in ("image", "image_video_reveal"):
            self._render_image_frame()
        elif self._question.type in ("pixel_image", "zoom_image"):
            self._render_effect_frame()

    def _update_caption_height(self) -> None:
        height = max(46, min(112, int(round(self.height() * 0.16))))
        if self._answer_caption.height() != height:
            self._answer_caption.setFixedHeight(height)

    def _content_size(self) -> QSize:
        height = self.height()
        if not self._answer_caption.isHidden():
            height -= self._answer_caption.height()
        return QSize(max(1, self.width()), max(1, height))

    def _on_playback_state_changed(self, state):
        """Keep a late-starting play() from leaking through a pause/stop."""
        if (
            state == QMediaPlayer.PlaybackState.PlayingState
            and self._player is not None
            and not self._player_broken
            and (self._paused or not self._want_playing)
        ):
            try:
                if self._paused:
                    self._resume_playback = True
                    self._player.pause()
                else:
                    self._player.stop()
            except Exception:
                logger.warning("error pausing loading media", exc_info=True)

    def _on_media_status_changed(self, status):
        """Media that reached the end / failed is no longer 'wanted' playing."""
        if self._player is None or self._player_broken:
            return
        if status in (
            QMediaPlayer.MediaStatus.EndOfMedia,
            QMediaPlayer.MediaStatus.InvalidMedia,
        ):
            self._want_playing = False
            self._resume_playback = False
            if status == QMediaPlayer.MediaStatus.EndOfMedia:
                self._image_label.clear()
                self._image_label.hide()
                self._visualizer.stop()
            elif (
                status == QMediaPlayer.MediaStatus.InvalidMedia
                and not self._video_revealed
                and self._question is not None
                and self._question.type in ("audio", "audio_video_reveal")
            ):
                self._show_message(
                    "Video unavailable"
                    if self._question.type == "audio_video_reveal"
                    else "Audio unavailable"
                )

    @property
    def has_media(self) -> bool:
        return self._question is not None and self._question.type != "text"

    @property
    def controls_available(self) -> bool:
        """True when transport buttons have something live to control."""
        q = self._question
        if q is None or q.type == "text":
            return False
        if q.type == "spotify":
            return bool(self._spotify_started)
        if q.type == "image_video_reveal":
            return bool(self._video_revealed and self._media_available)
        return bool(self._media_available)

    @property
    def effect_speed(self) -> int:
        return self._effect_speed

    def cycle_effect_speed(self) -> int:
        """Cycle the image-effect reveal speed through 1x, 2x and 3x."""
        index = _EFFECT_SPEEDS.index(self._effect_speed)
        self._effect_speed = _EFFECT_SPEEDS[(index + 1) % len(_EFFECT_SPEEDS)]
        return self._effect_speed

    # ------------------------------------------------------------------
    # effects
    # ------------------------------------------------------------------

    def _tick(self):
        if self._question is None or self._effect_duration <= 0:
            self._timer.stop()
            return
        self._effect_elapsed += (
            _EFFECT_TICK_MS / 1000.0
        ) * self._effect_speed
        if self._effect_elapsed >= self._effect_duration:
            self._effect_elapsed = self._effect_duration
            self._timer.stop()
            self._effect_running = False
        self._render_effect_frame()

    def _progress(self) -> float:
        """0.0 at effect start, 1.0 when fully revealed."""
        if self._effect_duration <= 0:
            return 1.0
        return min(1.0, self._effect_elapsed / self._effect_duration)

    def _render_effect_frame(self):
        if self._question is None or self._full_pixmap is None:
            return
        target = self._target_rect()
        if target.isEmpty():
            return
        q = self._question
        frame = render_effect_frame(
            self._full_pixmap,
            target,
            q.type,
            self._progress(),
            pixel_size=getattr(q, "pixel_size", 40),
            start_zoom=getattr(q, "start_zoom", 6.0),
            end_zoom=getattr(q, "end_zoom", 1.0),
            focus_x=getattr(q, "focus_x", 0.5),
            focus_y=getattr(q, "focus_y", 0.5),
            keyframes=getattr(q, "keyframes", None),
        )
        self._image_label.setPixmap(frame)

    def _target_rect(self):
        """Aspect-preserving rectangle of the full pixmap inside this widget."""
        return self._full_pixmap.size().scaled(
            self._content_size(), Qt.AspectRatioMode.KeepAspectRatio
        )

    def _render_smooth_frame(self, source: QRectF) -> QPixmap:
        """Draw a source region into the fixed target at full resolution."""
        target = self._target_rect()
        frame = QPixmap(target)
        frame.fill(Qt.GlobalColor.transparent)
        painter = QPainter(frame)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(
            QRectF(0.0, 0.0, float(target.width()), float(target.height())),
            self._full_pixmap,
            source,
        )
        painter.end()
        return frame

    def _render_image_frame(self):
        if self._full_pixmap is None:
            return
        target = self._target_rect()
        if target.isEmpty():
            return
        source = QRectF(
            0.0, 0.0,
            float(self._full_pixmap.width()),
            float(self._full_pixmap.height()),
        )
        self._image_label.setPixmap(self._render_smooth_frame(source))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_caption_height()
        if self._full_pixmap is not None:
            if self._question is not None and self._question.type in (
                "image",
                "image_video_reveal",
            ):
                self._render_image_frame()
            elif self._question is not None and self._question.type in (
                "pixel_image",
                "zoom_image",
            ):
                # paused or running effect: redraw the current progress frame
                self._render_effect_frame()

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _load_image(self, question: Question) -> QPixmap | None:
        path = question.media_path(self._session, "image")
        if path is None or not os.path.isfile(str(path)):
            logger.warning("image file missing for question %s", question.id)
            return None
        pixmap = QPixmap(str(path))
        if pixmap.isNull() or pixmap.width() < 1 or pixmap.height() < 1:
            logger.warning("could not decode image for question %s", question.id)
            return None
        return pixmap

    def _ensure_player(self) -> QMediaPlayer | None:
        if self._player is not None or self._player_broken:
            return self._player
        try:
            self._audio_output = QAudioOutput(self)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_output)
            self._player.playbackStateChanged.connect(
                self._on_playback_state_changed
            )
            self._player.mediaStatusChanged.connect(
                self._on_media_status_changed
            )
        except Exception:
            logger.warning(
                "question media unavailable: no QtMultimedia backend", exc_info=True
            )
            self._player_broken = True
            self._player = None
        return self._player

    def warm_up(self) -> None:
        """Create the QtMultimedia player during idle startup.

        Avoids paying the first-player init cost when the first audio/video
        question is opened.
        """
        self._ensure_player()

    def open_spotify(self):
        """Open the current question's link directly in the Spotify app.

        Spotify no longer honors timestamps in ``spotify:`` URIs. When the
        link has a timestamp (``?t=15`` or a legacy ``#0:15``), the track URI
        opens normally and Windows media controls seek to that position once
        the target track becomes active. Existing scores/state are unaffected.
        """
        if self._question is None or not self._question.url:
            return
        url = self._question.url.strip()
        uri = spotify_uri(url)
        if not uri:
            return
        parsed = urlparse(url)
        host_ok = (
            parsed.scheme == "https"
            and (parsed.hostname or "").lower() == "open.spotify.com"
        )
        if not url.startswith("spotify:") and not host_ok:
            return
        start_seconds = spotify_start_seconds(url)
        before = (
            _spotify_identity_sync()
            if start_seconds and sys.platform == "win32"
            else None
        )
        # Resume before opening the link in case the handler restarts playback.
        was_paused = self._spotify_paused
        if was_paused:
            if send_media_action("play"):
                self._spotify_paused = False
                self._paused = False
        opened = QDesktopServices.openUrl(QUrl(uri))
        if not opened and host_ok and uri != url:
            opened = QDesktopServices.openUrl(QUrl(url))
        if opened:
            self._spotify_started = True
            self._visualizer.start()
            if self._spotify_seek_cancel is not None:
                self._spotify_seek_cancel.set()
            self._spotify_seek_cancel = None
            if start_seconds and sys.platform == "win32":
                cancel = threading.Event()
                self._spotify_seek_cancel = cancel
                start_spotify_seek(start_seconds, before, cancel)

    def _show_message(self, text: str):
        """Show a plain text placeholder in the media surface area."""
        self._visualizer.stop()
        self._image_label.setText(text)
        self._image_label.show()
