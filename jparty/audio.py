"""QtMultimedia sound-effect engine.

Replaces the old ``simpleaudio``-based ``SongPlayer``/``play_wave``. The old
implementation crashed the whole process when ``stop()`` raced the repeat
thread inside the native simpleaudio object (see crash_dump.log / audit);
QtMultimedia has no such cross-thread hazard and is already a dependency of
the media engine.

Thread safety: ``play()``/``stop()`` are safe to call from *any* thread.
They emit signals that are queued to the thread that created the engine
(the GUI thread), where the actual QMediaPlayer calls run - so the player
objects are never touched cross-thread.

Design rules:
  - If the audio backend is unavailable (headless CI, no audio device) or a
    sound file is missing, the failure is logged once and playback no-ops.
  - SFX files live in ``jparty/data/`` (bundled as ``data/`` by PyInstaller)
    and are referenced by bare filename, e.g. ``"right.wav"``.
"""

from __future__ import annotations

import logging
import os
import time

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

from jparty.environ import resource_path

logger = logging.getLogger(__name__)


SFX_DEBOUNCE_SEC = 0.2


class SoundEngine(QObject):
    """Plays short sound effects from the bundled data folder."""

    _play_request = pyqtSignal(str, bool)
    _stop_request = pyqtSignal()

    def __init__(self):
        super().__init__()
        # queued connections: calls from other threads run on the engine's
        # thread (the GUI thread), so QMediaPlayer is never used cross-thread
        self._play_request.connect(self._do_play)
        self._stop_request.connect(self._do_stop)

        self._player: QMediaPlayer | None = None
        self._audio_output: QAudioOutput | None = None
        self._backend_broken = False
        self._warned_files: set[str] = set()
        self._last_played: dict[str, float] = {}

    # -- internals (GUI thread only) ---------------------------------------

    def _ensure_player(self) -> QMediaPlayer | None:
        if self._player is not None or self._backend_broken:
            return self._player
        try:
            self._audio_output = QAudioOutput(self)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_output)
        except Exception:
            logger.warning(
                "sound effects disabled: no QtMultimedia audio backend available",
                exc_info=True,
            )
            self._backend_broken = True
            self._player = None
        return self._player

    def _do_play(self, name: str, force: bool = False):
        player = self._ensure_player()
        if player is None:
            return
        path = resource_path(name)
        if not os.path.isfile(path):
            if name not in self._warned_files:
                self._warned_files.add(name)
                logger.warning("sound file missing, skipping: %s", name)
            return
        now = time.monotonic()
        last = self._last_played.get(name)
        if not force and last is not None and now - last < SFX_DEBOUNCE_SEC:
            return
        self._last_played[name] = now
        try:
            player.stop()
            player.setSource(QUrl.fromLocalFile(path))
            player.play()
        except Exception:
            logger.warning("could not play sound %s", name, exc_info=True)

    def _do_stop(self):
        player = self._player
        if player is None:
            return
        try:
            player.stop()
        except Exception:
            logger.warning("error stopping sound effect", exc_info=True)

    def warm_up(self) -> None:
        """Create the QtMultimedia player ahead of the first sound cue.

        Constructing QAudioOutput/QMediaPlayer the first time loads the
        platform audio backend and can block the GUI thread for ~100-200 ms;
        doing it during idle startup keeps the host's Start-game click snappy.
        """
        self._ensure_player()

    # -- public API (any thread) ---------------------------------------------

    def play(self, name: str, force: bool = False) -> None:
        """Play ``name`` (e.g. ``right.wav``) once from data/.

        Missing files and backend failures log a warning (once per file) and
        never raise. Safe to call from any thread. ``force`` bypasses the
        identical-SFX debounce (used by the onboarding buzzer test).
        """
        self._play_request.emit(name, bool(force))

    def stop(self) -> None:
        """Stop the current sound effect (if any). Safe from any thread."""
        self._stop_request.emit()


#: Process-wide engine; import this instead of constructing your own.
sound_engine = SoundEngine()


def play_wave(name: str, force: bool = False) -> None:
    """Backwards-compatible shim for the old ``utils.play_wave``."""
    sound_engine.play(name, force=force)
