"""Tests for the optional Pangolin tunnel child-process wrapper."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PyQt6.QtTest import QTest

from jparty.tunnel import PangolinTunnel


def _wait_until(qapp, predicate, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        QTest.qWait(30)
    return False


@pytest.mark.skipif(sys.platform != "win32", reason="stub uses a Windows .cmd")
def test_stub_pangolin_starts_and_stops_own_tree_only(qapp, tmp_path, monkeypatch):
    args_file = tmp_path / "args.txt"
    stub = tmp_path / "pangolin.cmd"
    stub.write_text(
        "@echo off\r\n"
        f'echo %* > "{args_file}"\r\n'
        "ping -n 30 127.0.0.1 >nul\r\n",
        encoding="ascii",
    )
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    unrelated = subprocess.Popen(
        ["cmd.exe", "/c", "ping", "-n", "30", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    tunnel = PangolinTunnel()
    try:
        tunnel.start()
        assert _wait_until(qapp, args_file.is_file)
        assert args_file.read_text(encoding="ascii").strip().endswith("up site")
        assert _wait_until(qapp, tunnel.is_running)
        started = time.monotonic()
        tunnel.stop()
        assert time.monotonic() - started < 0.75, "stop must not block the UI thread"
        assert not tunnel.is_running()
        assert unrelated.poll() is None, "unrelated process must not be killed"
    finally:
        tunnel.stop()
        unrelated.kill()
        unrelated.wait(timeout=5)


def test_missing_pangolin_logs_and_does_not_block(qapp, tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("PATH", str(tmp_path))
    tunnel = PangolinTunnel()
    with caplog.at_level("WARNING"):
        tunnel.start()
    assert not tunnel.is_running()
    assert "Pangolin CLI not found" in caplog.text


@pytest.mark.skipif(sys.platform != "win32", reason="stub uses a Windows .cmd")
def test_pangolin_early_exit_is_logged_and_clears_state(
    qapp, tmp_path, monkeypatch, caplog
):
    stub = tmp_path / "pangolin.cmd"
    stub.write_text("@echo off\r\nexit /b 3\r\n", encoding="ascii")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    tunnel = PangolinTunnel()
    with caplog.at_level("WARNING"):
        tunnel.start()
        assert _wait_until(qapp, lambda: not tunnel.is_running())
    assert "exited unexpectedly" in caplog.text
