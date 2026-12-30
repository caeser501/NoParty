"""The 5x5 game board (5 categories x 5 clues).

The board renders a :class:`jparty.session.Board`; clue values come from the
loaded question objects (``question.value``). On the host display the cards
are clickable - picking a clue is a plain moderator action that calls
:meth:`jparty.game.Game.select_clue` (there is no player-in-control logic).
Boost clues are marked with a star on the host board only.
"""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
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
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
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
from jparty.transitions import pop_in, stop_pop_in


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
        if theme.is_fusion():
            off = 5
            self.label.setGeometry(self.rect().adjusted(0, 0, -off, -off))
            if self._overlay is not None:
                self._overlay.setGeometry(self.rect().adjusted(0, 0, -off, -off))
        else:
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
        self.accent_color = None
        self.inset_fusion = False
        pal = self.label.palette()
        pal.setColor(
            QPalette.ColorRole.WindowText,
            QColor(theme.INK if theme.is_fusion() else theme.ACCENT),
        )
        self.label.setPalette(pal)
        self.label.setAutosizeMargins(0.04, 0.05)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

    def startFontSize(self):
        return max(14, int(self.height() * 0.52))

    def paintEvent(self, event):
        if not theme.is_fusion():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill = self.accent_color or theme.YELLOW
        offset = 5 if self.height() < 84 else 6
        border = 3 if self.height() < 84 else 4
        theme.hard_shadow_draw(
            painter, QRectF(self.rect()), fill, offset=offset, border=border
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if theme.is_fusion() and self.inset_fusion:
            off = 5
            pad_x = max(4, int(round(self.width() * 0.05)))
            pad_y = max(2, int(round(self.height() * 0.035)))
            self.label.setGeometry(
                self.rect().adjusted(
                    pad_x, pad_y, -off - pad_x, -off - pad_y
                )
            )


class QuestionCard(CardLabel):
    """One question pill. Emits ``clicked(question)`` on the host."""

    clicked = pyqtSignal(object)

    def __init__(self, host=False, game=None, parent=None):
        self._question = None
        self.host = host
        self.game = game
        self._hover = False
        super().__init__("", parent)
        if theme.is_fusion():
            self.label.setFont(
                theme.display_font(18) if self.host else theme.pixel_font(18)
            )
        pal = self.label.palette()
        pal.setColor(
            QPalette.ColorRole.WindowText,
            QColor(theme.INK if theme.is_fusion() else theme.TILE_TEXT),
        )
        self.label.setPalette(pal)
        self.setMouseTracking(True)

    def startFontSize(self):
        if theme.is_fusion():
            cap = 52 if self.host else 56
            return max(12, min(cap, int(self.height() * 0.58)))
        return max(12, int(self.height() * 0.58))

    @property
    def question(self):
        return self._question

    def set_question(self, question):
        self._question = question
        self._update_text()
        self.update()

    def is_played(self):
        return self._question is not None and getattr(self._question, "_played", False)

    def is_active(self):
        return self._question is not None and not self.is_played()

    def _is_host_played(self):
        return self.host and self.is_played() and not self.is_selected()

    def is_selected(self) -> bool:
        return bool(
            self.host
            and self._question is not None
            and self.game is not None
            and getattr(self.game, "current_question", None) is self._question
        )

    def _value_text(self):
        if (
            not self.is_active()
            and not self.is_selected()
            and not self._is_host_played()
        ):
            return ""
        return f"{self._question.value}"

    def _update_text(self):
        palette = self.label.palette()
        color = QColor(
            theme.DISABLED
            if self._is_host_played()
            else (theme.INK if theme.is_fusion() else theme.TILE_TEXT)
        )
        if palette.color(QPalette.ColorRole.WindowText) != color:
            palette.setColor(QPalette.ColorRole.WindowText, color)
            self.label.setPalette(palette)
        # Inline stylesheet is required in fusion because the base
        # QWidget { color: INK } rule otherwise overrides the label palette.
        # Apply it before setText() so DynamicLabel.autoresize() runs after
        # any style polish has reset the label font.
        want_style = f"color: {theme.DISABLED};" if self._is_host_played() else ""
        if self.label.styleSheet() != want_style:
            self.label.setStyleSheet(want_style)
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
        played_host = self._is_host_played()
        if not self.is_active() and not self.is_selected() and not played_host:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if theme.is_fusion():
            if played_host:
                hovered = bool(self._hover)
                fill = "#D6D0C3" if hovered else "#E3DDD0"
                theme.hard_shadow_draw(
                    painter,
                    QRectF(self.rect()),
                    fill,
                    offset=4,
                    border=3,
                    shadow_color="#C4BEB1",
                    border_color=theme.DISABLED,
                )
                return
            hovered = bool(self.host and (self._hover or self.is_selected()))
            fill = theme.YELLOW if hovered else theme.CREAM
            offset = 4 if self.host else 6
            border = 3 if self.host else 4
            theme.hard_shadow_draw(
                painter, QRectF(self.rect()), fill, offset=offset, border=border
            )
            return
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if self.host:
            radius = min(22.0, rect.height() * 0.28)
        else:
            radius = rect.height() / 2
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if played_host:
            painter.fillPath(path, QColor(theme.PANEL))
            pen = QPen(QColor(theme.DISABLED))
            pen.setWidthF(1.2)
            painter.setPen(pen)
            painter.drawPath(path)
            return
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
            and (self.is_active() or self._is_host_played())
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.clicked.emit(self._question)
        super().mousePressEvent(event)

    def enterEvent(self, event):
        if self.host and (self.is_active() or self._is_host_played()):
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
        self.speed_btn = make(
            "speed_1",
            "Image effect speed 1x (click for 2x)",
            game.cycle_effect_speed,
        )
        self.spotify_btn = make("spotify", "Open in Spotify app", game.open_spotify)
        self.row.addStretch(1)
        self.row.addWidget(self.pause_btn)
        self.row.addWidget(self.replay_btn)
        self.row.addWidget(self.speed_btn)
        self.row.addWidget(self.spotify_btn)
        self.row.addStretch(1)
        self.hide()

    def _toggle_pause(self):
        if self.game.media.paused:
            self.game.resume_media()
        else:
            self.game.pause_media()

    def _fit_buttons(self):
        """Keep all visible tile buttons inside narrow clue tiles."""
        buttons = (
            self.pause_btn,
            self.replay_btn,
            self.speed_btn,
            self.spotify_btn,
        )
        visible = [button for button in buttons if not button.isHidden()]
        if not visible:
            return
        width = max(1, self.width())
        compact = width < 134
        margin = 2 if compact else 4
        spacing = 3 if compact else 6
        self.row.setContentsMargins(margin, margin, margin, margin)
        self.row.setSpacing(spacing)
        inner = max(1, width - 2 * margin - spacing * (len(visible) - 1))
        button_w = max(24, min(38, inner // len(visible)))
        button_h = 30 if compact else 34
        for button in buttons:
            button.setFixedSize(button_w, button_h)
        icon_size = 20 if button_w >= 36 else 16
        self.speed_btn.setIconSize(QSize(icon_size, icon_size))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_buttons()

    def sync(self):
        g = self.game
        q = g.current_question
        if q is None:
            self.hide()
            return
        boost_hidden = bool(
            q.boost and not g._boost_cancelled and not g.boost_question_revealed
        )
        ready = getattr(g.media, "controls_available", None)
        if ready is None:
            ready = bool(getattr(g.media, "has_media", False))
        # Text clues, hidden boost faces and unavailable media get no
        # pause/replay controls; Spotify keeps only its open button.
        media_controls = q.type != "text" and not boost_hidden and bool(ready)
        show_pause = media_controls
        show_replay = media_controls and q.type != "spotify"
        show_speed = show_replay and q.type in ("pixel_image", "zoom_image")
        show_spotify = q.type == "spotify" and not boost_hidden
        self.pause_btn.setVisible(show_pause)
        paused = g.media.paused
        self.pause_btn.setIcon(get_icon("play" if paused else "pause"))
        self.pause_btn.setToolTip("Resume" if paused else "Pause")
        self.replay_btn.setVisible(show_replay)
        self.speed_btn.setVisible(show_speed)
        self.speed_btn.setEnabled(show_speed)
        speed = getattr(g.media, "effect_speed", 1)
        if speed not in (1, 2, 3):
            speed = 1
        next_speed = 1 if speed == 3 else speed + 1
        self.speed_btn.setIcon(get_icon(f"speed_{speed}"))
        self.speed_btn.setToolTip(
            f"Image effect speed {speed}x (click for {next_speed}x)"
        )
        self.speed_btn.setAccessibleName(f"Image effect speed {speed}x")
        self.spotify_btn.setVisible(show_spotify)
        self._fit_buttons()
        # Derive frame visibility from the computed flags: isVisible() is
        # False whenever an ancestor is hidden (e.g. hidden boost), which
        # would prevent the frame from reappearing on an in-place reveal.
        self.setVisible(
            show_pause or show_replay or show_speed or show_spotify
        )


class _BoardCompleteBanner(QWidget):
    """Raised fusion banner shown on the player display when a board ends."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale = 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_scale(self, scale: float) -> None:
        self._scale = max(0.5, float(scale))
        self._place()

    def _font_px(self) -> int:
        return max(14, int(round(40 * self._scale)))

    def _place(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        font = theme.display_font(self._font_px())
        metrics = QFontMetrics(font)
        pad_x = max(20, int(round(34 * self._scale)))
        pad_y = max(10, int(round(18 * self._scale)))
        offset = max(4, int(round(8 * self._scale)))
        width = metrics.horizontalAdvance("BOARD COMPLETE") + 2 * pad_x + offset
        height = metrics.height() + 2 * pad_y + offset
        width = min(width, max(60, parent.width() - int(round(32 * self._scale))))
        self.resize(width, height)
        self.move(
            max(0, (parent.width() - width) // 2),
            max(0, (parent.height() - height) // 2),
        )

    def paintEvent(self, event):
        scale = self._scale
        offset = max(4, int(round(8 * scale)))
        border = max(2, int(4 * scale))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        theme.hard_shadow_draw(
            painter,
            QRectF(self.rect()),
            theme.YELLOW,
            offset=offset,
            border=border,
        )
        body = QRectF(self.rect()).adjusted(
            border, border, -offset - border, -offset - border
        )
        painter.setFont(theme.display_font(self._font_px()))
        painter.setPen(QColor(theme.INK))
        painter.drawText(
            body.toRect(),
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            "BOARD COMPLETE",
        )
        painter.end()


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
            if theme.is_fusion():
                self.grid_layout.setContentsMargins(24, 24, 20, 10)
                self.grid_layout.setSpacing(12)
                self.grid_layout.setVerticalSpacing(14)
            else:
                self.grid_layout.setContentsMargins(4, 8, 4, 8)
                self.grid_layout.setSpacing(12)
                self.grid_layout.setVerticalSpacing(24)
        else:
            if theme.is_fusion():
                self.grid_layout.setContentsMargins(48, 32, 48, 14)
                self.grid_layout.setSpacing(14)
                self.grid_layout.setVerticalSpacing(14)
            else:
                self.grid_layout.setContentsMargins(28, 18, 28, 24)
                self.grid_layout.setSpacing(14)
                self.grid_layout.setVerticalSpacing(18)

        cat_row = 0
        if theme.is_fusion():
            cat_height = 72 if self.host else 96
        else:
            cat_height = 76 if self.host else 92
        self.category_cards: list[CategoryCard] = []
        for col in range(BOARD_CATEGORIES):
            card = CategoryCard("")
            card.setFixedHeight(cat_height)
            if theme.is_fusion():
                card.accent_color = theme.CAT_COLORS[col % len(theme.CAT_COLORS)]
                if self.host:
                    # Keep wrapping enabled so long category names stay
                    # readable instead of shrinking to single-digit fonts.
                    # The label is inset inside the border by CategoryCard.
                    card.inset_fusion = True
                    card.label.setAutosizeMargins(0.04, 0.05)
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
        self._complete_banner = None
        if not self.host and theme.is_fusion():
            self._complete_banner = _BoardCompleteBanner(self)
        game.board_changed.connect(lambda *_: self.refresh())
        game.board_pending_changed.connect(self._sync_complete_banner)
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
        if self._complete_banner is not None:
            self._complete_banner.set_scale(scale)
        if theme.is_fusion():
            self.grid_layout.setContentsMargins(
                int(round(48 * scale)),
                int(round(32 * scale)),
                int(round(48 * scale)),
                int(round(14 * scale)),
            )
            self.grid_layout.setSpacing(int(round(14 * scale)))
            self.grid_layout.setVerticalSpacing(int(round(14 * scale)))
            for card in self.category_cards:
                card.setFixedHeight(int(round(96 * scale)))
            self.update()
            return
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
        if theme.is_fusion():
            return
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

    def _sync_complete_banner(self) -> None:
        banner = self._complete_banner
        if banner is None:
            return
        show = bool(
            self._board is not None
            and getattr(self.game, "board_pending_advance", False)
        )
        if show:
            banner.set_scale(self._scale)
            banner.show()
            banner.raise_()
        else:
            banner.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._complete_banner is not None:
            self._complete_banner.set_scale(self._scale)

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

    def _replay_confirmation_text(self, question) -> str:
        from jparty.session import localized_text

        text = (
            f"Replay this {question.value}-point question?\n\n"
            f"{localized_text(question, 'question', getattr(self.game, 'host_language', 'en'))}\n\n"
            "It will be shown again with buzzers and scoring active. "
            "Existing scores stay unchanged."
        )
        if self.game.current_question is not None:
            text += (
                "\n\nThe currently open question will be closed "
                "without scoring."
            )
        return text

    def _confirm_replay_question(self, question) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Replay question")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self._replay_confirmation_text(question))
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def _on_card_clicked(self, question):
        if not self.host or question is None:
            return
        if self.game.phase is not Phase.PLAYING:
            return
        if getattr(question, "_played", False):
            if self.game.current_question is question:
                return
            if not self._confirm_replay_question(question):
                return
            self.game.replay_question(question)
            return
        self.game.select_clue(question)

    # ---- rendering -------------------------------------------------------

    # ---- board reveal transition -----------------------------------------

    def _stop_reveal(self, cancel_pending: bool = True) -> None:
        if cancel_pending:
            self._reveal_pending = False
        for group in self._reveal_groups:
            stop_pop_in(group)
        self._reveal_groups.clear()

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
        if theme.is_fusion():
            # Snappier arcade wave: still top-left -> bottom-right by diagonal.
            return 120 + (col + row) * 36
        return 170 + (col + row) * 46

    def _start_reveal(self) -> None:
        if self._board is None:
            return
        self._stop_reveal()
        self.grid_layout.activate()
        # Headers appear first; tiles then pop in along a diagonal wave from
        # the top-left tile to the bottom-right tile.
        header_dur = 190 if theme.is_fusion() else 220
        tile_dur = 250 if theme.is_fusion() else 300
        tile_scale = 0.56 if theme.is_fusion() else 0.62
        for col, card in enumerate(self.category_cards):
            self._reveal_groups.append(
                pop_in(card, delay_ms=col * 32, duration_ms=header_dur, start_scale=0.78)
            )
        for col in range(BOARD_CATEGORIES):
            for row in range(BOARD_QUESTIONS):
                card = self.question_cards[col][row]
                self._reveal_groups.append(
                    pop_in(
                        card,
                        delay_ms=self._tile_reveal_delay(col, row),
                        duration_ms=tile_dur,
                        start_scale=tile_scale,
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
        self._sync_complete_banner()
        self._schedule_reveal()

    def refresh(self):
        """Re-read every clue's played state (e.g. after a clue is closed)."""
        if self._board is None:
            return
        # Stop stale in-flight snapshots after a state refresh, but keep a
        # newly scheduled reveal alive (phase + stage signals can both sync
        # before the initial 0ms reveal timer fires).
        self._stop_reveal(cancel_pending=False)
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
        self._sync_complete_banner()

    def clear(self):
        self._board = None
        self._stop_reveal()
        if self._complete_banner is not None:
            self._complete_banner.hide()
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
