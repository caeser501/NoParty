import sys
import os
import platform
import traceback
import logging
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QMessageBox, QApplication
import webbrowser
from urllib.parse import quote
from jparty.version import version

if getattr(sys, "frozen", False):
    _base_log_dir = os.path.dirname(sys.executable)
else:
    # keep the dev log in the working directory, not inside the package
    _base_log_dir = os.getcwd()


def _pick_log_path() -> str:
    candidate = os.path.join(_base_log_dir, "latest.log")
    try:
        with open(candidate, "a", encoding="utf-8"):
            pass
        return candidate
    except OSError:
        import tempfile

        return os.path.join(tempfile.gettempdir(), "noparty-latest.log")


log_filename = _pick_log_path()
logging.basicConfig(
    format="%(asctime)s,%(msecs)03d %(levelname)-8s [%(filename)s:%(lineno)d] %(message)s",
    datefmt="%Y-%m-%d:%H:%M:%S",
    filename=log_filename,
    encoding="utf-8",
    level=logging.DEBUG,
    filemode="w",
)
log = logging.getLogger(__name__)


def mailto(recipients, subject, body):
    "recipients: string with comma-separated emails (no spaces!)"
    webbrowser.open(
        "mailto:{}?subject={}&body={}".format(recipients, quote(subject), quote(body))
    )


def show_exception_box(log_msg):
    """Checks if a QApplication instance is available and shows a messagebox with the exception message.
    If unavailable (non-console application), log an additional notice.
    """
    if (
        QApplication.instance() is not None
        # Headless tests run with QT_QPA_PLATFORM=offscreen/minimal; never
        # block them on a modal crash dialog.
        and os.environ.get("QT_QPA_PLATFORM", "") not in ("offscreen", "minimal")
    ):
        button = QMessageBox.critical(
            None,
            "Crashed!",
            "It looks like NoParty ran into a problem. Do you want to send a report?",
            buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            defaultButton=QMessageBox.StandardButton.Yes,
        )
        if button is QMessageBox.StandardButton.Yes:
            try:
                with open(log_filename, "r", encoding="utf-8", errors="replace") as f:
                    logdata = f.read()
            except OSError:
                logdata = "(could not read log file)"
            message = f"""NOPARTY ERROR REPORT:

Version: {version}
Platform: {platform.platform()}

===LOGS===


{logdata}
"""

            mailto("me@stuartthomas.us", "NoParty Error Report", message)
    else:
        log.debug("No modal crash dialog available (no QApplication/headless).")


class UncaughtHook(QObject):
    _exception_caught = pyqtSignal(object)

    def __init__(self, *args, **kwargs):
        super(UncaughtHook, self).__init__(*args, **kwargs)

        # this registers the exception_hook() function as hook with the Python interpreter
        sys.excepthook = self.exception_hook

        # connect signal to execute the message box function always on main thread
        self._exception_caught.connect(show_exception_box)

    def exception_hook(self, exc_type, exc_value, exc_traceback):
        """Function handling uncaught exceptions.
        It is triggered each time an uncaught exception occurs.
        """
        if issubclass(exc_type, KeyboardInterrupt):
            # ignore keyboard interrupt to support console applications
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
        else:
            exc_info = (exc_type, exc_value, exc_traceback)
            log_msg = "\n".join(
                [
                    "".join(traceback.format_tb(exc_traceback)),
                    "{0}: {1}".format(exc_type.__name__, exc_value),
                ]
            )
            log.critical("Uncaught exception:\n {0}".format(log_msg), exc_info=exc_info)

            # trigger message box show
            self._exception_caught.emit(log_msg)


# create a global instance of our class to register the hook
qt_exception_hook = UncaughtHook()
