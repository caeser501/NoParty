"""Legacy style helpers kept for the display widgets.

Colours now live in :mod:`jparty.theme`; this module simply re-exports the
handful of Qt objects the widgets still use (``MyLabel`` and palette
constants).
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QStyle, QCommonStyle

from jparty import theme
from jparty.utils import DynamicLabel, add_shadow


class JPartyStyle(QCommonStyle):
    """Zero-margin common style (kept for backwards compatibility)."""

    PM_dict = {
        QStyle.PixelMetric.PM_LayoutBottomMargin: 0,
        QStyle.PixelMetric.PM_LayoutLeftMargin: 0,
        QStyle.PixelMetric.PM_LayoutRightMargin: 0,
        QStyle.PixelMetric.PM_LayoutTopMargin: 0,
        QStyle.PixelMetric.PM_LayoutHorizontalSpacing: 0,
        QStyle.PixelMetric.PM_LayoutVerticalSpacing: 0,
    }
    SH_dict = {
        QStyle.StyleHint.SH_Button_FocusPolicy: 0,
    }

    def pixelMetric(self, key, *args, **kwargs):
        return JPartyStyle.PM_dict.get(key, super().pixelMetric(key, *args, **kwargs))

    def styleHint(self, key, *args, **kwargs):
        return JPartyStyle.SH_dict.get(key, super().styleHint(key, *args, **kwargs))


class MyLabel(DynamicLabel):
    """Auto-sizing, bold, centred label with the theme's text colour."""

    def __init__(self, text, initialSize, parent=None):
        super().__init__(text, initialSize, parent)
        font = self.font()
        font.setBold(True)
        self.setFont(font)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        add_shadow(self)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
        self.setPalette(palette)
        self.show()


WINDOWPAL = QPalette()
WINDOWPAL.setColor(QPalette.ColorRole.Base, QColor(theme.PANEL))
WINDOWPAL.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
WINDOWPAL.setColor(QPalette.ColorRole.Text, QColor(theme.TEXT))
WINDOWPAL.setColor(QPalette.ColorRole.Window, QColor(theme.BG))
WINDOWPAL.setColor(QPalette.ColorRole.Button, QColor(theme.PANEL_2))
WINDOWPAL.setColor(QPalette.ColorRole.ButtonText, QColor(theme.TEXT))

JBLUE = QColor(theme.JBLUE)
DARKBLUE = QColor(theme.DARKBLUE)

CARDPAL = QPalette()
CARDPAL.setColor(QPalette.ColorRole.Window, JBLUE)
CARDPAL.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
