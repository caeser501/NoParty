"""The 5x5 game board (5 categories x 5 clues).

The board renders a :class:`jparty.session.Board`; clue values come from the
loaded question objects (``question.value``). On the host display the cards
are clickable — picking a clue is a plain moderator action that calls
:meth:`jparty.game.Game.select_clue` (there is no player-in-control logic).
Boost clues are marked with a star on the host board only.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from jparty.audio import play_wave
from jparty.game import Phase
from jparty.session import BOARD_CATEGORIES, BOARD_QUESTIONS
from jparty.style import CARDPAL, DARKBLUE, JBLUE, MyLabel


class CardLabel(QWidget):
    """A palette-filled tile with an auto-sizing centered label."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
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

    # ---- interaction -----------------------------------------------------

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

    def clear(self):
        self._board = None
        for card in self.category_cards:
            card.setText("")
        for col in range(BOARD_CATEGORIES):
            for row in range(BOARD_QUESTIONS):
                self.question_cards[col][row].set_question(None)
