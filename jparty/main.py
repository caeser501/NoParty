"""NoParty application entry point."""

from __future__ import annotations

import argparse
import faulthandler
import json
import logging
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtMultimedia import QMediaDevices
from PyQt6.QtWidgets import QApplication, QMessageBox

from jparty.constants import PORT
from jparty.controller import BuzzerController
from jparty.game import Game
from jparty.logger import qt_exception_hook  # noqa: F401  (installs sys.excepthook)
from jparty.main_display import DisplayWindow, HostWindow
from jparty.media import QuestionMediaWidget, stop_system_audio_tap
from jparty.session import (
    FinalJeopardy,
    Session,
    SessionError,
    default_sessions_root,
    list_sessions,
    load_session,
)
from jparty.theme import apply_theme

#: keep the faulthandler log file object alive for the process lifetime
_crash_log_fh = None


def _enable_faulthandler():
    global _crash_log_fh
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path.cwd()
    try:
        path = base / "crash_dump.log"
        _crash_log_fh = open(path, "w", buffering=1, encoding="utf-8")
        faulthandler.enable(file=_crash_log_fh)
    except OSError as e:
        logging.warning("Could not enable crash dump logging: %s", e)


def _permission_error():
    logging.error("Cannot access port %s", PORT)
    QMessageBox.critical(
        None,
        "Permission Error",
        f"NoParty encountered a permissions error when trying to listen on port {PORT}.",
        buttons=QMessageBox.StandardButton.Abort,
        defaultButton=QMessageBox.StandardButton.Abort,
    )


def _port_error(error: OSError):
    logging.error("Cannot listen on port %s: %s", PORT, error)
    QMessageBox.critical(
        None,
        "Port error",
        f"NoParty could not listen on port {PORT}:\n{error}\n\n"
        "Another program may already be using that port. "
        "Close it or pass --port to use a different port.",
        buttons=QMessageBox.StandardButton.Abort,
        defaultButton=QMessageBox.StandardButton.Abort,
    )


def _audio_error():
    logging.error("Cannot access audio device")
    QMessageBox.critical(
        None,
        "Audio error",
        "NoParty cannot access an audio output device.\n\n"
        "Attach / enable speakers or headphones and restart, "
        "or run with --no-audio-check to continue without audio.",
        buttons=QMessageBox.StandardButton.Abort,
        defaultButton=QMessageBox.StandardButton.Abort,
    )


def check_audio(no_audio_check: bool) -> bool:
    """Return True when an audio output is available or the check is waived."""
    try:
        outputs = QMediaDevices.audioOutputs()
    except Exception:
        outputs = []
    if outputs:
        return True
    if no_audio_check or os.environ.get("NO_AUDIO_CHECK"):
        logging.warning("No audio output device available (check waived)")
        return True
    return False


def check_second_monitor() -> bool:
    if len(QGuiApplication.screens()) < 2:
        logging.error("No two monitors")
        QMessageBox.critical(
            None,
            "Second monitor not found",
            "NoParty works best with two displays: one for the host and one "
            "for the players.\n\nAttach a second monitor, or run with "
            "--single-screen to use one display.",
            buttons=QMessageBox.StandardButton.Abort,
            defaultButton=QMessageBox.StandardButton.Abort,
        )
        return False
    return True


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="NoParty")
    parser.add_argument(
        "--single-screen",
        action="store_true",
        help="run with one display (host window and a windowed player display)",
    )
    parser.add_argument(
        "--no-audio-check",
        action="store_true",
        help="do not exit if no audio output device is available",
    )
    parser.add_argument(
        "--session",
        metavar="PATH",
        default=None,
        help="session folder to load (contains session.json)",
    )
    parser.add_argument(
        "--public-url",
        metavar="URL",
        default=None,
        help="public https:// URL of the buzzer server (e.g. a Pangolin tunnel)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=PORT,
        help=f"port for the buzzer server (default {PORT})",
    )
    args, _ = parser.parse_known_args(argv)

    if argv is None:
        # Strip our own options from sys.argv so Qt (and anything else parsing
        # it later) does not choke on them.
        value_flags = {"--session", "--public-url", "--port"}
        bool_flags = {"--single-screen", "--no-audio-check"}
        kept = [sys.argv[0]]
        skip_next = False
        for token in sys.argv[1:]:
            if skip_next:
                skip_next = False
                continue
            if token in value_flags:
                skip_next = True
                continue
            if any(token == f or token.startswith(f + "=") for f in value_flags | bool_flags):
                continue
            kept.append(token)
        sys.argv = kept
    return args


def empty_session() -> Session:
    """Placeholder session used until the host picks a real one in the lobby."""
    return Session(
        path=Path.cwd(),
        name="No session loaded",
        schema_version=1,
        teams=[],
        boards=[],
        final_jeopardy=FinalJeopardy(category="", question="", answer=""),
    )


def choose_initial_session(path: str | None = None) -> Session:
    if path:
        return load_session(path)
    root = default_sessions_root()
    sample = root / "sample"
    candidates = []
    if sample.is_dir():
        candidates.append(sample)
    candidates.extend(p for p in list_sessions(root) if p != sample)
    for folder in candidates:
        try:
            return load_session(folder)
        except SessionError as e:
            logging.warning("Skipping invalid session %s: %s", folder, e)
    return empty_session()


def main(argv=None) -> int:
    args = parse_args(argv)

    _enable_faulthandler()

    app = QApplication(sys.argv)
    apply_theme(app)
    app.setFont(QFont("Segoe UI", 11))

    if not args.single_screen and not check_second_monitor():
        return 1

    if not check_audio(args.no_audio_check):
        _audio_error()
        return 1

    try:
        session = choose_initial_session(args.session)
    except SessionError as e:
        details = "\n".join(f"• {err}" for err in e.errors[:12]) or str(e)
        QMessageBox.critical(
            None,
            "Invalid session",
            f"Could not load the session {args.session}:\n\n{details}",
        )
        return 1

    controller = BuzzerController(port=args.port, public_url=args.public_url)
    media = QuestionMediaWidget()
    game = Game(session, controller, media)

    poll_timer = controller.make_poll_timer()
    controller.event.connect(game.handle_event)

    try:
        controller.start()
    except PermissionError:
        _permission_error()
        return 1
    except OSError as e:
        _port_error(e)
        return 1
    except Exception as e:  # pragma: no cover — startup failure dialog
        logging.exception("buzzer server failed to start")
        QMessageBox.critical(None, "Server error", f"NoParty could not start: {e}")
        return 1

    display = DisplayWindow(game)
    host = HostWindow(game, controller)
    host.closing.connect(app.quit)
    app.aboutToQuit.connect(controller.stop)
    app.aboutToQuit.connect(poll_timer.stop)
    app.aboutToQuit.connect(stop_system_audio_tap)

    poll_timer.start()

    if args.single_screen:
        display.show_for_screens(fullscreen=False)
        host.showMaximized()
        host.raise_()
        host.activateWindow()
    else:
        display.show_for_screens(fullscreen=True, screen_index=1)
        host.showMaximized()

    rc = app.exec()
    poll_timer.stop()
    controller.stop()
    logging.info("terminated")
    return rc


if __name__ == "__main__":
    sys.exit(main())
