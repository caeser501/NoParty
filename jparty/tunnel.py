"""Optional Pangolin tunnel lifecycle (host-controlled child process).

Starts only ``pangolin up site`` and stops only the process tree it started.
Failures are logged and never block or terminate NoParty.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

logger = logging.getLogger(__name__)


class PangolinTunnel(QObject):
    state_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process: QProcess | None = None

    def is_running(self) -> bool:
        proc = self._process
        return bool(
            proc is not None and proc.state() != QProcess.ProcessState.NotRunning
        )

    def start(self) -> None:
        if self.is_running():
            return
        exe = shutil.which("pangolin")
        if not exe:
            logger.warning(
                "Pangolin CLI not found on PATH; tunnel not started (NoParty continues locally)."
            )
            self.state_changed.emit()
            return
        proc = QProcess(self)
        if sys.platform == "win32" and Path(exe).suffix.lower() in (".cmd", ".bat"):
            proc.setProgram("cmd.exe")
            proc.setArguments(["/c", exe, "up", "site"])
        else:
            proc.setProgram(exe)
            proc.setArguments(["up", "site"])
        proc.readyReadStandardOutput.connect(self._read_stdout)
        proc.readyReadStandardError.connect(self._read_stderr)
        proc.errorOccurred.connect(self._on_error)
        proc.finished.connect(self._on_finished)
        proc.started.connect(self._on_started)
        self._process = proc
        proc.start()
        self.state_changed.emit()

    def stop(self, *_args) -> None:
        proc = self._process
        if proc is None:
            return
        self._process = None
        pid = proc.processId()
        if proc.state() != QProcess.ProcessState.NotRunning and pid:
            if sys.platform == "win32":
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                        timeout=5,
                    )
                except Exception:
                    logger.warning("could not stop Pangolin tunnel tree", exc_info=True)
            else:
                proc.terminate()
                if not proc.waitForFinished(1500):
                    proc.kill()
        try:
            proc.waitForFinished(1000)
        except Exception:
            pass
        proc.deleteLater()
        logger.info("Pangolin tunnel stopped")
        self.state_changed.emit()

    def _read_stdout(self):
        proc = self.sender()
        if proc is None:
            return
        text = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace").strip()
        if text:
            for line in text.splitlines():
                logger.info("pangolin: %s", line)

    def _read_stderr(self):
        proc = self.sender()
        if proc is None:
            return
        text = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
        if text:
            for line in text.splitlines():
                logger.warning("pangolin: %s", line)

    def _on_started(self):
        logger.info("Pangolin tunnel started")
        self.state_changed.emit()

    def _on_error(self, error):
        proc = self.sender()
        if proc is not self._process:
            return
        if error == QProcess.ProcessError.FailedToStart:
            logger.warning(
                "Pangolin tunnel failed to start: %s (NoParty continues locally)",
                proc.errorString(),
            )
            self._process = None
            proc.deleteLater()
            self.state_changed.emit()
        else:
            logger.warning("Pangolin tunnel error: %s", proc.errorString())
            self.state_changed.emit()

    def _on_finished(self, exit_code, exit_status):
        proc = self.sender()
        if proc is not self._process:
            return
        if exit_code != 0 or exit_status == QProcess.ExitStatus.CrashExit:
            logger.warning(
                "Pangolin tunnel exited unexpectedly (code %s, status %s); NoParty continues locally",
                exit_code,
                exit_status,
            )
        else:
            logger.info("Pangolin tunnel exited")
        self._process = None
        proc.deleteLater()
        self.state_changed.emit()
