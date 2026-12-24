"""Legacy style helpers kept for the display widgets.

Colours now live in :mod:`jparty.theme`; this module simply re-exports the
handful of Qt objects the widgets still use (``MyLabel``).
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette

from jparty import theme
from jparty.utils import DynamicLabel, add_shadow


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
