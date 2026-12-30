"""NoParty visual themes.

All colours, fonts and the application stylesheet live here. Widgets refer to
tokens through this module and ``objectName`` selectors in the generated
stylesheet.

Two themes are available:
* ``fusion`` (default) - neobrutalist paper/ink construction with an arcade
  palette and pixel display type (proposal 06).
* ``classic`` - the original purple/gold night-party theme.
"""

from __future__ import annotations

import os

from PyQt6.QtCore import QObject, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPalette
from PyQt6.QtWidgets import QApplication, QProxyStyle, QStyle

from jparty.environ import resource_path

THEME_NAMES = ("fusion", "classic")
DEFAULT_THEME = "fusion"
THEME_ALIASES = {
    "default": "fusion",
    "fusion": "fusion",
    "neo-brutal-arcade": "fusion",
    "neo_brutal_arcade": "fusion",
    "neobrutalism": "fusion",
    "neubrutalism": "fusion",
    "arcade": "fusion",
    "classic": "classic",
    "original": "classic",
}

# ---- token sets ------------------------------------------------------------

_CLASSIC_TOKENS = {
    "BG": "#200a50",
    "BG_ALT": "#2a0f62",
    "PANEL": "#29125c",
    "PANEL_2": "#3b1c86",
    "BORDER": "#5b36b0",
    "TEXT": "#f7e5c5",
    "MUTED": "#c9b4ea",
    "DISABLED": "#a99bd4",
    "ACCENT": "#f7c77e",
    "ACCENT_2": "#8b3dff",
    "GOOD": "#7be08a",
    "BAD": "#ff7a8a",
    "DANGER_BG": "#ff6b81",
    "PAGE_TOP": "#2a0a66",
    "PAGE_MID": "#4a1ba3",
    "PAGE_BOTTOM": "#1b0642",
    "TILE_TOP": "#762de0",
    "TILE_BOTTOM": "#6120c8",
    "TILE_HOVER_TOP": "#8e55f2",
    "TILE_HOVER_BOTTOM": "#7030da",
    "TILE_TEXT": "#f9cd88",
    "CARD_TOP": "#fdeac6",
    "CARD_BOTTOM": "#f3c179",
    "CARD_TEXT": "#2b0c66",
    "TEAM_CARD_BORDER": "#673bb0",
    # shared extra tokens (classic keeps its soft rounded look)
    "PAPER": "#200a50",
    "CREAM": "#29125c",
    "INK": "#f7e5c5",
    "WHITE": "#3b1c86",
    "YELLOW": "#f7c77e",
    "CORAL": "#8b3dff",
    "BLUE": "#3b1c86",
    "MINT": "#7be08a",
    "ORANGE": "#f7c77e",
}

_FUSION_TOKENS = {
    "BG": "#FFF4D6",
    "BG_ALT": "#FFFBF0",
    "PANEL": "#FFFBF0",
    "PANEL_2": "#FFFFFF",
    "BORDER": "#101014",
    "TEXT": "#101014",
    "MUTED": "#4A4450",
    "DISABLED": "#7A7480",
    "ACCENT": "#101014",
    "ACCENT_2": "#FF5252",
    "GOOD": "#0B7A4B",
    "BAD": "#B42332",
    "DANGER_BG": "#FF5252",
    "PAGE_TOP": "#FFF4D6",
    "PAGE_MID": "#FFF4D6",
    "PAGE_BOTTOM": "#FFF4D6",
    "TILE_TOP": "#FFFBF0",
    "TILE_BOTTOM": "#FFFBF0",
    "TILE_HOVER_TOP": "#FFD23F",
    "TILE_HOVER_BOTTOM": "#FFD23F",
    "TILE_TEXT": "#101014",
    "CARD_TOP": "#FFD23F",
    "CARD_BOTTOM": "#FFD23F",
    "CARD_TEXT": "#101014",
    "TEAM_CARD_BORDER": "#101014",
    # arcade tokens used by the fusion look
    "PAPER": "#FFF4D6",
    "CREAM": "#FFFBF0",
    "INK": "#101014",
    "WHITE": "#FFFFFF",
    "YELLOW": "#FFD23F",
    "CORAL": "#FF5252",
    "BLUE": "#2196F3",
    "MINT": "#3DDC97",
    "ORANGE": "#FF9800",
}

_TOKEN_SETS = {"classic": _CLASSIC_TOKENS, "fusion": _FUSION_TOKENS}
_CAT_COLORS = ["#FFD23F", "#2196F3", "#FF5252", "#3DDC97", "#FF9800"]
_TEAM_COLORS = ["#FFD23F", "#FF5252", "#2196F3"]

_theme_name = "classic"  # import-time default keeps legacy tests/imports stable


def normalize_theme(name: str | None) -> str:
    """Return a canonical theme name; unknown/empty values map to fusion."""
    if not isinstance(name, str):
        return DEFAULT_THEME
    key = name.strip().lower()
    return THEME_ALIASES.get(key, DEFAULT_THEME)


def _apply_tokens(name: str) -> None:
    global _theme_name, CAT_COLORS, TEAM_COLORS, FONT_BODY, FONT_PIXEL
    tokens = _TOKEN_SETS[name]
    for key, value in tokens.items():
        globals()[key] = value
    _theme_name = name
    CAT_COLORS = list(_CAT_COLORS) if name == "fusion" else []
    TEAM_COLORS = list(_TEAM_COLORS) if name == "fusion" else []
    FONT_BODY = "Space Grotesk" if name == "fusion" else "Segoe UI"
    FONT_PIXEL = "Press Start 2P" if name == "fusion" else "Bahnschrift"


