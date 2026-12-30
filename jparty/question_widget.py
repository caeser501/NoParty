"""Player-facing question stage.

Shows the question inside a large card on the page: the card scales up from
the selected board pill, displays the question text (and shared media), then
shows the answer on reveal. Text answers flip the card; media answers stay
visible with a compact answer caption beneath them. A text question that gets a
buzz before the host confirms the reading hides its text until confirmation. Normal questions are visible immediately; boost questions stay
hidden (with their media) until the wager is accepted and the host reveals the
question. Any buzz pauses media/effects immediately.
"""

from __future__ import annotations

import html
import math

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QRect,
    QRectF,
    QPropertyAnimation,
    QTimer,
    Qt,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.session import localized_text


def _wrap_text(text: str, metrics: QFontMetrics, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            trial = word if not current else f"{current} {word}"
            if metrics.horizontalAdvance(trial) <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines or [""]


_FIT_CACHE: dict[tuple, tuple] = {}
_FIT_CACHE_LIMIT = 128


def _fit_text_layout(
    display: str,
    width: int,
    height: int,
    start_size: int,
    minimum: int,
    line_spacing: float,
):
    key = (
        display,
        width,
        height,
        int(start_size),
        int(minimum),
        round(float(line_spacing), 3),
    )
    cached = _FIT_CACHE.get(key)
    if cached is not None:
        return cached
    lo = max(6, int(minimum))
    hi = max(int(start_size), int(height * 1.05), lo)
    best_size = lo
    best_font = theme.display_font(lo)
    best_metrics = QFontMetrics(best_font)
    best_lines = _wrap_text(display, best_metrics, width)
    best_pitch = max(
        1, int((best_metrics.ascent() + best_metrics.descent()) * line_spacing)
    )
    while lo <= hi:
        mid = (lo + hi) // 2
        font = theme.display_font(mid)
        metrics = QFontMetrics(font)
        lines = _wrap_text(display, metrics, width)
        pitch = max(1, int((metrics.ascent() + metrics.descent()) * line_spacing))
        total = len(lines) * pitch
        fits = (
            all(metrics.horizontalAdvance(line) <= width for line in lines)
            and total <= height
        )
        if fits:
            best_size = mid
            best_font = font
            best_metrics = metrics
            best_lines = lines
            best_pitch = pitch
            lo = mid + 1
        else:
            hi = mid - 1
    _ = best_size
    result = (best_font, best_metrics, best_lines, best_pitch)
    if len(_FIT_CACHE) >= _FIT_CACHE_LIMIT:
        _FIT_CACHE.pop(next(iter(_FIT_CACHE)))
    _FIT_CACHE[key] = result
    return result


def _draw_fitted_text(
    painter: QPainter,
    rect: QRect,
    text: str,
    start_size: int,
    color: str,
    minimum: int = 14,
    line_spacing: float = 0.93,
) -> None:
    """Draw wrapped uppercase text with tight line spacing, auto-fitting."""
    display = str(text).upper()
    width = max(1, rect.width())
    height = max(1, rect.height())
    best_font, best_metrics, best_lines, best_pitch = _fit_text_layout(
        display, width, height, int(start_size), int(minimum), float(line_spacing)
    )
    pitch = best_pitch
    total = len(best_lines) * pitch
    top = rect.top() + (height - total) / 2
    painter.setFont(best_font)
    painter.setPen(QColor(color))
    for i, line in enumerate(best_lines):
        if not line:
            continue
        line_width = best_metrics.horizontalAdvance(line)
        x = rect.left() + (width - line_width) / 2
        baseline = (
            top
            + i * pitch
            + best_metrics.ascent()
            + max(0, (pitch - (best_metrics.ascent() + best_metrics.descent())) / 2)
        )
        painter.drawText(int(round(x)), int(round(baseline)), line)


class StagePill(QFrame):
    """Flat stage header pill with a coloured hard offset shadow (fusion)."""

    def __init__(self, shadow_color: str, parent=None):
        super().__init__(parent)
        self.shadow_color = shadow_color
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        theme.hard_shadow_draw(
            painter, self.rect(), theme.INK, offset=7, border=4,
            shadow_color=self.shadow_color,
        )
        painter.end()


class StageSticker(QWidget):
    """Small tilted stage label with in/out pop animation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._fill = theme.CORAL
        self._t = 0.0
        self._anim: QPropertyAnimation | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def _get_t(self) -> float:
        return self._t

    def _set_t(self, value: float) -> None:
        self._t = float(value)
        self.update()

    t = pyqtProperty(float, _get_t, _set_t)

    def _animate_to(self, end: float, duration: int, easing: QEasingCurve.Type, hide_after: bool):
        if self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
        anim = QPropertyAnimation(self, b"t", self)
        anim.setDuration(duration)
        anim.setStartValue(self._t)
        anim.setEndValue(end)
        anim.setEasingCurve(easing)
        if hide_after:
            anim.finished.connect(self.hide)
        self._anim = anim
        anim.start()

    def show_sticker(self, text: str, fill: str | None = None) -> None:
        new_text = str(text or "")
        new_fill = fill or theme.CORAL
        if not new_text:
            self.clear_sticker()
            return
        out_running = (
            self._anim is not None
            and self._anim.state() == QPropertyAnimation.State.Running
            and self._anim.endValue() == 0.0
        )
        already = (
            self.isVisible()
            and self._text == new_text
            and self._t > 0.9
            and not out_running
        )
        self._text = new_text
        self._fill = new_fill
        font = theme.display_font(23)
        metrics = QFontMetrics(font)
        text_w = metrics.horizontalAdvance(self._text.upper())
        self.setFixedSize(text_w + 34 + 5 + 18, metrics.height() + 16 + 5 + 18)
        if already:
            self.update()
            return
        self._t = 0.0
        self.show()
        self.raise_()
        self._animate_to(1.0, 190, QEasingCurve.Type.OutBack, False)

    def clear_sticker(self) -> None:
        if not self.isVisible():
            return
        self._animate_to(0.0, 120, QEasingCurve.Type.InCubic, True)

    def paintEvent(self, event):
        if not self._text or self._t <= 0.001:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        t = self._t
        opacity = max(0.0, min(1.0, t * 1.25))
        scale = max(0.5, 0.78 + 0.22 * t)
        painter.setOpacity(opacity)
        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.scale(scale, scale)
        painter.translate(-self.width() / 2.0, -self.height() / 2.0)
        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.rotate(-4)
        painter.translate(-self.width() / 2.0, -self.height() / 2.0)
        body = QRectF(self.rect()).adjusted(8, 10, -10, -12)
        # Flat fills (no stroked rect) keep border + shadow one solid ink unit
        # with no hairline colour sliver between them.
        painter.fillRect(body.translated(5, 5), QColor(theme.INK))
        painter.fillRect(body, QColor(theme.INK))
        painter.fillRect(body.adjusted(4, 4, -4, -4), QColor(self._fill))
        painter.setFont(theme.display_font(23))
        painter.setPen(QColor(theme.INK))
        painter.drawText(body, int(Qt.AlignmentFlag.AlignCenter), self._text.upper())
        painter.end()


class FlipCard(QWidget):
    """Big cream card that can flip from the question face to the answer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._front = ""
        self._back = ""
        self._show_back = False
        self._flip = 0.0
        self._front_color: str | None = None
        self._back_color: str | None = None
        self._front_max = 164
        self._back_max = 148
        self.sticker: StageSticker | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(160)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._anim = QPropertyAnimation(self, b"flip", self)
        self._anim.setDuration(300 if theme.is_fusion() else 360)
        self._anim.setEasingCurve(
            QEasingCurve.Type.OutCubic if theme.is_fusion() else QEasingCurve.Type.InOutCubic
        )
        if theme.is_fusion():
            self.sticker = StageSticker(self)
            self.sticker.move(30, 26)
        self._anim.finished.connect(
            lambda: QTimer.singleShot(0, self._sync_sticker_flip_visibility)
        )

    def set_max_fonts(self, front: int, back: int) -> None:
        self._front_max = int(front)
        self._back_max = int(back)

    @staticmethod
    def _sticker_should_show(sticker) -> bool:
        if not sticker._text:
            return False
        if sticker._t > 0.001:
            return True
        anim = sticker._anim
        return bool(
            anim is not None
            and anim.state() == QPropertyAnimation.State.Running
            and float(anim.endValue() or 0.0) > 0.0
        )

    def _sync_sticker_flip_visibility(self) -> None:
        sticker = self.sticker
        if sticker is None:
            return
        flipping = self._show_back and (
            self._anim.state() == QPropertyAnimation.State.Running
            or 0.001 < self._flip < 0.999
        )
        if flipping:
            if sticker.isVisible():
                sticker.hide()
            return
        if self._sticker_should_show(sticker):
            if not sticker.isVisible():
                sticker.show()
        elif sticker.isVisible():
            sticker.hide()

    def set_sticker(self, text: str | None, fill: str | None = None) -> None:
        if self.sticker is None:
            return
        if not text:
            self.sticker.clear_sticker()
            return
        self.sticker.move(30, 26)
        self.sticker.show_sticker(text, fill)
        self._sync_sticker_flip_visibility()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.sticker is not None:
            self.sticker.move(30, 26)

    def set_front_color(self, color: str | None) -> None:
        """Fusion-only override for the question-face fill."""
        self._front_color = color
        self.update()

    def set_back_color(self, color: str | None) -> None:
        """Fusion-only override for the answer-face fill."""
        self._back_color = color
        self.update()

    def get_flip(self) -> float:
        return self._flip

    def set_flip(self, value: float):
        self._flip = float(value)
        self._sync_sticker_flip_visibility()
        self.update()

    flip = pyqtProperty(float, get_flip, set_flip)

    def set_front(self, text: str):
        self._front = text or ""
        if not self._show_back and self._anim.state() != QPropertyAnimation.State.Running:
            self._flip = 0.0
        self.update()

    def set_back(self, text: str):
        self._back = text or ""
        self.update()

    def reset_front(self):
        self._anim.stop()
        self._show_back = False
        self._flip = 0.0
        self._sync_sticker_flip_visibility()
        self.update()

    def show_back(self, text: str, animate: bool = True):
        self._back = text or ""
        self._show_back = True
        if animate and self.isVisible():
            self._anim.stop()
            self._flip = 0.0
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.start()
            self._sync_sticker_flip_visibility()
        else:
            self._anim.stop()
            self._flip = 1.0
            self._sync_sticker_flip_visibility()
            self.update()

    def _sticker_reserve_rect(self):
        sticker = self.sticker
        if sticker is None or not sticker._text:
            return None
        active = sticker._t > 0.01 or sticker.isVisible()
        if not active:
            anim = sticker._anim
            active = bool(
                anim is not None
                and anim.state() == QPropertyAnimation.State.Running
                and float(anim.endValue() or 0.0) > 0.0
            )
        if not active:
            return None
        return sticker.geometry().adjusted(-2, -2, 2, 2)

    def _fusion_text_layout(self, body: QRectF, text: str, cap: int):
        inner = body.adjusted(
            body.width() * 0.07,
            body.height() * 0.075,
            -body.width() * 0.07,
            -body.height() * 0.075,
        ).toRect()
        start = max(18, min(cap, int(body.height() * 0.34)))
        display = str(text).upper()
        reserve = self._sticker_reserve_rect()

        def layout_for(rect):
            font, metrics, lines, pitch = _fit_text_layout(
                display,
                max(1, rect.width()),
                max(1, rect.height()),
                start,
                14,
                0.93,
            )
            total = len(lines) * pitch
            top = rect.top() + (rect.height() - total) / 2
            line_rects = []
            for i, line in enumerate(lines):
                if not line:
                    continue
                line_w = metrics.horizontalAdvance(line)
                x = rect.left() + (rect.width() - line_w) / 2
                line_rects.append((x, top + i * pitch, line_w, pitch))
            return font, metrics, lines, pitch, top, line_rects

        result = layout_for(inner)
        if reserve is not None:
            overlaps = False
            for x, y, line_w, pitch in result[5]:
                if QRectF(x, y, line_w, pitch).intersects(QRectF(reserve)):
                    overlaps = True
                    break
            if overlaps:
                gap = 6
                new_top = reserve.bottom() + gap
                if new_top < inner.bottom() - 24:
                    inner = QRect(
                        inner.left(),
                        new_top,
                        inner.width(),
                        inner.bottom() - new_top + 1,
                    )
                    result = layout_for(inner)
        font, metrics, lines, pitch, top, line_rects = result
        return inner, font, metrics, lines, pitch, top, line_rects

    def fusion_text_line_rects(self, text: str | None = None, showing_back: bool = False):
        """Line boxes used for the fusion text layout (for overlap checks)."""
        width = max(1, self.width())
        height = max(1, self.height())
        card = QRectF(0, 0, width, height).adjusted(4, 4, -4, -4)
        body = card.adjusted(0, 0, -10, -10)
        if text is None:
            text = self._back if showing_back else self._front
        cap = self._back_max if showing_back else self._front_max
        if not text:
            return []
        *_, line_rects = self._fusion_text_layout(body, text, cap)
        return [QRectF(x, y, w, h) for x, y, w, h in line_rects]

    def _draw_fusion_text(self, painter, body: QRectF, text: str, cap: int) -> None:
        inner, font, metrics, lines, pitch, top, _line_rects = (
            self._fusion_text_layout(body, text, cap)
        )
        painter.setFont(font)
        painter.setPen(QColor(theme.INK))
        for i, line in enumerate(lines):
            if not line:
                continue
            line_width = metrics.horizontalAdvance(line)
            x = inner.left() + (inner.width() - line_width) / 2
            baseline = (
                top
                + i * pitch
                + metrics.ascent()
                + max(
                    0,
                    (pitch - (metrics.ascent() + metrics.descent())) / 2,
                )
            )
            painter.drawText(int(round(x)), int(round(baseline)), line)

    def paintEvent(self, event):
        width = max(1, self.width())
        height = max(1, self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # Horizontal flip around the vertical centre line.
        scale_x = abs(math.cos(math.pi * self._flip)) if self._show_back else 1.0
        scale_x = max(0.02, scale_x)
        card = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        showing_back = self._show_back and self._flip >= 0.5
        text = self._back if showing_back else self._front
        if theme.is_fusion():
            fill = (
                (self._back_color or theme.MINT)
                if showing_back
                else (self._front_color or theme.YELLOW)
            )
            offset = 10
            full_body = card.adjusted(0, 0, -offset, -offset)
            body_w = max(1.0, full_body.width() * scale_x)
            left = width / 2.0 + (full_body.left() - width / 2.0) * scale_x
            target_body = QRectF(
                left, full_body.top(), body_w, full_body.height()
            )
            outer = QRectF(
                target_body.left(), card.top(), body_w + offset, card.height()
            )
            # Paint the body, hard shadow and ink border unscaled so the
            # outline stays crisp while the card narrows horizontally.
            theme.hard_shadow_draw(
                painter, outer, fill, offset=offset, border=4
            )
            if text and target_body.width() > 2:
                clip = target_body.adjusted(4, 4, -4, -4)
                painter.save()
                painter.setClipRect(clip)
                painter.translate(width / 2, height / 2)
                painter.scale(scale_x, 1.0)
                painter.translate(-width / 2, -height / 2)
                self._draw_fusion_text(
                    painter,
                    full_body,
                    text,
                    self._back_max if showing_back else self._front_max,
                )
                painter.restore()
            return
        painter.translate(width / 2, height / 2)
        painter.scale(scale_x, 1.0)
        painter.translate(-width / 2, -height / 2)
        radius = min(52.0, card.height() * 0.14)
        path = QPainterPath()
        path.addRoundedRect(card, radius, radius)
        gradient = QLinearGradient(card.topLeft(), card.bottomLeft())
        gradient.setColorAt(0.0, QColor(theme.CARD_TOP))
        gradient.setColorAt(1.0, QColor(theme.CARD_BOTTOM))
        painter.fillPath(path, gradient)
        pen = QPen(QColor(255, 255, 255, 70))
        pen.setWidthF(1.5)
        painter.setPen(pen)
        painter.drawPath(path)

        if text:
            inner = card.adjusted(
                card.width() * 0.07,
                card.height() * 0.075,
                -card.width() * 0.07,
                -card.height() * 0.075,
            ).toRect()
            start = max(18, min(320, int(card.height() * 0.34)))
            _draw_fitted_text(painter, inner, text, start, theme.CARD_TEXT)


class ScaleOverlay(QWidget):
    """Animated pill that grows from a board tile into the question card."""

    finished = pyqtSignal()
    resized = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._t = 0.0
        self._r0 = QRectF()
        self._r1 = QRectF()
        self._text = ""
        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(270 if theme.is_fusion() else 340)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self.finished.emit)
        self.hide()

    def get_progress(self) -> float:
        return self._t

    def set_progress(self, value: float):
        self._t = float(value)
        self._update_geometry()
        self.update()
        self.resized.emit()

    progress = pyqtProperty(float, get_progress, set_progress)

    def start(self, start_rect: QRect, end_rect: QRect, text: str):
        self._r0 = QRectF(start_rect)
        self._r1 = QRectF(end_rect)
        self._text = str(text or "")
        self._t = 0.0
        self.setGeometry(start_rect)
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _update_geometry(self):
        t = self._t
        x = self._r0.x() + (self._r1.x() - self._r0.x()) * t
        y = self._r0.y() + (self._r1.y() - self._r0.y()) * t
        w = self._r0.width() + (self._r1.width() - self._r0.width()) * t
        h = self._r0.height() + (self._r1.height() - self._r0.height()) * t
        self.setGeometry(QRectF(x, y, w, h).toAlignedRect())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if rect.width() <= 2 or rect.height() <= 2:
            return
        if theme.is_fusion():
            theme.hard_shadow_draw(painter, rect, theme.YELLOW, offset=4, border=4)
            if self._text:
                body = rect.adjusted(0, 0, -4, -4)
                inner = body.adjusted(
                    body.width() * 0.06,
                    body.height() * 0.05,
                    -body.width() * 0.06,
                    -body.height() * 0.05,
                ).toRect()
                font = theme.pixel_font(max(10, int(body.height() * 0.42)))
                painter.setFont(font)
                painter.setPen(QColor(theme.INK))
                painter.drawText(
                    inner,
                    int(Qt.AlignmentFlag.AlignCenter),
                    self._text.upper(),
                )
            return
        radius = min(rect.height() / 2.0, 48.0)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        gradient.setColorAt(0.0, QColor(theme.CARD_TOP))
        gradient.setColorAt(1.0, QColor(theme.CARD_BOTTOM))
        painter.fillPath(path, gradient)
        if self._text:
            inner = QRectF(rect).adjusted(
                rect.width() * 0.06,
                rect.height() * 0.05,
                -rect.width() * 0.06,
                -rect.height() * 0.05,
            ).toRect()
            text = self._text.upper()
            start = max(16, int(rect.height() * 0.62))
            _draw_fitted_text(
                painter, inner, text, start, theme.CARD_TEXT, minimum=14
            )


class QuestionWidget(QWidget):
    """The question page of the player display."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("questionStage")
        self._last_correct: bool | None = None
        self._shown_question = None
        self._answer_shown = False
        self._scale = 1.0
        self._boost_active = False
        self._boost_badge_ready = False
        self._boost_badge_width = 0
        self._category_text = ""
        self._fit_cache_key = None

        root = QVBoxLayout(self)
        if theme.is_fusion():
            root.setContentsMargins(48, 24, 48, 6)
        else:
            root.setContentsMargins(30, 18, 30, 10)
        root.setSpacing(0)

        # ---- category / value / boost header above the line -------------
        # Same top offset + row height + gap as the board's category line so
        # the line stays put when moving between board and question views.
        header_widget = QWidget(self)
        self._header_widget = header_widget
        header_widget.setFixedHeight(92)
        header_lay = QVBoxLayout(header_widget)
        header_lay.setContentsMargins(0, 0, 0, 0)
        header_lay.setSpacing(0)
        self.category_label = QLabel("")
        self.category_label.setObjectName("questionCategory")
        self.category_label.setTextFormat(Qt.TextFormat.PlainText)
        self.category_label.setFont(theme.display_font(24))
        self.category_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.category_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.value_label = QLabel("")
        self.value_label.setObjectName("questionValue")
        self.value_label.setTextFormat(Qt.TextFormat.PlainText)
        self.value_label.setFont(theme.display_font(24))
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.boost_badge = QLabel("BOOST")
        self.boost_badge.setObjectName("boostBadge")
        self.boost_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.boost_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        if not theme.is_fusion():
            self.boost_badge.hide()
        header_lay.addStretch(1)
        if theme.is_fusion():
            self._meta_row = None
            self.stage_pill = StagePill(theme.CORAL)
            pill_lay = QHBoxLayout(self.stage_pill)
            pill_lay.setContentsMargins(22, 12, 22, 12)
            pill_lay.setSpacing(16)
            pill_lay.addWidget(self.category_label, 1, Qt.AlignmentFlag.AlignVCenter)
            pill_lay.addWidget(self.boost_badge, 0, Qt.AlignmentFlag.AlignVCenter)
            pill_lay.addWidget(self.value_label, 0, Qt.AlignmentFlag.AlignVCenter)
            header_lay.addWidget(self.stage_pill)
        else:
            self.stage_pill = None
            meta_row = QHBoxLayout()
            meta_row.setSpacing(14)
            meta_row.addWidget(self.category_label, 1, Qt.AlignmentFlag.AlignVCenter)
            meta_row.addWidget(self.boost_badge, 0, Qt.AlignmentFlag.AlignVCenter)
            meta_row.addWidget(self.value_label, 0, Qt.AlignmentFlag.AlignVCenter)
            self._meta_row = meta_row
            header_lay.addLayout(meta_row)
        header_lay.addStretch(1)
        root.addWidget(header_widget)

        self._gap_before_line = QSpacerItem(
            0, 8, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        root.addItem(self._gap_before_line)
        divider = QFrame()
        self._divider = divider
        divider.setFixedHeight(0 if theme.is_fusion() else 2)
        divider.setStyleSheet(
            "background: transparent; border: none;"
            if theme.is_fusion()
            else "background: rgba(247, 199, 126, 150); border: none;"
        )
        root.addWidget(divider)
        self._gap_after_line = QSpacerItem(
            0, 8, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        root.addItem(self._gap_after_line)

        # Hidden data labels keep the small widget API used by tests/tools;
        # the card paints the big text itself.
        self.question_label = QLabel("")
        self.question_label.setTextFormat(Qt.TextFormat.PlainText)
        self.question_label.hide()
        self.answer_label = QLabel("")
        self.answer_label.setTextFormat(Qt.TextFormat.PlainText)
        self.answer_label.hide()

        self.card = FlipCard(self)
        root.addWidget(self.card, 1)

        # ---- media surface (single shared widget, owned by the game) -----
        # Media fills the big card; it is positioned over the card instead of
        # sitting in a separate layout row.
        media = getattr(game, "media", None)
        self.media = media if isinstance(media, QWidget) else None
        if self.media is not None:
            self.media.setParent(self)
            self.media.setMinimumHeight(0)
            self.media.setAttribute(
                Qt.WidgetAttribute.WA_TranslucentBackground, True
            )
            self.media.hide()

        # Correct/Wrong floats over the card's top-right corner so the card
        # can use the full height between the header and the scoreboard.
        self.status_label = QLabel("", self)
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.status_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )

        # ---- scale-up overlay + fade-in of the real card -----------------
        self.overlay = ScaleOverlay(self)
        self.overlay.finished.connect(self._on_scale_finished)
        self.overlay.resized.connect(self._sync_media_geometry)
        self._card_opacity = QGraphicsOpacityEffect(self.card)
        self._card_opacity.setOpacity(1.0)
        self.card.setGraphicsEffect(self._card_opacity)

        # ---- game signals ------------------------------------------------
        game.question_selected.connect(self._on_question_selected)
        game.question_closed.connect(self._on_question_closed)
        game.question_visibility_changed.connect(self.refresh)
        game.read_confirmed_changed.connect(self.refresh)
        game.pending_buzz_changed.connect(self.refresh)
        game.buzz_winner.connect(lambda *_: self.refresh())
        game.answer_resolved.connect(self._on_answer_resolved)
        game.answer_revealed_changed.connect(self.refresh)
        game.boost_assigned.connect(lambda *_: self.refresh())
        game.boost_wagered.connect(lambda *_: self.refresh())
        game.boost_cancelled.connect(lambda *_: self.refresh())
        game.buzz_released.connect(lambda *_: self.refresh())
        game.teams_changed.connect(lambda *_: self.refresh())
        game.phase_changed.connect(lambda *_: self.refresh())
        game.session_changed.connect(lambda *_: self.refresh())
        if hasattr(game, "display_language_changed"):
            game.display_language_changed.connect(
                lambda *_: self.refresh()
            )

        self.refresh()

    # ------------------------------------------------------------------
    # slots
    # ------------------------------------------------------------------

    def _place_status_badge(self):
        if not hasattr(self, "status_label") or not hasattr(self, "card"):
            return
        if self.card.width() <= 10 or self.card.height() <= 10:
            return
        self.status_label.adjustSize()
        card = self.card.geometry()
        edge = 14 if theme.is_fusion() else 4
        margin = max(10, int(round(12 * self._scale)))
        width = self.status_label.width()
        height = self.status_label.height()
        x = card.right() - edge - margin - width + 1
        y = card.top() + edge + margin
        self.status_label.setGeometry(x, y, width, height)
        self.status_label.raise_()

    def _fusion_boost_badge_style(self, active: bool, scale: float) -> str:
        px = int(round(16 * scale))
        pad_v = int(round(4 * scale))
        pad_h = int(round(10 * scale))
        if active:
            colors = (
                f"background: {theme.YELLOW}; color: {theme.INK};"
                f" border: 3px solid {theme.INK};"
            )
        else:
            colors = (
                "background: transparent; color: transparent;"
                " border: 3px solid transparent;"
            )
        return (
            f"{colors} padding: {pad_v}px {pad_h}px;"
            f" font-size: {px}px; font-weight: 700;"
        )

    def _sync_boost_badge(self, active: bool, *, force: bool = False) -> None:
        active = bool(active)
        if not force and self._boost_badge_ready and active == self._boost_active:
            return
        self._boost_active = active
        self._boost_badge_ready = True
        if theme.is_fusion():
            # Reserve the badge width inside the header so cancelling a boost
            # cannot move the category or value readouts.
            font_px = max(1, int(round(16 * self._scale)))
            pad_h = max(1, int(round(10 * self._scale)))
            border = 3
            metrics = QFontMetrics(theme.display_font(font_px))
            width = (
                metrics.horizontalAdvance("BOOST")
                + 2 * pad_h
                + 2 * border
                + 2
            )
            self._boost_badge_width = max(1, width)
            self.boost_badge.setFixedWidth(self._boost_badge_width)
            self.boost_badge.setStyleSheet(
                self._fusion_boost_badge_style(active, self._scale)
            )
            self.boost_badge.setText("BOOST" if active else "")
            self.boost_badge.show()
            return
        self._boost_badge_width = 0
        if active:
            self.boost_badge.setText("BOOST")
            self.boost_badge.show()
        else:
            self.boost_badge.setText("")
            self.boost_badge.hide()

    def set_scale(self, scale: float):
        self._scale = scale
        root = self.layout()
        root.setContentsMargins(
            int(round(30 * scale)),
            int(round(18 * scale)),
            int(round(30 * scale)),
            int(round(10 * scale)),
        )
        self._header_widget.setFixedHeight(int(round(92 * scale)))
        gap = int(round(8 * scale))
        self._gap_before_line.changeSize(
            0, gap, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        self._gap_after_line.changeSize(
            0, gap, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        meta_px = int(round(24 * scale))
        if theme.is_fusion():
            root.setContentsMargins(
                int(round(48 * scale)), int(round(24 * scale)),
                int(round(48 * scale)), int(round(6 * scale)),
            )
            if self.stage_pill is not None:
                lay = self.stage_pill.layout()
                lay.setContentsMargins(
                    int(round(22 * scale)), int(round(12 * scale)),
                    int(round(22 * scale)), int(round(12 * scale)),
                )
                lay.setSpacing(int(round(16 * scale)))
            meta_px = int(round(33 * scale))
            self.category_label.setStyleSheet(
                f"background: transparent; color: #FFFFFF; border: none;"
                f" padding: 0; font-size: {meta_px}px; font-weight: 700;"
                f" letter-spacing: 2px;"
            )
            self.value_label.setStyleSheet(
                f"background: {theme.YELLOW}; color: {theme.INK}; border: 3px solid #FFFFFF;"
                f" padding: {int(round(3 * scale))}px {int(round(14 * scale))}px;"
                f" font-size: {int(round(30 * scale))}px; font-weight: 700;"
            )
            self.status_label.setStyleSheet(
                f"font-size: {int(round(28 * scale))}px; font-weight: 700;"
            )
        else:
            self.status_label.setStyleSheet(
                f"font-size: {int(round(28 * scale))}px; font-weight: 900;"
            )
            meta_qss = f"color: {theme.ACCENT}; font-size: {meta_px}px; font-weight: 900;"
            self.category_label.setStyleSheet(meta_qss)
            self.value_label.setStyleSheet(meta_qss)
            self.boost_badge.setStyleSheet(
                f"background: {theme.ACCENT}; color: #1a1427; "
                f"border-radius: {int(round(10 * scale))}px; "
                f"padding: {int(round(4 * scale))}px {int(round(12 * scale))}px; "
                f"font-size: {int(round(14 * scale))}px; font-weight: 800;"
            )
            self.status_label.setStyleSheet(
                f"font-size: {int(round(28 * scale))}px; font-weight: 900;"
            )
        self._sync_boost_badge(self._boost_active, force=True)
        root.invalidate()
        self._place_status_badge()
        QTimer.singleShot(0, self._fit_header_category)
        QTimer.singleShot(0, self._place_status_badge)

    def _on_question_selected(self, _question, _board):
        self._last_correct = None
        self._shown_question = None
        self._answer_shown = False
        self.refresh()

    def _on_question_closed(self):
        self._last_correct = None
        self._shown_question = None
        self._answer_shown = False
        self.refresh()

    def _on_answer_resolved(self, correct, _question):
        self._last_correct = bool(correct)
        self.refresh()

    def _on_scale_finished(self):
        self.overlay.hide()
        self._card_opacity.setOpacity(1.0)
        self._sync_media_visibility()

    def start_question_animation(self, global_rect: QRect):
        """Grow the selected board pill into the big question card."""
        g = self.game
        q = g.current_question
        if q is None or not self.isVisible() or global_rect.width() <= 0:
            return
        self.layout().activate()
        self._sync_media_geometry()
        if self.card.width() <= 10 or self.card.height() <= 10:
            return
        local_top_left = self.mapFromGlobal(global_rect.topLeft())
        start_rect = QRect(local_top_left, global_rect.size())
        self._card_opacity.setOpacity(0.0)
        self.overlay.start(start_rect, self.card.geometry(), str(q.value))
        self._sync_media_geometry()

    def resizeEvent(self, event):
        if self.overlay.isVisible():
            self._on_scale_finished()
        self._fit_header_category()
        QTimer.singleShot(0, self._sync_media_geometry)
        QTimer.singleShot(0, self._place_status_badge)
        super().resizeEvent(event)

    def _fit_header_category(self) -> None:
        if not hasattr(self, "category_label"):
            return
        text = self._category_text
        if theme.is_fusion() and self.stage_pill is not None:
            lay = self.stage_pill.layout()
            if lay is None:
                return
            available_width = self.stage_pill.width()
        else:
            lay = getattr(self, "_meta_row", None)
            expected_width = (
                self.width()
                - self.layout().contentsMargins().left()
                - self.layout().contentsMargins().right()
            )
            available_width = max(self._header_widget.width(), expected_width)
            if available_width <= 1:
                available_width = expected_width
        if lay is None or available_width <= 1:
            self.category_label.setText(text[:512])
            return
        margins = lay.contentsMargins()
        if theme.is_fusion() and self.stage_pill is not None:
            pill_lay = self.stage_pill.layout()
            spacing = pill_lay.spacing() if pill_lay is not None else 0
            badge_w = self._boost_badge_width if theme.is_fusion() else 0
            inner = (
                available_width
                - margins.left()
                - margins.right()
                - badge_w
                - self.value_label.sizeHint().width()
                - spacing * 2
            )
            available_width = max(0, inner)
        else:
            meta_row = lay
            spacing = meta_row.spacing()
            badge_w = (
                self.boost_badge.sizeHint().width()
                if not self.boost_badge.isHidden()
                else 0
            )
            available_width = max(
                0,
                available_width
                - margins.left()
                - margins.right()
                - badge_w
                - self.value_label.sizeHint().width()
                - spacing * 2,
            )
        measure_text = text[:512]
        cache_key = (
            measure_text,
            len(text),
            int(round(available_width)),
            self._scale,
            theme.is_fusion(),
        )
        if cache_key == self._fit_cache_key:
            return
        self._fit_cache_key = cache_key
        self.category_label.ensurePolished()
        metrics = QFontMetrics(self.category_label.font())
        # Match the stylesheet letter spacing so long names elide before
        # pushing the pinned value off the header.
        letter_spacing = 0
        if theme.is_fusion():
            letter_spacing = max(0, int(round(2 * self._scale)))
            width = metrics.horizontalAdvance(
                measure_text
            ) + letter_spacing * max(0, len(measure_text) - 1)
            if width > available_width and measure_text:
                lo, hi = 0, len(measure_text)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    trial = measure_text[:mid].rstrip() + "..."
                    trial_width = metrics.horizontalAdvance(
                        trial
                    ) + letter_spacing * max(0, len(trial) - 1)
                    if trial_width <= available_width:
                        lo = mid
                    else:
                        hi = mid - 1
                shown = (
                    (measure_text[:lo].rstrip() + "...") if lo else "..."
                )
            else:
                shown = measure_text
            if len(text) > len(measure_text):
                shown = shown.rstrip(".") + "..."
        else:
            shown = metrics.elidedText(
                measure_text, Qt.TextElideMode.ElideRight, int(available_width)
            )
            if len(text) > len(measure_text):
                shown = shown.rstrip(".\u2026") + "..."
        self.category_label.setText(shown)
        tooltip = text if len(text) <= 512 else text[:509] + "..."
        if shown != text:
            if "<" in tooltip or "&" in tooltip:
                tooltip = f"<span>{html.escape(tooltip)}</span>"
            self.category_label.setToolTip(tooltip)
        else:
            self.category_label.setToolTip("")

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._sync_media_geometry)
        QTimer.singleShot(0, self._place_status_badge)

    def _media_caption_available(self) -> bool:
        return self.media is not None and hasattr(
            self.media, "set_answer_caption"
        )

    def _sync_media_visibility(self):
        if self.media is None:
            return
        g = self.game
        q = g.current_question
        if q is None:
            self.media.setVisible(True)
            if self._media_caption_available():
                self.media.set_answer_caption("")
            self.media.setGeometry(QRect())
            return
        visible = bool(getattr(g, "question_visible", True))
        answer_caption = ""
        if q.type == "text":
            show = visible
        elif self._media_caption_available():
            # Media stays visible for the answer and gets a caption beneath
            # it, so the answer text and the visual media are shown together.
            show = visible
            if visible and g.answer_revealed:
                answer_caption = localized_text(
                    q,
                    "answer",
                    getattr(g, "display_language", "en"),
                )
        else:
            # Fallback for lightweight media doubles: the card flips to text.
            show = visible and (
                not g.answer_revealed or q.type == "audio_video_reveal"
            )
        self.media.setVisible(show)
        if self._media_caption_available():
            self.media.set_answer_caption(answer_caption)
        self._sync_media_geometry()

    def _sync_media_geometry(self):
        if self.media is None:
            return
        g = self.game
        q = g.current_question
        if q is None or q.type == "text" or not self.media.isVisible():
            if q is None or q.type == "text":
                self.media.setGeometry(QRect())
            return
        if self.overlay.isVisible():
            # Track the growing pill behind the opaque overlay so media is
            # already sized when the animation reveals the card.
            self.media.setGeometry(self.overlay.geometry())
            return
        if self.card.width() <= 10 or self.card.height() <= 10:
            return
        rect = self.card.geometry().adjusted(34, 30, -34, -30)
        if rect.width() > 60 and rect.height() > 60:
            self.media.setGeometry(rect)
            self.media.raise_()
            self._place_status_badge()

    def paintEvent(self, event):
        theme.paint_page_background(self)

    # ------------------------------------------------------------------
    # rendering
    # ------------------------------------------------------------------

    def _category_name(self, question) -> str:
        board = self.game.current_board
        if board is None or question is None:
            return ""
        for category in board.categories:
            if question in category.questions:
                return category.name
        return ""

    def refresh(self):
        g = self.game
        q = g.current_question
        if q is None:
            self._category_text = ""
            self._fit_cache_key = None
            self.category_label.setText("")
            self.category_label.setToolTip("")
            self.value_label.setText("")
            self.question_label.setText("")
            self.answer_label.setText("")
            self.status_label.setText("")
            self._sync_boost_badge(False)
            self.card.reset_front()
            self.card.set_front_color(None)
            self.card.set_front("")
            self.card.set_back("")
            self.overlay.hide()
            self._card_opacity.setOpacity(1.0)
            self._shown_question = None
            self._answer_shown = False
            self._set_result_property(None)
            self._sync_sticker()
            self._sync_media_visibility()
            return

        self.value_label.setText(str(q.value))
        self._category_text = self._category_name(q).upper()

        # boost badge: a simple pill only
        self._sync_boost_badge(bool(q.boost and not g._boost_cancelled))
        self._fit_header_category()

        # Boost questions stay hidden until the wager is in and the host
        # reveals the question; all other questions are visible immediately.
        visible = bool(getattr(g, "question_visible", True))
        pending_text_hidden = (
            q.type == "text"
            and not getattr(g, "read_confirmed", True)
            and getattr(g, "pending_buzz", None) is not None
        )
        visible = visible and not pending_text_hidden
        language = getattr(g, "display_language", "en")
        question_text = localized_text(q, "question", language)
        answer_text = localized_text(q, "answer", language)
        self._sync_media_visibility()
        self.question_label.setText(question_text if visible else "")
        self.answer_label.setText(answer_text if g.answer_revealed else "")
        boost_hidden = bool(
            q.boost and not g._boost_cancelled and not g.boost_question_revealed
        )
        # Media questions show their image/video/audio indicator in the tile;
        # only text questions put the question text on the card face.
        if boost_hidden:
            front_text = "BOOST"
        elif q.type != "text":
            front_text = ""
        else:
            front_text = question_text if visible else ""

        # Card faces + answer flip. Text questions flip to the answer face;
        # media questions keep media visible with a caption and tint the
        # card as the answer state without covering it with answer text.
        is_new = q is not self._shown_question
        if q.type != "text" and self._media_caption_available():
            if is_new:
                self._shown_question = q
                self._answer_shown = False
                self.card.reset_front()
                self.overlay.hide()
                self._card_opacity.setOpacity(1.0)
            self.card.set_front(front_text)
            self.card.set_back(answer_text)
            self.card.set_front_color(
                theme.MINT if g.answer_revealed else None
            )
            if g.answer_revealed:
                self._answer_shown = True
                self._on_scale_finished()
            else:
                self._answer_shown = False
        else:
            self.card.set_front_color(None)
            if is_new:
                self._shown_question = q
                self._answer_shown = False
                self.card.reset_front()
                self.overlay.hide()
                self._card_opacity.setOpacity(1.0)
                self.card.set_front(front_text)
                self.card.set_back(answer_text)
            elif not self._answer_shown:
                self.card.set_front(front_text)
                self.card.set_back(answer_text)

            if g.answer_revealed and not self._answer_shown:
                self._answer_shown = True
                self._on_scale_finished()
                self.card.set_back(answer_text)
                self.card.show_back(answer_text, animate=True)
            elif g.answer_revealed:
                self.card.set_front(front_text)
                if self.card._back != answer_text:
                    self.card.set_back(answer_text)
                    self.card.show_back(answer_text, animate=False)
            elif not g.answer_revealed:
                self._answer_shown = False

        # Simple result status only (the host panel has the detailed state).
        status = ""
        result = None
        if g.last_judgment is True and g.answered:
            status = "Correct"
            result = "correct"
        elif g.last_judgment is False:
            status = "Wrong"
            result = "wrong"
        self.status_label.setText(status)
        self._set_result_property(result)
        self._place_status_badge()
        self._sync_sticker()

    def _sync_sticker(self):
        if not theme.is_fusion():
            return
        g = self.game
        q = g.current_question
        if q is None or getattr(q, "type", "text") != "text":
            # Stage stickers belong to text questions; never over media.
            self.card.set_sticker(None)
            return
        if not bool(getattr(g, "question_visible", True)):
            self.card.set_sticker(None)
            return
        if (
            getattr(q, "boost", False)
            and not getattr(g, "_boost_cancelled", False)
            and not getattr(g, "boost_question_revealed", False)
        ):
            # BOOST face hides the question; do not stamp a stage sticker on it.
            self.card.set_sticker(None)
            return
        if g.answer_revealed:
            self.card.set_sticker("ANSWER!", theme.YELLOW)
        elif (
            getattr(g, "buzz_team_id", None) is not None
            or getattr(g, "pending_buzz", None) is not None
        ):
            boost_floor = bool(
                getattr(q, "boost", False)
                and not getattr(g, "_boost_cancelled", False)
            )
            self.card.set_sticker(
                "BOOSTED!" if boost_floor else "BUZZED IN!", theme.CORAL
            )
        else:
            self.card.set_sticker("QUESTION!", theme.CORAL)

    def _set_result_property(self, value):
        current = self.status_label.property("result")
        if current == value:
            return
        self.status_label.setProperty("result", value)
        theme.repolish(self.status_label)
