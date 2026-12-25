"""Team score board shown on the displays.

One card per team (from ``game.session.teams``), with the score from
``game.scores``. The team currently answering (``game.buzz_team_id``) or under
Final Jeopardy review is highlighted.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.game import Phase


class _FusionHostTeamCard(QFrame):
    """Unified team box for the host panel (cream, colour tab, hard shadow)."""

    def __init__(self, tab_color: str, parent=None):
        super().__init__(parent)
        self.tab_color = tab_color
        self.setObjectName("hostTeamCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, event):
        painter = QPainter(self)
        theme.paint_fusion_team_box(
            painter, self.rect(), self.tab_color,
            offset=4, border=3, tab_w=12,
        )
        painter.end()


class _FusionScoreBox(QFrame):
    """White boxed score with a hard shadow (ink fill when buzzed)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.compact = False
        self.highlighted = False
        self.ui_scale = 1.0
        self._score_font = theme.pixel_font(52)
        self._score_color = QColor(theme.INK)
        self.label = QLabel("0", self)
        self.label.setObjectName("teamScore")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The label keeps the text/properties used by tests and styling; the
        # number itself is painted below so ink bounds are visually centered.
        self.label.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.label)

    def set_score_style(self, font: QFont, color: str) -> None:
        self._score_font = QFont(font)
        self._score_color = QColor(color)
        self.update()

    def paintEvent(self, event):
        s = max(0.5, float(getattr(self, "ui_scale", 1.0)))
        offset = max(1, int(round((3 if self.compact else 4) * s)))
        border = max(1, int(round((3 if self.compact else 4) * s)))
        fill = theme.INK if self.highlighted else "#FFFFFF"
        painter = QPainter(self)
        theme.hard_shadow_draw(
            painter, self.rect(), fill, offset=offset, border=border
        )
        text = self.label.text()
        if text:
            body_w = max(1, self.width() - offset)
            body_h = max(1, self.height() - offset)
            inner_w = max(1, body_w - 2 * border)
            inner_h = max(1, body_h - 2 * border)
            cx = border + inner_w / 2.0
            cy = border + inner_h / 2.0
            metrics = QFontMetrics(self._score_font)
            ink = metrics.tightBoundingRect(text)
            pen_x = cx - ink.x() - ink.width() / 2.0
            baseline = cy - ink.y() - ink.height() / 2.0
            if not self.compact:
                # Press Start 2P carries empty rows below the digit ink; lift
                # the reported box so the visible glyph is vertically centered.
                baseline += self._score_font.pixelSize() * (3.5 / 52.0)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.setFont(self._score_font)
            painter.setPen(self._score_color)
            painter.drawText(QPointF(pen_x, baseline), text)
        painter.end()


