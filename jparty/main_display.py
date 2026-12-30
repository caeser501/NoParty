"""Top-level windows.

* :class:`DisplayWindow` - the player-facing display (second monitor when
  available): welcome/lobby QR screen, board, question stage and Final
  Jeopardy. It owns no controls, only the shared ``game.media`` widget.
* :class:`HostWindow` - the host laptop window: lobby session setup, the
  clickable host board and the :class:`ModeratorPanel` side panel.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.board_widget import BoardWidget
from jparty.final_display import FinalDisplay
from jparty.game import Phase
from jparty.icons import get_icon
from jparty.moderator import ModeratorPanel
from jparty.onboarding import (
    OnboardingBasicsPage,
    OnboardingBuzzerPage,
    OnboardingReadyPage,
    OnboardingStartPage,
)
from jparty.question_widget import QuestionWidget
from jparty.scoreboard import ScoreBoard
from jparty.transitions import AnimatedStackedWidget
from jparty.welcome_widget import SessionSetupWidget, WelcomeScreen


class DisplayWindow(QMainWindow):
    """Full-screen player display."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle("NoParty - Display")
        self._board_ref = None
        self._ui_scale = 0.0

        root = QWidget(self)
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        # Allow windowed (single-screen) resizing down to 720p even when a
        # multi-team scorecard wraps. QLayout's automatic minimum-size hint
        # would otherwise pin the window above screen height.
        self.setMinimumSize(960, 540)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.stack = AnimatedStackedWidget(root)
        outer.addWidget(self.stack, 1)

        # pages
        self.welcome = WelcomeScreen(game)
        self.board_widget = BoardWidget(game, host=False)
        self.question_widget = QuestionWidget(game)
        self.final_display = FinalDisplay(game)
        self.onboarding_pages = [
            OnboardingStartPage(game),
            OnboardingBasicsPage(game),
            OnboardingBuzzerPage(game),
            OnboardingReadyPage(game),
        ]
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.board_widget)
        self.stack.addWidget(self.question_widget)
        self.stack.addWidget(self.final_display)
        for page in self.onboarding_pages:
            self.stack.addWidget(page)

        self.scoreboard = ScoreBoard(game, root)
        outer.addWidget(self.scoreboard)

        # signals
        game.phase_changed.connect(lambda *_: self.sync())
        game.session_changed.connect(lambda *_: self.sync())
        game.teams_changed.connect(lambda *_: self.sync())
        game.join_screen_changed.connect(self.sync)
        game.question_selected.connect(self._on_question_selected)
        game.question_closed.connect(self._on_question_closed)
        game.board_finished.connect(lambda *_: self.sync())
        game.game_finished.connect(lambda *_: self.sync())
        game.fj_review_team.connect(lambda *_: self.sync())
        game.stage_changed.connect(self.sync)

        self.sync()
        self._apply_display_scale()

    def _apply_display_scale(self):
        width = max(1, self.width())
        height = max(1, self.height())
        # Track both axes so narrow windowed displays scale the board down
        # instead of letting fixed-size rows clip at the edges.
        scale = max(0.55, min(1.45, min(width / 1920.0, height / 1080.0)))
        if abs(scale - self._ui_scale) < 0.005:
            return
        self._ui_scale = scale
        for widget in (
            self.board_widget,
            self.question_widget,
            self.scoreboard,
            self.welcome,
            self.final_display,
            *self.onboarding_pages,
        ):
            widget.set_scale(scale)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_display_scale()

    # ------------------------------------------------------------------
    # navigation
    # ------------------------------------------------------------------

    @property
    def current_page(self) -> str:
        widget = self.stack.currentWidget()
        if widget is self.welcome:
            return "welcome"
        if widget is self.board_widget:
            return "board"
        if widget is self.question_widget:
            return "question"
        if widget is self.final_display:
            return "final"
        if widget in self.onboarding_pages:
            return "onboarding"
        return "unknown"

    def _transition_direction(self, default: int = 1) -> int:
        direction = int(getattr(self.game, "nav_direction", 0) or 0)
        return direction if direction != 0 else default

    def _show_page(self, page, direction: int | None = None):
        if self.stack.currentWidget() is page:
            return
        if direction is None:
            direction = self._transition_direction(1)
        self.stack.transition_to(page, direction=direction)

    def sync(self):
        g = self.game
        phase = g.phase
        join_shown = bool(
            getattr(g, "join_screen_requested", False)
            and g.current_question is None
        )
        self.scoreboard.setVisible(
            phase is not Phase.LOBBY
            and phase is not Phase.ONBOARDING
            and phase is not Phase.FINISHED
            and not join_shown
            and not getattr(g, "buzzer_test_active", False)
        )

        if phase is Phase.LOBBY:
            self._clear_board()
            self.welcome.refresh()
            self._show_page(self.welcome, direction=-1)
            return
        if join_shown:
            # Host asked to show the join QR again (onboarding / board view).
            self.welcome.refresh()
            self._show_page(self.welcome, direction=-1)
            return
        if phase is Phase.ONBOARDING:
            self._clear_board()
            index = max(
                0, min(int(getattr(g, "onboarding_index", 0)), len(self.onboarding_pages) - 1)
            )
            page = self.onboarding_pages[index]
            if hasattr(page, "refresh"):
                page.refresh()
            self._show_page(page, direction=self._transition_direction(1))
            return
        if phase is Phase.PLAYING:
            if getattr(g, "buzzer_test_active", False):
                page = self.onboarding_pages[2]
                if hasattr(page, "refresh"):
                    page.refresh()
                self._show_page(
                    page,
                    direction=self._transition_direction(
                        1 if getattr(g, "nav_direction", 0) == 1 else -1
                    ),
                )
                return
            if g.current_question is not None:
                self.question_widget.refresh()
                self._show_page(self.question_widget, direction=1)
            else:
                self._sync_board()
                self._show_page(
                    self.board_widget, direction=self._transition_direction(1)
                )
            return
        # FINAL / FINISHED
        self.final_display.refresh()
        self._show_page(
            self.final_display, direction=self._transition_direction(1)
        )

    def _on_question_selected(self, question, board):
        start_global = None
        card = self.board_widget.card_for_question(question)
        if card is not None and card.isVisible():
            start_global = QRect(
                card.mapToGlobal(QPoint(0, 0)), card.size()
            )
        self.question_widget.refresh()
        self._show_page(self.question_widget, direction=1)
        if start_global is not None:
            self.question_widget.start_question_animation(start_global)

    def _on_question_closed(self):
        if self.game.phase is not Phase.PLAYING:
            self.sync()
            return
        self._sync_board()
        self._show_page(self.board_widget, direction=-1)

    def _sync_board(self):
        board = self.game.current_board
        if board is None:
            self._clear_board()
            return
        if self._board_ref is not board:
            self._board_ref = board
            self.board_widget.load_board(board)
        else:
            self.board_widget.refresh()

    def _clear_board(self):
        if self._board_ref is not None or self.board_widget._board is not None:
            self._board_ref = None
            self.board_widget.clear()

    # ------------------------------------------------------------------
    # placement
    # ------------------------------------------------------------------

    def show_for_screens(self, fullscreen: bool = True, screen_index: int = 1):
        """Show fullscreen on ``screen_index`` (falling back to primary) or
        as a normal resizable window in single-screen mode."""
        if not fullscreen:
            self.resize(1280, 800)
            self.show()
            return
        screens = QGuiApplication.screens()
        if 0 <= screen_index < len(screens):
            screen = screens[screen_index]
        else:
            screen = QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()


