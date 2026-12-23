from PyQt6.QtGui import QFontDatabase, QFont
from PyQt6.QtWidgets import QApplication, QMessageBox

import argparse
import faulthandler
import sys
import requests
import logging
from simpleaudio._simpleaudio import SimpleaudioError

# dump Python+C stacks to a file on native crashes (segfaults, aborts),
# since those otherwise kill the process with no traceback at all
faulthandler.enable(file=open("crash_dump.log", "w", buffering=1, encoding="utf-8"))


from jparty.game import Game
from jparty.controller import BuzzerController
from jparty.main_display import DisplayWindow, HostDisplayWindow
from jparty.style import JPartyStyle
from jparty.utils import resource_path
from jparty.logger import qt_exception_hook
from jparty.constants import PORT


def check_internet():
    """check internet connection"""
    try:
        requests.get("http://www.j-archive.com/")
    except requests.exceptions.ConnectionError:  # This is the correct syntax
        logging.error("Connection Error")
        QMessageBox.critical(
            None,
            "Cannot connect!",
            "JParty cannot connect to the J-Archive. Please check your internet connection.",
            buttons=QMessageBox.StandardButton.Abort,
            defaultButton=QMessageBox.StandardButton.Abort,
        )
        exit(1)


def permission_error():
    logging.error(f"Cannot access port {PORT}")
    QMessageBox.critical(
        None,
        "Permission Error",
        f"JParty encountered a permissions error when trying to listen on port {PORT}.",
        buttons=QMessageBox.StandardButton.Abort,
        defaultButton=QMessageBox.StandardButton.Abort,
    )


def audio_error():
    logging.error("Cannot access audio device")
    QMessageBox.critical(
        None,
        "Audio error Error",
        "JParty cannot access an audio device.",
        buttons=QMessageBox.StandardButton.Abort,
        defaultButton=QMessageBox.StandardButton.Abort,
    )


def check_second_monitor():
    if len(QApplication.instance().screens()) < 2:
        logging.error("No two monitors")
        QMessageBox.critical(
            None,
            "Two monitors needed!",
            "JParty needs two separate displays. Please attach a second monitor or turn off mirroring and try again.",
            buttons=QMessageBox.StandardButton.Abort,
            defaultButton=QMessageBox.StandardButton.Abort,
        )
        sys.exit(1)


def parse_args():
    parser = argparse.ArgumentParser(description="JParty (NoParty fork)")
    parser.add_argument(
        "--single-screen",
        action="store_true",
        help="run with one display (skips the two-monitor and internet checks)",
    )
    parser.add_argument(
        "--no-audio-check",
        action="store_true",
        help="do not exit if no audio device is available",
    )
    args, _ = parser.parse_known_args()
    # strip our own flags from sys.argv so tornado's option parser (called
    # later by the buzzer controller) does not reject them
    sys.argv = [a for a in sys.argv if a not in ("--single-screen", "--no-audio-check")]
    return args


def main():
    args = parse_args()

    QApplication.setStyle(JPartyStyle())
    app = QApplication(sys.argv)

    if not args.single_screen:
        check_second_monitor()
        check_internet()
    app.setFont(QFont("Verdana"))

    QFontDatabase.addApplicationFont(resource_path("ITC_ Korinna Normal.ttf"))

    game = Game()

    socket_controller = BuzzerController(game)

    game.setBuzzerController(socket_controller)

    try:
        socket_controller.start()
    except PermissionError:
        permission_error()
        exit(1)

    main_window = DisplayWindow(game)
    host_window = HostDisplayWindow(game)
    game.setDisplays(host_window, main_window)

    try:
        game.begin_theme_song()
    except SimpleaudioError:
        if args.no_audio_check:
            logging.warning("No audio device available (ignored, --no-audio-check)")
        else:
            audio_error()
            exit(1)

    song_player = game.song_player

    r = 1  # fail by default
    try:
        r = app.exec()
    finally:
        logging.info("terminated")
        if song_player:
            song_player.stop()

        sys.exit(r)