def current_name() -> str:
    return _theme_name


def set_theme(name: str | None) -> str:
    """Activate ``name`` (canonicalised) and update module tokens."""
    canonical = normalize_theme(name)
    _apply_tokens(canonical)
    return canonical


def is_fusion() -> bool:
    return _theme_name == "fusion"


# ---- fonts -----------------------------------------------------------------

_FONTS_LOADED = False
_FONT_FILES = (
    "SpaceGrotesk-Regular.ttf",
    "SpaceGrotesk-Bold.ttf",
    "PressStart2P-Regular.ttf",
)


def load_fonts() -> None:
    """Register bundled theme fonts (idempotent)."""
    global _FONTS_LOADED
    if _FONTS_LOADED:
        return
    for filename in _FONT_FILES:
        path = resource_path(os.path.join("fonts", filename))
        if os.path.isfile(path):
            QFontDatabase.addApplicationFont(path)
    _FONTS_LOADED = True


def display_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.Black) -> QFont:
    """Bold display type for scores, headers and large numbers."""
    font = QFont()
    if is_fusion():
        font.setFamilies(["Space Grotesk", "Segoe UI", "Arial", "Sans Serif"])
        font.setPixelSize(max(1, int(pixel_size)))
        font.setWeight(QFont.Weight.Bold)
        return font
    font.setFamilies(["Bahnschrift", "Arial Narrow", "DejaVu Sans", "Sans Serif"])
    font.setPixelSize(max(1, int(pixel_size)))
    font.setWeight(weight)
    font.setStretch(int(QFont.Stretch.Condensed))
    return font


def pixel_font(pixel_size: int) -> QFont:
    """Arcade pixel display face (falls back to Space Grotesk off-theme)."""
    font = QFont()
    if is_fusion():
        font.setFamilies(["Press Start 2P", "Courier New", "monospace"])
        font.setPixelSize(max(1, int(pixel_size)))
        font.setWeight(QFont.Weight.Normal)
        return font
    return display_font(pixel_size)


def body_font(pixel_size: int = 14) -> QFont:
    """Default application UI font for the active theme."""
    font = QFont()
    if is_fusion():
        font.setFamilies(["Space Grotesk", "Segoe UI", "Arial", "Sans Serif"])
    else:
        font.setFamilies(["Segoe UI", "Arial", "Sans Serif"])
    font.setPixelSize(max(1, int(pixel_size)))
    return font


# ---- painting helpers ------------------------------------------------------


def paint_page_background(widget) -> None:
    """Fill ``widget`` with the active page background."""
    painter = QPainter(widget)
    if is_fusion():
        painter.fillRect(widget.rect(), QColor(PAPER))
    else:
        gradient = QLinearGradient(0, 0, 0, max(1, widget.height()))
        gradient.setColorAt(0.0, QColor(PAGE_TOP))
        gradient.setColorAt(0.55, QColor(PAGE_MID))
        gradient.setColorAt(1.0, QColor(PAGE_BOTTOM))
        painter.fillRect(widget.rect(), gradient)
    painter.end()


def hard_shadow_draw(
    painter: QPainter,
    rect,
    fill: str,
    offset: int = 6,
    border: int = 4,
    shadow_color: str | None = None,
    border_color: str | None = None,
) -> None:
    """Paint a flat neobrutalist block with a hard offset shadow.

    ``rect`` spans both the block and its shadow (the block occupies
    ``rect.adjusted(0, 0, -offset, -offset)``). No-op for classic.

    Everything is snapped to whole pixels and drawn without antialiasing so
    the ink border and the ink shadow join as one solid unit (no hairline seam
    and no clipped/missing square corners at fractional widget sizes).
    """
    if not is_fusion():
        return
    ox = int(round(float(rect.x())))
    oy = int(round(float(rect.y())))
    ow = int(round(float(rect.width())))
    oh = int(round(float(rect.height())))
    if ow <= 2 or oh <= 2:
        return
    off = max(0, int(offset))
    b = max(1, int(border))
    bw = max(1, ow - off)
    bh = max(1, oh - off)
    ink = QColor(border_color) if border_color else QColor(INK)
    shadow_q = QColor(shadow_color) if shadow_color else ink

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    # Shadow first: x/oy+off .. ox+ow-1 / oy+oh-1 (it tucks behind the body).
    painter.fillRect(ox + off, oy + off, bw, bh, shadow_q)
    painter.fillRect(ox, oy, bw, bh, QColor(fill))
    # Ink border drawn as four integer pixel bands (corners fully covered).
    bt = min(b, bh)
    bl = min(b, bw)
    painter.fillRect(ox, oy, bw, bt, ink)
    painter.fillRect(ox, oy + bh - bt, bw, bt, ink)
    painter.fillRect(ox, oy, bl, bh, ink)
    painter.fillRect(ox + bw - bl, oy, bl, bh, ink)
    painter.restore()


