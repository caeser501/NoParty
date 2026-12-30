"""Player-facing Final Question display.

The Final Question uses the same card stage layout and cream FlipCard face as
the normal questions. Submission shows the Final Question card; review shows
each captain's submitted answer on that same card design, followed by the
existing winner/tie announcement.
"""

from __future__ import annotations

import html

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.game import Phase
from jparty.question_widget import FlipCard, StagePill
from jparty.session import localized_text
from jparty.utils import format_score


class _FusionSubmittedPill(QFrame):
    """Final Question progress pill: text only, hard ink shadow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale = 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 12, 24, 12)
        lay.setSpacing(0)

    def set_scale(self, scale: float) -> None:
        self._scale = scale
        self.layout().setContentsMargins(
            int(round(24 * scale)), int(round(12 * scale)),
            int(round(24 * scale)), int(round(12 * scale)),
        )
        self.update()

    def set_progress(self, got: int, total: int) -> None:
        # Text ("1 / 3 submitted") carries the progress; no decorative dots.
        pass

    def paintEvent(self, event):
        painter = QPainter(self)
        theme.hard_shadow_draw(
            painter, self.rect(), theme.CREAM, offset=6, border=4
        )
        painter.end()


class FinalDisplay(QWidget):
    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("finalStage")
        self._review_info: dict | None = None
        self._verdict: bool | None = None
        self._finished_payload: dict | None = None
        self._scale = 1.0
        self._stage_pills: list[StagePill] = []
        self._submit_pill: _FusionSubmittedPill | None = None
        self._submit_category_text = ""
        self._review_category_text = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget(self)
        root.addWidget(self.stack)

        self.page_idle = QWidget()
        self.stack.addWidget(self.page_idle)

        # ---- submission: same header/divider/card layout as QuestionWidget --
        self.page_submit = QWidget()
        (
            self.category_label,
            self.tag_label,
            self.submit_card,
            submit_footer,
            self._submit_dot,
        ) = self._build_card_stage(self.page_submit)
        self.submissions_label = QLabel("")
        self.submissions_label.setObjectName("finalProgress")
        self.submissions_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.submissions_label.setWordWrap(True)
        self.submissions_label.setTextFormat(Qt.TextFormat.PlainText)
        if theme.is_fusion():
            self._submit_pill = _FusionSubmittedPill(self.page_submit)
            self._submit_pill.layout().addWidget(
                self.submissions_label, 1, Qt.AlignmentFlag.AlignVCenter
            )
            submit_footer.addWidget(
                self._submit_pill, 0, Qt.AlignmentFlag.AlignHCenter
            )
        else:
            submit_footer.addWidget(self.submissions_label)
        self.stack.addWidget(self.page_submit)

        # ---- review: same card stage, answer on the card, team footer ------
        self.page_review = QWidget()
        (
            self.review_category_label,
            self.review_tag_label,
            self.review_card,
            review_footer,
            self._review_dot,
        ) = self._build_card_stage(self.page_review)
        self.review_team_label = QLabel("")
        self.review_team_label.setObjectName("finalCategory")
        self.review_team_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.review_team_label.setWordWrap(True)
        self.review_team_label.setTextFormat(Qt.TextFormat.PlainText)
        review_footer.addWidget(self.review_team_label)
        # Kept as a hidden label for API/tests; the visible footer merges the
        # progress into the wager/score line instead of floating at the edge.
        self.review_progress = QLabel("")
        self.review_progress.setObjectName("finalProgress")
        self.review_progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.review_progress.setTextFormat(Qt.TextFormat.PlainText)
        self.review_progress.hide()
        review_footer.addWidget(self.review_progress)
        self.review_wager_label = QLabel("")
        self.review_wager_label.setObjectName("metaLabel")
        self.review_wager_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.review_wager_label.setWordWrap(True)
        self.review_wager_label.setTextFormat(Qt.TextFormat.PlainText)
        review_footer.addWidget(self.review_wager_label)
        self.verdict_label = QLabel("")
        self.verdict_label.setObjectName("finalVerdict")
        self.verdict_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict_label.setWordWrap(True)
        self.verdict_label.setTextFormat(Qt.TextFormat.PlainText)
        review_footer.addWidget(self.verdict_label)
        self.stack.addWidget(self.page_review)

        # ---- finished (winner / tie + standings) --------------------------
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

        self.finish_winners.setTextFormat(Qt.TextFormat.PlainText)
        if theme.is_fusion():
            self.submit_card.set_front_color(theme.BLUE)
            self.submit_card.set_back_color(theme.MINT)
            self.review_card.set_front_color(theme.MINT)
            self.review_card.set_back_color(theme.MINT)
            self.submit_card.set_max_fonts(108, 108)
            self.review_card.set_max_fonts(108, 108)
            self.submit_card.set_sticker("FINAL!", theme.YELLOW)
            self.review_card.set_sticker("ANSWER!", theme.YELLOW)

        game.phase_changed.connect(lambda *_: self.refresh())
        game.session_changed.connect(lambda *_: self.refresh())
        game.fj_review_team.connect(self._on_review_team)
        game.fj_submissions_changed.connect(lambda *_: self.refresh())
        game.fj_judged.connect(self._on_judged)
        game.game_finished.connect(self._on_game_finished)
        if hasattr(game, "display_language_changed"):
            game.display_language_changed.connect(lambda *_: self.refresh())
        self.refresh()

    # ------------------------------------------------------------------
    # construction helpers
    # ------------------------------------------------------------------

    def _build_card_stage(self, page: QWidget):
        layout = QVBoxLayout(page)
        if theme.is_fusion():
            layout.setContentsMargins(48, 24, 48, 22)
        else:
            layout.setContentsMargins(30, 18, 30, 20)
        layout.setSpacing(0)

        header = QWidget(page)
        header.setFixedHeight(92)
        header_lay = QVBoxLayout(header)
        header_lay.setContentsMargins(0, 0, 0, 0)
        header_lay.setSpacing(0)
        header_lay.addStretch(1)
        category = QLabel("")
        category.setObjectName("questionCategory")
        category.setFont(theme.display_font(24))
        category.setAlignment(Qt.AlignmentFlag.AlignCenter)
        category.setTextFormat(Qt.TextFormat.PlainText)
        tag = QLabel("FINAL QUESTION")
        tag.setObjectName("questionValue")
        tag.setFont(theme.display_font(24))
        tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tag.setTextFormat(Qt.TextFormat.PlainText)
        dot = None
        if theme.is_fusion():
            pill = StagePill(theme.BLUE)
            self._stage_pills.append(pill)
            pill_lay = QHBoxLayout(pill)
            pill_lay.setContentsMargins(22, 12, 22, 12)
            pill_lay.setSpacing(16)
            pill_lay.addWidget(category, 0, Qt.AlignmentFlag.AlignVCenter)
            dot = QLabel("·")
            dot.setStyleSheet("color: #FFFFFF; font-size: 33px; font-weight: 700; background: transparent; border: none;")
            pill_lay.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            pill_lay.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)
            header_lay.addWidget(pill, 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            row = QHBoxLayout()
            row.setSpacing(14)
            row.addStretch(1)
            row.addWidget(category, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addStretch(1)
            header_lay.addLayout(row)
        header_lay.addStretch(1)
        layout.addWidget(header)

        layout.addSpacing(8)
        divider = QWidget(page)
        divider.setFixedHeight(0 if theme.is_fusion() else 2)
        divider.setStyleSheet(
            "background: transparent; border: none;"
            if theme.is_fusion()
            else "background: rgba(247, 199, 126, 150); border: none;"
        )
        layout.addWidget(divider)
        layout.addSpacing(8)

        card = FlipCard(page)
        layout.addWidget(card, 1)

        footer = QVBoxLayout()
        footer.setContentsMargins(0, 8, 0, 0)
        footer.setSpacing(4)
        layout.addLayout(footer)
        return category, tag, card, footer, dot

    # ------------------------------------------------------------------

    def paintEvent(self, event):
        theme.paint_page_background(self)

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_header_categories()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_header_categories()

    def _fit_header_categories(self) -> None:
        for page, label, tag, dot, text in (
            (
                self.page_submit,
                self.category_label,
                self.tag_label,
                self._submit_dot,
                self._submit_category_text,
            ),
            (
                self.page_review,
                self.review_category_label,
                self.review_tag_label,
                self._review_dot,
                self._review_category_text,
            ),
        ):
            if not text:
                label.setText("")
                label.setToolTip("")
                continue
            layout = page.layout()
            if (
                layout is None
                or not page.isVisible()
                or page.width() <= 1
            ):
                label.setText(text)
                label.setToolTip("")
                continue
            margins = layout.contentsMargins()
            available = (
                page.width() - margins.left() - margins.right()
            )
            tag.ensurePolished()
            label.ensurePolished()
            if theme.is_fusion():
                pill = tag.parentWidget()
                pill_lay = pill.layout() if pill is not None else None
                if pill_lay is not None:
                    pill_margins = pill_lay.contentsMargins()
                    spacing = max(0, pill_lay.spacing())
                    dot_width = (
                        max(0, dot.sizeHint().width())
                        if dot is not None and not dot.isHidden()
                        else 0
                    )
                    available -= (
                        pill_margins.left()
                        + pill_margins.right()
                        + tag.sizeHint().width()
                        + dot_width
                        + spacing * 2
                    )
            else:
                available -= tag.sizeHint().width() + 14
            available = max(0, available)
            metrics = QFontMetrics(label.font())
            letter_spacing = 2 if theme.is_fusion() else 0

            def text_width(value: str) -> int:
                return metrics.horizontalAdvance(value) + letter_spacing * max(
                    0, len(value) - 1
                )

            if text_width(text) <= available:
                shown = text
            else:
                lo, hi = 0, len(text)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    trial = text[:mid].rstrip() + "..."
                    if text_width(trial) <= available:
                        lo = mid
                    else:
                        hi = mid - 1
                shown = (text[:lo].rstrip() + "...") if lo else "..."
            label.setText(shown)
            if shown != text:
                tooltip = (
                    text if len(text) <= 512 else text[:509] + "..."
                )
                if "<" in tooltip or "&" in tooltip:
                    tooltip = f"<span>{html.escape(tooltip)}</span>"
                label.setToolTip(tooltip)
            else:
                label.setToolTip("")

    def set_scale(self, scale: float):
        self._scale = scale
        for page in (self.page_submit, self.page_review):
            if theme.is_fusion():
                page.layout().setContentsMargins(
                    int(round(48 * scale)), int(round(24 * scale)),
                    int(round(48 * scale)), int(round(22 * scale)),
                )
            else:
                page.layout().setContentsMargins(
                    int(round(30 * scale)),
                    int(round(18 * scale)),
                    int(round(30 * scale)),
                    int(round(20 * scale)),
                )
        meta_px = int(round(24 * scale))
        if theme.is_fusion():
            meta_px = int(round(33 * scale))
            for pill in self._stage_pills:
                lay = pill.layout()
                lay.setContentsMargins(
                    int(round(22 * scale)), int(round(12 * scale)),
                    int(round(22 * scale)), int(round(12 * scale)),
                )
                lay.setSpacing(int(round(16 * scale)))
            for label in (self.category_label, self.review_category_label):
                label.setStyleSheet(
                    f"background: transparent; color: #FFFFFF; border: none;"
                    f" padding: 0; font-size: {meta_px}px; font-weight: 700; letter-spacing: 2px;"
                )
            for label in (self.tag_label, self.review_tag_label):
                label.setStyleSheet(
                    f"background: transparent; color: #FFFFFF; border: none;"
                    f" padding: 0; font-size: {meta_px}px; font-weight: 700; letter-spacing: 2px;"
                )
            self.submissions_label.setStyleSheet(
                f"background: transparent; color: {theme.INK}; border: none; padding: 0;"
                f" font-size: {int(round(28 * scale))}px; font-weight: 700;"
            )
            if self._submit_pill is not None:
                self._submit_pill.set_scale(scale)
            self.review_team_label.setStyleSheet(
                f"font-size: {int(round(26 * scale))}px; color: {theme.INK}; font-weight: 700;"
            )
            self.review_progress.setStyleSheet(
                f"font-size: {int(round(18 * scale))}px; color: {theme.MUTED};"
            )
            self.review_wager_label.setStyleSheet(
                f"font-size: {int(round(18 * scale))}px; color: {theme.MUTED}; font-weight: 700;"
            )
            self.verdict_label.setStyleSheet(
                f"font-size: {int(round(28 * scale))}px; font-weight: 700;"
            )
        else:
            meta_qss = (
                f"color: {theme.ACCENT}; font-size: {meta_px}px; font-weight: 900;"
            )
            for label in (
                self.category_label,
                self.tag_label,
                self.review_category_label,
                self.review_tag_label,
            ):
                label.setStyleSheet(meta_qss)
            self.submissions_label.setStyleSheet(
                f"font-size: {int(round(22 * scale))}px; font-weight: 800;"
            )
            self.review_team_label.setStyleSheet(
                f"font-size: {int(round(26 * scale))}px; color: {theme.ACCENT};"
            )
            self.review_progress.setStyleSheet(
                f"font-size: {int(round(18 * scale))}px; color: {theme.MUTED};"
            )
            self.review_wager_label.setStyleSheet(
                f"font-size: {int(round(18 * scale))}px; color: {theme.MUTED};"
            )
            self.verdict_label.setStyleSheet(
                f"font-size: {int(round(28 * scale))}px; font-weight: 900;"
            )
        self.setStyleSheet(
            f"""
