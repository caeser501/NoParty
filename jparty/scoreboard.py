"""Team score board shown on the displays.

One card per team (from ``game.session.teams``), with the score from
``game.scores``. The team currently answering (``game.buzz_team_id``) or under
Final Jeopardy review is highlighted.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from jparty import theme
from jparty.game import Phase


class ScoreBoard(QWidget):
    """Horizontal row of team score cards."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self._team_sig = None
        self._scale = 1.0
        self._cards: dict[str, QFrame] = {}
        self._name_labels: dict[str, QLabel] = {}
        self._score_labels: dict[str, QLabel] = {}

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 8, 12, 10)
        self._layout.setSpacing(10)

        game.scores_changed.connect(self.refresh)
        game.teams_changed.connect(self.refresh)
        game.session_changed.connect(self.refresh)
        game.buzz_winner.connect(lambda *_: self.refresh())
        game.buzz_released.connect(lambda *_: self.refresh())
        game.answer_resolved.connect(lambda *_: self.refresh())
        game.boost_assigned.connect(lambda *_: self.refresh())
        game.fj_review_team.connect(lambda *_: self.refresh())
        game.fj_judged.connect(lambda *_: self.refresh())
        game.phase_changed.connect(lambda *_: self.refresh())
        game.question_closed.connect(self.refresh)
        self.refresh()

    def set_scale(self, scale: float):
        self._scale = scale
        self._layout.setContentsMargins(
            int(round(12 * scale)),
            int(round(8 * scale)),
            int(round(12 * scale)),
            int(round(10 * scale)),
        )
        self._layout.setSpacing(int(round(10 * scale)))
        self._team_sig = None
        self.refresh()

    # ------------------------------------------------------------------

    def _highlight_team(self) -> str | None:
        g = self.game
        if g.phase is Phase.FINAL and g.fj_order and 0 <= g.fj_review_index < len(g.fj_order):
            return g.fj_order[g.fj_review_index]
        return g.buzz_team_id

    def _rebuild(self, teams):
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()
        self._name_labels.clear()
        self._score_labels.clear()

        scale = self._scale
        for team in teams:
            card = QFrame()
            card.setObjectName("teamCard")
            card.setProperty("highlight", False)
            card.setMinimumWidth(int(round(130 * scale)))
            lay = QVBoxLayout(card)
            lay.setContentsMargins(
                int(round(10 * scale)),
                int(round(6 * scale)),
                int(round(10 * scale)),
                int(round(6 * scale)),
            )
            lay.setSpacing(0)
            name = QLabel(team.name)
            name.setObjectName("teamName")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name.setWordWrap(True)
            name.setStyleSheet(
                f"font-size: {int(round(17 * scale))}px;"
            )
            score = QLabel("0")
            score.setObjectName("teamScore")
            score.setAlignment(Qt.AlignmentFlag.AlignCenter)
            score.setProperty("negative", False)
            score.setStyleSheet(
                f"font-size: {int(round(42 * scale))}px;"
            )
            lay.addWidget(name)
            lay.addWidget(score)
            self._layout.addWidget(card, 1)
            self._cards[team.id] = card
            self._name_labels[team.id] = name
            self._score_labels[team.id] = score

    def refresh(self):
        g = self.game
        teams = list(getattr(g.session, "teams", []))
        sig = tuple((t.id, t.name) for t in teams)
        if sig != self._team_sig:
            self._team_sig = sig
            self._rebuild(teams)

        highlight = self._highlight_team()
        for team in teams:
            score = g.scores.get(team.id, 0)
            score_label = self._score_labels.get(team.id)
            if score_label is not None:
                score_label.setText(f"{score:,}" if abs(score) >= 1000 else str(score))
                self._fit_score(team.id)
                negative = score < 0
                if bool(score_label.property("negative")) != negative:
                    score_label.setProperty("negative", negative)
                    theme.repolish(score_label)
            card = self._cards.get(team.id)
            if card is not None:
                is_hl = team.id == highlight
                if bool(card.property("highlight")) != is_hl:
                    card.setProperty("highlight", is_hl)
                    theme.repolish(card)
        self._fit_all()
        self._schedule_fit()

    def _fit_all(self):
        for team_id in list(self._score_labels):
            self._fit_score(team_id)

    def _schedule_fit(self):
        QTimer.singleShot(0, self._fit_all)

    def _fit_score(self, team_id):
        label = self._score_labels.get(team_id)
        if label is None:
            return
        text = label.text()
        if not text:
            return
        scale = self._scale
        card = self._cards.get(team_id)
        if card is not None and card.width() > 0:
            margin = int(round(10 * scale))
            width = card.width() - 2 * margin - 8
        else:
            width = label.width() - 4
        if width <= 16:
            return
        base = int(round(42 * scale))
        minimum = max(12, int(round(14 * scale)))
        size = base
        while size > minimum:
            font = label.font()
            font.setPixelSize(size)
            if QFontMetrics(font).horizontalAdvance(text) <= width:
                break
            size -= 1
        label.setStyleSheet(f"font-size: {size}px;")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_fit()
