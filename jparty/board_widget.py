"""The 5x5 game board (5 categories x 5 clues).

The board renders a :class:`jparty.session.Board`; clue values come from the
loaded question objects (``question.value``). On the host display the cards
are clickable — picking a clue is a plain moderator action that calls
:meth:`jparty.game.Game.select_clue` (there is no player-in-control logic).
Boost clues are marked with a star on the host board only.
"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from jparty.audio import play_wave
from jparty.game import Phase
from jparty.icons import get_icon
from jparty.session import BOARD_CATEGORIES, BOARD_QUESTIONS
from jparty.style import CARDPAL, DARKBLUE, JBLUE, MyLabel


class CardLabel(QWidget):
    """A palette-filled tile with an auto-sizing centered label."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._overlay = None
        self.label = MyLabel(text, self.startFontSize, parent=self)
        self.label.setAutosizeMargins(0.08, 0.05)
        self.setPalette(CARDPAL)
        self.setAutoFillBackground(True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

    def startFontSize(self):
        return max(10, self.height() * 0.45)

    def setText(self, text):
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


class CategoryCard(CardLabel):
    pass


class QuestionCard(CardLabel):
    """One clue tile. Emits ``clicked(question)`` when clicked on the host."""

    clicked = pyqtSignal(object)

    def __init__(self, host=False, parent=None):
        self._question = None
        self.host = host
        self._hover = False
        super().__init__("", parent)
        self.setMouseTracking(True)

    @property
    def question(self):
        return self._question

    def set_question(self, question):
        self._question = question
        self._update_text()
        self._update_palette()

    def is_active(self):
        return (
            self._question is not None
            and not getattr(self._question, "_played", False)
        )

    def _value_text(self):
        if not self.is_active():
            return ""
        text = f"${self._question.value}"
        if self.host and self._question.boost:
            text += "  ★"
        return text

    def _update_text(self):
        self.label.setText(self._value_text())

    def _update_palette(self):
        pal = self.palette()
        color = DARKBLUE if (self.host and self._hover and self.is_active()) else JBLUE
        pal.setColor(QPalette.ColorRole.Window, color)
        self.setPalette(pal)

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
    """Question-specific buttons shown inside the clicked clue tile."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("clueTileControls")
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(2)

        def make(icon_name, tooltip, slot):
            btn = QPushButton(self)
            btn.setObjectName("clueTileButton")
            btn.setIcon(get_icon(icon_name))
            btn.setIconSize(QSize(16, 16))
            btn.setToolTip(tooltip)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            btn.clicked.connect(slot)
            return btn

        self.correct_btn = make("check", "Correct", lambda: game.resolve_answer(True))
        self.wrong_btn = make("cross", "Wrong", lambda: game.resolve_answer(False))
        self.reveal_question_btn = make(
            "eye", "Reveal question", game.reveal_boost_question
        )
        self.cancel_boost_btn = make("boost", "Cancel boost", game.cancel_boost)
        self.show_answer_btn = make("eye", "Show answer", game.reveal_answer)
        self.pause_btn = make("pause", "Pause", self._toggle_pause)
        self.replay_btn = make("replay", "Replay", game.restart_media)
        self.spotify_btn = make("spotify", "Open in Spotify app", game.open_spotify)
        self.close_btn = make("back", "Close clue", game.close_question)
        self._buttons = [
            self.correct_btn,
            self.wrong_btn,
            self.reveal_question_btn,
            self.cancel_boost_btn,
            self.pause_btn,
            self.replay_btn,
            self.spotify_btn,
            self.show_answer_btn,
            self.close_btn,
        ]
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
        can_judge = bool(
            g.buzz_team_id is not None
            and not g.answered
            and not boost_hidden
        )
        reveal_q = bool(
            q.boost
            and not g._boost_cancelled
            and not g.boost_question_revealed
            and g.active_wager is not None
            and g.buzz_team_id is not None
        )
        cancel_boost = bool(
            q.boost
            and not g._boost_cancelled
            and not g.answered
            and not g.answer_revealed
            and g.buzz_team_id is None
        )
        media_controls = q.type != "text" and not boost_hidden
        self.correct_btn.setVisible(can_judge)
        self.wrong_btn.setVisible(can_judge)
        self.reveal_question_btn.setVisible(reveal_q)
        self.cancel_boost_btn.setVisible(cancel_boost)
        self.pause_btn.setVisible(media_controls)
        paused = g.media.paused
        self.pause_btn.setIcon(get_icon("play" if paused else "pause"))
        self.pause_btn.setToolTip("Resume" if paused else "Pause")
        self.replay_btn.setVisible(media_controls and q.type != "spotify")
        self.spotify_btn.setVisible(q.type == "spotify" and not boost_hidden)
        self.show_answer_btn.setVisible(not g.answer_revealed and not boost_hidden)
        self.close_btn.setVisible(True)

        while self.grid.count():
            item = self.grid.takeAt(0)
            del item
        shown = [b for b in self._buttons if not b.isHidden()]
        for i, btn in enumerate(shown):
            self.grid.addWidget(btn, i // 2, i % 2)
        self.setVisible(bool(shown))


class BoardWidget(QWidget):
    """The 5x5 board. ``load_board`` renders a session board, ``refresh``
    re-reads the played state of each clue, ``clear`` blanks everything."""

    def __init__(self, game, host=False, parent=None):
        super().__init__(parent)
        self.game = game
        self.host = host
        self._board = None

        self.grid_layout = QGridLayout(self)
        self.grid_layout.setContentsMargins(8, 8, 8, 8)
        self.grid_layout.setSpacing(6)

        self.category_cards: list[CategoryCard] = []
        for col in range(BOARD_CATEGORIES):
            card = CategoryCard("")
            self.category_cards.append(card)
            self.grid_layout.addWidget(card, 0, col)
            self.grid_layout.setColumnStretch(col, 1)

        self.question_cards: list[list[QuestionCard]] = []
        for col in range(BOARD_CATEGORIES):
            column = []
            for row in range(BOARD_QUESTIONS):
                card = QuestionCard(host=self.host)
                card.clicked.connect(self._on_card_clicked)
                column.append(card)
                self.grid_layout.addWidget(card, row + 1, col)
            self.question_cards.append(column)

        for row in range(BOARD_QUESTIONS + 1):
            self.grid_layout.setRowStretch(row, 1)

        self._controls = None
        self._control_card = None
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

    def _sync_controls(self):
        if not self.host or self._controls is None:
            return
        q = self.game.current_question
        card = None
        if q is not None:
            for col in self.question_cards:
                for candidate in col:
                    if candidate.question is q:
                        card = candidate
                        break
                if card is not None:
                    break
        if card is not self._control_card:
            if self._control_card is not None:
                self._control_card.clear_overlay()
            self._control_card = card
            if card is not None:
                card.set_overlay(self._controls)
        if card is not None and self._controls is not None:
            self._controls.sync()
        else:
            self._controls.hide()

    def _on_card_clicked(self, question):
        if not self.host or question is None:
            return
        if self.game.phase is not Phase.PLAYING:
            return
        if getattr(question, "_played", False):
            return
        self.game.select_clue(question)

    # ---- rendering -------------------------------------------------------

    def load_board(self, board):
        self._board = board
        if self.host and self._controls is not None:
            if self._control_card is not None:
                self._control_card.clear_overlay()
                self._control_card = None
            self._controls.hide()
        if board is None:
            self.clear()
            return
        play_wave("board_fill.wav")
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
        for card in self.category_cards:
            card.setText("")
        for col in range(BOARD_CATEGORIES):
            for row in range(BOARD_QUESTIONS):
                self.question_cards[col][row].set_question(None)
        if self.host and self._controls is not None:
            if self._control_card is not None:
                self._control_card.clear_overlay()
                self._control_card = None
            self._controls.hide()
