"""Player-facing question stage.

Shows the question inside a large cream card on the deep-purple page: the
card scales up from the selected board pill, displays the question text (and
shared media below it), then flips to show only the answer when the host
reveals it. Normal questions are visible immediately; boost questions stay
hidden (with their media) until the wager is accepted and the host reveals
the question. Any buzz pauses media/effects immediately.
"""

from __future__ import annotations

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


class FlipCard(QWidget):
    """Big cream card that can flip from the question face to the answer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._front = ""
        self._back = ""
        self._show_back = False
        self._flip = 0.0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(160)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._anim = QPropertyAnimation(self, b"flip", self)
        self._anim.setDuration(360)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

    def get_flip(self) -> float:
        return self._flip

    def set_flip(self, value: float):
        self._flip = float(value)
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
        else:
            self._anim.stop()
            self._flip = 1.0
            self.update()

    def paintEvent(self, event):
        width = max(1, self.width())
        height = max(1, self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # Horizontal flip around the vertical centre line.
        scale_x = abs(math.cos(math.pi * self._flip)) if self._show_back else 1.0
        scale_x = max(0.02, scale_x)
        painter.translate(width / 2, height / 2)
        painter.scale(scale_x, 1.0)
        painter.translate(-width / 2, -height / 2)

        card = QRectF(self.rect()).adjusted(4, 4, -4, -4)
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

        showing_back = self._show_back and self._flip >= 0.5
        text = self._back if showing_back else self._front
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
        self._anim.setDuration(340)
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

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 18, 30, 20)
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
        meta_row = QHBoxLayout()
        meta_row.setSpacing(14)
        meta_row.addStretch(1)
        self.category_label = QLabel("")
        self.category_label.setObjectName("questionCategory")
        self.category_label.setFont(theme.display_font(24))
        self.category_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        meta_row.addWidget(self.category_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.value_label = QLabel("")
        self.value_label.setObjectName("questionValue")
        self.value_label.setFont(theme.display_font(24))
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        meta_row.addWidget(self.value_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.boost_badge = QLabel("BOOST")
        self.boost_badge.setObjectName("boostBadge")
        self.boost_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.boost_badge.hide()
        meta_row.addWidget(self.boost_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        meta_row.addStretch(1)
        header_lay.addStretch(1)
        header_lay.addLayout(meta_row)
        header_lay.addStretch(1)
        root.addWidget(header_widget)

        self._gap_before_line = QSpacerItem(
            0, 8, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        root.addItem(self._gap_before_line)
        divider = QFrame()
        divider.setFixedHeight(2)
        divider.setStyleSheet(
            f"background: rgba(247, 199, 126, 150); border: none;"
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

        self.status_label = QLabel("")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.hide()
        root.addSpacing(6)
        root.addWidget(self.status_label)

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

        self.refresh()

    # ------------------------------------------------------------------
    # slots
    # ------------------------------------------------------------------

    def set_scale(self, scale: float):
        self._scale = scale
        root = self.layout()
        root.setContentsMargins(
            int(round(30 * scale)),
            int(round(18 * scale)),
            int(round(30 * scale)),
            int(round(20 * scale)),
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
        root.invalidate()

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
        QTimer.singleShot(0, self._sync_media_geometry)
        super().resizeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._sync_media_geometry)

    def _sync_media_visibility(self):
        if self.media is None:
            return
        g = self.game
        q = g.current_question
        if q is None:
            self.media.setVisible(True)
            self.media.setGeometry(QRect())
            return
        visible = bool(getattr(g, "question_visible", True))
        if q.type == "text":
            show = visible
        else:
            # Media fills the tile for the question; on answer reveal the
            # card flips to the answer text, except audio_video_reveal whose
            # answer is the newly revealed video.
            show = visible and (
                not g.answer_revealed or q.type == "audio_video_reveal"
            )
        self.media.setVisible(show)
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
            self.category_label.setText("")
            self.value_label.setText("")
            self.question_label.setText("")
            self.answer_label.setText("")
            self.status_label.setText("")
            self.status_label.hide()
            self.boost_badge.hide()
            self.card.reset_front()
            self.card.set_front("")
            self.card.set_back("")
            self.overlay.hide()
            self._card_opacity.setOpacity(1.0)
            self._shown_question = None
            self._answer_shown = False
            self._set_result_property(None)
            self._sync_media_visibility()
            return

        self.category_label.setText(self._category_name(q).upper())
        self.value_label.setText(str(q.value))

        # boost badge: a simple pill only
        if q.boost and not g._boost_cancelled:
            self.boost_badge.setText("BOOST")
            self.boost_badge.show()
        else:
            self.boost_badge.hide()

        # Boost questions stay hidden until the wager is in and the host
        # reveals the question; all other questions are visible immediately.
        visible = bool(getattr(g, "question_visible", True))
        self._sync_media_visibility()
        self.question_label.setText(q.question if visible else "")
        self.answer_label.setText(q.answer if g.answer_revealed else "")
        boost_hidden = bool(
            q.boost and not g._boost_cancelled and not g.boost_question_revealed
        )
        # Media questions show their image/video/audio indicator in the tile;
        # only text questions put the question text on the card face.
        if boost_hidden:
            if g.boost_team_id is None:
                front_text = "BOOST — waiting for wager"
            elif g.active_wager is None:
                front_text = f"{g.team_name(g.boost_team_id)} is wagering"
            else:
                front_text = (
                    f"{g.team_name(g.boost_team_id)} wagered {g.active_wager}"
                )
        elif q.type != "text":
            front_text = ""
        else:
            front_text = q.question if visible else ""

        # Card faces + answer flip.
        is_new = q is not self._shown_question
        if is_new:
            self._shown_question = q
            self._answer_shown = False
            self.card.reset_front()
            self.overlay.hide()
            self._card_opacity.setOpacity(1.0)
            self.card.set_front(front_text)
            self.card.set_back(q.answer)
        elif not self._answer_shown:
            self.card.set_front(front_text)

        if g.answer_revealed and not self._answer_shown:
            self._answer_shown = True
            self._on_scale_finished()
            self.card.set_back(q.answer)
            self.card.show_back(q.answer, animate=True)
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
        self.status_label.setVisible(bool(status))
        self._set_result_property(result)

    def _set_result_property(self, value):
        current = self.status_label.property("result")
        if current == value:
            return
        self.status_label.setProperty("result", value)
        theme.repolish(self.status_label)
