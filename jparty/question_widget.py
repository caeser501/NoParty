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
    QVBoxLayout,
    QWidget,
)

from jparty import theme


def _fit_font_size(text: str, rect: QRect, start: int, minimum: int = 14) -> int:
    """Largest display font size (<= ``start``) that wraps inside ``rect``."""
    display = text.upper()
    flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter
    size = max(minimum, int(start))
    while size > minimum:
        font = theme.display_font(size)
        metrics = QFontMetrics(font)
        bounds = metrics.boundingRect(rect, int(flags), display)
        if bounds.width() <= rect.width() and bounds.height() <= rect.height():
            return size
        size -= 3
    return minimum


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
            display = text.upper()
            inner = card.adjusted(
                card.width() * 0.075,
                card.height() * 0.08,
                -card.width() * 0.075,
                -card.height() * 0.08,
            ).toRect()
            start = max(18, min(170, int(card.height() * 0.26)))
            size = _fit_font_size(display, inner, start)
            painter.setFont(theme.display_font(size))
            painter.setPen(QColor(theme.CARD_TEXT))
            painter.drawText(
                inner,
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                display,
            )


class ScaleOverlay(QWidget):
    """Animated pill that grows from a board tile into the question card."""

    finished = pyqtSignal()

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
            size = _fit_font_size(text, inner, start, minimum=14)
            painter.setFont(theme.display_font(size))
            painter.setPen(QColor(theme.CARD_TEXT))
            painter.drawText(
                inner,
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                text,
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

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 16, 30, 20)
        root.setSpacing(10)

        # ---- top title + divider (reference-inspired) --------------------
        self.session_label = QLabel("")
        self.session_label.setFont(theme.display_font(24))
        self.session_label.setStyleSheet(f"color: {theme.ACCENT};")
        self.session_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.session_label)

        divider = QFrame()
        divider.setFixedHeight(2)
        divider.setStyleSheet(
            f"background: rgba(247, 199, 126, 150); border: none;"
        )
        root.addWidget(divider)

        # ---- compact category / value / boost meta row -------------------
        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        meta_row.addStretch(1)
        self.category_label = QLabel("")
        self.category_label.setObjectName("questionCategory")
        self.category_label.setFont(theme.display_font(22))
        meta_row.addWidget(self.category_label)
        self.value_label = QLabel("")
        self.value_label.setObjectName("questionValue")
        self.value_label.setFont(theme.display_font(26))
        meta_row.addWidget(self.value_label)
        self.boost_badge = QLabel("BOOST")
        self.boost_badge.setObjectName("boostBadge")
        self.boost_badge.hide()
        meta_row.addWidget(self.boost_badge)
        meta_row.addStretch(1)
        root.addLayout(meta_row)

        # Hidden data labels keep the small widget API used by tests/tools;
        # the card paints the big text itself.
        self.question_label = QLabel("")
        self.question_label.hide()
        self.answer_label = QLabel("")
        self.answer_label.hide()

        self.card = FlipCard(self)
        root.addWidget(self.card, 6)

        # ---- media surface (single shared widget, owned by the game) -----
        media = getattr(game, "media", None)
        self.media = media if isinstance(media, QWidget) else None
        if self.media is not None:
            root.addWidget(self.media, 4)
            self.media.setMinimumHeight(0)

        self.status_label = QLabel("")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.hide()
        root.addWidget(self.status_label)

        # ---- scale-up overlay + fade-in of the real card -----------------
        self.overlay = ScaleOverlay(self)
        self.overlay.finished.connect(self._on_scale_finished)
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

    def start_question_animation(self, global_rect: QRect):
        """Grow the selected board pill into the big question card."""
        g = self.game
        q = g.current_question
        if q is None or not self.isVisible() or global_rect.width() <= 0:
            return
        self.layout().activate()
        if self.card.width() <= 10 or self.card.height() <= 10:
            return
        local_top_left = self.mapFromGlobal(global_rect.topLeft())
        start_rect = QRect(local_top_left, global_rect.size())
        self._card_opacity.setOpacity(0.0)
        self.overlay.start(start_rect, self.card.geometry(), str(q.value))

    def resizeEvent(self, event):
        if self.overlay.isVisible():
            self._on_scale_finished()
        super().resizeEvent(event)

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
        session = getattr(g, "session", None)
        self.session_label.setText(
            getattr(session, "name", "").upper() if session is not None else ""
        )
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
            if self.media is not None:
                self.media.setVisible(True)
                self.media.setMaximumHeight(16777215)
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
        if self.media is not None:
            self.media.setVisible(visible)
            if q.type == "text":
                # keep the widget visible for state checks but take no space
                self.media.setMaximumHeight(0)
            else:
                self.media.setMaximumHeight(16777215)
        self.question_label.setText(q.question if visible else "")
        self.answer_label.setText(q.answer if g.answer_revealed else "")

        # Card faces + answer flip.
        is_new = q is not self._shown_question
        if is_new:
            self._shown_question = q
            self._answer_shown = False
            self.card.reset_front()
            self.overlay.hide()
            self._card_opacity.setOpacity(1.0)
            self.card.set_front(q.question if visible else "")
            self.card.set_back(q.answer)
        elif not self._answer_shown:
            self.card.set_front(q.question if visible else "")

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
