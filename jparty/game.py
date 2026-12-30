"""NoParty game state machine.

Phase::

    LOBBY -> ONBOARDING -> PLAYING -> FINAL -> FINISHED

Everything runs on the GUI thread. Buzzer events arrive from

Everything runs on the GUI thread. Buzzer events arrive from
:class:`jparty.controller.BuzzerController` via its ``event`` signal (already
marshalled onto the GUI thread by the controller's poll timer) and are handled
in :meth:`Game.handle_event`.

Clue flow (moderator-driven - there is no "player in control" logic):

1. The moderator picks a clue on the board (:meth:`Game.select_clue`).
   Its media loads and starts; the buzzers open for every team; the clue is
   visible on the player display. Boost clues instead stay hidden (with
   their media paused) until the captain's wager is accepted and the host
   calls :meth:`Game.reveal_boost_question`.
2. For text questions an early buzz before the host confirms the reading
   (:meth:`Game.confirm_read`, via the panel button or Space) still starts the
   answer immediately: the buzzer sounds, the text card clears while the team
   answers, and Correct/Wrong are available. If judged correct, the question
   text reappears so the host can finish reading before using Show answer. A
   wrong early answer reopens the buzzers; confirming the reading at any time
   reveals the text again. Media/effect questions skip read confirmation: a
   buzz claims the floor and pauses media/effects as usual.
3. The host judges correct/wrong (:meth:`Game.resolve_answer`):
   ``+value`` / ``-value`` (negative scoring), or ``±wager`` for a resolved
   boost question.

Boost questions (replaces the Daily Double):

1. The moderator assigns the clue to a team (:meth:`Game.assign_boost`).
2. That team's captain wagers a flat 0–1000 on their phone
   (:meth:`jparty.controller.BuzzerController.prompt_wager`).
3. As soon as the wager is accepted that team has the floor - no extra buzz
   is needed; correct = ``+wager``, wrong = ``-wager``.

Final Jeopardy:

1. :meth:`Game.start_final` prompts every captain with a *per-team* cap:
   0 to the team's score, or up to 1000 when the score is negative.
2. Captains submit wager + answer (first submission per team wins).
3. :meth:`Game.start_final_review` closes submissions and walks the teams in
   ascending score order; the host judges each answer (wrong = ``-wager``).
4. When the review ends the winner (and any tie) is announced.
"""

from __future__ import annotations

import logging
import math
from enum import Enum

from PyQt6.QtCore import QObject, pyqtSignal

from jparty.audio import play_wave
from jparty.session import (
    BASE_VALUES,
    DEFAULT_LANGUAGE,
    LANGUAGES,
    localized_text,
)

logger = logging.getLogger(__name__)


class Phase(str, Enum):
    LOBBY = "lobby"
    ONBOARDING = "onboarding"
    PLAYING = "playing"
    FINAL = "final"
    FINISHED = "finished"


#: Pre-game onboarding pages shown on the player display.
ONBOARDING_PAGES = ("start", "basics", "buzzer", "ready")
ONBOARDING_LABELS = {
    "start": "Start page",
    "basics": "How to play",
    "buzzer": "Buzzer test",
    "ready": "Ready",
}


#: Boost wagers are a flat 0–1000 (session-wide constant).
BOOST_MIN_WAGER = 0
BOOST_MAX_WAGER = 1000

#: A team with a negative score may wager up to this on Final Jeopardy.
FJ_NEGATIVE_SCORE_CAP = 1000