def paint_fusion_team_box(
    painter: QPainter,
    rect,
    tab_color: str,
    *,
    offset: int = 6,
    border: int = 4,
    tab_w: int = 26,
    fill: str | None = None,
) -> None:
    """Paint the shared fusion team box (cream card, colour tab, hard shadow).

    Used by every team box: welcome/onboarding/buzzer-test roster cards,
    display + host score cards, and host-panel team cards. Keeping one painter
    guarantees identical corners, shadow step, tab and separator everywhere.
    """
    fill = fill or CREAM
    hard_shadow_draw(painter, rect, fill, offset=offset, border=border)
    ox = int(round(float(rect.x())))
    oy = int(round(float(rect.y())))
    oh = int(round(float(rect.height())))
    bh = max(1, oh - offset)
    tab_h = max(1, bh - 2 * border)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.fillRect(ox + border, oy + border, tab_w, tab_h, QColor(tab_color))
    painter.fillRect(
        ox + border + tab_w - border,
        oy + border,
        border,
        tab_h,
        QColor(INK),
    )
    painter.restore()


def apply_hard_button_shadow(button, offset: int = 4) -> None:
    """Give a dialog button a real hard offset shadow (no filled corners)."""
    if not is_fusion() or button.graphicsEffect() is not None:
        return
    from PyQt6.QtWidgets import QGraphicsDropShadowEffect

    effect = QGraphicsDropShadowEffect(button)
    effect.setBlurRadius(0)
    effect.setOffset(offset, offset)
    effect.setColor(QColor(INK))
    button.setGraphicsEffect(effect)


# ---- classic stylesheet (original look) ------------------------------------

