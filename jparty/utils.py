"""Shared Qt helpers.

Note: the old ``simpleaudio``-based ``play_wave``/``SongPlayer`` and the
Daily-Double wager dialog have been removed (see crash audit - simpleaudio
was not thread-safe). Sound effects now go through :mod:`jparty.audio`.
"""

import re
import logging

from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPalette
from PyQt6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize


def format_score(score: int) -> str:
    """Format a score for compact display (plain values, M suffix over 1M)."""
    value = int(score)
    if abs(value) >= 1_000_000:
        sign = "-" if value < 0 else ""
        millions = f"{abs(value) / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{sign}{millions}M"
    if abs(value) >= 1000:
        return f"{value:,}"
    return str(value)


def elided_text(text: str, metrics: QFontMetrics, width: int) -> str:
    """Return ``text`` clipped to ``width`` with an ASCII ``...`` suffix."""
    if width <= 0:
        return ""
    text = str(text)
    if metrics.horizontalAdvance(text) <= width:
        return text
    ellipsis = "..."
    if metrics.horizontalAdvance(ellipsis) > width:
        return ellipsis
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        candidate = text[:mid].rstrip() + ellipsis
        if metrics.horizontalAdvance(candidate) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ellipsis


def wrapped_elided_lines(
    text: str, metrics: QFontMetrics, width: int, height: int
) -> list[str]:
    """Wrap ``text`` to ``width`` and ``height``, ending with ``...`` if cut."""
    if width <= 0 or height <= 0:
        return []
    words = str(text).split()
    if not words:
        return []
    line_h = max(1, metrics.lineSpacing())
    max_lines = max(1, int(height // line_h))
    lines: list[list[str]] = []
    current: list[str] = []
    overlong = None
    for word in words:
        word_w = metrics.horizontalAdvance(word)
        if word_w > width:
            overlong = word
            break
        if not current:
            current = [word]
            continue
        trial = " ".join(current + [word])
        if metrics.horizontalAdvance(trial) <= width:
            current.append(word)
        else:
            lines.append(current)
            current = [word]
    if current:
        lines.append(current)

    def finish(lines_words: list[list[str]], truncated: bool) -> list[str]:
        result = [" ".join(ws) for ws in lines_words]
        if not result:
            return []
        if len(result) > max_lines:
            result = result[:max_lines]
            truncated = True
            last = result[-1]
            candidate = last + " ..."
            if metrics.horizontalAdvance(candidate) <= width:
                result[-1] = candidate
            else:
                result[-1] = elided_text(last, metrics, width)
            return result
        if truncated:
            last = result[-1]
            candidate = last + " ..."
            if metrics.horizontalAdvance(candidate) <= width:
                result[-1] = candidate
            else:
                result[-1] = elided_text(last, metrics, width)
        return result

    if overlong is not None:
        if len(lines) < max_lines:
            lines.append([elided_text(overlong, metrics, width)])
            return [" ".join(ws) for ws in lines[:max_lines]]
        return finish(lines, truncated=True)
    return finish(lines, truncated=len(lines) > max_lines)


class ElidedLabel(QLabel):
    """Multi-line label that wraps and ends with ``...`` when space runs out.

    ``text()`` keeps the complete source string; only painting is shortened,
    so tests, tooltips and screen readers still see the full value.
    """

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        font = self.font()
        painter.setFont(font)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        rect = self.contentsRect()
        metrics = QFontMetrics(font)
        lines = wrapped_elided_lines(
            self.text(), metrics, rect.width(), rect.height()
        )
        if not lines:
            painter.end()
            return
        line_h = max(1, metrics.lineSpacing())
        total_h = len(lines) * line_h
        align = self.alignment()
        if align & Qt.AlignmentFlag.AlignTop:
            y = rect.top()
        elif align & Qt.AlignmentFlag.AlignBottom:
            y = rect.bottom() - total_h + 1
        else:
            y = rect.top() + (rect.height() - total_h) / 2.0
        for line in lines:
            line_w = metrics.horizontalAdvance(line)
            if align & Qt.AlignmentFlag.AlignHCenter:
                x = rect.left() + (rect.width() - line_w) / 2.0
            elif align & Qt.AlignmentFlag.AlignRight:
                x = rect.right() - line_w + 1
            else:
                x = rect.left()
            baseline = y + metrics.ascent() + max(
                0.0, (line_h - (metrics.ascent() + metrics.descent())) / 2.0
            )
            painter.drawText(int(round(x)), int(round(baseline)), line)
            y += line_h
        painter.end()


def add_balanced_button_row(layout, *buttons, spacing: int = 6):
    """Add a full-width row of equal-width buttons to ``layout``."""
    row = QHBoxLayout()
    row.setSpacing(int(spacing))
    for btn in buttons:
        btn.setProperty("compact", True)
        btn.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        row.addWidget(btn, 1)
    layout.addLayout(row)
    return row


"""add shadow to widget. Radius is proportion of widget height"""


def add_shadow(widget, radius=0.1, offset=3):
    from jparty import theme

    if theme.is_fusion():
        # Fusion keeps flat ink/paper surfaces; any depth is a hard offset
        # shadow painted by the widget itself, never a blurred text shadow.
        return
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(widget.height())
    shadow.setColor(QColor("black"))
    shadow.setOffset(offset)
    widget.setGraphicsEffect(shadow)


class AutosizeWidget(object):
    """This class is a mixin which must be inherited with a QWidget with a `text()` method."""

    def __init__(self, *args, **kwargs):
        self.autosize_margins = (0.0, 0.0, 0.0, 0.0)  # as percentage of size
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.autoresize()

    def sizeHint(self):
        return QSize()

    def minimumSizeHint(self):
        return QSize()

    def heightForWidth(self, w):
        return -1

    def resizeEvent(self, event):
        self.autoresize()

    def autoresize(self):
        if self.size().height() == 0 or self.text() == "":
            return None

        fontsize = self.autofitsize()
        font = self.font()
        font.setPixelSize(fontsize)
        self.setFont(font)

    def plaintext(self):
        text = self.text()
        text = re.sub("<br>", "\n", text)
        text = re.sub("<[^>]*>", "", text)
        return text

    def setAutosizeMargins(self, *args):
        """
        set the dynamic sizing margins.
        ---
        if 1 arg, set all margins,
        if 2 args, set width and height margins,
        if 4 args, set left, top, right and bottom margins
        """
        if len(args) == 1:
            self.autosize_margins = (args[0], args[0], args[0], args[0])
        elif len(args) == 2:
            self.autosize_margins = (args[0], args[1], args[0], args[1])
        elif len(args) == 4:
            self.autosize_margins = (args[0], args[1], args[2], args[3])
        else:
            raise Exception("Need 1, 2, or 4 arguments")

    def autofitsize(self, stepsize=1):
        """Largest pixel size <= initialSize that fits the label rect.

        Binary-searches the size instead of walking down 1px at a time; the
        old linear loop ran dozens of expensive QFontMetrics layouts per board
        tile and caused a visible hitch when a board first loaded.
        """
        font = self.font()

        ml, mt, mr, _md = self.autosize_margins
        rect = self.rect().adjusted(
            int(self.width() * ml),
            int(self.height() * mt),
            int(-self.width() * mr),
            int(-self.height() * mt),
        )

        text = self.plaintext()
        initial = int(self.initialSize())
        if initial <= 2:
            return max(initial, 2)

        def fits(size: int) -> bool:
            font.setPixelSize(size)
            return rect.contains(QFontMetrics(font).boundingRect(rect, self.flags(), text))

        if fits(initial):
            return initial
        lo, hi = 2, initial - 1
        best = 2
        while lo <= hi:
            mid = (lo + hi) // 2
            if fits(mid):
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return best


class DynamicLabel(QLabel, AutosizeWidget):
    def __init__(self, text, initialSize, parent=None):
        self.__initialSize = initialSize
        super().__init__(text, parent)

    def flags(self):
        flags = 0
        if self.wordWrap():
            flags |= Qt.TextFlag.TextWordWrap

        flags |= self.alignment()

        return flags

    def resizeEvent(self, event):
        AutosizeWidget.resizeEvent(self, event)

    def setText(self, text):
        super().setText(text)
        self.autoresize()

    def initialSize(self):
        if callable(self.__initialSize):
            return self.__initialSize()
        else:
            return self.__initialSize