class Game(QObject):
    """Owns all game state. The display and moderator panels observe it
    through its signals and drive it through its public methods."""

    # ---- signals for the display / moderator layers ----------------------
    phase_changed = pyqtSignal(str)          # Phase value
    question_selected = pyqtSignal(object, object)  # (Question, Board|None)
    question_visibility_changed = pyqtSignal()  # boost question shown/hidden
    read_confirmed_changed = pyqtSignal()    # question reading confirmed
    pending_buzz_changed = pyqtSignal()      # pre-read buzz held/released
    join_screen_changed = pyqtSignal()       # host shows/hides the join QR screen
    media_state_changed = pyqtSignal()       # pause/resume/stop/replay state
    answer_revealed_changed = pyqtSignal()   # host revealed the answer
    buzz_winner = pyqtSignal(str, str)       # (team_id, device_name)
    answer_resolved = pyqtSignal(bool, object)  # (correct, Question)
    question_closed = pyqtSignal()           # back to the board view
    stage_changed = pyqtSignal()             # onboarding/flow stage navigation
    test_buzz = pyqtSignal(str, str)         # (team_id, device_id) in buzzer test
    buzzer_test_counts_changed = pyqtSignal()  # onboarding test buzz counters
    devices_changed = pyqtSignal()           # join/leave/captain/move/kick updates
    scores_changed = pyqtSignal()
    board_finished = pyqtSignal(object)      # Board (after host advances)
    board_pending_changed = pyqtSignal()     # board complete, awaiting host advance
    board_changed = pyqtSignal()             # multiplier/skip settings changed live
    boost_assigned = pyqtSignal(str)         # team_id
    boost_wagered = pyqtSignal(int)
    boost_cancelled = pyqtSignal()
    fj_review_team = pyqtSignal(object)      # dict(team_id, team_name, wager,
                                             #      answer, index, total)
    fj_submissions_changed = pyqtSignal()    # Final Question progress changed
    fj_judged = pyqtSignal(bool, str)        # (correct, team_id)
    buzz_released = pyqtSignal()             # floor freed (kicked/removed buzzer)
    game_finished = pyqtSignal(object)       # dict(winners, tie, standings)
    moderator_note = pyqtSignal(str)         # transient status line
    session_changed = pyqtSignal(object)     # Session (loaded in the lobby)
    teams_changed = pyqtSignal()             # roster/name edited by host
    host_language_changed = pyqtSignal(str)
    display_language_changed = pyqtSignal(str)

    def __init__(self, session, controller, media):
        """``controller`` is a :class:`jparty.controller.BuzzerController`
        (duck-typed), ``media`` a :class:`jparty.media.QuestionMediaWidget`."""
        super().__init__()
        self.session = session
        self.controller = controller
        self.media = media
        self.host_language = DEFAULT_LANGUAGE
        self.display_language = DEFAULT_LANGUAGE
        # The lobby web page fetches the team list from the controller, so the
        # initial session's teams must be registered before anyone joins.
        self.controller.set_teams(self.session.teams)

        self.phase = Phase.LOBBY
        self.scores: dict[str, int] = {}

        # board progression
        self.board_order: list = []
        self.board_index = 0
        self.board_pending_advance = False
        self._board_before_final: int | None = None
        self.buzzer_test_active = False
        self._question_opened = False
        self.onboarding_index = 0
        self.nav_direction = 0

        # current clue
        self.current_question = None
        self.read_confirmed = False
        self.pending_buzz = None         # Device that buzzed pre-confirmation
        self.buzz_team_id: str | None = None
        self.buzz_device_name: str | None = None
        self.buzz_device_id: str | None = None
        self.answered = False
        self._media_paused_by_buzz = False
        self.locked_out_team_ids: set[str] = set()
        self.awaiting_rebuzz = False
        self.last_judgment: bool | None = None
        self.answer_revealed = False
        self.boost_question_revealed = False
        self.join_screen_requested = False
        self.buzzer_test_counts: dict[str, int] = {}

        # boost state
        self.boost_team_id: str | None = None
        self.active_wager: int | None = None  # None => normal scoring
        self._boost_cancelled = False

        # final jeopardy state
        self.fj_wagers: dict[str, int] = {}
        self.final_question_revealed = False
        self.fj_submissions: dict[str, dict] = {}  # team_id -> {wager, answer}
        self.fj_order: list[str] = []
        self.fj_review_index = -1
        self._fj_judged: set[str] = set()
        self._review_started = False

    # ------------------------------------------------------------------
    # properties
    # ------------------------------------------------------------------

    @property
    def current_board(self):
        if 0 <= self.board_index < len(self.board_order):
            return self.board_order[self.board_index]
        return None

    @property
    def is_boost(self) -> bool:
        return self.current_question is not None and self.current_question.boost

    @property
    def question_visible(self) -> bool:
        """Whether the player display should show the clue text/media.

        Boost clues stay hidden until the wager is accepted and the host
        explicitly reveals the question; normal clues are visible at once.
        """
        q = self.current_question
        if q is None:
            return False
        if q.boost and not self._boost_cancelled:
            return self.boost_question_revealed
        return True

    def team_name(self, team_id: str) -> str:
        for team in self.session.teams:
            if team.id == team_id:
                return team.name
        return team_id

    def host_text(self, item, field: str) -> str:
        return localized_text(item, field, self.host_language)

    def display_text(self, item, field: str) -> str:
        return localized_text(item, field, self.display_language)

    def set_host_language(self, language: str) -> bool:
        if language not in LANGUAGES:
            return False
        if language == self.host_language:
            return False
        self.host_language = language
        self.host_language_changed.emit(language)
        return True

    def set_display_language(self, language: str) -> bool:
        if language not in LANGUAGES:
            return False
        if language == self.display_language:
            return False
        self.display_language = language
        self.display_language_changed.emit(language)
        return True

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def _clear_join_screen(self):
        if self.join_screen_requested:
            self.join_screen_requested = False
            self.join_screen_changed.emit()

    def load_session(self, session) -> bool:
        """Switch the loaded session while in the lobby."""
        if self.phase is not Phase.LOBBY:
            return False
        self._teardown_question()
        self._clear_join_screen()
        self.session = session
        self.scores = {}
        self.board_order = []
        self.board_index = 0
        self.board_pending_advance = False
        self.fj_wagers = {}
        self.final_question_revealed = False
        self.fj_submissions = {}
        self.fj_order = []
        self.fj_review_index = -1
        self._fj_judged = set()
        self._review_started = False
        self.onboarding_index = 0
        self.nav_direction = 0
        self.controller.set_teams(session.teams)
        self.session_changed.emit(session)
        self.board_pending_changed.emit()
        self.teams_changed.emit()
        self.scores_changed.emit()
        self.stage_changed.emit()
        return True

    def _prepare_game_start(self, board_order) -> bool:
        board_order = list(board_order)
        if not board_order:
            self.moderator_note.emit("Pick at least one board to play.")
            return False
        had_question = self.current_question is not None
        self._teardown_question()
        self._clear_join_screen()
        if had_question:
            self.question_closed.emit()
        self.controller.close_buzzers()
        self.controller.close_prompts()
        # a fresh game replays the selected boards from clean clues
        for board in board_order:
            for category in getattr(board, "categories", []):
                for question in getattr(category, "questions", []):
                    question._played = False
        self.scores = {team.id: 0 for team in self.session.teams}
        self.board_order = board_order
        self.board_index = 0
        self.board_pending_advance = False
        self._board_before_final = None
        self.buzzer_test_active = False
        self.buzzer_test_counts = {}
        self._question_opened = False
        self.onboarding_index = 0
        self.fj_wagers = {}
        self.final_question_revealed = False
        self.fj_submissions = {}
        self.fj_order = []
        self.fj_review_index = -1
        self._fj_judged = set()
        self._review_started = False
        self.controller.set_teams(self.session.teams)
        return True

    def start_game(self, board_order) -> bool:
        """Begin a game directly (used by tests and non-onboarding flows)."""
        if not self._prepare_game_start(board_order):
            return False
        self.nav_direction = 0
        self.controller.game_started(self.session.name)
        self._set_phase(Phase.PLAYING)
        self.board_pending_changed.emit()
        self.scores_changed.emit()
        self.stage_changed.emit()
        self.moderator_note.emit(
            f"Board {self.board_index + 1}/{len(self.board_order)}: "
            f"{self.current_board.name} - pick a question."
        )
        return True

    def start_onboarding(self, board_order) -> bool:
        """Begin the pre-game onboarding flow before the first board."""
        if self.phase is not Phase.LOBBY:
            return False
        if not self._prepare_game_start(board_order):
            return False
        self.nav_direction = 0
        self.controller.game_started(self.session.name)
        self._set_phase(Phase.ONBOARDING)
        self._enter_onboarding_page(0, direction=0, emit=False)
        self.board_pending_changed.emit()
        self.scores_changed.emit()
        self.stage_changed.emit()
        return True

    def reset(self):
        """Back to the lobby (keeps the loaded session)."""
        had_question = self.current_question is not None
        self._teardown_question()
        self._clear_join_screen()
        if had_question:
            self.question_closed.emit()
        self.scores = {}
        self.board_order = []
        self.board_index = 0
        self.board_pending_advance = False
        self._board_before_final = None
        self.buzzer_test_active = False
        self.buzzer_test_counts = {}
        self._question_opened = False
        self.onboarding_index = 0
        self.nav_direction = -1
        self.boost_team_id = None
        self.active_wager = None
        self.fj_wagers = {}
        self.final_question_revealed = False
        self.fj_submissions = {}
        self.fj_order = []
        self.fj_review_index = -1
        self._fj_judged = set()
        self._review_started = False
        self.controller.close_buzzers()
        self.controller.close_prompts()
        self.controller.game_reset()
        self.board_pending_changed.emit()
        self._set_phase(Phase.LOBBY)
        self.scores_changed.emit()
        self.stage_changed.emit()

    def _set_phase(self, phase: Phase):
        self.phase = phase
        self.phase_changed.emit(phase.value)

    # ------------------------------------------------------------------
    # unified stage navigation (onboarding -> boards -> Final Question)
    # ------------------------------------------------------------------

    def _enter_onboarding_page(self, index: int, direction: int = 0, emit: bool = True) -> bool:
        if self.phase is not Phase.ONBOARDING:
            return False
        self._clear_join_screen()
        index = max(0, min(int(index), len(ONBOARDING_PAGES) - 1))
        if direction == 0 and index != self.onboarding_index:
            direction = 1 if index > self.onboarding_index else -1
        self.onboarding_index = index
        self.nav_direction = direction
        self.controller.close_buzzers()
        if ONBOARDING_PAGES[index] == "buzzer":
            self.controller.open_test_buzzers()
        if emit:
            self.stage_changed.emit()
            self.moderator_note.emit(
                f"Onboarding - {ONBOARDING_LABELS[ONBOARDING_PAGES[index]]}."
            )
        return True

    def goto_onboarding(self, index: int, direction: int | None = None) -> bool:
        if self.phase is not Phase.ONBOARDING:
            return False
        index = max(0, min(int(index), len(ONBOARDING_PAGES) - 1))
        if index == self.onboarding_index:
            return False
        if direction is None:
            direction = 1 if index > self.onboarding_index else -1
        return self._enter_onboarding_page(index, direction=direction)

    def _leave_onboarding_to_board(self, board_index: int, direction: int = 1) -> None:
        self._clear_join_screen()
        self.controller.close_buzzers()
        self.onboarding_index = 0
        self.nav_direction = direction
        self.board_pending_advance = False
        self.board_index = max(0, min(board_index, len(self.board_order) - 1))
        self._set_phase(Phase.PLAYING)
        self.board_pending_changed.emit()
        self.stage_changed.emit()
        if self.current_board is not None:
            self.moderator_note.emit(
                f"Board {self.board_index + 1}/{len(self.board_order)}: "
                f"{self.current_board.name} - pick a question."
            )

    def finish_onboarding(self) -> bool:
        """Advance from the ready page to the first board."""
        if self.phase is not Phase.ONBOARDING or not self.board_order:
            return False
        board = self.board_order[0]
        return self.goto_stage(f"board:{board.id}", direction=1)

    def _test_buzzers_active(self) -> bool:
        if (
            self.phase is Phase.ONBOARDING
            and self.onboarding_index < len(ONBOARDING_PAGES)
        ):
            return ONBOARDING_PAGES[self.onboarding_index] == "buzzer"
        return self.phase is Phase.PLAYING and bool(self.buzzer_test_active)

    def start_buzzer_test(self) -> bool:
        """Temporarily open the buzzer test page during board play."""
        if self.phase is not Phase.PLAYING:
            return False
        if self.current_question is not None:
            self.moderator_note.emit(
                "Close the current question before testing buzzers."
            )
            return False
        if self.buzzer_test_active:
            return True
        self.buzzer_test_active = True
        self.nav_direction = 1
        self._clear_join_screen()
        self.controller.open_test_buzzers()
        self.stage_changed.emit()
        self.moderator_note.emit(
            "Buzzer test active - every phone can buzz repeatedly; press Stop test to return."
        )
        return True

    def stop_buzzer_test(self) -> bool:
        """Return from the temporary mid-game buzzer test to the board."""
        if not self.buzzer_test_active:
            return False
        self.buzzer_test_active = False
        self.nav_direction = -1
        self.controller.close_buzzers()
        self.stage_changed.emit()
        self.moderator_note.emit("Buzzer test ended.")
        return True

    def toggle_buzzer_test(self) -> bool:
        if self.buzzer_test_active:
            return self.stop_buzzer_test()
        return self.start_buzzer_test()

    def _onboarding_reachable_from_board(self) -> bool:
        """Before the first question opens, Board 1 can step back to onboarding."""
        return (
            self.phase is Phase.PLAYING
            and not self._question_opened
            and self.board_index == 0
            and self.current_board is not None
            and self.current_question is None
            and not self.board_pending_advance
        )

    def flow_stages(self) -> list[tuple[str, str]]:
        """Ordered `(stage_id, label)` entries for the unified flow."""
        if self.phase in (Phase.LOBBY, Phase.FINISHED):
            return []
        stages: list[tuple[str, str]] = []
        if self.phase is Phase.ONBOARDING or self._onboarding_reachable_from_board():
            for i, page in enumerate(ONBOARDING_PAGES):
                stages.append((f"onboarding:{i}", ONBOARDING_LABELS[page]))
        for i, board in enumerate(self.board_order):
            stages.append((f"board:{board.id}", f"Board {i + 1}"))
        stages.append(("final", "Final Question"))
        return stages

    def current_stage_id(self) -> str:
        if self.phase is Phase.ONBOARDING:
            return f"onboarding:{self.onboarding_index}"
        if self.phase is Phase.FINAL:
            return "final"
        if self.phase is Phase.PLAYING:
            board = self.current_board
            if board is not None:
                return f"board:{board.id}"
            if self.board_order:
                return f"board:{self.board_order[-1].id}"
        return ""

    def navigate_stage(self, delta: int) -> bool:
        if self.buzzer_test_active:
            return False
        stages = self.flow_stages()
        if not stages:
            return False
        current = self.current_stage_id()
        if (
            int(delta) < 0
            and current == "final"
            and self.phase is Phase.FINAL
            and not getattr(self, "_review_started", False)
            and self._board_before_final is not None
            and 0 <= self._board_before_final < len(self.board_order)
        ):
            target_board = self.board_order[self._board_before_final]
            return self.goto_stage(f"board:{target_board.id}", direction=-1)
        ids = [stage_id for stage_id, _label in stages]
        index = ids.index(current) if current in ids else -1
        target = max(0, min(len(stages) - 1, index + int(delta)))
        if target == index:
            return False
        return self.goto_stage(
            stages[target][0], direction=1 if delta > 0 else -1
        )

    def goto_stage(self, stage_id: str, direction: int | None = None) -> bool:
        """Jump to any onboarding page, board, or Final Question stage."""
        if self.phase in (Phase.LOBBY, Phase.FINISHED):
            return False
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before leaving the buzzer test."
            )
            return False
        stages = self.flow_stages()
        stage_ids = [sid for sid, _label in stages]
        if stage_id not in stage_ids:
            return False
        current = self.current_stage_id()
        if stage_id == current:
            return False
        if direction is None or direction == 0:
            try:
                direction = (
                    1
                    if stage_ids.index(stage_id) > stage_ids.index(current)
                    else -1
                )
            except ValueError:
                direction = 1

        if stage_id.startswith("onboarding:"):
            try:
                index = int(stage_id.split(":", 1)[1])
            except ValueError:
                return False
            index = max(0, min(index, len(ONBOARDING_PAGES) - 1))
            if self.phase is Phase.ONBOARDING:
                return self.goto_onboarding(index, direction=direction)
            if self._onboarding_reachable_from_board():
                # Board 1 before the first question: step back into onboarding.
                self._clear_join_screen()
                self.controller.close_prompts()
                self.controller.close_buzzers()
                self.nav_direction = direction
                self.onboarding_index = index
                if ONBOARDING_PAGES[index] == "buzzer":
                    self.controller.open_test_buzzers()
                self._set_phase(Phase.ONBOARDING)
                self.board_pending_changed.emit()
                self.stage_changed.emit()
                self.moderator_note.emit(
                    f"Onboarding \u2014 {ONBOARDING_LABELS[ONBOARDING_PAGES[index]]}."
                )
                return True
            return False

        if stage_id.startswith("board:"):
            board_id = stage_id.split(":", 1)[1]
            index = next(
                (i for i, board in enumerate(self.board_order) if board.id == board_id),
                None,
            )
            if index is None:
                return False
            if self.phase is Phase.ONBOARDING:
                self._leave_onboarding_to_board(index, direction=direction)
                return True
            if self.phase is Phase.PLAYING:
                self.nav_direction = direction
                self.board_pending_advance = False
                self.board_index = index
                if self.current_question is not None:
                    self._teardown_question()
                    self.question_closed.emit()
                self.controller.close_buzzers()
                self.controller.close_prompts()
                self.board_pending_changed.emit()
                self.stage_changed.emit()
                self.moderator_note.emit(
                    f"Board {self.board_index + 1}/{len(self.board_order)}: "
                    f"{self.current_board.name} - pick a question."
                )
                return True
            if self.phase is Phase.FINAL:
                if self._review_started:
                    self.moderator_note.emit(
                        "Review has started - Final Question can no longer be left."
                    )
                    return False
                self.controller.close_prompts()
                self.controller.close_buzzers()
                self.fj_wagers = {}
                self.final_question_revealed = False
                self.fj_submissions = {}
                self.fj_order = []
                self.fj_review_index = -1
                self._fj_judged = set()
                self._review_started = False
                self.nav_direction = direction
                self.board_pending_advance = False
                self.board_index = index
                self._set_phase(Phase.PLAYING)
                self.board_pending_changed.emit()
                self.stage_changed.emit()
                self.moderator_note.emit(
                    f"Board {self.board_index + 1}/{len(self.board_order)}: "
                    f"{self.current_board.name} - pick a question."
                )
                return True
            return False

        if stage_id == "final":
            if self.phase is Phase.ONBOARDING:
                # Enter FINAL directly without flashing the board page.
                self.controller.close_buzzers()
                self.onboarding_index = 0
                self.board_index = 0
                self.board_pending_advance = False
                self.nav_direction = direction
                self.phase = Phase.PLAYING
                self.start_final()
                return self.phase is Phase.FINAL
            if self.phase is Phase.PLAYING:
                self.nav_direction = direction
                self.start_final()
                return self.phase is Phase.FINAL
            return False
        return False

    # ------------------------------------------------------------------
    # clue selection & reading (moderator-driven)
    # ------------------------------------------------------------------

    def select_clue(self, question) -> bool:
        """Show ``question`` on the displays and open the buzzers."""
        if self.phase is not Phase.PLAYING:
            return False
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before opening a question."
            )
            return False
        if self.board_pending_advance:
            self.moderator_note.emit(
                "Board complete - advance before picking another question."
            )
            return False
        if getattr(question, "_played", False):
            self.moderator_note.emit("That question has already been played.")
            return False
        self._teardown_question()

        question._played = True  # consumed the moment it is picked
        self._question_opened = True
        self.current_question = question
        # Only normal text questions use read confirmation. Media/effect
        # questions buzz normally (pausing media on buzz); boost questions use
        # their own Reveal question step.
        self.read_confirmed = bool(
            question.boost or question.type != "text"
        )
        self.pending_buzz = None
        self.answered = False
        self.locked_out_team_ids = set()
        self.awaiting_rebuzz = False
        self.last_judgment = None
        self.answer_revealed = False
        self.boost_question_revealed = False
        self._clear_join_screen()
        if question.boost:
            # Opening a boost question immediately cues the boost sound; the
            # team assignment/wager prompt comes afterward.
            play_wave("boost.wav")

        try:
            self.media.load(question, self.session)
            if question.boost:
                # Keep boost media hidden/paused with the clue until the host
                # reveals it after the captain's wager.
                self.media.pause()
        except Exception:
            logger.exception("could not load media for %s", question.id)

        # A boost clue never inherits an open buzzer from a previous clue and
        # must not let anyone buzz before the assignment + wager.
        self.controller.close_prompts()
        self.controller.close_buzzers()
        board = self.current_board
        if question.boost:
            # Buzzers stay closed until the captain wagers (assign_boost).
            self.moderator_note.emit(
                "BOOST - assign it to a team so the captain can wager."
            )
        else:
            self.controller.open_buzzers()
        self.question_selected.emit(question, board)
        return True

    def confirm_read(self):
        """Host confirms the question has been read aloud."""
        if self.current_question is None or self.phase is not Phase.PLAYING:
            return
        if self.read_confirmed:
            return
        self.read_confirmed = True
        self.read_confirmed_changed.emit()
        if self.pending_buzz is not None:
            # An early buzz already owns the floor and can be judged; confirming
            # the reading simply restores the hidden question text.
            self.pending_buzz = None
            self.pending_buzz_changed.emit()

    def replay_question(self, question) -> bool:
        """Reopen an already-played question on the current board."""
        if self.phase is not Phase.PLAYING or question is None:
            return False
        if not getattr(question, "_played", False):
            return False
        if self.current_question is question:
            return False
        board = self.current_board
        if board is None or not any(
            q is question
            for category in board.categories
            for q in category.questions
        ):
            return False
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before replaying a question."
            )
            return False
        if self.board_pending_advance:
            self.board_pending_advance = False
            self.board_pending_changed.emit()
        question._played = False
        if not self.select_clue(question):
            question._played = True
            return False
        return True

    def cancel_boost(self):
        """Abandon the boost wager prompt; the clue continues as a normal one."""
        if not self.is_boost or self._boost_cancelled:
            return
        if self.buzz_team_id is not None or self.answered:
            # Someone is already answering on the wager - too late to cancel.
            return
        self.controller.close_prompts()
        self.boost_team_id = None
        self.active_wager = None
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        self._boost_cancelled = True
        # A cancelled text boost becomes a normal text question and needs its
        # reading confirmed; media/effect questions never do.
        self.read_confirmed = bool(
            self.current_question is not None
            and self.current_question.type != "text"
        )
        self.read_confirmed_changed.emit()
        if had_pending:
            self.pending_buzz_changed.emit()
        self.controller.open_buzzers()
        self._media_paused_by_buzz = False
        try:
            self.media.resume()
        except Exception:
            logger.exception("could not resume media")
        self.boost_cancelled.emit()
        self.question_visibility_changed.emit()
        self.media_state_changed.emit()
        self.moderator_note.emit("Boost cancelled - question plays for everyone.")

    # ------------------------------------------------------------------
    # answering
    # ------------------------------------------------------------------

    def resolve_answer(self, correct: bool):
        """Host judges the buzzing team's answer."""
        if self.buzz_team_id is None or self.current_question is None:
            return
        if self.answered:
            return
        if not self.question_visible:
            return  # boost clue not revealed yet

        question = self.current_question
        team_id = self.buzz_team_id
        if self.active_wager is not None:
            delta = self.active_wager
        else:
            delta = question.value
        early_buzz = (
            question.type == "text"
            and not self.read_confirmed
            and self.pending_buzz is not None
        )
        self.scores[team_id] = self.scores.get(team_id, 0) + (delta if correct else -delta)
        self.last_judgment = bool(correct)
        self.buzz_team_id = None
        self.buzz_device_name = None
        self.buzz_device_id = None
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        if had_pending:
            self.pending_buzz_changed.emit()

        if correct:
            self.answered = True
            self.awaiting_rebuzz = False
            self.controller.send_answer_result(
                team_id, True, self.display_text(question, "answer")
            )
            if early_buzz:
                # Keep the answer hidden: show the question again so the host
                # can finish reading it, then Show answer reveals the answer.
                self.read_confirmed = True
                self.read_confirmed_changed.emit()
            else:
                self.answer_revealed = True
                try:
                    self.media.reveal(
                        self.display_text(question, "answer")
                    )  # audio_video_reveal: video appears now
                except Exception:
                    logger.exception("media reveal failed")
            self._resume_buzz_paused_media()
            play_wave("right.wav")
            self.answer_resolved.emit(True, question)
            self.scores_changed.emit()
            if not early_buzz:
                self.answer_revealed_changed.emit()
        else:
            # Wrong: never reveal the answer yet - other teams may still buzz.
            self.controller.send_answer_result(team_id, False, "")
            self._resume_buzz_paused_media()
            play_wave("wrong.wav")
            self.locked_out_team_ids.add(team_id)
            is_boost = question.boost and not self._boost_cancelled
            all_ids = {t.id for t in self.session.teams}
            remaining = set() if is_boost else (all_ids - self.locked_out_team_ids)
            if remaining:
                self.answered = False
                self.awaiting_rebuzz = True
                if remaining == all_ids:
                    self.controller.open_buzzers()
                else:
                    self.controller.open_buzzers(allowed_team_ids=remaining)
            else:
                self.answered = True
                self.awaiting_rebuzz = False
                self.controller.close_buzzers()
            self.answer_resolved.emit(False, question)
            self.scores_changed.emit()

        if self.active_wager is not None:
            self.moderator_note.emit(
                f"Boost resolved: {self.team_name(team_id)} "
                f"{'gained' if correct else 'lost'} {abs(delta)}."
            )

    def reveal_boost_question(self):
        """Moderator action: show the boost clue after the wager is accepted."""
        if (
            self.current_question is None
            or not self.is_boost
            or self._boost_cancelled
            or self.boost_question_revealed
            or self.active_wager is None
            or self.buzz_team_id is None
        ):
            return
        self.boost_question_revealed = True
        self._media_paused_by_buzz = False
        try:
            self.media.resume()
        except Exception:
            logger.exception("could not resume media")
        self.question_visibility_changed.emit()
        self.media_state_changed.emit()

    def reveal_answer(self):
        """Moderator action: reveal the answer and end the clue answering."""
        if (
            self.current_question is None
            or self.answer_revealed
            or not self.question_visible
        ):
            return
        self.answer_revealed = True
        self.answered = True
        self.awaiting_rebuzz = False
        self.buzz_team_id = None
        self.buzz_device_name = None
        self.buzz_device_id = None
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        if had_pending:
            self.pending_buzz_changed.emit()
        self.controller.close_buzzers()
        self.controller.close_prompts()
        self._resume_buzz_paused_media()
        try:
            answer_text = (
                self.display_text(self.current_question, "answer")
                if self.current_question is not None
                else None
            )
            self.media.reveal(answer_text)
        except Exception:
            logger.exception("media reveal failed")
        self.answer_revealed_changed.emit()

    def close_question(self):
        """Leave the clue view and return to the board."""
        if self.current_question is None:
            return
        board = self.current_board
        self._teardown_question()
        self.question_closed.emit()
        if board is not None and board.complete():
            self._mark_board_complete(board)

    def _mark_board_complete(self, board):
        """Board is done: wait for the host to press Next board / Start Final."""
        if self.board_pending_advance:
            return
        self.board_pending_advance = True
        if self.board_index + 1 >= len(self.board_order):
            self.moderator_note.emit(
                "Board complete - press Start Final Question when ready."
            )
        else:
            self.moderator_note.emit(
                f"{board.name} complete - press Next board when ready."
            )
        self.board_pending_changed.emit()

    def continue_after_board(self):
        """Host action: advance to the next board, or start Final Jeopardy
        from the same control after the last board."""
        if self.phase is not Phase.PLAYING:
            return
        if self.current_question is not None:
            return
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before advancing the board."
            )
            return
        if self.board_pending_advance:
            board = self.current_board
            self.board_pending_advance = False
            self.nav_direction = 1
            self.board_index += 1
            self.board_finished.emit(board)
            if self.board_index < len(self.board_order):
                self.moderator_note.emit(
                    f"Board {self.board_index + 1}/{len(self.board_order)}: "
                    f"{self.board_order[self.board_index].name} - pick a question."
                )
                self.board_pending_changed.emit()
                self.stage_changed.emit()
                return
            self.board_pending_changed.emit()
            self.stage_changed.emit()
            self.start_final()
            return
        if self.board_order and self.board_index >= len(self.board_order):
            self.start_final()

    def skip_board(self):
        """Moderator ends the current board early (remaining clues stay unplayed)."""
        board = self.current_board
        if self.phase is not Phase.PLAYING or board is None:
            return
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before advancing the board."
            )
            return
        had_question = self.current_question is not None
        self._teardown_question()
        self._clear_join_screen()
        if had_question:
            self.question_closed.emit()
        self.board_pending_advance = False
        self.nav_direction = 1
        self._finish_board(board)

    def configure_boards(self, multipliers: dict[str, float], skipped_ids: set[str]) -> bool:
        """Apply live board multiplier changes and skip upcoming boards."""
        if self.phase is not Phase.PLAYING:
            return False
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before changing game settings."
            )
            return False
        if self.current_question is not None:
            self.moderator_note.emit(
                "Close the current question before changing game settings."
            )
            return False
        changed = False
        for board in self.board_order:
            if board.id not in multipliers:
                continue
            value = float(multipliers[board.id])
            if not math.isfinite(value) or value <= 0:
                continue
            if abs(board.multiplier - value) > 1e-9:
                board.multiplier = value
                for category in board.categories:
                    for idx, question in enumerate(category.questions):
                        question.value = round(BASE_VALUES[idx] * value)
                changed = True
        future = self.board_order[self.board_index + 1 :]
        kept = [board for board in future if board.id not in skipped_ids]
        if len(kept) != len(future):
            self.board_order = self.board_order[: self.board_index + 1] + kept
            changed = True
        if changed:
            self.board_changed.emit()
            self.board_pending_changed.emit()
            self.stage_changed.emit()
            self.moderator_note.emit("Board settings updated.")
        return changed

    def _finish_board(self, board):
        self.board_index += 1
        self.board_finished.emit(board)
        if self.board_index < len(self.board_order):
            self.moderator_note.emit(
                f"Board {self.board_index + 1}/{len(self.board_order)}: "
                f"{self.board_order[self.board_index].name} - pick a question."
            )
        else:
            self.moderator_note.emit("All boards played - Final Question is ready.")
        self.board_pending_changed.emit()
        self.stage_changed.emit()

    def toggle_join_screen(self, force: bool | None = None):
        """Show/hide the join QR screen on the player display."""
        if (
            self.phase not in (Phase.PLAYING, Phase.ONBOARDING)
            or self.current_question is not None
            or self.buzzer_test_active
        ):
            return
        new = (not self.join_screen_requested) if force is None else bool(force)
        if new == self.join_screen_requested:
            return
        self.join_screen_requested = new
        self.join_screen_changed.emit()

    def _teardown_question(self):
        self.current_question = None
        self.read_confirmed = False
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        if had_pending:
            self.pending_buzz_changed.emit()
        self.buzz_team_id = None
        self.buzz_device_name = None
        self.buzz_device_id = None
        self.answered = False
        self.boost_team_id = None
        self.active_wager = None
        self._boost_cancelled = False
        self._media_paused_by_buzz = False
        self.locked_out_team_ids = set()
        self.awaiting_rebuzz = False
        self.last_judgment = None
        self.answer_revealed = False
        self.boost_question_revealed = False
        try:
            self.media.clear()
        except Exception:
            logger.exception("media teardown failed")
        self.controller.close_prompts()
        self.controller.close_buzzers()

    # ------------------------------------------------------------------
    # moderator score adjustments (arbitrary award/deduct at any time)
    # ------------------------------------------------------------------

    def adjust_score(self, team_id: str, delta: int):
        if self.phase is not Phase.PLAYING or team_id not in self.scores:
            return
        self.scores[team_id] += int(delta)
        self.scores_changed.emit()

    def forget_team(self, team_id: str):
        """Drop all in-game references to a team the moderator removed."""
        self.scores.pop(team_id, None)
        self.fj_wagers.pop(team_id, None)
        self.fj_submissions.pop(team_id, None)
        self.buzzer_test_counts.pop(team_id, None)
        if team_id in self.fj_order:
            idx = self.fj_order.index(team_id)
            self.fj_order.remove(team_id)
            if self.fj_review_index >= 0 and idx <= self.fj_review_index:
                self.fj_review_index -= 1

        locked_was = team_id in self.locked_out_team_ids
        self.locked_out_team_ids.discard(team_id)
        was_buzz = self.buzz_team_id == team_id
        was_boost = self.boost_team_id == team_id
        was_pending = (
            self.pending_buzz is not None
            and self.pending_buzz.team_id == team_id
        )
        if was_buzz:
            self.buzz_team_id = None
            self.buzz_device_name = None
            self.buzz_device_id = None
        if was_boost:
            self.controller.close_prompts()
            self.boost_team_id = None
            self.active_wager = None
        if was_pending:
            self.pending_buzz = None
            self.pending_buzz_changed.emit()

        if (
            self.phase is Phase.PLAYING
            and self.current_question is not None
            and not self.answered
            and self.buzz_team_id is None
            and (
                was_buzz
                or was_boost
                or was_pending
                or (
                    (locked_was or self.awaiting_rebuzz)
                    and self.controller.buzz_open
                )
            )
        ):
            if was_buzz or was_pending:
                self._resume_buzz_paused_media()
            self._reopen_buzzers_for_current_question()
        if was_boost:
            self.boost_cancelled.emit()
        if was_buzz or was_pending:
            self.buzz_released.emit()
        if (
            self.phase is Phase.FINAL
            and self._review_started
            and not self.fj_order
        ):
            # Last team removed mid-review: don't strand the game in FINAL.
            self._finish_game()
        self.scores_changed.emit()
        self.fj_submissions_changed.emit()

    def _reopen_buzzers_for_current_question(self):
        """Open buzzers for the live clue, honouring boost gating."""
        q = self.current_question
        if q is None:
            return
        if q.boost and not self._boost_cancelled:
            # A boost never uses phone buzzers: the assigned team gets the
            # floor directly when its captain wagers.
            self.controller.close_buzzers()
            return
        all_ids = {t.id for t in self.session.teams}
        remaining = all_ids - self.locked_out_team_ids
        if not remaining:
            self.controller.close_buzzers()
            self.awaiting_rebuzz = False
            self.answered = True
        elif remaining == all_ids:
            self.controller.open_buzzers()
        else:
            self.controller.open_buzzers(allowed_team_ids=remaining)

    def refresh_buzzers_after_roster_change(self):
        """Recompute the allowed buzzers after a team was added/removed."""
        if (
            self.phase is Phase.PLAYING
            and self.current_question is not None
            and not self.answered
            and self.buzz_team_id is None
            and (self.awaiting_rebuzz or len(self.locked_out_team_ids) > 0)
            and self.controller.buzz_open
        ):
            self._reopen_buzzers_for_current_question()

    def mark_no_teams_left(self):
        """End the answer-waiting state when no eligible team remains."""
        if self.current_question is None:
            return
        self.awaiting_rebuzz = False
        self.answered = True
        self.buzz_team_id = None
        self.buzz_device_name = None
        self.buzz_device_id = None
        self.controller.close_buzzers()
        self.question_visibility_changed.emit()

    def _pause_media_for_buzz(self):
        """Freeze media/effects at the first buzz (idempotent)."""
        if self._media_paused_by_buzz:
            return
        # Remember whether the media was playing before the buzz so judging
        # (or releasing the buzz) resumes it, while a host-paused clue stays
        # paused.
        self._media_paused_by_buzz = not bool(
            getattr(self.media, "paused", False)
        )
        try:
            self.media.pause()  # buzz rule 2.3: freeze media/effects
        except Exception:
            self._media_paused_by_buzz = False
            logger.exception("could not pause media on buzz")
        self.media_state_changed.emit()

    def _resume_buzz_paused_media(self):
        if not self._media_paused_by_buzz:
            return
        self._media_paused_by_buzz = False
        try:
            self.media.resume()
        except Exception:
            logger.exception("could not resume media")
        self.media_state_changed.emit()

    def handle_device_kicked(self, device_id: str | None):
        """Release an active or pre-read buzz when the host kicks that device."""
        if not device_id or self.phase is not Phase.PLAYING:
            return
        if self.current_question is None or self.answered:
            return
        if self.pending_buzz is not None and getattr(
            self.pending_buzz, "id", None
        ) == device_id:
            self.pending_buzz = None
            self.pending_buzz_changed.emit()
            if self.buzz_team_id is None or self.buzz_device_id != device_id:
                self._resume_buzz_paused_media()
                self.controller.clear_buzz_winner()
                self.moderator_note.emit(
                    "Held buzz released - the kicked device is out."
                )
                self.buzz_released.emit()
        if self.buzz_device_id == device_id and self.buzz_team_id is not None:
            was_boost_floor = (
                self.current_question is not None
                and self.current_question.boost
                and not self._boost_cancelled
            )
            self.buzz_team_id = None
            self.buzz_device_name = None
            self.buzz_device_id = None
            self._resume_buzz_paused_media()
            self._reopen_buzzers_for_current_question()
            if was_boost_floor:
                self.moderator_note.emit(
                    "Boost answering phone was removed - press Cancel boost "
                    "or Close question."
                )
            else:
                self.moderator_note.emit(
                    "Buzzer released - another team can buzz now."
                )
            self.buzz_released.emit()

    # ------------------------------------------------------------------
    # media transport (moderator panel)
    # ------------------------------------------------------------------

    def _media_locked_hidden_boost(self) -> bool:
        return self.current_question is not None and not self.question_visible

    def pause_media(self):
        if self._media_locked_hidden_boost():
            return
        self._media_paused_by_buzz = False
        self.media.pause()
        self.media_state_changed.emit()

    def resume_media(self):
        if self._media_locked_hidden_boost():
            return
        self._media_paused_by_buzz = False
        self.media.resume()
        self.media_state_changed.emit()

    def restart_media(self):
        if self._media_locked_hidden_boost():
            return
        self._media_paused_by_buzz = False
        self.media.restart()
        self.media_state_changed.emit()

    def stop_media(self):
        if self._media_locked_hidden_boost():
            return
        self._media_paused_by_buzz = False
        self.media.stop()
        self.media_state_changed.emit()

    def cycle_effect_speed(self):
        """Cycle the current image effect's playback speed (1x, 2x, 3x)."""
        q = self.current_question
        if (
            q is None
            or q.type not in ("pixel_image", "zoom_image")
            or self._media_locked_hidden_boost()
        ):
            return
        cycler = getattr(self.media, "cycle_effect_speed", None)
        if callable(cycler):
            cycler()
            self.media_state_changed.emit()

    def open_spotify(self):
        """Open the current question's Spotify link (manual playback)."""
        if (
            self.current_question is None
            or self.current_question.type != "spotify"
            or self._media_locked_hidden_boost()
        ):
            return
        if self.buzz_team_id is not None and not (
            self.current_question.boost and not self._boost_cancelled
        ):
            return
        opener = getattr(self.media, "open_spotify", None)
        if callable(opener):
            opener()
            self.media_state_changed.emit()

    # ------------------------------------------------------------------
    # buzzer events (GUI thread, via controller.event)
    # ------------------------------------------------------------------

    def handle_event(self, kind: str, payload: dict):
        try:
            if kind == "join" or kind == "leave":
                self.devices_changed.emit()
                return
            if kind == "buzz":
                ev_round = payload.get("round")
                current = getattr(self.controller, "buzz_round", None)
                if (
                    ev_round is not None
                    and current is not None
                    and ev_round != current
                ):
                    logger.debug(
                        "ignoring stale buzz from round %s (current %s)",
                        ev_round,
                        current,
                    )
                    return
                if self._test_buzzers_active():
                    self._on_test_buzz(payload["device"])
                    return
                self._on_buzz(payload["device"])
            elif kind == "wager":
                ev_round = payload.get("round")
                current = getattr(self.controller, "wager_round", None)
                if (
                    ev_round is not None
                    and current is not None
                    and ev_round != current
                ):
                    logger.debug(
                        "ignoring stale wager from round %s (current %s)",
                        ev_round,
                        current,
                    )
                    return
                self._on_wager(payload["device"], payload["amount"])
            elif kind in ("fj_wager", "fj_answer"):
                ev_round = payload.get("round")
                current = getattr(self.controller, "fj_round", None)
                if (
                    ev_round is not None
                    and current is not None
                    and ev_round != current
                ):
                    logger.debug(
                        "ignoring stale %s from round %s (current %s)",
                        kind,
                        ev_round,
                        current,
                    )
                    return
                if kind == "fj_wager":
                    self._on_fj_wager(payload["device"], payload["wager"])
                else:
                    self._on_fj_answer(
                        payload["device"], payload.get("answer", "")
                    )
            # "join"/"leave" only concern the moderator panel's device list.
        except Exception:
            logger.exception("error handling buzzer event %r", kind)

    def reset_buzz(self) -> bool:
        """Release an accidental buzz without scoring and reopen buzzers."""
        if self.phase is not Phase.PLAYING or self.current_question is None:
            return False
        question = self.current_question
        if question.boost and not self._boost_cancelled:
            return False
        if self.answered or self.buzz_team_id is None:
            return False
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        if had_pending:
            self.pending_buzz_changed.emit()
        self.buzz_team_id = None
        self.buzz_device_name = None
        self.buzz_device_id = None
        self.last_judgment = None
        self.awaiting_rebuzz = bool(self.locked_out_team_ids)
        self._resume_buzz_paused_media()
        self._reopen_buzzers_for_current_question()
        self.buzz_released.emit()
        self.moderator_note.emit("Buzz reset - buzzers are open again.")
        return True

    def _on_test_buzz(self, device):
        if getattr(device, "kicked", False):
            return
        if not self._test_buzzers_active():
            return
        if device.team_id not in self.session.teams_by_id():
            return
        if self.phase is Phase.ONBOARDING:
            self.buzzer_test_counts[device.team_id] = (
                self.buzzer_test_counts.get(device.team_id, 0) + 1
            )
            self.buzzer_test_counts_changed.emit()
        play_wave("buzzer.wav", force=True)
        self.test_buzz.emit(device.team_id, device.id)

    def _on_buzz(self, device):
        if getattr(device, "kicked", False):
            return
        if self.phase is not Phase.PLAYING or self.current_question is None:
            return
        if self.buzz_team_id is not None or self.answered:
            return  # already resolved (controller gates too)
        if self.pending_buzz is not None:
            return  # first pre-read buzz already held
        if device.team_id in self.locked_out_team_ids:
            return  # answered wrong on this clue already
        question = self.current_question
        if question.boost and not self._boost_cancelled:
            # A boost question never accepts a phone buzz: the assigned team
            # gets the floor directly when its captain's wager is accepted.
            return
        if not self.read_confirmed and question.type == "text":
            # Mark the early buzz (hides the text while the player answers),
            # but start the answer immediately with the buzzer sound and allow
            # the host to judge Correct/Wrong right away.
            self.pending_buzz = device
            self.pending_buzz_changed.emit()
        self._start_answering(device)

    def _start_answering(self, device):
        play_wave("buzzer.wav")
        self.buzz_team_id = device.team_id
        self.buzz_device_name = device.name
        self.buzz_device_id = getattr(device, "id", None)
        self.awaiting_rebuzz = False
        self.last_judgment = None
        self._pause_media_for_buzz()
        self.controller.close_buzzers()
        self.buzz_winner.emit(device.team_id, device.name)

    def _on_wager(self, device, amount: int):
        if getattr(device, "kicked", False):
            return
        if self.phase is not Phase.PLAYING or not self.is_boost:
            return
        if self._boost_cancelled:
            return
        if self.buzz_team_id is not None or self.answered:
            return  # already answering - too late to wager
        if self.boost_team_id is None or device.team_id != self.boost_team_id:
            logger.warning("stray wager from %s ignored", device.name)
            return
        if not getattr(device, "captain", False):
            logger.warning("non-captain wager from %s ignored", device.name)
            return
        if self.active_wager is not None:
            return  # already wagered
        if (
            not isinstance(amount, int)
            or isinstance(amount, bool)
            or not (BOOST_MIN_WAGER <= amount <= BOOST_MAX_WAGER)
        ):
            logger.warning("out-of-range wager %r ignored", amount)
            return
        self.active_wager = int(amount)
        self.controller.close_prompts()
        self.boost_wagered.emit(self.active_wager)
        # The assigned team gets the floor as soon as the captain has wagered;
        # they do not need to buzz again.
        self._start_answering(device)
        self.moderator_note.emit(
            f"{self.team_name(self.boost_team_id)} wagers "
            f"{self.active_wager} - they have the floor."
        )

    def _drain_controller_events(self) -> None:
        poll = getattr(self.controller, "poll_events", None)
        if callable(poll):
            poll()

    def _on_fj_wager(self, device, wager: int):
        if getattr(device, "kicked", False):
            return
        if (
            self.phase is not Phase.FINAL
            or self._review_started
            or self.final_question_revealed
        ):
            return
        if not getattr(device, "captain", False):
            logger.warning("non-captain FJ wager from %s ignored", device.name)
            return
        team_id = device.team_id
        if team_id not in self.session.teams_by_id():
            return
        if (
            not isinstance(wager, int)
            or isinstance(wager, bool)
            or not (0 <= wager <= self.fj_cap_for(team_id))
        ):
            logger.warning("out-of-range FJ wager %r ignored", wager)
            return
        new_wager = int(wager)
        if self.fj_wagers.get(team_id) == new_wager:
            return
        was_complete = self.all_final_wagers_in()
        self.fj_wagers[team_id] = new_wager
        got = len(self.fj_wagers)
        total = len(self.session.teams)
        self.moderator_note.emit(
            f"Final Question: {got}/{total} teams wagered."
        )
        self.fj_submissions_changed.emit()
        if not was_complete and self.all_final_wagers_in():
            self.moderator_note.emit(
                "All wagers are in - show the Final Question when ready."
            )

    def all_final_wagers_in(self) -> bool:
        return all(
            team.id in self.fj_wagers for team in self.session.teams
        )

    def reveal_final_question(self) -> bool:
        """Reveal the Final Question once every team has wagered."""
        if self.phase is not Phase.FINAL or self._review_started:
            return False
        self._drain_controller_events()
        if self.phase is not Phase.FINAL or self._review_started:
            return False
        if self.final_question_revealed or not self.all_final_wagers_in():
            return False
        if not self.controller.prompt_fj_answer(self.fj_wagers):
            return False
        self.final_question_revealed = True
        self.fj_submissions_changed.emit()
        self.moderator_note.emit(
            "Final Question revealed - captains can submit their answers."
        )
        return True

    def _on_fj_answer(self, device, answer: str):
        if getattr(device, "kicked", False):
            return
        if (
            self.phase is not Phase.FINAL
            or self._review_started
            or not self.final_question_revealed
        ):
            return  # submissions closed / review already started
        if not getattr(device, "captain", False):
            logger.warning("non-captain FJ answer from %s ignored", device.name)
            return
        team_id = device.team_id
        if team_id not in self.session.teams_by_id():
            return
        if team_id not in self.fj_wagers:
            return
        if team_id in self.fj_submissions:
            self.moderator_note.emit(
                f"{self.team_name(team_id)} already submitted - duplicate ignored."
            )
            return
        answer = str(answer or "").strip()
        if not answer:
            return
        self.fj_submissions[team_id] = {
            "wager": int(self.fj_wagers[team_id]),
            "answer": answer,
        }
        got = len(self.fj_submissions)
        total = len(self.session.teams)
        self.moderator_note.emit(
            f"Final Question: {got}/{total} teams answered."
        )
        self.fj_submissions_changed.emit()

    # ------------------------------------------------------------------
    # boost assignment (called by the moderator panel)
    # ------------------------------------------------------------------

    def assign_boost(self, team_id: str) -> bool:
        """Assign the current boost clue to ``team_id`` and prompt the captain."""
        if (
            not self.is_boost
            or self.phase is not Phase.PLAYING
            or self._boost_cancelled
            or self.answered
            or self.answer_revealed
            or self.buzz_team_id is not None
        ):
            return False
        if self.boost_team_id is not None:
            self.moderator_note.emit("This boost is already assigned.")
            return False
        if team_id not in self.session.teams_by_id():
            self.moderator_note.emit("Unknown team.")
            return False
        self.boost_team_id = team_id
        self.controller.prompt_wager(
            team_id, BOOST_MIN_WAGER, BOOST_MAX_WAGER, label="BOOST!"
        )
        self.boost_assigned.emit(team_id)
        self.moderator_note.emit(
            f"Boost assigned to {self.team_name(team_id)} - waiting for wager."
        )
        return True

    # ------------------------------------------------------------------
    # final jeopardy
    # ------------------------------------------------------------------

    def fj_cap_for(self, team_id: str) -> int:
        """0..score for positive scores; up to 1000 when the score is negative."""
        score = self.scores.get(team_id, 0)
        return score if score >= 0 else FJ_NEGATIVE_SCORE_CAP

    def start_final(self):
        """Open Final Jeopardy submission for every team captain."""
        if self.phase is not Phase.PLAYING:
            return
        if self.buzzer_test_active:
            self.moderator_note.emit(
                "Stop the buzzer test before starting Final Question."
            )
            return
        had_question = self.current_question is not None
        self._board_before_final = (
            self.board_index if self.current_board is not None else None
        )
        self.buzzer_test_active = False
        self._teardown_question()
        self._clear_join_screen()
        if self.board_pending_advance:
            pending_board = self.current_board
            self.board_pending_advance = False
            if pending_board is not None:
                self.board_index += 1
                self.board_finished.emit(pending_board)
            self.board_pending_changed.emit()
        caps = {team.id: self.fj_cap_for(team.id) for team in self.session.teams}
        self._review_started = False
        self.fj_review_index = -1
        self.fj_wagers = {}
        self.final_question_revealed = False
        self.fj_submissions = {}
        self.fj_order = []
        self._fj_judged = set()
        self.controller.prompt_fj(caps)
        self._set_phase(Phase.FINAL)
        self.stage_changed.emit()
        if had_question:
            self.question_closed.emit()
        self.moderator_note.emit(
            "Final Question category shown - waiting for all team wagers."
        )

    def start_final_review(self):
        """Close submissions and begin the ascending-order review."""
        if (
            self.phase is not Phase.FINAL
            or self._review_started
            or not self.final_question_revealed
        ):
            return
        self._drain_controller_events()
        if (
            self.phase is not Phase.FINAL
            or self._review_started
            or not self.final_question_revealed
        ):
            return
        self._review_started = True
        self.controller.close_prompts()
        self.fj_order = sorted(
            (team.id for team in self.session.teams),
            key=lambda tid: self.scores.get(tid, 0),
        )
        self._fj_judged = set()
        self.fj_review_index = -1
        if not self.fj_order:
            self._finish_game()
            return
        self.fj_advance()

    def fj_advance(self):
        """Move to the next team in the review (or finish the game)."""
        if self.phase is not Phase.FINAL:
            return
        if not self.fj_order:
            if self.fj_review_index < 0:
                self._finish_game()
            return
        self.fj_review_index += 1
        if self.fj_review_index >= len(self.fj_order):
            self._finish_game()
            return
        team_id = self.fj_order[self.fj_review_index]
        sub = self.fj_submissions.get(team_id)
        self.fj_review_team.emit({
            "team_id": team_id,
            "team_name": self.team_name(team_id),
            "wager": sub["wager"] if sub else self.fj_wagers.get(team_id, 0),
            "answer": sub["answer"] if sub else "(no response submitted)",
            "score": self.scores.get(team_id, 0),
            "index": self.fj_review_index,
            "total": len(self.fj_order),
        })
        if sub is None:
            self._apply_fj_judgment(team_id, False)

    def _apply_fj_judgment(self, team_id: str, correct: bool):
        if team_id in self._fj_judged:
            return False  # already judged - never apply a wager twice
        self._fj_judged.add(team_id)
        sub = self.fj_submissions.get(team_id)
        wager = (
            sub["wager"]
            if sub is not None
            else self.fj_wagers.get(team_id, 0)
        )
        self.scores[team_id] = self.scores.get(team_id, 0) + (
            wager if correct else -wager
        )
        play_wave("right.wav" if correct else "wrong.wav")
        self.fj_judged.emit(correct, team_id)
        self.scores_changed.emit()
        return True

    def fj_judge(self, correct: bool):
        """Judge the team currently under review (wrong = -wager)."""
        if self.phase is not Phase.FINAL or not self._review_started:
            return
        if self.fj_review_index < 0 or self.fj_review_index >= len(self.fj_order):
            return
        team_id = self.fj_order[self.fj_review_index]
        if team_id in self._fj_judged:
            return
        self._apply_fj_judgment(team_id, correct)

    def _finish_game(self):
        self._clear_join_screen()
        self._set_phase(Phase.FINISHED)
        if not self.scores:
            self.game_finished.emit({"winners": [], "tie": False, "standings": []})
            self.stage_changed.emit()
            return
        best = max(self.scores.values())
        winners = sorted(tid for tid, s in self.scores.items() if s == best)
        standings = sorted(
            ({"team_id": tid, "name": self.team_name(tid), "score": s}
             for tid, s in self.scores.items()),
            key=lambda row: -row["score"],
        )
        play_wave("right.wav")
        self.game_finished.emit({
            "winners": winners,
            "tie": len(winners) > 1,
            "standings": standings,
        })
        self.stage_changed.emit()
        if len(winners) > 1:
            self.moderator_note.emit(
                "It's a tie between "
                + ", ".join(self.team_name(t) for t in winners) + "!"
            )
        else:
            self.moderator_note.emit(
                f"Winner: {self.team_name(winners[0])}!"
            )