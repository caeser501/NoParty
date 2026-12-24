"""Optional Pangolin tunnel lifecycle (host-controlled child process).

Starts only ``pangolin up site`` and stops only the process tree it started.
Failures are logged and never block or terminate NoParty.
"""

from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    _PROCESS_TERMINATE = 0x0001
    _PROCESS_SET_QUOTA = 0x0100
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    def _create_job_for_pid(pid: int) -> int | None:
        """Put ``pid`` in a kill-on-close job so its whole tree can be stopped."""
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            logger.warning(
                "Pangolin tunnel: could not create Windows job object (%s)",
                ctypes.get_last_error(),
            )
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _kernel32.SetInformationJobObject(
            job,
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        ):
            logger.warning(
                "Pangolin tunnel: could not configure Windows job object (%s)",
                ctypes.get_last_error(),
            )
            _kernel32.CloseHandle(job)
            return None
        access = (
            _PROCESS_TERMINATE
            | _PROCESS_SET_QUOTA
            | _PROCESS_QUERY_LIMITED_INFORMATION
        )
        proc_handle = _kernel32.OpenProcess(access, False, pid)
        if not proc_handle:
            logger.warning(
                "Pangolin tunnel: could not open tunnel process (%s)",
                ctypes.get_last_error(),
            )
            _kernel32.CloseHandle(job)
            return None
        try:
            if not _kernel32.AssignProcessToJobObject(job, proc_handle):
                logger.warning(
                    "Pangolin tunnel: could not attach tunnel process to job (%s)",
                    ctypes.get_last_error(),
                )
                _kernel32.CloseHandle(job)
                return None
        finally:
            _kernel32.CloseHandle(proc_handle)
        return int(job)


class PangolinTunnel(QObject):
    state_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process: QProcess | None = None
        self._win_job: int | None = None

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
        proc.finished.connect(proc.deleteLater)
        proc.started.connect(self._on_started)
        self._process = proc
        proc.start()
        self.state_changed.emit()

    def stop(self, *_args) -> None:
        """Stop the tunnel without blocking the UI or app shutdown."""
        proc = self._process
        if proc is None:
            return
        self._process = None
        stopped_tree = self._kill_windows_job()
        if proc.state() != QProcess.ProcessState.NotRunning:
            if sys.platform == "win32":
                if not stopped_tree:
                    proc.kill()
            else:
                proc.terminate()
                QTimer.singleShot(
                    750,
                    lambda p=proc: p.kill()
                    if p.state() != QProcess.ProcessState.NotRunning
                    else None,
                )
        logger.info("Pangolin tunnel stopped")
        self.state_changed.emit()

    def _kill_windows_job(self) -> bool:
        job = self._win_job
        self._win_job = None
        if sys.platform != "win32" or not job:
            return False
        try:
            _kernel32.TerminateJobObject(job, 1)
        finally:
            _kernel32.CloseHandle(job)
        return True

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
        proc = self.sender()
        if proc is self._process and sys.platform == "win32":
            pid = proc.processId()
            if pid:
                self._win_job = _create_job_for_pid(pid)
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
        self._kill_windows_job()
        self._process = None
        self.state_changed.emit()
