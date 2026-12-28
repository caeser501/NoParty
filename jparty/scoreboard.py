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
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.game import Phase
from jparty.utils import ElidedLabel, format_score, wrapped_elided_lines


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
        self._name_font_px: dict[str, int] = {}
        self._grid_cols = 0
        self._grid_rows = 0

        if theme.is_fusion():
            self._layout = QGridLayout(self)
            self._layout.setContentsMargins(12, 8, 12, 10)
            self._layout.setHorizontalSpacing(10)
            self._layout.setVerticalSpacing(10)
        else:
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
                h_spacing = int(round(12 * s))
                v_spacing = max(6, int(round(10 * s)))
            else:
                self._layout.setContentsMargins(
                    int(round(48 * s)), int(round(10 * s)),
                    int(round(48 * s)), int(round(30 * s)),
                )
                h_spacing = int(round(18 * s))
                v_spacing = max(6, int(round(12 * s)))
            self._layout.setHorizontalSpacing(h_spacing)
            self._layout.setVerticalSpacing(v_spacing)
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

    def _fusion_tag_metrics(self, scale: float) -> tuple[int, int, int, int, int]:
        font_px = max(10, int(round(18 * scale)))
        border = max(1, int(round(2 * scale)))
        pad_v = max(1, int(round(2 * scale)))
        pad_h = max(6, int(round(12 * scale)))
        line_h = QFontMetrics(theme.display_font(font_px)).height()
        tag_h = max(1, line_h + 2 * pad_v + 2 * border)
        return font_px, border, pad_v, pad_h, tag_h

    def _fusion_tag_style(self, active: bool, scale: float) -> str:
        font_px, border, pad_v, pad_h, _tag_h = self._fusion_tag_metrics(scale)
        if active:
            color = f"background: {theme.INK}; color: #FFFFFF; border-color: {theme.INK};"
        else:
            color = "background: transparent; color: transparent; border-color: transparent;"
        return (
            f"{color} border-width: {border}px; border-style: solid;"
            f" padding: {pad_v}px {pad_h}px;"
            f" font-size: {font_px}px; font-weight: 700; letter-spacing: 0.05em;"
        )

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

    @staticmethod
    def _fusion_grid_shape(count: int) -> tuple[int, int]:
        """Rows/columns for fusion cards; more than 3 teams wrap to rows."""
        if count <= 3:
            return 1, max(1, count)
        if count == 4:
            return 2, 2
        cols = 3
        return (count + cols - 1) // cols, cols

    def _layout_fusion_cards(self, teams) -> None:
        grid = self._layout
        for col in range(self._grid_cols * 2):
            grid.setColumnStretch(col, 0)
        for row in range(self._grid_rows):
            grid.setRowStretch(row, 0)
        count = len(teams)
        rows, cols = self._fusion_grid_shape(count)
        for col in range(cols * 2):
            grid.setColumnStretch(col, 1)
        for row in range(rows):
            grid.setRowStretch(row, 1)
        self._grid_cols, self._grid_rows = cols, rows
        ids = [team.id for team in teams]
        for row in range(rows):
            chunk = ids[row * cols : (row + 1) * cols]
            # Each card spans two equal columns. Partial last rows are
            # centred by leaving the same number of empty columns each side.
            start_col = cols - len(chunk)
            for j, team_id in enumerate(chunk):
                grid.addWidget(
                    self._cards[team_id], row, start_col + j * 2, 1, 2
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
            name = ElidedLabel(team.name)
            name.setObjectName("teamName")
            name.setAlignment(
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
            )
            name.setStyleSheet(
                f"font-size: {int(round(name_px * scale))}px;"
                f" font-weight: 700; color: {theme.INK};"
                f" letter-spacing: -0.01em; background: transparent; border: none;"
            )
            name.setToolTip(team.name)
            # Two wrapped lines max; ElidedLabel adds "..." once that space
            # runs out instead of growing the whole scoreboard row.
            base_name_px = int(round(name_px * scale))
            name_line_h = QFontMetrics(
                theme.display_font(base_name_px)
            ).lineSpacing()
            _tag_font_px, _tag_border, _tag_pad_v, _tag_pad_h, tag_h = (
                self._fusion_tag_metrics(scale)
            )
            inner_h = max(
                1,
                int(round(card_min_h * scale))
                - 2 * int(round(pad_v * scale)),
            )
            box_h_px = int(round(box_h * scale))
            box_offset = max(1, int(round((3 if compact else 4) * scale)))
            # Line the buzz tag's bottom up with the painted score box bottom
            # so both keep the same visual gap to the card's lower edge.
            tag_bottom = (inner_h + box_h_px) // 2 - box_offset
            tag_bottom = max(tag_h, min(inner_h, tag_bottom))
            bottom_reserve = max(0, inner_h - tag_bottom)
            # Reserve the buzz-tag slot up front so showing it never changes
            # this card's height or pushes the scoreboard/player display.
            name_h = name_line_h * 2
            if not compact:
                name_h = max(
                    1, min(name_h, inner_h - tag_h - bottom_reserve)
                )
            name.setFixedHeight(max(1, name_h))
            self._name_font_px[team.id] = base_name_px
            name_col.addStretch(1)
            name_col.addWidget(name)
            tag = QLabel("")
            tag.setObjectName("buzzTag")
            tag.setTextFormat(Qt.TextFormat.PlainText)
            tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tag.setMinimumWidth(0)
            tag.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
            )
            tag.setFixedHeight(max(1, tag_h))
            tag.setStyleSheet(self._fusion_tag_style(False, scale))
            tag.setVisible(not compact)
            name_col.addWidget(tag, 0, Qt.AlignmentFlag.AlignLeft)
            if compact:
                name_col.addStretch(1)
            else:
                name_col.addSpacing(bottom_reserve)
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
                widget.hide()
                widget.deleteLater()
        self._cards.clear()
        self._name_labels.clear()
        self._score_labels.clear()
        self._score_boxes.clear()
        self._buzz_tags.clear()
        self._fusion_sizes.clear()
        self._name_font_px.clear()

        if theme.is_fusion():
            self._rebuild_fusion(teams)
            self._layout_fusion_cards(teams)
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
                score_label.setText(format_score(score))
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
                        active = bool(is_hl and not compact and name)
                        if active:
                            q = g.current_question
                            boost_floor = bool(
                                q is not None
                                and getattr(q, "boost", False)
                                and not getattr(g, "_boost_cancelled", False)
                                and not g.answer_revealed
                            )
                            label = "BOOSTED" if boost_floor else "BUZZED IN"
                            text = f"{label} · {name.upper()}"
                        else:
                            text = ""
                        if tag.text() != text:
                            tag.setText(text)
                        if bool(tag.property("buzz_active")) != active:
                            tag.setProperty("buzz_active", active)
                            tag.setStyleSheet(
                                self._fusion_tag_style(active, self._scale)
                            )
                            tag.setVisible(not compact)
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

        count = max(1, len(self._score_labels))
        _rows, cols = self._fusion_grid_shape(count)
        margins = self._layout.contentsMargins()
        if hasattr(self._layout, "horizontalSpacing"):
            h_gap = max(0, self._layout.horizontalSpacing())
        else:
            h_gap = max(0, self._layout.spacing())
        board_w = max(1, self.width())
        estimate_w = max(
            80,
            (
                board_w
                - margins.left()
                - margins.right()
                - max(0, cols - 1) * h_gap
            )
            // cols,
        )
        # Keep a readable share of the card for the team name; the name is
        # elided with "..." only when that remaining space is still too small.
        name_ratio = (0.44 if count > 3 else 0.38) if compact else 0.30

        for team_id, label in self._score_labels.items():
            text = label.text()
            card = self._cards.get(team_id)
            box = self._score_boxes.get(team_id)
            if not text or card is None or box is None:
                continue
            card_w = card.width() if card.width() > 40 else estimate_w
            card_lay = card.layout()
            if card_lay is not None:
                cm = card_lay.contentsMargins()
                cgap = max(0, card_lay.spacing())
                inner_content = max(
                    24, card_w - cm.left() - cm.right() - cgap
                )
            else:
                inner_content = max(24, card_w - 40)
            name_budget = max(56, int(round(inner_content * name_ratio)))
            max_box_w = max(base_w, inner_content - name_budget)

            base_font = (
                theme.display_font(base_size)
                if compact
                else theme.pixel_font(base_size)
            )
            natural = QFontMetrics(base_font).horizontalAdvance(text)
            needed = natural + offset + 2 * (border + pad_x)
            target_w = max(base_w, min(max_w, needed))
            target_w = min(target_w, max_box_w)
            target_w = max(base_w, target_w)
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

            name = self._name_labels.get(team_id)
            if name is not None:
                base_name_px = int(round((21 if compact else 30) * scale))
                min_name_px = max(
                    10, int(round((10 if compact else 14) * scale))
                )
                avail_name = max(24, inner_content - target_w)
                max_name_h = max(1, name.height())
                wanted = " ".join(name.text().split())
                chosen = min_name_px
                for px in range(base_name_px, min_name_px - 1, -1):
                    f = theme.display_font(px)
                    fm = QFontMetrics(f)
                    fitted = wrapped_elided_lines(
                        name.text(), fm, avail_name, max_name_h
                    )
                    if fitted and " ".join(fitted) == wanted:
                        chosen = px
                        break
                if self._name_font_px.get(team_id) != chosen:
                    self._name_font_px[team_id] = chosen
                    name.setStyleSheet(
                        f"font-size: {chosen}px;"
                        f" font-weight: 700; color: {theme.INK};"
                        f" letter-spacing: -0.01em; background: transparent;"
                        f" border: none;"
                    )
                    name.update()

    def _schedule_fit(self):
        QTimer.singleShot(0, self._fit_all)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_fit()