STYLESHEET = f"""
QMainWindow, QWidget#appRoot {{
    background: qlineargradient(
        x1:0, y1:0, x2:0, y2:1,
        stop:0 {_CLASSIC_TOKENS['PAGE_TOP']}, stop:0.55 {_CLASSIC_TOKENS['PAGE_MID']}, stop:1 {_CLASSIC_TOKENS['PAGE_BOTTOM']}
    );
}}
QWidget#boardPage, QWidget#questionStage, QWidget#finalStage,
QWidget#finalDisplay, QWidget#welcomePage, QWidget#onboardingPage {{
    background: transparent;
}}
QLabel#boardTitle {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 20px;
    font-weight: 700;
    padding: 8px 12px;
}}
QLabel#hostHeader {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 24px;
    font-weight: 900;
    padding: 2px 2px;
}}
QLabel#boardHeaderTitle {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 26px;
    font-weight: 900;
    padding: 2px 2px;
}}
QLabel#metaLabel {{
    color: {_CLASSIC_TOKENS['MUTED']};
    font-size: 16px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#boostBadge {{
    background: {_CLASSIC_TOKENS['ACCENT']};
    color: #1a1427;
    border-radius: 10px;
    padding: 4px 12px;
    font-weight: 800;
}}
QLabel#questionText {{
    color: {_CLASSIC_TOKENS['TEXT']};
    font-size: 34px;
    font-weight: 700;
}}
QLabel#answerText {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 28px;
    font-weight: 800;
}}
QLabel#mediaMessage {{
    color: {_CLASSIC_TOKENS['CARD_TEXT']};
    font-size: 52px;
    font-weight: 900;
    background: transparent;
}}
QLabel#statusLabel {{
    font-size: 28px;
    font-weight: 900;
    background: transparent;
    border: 2px solid transparent;
    border-radius: 10px;
    padding: 3px 14px;
}}
QLabel#statusLabel[result="correct"] {{
    color: {_CLASSIC_TOKENS['GOOD']};
    background: {_CLASSIC_TOKENS['PANEL']};
    border-color: {_CLASSIC_TOKENS['GOOD']};
}}
QLabel#statusLabel[result="wrong"] {{
    color: {_CLASSIC_TOKENS['BAD']};
    background: {_CLASSIC_TOKENS['PANEL']};
    border-color: {_CLASSIC_TOKENS['BAD']};
}}
QLabel#questionCategory {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 1px;
}}
QLabel#questionValue {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 24px;
    font-weight: 900;
}}
QStackedWidget {{
    background: transparent;
}}
QFrame#teamCard {{
    background: rgba(30, 8, 70, 0.78);
    border: 2px solid {_CLASSIC_TOKENS['TEAM_CARD_BORDER']};
    border-radius: 16px;
}}
QFrame#teamCard[highlight="true"] {{
    border-color: {_CLASSIC_TOKENS['ACCENT']};
    background: rgba(70, 28, 150, 0.85);
}}
QLabel#teamName {{
    font-size: 17px;
    font-weight: 800;
    color: {_CLASSIC_TOKENS['ACCENT']};
}}
QLabel#teamScore {{
    font-family: "Bahnschrift";
    font-size: 42px;
    font-weight: 900;
    color: {_CLASSIC_TOKENS['TEXT']};
}}
QLabel#teamScore[negative="true"] {{
    color: {_CLASSIC_TOKENS['BAD']};
}}
QLabel#rosterUser {{
    color: {_CLASSIC_TOKENS['MUTED']};
    font-weight: 600;
}}
QLabel#rosterUser[offline="true"] {{
    color: #8f86b8;
}}
QLabel#rosterUser[lit="true"] {{
    color: #1a1427;
    background: {_CLASSIC_TOKENS['ACCENT']};
    border-radius: 8px;
    padding: 2px 8px;
    font-weight: 900;
}}
QLabel#rosterEmpty {{
    color: {_CLASSIC_TOKENS['MUTED']};
    font-weight: 600;
}}
QLabel#buzzerTeamTitle {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-weight: 900;
}}
QLabel#buzzerPlayerPill {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: {_CLASSIC_TOKENS['TEXT']};
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
    border-radius: 12px;
    font-weight: 800;
}}
QLabel#buzzerPlayerPill[offline="true"] {{
    color: #8f86b8;
}}
QLabel#buzzerPlayerPill[lit="true"] {{
    background: {_CLASSIC_TOKENS['ACCENT']};
    color: #1a1427;
    border-color: {_CLASSIC_TOKENS['ACCENT']};
}}
QLabel#buzzerEmpty {{
    color: {_CLASSIC_TOKENS['MUTED']};
    font-weight: 600;
}}
QLabel#finalCategory {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 26px;
    font-weight: 800;
    letter-spacing: 1px;
}}
QLabel#finalQuestion {{
    font-size: 36px;
    font-weight: 700;
}}
QLabel#finalAnswer {{
    color: {_CLASSIC_TOKENS['ACCENT']};
    font-size: 32px;
    font-weight: 800;
}}
QLabel#finalReviewTitle {{
    color: {_CLASSIC_TOKENS['ACCENT']};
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
    color: {_CLASSIC_TOKENS['GOOD']};
}}
QLabel#finalVerdict[result="wrong"] {{
    color: {_CLASSIC_TOKENS['BAD']};
}}
QLabel#finalProgress {{
    color: {_CLASSIC_TOKENS['MUTED']};
    font-size: 18px;
}}
QLabel#finalTitle {{
    font-size: 44px;
    font-weight: 900;
    color: {_CLASSIC_TOKENS['ACCENT']};
}}
QLabel#finalWinners {{
    font-size: 60px;
    font-weight: 900;
    color: {_CLASSIC_TOKENS['TEXT']};
}}
QLabel#finalStandings {{
    font-size: 22px;
    color: {_CLASSIC_TOKENS['MUTED']};
}}
QLabel#roomCode {{
    font-size: 30px;
    font-weight: 900;
    letter-spacing: 4px;
    color: {_CLASSIC_TOKENS['ACCENT']};
}}
QLabel#welcomeTitle {{
    font-size: 40px;
    font-weight: 900;
    color: {_CLASSIC_TOKENS['ACCENT']};
}}
QLabel#welcomeSubtitle {{
    color: {_CLASSIC_TOKENS['MUTED']};
    font-size: 15px;
}}
QPushButton {{
    background: {_CLASSIC_TOKENS['PANEL_2']};
    color: {_CLASSIC_TOKENS['TEXT']};
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 700;
}}
QPushButton:hover {{
    background: {_CLASSIC_TOKENS['ACCENT_2']};
    border-color: {_CLASSIC_TOKENS['ACCENT_2']};
}}
QPushButton:pressed {{
    background: {_CLASSIC_TOKENS['ACCENT']};
    color: #1a1427;
}}
QPushButton:focus {{
    border: 2px solid {_CLASSIC_TOKENS['ACCENT']};
}}
QPushButton:disabled {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: #a99bd4;
    border-color: {_CLASSIC_TOKENS['PANEL']};
}}
QPushButton#primaryButton:disabled {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: #a99bd4;
    border: 1px solid {_CLASSIC_TOKENS['PANEL']};
}}
QFrame#stageNav {{
    background: rgba(30, 8, 70, 0.85);
    border-bottom: 1px solid {_CLASSIC_TOKENS['BORDER']};
}}
QFrame#advanceBar {{
    background: {_CLASSIC_TOKENS['PANEL_2']};
    border: 2px solid {_CLASSIC_TOKENS['ACCENT']};
    border-radius: 10px;
}}
QLabel#advanceLabel {{
    color: {_CLASSIC_TOKENS['ACCENT']};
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
    border: 1px solid {_CLASSIC_TOKENS['ACCENT']};
}}
QPushButton#clueTileButton:hover {{
    background: {_CLASSIC_TOKENS['ACCENT_2']};
}}
QPushButton#clueTileButton:disabled {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: #a99bd4;
    border-color: {_CLASSIC_TOKENS['PANEL']};
}}
QPushButton#primaryButton {{
    background: {_CLASSIC_TOKENS['ACCENT']};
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
    background: {_CLASSIC_TOKENS['ACCENT']};
    color: #1a1427;
    border: 1px solid {_CLASSIC_TOKENS['ACCENT']};
}}
QPushButton#testBuzzersButton[active="true"]:hover {{
    background: #ffe08f;
}}
QComboBox, QLineEdit, QSpinBox, QListWidget, QTextEdit, QPlainTextEdit {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: {_CLASSIC_TOKENS['TEXT']};
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
    border-radius: 8px;
    padding: 4px 8px;
    selection-background-color: {_CLASSIC_TOKENS['ACCENT_2']};
}}
QComboBox:disabled {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: #a99bd4;
    border-color: {_CLASSIC_TOKENS['PANEL']};
}}
QComboBox:focus {{
    border: 2px solid {_CLASSIC_TOKENS['ACCENT']};
}}
QComboBox QAbstractItemView {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: {_CLASSIC_TOKENS['TEXT']};
    selection-background-color: {_CLASSIC_TOKENS['ACCENT_2']};
}}
QGroupBox {{
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
    border-radius: 10px;
    margin-top: 12px;
    padding-top: 8px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {_CLASSIC_TOKENS['ACCENT']};
}}
QTabWidget::pane {{
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
    border-radius: 8px;
    background: {_CLASSIC_TOKENS['PANEL']};
    top: 2px;
}}
QTabBar::tab {{
    background: {_CLASSIC_TOKENS['PANEL_2']};
    color: {_CLASSIC_TOKENS['TEXT']};
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 6px 14px;
    margin-right: 4px;
    font-weight: 700;
}}
QTabBar::tab:selected {{
    background: {_CLASSIC_TOKENS['ACCENT']};
    color: #1a1427;
    border-color: {_CLASSIC_TOKENS['ACCENT']};
}}
QTabBar::tab:hover:!selected {{
    background: {_CLASSIC_TOKENS['ACCENT_2']};
    border-color: {_CLASSIC_TOKENS['ACCENT_2']};
}}
QTabBar::tab:focus {{
    border: 2px solid {_CLASSIC_TOKENS['ACCENT']};
}}
QTabBar::tab:selected:focus {{
    border: 2px solid {_CLASSIC_TOKENS['TEXT']};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QToolTip {{
    background: {_CLASSIC_TOKENS['PANEL']};
    color: {_CLASSIC_TOKENS['TEXT']};
    border: 1px solid {_CLASSIC_TOKENS['BORDER']};
}}
"""

