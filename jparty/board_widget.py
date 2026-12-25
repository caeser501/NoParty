"""The 5x5 game board (5 categories x 5 clues).

The board renders a :class:`jparty.session.Board`; clue values come from the
loaded question objects (``question.value``). On the host display the cards
are clickable — picking a clue is a plain moderator action that calls
:meth:`jparty.game.Game.select_clue` (there is no player-in-control logic).
Boost clues are marked with a star on the host board only.
"""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPalette, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from jparty import theme
from jparty.audio import play_wave
from jparty.game import Phase
from jparty.icons import get_icon
from jparty.session import BOARD_CATEGORIES, BOARD_QUESTIONS
from jparty.style import MyLabel
from jparty.transitions import pop_in


class CardLabel(QWidget):
    """A board card with an auto-sizing centered label."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._overlay = None
        self.label = MyLabel(text, self.startFontSize, parent=self)
        self.label.setAutosizeMargins(0.08, 0.06)
        self.label.setGraphicsEffect(None)
        font = theme.display_font(18)
        self.label.setFont(font)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def startFontSize(self):
        return max(12, int(self.height() * 0.58))

    def setText(self, text):
        if self.label.text() == text:
            return
        self.label.setText(text)

    @property
    def text(self):
        return self.label.text()

    def resizeEvent(self, event):
        self.label.setGeometry(self.rect())
        if self._overlay is not None:
            self._overlay.setGeometry(self.rect())

    def set_overlay(self, widget):
        self._overlay = widget
        if widget is not None:
            self.label.hide()
            widget.setParent(self)
            widget.setGeometry(self.rect())
            widget.show()
            widget.raise_()

    def clear_overlay(self):
        widget = self._overlay
        self._overlay = None
        if widget is not None:
            widget.hide()
            widget.setParent(None)
        self.label.show()


class CategoryCard(CardLabel):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        pal = self.label.palette()
        pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.ACCENT))
        self.label.setPalette(pal)
        self.label.setAutosizeMargins(0.04, 0.05)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

    def startFontSize(self):
        return max(14, int(self.height() * 0.52))


class QuestionCard(CardLabel):
    """One question pill. Emits ``clicked(question)`` on the host."""

    clicked = pyqtSignal(object)

    def __init__(self, host=False, game=None, parent=None):
        self._question = None
        self.host = host
        self.game = game
        self._hover = False
        super().__init__("", parent)
        pal = self.label.palette()
        pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.TILE_TEXT))
        self.label.setPalette(pal)
        self.setMouseTracking(True)

    @property
    def question(self):
        return self._question

    def set_question(self, question):
        self._question = question
        self._update_text()
        self.update()

    def is_active(self):
        return (
            self._question is not None
            and not getattr(self._question, "_played", False)
        )

    def is_selected(self) -> bool:
        return bool(
            self.host
            and self._question is not None
            and self.game is not None
            and getattr(self.game, "current_question", None) is self._question
        )

    def _value_text(self):
        if not self.is_active() and not self.is_selected():
            return ""
        return f"{self._question.value}"

    def _update_text(self):
        self.label.setText(self._value_text())
        font = self.label.font()
        want_underline = bool(
            self.host
            and self._question is not None
            and self._question.boost
            and (self.is_active() or self.is_selected())
        )
        if font.underline() != want_underline:
            font.setUnderline(want_underline)
            self.label.setFont(font)
            self.label.autoresize()

    def _update_palette(self):
        self.update()

    def paintEvent(self, event):
        if not self.is_active() and not self.is_selected():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if self.host:
            radius = min(22.0, rect.height() * 0.28)
        else:
            radius = rect.height() / 2
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        if self.host and (self._hover or self.is_selected()):
            gradient.setColorAt(0, QColor(theme.TILE_HOVER_TOP))
            gradient.setColorAt(1, QColor(theme.TILE_HOVER_BOTTOM))
        else:
            gradient.setColorAt(0, QColor(theme.TILE_TOP))
            gradient.setColorAt(1, QColor(theme.TILE_BOTTOM))
        painter.fillPath(path, gradient)
        pen = QPen(QColor(255, 255, 255, 45))
        pen.setWidthF(1.2)
        painter.setPen(pen)
        painter.drawPath(path)

    def mousePressEvent(self, event):
        if (
            self.host
            and self.is_active()
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.clicked.emit(self._question)
        super().mousePressEvent(event)

    def enterEvent(self, event):
        if self.host and self.is_active():
            self._hover = True
            self._update_palette()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._update_palette()
        super().leaveEvent(event)


class ClueTileControls(QFrame):
    """Media controls shown inside the clicked clue tile (media types only).

    Shared clue controls (Correct/Wrong, Show answer, Close, boost controls)
    live in the moderator panel under the question text; only transport
    controls that are specific to media clues belong on the tile itself.
    """

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("clueTileControls")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(4, 4, 4, 4)
        self.row.setSpacing(6)

        def make(icon_name, tooltip, slot):
            btn = QPushButton(self)
            btn.setObjectName("clueTileButton")
            btn.setIcon(get_icon(icon_name))
            btn.setIconSize(QSize(16, 16))
            btn.setFixedSize(38, 34)
            btn.setToolTip(tooltip)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(slot)
            return btn

        self.pause_btn = make("pause", "Pause", self._toggle_pause)
        self.replay_btn = make("replay", "Replay", game.restart_media)
        self.spotify_btn = make("spotify", "Open in Spotify app", game.open_spotify)
        self.row.addStretch(1)
        self.row.addWidget(self.pause_btn)
        self.row.addWidget(self.replay_btn)
        self.row.addWidget(self.spotify_btn)
        self.row.addStretch(1)
        self.hide()

    def _toggle_pause(self):
        if self.game.media.paused:
            self.game.resume_media()
        else:
            self.game.pause_media()

    def sync(self):
        g = self.game
        q = g.current_question
        if q is None:
            self.hide()
            return
        boost_hidden = bool(
            q.boost and not g._boost_cancelled and not g.boost_question_revealed
        )
        # Text clues and a hidden boost question have no tile controls.
        media_controls = q.type != "text" and not boost_hidden
        show_pause = media_controls
        show_replay = media_controls and q.type != "spotify"
        show_spotify = q.type == "spotify" and not boost_hidden
        self.pause_btn.setVisible(show_pause)
        paused = g.media.paused
        self.pause_btn.setIcon(get_icon("play" if paused else "pause"))
        self.pause_btn.setToolTip("Resume" if paused else "Pause")
        self.replay_btn.setVisible(show_replay)
        self.spotify_btn.setVisible(show_spotify)
        # Derive frame visibility from the computed flags: isVisible() is
        # False whenever an ancestor is hidden (e.g. hidden boost), which
        # would prevent the frame from reappearing on an in-place reveal.
        self.setVisible(show_pause or show_replay or show_spotify)


class BoardWidget(QWidget):
    """The 5x5 board. ``load_board`` renders a session board, ``refresh``
    re-reads the played state of each clue, ``clear`` blanks everything."""

    def __init__(self, game, host=False, parent=None):
        super().__init__(parent)
        self.game = game
        self.host = host
        self._board = None
        self._scale = 1.0
        self._reveal_groups = []
        self._reveal_pending = False

        self.grid_layout = QGridLayout(self)
        if host:
            self.grid_layout.setContentsMargins(4, 8, 4, 8)
            self.grid_layout.setSpacing(12)
            self.grid_layout.setVerticalSpacing(24)
        else:
            self.grid_layout.setContentsMargins(28, 18, 28, 24)
            self.grid_layout.setSpacing(14)
            self.grid_layout.setVerticalSpacing(18)

        cat_row = 0
        cat_height = 76 if self.host else 92
        self.category_cards: list[CategoryCard] = []
        for col in range(BOARD_CATEGORIES):
            card = CategoryCard("")
            card.setFixedHeight(cat_height)
            self.category_cards.append(card)
            self.grid_layout.addWidget(card, cat_row, col)
            self.grid_layout.setColumnStretch(col, 1)

        question_row = cat_row + 1
        self.question_cards: list[list[QuestionCard]] = []
        for col in range(BOARD_CATEGORIES):
            column = []
            for row in range(BOARD_QUESTIONS):
                card = QuestionCard(host=self.host, game=game)
                card.clicked.connect(self._on_card_clicked)
                column.append(card)
                self.grid_layout.addWidget(card, question_row + row, col)
            self.question_cards.append(column)

        for row in range(cat_row, question_row + BOARD_QUESTIONS):
            self.grid_layout.setRowStretch(row, 0 if row <= cat_row else 1)

        self._controls = None
        self._control_card = None
        self._overlay_attached = False
        game.board_changed.connect(lambda *_: self.refresh())
        if self.host:
            self._controls = ClueTileControls(game, self)
            for sig in (
                game.question_selected,
                game.question_closed,
                game.answer_resolved,
                game.answer_revealed_changed,
                game.question_visibility_changed,
                game.boost_assigned,
                game.boost_wagered,
                game.boost_cancelled,
                game.buzz_winner,
                game.buzz_released,
                game.media_state_changed,
                game.scores_changed,
                game.teams_changed,
                game.phase_changed,
            ):
                sig.connect(lambda *_: self._sync_controls())

    # ---- interaction -----------------------------------------------------

    def set_scale(self, scale: float):
        """Scale display-only spacing/header sizing for larger screens."""
        if self.host:
            return
        self._scale = scale
        m = int(round(28 * scale))
        top = int(round(18 * scale))
        bottom = int(round(24 * scale))
        self.grid_layout.setContentsMargins(m, top, m, bottom)
        self.grid_layout.setSpacing(int(round(14 * scale)))
        self.grid_layout.setVerticalSpacing(int(round(18 * scale)))
        for card in self.category_cards:
            card.setFixedHeight(int(round(92 * scale)))
        self.update()

    def card_for_question(self, question):
        """Return the QuestionCard displaying ``question`` (or None)."""
        for column in self.question_cards:
            for candidate in column:
                if candidate.question is question:
                    return candidate
        return None

    def paintEvent(self, event):
        theme.paint_page_background(self)
        if self._board is None or not self.category_cards:
            return
        geom = self.category_cards[0].geometry()
        if geom.width() <= 0:
            return
        y = geom.bottom() + self.grid_layout.verticalSpacing() / 2
        left = self.category_cards[0].geometry().left() + 4
        right = self.category_cards[-1].geometry().right() - 4
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(theme.ACCENT))
        pen.setWidthF(1.8)
        painter.setPen(pen)
        painter.drawLine(int(left), int(y), int(right), int(y))
        if (
            not self.host
            and self._board is not None
            and getattr(self.game, "board_pending_advance", False)
        ):
            painter.setFont(theme.display_font(int(round(54 * self._scale))))
            painter.setPen(QColor(theme.ACCENT))
            area = self.rect().adjusted(
                int(40 * self._scale),
                int(y + 100 * self._scale),
                -int(40 * self._scale),
                -int(30 * self._scale),
            )
            painter.drawText(
                area,
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                "BOARD COMPLETE",
            )

    def _sync_controls(self):
        if not self.host or self._controls is None:
            return
        q = self.game.current_question
        card = self.card_for_question(q) if q is not None else None
        if card is not self._control_card:
            if self._control_card is not None:
                self._control_card.clear_overlay()
            self._control_card = card
            self._overlay_attached = False
        if card is None:
            self._controls.hide()
            return
        self._controls.sync()
        if self._controls.isVisible():
            if not self._overlay_attached:
                card.set_overlay(self._controls)
                self._overlay_attached = True
        elif self._overlay_attached:
            card.clear_overlay()
            self._overlay_attached = False

    def _on_card_clicked(self, question):
        if not self.host or question is None:
            return
        if self.game.phase is not Phase.PLAYING:
            return
        if getattr(question, "_played", False):
            return
        self.game.select_clue(question)

    # ---- rendering -------------------------------------------------------

    # ---- board reveal transition -----------------------------------------

    def _stop_reveal(self) -> None:
        self._reveal_pending = False
        for group in self._reveal_groups:
            try:
                group.stop()
                group.deleteLater()
            except RuntimeError:
                pass
        self._reveal_groups.clear()
        for card in self.category_cards:
            try:
                if card.graphicsEffect() is not None:
                    card.setGraphicsEffect(None)
            except RuntimeError:
                pass
        for column in self.question_cards:
            for card in column:
                try:
                    if card.graphicsEffect() is not None:
                        card.setGraphicsEffect(None)
                except RuntimeError:
                    pass

    def _schedule_reveal(self) -> None:
        self._reveal_pending = True
        QTimer.singleShot(0, self._maybe_start_reveal)

    def _maybe_start_reveal(self) -> None:
        if not self._reveal_pending or not self.isVisible():
            return
        self._reveal_pending = False
        self._start_reveal()

    def _tile_reveal_delay(self, col: int, row: int) -> int:
        """Diagonal-wave delay from the top-left tile to the bottom-right."""
        return 170 + (col + row) * 46

    def _start_reveal(self) -> None:
        if self._board is None:
            return
        self._stop_reveal()
        self.grid_layout.activate()
        # Headers appear first; tiles then pop in along a diagonal wave from
        # the top-left tile to the bottom-right tile.
        for col, card in enumerate(self.category_cards):
            self._reveal_groups.append(
                pop_in(card, delay_ms=col * 32, duration_ms=220, start_scale=0.78)
            )
        for col in range(BOARD_CATEGORIES):
            for row in range(BOARD_QUESTIONS):
                card = self.question_cards[col][row]
                self._reveal_groups.append(
                    pop_in(
                        card,
                        delay_ms=self._tile_reveal_delay(col, row),
                        duration_ms=300,
                        start_scale=0.62,
                    )
                )

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._maybe_start_reveal)

    def load_board(self, board):
        self._board = board
        if self.host and self._controls is not None:
            if self._control_card is not None:
                self._control_card.clear_overlay()
                self._control_card = None
            self._overlay_attached = False
            self._controls.hide()
        if board is None:
            self.clear()
            return
        for col in range(BOARD_CATEGORIES):
            category = board.categories[col]
            self.category_cards[col].setText(category.name)
            for row in range(BOARD_QUESTIONS):
                q = (
                    category.questions[row]
                    if row < len(category.questions)
                    else None
                )
                self.question_cards[col][row].set_question(q)
        self._sync_controls()
        self._schedule_reveal()

    def refresh(self):
        """Re-read every clue's played state (e.g. after a clue is closed)."""
        if self._board is None:
            return
        for col in range(BOARD_CATEGORIES):
            category = self._board.categories[col]
            for row in range(BOARD_QUESTIONS):
                q = (
                    category.questions[row]
                    if row < len(category.questions)
                    else None
                )
                self.question_cards[col][row].set_question(q)
        self._sync_controls()

    def clear(self):
        self._board = None
        self._stop_reveal()
        for card in self.category_cards:
            card.setText("")
        for col in range(BOARD_CATEGORIES):
            for row in range(BOARD_QUESTIONS):
                self.question_cards[col][row].set_question(None)
        if self.host and self._controls is not None:
            if self._control_card is not None:
                self._control_card.clear_overlay()
                self._control_card = None
            self._overlay_attached = False
            self._controls.hide()
