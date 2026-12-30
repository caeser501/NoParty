"""Moderator control panel (host laptop window).

One dockable widget that gives the host everything needed to run a game:

* clue flow - confirm the question was read, judge correct/wrong, close clue;
* boost flow - assign the current boost clue to a team / cancel it;
* Final Jeopardy - start submissions, start the ascending-score review,
  judge each team, advance to the next team;
* buzzer master switch - open/close buzzers manually;
* media transport - pause/resume, stop, restart;
* team management - add/rename/remove teams, arbitrary point award/deduct,
  manage phones (online status, captain, kick) and reassign strays;
* game reset back to the lobby.

The panel only observes :class:`jparty.game.Game` through its signals and
drives it through its public methods; it never manipulates game state
directly (except keeping ``session.teams`` / ``game.scores`` in sync when the
moderator creates, renames or removes a team - team management lives here).
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.game import Phase
from jparty.icons import get_icon
from jparty.scoreboard import _FusionHostTeamCard
from jparty.session import LANGUAGE_LABELS, LANGUAGES, Team, localized_text
from jparty.tunnel import PangolinTunnel
from jparty.utils import ElidedLabel, add_balanced_button_row, format_score

logger = logging.getLogger(__name__)

# Question/answer font sizes in the host panel, smallest to largest. The
# middle entry preserves the original 15px question / 14px answer defaults.
_HOST_TEXT_SIZES = (
    (12, 11),
    (14, 13),
    (15, 14),
    (18, 17),
    (21, 20),
)
_HOST_TEXT_DEFAULT_STEP = 2


def _icon(btn, name: str, size: int = 16, tint: str | None = None):
    btn.setIcon(get_icon(name, tint))
    btn.setIconSize(QSize(size, size))
    return btn


def _bold(label: QLabel) -> QLabel:
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


class _WrappedHeightLabel(QLabel):
    """Word-wrapped label that reserves its full wrapped height.

    QLabel's word-wrap height hint is not always propagated through nested
    layouts, so keep the minimum height in sync with the current width.
    """

    def setText(self, text: str) -> None:
        super().setText(text)
        self._sync_height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_height()

    def _sync_height(self) -> None:
        width = self.width()
        if width <= 0:
            return
        # Qt clamps heightForWidth() to the current minimumHeight(), so clear
        # it first or a previous tall label can never shrink again.
        self.setMinimumHeight(0)
        height = self.heightForWidth(width)
        if height > 0:
            self.setMinimumHeight(height)
        self.updateGeometry()


class _WrappedStatusLabel(_WrappedHeightLabel):
    """Status label that asks for its natural unwrapped width."""

    def sizeHint(self):
        # QLabel's word-wrapped sizeHint picks an arbitrary narrow width,
        # forcing short winner text onto two lines even when the panel has
        # room. Ask for the natural unwrapped width; the Maximum policy and
        # layout still cap it to the available panel width when needed.
        old_min = self.minimumHeight()
        old_wrap = self.wordWrap()
        self.setMinimumHeight(0)
        self.setWordWrap(False)
        try:
            hint = super().sizeHint()
        finally:
            self.setWordWrap(old_wrap)
            self.setMinimumHeight(old_min)
        return hint


def _soft_wrap_text(text: str, max_token: int = 24) -> str:
    """Add invisible break opportunities inside very long unbroken tokens."""
    lines = []
    for line in str(text).split("\n"):
        words = []
        for word in line.split(" "):
            if len(word) <= max_token:
                words.append(word)
            else:
                words.append(
                    "\u200b".join(
                        word[i : i + max_token]
                        for i in range(0, len(word), max_token)
                    )
                )
        lines.append(" ".join(words))
    return "\n".join(lines)


class GameSettingsDialog(QDialog):
    """Live board settings: multipliers and skip checkboxes for future boards."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle("Game settings")
        lay = QVBoxLayout(self)
        info = QLabel(
            "Multiplier changes recalculate points for that board immediately. "
            "Skips apply to upcoming boards only."
        )
        info.setWordWrap(True)
        lay.addWidget(info)
        self._rows = []
        for idx, board in enumerate(game.board_order):
            row = QHBoxLayout()
            label = QLabel(f"Board {idx + 1}: {board.name}")
            if idx == game.board_index:
                label.setText(label.text() + " (current)")
            row.addWidget(label, 1)
            spin = QDoubleSpinBox()
            spin.setRange(0.25, 20.0)
            spin.setSingleStep(0.25)
            spin.setDecimals(2)
            spin.setValue(board.multiplier)
            spin.setEnabled(idx >= game.board_index)
            row.addWidget(spin)
            skip = None
            if idx > game.board_index:
                skip = QCheckBox("Skip")
                row.addWidget(skip)
            elif theme.is_fusion():
                # Keep the spinbox column aligned with rows that show Skip.
                placeholder = QWidget()
                placeholder.setFixedWidth(QCheckBox("Skip").sizeHint().width())
                row.addWidget(placeholder)
            lay.addLayout(row)
            self._rows.append((board.id, spin, skip))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setText("Apply")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def multipliers(self) -> dict[str, float]:
        return {
            board_id: spin.value()
            for board_id, spin, _skip in self._rows
            if spin.isEnabled()
        }

    def skipped_ids(self) -> set[str]:
        return {
            board_id
            for board_id, _spin, skip in self._rows
            if skip is not None and skip.isChecked()
        }