QLabel#finalTitle {{ font-size: {int(round(44 * scale))}px; }}
QLabel#finalCategory {{ font-size: {int(round(26 * scale))}px; }}
QLabel#finalVerdict {{ font-size: {int(round(28 * scale))}px; }}
QLabel#finalProgress {{ font-size: {int(round(18 * scale))}px; }}
QLabel#finalWinners {{ font-size: {int(round(60 * scale))}px; }}
QLabel#finalStandings {{ font-size: {int(round(28 * scale))}px; }}
"""
        )
        self._fit_header_categories()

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
            self._fit_header_categories()
            return

        if phase is Phase.FINAL:
            self._render_submit()
            self.stack.setCurrentWidget(self.page_submit)
            self._fit_header_categories()
            return

        self.stack.setCurrentWidget(self.page_idle)

    def _render_submit(self):
        g = self.game
        fj = getattr(g.session, "final_jeopardy", None)
        category = fj.category if fj is not None else ""
        question = (
            localized_text(
                fj,
                "question",
                getattr(g, "display_language", "en"),
            )
            if fj is not None
            else ""
        )
        revealed = bool(getattr(g, "final_question_revealed", False))
        self._submit_category_text = (
            category.upper() if revealed and category else ""
        )
        self.category_label.setVisible(bool(self._submit_category_text))
        if self._submit_dot is not None:
            self._submit_dot.setVisible(bool(self._submit_category_text))
        self._fit_header_categories()
        self.submit_card.reset_front()
        self.submit_card.set_front(
            question if revealed else category.upper()
        )
        total = len(getattr(g.session, "teams", []))
        if revealed:
            got = len(g.fj_submissions)
            verb = "answered"
        else:
            got = len(getattr(g, "fj_wagers", {}))
            verb = "wagered"
        self.submissions_label.setText(f"{got} / {total} {verb}")
        if self._submit_pill is not None:
            self._submit_pill.set_progress(got, total)

    def _render_review(self):
        g = self.game
        info = self._review_info
        if info is None:
            if 0 <= g.fj_review_index < len(g.fj_order):
                team_id = g.fj_order[g.fj_review_index]
                sub = g.fj_submissions.get(team_id)
                info = {
                    "team_id": team_id,
                    "team_name": g.team_name(team_id),
                    "wager": (
                        sub["wager"]
                        if sub
                        else g.fj_wagers.get(team_id, 0)
                    ),
                    "answer": sub["answer"] if sub else "(no response submitted)",
                    "score": g.scores.get(team_id, 0),
                    "index": g.fj_review_index,
                    "total": len(g.fj_order),
                }
                self._review_info = info
        if info is None:
            self.stack.setCurrentWidget(self.page_idle)
            return
        fj = getattr(g.session, "final_jeopardy", None)
        category = fj.category if fj is not None else ""
        self._review_category_text = category.upper()
        self._fit_header_categories()
        progress_text = f"Team {info['index'] + 1} of {info['total']}"
        self.review_progress.setText(progress_text)
        self.review_team_label.setText(info["team_name"])
        wager = info["wager"]
        score = info.get("score", 0)
        self.review_wager_label.setText(
            f"Wager {wager}  ·  Score {format_score(score)}  ·  {progress_text}"
        )
        self.review_card.reset_front()
        self.review_card.set_front(info["answer"])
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
                score_text = format_score(score)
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