# ---- fusion stylesheet -----------------------------------------------------

_ARROW_DOWN = resource_path(os.path.join("icons", "dropdown_down.png")).replace("\\", "/")
_CHECK_MARK = resource_path(os.path.join("icons", "checkbox_check.png")).replace("\\", "/")

FUSION_STYLESHEET = f"""
QWidget {{
    color: {_FUSION_TOKENS['INK']};
}}
QMainWindow, QWidget#appRoot {{
    background: {_FUSION_TOKENS['PAPER']};
}}
QWidget#boardPage, QWidget#questionStage, QWidget#finalStage,
QWidget#finalDisplay, QWidget#welcomePage, QWidget#onboardingPage {{
    background: transparent;
}}
QLabel#boardTitle {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 20px;
    font-weight: 700;
    padding: 4px 6px;
}}
QLabel#hostHeader {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 22px;
    font-weight: 700;
    padding: 2px 2px;
}}
QLabel#boardHeaderTitle {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 22px;
    font-weight: 700;
    padding: 2px 2px;
}}
QLabel#metaLabel {{
    color: {_FUSION_TOKENS['MUTED']};
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#boostBadge {{
    background: {_FUSION_TOKENS['YELLOW']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    border-radius: 0;
    padding: 4px 12px;
    font-weight: 700;
}}
QLabel#questionText {{
    color: {_FUSION_TOKENS['INK']};
    background: transparent;
    font-size: 34px;
    font-weight: 700;
}}
QLabel#answerText {{
    color: {_FUSION_TOKENS['INK']};
    background: transparent;
    font-size: 28px;
    font-weight: 700;
}}
QLabel#mediaMessage {{
    color: {_FUSION_TOKENS['INK']};
    background: transparent;
    font-size: 52px;
    font-weight: 700;
}}
QLabel#statusLabel {{
    font-size: 28px;
    font-weight: 700;
    background: transparent;
    border: 3px solid transparent;
    padding: 3px 14px;
}}
QLabel#statusLabel[result="correct"] {{
    color: {_FUSION_TOKENS['GOOD']};
    background: {_FUSION_TOKENS['WHITE']};
    border-color: {_FUSION_TOKENS['GOOD']};
}}
QLabel#statusLabel[result="wrong"] {{
    color: {_FUSION_TOKENS['BAD']};
    background: {_FUSION_TOKENS['WHITE']};
    border-color: {_FUSION_TOKENS['BAD']};
}}
QLabel#questionCategory, QLabel#questionValue {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 24px;
    font-weight: 700;
}}
QStackedWidget {{
    background: transparent;
}}
QFrame#teamCard {{
    background: transparent;
    border: none;
}}
QFrame#teamCard[highlight="true"] {{
    background: transparent;
    border: none;
}}
QLabel#teamName {{
    color: {_FUSION_TOKENS['INK']};
    font-weight: 700;
}}
QLabel#teamScore {{
    color: {_FUSION_TOKENS['INK']};
}}
QLabel#teamScore[negative="true"] {{
    color: {_FUSION_TOKENS['BAD']};
}}
QLabel#rosterUser {{
    color: {_FUSION_TOKENS['INK']};
    font-weight: 700;
}}
QLabel#rosterUser[offline="true"] {{
    color: {_FUSION_TOKENS['MUTED']};
}}
QLabel#rosterUser[lit="true"] {{
    color: {_FUSION_TOKENS['INK']};
    background: {_FUSION_TOKENS['YELLOW']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 2px 8px;
    font-weight: 700;
}}
QLabel#rosterEmpty {{
    color: {_FUSION_TOKENS['MUTED']};
    font-weight: 700;
}}
QLabel#buzzerTeamTitle {{
    color: {_FUSION_TOKENS['INK']};
    font-weight: 700;
}}
QLabel#buzzerPlayerPill {{
    background: transparent;
    color: {_FUSION_TOKENS['INK']};
    border: none;
    border-radius: 0;
    padding: 2px 8px;
    font-weight: 700;
}}
QLabel#buzzerPlayerPill[offline="true"] {{
    color: {_FUSION_TOKENS['MUTED']};
}}
QLabel#buzzerPlayerPill[lit="true"] {{
    background: {_FUSION_TOKENS['YELLOW']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
}}
QLabel#buzzerEmpty {{
    color: {_FUSION_TOKENS['MUTED']};
    font-weight: 700;
}}
QLabel#finalCategory {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 26px;
    font-weight: 700;
}}
QLabel#finalQuestion {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 36px;
    font-weight: 700;
}}
QLabel#finalAnswer {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 32px;
    font-weight: 700;
}}
QLabel#finalReviewTitle {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 36px;
    font-weight: 700;
}}
QLabel#finalReviewText {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 28px;
}}
QLabel#finalVerdict {{
    font-size: 28px;
    font-weight: 700;
}}
QLabel#finalVerdict[result="correct"] {{
    color: {_FUSION_TOKENS['GOOD']};
}}
QLabel#finalVerdict[result="wrong"] {{
    color: {_FUSION_TOKENS['BAD']};
}}
QLabel#finalProgress {{
    color: {_FUSION_TOKENS['MUTED']};
    font-size: 18px;
    font-weight: 700;
}}
QLabel#finalTitle {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 44px;
    font-weight: 700;
}}
QLabel#finalWinners {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 60px;
    font-weight: 700;
}}
QLabel#finalStandings {{
    color: {_FUSION_TOKENS['MUTED']};
    font-size: 22px;
    font-weight: 700;
}}
QLabel#roomCode {{
    font-family: "Press Start 2P";
    font-size: 30px;
    font-weight: 400;
    letter-spacing: 2px;
    color: {_FUSION_TOKENS['INK']};
}}
QLabel#welcomeTitle {{
    font-family: "Press Start 2P";
    font-size: 40px;
    font-weight: 400;
    color: {_FUSION_TOKENS['INK']};
}}
QLabel#welcomeSubtitle {{
    color: {_FUSION_TOKENS['MUTED']};
    font-size: 15px;
    font-weight: 700;
}}
QLabel#onboardingTitle {{
    font-family: "Press Start 2P";
    color: {_FUSION_TOKENS['INK']};
    font-weight: 400;
}}
QPushButton {{
    background: {_FUSION_TOKENS['WHITE']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    border-radius: 0;
    padding: 6px 12px;
    font-weight: 700;
}}
QPushButton:hover {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QPushButton:pressed {{
    background: {_FUSION_TOKENS['CORAL']};
    color: {_FUSION_TOKENS['INK']};
}}
QPushButton:focus {{
    border: 4px solid {_FUSION_TOKENS['BLUE']};
}}
QPushButton:disabled {{
    background: {_FUSION_TOKENS['CREAM']};
    color: #7A7480;
    border-color: {_FUSION_TOKENS['INK']};
}}
QPushButton#primaryButton {{
    background: {_FUSION_TOKENS['YELLOW']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 8px 16px;
    font-size: 16px;
    font-weight: 700;
}}
QPushButton#primaryButton:hover {{
    background: #FFE07A;
}}
QPushButton#primaryButton:pressed {{
    background: {_FUSION_TOKENS['ORANGE']};
}}
QPushButton#primaryButton:disabled {{
    background: {_FUSION_TOKENS['CREAM']};
    color: #7A7480;
    border-color: {_FUSION_TOKENS['INK']};
}}
QDialog {{
    background: {_FUSION_TOKENS['CREAM']};
}}
QDialog QLabel {{
    font-weight: 700;
}}
QLabel#editorEditTag {{
    font-family: "Press Start 2P";
    font-size: 12px;
    background: {_FUSION_TOKENS['INK']};
    color: #FFFFFF;
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 6px 9px;
}}
QLabel#editorTitle {{
    font-size: 28px;
    font-weight: 700;
    color: {_FUSION_TOKENS['INK']};
}}
QListWidget#editorBoardList {{
    background: transparent;
    border: none;
    padding: 0;
    outline: 0;
}}
QListWidget#editorBoardList::item {{
    background: {_FUSION_TOKENS['CREAM']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 20px 14px;
    margin-bottom: 12px;
    font-size: 19px;
    font-weight: 700;
}}
QListWidget#editorBoardList::item:selected {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QPushButton#boardHeaderButton, QPushButton#editCellButton {{
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    color: {_FUSION_TOKENS['INK']};
    font-weight: 700;
}}
QPushButton#boardHeaderButton:hover, QPushButton#boardHeaderButton:pressed,
QPushButton#boardHeaderButton:focus, QPushButton#boardHeaderButton:disabled,
QPushButton#editCellButton:hover, QPushButton#editCellButton:pressed,
QPushButton#editCellButton:focus, QPushButton#editCellButton:disabled {{
    background: transparent;
    border: none;
}}
QPushButton[compact="true"] {{
    padding: 2px 6px;
}}
QWidget#moderatorPanel {{
    background: #FFFFFF;
    border-left: 4px solid {_FUSION_TOKENS['INK']};
}}
QLabel#hostMiniLogo {{
    font-family: "Press Start 2P";
    background: {_FUSION_TOKENS['YELLOW']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 4px 7px;
    font-size: 13px;
}}
QFrame#hostTeamCard {{
    background: transparent;
    border: none;
}}
QFrame#stageNav {{
    background: {_FUSION_TOKENS['CREAM']};
    border-bottom: 4px solid {_FUSION_TOKENS['INK']};
}}
QFrame#advanceBar {{
    background: {_FUSION_TOKENS['YELLOW']};
    border: 3px solid {_FUSION_TOKENS['INK']};
}}
QLabel#advanceLabel {{
    color: {_FUSION_TOKENS['INK']};
    font-size: 17px;
    font-weight: 700;
}}
QFrame#clueTileControls {{
    background: transparent;
    border: none;
}}
QPushButton#clueTileButton {{
    padding: 1px 3px;
    font-size: 12px;
    background: {_FUSION_TOKENS['WHITE']};
    border: 3px solid {_FUSION_TOKENS['INK']};
}}
QPushButton#clueTileButton:hover {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QPushButton#clueTileButton:disabled {{
    background: {_FUSION_TOKENS['CREAM']};
    color: #7A7480;
    border-color: #7A7480;
}}
QPushButton#testBuzzersButton[active="true"] {{
    background: {_FUSION_TOKENS['YELLOW']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
}}
QPushButton#testBuzzersButton[active="true"]:hover {{
    background: #FFE07A;
}}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QListWidget, QTextEdit, QPlainTextEdit {{
    background: {_FUSION_TOKENS['WHITE']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    border-radius: 0;
    padding: 5px 8px;
    selection-background-color: {_FUSION_TOKENS['YELLOW']};
    selection-color: {_FUSION_TOKENS['INK']};
}}
QComboBox {{
    padding-right: 32px;
}}
QComboBox:focus {{
    border: 4px solid {_FUSION_TOKENS['BLUE']};
}}
QComboBox#stageCombo {{
    background: {_FUSION_TOKENS['YELLOW']};
    font-weight: 700;
}}
QComboBox#stageCombo::drop-down {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QCheckBox {{
    color: {_FUSION_TOKENS['INK']};
    font-weight: 700;
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 3px solid {_FUSION_TOKENS['INK']};
    border-radius: 0;
    background: {_FUSION_TOKENS['WHITE']};
}}
QCheckBox::indicator:checked {{
    background: {_FUSION_TOKENS['YELLOW']};
    image: url("{_CHECK_MARK}");
}}
QCheckBox:disabled {{
    color: #7A7480;
}}
QCheckBox::indicator:disabled {{
    border-color: #7A7480;
    background: {_FUSION_TOKENS['CREAM']};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 30px;
    border: none;
    border-left: 3px solid {_FUSION_TOKENS['INK']};
    background: {_FUSION_TOKENS['WHITE']};
}}
QComboBox::down-arrow {{
    image: url("{_ARROW_DOWN}");
    width: 14px;
    height: 9px;
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 8px;
}}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 0px;
    height: 0px;
    border: none;
    background: transparent;
}}
QSpinBox::up-arrow, QSpinBox::down-arrow, QDoubleSpinBox::up-arrow, QDoubleSpinBox::down-arrow {{
    image: none;
    width: 0px;
    height: 0px;
}}
QMessageBox, QInputDialog {{
    background: {_FUSION_TOKENS['CREAM']};
}}
QMessageBox QLabel, QInputDialog QLabel {{
    color: {_FUSION_TOKENS['INK']};
    font-weight: 700;
    padding: 2px;
}}
QMessageBox QPushButton, QInputDialog QPushButton, QDialogButtonBox QPushButton {{
    min-width: 84px;
    min-height: 32px;
    padding: 4px 16px;
    background: {_FUSION_TOKENS['WHITE']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    border-radius: 0;
    font-weight: 700;
}}
QMessageBox QPushButton:hover, QInputDialog QPushButton:hover, QDialogButtonBox QPushButton:hover {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QMessageBox QPushButton:focus, QInputDialog QPushButton:focus, QDialogButtonBox QPushButton:focus {{
    background: {_FUSION_TOKENS['YELLOW']};
    border-color: {_FUSION_TOKENS['INK']};
}}
QMessageBox QPushButton:default, QInputDialog QPushButton:default {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background: {_FUSION_TOKENS['CREAM']};
    color: #7A7480;
    border-color: #7A7480;
}}
QComboBox QAbstractItemView {{
    background: {_FUSION_TOKENS['WHITE']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    selection-background-color: {_FUSION_TOKENS['YELLOW']};
    selection-color: {_FUSION_TOKENS['INK']};
}}
QGroupBox {{
    border: 3px solid {_FUSION_TOKENS['INK']};
    border-radius: 0;
    margin-top: 14px;
    padding-top: 10px;
    font-weight: 700;
    background: {_FUSION_TOKENS['CREAM']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {_FUSION_TOKENS['INK']};
}}
QListWidget::item {{
    padding: 6px 8px;
}}
QListWidget::item:selected {{
    background: {_FUSION_TOKENS['YELLOW']};
    color: {_FUSION_TOKENS['INK']};
}}
QTabWidget::pane {{
    border: none;
    background: {_FUSION_TOKENS['CREAM']};
    top: 0;
}}
QTabBar::tab {{
    background: {_FUSION_TOKENS['WHITE']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 8px 18px;
    font-weight: 700;
    margin-right: 8px;
}}
QTabBar::tab:selected {{
    background: {_FUSION_TOKENS['YELLOW']};
}}
QTabBar::tab:focus {{
    border: 4px solid {_FUSION_TOKENS['BLUE']};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: {_FUSION_TOKENS['CREAM']};
    width: 14px;
    margin: 0;
    border-left: 3px solid {_FUSION_TOKENS['INK']};
}}
QScrollBar::handle:vertical {{
    background: {_FUSION_TOKENS['INK']};
    min-height: 28px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QToolTip {{
    background: {_FUSION_TOKENS['WHITE']};
    color: {_FUSION_TOKENS['INK']};
    border: 3px solid {_FUSION_TOKENS['INK']};
    padding: 4px 8px;
}}
"""