class ModeratorPanel(QWidget):
    """Host-side control surface. Created once in ``main.py``."""

    def __init__(self, game, controller, parent=None, tunnel=None):
        super().__init__(parent)
        if theme.is_fusion():
            self.setObjectName("moderatorPanel")
        self.game = game
        self.controller = controller
        self.tunnel = tunnel if tunnel is not None else PangolinTunnel(self)

        # transient view state
        self._fj_current: dict | None = None
        self._fj_pending_judged = False
        self._fj_last_judged: tuple[bool, str] | None = None
        self._finished_payload: dict | None = None
        self._team_sig = None
        self._flow_combo_sig = None
        self._clue_status_style: str | None = None
        self._team_score_labels: dict[str, QLabel] = {}
        self._delta_buttons: list[tuple[QPushButton, int]] = []
        self._last_note = ""
        self._clue_text_step = _HOST_TEXT_DEFAULT_STEP

        self._build_ui()
        self._connect_signals()
        self._refresh()

    @property
    def session(self):
        """The session currently loaded in the game (can change in the lobby)."""
        return self.game.session

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = QVBoxLayout(self)
        if theme.is_fusion():
            root.setContentsMargins(6, 4, 6, 4)
            root.setSpacing(4)
        else:
            root.setContentsMargins(8, 8, 8, 8)
            root.setSpacing(6)

        # ---- header ------------------------------------------------------
        header = QHBoxLayout()
        if theme.is_fusion():
            logo = QLabel("NoParty")
            logo.setObjectName("hostMiniLogo")
            logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            header.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)
            header.addSpacing(8)
        self._title_label = _bold(QLabel(f"Host - {self.session.name}"))
        self._title_label.setTextFormat(Qt.TextFormat.PlainText)
        self._title_label.setStyleSheet(
            f"font-size: {20 if theme.is_fusion() else 16}px; font-weight: 700;"
        )
        self._title_label.setWordWrap(True)
        header.addWidget(self._title_label, 1)
        self._room_label = _bold(QLabel(f"Room: {self.controller.room_code}"))
        self._room_label.setTextFormat(Qt.TextFormat.PlainText)
        if theme.is_fusion():
            self._room_label.setStyleSheet(
                f"font-size: 14px; font-weight: 700; background: {theme.INK};"
                f" color: #FFFFFF; padding: 5px 10px;"
            )
        else:
            self._room_label.setStyleSheet("font-size: 15px;")
        self._room_label.setWordWrap(True)
        header.addSpacing(8)
        header.addWidget(self._room_label)
        root.addLayout(header)
        language_row = QHBoxLayout()
        language_row.setContentsMargins(0, 0, 0, 0)
        language_row.setSpacing(6)
        language_row.addStretch(1)
        self._host_language_label = QLabel("Host text")
        self._host_language_label.setStyleSheet(
            "font-size: 12px; font-weight: 700;"
        )
        language_row.addWidget(self._host_language_label)
        self._host_language_combo = QComboBox()
        self._host_language_combo.setToolTip(
            "Language for question and answer text shown to the host"
        )
        self._host_language_combo.setAccessibleName("Host question language")
        self._host_language_label.setBuddy(self._host_language_combo)
        for language in LANGUAGES:
            self._host_language_combo.addItem(
                LANGUAGE_LABELS.get(language, language), language
            )
        self._host_language_combo.currentIndexChanged.connect(
            self._on_host_language_combo
        )
        language_row.addWidget(self._host_language_combo)
        self._display_language_label = QLabel("Display text")
        self._display_language_label.setStyleSheet(
            "font-size: 12px; font-weight: 700;"
        )
        language_row.addWidget(self._display_language_label)
        self._display_language_combo = QComboBox()
        self._display_language_combo.setToolTip(
            "Language for question and answer text shown on the player display"
        )
        self._display_language_combo.setAccessibleName(
            "Display question language"
        )
        self._display_language_label.setBuddy(self._display_language_combo)
        for language in LANGUAGES:
            self._display_language_combo.addItem(
                LANGUAGE_LABELS.get(language, language), language
            )
        self._display_language_combo.currentIndexChanged.connect(
            self._on_display_language_combo
        )
        language_row.addWidget(self._display_language_combo)
        root.addLayout(language_row)
        self._sync_language_selectors()
        self._board_label = QLabel()
        self._board_label.setTextFormat(Qt.TextFormat.PlainText)
        self._board_label.setWordWrap(True)
        root.addWidget(self._board_label)

        self._note_label = QLabel("")
        self._note_label.setTextFormat(Qt.TextFormat.PlainText)
        self._note_label.setWordWrap(True)
        if theme.is_fusion():
            self._note_label.setStyleSheet(
                f"padding: 5px 8px; border: 3px solid {theme.INK};"
                f" background: {theme.YELLOW}; color: {theme.INK}; font-weight: 700;"
            )
        else:
            self._note_label.setStyleSheet(
                "padding: 5px 8px; border-radius: 4px; background: #2b2440; color: #f4ecd8;"
            )
        self._note_label.hide()
        root.addWidget(self._note_label)

        self._qr_btn = _icon(QPushButton("Show join QR"), "qr")
        self._qr_btn.setToolTip(
            "Show the join QR and room code on the player display"
        )
        self._qr_btn.clicked.connect(self._on_toggle_qr)
        self._tunnel_btn = _icon(QPushButton("Start tunnel"), "play")
        self._tunnel_btn.setToolTip(
            "Start or stop the Pangolin tunnel (pangolin up site)"
        )
        self._tunnel_btn.clicked.connect(self._on_toggle_tunnel)
        self._test_buzzers_btn = _icon(QPushButton("Test buzzers"), "buzzer")
        self._test_buzzers_btn.setObjectName("testBuzzersButton")
        self._test_buzzers_btn.setToolTip(
            "Temporarily show the buzzer test page (all phones can buzz "
            "repeatedly) and return to the current board"
        )
        self._test_buzzers_btn.clicked.connect(self._on_toggle_test_buzzers)
        add_balanced_button_row(
            root, self._qr_btn, self._tunnel_btn, self._test_buzzers_btn
        )
        self.tunnel.state_changed.connect(self._refresh_controls)
        if theme.is_fusion():
            self._tunnel_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.BLUE}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #5BB0FF; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )

        # ---- single-column body (the host wraps this in a scroll area) ---
        body = QVBoxLayout()
        body.setSpacing(5 if theme.is_fusion() else 8)
        root.addLayout(body, 1)
        left = body
        right = body

        # ================= LEFT: question + final ========================
        clue_group = QGroupBox("Current question")
        clue_lay = QVBoxLayout(clue_group)
        clue_lay.setSpacing(4 if theme.is_fusion() else 6)

        text_size_row = QHBoxLayout()
        text_size_row.setContentsMargins(0, 0, 0, 0)
        text_size_row.setSpacing(4)
        text_size_row.addStretch(1)
        self._text_smaller_btn = QPushButton("A-")
        self._text_smaller_btn.setProperty("compact", True)
        self._text_smaller_btn.setToolTip(
            "Decrease question and answer text size"
        )
        self._text_smaller_btn.setAccessibleName(
            "Decrease question and answer text size"
        )
        self._text_smaller_btn.clicked.connect(self._on_smaller_text)
        text_size_row.addWidget(self._text_smaller_btn)
        self._text_larger_btn = QPushButton("A+")
        self._text_larger_btn.setProperty("compact", True)
        self._text_larger_btn.setToolTip(
            "Increase question and answer text size"
        )
        self._text_larger_btn.setAccessibleName(
            "Increase question and answer text size"
        )
        self._text_larger_btn.clicked.connect(self._on_larger_text)
        text_size_row.addWidget(self._text_larger_btn)
        clue_lay.addLayout(text_size_row)

        self._clue_meta = QLabel("No question open.")
        self._clue_meta.setTextFormat(Qt.TextFormat.PlainText)
        self._clue_meta.setWordWrap(True)
        self._clue_meta.setStyleSheet(
            f"color: {theme.MUTED};" if theme.is_fusion() else "color: #8f86b8;"
        )
        clue_lay.addWidget(self._clue_meta)

        self._clue_text = _WrappedHeightLabel("")
        self._clue_text.setTextFormat(Qt.TextFormat.PlainText)
        self._clue_text.setWordWrap(True)
        self._clue_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        clue_lay.addWidget(self._clue_text)

        self._answer_label = _WrappedHeightLabel("")
        self._answer_label.setTextFormat(Qt.TextFormat.PlainText)
        self._answer_label.setWordWrap(True)
        self._answer_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        clue_lay.addWidget(self._answer_label)
        self._apply_clue_text_size()

        self._clue_status = (
            _WrappedStatusLabel("")
            if theme.is_fusion()
            else _WrappedHeightLabel("")
        )
        self._clue_status.setTextFormat(Qt.TextFormat.PlainText)
        self._clue_status.setWordWrap(True)
        self._clue_status.setStyleSheet("font-weight: bold;")
        clue_lay.addWidget(self._clue_status)
        if theme.is_fusion():
            self._clue_status.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
            )
            clue_lay.setAlignment(self._clue_status, Qt.AlignmentFlag.AlignLeft)

        self._close_btn = _icon(QPushButton("Close question"), "back")
        self._close_btn.clicked.connect(self._on_close_clue)
        self._reveal_btn = _icon(QPushButton("Show answer"), "eye")
        self._reveal_btn.setToolTip("Show the answer on the player display")
        self._reveal_btn.clicked.connect(self._on_reveal_answer)
        add_balanced_button_row(clue_lay, self._close_btn, self._reveal_btn)

        self._correct_btn = _icon(QPushButton("Correct"), "check")
        self._correct_btn.clicked.connect(lambda: self._on_judge_pressed(True))
        self._wrong_btn = _icon(QPushButton("Wrong"), "cross")
        self._wrong_btn.clicked.connect(lambda: self._on_judge_pressed(False))
        if theme.is_fusion():
            self._correct_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.MINT}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #7BEFBA; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )
            self._wrong_btn.setStyleSheet(
                f"QPushButton {{ background: #FFFFFF; color: {theme.INK};"
                f" border: 3px solid {theme.CORAL}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #FFD6D6; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )
        add_balanced_button_row(clue_lay, self._correct_btn, self._wrong_btn)

        boost_row = QHBoxLayout()
        self._boost_label = QLabel("Boost team:")
        boost_row.addWidget(self._boost_label)
        self._boost_combo = QComboBox()
        self._boost_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        boost_row.addWidget(self._boost_combo, 1)
        clue_lay.addLayout(boost_row)
        self._boost_assign_btn = _icon(QPushButton("Assign boost"), "boost")
        self._boost_assign_btn.clicked.connect(self._on_assign_boost)
        self._boost_cancel_btn = _icon(QPushButton("Cancel boost"), "cross")
        self._boost_cancel_btn.clicked.connect(self._on_cancel_boost)
        add_balanced_button_row(
            clue_lay, self._boost_assign_btn, self._boost_cancel_btn
        )
        self._reveal_question_btn = _icon(QPushButton("Reveal question"), "eye")
        self._reveal_question_btn.setToolTip(
            "Show the hidden boost question on the player display after the "
            "captain's wager is locked in"
        )
        self._reveal_question_btn.clicked.connect(self._on_reveal_boost_question)
        add_balanced_button_row(clue_lay, self._reveal_question_btn)
        self._boost_row_widgets = (
            self._boost_label,
            self._boost_combo,
            self._boost_assign_btn,
            self._reveal_question_btn,
            self._boost_cancel_btn,
        )

        # Final Question lives in the same Current question card box as
        # normal questions; there is no separate Final Question panel.
        self._show_final_question_btn = _icon(
            QPushButton("Show question"), "eye"
        )
        self._show_final_question_btn.clicked.connect(
            self._on_show_final_question
        )
        self._start_review_btn = _icon(QPushButton("Start review"), "next")
        self._start_review_btn.clicked.connect(self._on_start_review)
        self._fj_next_btn = _icon(QPushButton("Next team"), "next")
        self._fj_next_btn.clicked.connect(self._on_fj_next)
        add_balanced_button_row(
            clue_lay,
            self._show_final_question_btn,
            self._start_review_btn,
            self._fj_next_btn,
        )
        self._fj_correct_btn = self._correct_btn
        self._fj_wrong_btn = self._wrong_btn
        self._fj_info = self._clue_status

        self._clue_group = clue_group
        left.addWidget(clue_group)

        self._settings_btn = _icon(QPushButton("Settings…"), "edit")
        self._settings_btn.setToolTip(
            "Change board multipliers or skip upcoming boards during the game"
        )
        self._settings_btn.clicked.connect(self._on_game_settings)
        self._reset_btn = _icon(QPushButton("Reset to lobby…"), "reset")
        self._reset_btn.clicked.connect(self._on_reset)
        if theme.is_fusion():
            self._reset_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.CORAL}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #FF7B7B; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )

        # ================= buzzers, media, teams =========================
        self._controls_bar = QWidget()
        controls_lay = QVBoxLayout(self._controls_bar)
        controls_lay.setContentsMargins(0, 0, 0, 0)
        controls_lay.setSpacing(4 if theme.is_fusion() else 6)
        self._buzzer_btn = _icon(QPushButton("Open buzzers"), "buzzer")
        self._buzzer_btn.clicked.connect(self._on_toggle_buzzers)
        if theme.is_fusion():
            self._buzzer_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.INK}; color: #FFFFFF;"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {theme.YELLOW}; color: {theme.INK}; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: #7A7480; }}"
            )
        self._read_btn = _icon(QPushButton("Question read"), "check")
        self._read_btn.setToolTip(
            "Confirm the question has been read aloud (or press Space)"
        )
        self._read_btn.clicked.connect(self._on_read_clicked)
        self._reset_buzz_btn = QPushButton("Reset buzz")
        self._reset_buzz_btn.setToolTip(
            "Release this buzz without scoring and reopen buzzers"
        )
        self._reset_buzz_btn.clicked.connect(self._on_reset_buzz)
        self._pause_btn = _icon(QPushButton("Pause"), "pause")
        self._pause_btn.setToolTip("Pause media")
        self._pause_btn.clicked.connect(self._on_pause_resume)
        self._replay_btn = _icon(QPushButton("Replay"), "replay")
        self._replay_btn.setToolTip("Replay media from the start")
        self._replay_btn.clicked.connect(self.game.restart_media)
        self._speed_btn = _icon(QPushButton(), "speed_1", size=20)
        self._speed_btn.setToolTip(
            "Image effect speed 1x (click for 2x)"
        )
        self._speed_btn.setAccessibleName("Image effect speed 1x")
        self._speed_btn.clicked.connect(self.game.cycle_effect_speed)
        self._stop_btn = _icon(QPushButton("Stop"), "stop")
        self._stop_btn.setToolTip("Stop media playback")
        self._stop_btn.clicked.connect(self.game.stop_media)
        self._spotify_btn = _icon(QPushButton("Spotify"), "spotify")
        self._spotify_btn.setToolTip(
            "Open this question's link directly in the Spotify desktop app"
        )
        self._spotify_btn.clicked.connect(self.game.open_spotify)
        add_balanced_button_row(controls_lay, self._buzzer_btn)
        # Reading confirmation and media controls share one contextual row and
        # are only visible while usable; this keeps unused actions out of the
        # panel instead of leaving permanent disabled rows.
        self._context_bar = QWidget(self._controls_bar)
        context_lay = QHBoxLayout(self._context_bar)
        context_lay.setContentsMargins(0, 0, 0, 0)
        context_lay.setSpacing(6)
        self._context_buttons = (
            self._read_btn,
            self._reset_buzz_btn,
            self._pause_btn,
            self._replay_btn,
            self._speed_btn,
            self._stop_btn,
            self._spotify_btn,
        )
        for button in self._context_buttons:
            button.setProperty("compact", True)
            button.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            context_lay.addWidget(button, 1)
        controls_lay.addWidget(self._context_bar)
        self._sync_context_bar_visibility()
        right.addWidget(self._controls_bar)

        teams_header = QHBoxLayout()
        delta_lbl = QLabel("Adjust points:")
        teams_header.addWidget(delta_lbl)
        self._delta_spin = QSpinBox()
        self._delta_spin.setRange(1, 1_000_000)
        self._delta_spin.setValue(100)
        if theme.is_fusion():
            self._delta_spin.setButtonSymbols(
                QAbstractSpinBox.ButtonSymbols.NoButtons
            )
        self._delta_spin.valueChanged.connect(self._update_delta_labels)
        teams_header.addWidget(self._delta_spin)
        teams_header.addStretch(1)
        right.addLayout(teams_header)

        # The host window's scroll area handles vertical scrolling, so the
        # team cards live directly in the body (no clipped inner scroll view).
        self._teams_container = QWidget()
        self._teams_layout = QVBoxLayout(self._teams_container)
        self._teams_layout.setContentsMargins(0, 0, 0, 0)
        self._teams_layout.setSpacing(4 if theme.is_fusion() else 6)
        self._teams_scroll = self._teams_container
        self._teams_container.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Maximum
            if theme.is_fusion()
            else QSizePolicy.Policy.Expanding,
        )
        clue_group.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        right.addWidget(self._teams_container)

        add_row = QHBoxLayout()
        self._add_team_edit = QLineEdit()
        self._add_team_edit.setPlaceholderText("New team name")
        self._add_team_edit.returnPressed.connect(self._on_add_team)
        add_row.addWidget(self._add_team_edit, 1)
        self._add_team_btn = _icon(QPushButton("Add team"), "add")
        self._add_team_btn.clicked.connect(self._on_add_team)
        if theme.is_fusion():
            self._add_team_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.BLUE}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #5BB0FF; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )
        add_row.addWidget(self._add_team_btn)
        right.addLayout(add_row)
        add_balanced_button_row(right, self._settings_btn, self._reset_btn)
        if theme.is_fusion():
            # Keep team cards + add/settings controls together at the top;
            # spare pane height stays below instead of splitting them.
            right.addStretch(1)

        # Unified flow navigation: kept outside the scroll body by HostWindow
        # so Previous/Next and the stage jump dropdown are always visible.
        self.flow_bar = QFrame(self)
        self.flow_bar.setObjectName("stageNav")
        flow_row = QHBoxLayout(self.flow_bar)
        flow_row.setContentsMargins(8, 6, 8, 6)
        flow_row.setSpacing(6)
        self._prev_btn = _icon(QPushButton("Previous"), "back")
        self._prev_btn.setToolTip("Go to the previous onboarding page or board")
        self._prev_btn.clicked.connect(lambda: self._on_stage_step(-1))
        flow_row.addWidget(self._prev_btn)
        self._stage_combo = QComboBox()
        if theme.is_fusion():
            self._stage_combo.setObjectName("stageCombo")
        self._stage_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self._stage_combo.setToolTip(
            "Jump to an onboarding page, board or Final Question "
            "(jumping ahead leaves unplayed questions behind)"
        )
        self._stage_combo.activated.connect(self._on_stage_combo)
        flow_row.addWidget(self._stage_combo, 1)
        self._next_btn = _icon(
            QPushButton("Next stage"), "next", tint="#1a1427"
        )
        self._next_btn.setObjectName("primaryButton")
        # Mirror Previous: trailing icon on the right of the label.
        self._next_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._next_btn.setToolTip(
            "Go to the next onboarding page, board or Final Question "
            "(jumping ahead leaves unplayed questions behind)"
        )
        self._next_btn.clicked.connect(lambda: self._on_stage_step(1))
        flow_row.addWidget(self._next_btn)

    def _connect_signals(self):
        g = self.game
        g.phase_changed.connect(self._refresh)
        g.stage_changed.connect(self._refresh)
        g.devices_changed.connect(self._refresh)
        g.session_changed.connect(self._refresh)
        g.teams_changed.connect(self._refresh)
        g.question_selected.connect(self._on_question_selected)
        g.question_visibility_changed.connect(self._refresh)
        g.read_confirmed_changed.connect(self._refresh)
        g.pending_buzz_changed.connect(self._refresh)
        g.answer_revealed_changed.connect(self._refresh)
        g.join_screen_changed.connect(self._refresh)
        g.media_state_changed.connect(self._refresh)
        g.buzz_winner.connect(self._refresh)
        g.buzz_released.connect(self._refresh)
        g.answer_resolved.connect(self._refresh)
        g.question_closed.connect(self._refresh)
        g.scores_changed.connect(self._refresh)
        g.board_finished.connect(self._refresh)
        g.board_changed.connect(self._refresh)
        g.boost_assigned.connect(self._refresh)
        g.boost_wagered.connect(self._refresh)
        g.fj_review_team.connect(self._on_fj_review_team)
        g.fj_judged.connect(self._on_fj_judged)
        g.fj_submissions_changed.connect(lambda *_: self._refresh())
        g.buzzer_test_counts_changed.connect(self._on_buzzer_test_counts_changed)
        g.game_finished.connect(self._on_game_finished)
        g.moderator_note.connect(self._on_note)
        g.host_language_changed.connect(self._on_host_language_changed)
        g.display_language_changed.connect(self._on_display_language_changed)
        self.controller.event.connect(self._on_controller_event)

    def _sync_language_selectors(self):
        for combo, attribute in (
            (self._host_language_combo, "host_language"),
            (self._display_language_combo, "display_language"),
        ):
            language = getattr(self.game, attribute, "en")
            index = combo.findData(language)
            if index >= 0 and combo.currentIndex() != index:
                combo.blockSignals(True)
                combo.setCurrentIndex(index)
                combo.blockSignals(False)

    def _on_host_language_combo(self, index: int):
        language = self._host_language_combo.itemData(index)
        if language:
            self.game.set_host_language(language)

    def _on_display_language_combo(self, index: int):
        language = self._display_language_combo.itemData(index)
        if language:
            self.game.set_display_language(language)

    def _on_host_language_changed(self, _language: str):
        self._sync_language_selectors()
        self._refresh()

    def _on_display_language_changed(self, _language: str):
        self._sync_language_selectors()

    # ------------------------------------------------------------------
    # slot helpers
    # ------------------------------------------------------------------

    def _on_note(self, text: str):
        self._last_note = text
        self._note_label.setText(text)
        self._note_label.setVisible(bool(text.strip()))

    def _on_controller_event(self, kind: str, payload: dict):
        if kind in ("join", "leave"):
            self._refresh()

    def _sync_context_bar_visibility(self):
        self._context_bar.setVisible(
            any(not button.isHidden() for button in self._context_buttons)
        )

    def _on_question_selected(self, question, board):
        self._boost_combo.setCurrentIndex(0)
        self._refresh()

    def _on_fj_review_team(self, info: dict):
        self._fj_current = dict(info)
        self._fj_pending_judged = False
        self._fj_last_judged = None
        self._refresh()

    def _on_fj_judged(self, correct: bool, team_id: str):
        if (
            self._fj_current is not None
            and self._fj_current.get("team_id") == team_id
        ):
            self._fj_pending_judged = True
        self._fj_last_judged = (correct, team_id)
        self._refresh()

    def _on_game_finished(self, payload: dict):
        self._finished_payload = dict(payload)
        self._fj_current = None
        self._fj_pending_judged = False
        self._refresh()

    # ------------------------------------------------------------------
    # button handlers
    # ------------------------------------------------------------------

    def _judge_clue(self, correct: bool):
        self.game.resolve_answer(correct)
        self._refresh()

    def _on_judge_pressed(self, correct: bool):
        if self.game.phase is Phase.FINAL:
            self._judge_fj(correct)
        else:
            self._judge_clue(correct)
        self._refresh()

    def _on_stage_step(self, delta: int):
        self.game.navigate_stage(delta)
        self._refresh()

    def _on_stage_combo(self, index: int):
        if index < 0:
            return
        stage_id = self._stage_combo.itemData(index)
        if stage_id:
            self.game.goto_stage(str(stage_id))
        self._refresh()

    def _on_reveal_answer(self):
        self.game.reveal_answer()
        self._refresh()

    def _on_read_clicked(self):
        self.confirm_read()

    def confirm_read(self):
        """Confirm the current question was read and refresh the panel."""
        self.game.confirm_read()
        self._refresh()

    def _on_reset_buzz(self):
        self.game.reset_buzz()
        self._refresh()

    def _on_buzzer_test_counts_changed(self):
        self._update_team_scores()

    def _on_toggle_qr(self):
        self.game.toggle_join_screen()
        self._refresh()

    def _on_toggle_tunnel(self):
        if self.tunnel.is_running():
            self.tunnel.stop()
        else:
            self.tunnel.start()
        self._refresh_controls()

    def _on_toggle_test_buzzers(self):
        self.game.toggle_buzzer_test()
        self._refresh()

    def _on_close_clue(self):
        self.game.close_question()
        self._refresh()

    def _on_assign_boost(self):
        team_id = self._boost_combo.currentData()
        if team_id:
            self.game.assign_boost(team_id)
        self._refresh()

    def _on_cancel_boost(self):
        self.game.cancel_boost()
        self._refresh()

    def _on_reveal_boost_question(self):
        self.game.reveal_boost_question()
        self._refresh()

    def _on_game_settings(self):
        g = self.game
        if g.phase is not Phase.PLAYING:
            g.moderator_note.emit("Game settings are available while playing.")
            self._refresh()
            return
        if g.current_question is not None:
            g.moderator_note.emit(
                "Close the current question before changing game settings."
            )
            self._refresh()
            return
        dlg = GameSettingsDialog(g, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            g.configure_boards(dlg.multipliers(), dlg.skipped_ids())
        self._refresh()

    def _on_reset(self):
        if (
            QMessageBox.question(
                self,
                "Reset to lobby",
                "End the current game and return to the lobby?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.game.reset()
        self._refresh()

    def _on_show_final_question(self):
        self.game.reveal_final_question()
        self._refresh()

    def _on_start_review(self):
        self.game.start_final_review()
        self._refresh()

    def _judge_fj(self, correct: bool):
        if self.game.phase is not Phase.FINAL:
            return
        if not getattr(self.game, "_review_started", False):
            return
        if self._fj_current is None:
            return
        if self._fj_pending_judged:
            return
        self._fj_pending_judged = True
        self.game.fj_judge(correct)
        self._refresh()

    def _on_fj_next(self):
        if not self._fj_pending_judged:
            return
        self._fj_pending_judged = False
        self.game.fj_advance()
        self._refresh()

    def _on_toggle_buzzers(self):
        g = self.game
        if getattr(g, "buzzer_test_active", False):
            g.moderator_note.emit(
                "Stop the buzzer test before toggling buzzers."
            )
            self._refresh()
            return
        if getattr(g, "pending_buzz", None) is not None:
            g.moderator_note.emit(
                "A buzz is locked in - confirm the question was read first."
            )
            self._refresh()
            return
        if self.controller.buzz_open:
            self.controller.close_buzzers()
        else:
            if (
                g.phase is not Phase.PLAYING
                or g.current_question is None
                or g.buzz_team_id is not None
                or g.answered
            ):
                g.moderator_note.emit(
                    "Buzzers can only open while a question is waiting for a buzz."
                )
                self._refresh()
                return
            if g.current_question.boost and not g._boost_cancelled:
                if g.boost_team_id is None:
                    note = "Assign the boost to a team first."
                elif g.active_wager is None:
                    note = "Waiting for the boost wager."
                else:
                    note = (
                        "Boost questions don't use buzzers. Press Cancel boost "
                        "or Close question."
                    )
                g.moderator_note.emit(note)
                self._refresh()
                return
            allowed = None
            all_ids = {t.id for t in self.session.teams}
            remaining = all_ids - g.locked_out_team_ids
            if not remaining:
                g.mark_no_teams_left()
                g.moderator_note.emit("No teams left to buzz on this question.")
                self._refresh()
                return
            if remaining != all_ids:
                allowed = remaining
            self.controller.open_buzzers(allowed)
        self._refresh()

    def _on_pause_resume(self):
        if self.game.media.paused:
            self.game.resume_media()
        else:
            self.game.pause_media()
        self._refresh()

    def _set_clue_text_step(self, step: int):
        step = max(0, min(len(_HOST_TEXT_SIZES) - 1, step))
        if step == self._clue_text_step:
            return
        self._clue_text_step = step
        self._apply_clue_text_size()

    def _on_smaller_text(self):
        self._set_clue_text_step(self._clue_text_step - 1)

    def _on_larger_text(self):
        self._set_clue_text_step(self._clue_text_step + 1)

    def _apply_clue_text_size(self):
        q_size, a_size = _HOST_TEXT_SIZES[self._clue_text_step]
        self._clue_text.setStyleSheet(f"font-size: {q_size}px;")
        if theme.is_fusion():
            self._answer_label.setStyleSheet(
                f"font-size: {a_size}px; font-weight: 700;"
                f" color: {theme.INK}; background: {theme.YELLOW};"
                " padding: 2px 6px;"
            )
        else:
            self._answer_label.setStyleSheet(
                f"font-size: {a_size}px; font-weight: bold; color: #ffd479;"
            )
        self._text_smaller_btn.setEnabled(self._clue_text_step > 0)
        self._text_larger_btn.setEnabled(
            self._clue_text_step < len(_HOST_TEXT_SIZES) - 1
        )

    # ---- team management ------------------------------------------------

    def _can_edit_roster(self) -> bool:
        return self.game.phase in (Phase.LOBBY, Phase.ONBOARDING, Phase.PLAYING)

    def _on_add_team(self):
        if not self._can_edit_roster():
            return
        name = self._add_team_edit.text().strip()
        if not name:
            return
        entry = self.controller.add_team(name)
        if entry is None:
            return
        team_id = entry["id"]
        if team_id not in self.session.teams_by_id():
            self.session.teams.append(Team(id=team_id, name=name))
        if self.game.phase is Phase.PLAYING:
            self.game.scores.setdefault(team_id, 0)
        self.game.teams_changed.emit()
        self.game.scores_changed.emit()
        self.game.refresh_buzzers_after_roster_change()
        self._add_team_edit.clear()
        self._refresh()

    def _on_rename_team(self, team_id: str):
        if not self._can_edit_roster():
            return
        team = self.session.teams_by_id().get(team_id)
        if team is None:
            return
        name, ok = QInputDialog.getText(
            self, "Rename team", "Team name:", text=team.name
        )
        name = name.strip()
        if not ok or not name:
            return
        team.name = name
        self.controller.rename_team(team_id, name)
        self.game.teams_changed.emit()
        self._refresh()

    def _on_remove_team(self, team_id: str):
        if not self._can_edit_roster():
            return
        team = self.session.teams_by_id().get(team_id)
        if team is None:
            return
        if len(self.session.teams) <= 1:
            QMessageBox.information(
                self, "Cannot remove", "A session needs at least one team."
            )
            return
        if (
            QMessageBox.question(
                self,
                "Remove team",
                f"Remove “{team.name}” and disconnect its phones?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.controller.remove_team(team_id)
        self.session.teams[:] = [t for t in self.session.teams if t.id != team_id]
        self.game.forget_team(team_id)
        self.game.teams_changed.emit()
        self._refresh()

    def _adjust_score(self, team_id: str, sign: int):
        self.game.adjust_score(team_id, sign * self._delta_spin.value())
        self._refresh()

    def _on_toggle_captain(self, device):
        self.controller.set_captain(device, not device.captain)
        self.game.devices_changed.emit()
        self._refresh()

    def _on_kick_device(self, device):
        self.controller.kick(device)
        self.game.handle_device_kicked(device.id)
        self.game.devices_changed.emit()
        self._refresh()

    def _on_move_device(self, device, team_id: str):
        if team_id:
            self.controller.move_device(device, team_id)
            self.game.devices_changed.emit()
        self._refresh()

    # ------------------------------------------------------------------
    # refresh / rendering
    # ------------------------------------------------------------------

    def _refresh(self):
        self._refresh_header()
        self._refresh_clue()
        self._refresh_final()
        self._refresh_controls()
        self._refresh_flow()
        self._rebuild_teams()
        self._update_team_scores()

    def _refresh_flow(self):
        g = self.game
        stages = g.flow_stages()
        current = g.current_stage_id()
        combo_sig = (
            tuple((sid, label) for sid, label in stages),
            current,
            tuple(board.name for board in g.board_order),
        )
        if combo_sig != self._flow_combo_sig:
            self._flow_combo_sig = combo_sig
            self._stage_combo.blockSignals(True)
            self._stage_combo.clear()
            for number, (stage_id, label) in enumerate(stages, start=1):
                label_text = f"{number}. {label}"
                if theme.is_fusion():
                    if stage_id.startswith("board:"):
                        board_id = stage_id.split(":", 1)[1]
                        boards = list(g.board_order)
                        try:
                            board_idx = next(
                                i
                                for i, b in enumerate(boards)
                                if b.id == board_id
                            )
                        except StopIteration:
                            board_idx = 0
                        board = boards[board_idx] if boards else None
                        name = board.name if board is not None else ""
                        label_text = (
                            f"Board {board_idx + 1} of {len(boards)} - {name}"
                            if name
                            else f"Board {board_idx + 1} of {len(boards)}"
                        )
                    elif stage_id.startswith("onboarding:"):
                        label_text = f"Intro - {label}"
                    elif stage_id == "final":
                        label_text = "Final Question"
                    else:
                        label_text = label
                self._stage_combo.addItem(label_text, stage_id)
            self._stage_combo.setCurrentIndex(
                self._stage_combo.findData(current)
            )
            self._stage_combo.blockSignals(False)
        index = self._stage_combo.findData(current)
        if index < 0 and stages:
            index = 0
        if self._stage_combo.currentIndex() != index:
            self._stage_combo.blockSignals(True)
            self._stage_combo.setCurrentIndex(index)
            self._stage_combo.blockSignals(False)
        usable = (
            bool(stages)
            and g.phase is not Phase.FINISHED
            and not getattr(g, "buzzer_test_active", False)
            and not (
                g.phase is Phase.FINAL
                and getattr(g, "_review_started", False)
            )
        )
        self._stage_combo.setEnabled(usable)
        prev_enabled = usable and index > 0
        self._prev_btn.setEnabled(prev_enabled)
        next_enabled = usable and 0 <= index < len(stages) - 1
        self._next_btn.setEnabled(next_enabled)
        if theme.is_fusion():
            prev_tint = theme.INK if prev_enabled else theme.DISABLED
            next_tint = theme.INK if next_enabled else theme.DISABLED
        else:
            prev_tint = "#f7e5c5" if prev_enabled else theme.DISABLED
            next_tint = "#1a1427" if next_enabled else theme.DISABLED
        self._prev_btn.setIcon(get_icon("back", prev_tint))
        self._next_btn.setIcon(get_icon("next", next_tint))

    def _refresh_header(self):
        g = self.game
        self._title_label.setText(f"Host - {self.session.name}")
        parts = []
        if g.phase is Phase.ONBOARDING:
            from jparty.game import ONBOARDING_LABELS, ONBOARDING_PAGES

            idx = max(
                0,
                min(
                    int(getattr(g, "onboarding_index", 0)),
                    len(ONBOARDING_PAGES) - 1,
                ),
            )
            parts.append(f"Onboarding: {ONBOARDING_LABELS[ONBOARDING_PAGES[idx]]}")
        elif g.phase is Phase.PLAYING and getattr(g, "buzzer_test_active", False):
            parts.append("Buzzer test")
        elif g.phase is Phase.PLAYING and g.board_order:
            parts.append(
                f"Board {min(g.board_index + 1, len(g.board_order))} of {len(g.board_order)}"
            )
            board = g.current_board
            if board is not None:
                parts.append(board.name)
        elif g.phase is Phase.FINAL:
            parts.append("Final Question")
        elif g.phase is Phase.FINISHED:
            parts.append("Finished")
        self._board_label.setText(" · ".join(parts))

    def _category_name(self, question) -> str:
        board = self.game.current_board
        if board is None or question is None:
            return ""
        for category in board.categories:
            if question in category.questions:
                return category.name
        return ""

    def _hide_boost_controls(self):
        for widget in self._boost_row_widgets:
            widget.setVisible(False)
            if hasattr(widget, "setEnabled"):
                widget.setEnabled(False)

    def _refresh_clue(self):
        g = self.game
        q = g.current_question
        playing = g.phase is Phase.PLAYING

        testing = playing and bool(getattr(g, "buzzer_test_active", False))
        if testing:
            # Keep only the note bar visible during a buzzer test; there is no
            # current question, so hide its empty card and unused buttons.
            self._clue_group.hide()
            self._read_btn.hide()
            self._reset_buzz_btn.hide()
            self._sync_context_bar_visibility()
            return
        self._clue_group.show()
        if g.phase in (Phase.FINAL, Phase.FINISHED):
            self._refresh_final_question_box(g)
            return
        self._show_final_question_btn.hide()
        self._start_review_btn.hide()
        self._fj_next_btn.hide()
        self._close_btn.setVisible(True)
        self._reveal_btn.setVisible(True)
        self._correct_btn.setVisible(True)
        self._wrong_btn.setVisible(True)

        if q is None:
            self._clue_meta.setText("No question open.")
            self._clue_text.setText("")
            self._answer_label.setText("")
            self._clue_status.setText("")
            self._clue_text.hide()
            self._answer_label.hide()
            self._clue_status.hide()
        else:
            self._clue_text.show()
            self._answer_label.show()
            self._clue_status.show()
            cat = self._category_name(q)
            meta = [str(q.value), q.type]
            if cat:
                meta.insert(0, cat)
            if q.boost:
                meta.append("Boost")
            self._clue_meta.setText(" · ".join(meta))
            language = getattr(g, "host_language", "en")
            self._clue_text.setText(
                localized_text(q, "question", language)
            )
            self._answer_label.setText(
                localized_text(q, "answer", language)
            )
            self._clue_status.setText(self._clue_status_text(g, q))
        self._style_clue_status()

        is_boost = (
            q is not None and q.boost and playing and not g._boost_cancelled
        )
        show_read = (
            q is not None
            and playing
            and q.type == "text"
            and not is_boost
            and not g.answer_revealed
            and not g.read_confirmed
        )
        self._read_btn.setVisible(show_read)
        self._read_btn.setEnabled(show_read)
        self._read_btn.setText("Question read")
        self._read_btn.setToolTip(
            "Confirm the question has been read aloud (or press Space)"
        )
        show_reset_buzz = (
            q is not None
            and playing
            and not g.answered
            and g.buzz_team_id is not None
            and not (q.boost and not g._boost_cancelled)
        )
        self._reset_buzz_btn.setVisible(show_reset_buzz)
        self._reset_buzz_btn.setEnabled(show_reset_buzz)
        self._sync_context_bar_visibility()

        can_judge = (
            q is not None
            and g.buzz_team_id is not None
            and not g.answered
            and (not q.boost or g._boost_cancelled or g.boost_question_revealed)
        )
        self._correct_btn.setEnabled(can_judge)
        self._wrong_btn.setEnabled(can_judge)
        self._close_btn.setEnabled(q is not None)
        self._reveal_btn.setEnabled(
            q is not None and not g.answer_revealed and g.question_visible
        )

        for widget in self._boost_row_widgets:
            widget.setVisible(is_boost)
        if not is_boost:
            self._boost_assign_btn.setEnabled(False)
            self._reveal_question_btn.setEnabled(False)
            self._boost_cancel_btn.setEnabled(False)
        if is_boost:
            self._populate_boost_combo()
            self._boost_combo.setEnabled(g.boost_team_id is None)
            self._boost_assign_btn.setEnabled(
                g.boost_team_id is None
                and g.buzz_team_id is None
                and not g.answered
                and not g.answer_revealed
                and self._boost_combo.count() > 0
            )
            self._reveal_question_btn.setVisible(
                not g.boost_question_revealed and not g.answer_revealed
            )
            self._reveal_question_btn.setEnabled(
                g.active_wager is not None
                and g.buzz_team_id is not None
                and not g.boost_question_revealed
                and not g.answered
            )
            self._boost_cancel_btn.setEnabled(
                g.buzz_team_id is None and not g.answered
            )

    def _refresh_final_question_box(self, g):
        phase = g.phase
        fj = getattr(self.session, "final_jeopardy", None)
        if fj is not None:
            self._clue_meta.setText(f"Final Question · {fj.category}")
        else:
            self._clue_meta.setText("Final Question")
        revealed = bool(getattr(g, "final_question_revealed", False))
        if phase is Phase.FINAL and revealed and fj is not None:
            language = getattr(g, "host_language", "en")
            self._clue_text.setText(
                localized_text(fj, "question", language)
            )
            self._answer_label.setText(
                localized_text(fj, "answer", language)
            )
            self._clue_text.show()
            self._answer_label.show()
        else:
            self._clue_text.setText("")
            self._answer_label.setText("")
            self._clue_text.hide()
            self._answer_label.hide()
        self._clue_status.setText(
            _soft_wrap_text(self._final_status_text(g))
        )
        self._style_clue_status()
        self._clue_status.show()
        reviewing = phase is Phase.FINAL and getattr(g, "_review_started", False)
        can_judge_fj = (
            reviewing
            and self._fj_current is not None
            and not self._fj_pending_judged
        )
        self._correct_btn.setEnabled(can_judge_fj)
        self._wrong_btn.setEnabled(can_judge_fj)
        self._close_btn.setEnabled(False)
        self._reveal_btn.setEnabled(False)
        self._close_btn.setVisible(False)
        self._reveal_btn.setVisible(False)
        judge_buttons_visible = reviewing and not self._fj_pending_judged
        self._correct_btn.setVisible(judge_buttons_visible)
        self._wrong_btn.setVisible(judge_buttons_visible)
        self._read_btn.hide()
        self._read_btn.setEnabled(False)
        self._reset_buzz_btn.hide()
        self._reset_buzz_btn.setEnabled(False)
        wager_stage = (
            phase is Phase.FINAL
            and not getattr(g, "_review_started", False)
            and not revealed
        )
        answer_stage = (
            phase is Phase.FINAL
            and not getattr(g, "_review_started", False)
            and revealed
        )
        self._show_final_question_btn.setVisible(wager_stage)
        self._show_final_question_btn.setEnabled(
            wager_stage and g.all_final_wagers_in()
        )
        self._start_review_btn.setVisible(answer_stage)
        self._start_review_btn.setEnabled(answer_stage)
        self._fj_next_btn.setVisible(reviewing)
        self._fj_next_btn.setEnabled(reviewing and self._fj_pending_judged)
        self._hide_boost_controls()

    def _final_status_text(self, g):
        if g.phase is Phase.FINAL:
            if not getattr(g, "_review_started", False):
                if getattr(g, "final_question_revealed", False):
                    got = len(g.fj_submissions)
                    verb = "answered"
                else:
                    got = len(g.fj_wagers)
                    verb = "wagered"
                if theme.is_fusion():
                    return (
                        f"{got} / {len(self.session.teams)} {verb}"
                    )
                return f"{got}/{len(self.session.teams)} {verb}"
            if self._fj_current is not None:
                cur = self._fj_current
                text = (
                    f"[{cur['index'] + 1}/{cur['total']}] {cur['team_name']}\n"
                    f"Wager: {cur['wager']}\n"
                    f"Answer: {cur['answer']}"
                )
                if self._fj_pending_judged and self._fj_last_judged is not None:
                    ok = self._fj_last_judged[0]
                    text += "\nCorrect" if ok else "\nWrong"
                return text
            return "Reviewing…"
        payload = self._finished_payload or {}
        winners = payload.get("winners") or []
        names = [g.team_name(tid) for tid in winners]
        if payload.get("tie"):
            return "Tie: " + ", ".join(names) if names else "Finished."
        if names:
            return f"Winner: {names[0]}"
        return "Finished."

    def _style_clue_status(self):
        if not theme.is_fusion():
            return
        text = self._clue_status.text()
        if text == "Buzzers open.":
            bg = theme.MINT
        elif text == "Buzzers closed.":
            bg = theme.CREAM
        elif "Question read" in text or "reading was confirmed" in text:
            bg = theme.YELLOW
        else:
            bg = theme.PAPER
        style = (
            f"background: {bg}; color: {theme.INK}; border: 3px solid {theme.INK};"
            f" padding: 4px 10px; font-weight: 700;"
        )
        if style != self._clue_status_style:
            self._clue_status_style = style
            self._clue_status.setStyleSheet(style)
            sync = getattr(self._clue_status, "_sync_height", None)
            if callable(sync):
                sync()

    def _clue_status_text(self, g, q) -> str:
        if g.last_judgment is True:
            return "Correct"
        if g.last_judgment is False:
            if g.awaiting_rebuzz:
                return (
                    "Wrong - other teams can still buzz."
                    if self.controller.buzz_open
                    else "Wrong - press Open buzzers for other teams."
                )
            if g.answer_revealed:
                return "Wrong - answer shown."
            return "Wrong - press Show answer or Close question."
        if g.answer_revealed:
            return "Answer shown."
        if g.answered:
            if g.last_judgment is None:
                return "No teams left - press Show answer or Close question."
            return "Judged."
        if (
            q.boost
            and not g._boost_cancelled
            and g.active_wager is not None
            and not g.boost_question_revealed
        ):
            name = g.team_name(g.boost_team_id) if g.boost_team_id else "Team"
            if g.buzz_team_id is None:
                return (
                    f"Boost wager {g.active_wager} by {name} - press Cancel boost "
                    "or Close question."
                )
            return (
                f"Boost wager {g.active_wager} by {name} - press Reveal question."
            )
        if g.pending_buzz is not None:
            name = getattr(g.pending_buzz, "name", "A player")
            return (
                f"{name} buzzed before the question was fully read - judge "
                "Correct/Wrong, or press Question read or Space."
            )
        if not g.read_confirmed:
            return (
                "Read the question - press Question read or Space when done."
            )
        if g.buzz_team_id is not None:
            text = f"{g.team_name(g.buzz_team_id)} buzzed ({g.buzz_device_name})."
            if g.active_wager is not None:
                text += f" Boost wager: {g.active_wager}."
            return text
        if q.boost and not g._boost_cancelled:
            if g.boost_team_id is None:
                return "Boost - assign to a team."
            name = g.team_name(g.boost_team_id)
            if g.active_wager is None:
                return f"Boost assigned to {name} - waiting for wager."
            return f"Boost wager {g.active_wager} by {name}."
        if self.controller.buzz_open:
            return "Buzzers open."
        return "Buzzers closed."

    def _populate_boost_combo(self):
        current = self._boost_combo.currentData()
        teams = list(self.session.teams)
        entries = [(t.id, t.name) for t in teams]
        existing = [
            (self._boost_combo.itemData(i), self._boost_combo.itemText(i))
            for i in range(self._boost_combo.count())
        ]
        if existing != entries:
            self._boost_combo.blockSignals(True)
            self._boost_combo.clear()
            for team in teams:
                self._boost_combo.addItem(team.name, team.id)
            ids = [t.id for t in teams]
            if current in ids:
                self._boost_combo.setCurrentIndex(ids.index(current))
            self._boost_combo.blockSignals(False)

    def _refresh_final(self):
        g = self.game
        self._reset_btn.setEnabled(
            g.phase is not Phase.LOBBY or bool(g.board_order)
        )

    def _refresh_controls(self):
        g = self.game
        running = self.tunnel.is_running()
        self._tunnel_btn.setText("Stop tunnel" if running else "Start tunnel")
        self._tunnel_btn.setIcon(get_icon("stop" if running else "play"))
        q = g.current_question
        testing = bool(getattr(g, "buzzer_test_active", False))
        self._test_buzzers_btn.setText(
            "Stop test" if testing else "Test buzzers"
        )
        self._test_buzzers_btn.setIcon(
            get_icon("stop", "#1a1427") if testing else get_icon("buzzer")
        )
        if self._test_buzzers_btn.property("active") != testing:
            self._test_buzzers_btn.setProperty("active", testing)
            style = self._test_buzzers_btn.style()
            if style is not None:
                style.unpolish(self._test_buzzers_btn)
                style.polish(self._test_buzzers_btn)
            self._test_buzzers_btn.update()
        if testing:
            test_tip = "Stop the buzzer test and return to the current board"
        elif g.phase is not Phase.PLAYING:
            test_tip = "Test buzzers is available during board play between questions"
        elif q is not None:
            test_tip = "Close the current question before testing buzzers"
        else:
            test_tip = (
                "Temporarily show the buzzer test page (all phones can buzz "
                "repeatedly) and return to the current board"
            )
        self._test_buzzers_btn.setToolTip(test_tip)
        self._test_buzzers_btn.setEnabled(
            testing
            or (
                g.phase is Phase.PLAYING
                and q is None
            )
        )
        self._qr_btn.setEnabled(
            g.phase in (Phase.PLAYING, Phase.ONBOARDING)
            and q is None
            and not testing
        )
        self._qr_btn.setText(
            "Hide join QR" if g.join_screen_requested else "Show join QR"
        )
        self._buzzer_btn.setEnabled(
            g.phase is Phase.PLAYING
            and not testing
            and getattr(g, "pending_buzz", None) is None
        )
        self._buzzer_btn.setText(
            "Open buzzers"
            if testing or not self.controller.buzz_open
            else "Close buzzers"
        )
        self._buzzer_btn.setVisible(
            g.phase not in (Phase.FINAL, Phase.FINISHED)
        )
        self._settings_btn.setEnabled(
            g.phase is Phase.PLAYING and q is None and not testing
        )
        is_spotify = q is not None and getattr(q, "type", None) == "spotify"
        is_effect = q is not None and getattr(q, "type", None) in (
            "pixel_image",
            "zoom_image",
        )
        visible = g.question_visible if q is not None else False
        media_ready = getattr(g.media, "controls_available", None)
        if media_ready is None:
            # Lightweight test doubles only expose ``has_media``.
            media_ready = bool(getattr(g.media, "has_media", False))
        media_controls = q is not None and bool(media_ready) and visible
        has_transport = media_controls and not is_spotify
        show_speed = has_transport and is_effect
        show_spotify = (
            is_spotify and visible and g.buzz_team_id is None
        )
        self._pause_btn.setVisible(media_controls)
        self._stop_btn.setVisible(has_transport)
        self._replay_btn.setVisible(has_transport)
        self._speed_btn.setVisible(show_speed)
        self._spotify_btn.setVisible(show_spotify)
        self._pause_btn.setEnabled(media_controls)
        self._stop_btn.setEnabled(has_transport)
        self._replay_btn.setEnabled(has_transport)
        self._speed_btn.setEnabled(show_speed)
        self._spotify_btn.setEnabled(show_spotify)
        self._sync_context_bar_visibility()
        paused = g.media.paused
        self._pause_btn.setText("Resume" if paused else "Pause")
        self._pause_btn.setToolTip("Resume media" if paused else "Pause media")
        self._pause_btn.setIcon(get_icon("play" if paused else "pause"))
        speed = getattr(g.media, "effect_speed", 1)
        if speed not in (1, 2, 3):
            speed = 1
        next_speed = 1 if speed == 3 else speed + 1
        self._speed_btn.setIcon(get_icon(f"speed_{speed}"))
        self._speed_btn.setToolTip(
            f"Image effect speed {speed}x (click for {next_speed}x)"
        )
        self._speed_btn.setAccessibleName(f"Image effect speed {speed}x")

    # ---- team cards ------------------------------------------------------

    def _teams_signature(self):
        g = self.game
        with self.controller._lock:
            devices = tuple(
                sorted(
                    (
                        d.id,
                        d.name,
                        d.team_id,
                        d.captain,
                        d.ws is not None,
                        d.kicked,
                    )
                    for d in self.controller.devices.values()
                )
            )
        teams = tuple((t.id, t.name) for t in self.session.teams)
        phase = g.phase.value
        return teams, devices, phase

    def _team_stat_text(self, team_id: str) -> str:
        if self.game.phase is Phase.ONBOARDING:
            count = int(self.game.buzzer_test_counts.get(team_id, 0))
            return f"{count} buzz" if count == 1 else f"{count} buzzes"
        return format_score(self.game.scores.get(team_id, 0))

    def _team_stat_tooltip(self, team_id: str) -> str:
        if self.game.phase is Phase.ONBOARDING:
            count = int(self.game.buzzer_test_counts.get(team_id, 0))
            return f"Buzzer test buzzes: {count}"
        return "Score"

    def _update_team_scores(self):
        for team_id, label in self._team_score_labels.items():
            text = self._team_stat_text(team_id)
            if label.text() != text:
                label.setText(text)
            tooltip = self._team_stat_tooltip(team_id)
            if label.toolTip() != tooltip:
                label.setToolTip(tooltip)

    def _rebuild_teams(self):
        sig = self._teams_signature()
        # Always keep the combo in sync even if the cards didn't change
        if sig == self._team_sig:
            return
        self._team_sig = sig
        self._delta_buttons = []
        self._team_score_labels = {}

        layout = self._teams_layout
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Hide immediately so replaced team cards cannot ghost through
                # the gaps while deleteLater waits for the event loop.
                widget.hide()
                widget.deleteLater()

        g = self.game
        can_adjust = g.phase is Phase.PLAYING
        can_edit_roster = self._can_edit_roster()
        teams = list(self.session.teams)
        assigned_ids = {team.id for team in teams}
        with self.controller._lock:
            known = list(self.controller.devices.values())
        by_team: dict[str, list] = {}
        for d in known:
            if d.kicked:
                continue
            by_team.setdefault(d.team_id, []).append(d)
        for team in teams:
            devices = sorted(
                by_team.get(team.id, []), key=lambda d: d.name.lower()
            )
            layout.addWidget(
                self._make_team_card(team, devices, can_adjust, can_edit_roster)
            )

        strays = sorted(
            (d for d in known if not d.kicked and d.team_id not in assigned_ids),
            key=lambda d: d.name.lower(),
        )
        if strays:
            layout.addWidget(self._make_strays_card(strays))
        layout.addStretch(1)

        self._delta_spin.setEnabled(can_adjust)
        self._add_team_btn.setEnabled(can_edit_roster)
        self._add_team_edit.setEnabled(can_edit_roster)
        self._update_delta_labels()

    def _make_team_card(
        self, team: Team, devices: list, can_adjust: bool, can_edit_roster: bool = True
    ) -> QFrame:
        if theme.is_fusion():
            try:
                team_idx = list(self.session.teams).index(team)
            except ValueError:
                team_idx = 0
            colors = theme.TEAM_COLORS or ["#FFD23F", "#FF5252", "#2196F3"]
            card = _FusionHostTeamCard(colors[team_idx % len(colors)])
        else:
            card = QFrame()
            card.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(card)
        if theme.is_fusion():
            lay.setContentsMargins(22, 10, 8, 12)
            lay.setSpacing(5)
        else:
            lay.setContentsMargins(8, 6, 8, 6)
            lay.setSpacing(4)

        top_row = QHBoxLayout()
        if theme.is_fusion():
            name_lbl = _bold(ElidedLabel(team.name))
            name_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            name_lbl.setToolTip(team.name)
        else:
            name_lbl = _bold(QLabel(team.name))
            name_lbl.setTextFormat(Qt.TextFormat.PlainText)
            name_lbl.setWordWrap(True)
            name_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
        top_row.addWidget(name_lbl, 1)
        score_lbl = _bold(QLabel(self._team_stat_text(team.id)))
        score_lbl.setToolTip(self._team_stat_tooltip(team.id))
        if theme.is_fusion():
            score_lbl.setStyleSheet(
                f"font-size: 20px; font-weight: 700; background: #FFFFFF; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; padding: 2px 10px;"
            )
        else:
            score_lbl.setStyleSheet("font-size: 20px;")
        self._team_score_labels[team.id] = score_lbl
        top_row.addWidget(score_lbl)
        lay.addLayout(top_row)

        minus_btn = _icon(QPushButton(), "minus", 14)
        minus_btn.setToolTip("Deduct the adjustment amount")
        minus_btn.clicked.connect(
            lambda _=False, tid=team.id: self._adjust_score(tid, -1)
        )
        plus_btn = _icon(QPushButton(), "plus", 14)
        plus_btn.setToolTip("Add the adjustment amount")
        plus_btn.clicked.connect(
            lambda _=False, tid=team.id: self._adjust_score(tid, 1)
        )
        self._delta_buttons.extend([(minus_btn, -1), (plus_btn, 1)])

        minus_btn.setEnabled(can_adjust)
        plus_btn.setEnabled(can_adjust)

        rename_btn = _icon(QPushButton("Rename"), "edit")
        rename_btn.setEnabled(can_edit_roster)
        rename_btn.clicked.connect(
            lambda _=False, tid=team.id: self._on_rename_team(tid)
        )
        remove_btn = _icon(QPushButton("Remove"), "remove")
        remove_btn.setEnabled(can_edit_roster)
        remove_btn.clicked.connect(
            lambda _=False, tid=team.id: self._on_remove_team(tid)
        )
        if theme.is_fusion():
            remove_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.CORAL}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #FF7B7B; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )
        if theme.is_fusion():
            row = QHBoxLayout()
            row.setSpacing(4)
            for stepper in (minus_btn, plus_btn):
                stepper.setProperty("compact", True)
                stepper.setFixedWidth(44)
                row.addWidget(stepper)
            for wide_btn in (rename_btn, remove_btn):
                wide_btn.setProperty("compact", True)
                row.addWidget(wide_btn, 1)
            lay.addLayout(row)
        else:
            add_balanced_button_row(
                lay, minus_btn, plus_btn, rename_btn, remove_btn, spacing=4
            )

        if devices:
            for dev in devices:
                lay.addLayout(self._make_device_row(dev, compact=False))
        else:
            empty = QLabel("No phones connected.")
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"color: {theme.MUTED}; font-style: italic;"
                if theme.is_fusion()
                else "color: #8f86b8; font-style: italic;"
            )
            lay.addWidget(empty)
        return card

    def _make_device_row(self, device, compact: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        online = device.ws is not None
        if theme.is_fusion():
            swatch = QLabel()
            swatch.setFixedSize(12, 12)
            swatch.setStyleSheet(
                f"background: {theme.MINT if online else theme.CREAM};"
                f" border: 2px solid {theme.INK};"
            )
            row.addWidget(swatch, 0, Qt.AlignmentFlag.AlignVCenter)
        if theme.is_fusion():
            label_text = device.name + (" (captain)" if device.captain else "")
            status_lbl = ElidedLabel(label_text)
            status_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            status_lbl.setToolTip(
                f"{label_text} - {'online' if online else 'offline'}"
            )
            status_lbl.setStyleSheet(
                f"color: {theme.INK if online else theme.MUTED};"
                f" font-size: 15px; font-weight: 700;"
            )
        else:
            label_text = (
                f"{'\u25cf' if online else '\u25cb'} {device.name}"
                + (" (captain)" if device.captain else "")
            )
            status_lbl = QLabel(label_text)
            status_lbl.setTextFormat(Qt.TextFormat.PlainText)
            status_lbl.setToolTip("online" if online else "offline")
            status_lbl.setWordWrap(True)
            status_lbl.setStyleSheet(
                "color: #7be08a;" if online else "color: #8f86b8;"
            )
        row.addWidget(status_lbl, 1)

        if compact:
            combo = QComboBox()
            for team in self.session.teams:
                combo.addItem(team.name, team.id)
            combo.setCurrentIndex(-1)
            combo.setPlaceholderText("Move to…")
            combo.activated.connect(
                lambda idx, d=device, c=combo: self._on_move_device(
                    d, c.itemData(idx)
                )
            )
            row.addWidget(combo)

        cap_btn = _icon(QPushButton("Captain" if device.captain else "Make captain"), "star", 14)
        cap_btn.setEnabled(online)
        if theme.is_fusion():
            cap_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.YELLOW}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #FFE07A; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )
        cap_btn.clicked.connect(
            lambda _=False, d=device: self._on_toggle_captain(d)
        )
        row.addWidget(cap_btn)

        kick_btn = _icon(QPushButton("Kick"), "kick", 14)
        kick_btn.clicked.connect(lambda _=False, d=device: self._on_kick_device(d))
        row.addWidget(kick_btn)
        return row

    def _make_strays_card(self, devices) -> QFrame:
        card = QFrame()
        card.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        lay.addWidget(_bold(QLabel(f"Unassigned phones ({len(devices)})")))
        for dev in devices:
            lay.addLayout(self._make_device_row(dev, compact=True))
        return card

    def _update_delta_labels(self, *_args):
        delta = self._delta_spin.value()
        for btn, sign in self._delta_buttons:
            btn.setText("")
            btn.setToolTip(f"-{delta}" if sign < 0 else f"+{delta}")
