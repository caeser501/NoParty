"""NoParty visual theme.

All colors and the application stylesheet live here so the UI can be
re-themed in one place. Widgets refer to colors through this module and via
``objectName`` selectors in :data:`STYLESHEET` instead of ad-hoc inline
styles.
"""

from __future__ import annotations

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

# ---- palette ---------------------------------------------------------------
BG = "#100e1c"
BG_ALT = "#17132b"
PANEL = "#1d1836"
PANEL_2 = "#2a2149"
BORDER = "#3b3266"
TEXT = "#f5eedc"
MUTED = "#a79dd0"
ACCENT = "#ffd166"
ACCENT_2 = "#8e6bff"
GOOD = "#6fe391"
BAD = "#ff6b81"
DANGER_BG = "#ff6b81"

# ---- board / card ----------------------------------------------------------
JBLUE = "#3b2a86"
DARKBLUE = "#2a1c63"

#: QSS for the whole application (installed by :func:`apply_theme`).
STYLESHEET = f"""
QWidget {{
    color: {TEXT};
    font-size: 14px;
}}
QMainWindow, QWidget#appRoot {{
    background: {BG};
}}
QWidget#boardPage, QWidget#questionStage, QWidget#finalStage,
QWidget#finalDisplay, QWidget#welcomePage {{
    background: {BG};
}}
QLabel#boardTitle {{
    color: {ACCENT};
    font-size: 20px;
    font-weight: 700;
    padding: 8px 12px;
}}
QLabel#metaLabel {{
    color: {MUTED};
    font-size: 16px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#boostBadge {{
    background: {ACCENT};
    color: #1a1427;
    border-radius: 10px;
    padding: 4px 12px;
    font-weight: 800;
}}
QLabel#questionText {{
    color: {TEXT};
    font-size: 34px;
    font-weight: 700;
}}
QLabel#answerText {{
    color: {ACCENT};
    font-size: 28px;
    font-weight: 800;
}}
QLabel#statusLabel {{
    font-size: 24px;
    font-weight: 800;
}}
QLabel#statusLabel[result="correct"] {{
    color: {GOOD};
}}
QLabel#statusLabel[result="wrong"] {{
    color: {BAD};
}}
QLabel#questionCategory {{
    color: {ACCENT};
    font-size: 22px;
    font-weight: 800;
    letter-spacing: 2px;
}}
QLabel#questionValue {{
    color: {TEXT};
    font-size: 26px;
    font-weight: 800;
}}
QStackedWidget {{
    background: transparent;
}}
QFrame#teamCard {{
    background: {PANEL};
    border: 2px solid {BORDER};
    border-radius: 14px;
}}
QFrame#teamCard[highlight="true"] {{
    border-color: {ACCENT};
    background: {PANEL_2};
}}
QLabel#teamName {{
    font-size: 18px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#teamScore {{
    font-size: 42px;
    font-weight: 900;
    color: {TEXT};
}}
QLabel#teamScore[negative="true"] {{
    color: {BAD};
}}
QLabel#finalCategory {{
    color: {ACCENT};
    font-size: 24px;
    font-weight: 800;
    letter-spacing: 1px;
}}
QLabel#finalQuestion {{
    font-size: 28px;
    font-weight: 700;
}}
QLabel#finalAnswer {{
    color: {ACCENT};
    font-size: 24px;
    font-weight: 800;
}}
QLabel#finalReviewTitle {{
    color: {ACCENT};
    font-size: 30px;
    font-weight: 800;
}}
QLabel#finalReviewText {{
    font-size: 24px;
}}
QLabel#finalVerdict {{
    font-size: 28px;
    font-weight: 800;
}}
QLabel#finalVerdict[result="correct"] {{
    color: {GOOD};
}}
QLabel#finalVerdict[result="wrong"] {{
    color: {BAD};
}}
QLabel#finalProgress {{
    color: {MUTED};
    font-size: 16px;
}}
QLabel#finalTitle {{
    font-size: 40px;
    font-weight: 800;
    color: {ACCENT};
}}
QLabel#finalWinners {{
    font-size: 54px;
    font-weight: 900;
    color: {TEXT};
}}
QLabel#finalStandings {{
    font-size: 20px;
    color: {MUTED};
}}
QLabel#roomCode {{
    font-size: 30px;
    font-weight: 900;
    letter-spacing: 4px;
    color: {ACCENT};
}}
QLabel#welcomeTitle {{
    font-size: 40px;
    font-weight: 900;
    color: {ACCENT};
}}
QLabel#welcomeSubtitle {{
    color: {MUTED};
    font-size: 15px;
}}
QPushButton {{
    background: {PANEL_2};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 700;
}}
QPushButton:hover {{
    background: {ACCENT_2};
    border-color: {ACCENT_2};
}}
QPushButton:pressed {{
    background: {ACCENT};
    color: #1a1427;
}}
QPushButton:disabled {{
    background: {PANEL};
    color: #665e8f;
    border-color: {PANEL};
}}
QFrame#advanceBar {{
    background: {PANEL_2};
    border: 2px solid {ACCENT};
    border-radius: 10px;
}}
QLabel#advanceLabel {{
    color: {ACCENT};
    font-size: 17px;
    font-weight: 800;
}}
QFrame#clueTileControls {{
    background: #1a1235;
    border: 1px solid {ACCENT_2};
    border-radius: 8px;
}}
QPushButton#clueTileButton {{
    padding: 1px 3px;
    font-size: 12px;
    border-radius: 5px;
    background: #46379a;
    border: 1px solid #6c5ce7;
}}
QPushButton#clueTileButton:hover {{
    background: {ACCENT_2};
}}
QPushButton#clueTileButton:disabled {{
    background: {PANEL};
    color: #665e8f;
    border-color: {PANEL};
}}
QPushButton#primaryButton {{
    background: {ACCENT};
    color: #1a1427;
    border: none;
    padding: 10px 18px;
    font-size: 16px;
}}
QPushButton#primaryButton:hover {{
    background: #ffe08f;
}}
QComboBox, QLineEdit, QSpinBox, QListWidget, QTextEdit, QPlainTextEdit {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px 8px;
    selection-background-color: {ACCENT_2};
}}
QComboBox QAbstractItemView {{
    background: {PANEL};
    color: {TEXT};
    selection-background-color: {ACCENT_2};
}}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 12px;
    padding-top: 8px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {ACCENT};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QToolTip {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
}}
"""


def apply_theme(app: QApplication) -> None:
    """Install the NoParty palette and stylesheet on ``app``."""
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL_2))
    pal.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(PANEL_2))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT_2))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(MUTED))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)


def repolish(widget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