class _FusionScoreCard(QFrame):
    """Unified team box: cream card, coloured full-height tab, hard shadow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_color = theme.YELLOW
        self.compact = False
        self.ui_scale = 1.0
        self.setProperty("highlight", False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, event):
        s = max(0.5, float(getattr(self, "ui_scale", 1.0)))
        base_off = (
            5 if self.compact
            else (9 if bool(self.property("highlight")) else 6)
        )
        offset = max(1, int(round(base_off * s)))
        border = max(1, int(round((3 if self.compact else 4) * s)))
        fill = theme.YELLOW if bool(self.property("highlight")) else theme.CREAM
        tab_w = max(4, int(round((12 if self.compact else 26) * s)))
        painter = QPainter(self)
        theme.paint_fusion_team_box(
            painter, self.rect(), self.tab_color,
            offset=offset, border=border, tab_w=tab_w, fill=fill,
        )
        painter.end()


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
        self._score_boxes: dict[str, _FusionScoreBox] = {}
        self._buzz_tags: dict[str, QLabel] = {}
        self._fusion_sizes: dict[str, int] = {}

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 8, 12, 10)
        self._layout.setSpacing(10)

        game.scores_changed.connect(self.refresh)
        game.teams_changed.connect(self.refresh)
        game.session_changed.connect(self.refresh)
        game.buzz_winner.connect(lambda *_: self.refresh())
        game.buzz_released.connect(lambda *_: self.refresh())
        game.answer_resolved.connect(lambda *_: self.refresh())
        game.answer_revealed_changed.connect(lambda *_: self.refresh())
        game.boost_assigned.connect(lambda *_: self.refresh())
        game.fj_review_team.connect(lambda *_: self.refresh())
        game.fj_judged.connect(lambda *_: self.refresh())
        game.phase_changed.connect(lambda *_: self.refresh())
        game.question_closed.connect(self.refresh)
        self.refresh()

    def set_compact(self, compact: bool = True) -> None:
        """Use the tighter score-card sizing (host board preview)."""
        self.setProperty("compact", bool(compact))
        self._team_sig = None
        self.refresh()

    def set_scale(self, scale: float):
        self._scale = scale
        self._apply_margins()
        self._team_sig = None
        self.refresh()

    def _apply_margins(self) -> None:
        s = self._scale
        if theme.is_fusion():
            compact = bool(self.property("compact"))
            if compact:
                self._layout.setContentsMargins(
                    int(round(24 * s)), int(round(8 * s)),
                    int(round(24 * s)), int(round(16 * s)),
                )
                self._layout.setSpacing(int(round(12 * s)))
            else:
                self._layout.setContentsMargins(
                    int(round(48 * s)), int(round(10 * s)),
                    int(round(48 * s)), int(round(30 * s)),
                )
                self._layout.setSpacing(int(round(18 * s)))
            return
        self._layout.setContentsMargins(
            int(round(12 * s)),
            int(round(8 * s)),
            int(round(12 * s)),
            int(round(10 * s)),
        )
        self._layout.setSpacing(int(round(10 * s)))

    # ------------------------------------------------------------------

    def _highlight_team(self) -> str | None:
        g = self.game
        if g.phase is Phase.FINAL and g.fj_order and 0 <= g.fj_review_index < len(g.fj_order):
            return g.fj_order[g.fj_review_index]
        return g.buzz_team_id

    # ---- fusion score cards -------------------------------------------

    def _fusion_label_style(
        self, highlighted: bool, compact: bool, size: int, negative: bool
    ) -> str:
        if highlighted:
            fg = "#FFFFFF"
        else:
            fg = theme.BAD if negative else theme.INK
        family = '"Space Grotesk"' if compact else '"Press Start 2P"'
        weight = 700 if compact else 400
        return (
            f"background: transparent; border: none; color: {fg};"
            f" font-family: {family}; font-size: {int(size)}px; font-weight: {weight};"
        )

    def _rebuild_fusion(self, teams):
        scale = self._scale
        compact = bool(self.property("compact"))
        colors = theme.TEAM_COLORS or ["#FFD23F", "#FF5252", "#2196F3"]
        for idx, team in enumerate(teams):
            card = _FusionScoreCard()
            card.compact = compact
            card.ui_scale = scale
            card.setObjectName("teamCard")
            card.setProperty("highlight", False)
            card.tab_color = colors[idx % len(colors)]
            card_min_h = 84 if compact else 128
            name_px = 21 if compact else 30
            base_size = 38 if compact else 52
            box_w = 68 if compact else 112
            box_h = 54 if compact else 84
            tab_w = 12 if compact else 26
            border = 3 if compact else 4
            pad_l = tab_w + (12 if compact else 22)
            pad_v = 8 if compact else 14
            card.setMinimumWidth(int(round((180 if compact else 220) * scale)))
            card.setMinimumHeight(int(round(card_min_h * scale)))
            lay = QHBoxLayout(card)
            lay.setContentsMargins(
                int(round(pad_l * scale)),
                int(round(pad_v * scale)),
                int(round((14 if compact else 20) * scale)),
                int(round(pad_v * scale)),
            )
            lay.setSpacing(int(round((12 if compact else 18) * scale)))
            name_col = QVBoxLayout()
            name_col.setContentsMargins(0, 0, 0, 0)
            name_col.setSpacing(0)
            name = QLabel(team.name)
            name.setObjectName("teamName")
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            name.setWordWrap(True)
            name.setStyleSheet(
                f"font-size: {int(round(name_px * scale))}px;"
                f" font-weight: 700; color: {theme.INK};"
                f" letter-spacing: -0.01em; background: transparent; border: none;"
            )
            name_col.addWidget(name)
            tag = QLabel("")
            tag.setObjectName("buzzTag")
            tag.setTextFormat(Qt.TextFormat.PlainText)
            tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tag.setStyleSheet(
                f"background: {theme.INK}; color: #FFFFFF; border: 3px solid {theme.INK};"
                f" padding: 5px 14px; margin-top: 8px;"
                f" font-size: {int(round(22 * scale))}px; font-weight: 700;"
                f" letter-spacing: 0.05em;"
            )
            tag.hide()
            name_col.addWidget(tag, 0, Qt.AlignmentFlag.AlignLeft)
            lay.addLayout(name_col, 1)

            box = _FusionScoreBox()
            box.compact = compact
            box.ui_scale = scale
            box.label.setProperty("negative", False)
            box.setMinimumWidth(int(round(box_w * scale)))
            box.setMinimumHeight(int(round(box_h * scale)))
            box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            score = box.label
            base_font = int(round((38 if compact else 52) * scale))
            self._fusion_sizes[team.id] = base_font
            score.setStyleSheet(
                self._fusion_label_style(False, compact, base_font, False)
            )
            base_qfont = (
                theme.display_font(base_font)
                if compact
                else theme.pixel_font(base_font)
            )
            box.set_score_style(base_qfont, theme.INK)
            lay.addWidget(box, 0, Qt.AlignmentFlag.AlignVCenter)
            self._layout.addWidget(card, 1)
            self._cards[team.id] = card
            self._score_boxes[team.id] = box
            self._name_labels[team.id] = name
            self._score_labels[team.id] = score
            self._buzz_tags[team.id] = tag

    def _rebuild(self, teams):
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()
        self._name_labels.clear()
        self._score_labels.clear()
        self._score_boxes.clear()
        self._buzz_tags.clear()
        self._fusion_sizes.clear()

        if theme.is_fusion():
            self._rebuild_fusion(teams)
            return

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
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name.setWordWrap(True)
            name.setStyleSheet(
                f"font-size: {int(round(17 * scale))}px;"
            )
            score = QLabel("0")
            score.setObjectName("teamScore")
            score.setAlignment(Qt.AlignmentFlag.AlignCenter)
            score.setProperty("negative", False)
            score.setMinimumWidth(0)
            score.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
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
        compact = bool(self.property("compact"))
        for team in teams:
            score = g.scores.get(team.id, 0)
            score_label = self._score_labels.get(team.id)
            negative = score < 0
            if score_label is not None:
                score_label.setText(f"{score:,}" if abs(score) >= 1000 else str(score))
                changed_negative = bool(score_label.property("negative")) != negative
                card = self._cards.get(team.id)
                is_hl = team.id == highlight
                if theme.is_fusion():
                    if changed_negative:
                        score_label.setProperty("negative", negative)
                    # Highlight + negative colour are both applied below on
                    # every refresh (cheap, and keeps the inline style exact).
                    base = int(round((38 if compact else 52) * self._scale))
                    size = self._fusion_sizes.get(team.id, base)
                    score_label.setStyleSheet(
                        self._fusion_label_style(is_hl, compact, size, negative)
                    )
                    box = self._score_boxes.get(team.id)
                    if box is not None:
                        font = (
                            theme.display_font(size)
                            if compact
                            else theme.pixel_font(size)
                        )
                        color = (
                            "#FFFFFF"
                            if is_hl
                            else (theme.BAD if negative else theme.INK)
                        )
                        box.set_score_style(font, color)
                        if box.highlighted != is_hl:
                            box.highlighted = is_hl
                            box.update()
                    tag = self._buzz_tags.get(team.id)
                    if tag is not None:
                        name = getattr(g, "buzz_device_name", None) if is_hl else None
                        if is_hl and not compact and name:
                            tag.setText(f"BUZZED IN · {name.upper()}")
                            tag.show()
                        else:
                            tag.hide()
                else:
                    if changed_negative:
                        score_label.setProperty("negative", negative)
                        theme.repolish(score_label)
            card = self._cards.get(team.id)
            if card is not None:
                is_hl = team.id == highlight
                if bool(card.property("highlight")) != is_hl:
                    card.setProperty("highlight", is_hl)
                    if theme.is_fusion():
                        card.update()
                    else:
                        theme.repolish(card)
        self._fit_all()
        self._schedule_fit()

    def _fit_all(self):
        scale = self._scale
        if theme.is_fusion():
            self._fit_all_fusion(scale)
            return
        base = int(round(42 * scale))
        minimum = max(12, int(round(14 * scale)))
        sizes = []
        labels = []
        for team_id, label in self._score_labels.items():
            text = label.text()
            if not text:
                continue
            card = self._cards.get(team_id)
            if card is not None and card.width() > 0:
                margin = int(round(10 * scale))
                width = card.width() - 2 * margin - 8
            else:
                width = label.width() - 4
            if width <= 16:
                continue
            size = base
            while size > minimum:
                font = label.font()
                font.setPixelSize(size)
                if QFontMetrics(font).horizontalAdvance(text) <= width:
                    break
                size -= 1
            sizes.append(size)
            labels.append(label)
        if not sizes:
            return
        common = min(sizes)
        for label in labels:
            label.setStyleSheet(f"font-size: {common}px;")

    def _fit_all_fusion(self, scale: float) -> None:
        compact = bool(self.property("compact"))
        base_size = max(8, int(round((38 if compact else 52) * scale)))
        minimum = max(8, int(round(12 * scale)))
        base_w = int(round((68 if compact else 112) * scale))
        max_w = int(round((170 if compact else 240) * scale))
        border = max(1, int(round((3 if compact else 4) * scale)))
        offset = max(1, int(round((3 if compact else 4) * scale)))
        pad_x = max(3, int(round((7 if compact else 10) * scale)))
        for team_id, label in self._score_labels.items():
            text = label.text()
            card = self._cards.get(team_id)
            box = self._score_boxes.get(team_id)
            if not text or card is None or box is None:
                continue
            base_font = (
                theme.display_font(base_size)
                if compact
                else theme.pixel_font(base_size)
            )
            natural = QFontMetrics(base_font).horizontalAdvance(text)
            needed = natural + offset + 2 * (border + pad_x)
            target_w = max(base_w, min(max_w, needed))
            if box.minimumWidth() != target_w:
                box.setMinimumWidth(target_w)
            available = max(8, target_w - offset - 2 * (border + pad_x))
            size = base_size
            while size > minimum:
                font = (
                    theme.display_font(size) if compact else theme.pixel_font(size)
                )
                if QFontMetrics(font).horizontalAdvance(text) <= available:
                    break
                size -= 1
            if self._fusion_sizes.get(team_id) != size:
                self._fusion_sizes[team_id] = size
                highlighted = bool(card.property("highlight"))
                negative = bool(label.property("negative"))
                label.setStyleSheet(
                    self._fusion_label_style(highlighted, compact, size, negative)
                )
                box = self._score_boxes.get(team_id)
                if box is not None:
                    font = (
                        theme.display_font(size)
                        if compact
                        else theme.pixel_font(size)
                    )
                    color = (
                        "#FFFFFF"
                        if highlighted
                        else (theme.BAD if negative else theme.INK)
                    )
                    box.set_score_style(font, color)

    def _schedule_fit(self):
        QTimer.singleShot(0, self._fit_all)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_fit()
