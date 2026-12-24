"""Player-facing Final Question display.

Observes the game only. Advancing the review (``Game.fj_advance``) is driven
by the host panel — this widget just renders whatever state the game signals
describe:

* submission phase — category, question and how many captains submitted;
* review — the team currently under review (in ascending-score order), its
  wager + answer, and the verdict once the host judges it;
* finished — winner / tie announcement with the final standings.
"""

from __future__ import annotations

import html

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.game import Phase


class FinalDisplay(QWidget):
    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("finalStage")

        self._review_info: dict | None = None
        self._verdict: bool | None = None
        self._finished_payload: dict | None = None
        self._scale = 1.0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget(self)
        root.addWidget(self.stack)

        # ---- idle --------------------------------------------------------
        self.page_idle = QWidget()
        self.stack.addWidget(self.page_idle)

        # ---- submission (category + question + submissions progress) -----
        self.page_submit = QWidget()
        lay = QVBoxLayout(self.page_submit)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.setSpacing(14)
        title = QLabel("FINAL QUESTION")
        title.setObjectName("finalTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        self.category_label = QLabel("")
        self.category_label.setObjectName("finalCategory")
        self.category_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.category_label.setWordWrap(True)
        lay.addWidget(self.category_label)
        lay.addStretch(1)
        self.question_label = QLabel("")
        self.question_label.setObjectName("finalQuestion")
        self.question_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.question_label.setWordWrap(True)
        lay.addWidget(self.question_label, 1)
        lay.addStretch(1)
        self.submissions_label = QLabel("")
        self.submissions_label.setObjectName("finalProgress")
        self.submissions_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.submissions_label.setWordWrap(True)
        lay.addWidget(self.submissions_label)
        self.stack.addWidget(self.page_submit)

        # ---- review ------------------------------------------------------
        self.page_review = QWidget()
        lay = QVBoxLayout(self.page_review)
        lay.setContentsMargins(40, 28, 40, 32)
        lay.setSpacing(10)
        self.review_title = QLabel("FINAL QUESTION REVIEW")
        self.review_title.setObjectName("finalReviewTitle")
        self.review_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.review_title)
        self.review_progress = QLabel("")
        self.review_progress.setObjectName("finalProgress")
        self.review_progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.review_progress)
        self.review_team_label = QLabel("")
        self.review_team_label.setObjectName("finalCategory")
        self.review_team_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.review_team_label.setWordWrap(True)
        lay.addWidget(self.review_team_label)
        self.review_wager_label = QLabel("")
        self.review_wager_label.setObjectName("metaLabel")
        self.review_wager_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.review_wager_label.setWordWrap(True)
        lay.addWidget(self.review_wager_label)
        lay.addStretch(1)
        self.review_answer_label = QLabel("")
        self.review_answer_label.setObjectName("finalQuestion")
        self.review_answer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.review_answer_label.setWordWrap(True)
        lay.addWidget(self.review_answer_label, 1)
        lay.addStretch(1)
        self.verdict_label = QLabel("")
        self.verdict_label.setObjectName("finalVerdict")
        self.verdict_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict_label.setWordWrap(True)
        lay.addWidget(self.verdict_label)
        self.stack.addWidget(self.page_review)

        # ---- finished (winner / tie + standings) -------------------------
        self.page_finished = QWidget()
        lay = QVBoxLayout(self.page_finished)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.setSpacing(14)
        lay.addStretch(1)
        self.finish_title = QLabel("")
        self.finish_title.setObjectName("finalTitle")
        self.finish_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.finish_title)
        self.finish_winners = QLabel("")
        self.finish_winners.setObjectName("finalWinners")
        self.finish_winners.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.finish_winners.setWordWrap(True)
        lay.addWidget(self.finish_winners)
        self.finish_standings = QLabel("")
        self.finish_standings.setObjectName("finalStandings")
        self.finish_standings.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.finish_standings.setWordWrap(True)
        lay.addWidget(self.finish_standings)
        lay.addStretch(1)
        self.stack.addWidget(self.page_finished)

        for label in (
            self.category_label,
            self.question_label,
            self.submissions_label,
            self.review_title,
            self.review_progress,
            self.review_team_label,
            self.review_wager_label,
            self.review_answer_label,
            self.verdict_label,
            self.finish_title,
            self.finish_winners,
        ):
            label.setTextFormat(Qt.TextFormat.PlainText)

        # ---- game signals ------------------------------------------------
        game.phase_changed.connect(lambda *_: self.refresh())
        game.session_changed.connect(lambda *_: self.refresh())
        game.fj_review_team.connect(self._on_review_team)
        game.fj_submissions_changed.connect(lambda *_: self.refresh())
        game.fj_judged.connect(self._on_judged)
        game.game_finished.connect(self._on_game_finished)

        self.refresh()

    def paintEvent(self, event):
        theme.paint_page_background(self)

    def set_scale(self, scale: float):
        self._scale = scale
        self.setStyleSheet(
            f"""
QLabel#finalTitle {{ font-size: {int(round(44 * scale))}px; }}
QLabel#finalCategory {{ font-size: {int(round(26 * scale))}px; }}
QLabel#finalQuestion {{ font-size: {int(round(36 * scale))}px; }}
QLabel#finalAnswer {{ font-size: {int(round(32 * scale))}px; }}
QLabel#finalReviewTitle {{ font-size: {int(round(36 * scale))}px; }}
QLabel#finalReviewText {{ font-size: {int(round(28 * scale))}px; }}
QLabel#finalVerdict {{ font-size: {int(round(28 * scale))}px; }}
QLabel#finalProgress {{ font-size: {int(round(18 * scale))}px; }}
QLabel#finalWinners {{ font-size: {int(round(60 * scale))}px; }}
QLabel#finalStandings {{ font-size: {int(round(28 * scale))}px; }}
"""
        )

    # ------------------------------------------------------------------
    # slots
    # ------------------------------------------------------------------

    def _on_review_team(self, info: dict):
        self._review_info = dict(info)
        self._verdict = None
        self.refresh()

    def _on_judged(self, correct: bool, team_id: str):
        if self._review_info is not None and self._review_info.get("team_id") == team_id:
            self._verdict = bool(correct)
        self.refresh()

    def _on_game_finished(self, payload: dict):
        self._finished_payload = dict(payload)
        self.refresh()

    # ------------------------------------------------------------------
    # rendering
    # ------------------------------------------------------------------

    def refresh(self):
        g = self.game
        phase = g.phase

        if phase is Phase.FINISHED:
            self._render_finished()
            self.stack.setCurrentWidget(self.page_finished)
            return

        if phase is Phase.FINAL and (
            getattr(g, "_review_started", False) or g.fj_review_index >= 0
        ):
            self._render_review()
            self.stack.setCurrentWidget(self.page_review)
            return

        if phase is Phase.FINAL:
            self._render_submit()
            self.stack.setCurrentWidget(self.page_submit)
            return

        self.stack.setCurrentWidget(self.page_idle)

    def _render_submit(self):
        fj = getattr(self.game.session, "final_jeopardy", None)
        category = fj.category if fj is not None else ""
        question = fj.question if fj is not None else ""
        self.category_label.setText(category)
        self.question_label.setText(question)
        total = len(getattr(self.game.session, "teams", []))
        got = len(self.game.fj_submissions)
        self.submissions_label.setText(f"{got} / {total} submitted")

    def _render_review(self):
        g = self.game
        info = self._review_info
        if info is None:
            # Refresh was triggered without a fresh info (e.g. phase came
            # back): rebuild the current row from game state.
            if 0 <= g.fj_review_index < len(g.fj_order):
                team_id = g.fj_order[g.fj_review_index]
                sub = g.fj_submissions.get(team_id)
                info = {
                    "team_id": team_id,
                    "team_name": g.team_name(team_id),
                    "wager": sub["wager"] if sub else 0,
                    "answer": sub["answer"] if sub else "(no response submitted)",
                    "score": g.scores.get(team_id, 0),
                    "index": g.fj_review_index,
                    "total": len(g.fj_order),
                }
                self._review_info = info
        if info is None:
            self.stack.setCurrentWidget(self.page_idle)
            return
        self.review_progress.setText(
            f"Team {info['index'] + 1} of {info['total']}"
        )
        self.review_team_label.setText(info["team_name"])
        wager = info["wager"]
        score = info.get("score", 0)
        self.review_wager_label.setText(f"Wager {wager}  ·  Score {score}")
        self.review_answer_label.setText(info["answer"])
        if self._verdict is True:
            self.verdict_label.setText("Correct")
            result = "correct"
        elif self._verdict is False:
            self.verdict_label.setText(f"Wrong  ({-wager})")
            result = "wrong"
        else:
            self.verdict_label.setText("Waiting for host")
            result = None
        self.verdict_label.setProperty("result", result)
        theme.repolish(self.verdict_label)

    def _render_finished(self):
        g = self.game
        payload = self._finished_payload
        if payload is None:
            if g.scores:
                best = max(g.scores.values())
                winners = sorted(t for t, s in g.scores.items() if s == best)
                payload = {
                    "winners": winners,
                    "tie": len(winners) > 1,
                    "standings": sorted(
                        (
                            {
                                "team_id": t,
                                "name": g.team_name(t),
                                "score": s,
                            }
                            for t, s in g.scores.items()
                        ),
                        key=lambda row: -row["score"],
                    ),
                }
            else:
                payload = {"winners": [], "tie": False, "standings": []}
        winners = payload.get("winners") or []
        names = [g.team_name(tid) for tid in winners]
        if payload.get("tie") and names:
            self.finish_title.setText("IT'S A TIE!")
            self.finish_winners.setText("  &  ".join(names))
        elif names:
            self.finish_title.setText("WINNER!")
            self.finish_winners.setText(names[0])
        else:
            self.finish_title.setText("GAME OVER")
            self.finish_winners.setText("")
        standings = payload.get("standings") or []
        if standings:
            rows = []
            for i, row in enumerate(standings, start=1):
                score = row["score"]
                score_text = f"{score:,}" if abs(score) >= 1000 else str(score)
                rows.append(
                    "<tr>"
                    f"<td align='left' style='padding: 2px 32px 2px 0;'>"
                    f"{i}. {html.escape(row['name'])}</td>"
                    f"<td align='right' style='padding: 2px 0;'>{score_text}</td>"
                    "</tr>"
                )
            self.finish_standings.setTextFormat(Qt.TextFormat.RichText)
            self.finish_standings.setText(
                "<table align='center' cellspacing='2'>" + "".join(rows) + "</table>"
            )
        else:
            self.finish_standings.setText("")
