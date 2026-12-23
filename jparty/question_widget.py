"""Player-facing question stage.

Shows the category, value, boost badge, the shared question media widget
(:attr:`Game.media`) and the question text. The question is visible while the
host reads it; if a phone buzzes before the host confirms the reading
(``Game.read_confirmed``), the question hides on the player display until the
host presses "Question read" (or the held buzz is released). The media and
category are visible straight away. After judging, the answer and a
correct/wrong banner are shown.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from jparty import theme
from jparty.style import MyLabel

HIDDEN_TEXT = "Buzz locked in — question hidden!"


class QuestionWidget(QWidget):
    """The question page of the player display."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("questionStage")
        self._last_correct: bool | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 22, 36, 26)
        root.setSpacing(8)

        # ---- header: category · boost badge · value ----------------------
        header = QHBoxLayout()
        self.category_label = QLabel("")
        self.category_label.setObjectName("questionCategory")
        header.addWidget(self.category_label)
        header.addStretch(1)
        self.boost_badge = QLabel("★ BOOST")
        self.boost_badge.setObjectName("boostBadge")
        self.boost_badge.hide()
        header.addWidget(self.boost_badge)
        header.addSpacing(10)
        self.value_label = QLabel("")
        self.value_label.setObjectName("questionValue")
        header.addWidget(self.value_label)
        root.addLayout(header)

        # ---- question text ----------------------------------------------
        self.question_label = MyLabel(
            "", lambda: max(18, int(self.height() * 0.055)), self
        )
        self.question_label.setObjectName("questionText")
        self.question_label.setAutosizeMargins(0.07, 0.03)
        self.question_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.question_label.setMinimumHeight(90)
        root.addWidget(self.question_label, 2)

        # ---- media surface (single shared widget, owned by the game) -----
        media = getattr(game, "media", None)
        self.media = media if isinstance(media, QWidget) else None
        if self.media is not None:
            root.addWidget(self.media, 4)

        # ---- answer + status --------------------------------------------
        self.answer_label = MyLabel(
            "", lambda: max(16, int(self.height() * 0.035)), self
        )
        self.answer_label.setObjectName("answerText")
        self.answer_label.setAutosizeMargins(0.07, 0.02)
        self.answer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.answer_label.setMinimumHeight(40)
        root.addWidget(self.answer_label, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        # ---- game signals ------------------------------------------------
        game.question_selected.connect(self._on_question_selected)
        game.question_closed.connect(self._on_question_closed)
        game.read_confirmed_changed.connect(self.refresh)
        game.pending_buzz_changed.connect(self.refresh)
        game.buzz_winner.connect(lambda *_: self.refresh())
        game.answer_resolved.connect(self._on_answer_resolved)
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
        self.refresh()

    def _on_question_closed(self):
        self._last_correct = None
        self.refresh()

    def _on_answer_resolved(self, correct, _question):
        self._last_correct = bool(correct)
        self.refresh()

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
            self.boost_badge.hide()
            self._set_result_property(None)
            return

        self.category_label.setText(self._category_name(q).upper())
        self.value_label.setText(f"${q.value}")

        # boost badge
        if q.boost and not g._boost_cancelled:
            if g.boost_team_id is not None:
                who = g.team_name(g.boost_team_id)
                if g.active_wager is not None:
                    self.boost_badge.setText(f"★ BOOST · {who} · {g.active_wager}")
                else:
                    self.boost_badge.setText(f"★ BOOST · {who}")
            else:
                self.boost_badge.setText("★ BOOST")
            self.boost_badge.show()
        else:
            self.boost_badge.hide()

        # The question is visible while the host reads it. If a phone buzzes
        # before the host confirms the reading, the question disappears on
        # the player display until "Question read" is pressed.
        if not g.read_confirmed and g.pending_buzz is not None:
            self.question_label.setText(HIDDEN_TEXT)
        else:
            self.question_label.setText(q.question)

        # answer appears once judged
        if g.answered and self._last_correct is not None:
            self.answer_label.setText(f"Answer: {q.answer}")
        else:
            self.answer_label.setText("")

        # status line
        status = ""
        result = None
        if g.answered and self._last_correct is not None:
            status = "✓ Correct!" if self._last_correct else "✗ Wrong"
            result = "correct" if self._last_correct else "wrong"
        elif g.buzz_team_id is not None:
            status = f"🔔 {g.team_name(g.buzz_team_id)} buzzed!"
        elif g.pending_buzz is not None:
            status = f"🔔 {getattr(g.pending_buzz, 'name', 'A player')} buzzed!"
        elif q.boost and not g._boost_cancelled:
            if g.boost_team_id is None:
                status = "BOOST — waiting for the host to assign this clue"
            elif g.active_wager is None:
                status = f"BOOST — {g.team_name(g.boost_team_id)} is wagering…"
            else:
                status = (
                    f"BOOST — {g.team_name(g.boost_team_id)} "
                    f"wagers {g.active_wager}"
                )
        elif not g.read_confirmed:
            status = "Listen to the host — buzz when you know it!"
        self.status_label.setText(status)
        self._set_result_property(result)

    def _set_result_property(self, value):
        current = self.status_label.property("result")
        if current == value:
            return
        self.status_label.setProperty("result", value)
        theme.repolish(self.status_label)