def stylesheet(name: str | None = None) -> str:
    theme_name = normalize_theme(name) if name is not None else _theme_name
    return FUSION_STYLESHEET if theme_name == "fusion" else STYLESHEET


def _palette_for(tokens: dict) -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(tokens["BG"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(tokens["TEXT"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(tokens["PANEL"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(tokens["PANEL_2"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(tokens["TEXT"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(tokens["PANEL_2"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(tokens["TEXT"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(tokens["ACCENT_2"]))
    if _theme_name == "fusion":
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(tokens["INK"]))
    else:
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(tokens["PANEL"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(tokens["TEXT"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(tokens["MUTED"]))
    return pal


def apply_theme(app: QApplication, name: str | None = None) -> str:
    """Install the selected theme (default ``fusion``) on ``app``."""
    from PyQt6.QtWidgets import QProxyStyle, QStyle

    canonical = set_theme(name if name is not None else DEFAULT_THEME)
    load_fonts()
    app.setFont(body_font())
    if canonical == "fusion":
        # Fusion's flat theme hides keyboard-mnemonic underlines (clean
        # QMessageBox buttons) while keeping the Fusion base style.
        app.setStyle(_FusionProxyStyle("Fusion"))
    else:
        app.setStyle("Fusion")
    app.setPalette(_palette_for(_TOKEN_SETS[canonical]))
    app.setStyleSheet(stylesheet(canonical))
    app.setProperty("noparty_theme", canonical)
    flt = getattr(app, "_noparty_dialog_shadow_filter", None)
    if flt is None:
        flt = _FusionDialogShadowFilter(app)
        app.installEventFilter(flt)
        app._noparty_dialog_shadow_filter = flt
    return canonical


class _FusionDialogShadowFilter(QObject):
    """Give fusion dialog buttons a hard offset shadow when a dialog shows."""

    def eventFilter(self, obj, event):
        from PyQt6.QtCore import QEvent, QTimer
        from PyQt6.QtWidgets import QDialog

        if not is_fusion():
            return False
        if event.type() == QEvent.Type.Show and isinstance(obj, QDialog):
            # Defer until the dialog's own show/polish pass has finished.
            QTimer.singleShot(0, lambda d=obj: self._apply(d))
        return False

    def _apply(self, dlg) -> None:
        from PyQt6.QtWidgets import (
            QDialogButtonBox,
            QInputDialog,
            QLabel,
            QMessageBox,
            QPushButton,
        )

        if not is_fusion():
            return
        try:
            if isinstance(dlg, (QMessageBox, QInputDialog)):
                buttons = dlg.findChildren(QPushButton)
            else:
                buttons = []
                for box in dlg.findChildren(QDialogButtonBox):
                    buttons.extend(box.buttons())
            for btn in buttons:
                apply_hard_button_shadow(btn)
            for box in dlg.findChildren(QDialogButtonBox):
                lay = box.layout()
                if lay is not None:
                    lay.setSpacing(14)
                    m = lay.contentsMargins()
                    # Reserve room inside the button box so the bottom/right
                    # offset shadow is not clipped by the parent geometry.
                    lay.setContentsMargins(
                        m.left(), m.top(), max(m.right(), 6), max(m.bottom(), 6)
                    )
            if isinstance(dlg, QMessageBox):
                icon = dlg.findChild(QLabel, "qt_msgboxex_icon_label")
                if icon is not None:
                    icon.setPixmap(_fusion_question_icon(icon.width()))
        except RuntimeError:
            return


def _fusion_question_icon(size: int = 52):
    """Neobrutalist '?' badge for fusion QMessageBox dialogs."""
    from PyQt6.QtGui import QPixmap

    size = max(24, int(size))
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    side = size - 8
    total = side + 5
    painter = QPainter(pm)
    hard_shadow_draw(painter, QRectF(2, 2, total, total), YELLOW, offset=5, border=3)
    body = QRectF(2, 2, side, side)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setFont(pixel_font(max(12, int(side * 0.42))))
    painter.setPen(QColor(INK))
    painter.drawText(body, int(Qt.AlignmentFlag.AlignCenter), "?")
    painter.end()
    return pm


class _FusionProxyStyle(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        from PyQt6.QtWidgets import QStyle

        if hint == QStyle.StyleHint.SH_UnderlineShortcut:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def repolish(widget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


# Import-time state is classic so modules importing constants keep their
# historical values; ``apply_theme`` / ``set_theme`` switch to the active one.
_apply_tokens("classic")