class HostWindow(QMainWindow):
    """Host laptop window: lobby/board on the left, moderator panel right."""

    closing = pyqtSignal()

    def __init__(self, game, controller=None, parent=None):
        super().__init__(parent)
        self.game = game
        self.controller = controller if controller is not None else game.controller
        self.setWindowTitle("NoParty - Host")
        self.setMinimumSize(1080, 640)
        self.resize(1500, 950)
        self._board_ref = None
        self._last_sync_phase = None

        root = QWidget(self)
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        if theme.is_fusion():
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setSpacing(0)
        else:
            outer.setContentsMargins(14, 10, 14, 12)
            outer.setSpacing(8)

        self.host_header = QLabel("")
        self.host_header.setTextFormat(Qt.TextFormat.PlainText)
        self.host_header.setObjectName("hostHeader")
        self.host_header.setFont(theme.display_font(24))
        self.host_header.setWordWrap(True)
        self.host_header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.host_header.hide()
        outer.addWidget(self.host_header, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, root)
        outer.addWidget(self.splitter, 1)

        # ---- left: lobby setup OR host board ----------------------------
        self.stack = AnimatedStackedWidget(self.splitter)
        self.setup = SessionSetupWidget(game)
        self.board_page = QWidget()
        board_lay = QVBoxLayout(self.board_page)
        board_lay.setContentsMargins(0, 0, 0, 0)
        board_lay.setSpacing(0 if theme.is_fusion() else 4)
        self.header_label = QLabel("")
        self.header_label.setTextFormat(Qt.TextFormat.PlainText)
        self.header_label.setObjectName("boardTitle")
        self.header_label.setWordWrap(True)
        board_lay.addWidget(self.header_label)
        self.header_label.hide()

        # Board-complete / Final Question advance banner (host-driven).
        self.advance_bar = QFrame()
        self.advance_bar.setObjectName("advanceBar")
        adv_lay = QHBoxLayout(self.advance_bar)
        adv_lay.setContentsMargins(12, 8, 12, 8)
        self.advance_label = QLabel("")
        self.advance_label.setObjectName("advanceLabel")
        adv_lay.addWidget(self.advance_label, 1)
        self.advance_btn = QPushButton("Next board")
        self.advance_btn.setObjectName("primaryButton")
        self.advance_btn.setIcon(get_icon("next", "#1a1427"))
        self.advance_btn.setIconSize(QSize(16, 16))
        self.advance_btn.clicked.connect(self.game.continue_after_board)
        adv_lay.addWidget(self.advance_btn)
        self.advance_bar.hide()
        board_lay.addWidget(self.advance_bar)

        self.board_widget = BoardWidget(game, host=True)
        board_lay.addWidget(self.board_widget, 1)
        self.scoreboard = ScoreBoard(game)
        if theme.is_fusion():
            self.scoreboard.set_compact(True)
        board_lay.addWidget(self.scoreboard)
        self.stack.addWidget(self.setup)
        self.stack.addWidget(self.board_page)

        # ---- right: always-visible stage navigator + scrollable panel -----
        self.moderator = ModeratorPanel(game, self.controller)
        right_panel = QWidget(self.splitter)
        right_panel.setMinimumWidth(460)
        right_lay = QVBoxLayout(right_panel)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)
        self.moderator.flow_bar.setParent(right_panel)
        right_lay.addWidget(self.moderator.flow_bar, 0)
        scroll = QScrollArea(right_panel)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setWidget(self.moderator)
        self.panel_scroll = scroll
        right_lay.addWidget(scroll, 1)

        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(right_panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        if theme.is_fusion():
            self.splitter.setSizes([1152, 768])
        else:
            self.splitter.setSizes([820, 560])

        game.phase_changed.connect(lambda *_: self.sync())
        game.session_changed.connect(lambda *_: self.sync())
        game.teams_changed.connect(lambda *_: self._refresh_header())
        game.question_selected.connect(self._on_question_selected)
        game.question_closed.connect(self._on_question_closed)
        game.board_finished.connect(lambda *_: self.sync())
        game.board_pending_changed.connect(self._on_board_pending)
        game.board_changed.connect(self._on_board_pending)
        game.scores_changed.connect(lambda *_: self._refresh_header())
        game.fj_review_team.connect(lambda *_: self._refresh_header())
        game.game_finished.connect(lambda *_: self._refresh_header())
        game.stage_changed.connect(self.sync)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        self.sync()

    # ------------------------------------------------------------------

    def _confirm_read_shortcut_allowed(self) -> bool:
        g = self.game
        if QApplication.activeModalWidget() is not None:
            return False
        focus = QApplication.focusWidget()
        if isinstance(
            focus,
            (
                QLineEdit,
                QTextEdit,
                QPlainTextEdit,
                QAbstractSpinBox,
                QComboBox,
            ),
        ):
            return False
        if focus is not None:
            if focus.window() is not self:
                return False
        elif QApplication.activeWindow() is not self:
            return False
        q = g.current_question
        return bool(
            g.phase is Phase.PLAYING
            and q is not None
            and q.type == "text"
            and not getattr(g, "read_confirmed", True)
            and not (q.boost and not g._boost_cancelled)
            and not g.answer_revealed
        )

    def confirm_read_shortcut(self) -> bool:
        """Confirm the current question reading when Space is available."""
        if not self._confirm_read_shortcut_allowed():
            return False
        self.moderator.confirm_read()
        return True

    def _focus_host_button(self) -> QAbstractButton | None:
        if QApplication.activeModalWidget() is not None:
            return None
        focus = QApplication.focusWidget()
        if isinstance(focus, QAbstractButton) and focus.window() is self:
            return focus
        return None

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            mods = event.modifiers()
            if key == Qt.Key.Key_Space and not (
                mods
                & (
                    Qt.KeyboardModifier.AltModifier
                    | Qt.KeyboardModifier.MetaModifier
                )
            ):
                if (
                    mods == Qt.KeyboardModifier.NoModifier
                    and self.confirm_read_shortcut()
                ):
                    event.accept()
                    return True
                # Space and modified Space combinations are reserved for
                # confirming the question reading; they must never click a
                # focused host button by accident.
                if self._focus_host_button() is not None:
                    event.accept()
                    return True
            elif (
                key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and mods == Qt.KeyboardModifier.NoModifier
            ):
                button = self._focus_host_button()
                if button is not None and button.isEnabled():
                    button.click()
                    event.accept()
                    return True
        return super().eventFilter(obj, event)

    @property
    def current_page(self) -> str:
        return "setup" if self.stack.currentWidget() is self.setup else "board"

    def sync(self):
        g = self.game
        entering_play = (
            g.phase is Phase.PLAYING
            and self._last_sync_phase is not None
            and self._last_sync_phase is not Phase.PLAYING
        )
        self._last_sync_phase = g.phase
        target = self.setup if g.phase is Phase.LOBBY else self.board_page
        if self.stack.currentWidget() is not target:
            direction = int(getattr(g, "nav_direction", 0) or 0)
            if direction == 0:
                direction = -1 if g.phase is Phase.LOBBY else 1
            self.stack.transition_to(target, direction=direction)
        if g.phase is Phase.LOBBY:
            self._clear_board()
        else:
            self._sync_board(force_reload=entering_play)
        self._refresh_header()
        self._refresh_advance()

    def _header_text(self) -> str:
        g = self.game
        parts = [g.session.name]
        if g.phase is Phase.ONBOARDING:
            from jparty.game import ONBOARDING_LABELS, ONBOARDING_PAGES

            index = max(
                0, min(int(getattr(g, "onboarding_index", 0)), len(ONBOARDING_PAGES) - 1)
            )
            parts.append(f"Onboarding: {ONBOARDING_LABELS[ONBOARDING_PAGES[index]]}")
        elif g.phase is Phase.FINAL:
            parts.append("Final Question")
        elif g.phase is Phase.FINISHED:
            parts.append("Finished")
        elif g.phase is Phase.PLAYING and getattr(g, "buzzer_test_active", False):
            parts.append("Buzzer test")
        elif g.board_order:
            board = g.current_board
            if board is not None:
                parts.append(
                    f"Board {min(g.board_index + 1, len(g.board_order))} of "
                    f"{len(g.board_order)}: {board.name}"
                )
            else:
                parts.append("All boards complete")
        return "  ·  ".join(parts)

    def _on_board_pending(self):
        self._refresh_header()
        self._refresh_advance()

    def _refresh_advance(self):
        g = self.game
        info = None
        if (
            g.phase is Phase.PLAYING
            and g.board_order
            and g.current_question is None
            and not getattr(g, "buzzer_test_active", False)
        ):
            board = g.current_board
            if g.board_pending_advance:
                name = board.name if board is not None else "Board"
                if g.board_index + 1 >= len(g.board_order):
                    info = (f"{name} complete", "Start Final Question", "play")
                else:
                    info = (f"{name} complete", "Next board", "next")
            elif board is None and g.board_index >= len(g.board_order):
                info = ("All boards complete", "Start Final Question", "play")
        if info is None:
            self.advance_bar.hide()
            return
        label, text, icon = info
        self.advance_label.setText(label)
        self.advance_btn.setText(text)
        self.advance_btn.setIcon(get_icon(icon, "#1a1427"))
        self.advance_bar.show()

    def _refresh_header(self):
        text = self._header_text()
        if hasattr(self, "host_header"):
            self.host_header.setText(text)
        self.header_label.setText(text)

    def _on_question_selected(self):
        self._sync_board()
        self._refresh_advance()

    def _on_question_closed(self):
        self._sync_board()
        self._refresh_header()
        self._refresh_advance()

    def _sync_board(self, force_reload: bool = False):
        board = self.game.current_board
        if board is None:
            self._clear_board()
            return
        if force_reload or self._board_ref is not board:
            self._board_ref = board
            self.board_widget.load_board(board)
        else:
            self.board_widget.refresh()

    def _clear_board(self):
        if self._board_ref is not None or self.board_widget._board is not None:
            self._board_ref = None
            self.board_widget.clear()

    def closeEvent(self, event):
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self.closing.emit()
        super().closeEvent(event)
