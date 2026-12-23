"""Shared pytest fixtures for the NoParty test-suite (headless Qt)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Headless Qt must be selected before any PyQt6 import happens.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    """One offscreen QApplication for the whole test session."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(["noparty-tests"])
    yield app
