"""NoParty visual theme.

All colors and the application stylesheet live here so the UI can be
re-themed in one place. Widgets refer to colors through this module and via
``objectName`` selectors in :data:`STYLESHEET` instead of ad-hoc inline
styles.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPalette
from PyQt6.QtWidgets import QApplication

# ---- palette ---------------------------------------------------------------
BG = "#200a50"
BG_ALT = "#2a0f62"
PANEL = "#29125c"
PANEL_2 = "#3b1c86"
BORDER = "#5b36b0"
TEXT = "#f7e5c5"
MUTED = "#c9b4ea"
ACCENT = "#f7c77e"
ACCENT_2 = "#8b3dff"
GOOD = "#7be08a"
BAD = "#ff7a8a"
DANGER_BG = "#ff6b81"

# ---- board / card ----------------------------------------------------------

PAGE_TOP = "#2a0a66"
PAGE_MID = "#4a1ba3"
PAGE_BOTTOM = "#1b0642"
TILE_TOP = "#762de0"
TILE_BOTTOM = "#6120c8"
TILE_HOVER_TOP = "#8e55f2"
TILE_HOVER_BOTTOM = "#7030da"
TILE_TEXT = "#f9cd88"
CARD_TOP = "#fdeac6"
CARD_BOTTOM = "#f3c179"
CARD_TEXT = "#2b0c66"
# Opaque team-card border: a semi-transparent QSS border double-blends at
# rounded-corner joins and leaves bright seam pixels in Qt's stylesheet render.
TEAM_CARD_BORDER = "#673bb0"


def display_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.Black) -> QFont:
    """Bold condensed display type (falls back to system sans)."""
    font = QFont()
    font.setFamilies(["Bahnschrift", "Arial Narrow", "DejaVu Sans", "Sans Serif"])
    font.setPixelSize(max(1, int(pixel_size)))
    font.setWeight(weight)
    font.setStretch(int(QFont.Stretch.Condensed))
    return font


def paint_page_background(widget) -> None:
    """Fill ``widget`` with the deep purple page gradient."""
    painter = QPainter(widget)
    gradient = QLinearGradient(0, 0, 0, max(1, widget.height()))
    gradient.setColorAt(0.0, QColor(PAGE_TOP))
    gradient.setColorAt(0.55, QColor(PAGE_MID))
    gradient.setColorAt(1.0, QColor(PAGE_BOTTOM))
    painter.fillRect(widget.rect(), gradient)
    painter.end()

#: QSS for the whole application (installed by :func:`apply_theme`).
STYLESHEET = f"""
QWidget {{
    font-size: 14px;
}}
QMainWindow, QWidget#appRoot {{
    background: qlineargradient(
        x1:0, y1:0, x2:0, y2:1,
        stop:0 {PAGE_TOP}, stop:0.55 {PAGE_MID}, stop:1 {PAGE_BOTTOM}
    );
}}
QWidget#boardPage, QWidget#questionStage, QWidget#finalStage,
QWidget#finalDisplay, QWidget#welcomePage, QWidget#onboardingPage {{
    background: transparent;
}}
QLabel#boardTitle {{
    color: {ACCENT};
    font-size: 20px;
    font-weight: 700;
    padding: 8px 12px;
}}
QLabel#hostHeader {{
    color: {ACCENT};
    font-size: 24px;
    font-weight: 900;
    padding: 2px 2px;
}}
QLabel#boardHeaderTitle {{
    color: {ACCENT};
    font-size: 26px;
    font-weight: 900;
    padding: 2px 2px;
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
QLabel#mediaMessage {{
    color: {CARD_TEXT};
    font-size: 52px;
    font-weight: 900;
    background: transparent;
}}
QLabel#statusLabel {{
    font-size: 28px;
    font-weight: 900;
}}
QLabel#statusLabel[result="correct"] {{
    color: {GOOD};
}}
QLabel#statusLabel[result="wrong"] {{
    color: {BAD};
}}
QLabel#questionCategory {{
    color: {ACCENT};
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 1px;
}}
QLabel#questionValue {{
    color: {ACCENT};
    font-size: 24px;
    font-weight: 900;
}}
QStackedWidget {{
    background: transparent;
}}
QFrame#teamCard {{
    background: rgba(30, 8, 70, 0.78);
    border: 2px solid {TEAM_CARD_BORDER};
    border-radius: 16px;
}}
QFrame#teamCard[highlight="true"] {{
    border-color: {ACCENT};
    background: rgba(70, 28, 150, 0.85);
}}
QLabel#teamName {{
    font-size: 17px;
    font-weight: 800;
    color: {ACCENT};
}}
QLabel#teamScore {{
    font-family: "Bahnschrift";
    font-size: 42px;
    font-weight: 900;
    color: {TEXT};
}}
QLabel#teamScore[negative="true"] {{
    color: {BAD};
}}
QLabel#rosterUser {{
    color: {MUTED};
    font-weight: 600;
}}
QLabel#rosterUser[lit="true"] {{
    color: #1a1427;
    background: {ACCENT};
    border-radius: 8px;
    padding: 2px 8px;
    font-weight: 900;
}}
QLabel#rosterEmpty {{
    color: {MUTED};
    font-weight: 600;
}}
QLabel#buzzerTeamTitle {{
    color: {ACCENT};
    font-weight: 900;
}}
QLabel#buzzerPlayerPill {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 12px;
    font-weight: 800;
}}
QLabel#buzzerPlayerPill[lit="true"] {{
    background: {ACCENT};
    color: #1a1427;
    border-color: {ACCENT};
}}
QLabel#buzzerEmpty {{
    color: {MUTED};
    font-weight: 600;
}}
QLabel#finalCategory {{
    color: {ACCENT};
    font-size: 26px;
    font-weight: 800;
    letter-spacing: 1px;
}}
QLabel#finalQuestion {{
    font-size: 36px;
    font-weight: 700;
}}
QLabel#finalAnswer {{
    color: {ACCENT};
    font-size: 32px;
    font-weight: 800;
}}
QLabel#finalReviewTitle {{
    color: {ACCENT};
    font-size: 36px;
    font-weight: 900;
}}
QLabel#finalReviewText {{
    font-size: 28px;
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
    font-size: 18px;
}}
QLabel#finalTitle {{
    font-size: 44px;
    font-weight: 900;
    color: {ACCENT};
}}
QLabel#finalWinners {{
    font-size: 60px;
    font-weight: 900;
    color: {TEXT};
}}
QLabel#finalStandings {{
    font-size: 22px;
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
    color: #a99bd4;
    border-color: {PANEL};
}}
QPushButton#primaryButton:disabled {{
    background: {PANEL};
    color: #a99bd4;
    border: 1px solid {PANEL};
}}
QFrame#stageNav {{
    background: rgba(30, 8, 70, 0.85);
    border-bottom: 1px solid {BORDER};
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
    background: transparent;
    border: none;
}}
QPushButton#clueTileButton {{
    padding: 1px 3px;
    font-size: 12px;
    border-radius: 12px;
    background: #2b0c66;
    border: 1px solid {ACCENT};
}}
QPushButton#clueTileButton:hover {{
    background: {ACCENT_2};
}}
QPushButton#clueTileButton:disabled {{
    background: {PANEL};
    color: #a99bd4;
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
QPushButton[compact="true"] {{
    padding: 6px 7px;
}}
QPushButton#testBuzzersButton[active="true"] {{
    background: {ACCENT};
    color: #1a1427;
    border: 1px solid {ACCENT};
}}
QPushButton#testBuzzersButton[active="true"]:hover {{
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
QComboBox:disabled {{
    background: {PANEL};
    color: #a99bd4;
    border-color: {PANEL};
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
