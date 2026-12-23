"""NoParty game state machine.

Phases::

    LOBBY  ->  PLAYING  ->  FINAL  ->  FINISHED
               (boards)    (wagers + review)

Everything runs on the GUI thread. Buzzer events arrive from
:class:`jparty.controller.BuzzerController` via its ``event`` signal (already
marshalled onto the GUI thread by the controller's poll timer) and are handled
in :meth:`Game.handle_event`.

Clue flow (moderator-driven — there is no "player in control" logic):

1. The moderator picks a clue on the board (:meth:`Game.select_clue`).
   Its media loads and starts; the buzzers open for every team; the question
   is visible on the player display while the host reads it.
2. A buzz pauses all media/effects (buzz rule 2.3) and marks the winning
   team. A buzz that arrives *before* the host confirms the reading
   (:meth:`Game.confirm_read`, the ``read_confirmed`` flag) hides the
   question on the player display and is held; the host's "Question read"
   confirms the reading, makes the question visible again and hands the
   floor to the held buzzer.
3. The host judges correct/wrong (:meth:`Game.resolve_answer`):
   ``+value`` / ``-value`` (negative scoring), or ``±wager`` for a resolved
   boost question.

Boost questions (replaces the Daily Double):

1. The moderator assigns the clue to a team (:meth:`Game.assign_boost`).
2. That team's captain wagers a flat 0–1000 on their phone
   (:meth:`jparty.controller.BuzzerController.prompt_wager`).
3. Once the wager is accepted only that team may buzz; correct = ``+wager``,
   wrong = ``-wager``.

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
from enum import Enum

from PyQt6.QtCore import QObject, pyqtSignal

from jparty.audio import play_wave

logger = logging.getLogger(__name__)


class Phase(str, Enum):
    LOBBY = "lobby"
    PLAYING = "playing"
    FINAL = "final"
    FINISHED = "finished"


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
    read_confirmed_changed = pyqtSignal()    # player display may reveal text
    buzz_winner = pyqtSignal(str, str)       # (team_id, device_name)
    answer_resolved = pyqtSignal(bool, object)  # (correct, Question)
    question_closed = pyqtSignal()           # back to the board view
    scores_changed = pyqtSignal()
    board_finished = pyqtSignal(object)      # Board
    boost_assigned = pyqtSignal(str)         # team_id
    boost_wagered = pyqtSignal(int)
    boost_cancelled = pyqtSignal()
    fj_review_team = pyqtSignal(object)      # dict(team_id, team_name, wager,
                                             #      answer, index, total)
    fj_submissions_changed = pyqtSignal()    # a captain submitted / team removed
    fj_judged = pyqtSignal(bool, str)        # (correct, team_id)
    buzz_released = pyqtSignal()             # floor freed (kicked/removed buzzer)
    pending_buzz_changed = pyqtSignal()      # pre-read buzz held/released
    game_finished = pyqtSignal(object)       # dict(winners, tie, standings)
    moderator_note = pyqtSignal(str)         # transient status line
    session_changed = pyqtSignal(object)     # Session (loaded in the lobby)
    teams_changed = pyqtSignal()             # roster/name edited by host

    def __init__(self, session, controller, media):
        """``controller`` is a :class:`jparty.controller.BuzzerController`
        (duck-typed), ``media`` a :class:`jparty.media.QuestionMediaWidget`."""
        super().__init__()
        self.session = session
        self.controller = controller
        self.media = media
        # The lobby web page fetches the team list from the controller, so the
        # initial session's teams must be registered before anyone joins.
        self.controller.set_teams(self.session.teams)

        self.phase = Phase.LOBBY
        self.scores: dict[str, int] = {}

        # board progression
        self.board_order: list = []
        self.board_index = 0

        # current clue
        self.current_question = None
        self.read_confirmed = False
        self.buzz_team_id: str | None = None
        self.buzz_device_name: str | None = None
        self.buzz_device_id: str | None = None
        self.pending_buzz = None          # Device that buzzed pre-confirmation
        self.answered = False
        self._media_paused_by_buzz = False

        # boost state
        self.boost_team_id: str | None = None
        self.active_wager: int | None = None  # None => normal scoring
        self._boost_cancelled = False

        # final jeopardy state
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

    def team_name(self, team_id: str) -> str:
        for team in self.session.teams:
            if team.id == team_id:
                return team.name
        return team_id

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def load_session(self, session) -> bool:
        """Switch the loaded session while in the lobby."""
        if self.phase is not Phase.LOBBY:
            return False
        self._teardown_question()
        self.session = session
        self.scores = {}
        self.board_order = []
        self.board_index = 0
        self.fj_submissions = {}
        self.fj_order = []
        self.fj_review_index = -1
        self._fj_judged = set()
        self._review_started = False
        self.controller.set_teams(session.teams)
        self.session_changed.emit(session)
        self.teams_changed.emit()
        self.scores_changed.emit()
        return True

    def start_game(self, board_order) -> bool:
        """Begin a game with the moderator-chosen boards, in order."""
        board_order = list(board_order)
        if not board_order:
            self.moderator_note.emit("Pick at least one board to play.")
            return False
        had_question = self.current_question is not None
        self._teardown_question()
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
        self.fj_submissions = {}
        self.fj_order = []
        self.fj_review_index = -1
        self._fj_judged = set()
        self._review_started = False
        self.controller.set_teams(self.session.teams)
        self.controller.game_started(self.session.name)
        self._set_phase(Phase.PLAYING)
        self.scores_changed.emit()
        self.moderator_note.emit(
            f"Board {self.board_index + 1}/{len(board_order)}: "
            f"{self.current_board.name} — pick a clue."
        )
        return True

    def reset(self):
        """Back to the lobby (keeps the loaded session)."""
        had_question = self.current_question is not None
        self._teardown_question()
        if had_question:
            self.question_closed.emit()
        self.scores = {}
        self.board_order = []
        self.board_index = 0
        self.boost_team_id = None
        self.active_wager = None
        self.fj_submissions = {}
        self.fj_order = []
        self.fj_review_index = -1
        self._fj_judged = set()
        self._review_started = False
        self.controller.close_buzzers()
        self.controller.close_prompts()
        self.controller.game_reset()
        self._set_phase(Phase.LOBBY)
        self.scores_changed.emit()

    def _set_phase(self, phase: Phase):
        self.phase = phase
        self.phase_changed.emit(phase.value)

    # ------------------------------------------------------------------
    # clue selection & reading (moderator-driven)
    # ------------------------------------------------------------------

    def select_clue(self, question) -> bool:
        """Show ``question`` on the displays and open the buzzers."""
        if self.phase is not Phase.PLAYING:
            return False
        if getattr(question, "_played", False):
            self.moderator_note.emit("That clue has already been played.")
            return False
        self._teardown_question()

        question._played = True  # consumed the moment it is picked
        self.current_question = question
        self.read_confirmed = False
        self.answered = False
        self.pending_buzz = None

        try:
            self.media.load(question, self.session)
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
                "BOOST clue — assign it to a team so the captain can wager."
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
            # Someone buzzed before the reading was confirmed — hand them the
            # floor as soon as the host confirms the reading.
            device = self.pending_buzz
            self.pending_buzz = None
            self.pending_buzz_changed.emit()
            self._start_answering(device)

    def cancel_boost(self):
        """Abandon the boost wager prompt; the clue continues as a normal one."""
        if not self.is_boost or self._boost_cancelled:
            return
        if self.buzz_team_id is not None or self.answered:
            # Someone is already answering on the wager — too late to cancel.
            return
        self.controller.close_prompts()
        self.boost_team_id = None
        self.active_wager = None
        # The clue becomes a normal clue: drop any pre-read buzz that the old
        # boost team was holding so everyone starts level.
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        self._boost_cancelled = True
        self.controller.open_buzzers()
        if had_pending:
            self.pending_buzz_changed.emit()
            self._resume_buzz_paused_media()
        self.boost_cancelled.emit()
        self.moderator_note.emit("Boost cancelled — clue plays for everyone.")

    # ------------------------------------------------------------------
    # answering
    # ------------------------------------------------------------------

    def resolve_answer(self, correct: bool):
        """Host judges the buzzing team's answer."""
        if self.buzz_team_id is None or self.current_question is None:
            return
        if self.answered:
            return
        self.answered = True

        question = self.current_question
        team_id = self.buzz_team_id
        if self.active_wager is not None:
            delta = self.active_wager
        else:
            delta = question.value
        self.scores[team_id] = self.scores.get(team_id, 0) + (delta if correct else -delta)

        self.controller.send_answer_result(team_id, correct, question.answer)
        try:
            self.media.reveal()  # audio_video_reveal: video appears now
        except Exception:
            logger.exception("media reveal failed")
        self._resume_buzz_paused_media()
        play_wave("applause.wav" if correct else "stumped.wav")

        self.answer_resolved.emit(correct, question)
        self.scores_changed.emit()
        if self.active_wager is not None:
            self.moderator_note.emit(
                f"Boost resolved: {self.team_name(team_id)} "
                f"{'gained' if correct else 'lost'} {abs(delta)}."
            )

    def close_question(self):
        """Leave the clue view and return to the board."""
        if self.current_question is None:
            return
        board = self.current_board
        self._teardown_question()
        self.question_closed.emit()
        if board is not None and board.complete():
            self._finish_board(board)

    def skip_board(self):
        """Moderator ends the current board early (remaining clues stay unplayed)."""
        board = self.current_board
        if self.phase is not Phase.PLAYING or board is None:
            return
        had_question = self.current_question is not None
        self._teardown_question()
        if had_question:
            self.question_closed.emit()
        self._finish_board(board)

    def _finish_board(self, board):
        self.board_index += 1
        self.board_finished.emit(board)
        if self.board_index < len(self.board_order):
            self.moderator_note.emit(
                f"Board {self.board_index + 1}/{len(self.board_order)}: "
                f"{self.board_order[self.board_index].name} — pick a clue."
            )
        else:
            self.moderator_note.emit("All boards played — Final Jeopardy is ready.")

    def _teardown_question(self):
        self.current_question = None
        self.read_confirmed = False
        self.buzz_team_id = None
        self.buzz_device_name = None
        self.buzz_device_id = None
        had_pending = self.pending_buzz is not None
        self.pending_buzz = None
        if had_pending:
            self.pending_buzz_changed.emit()
        self.answered = False
        self.boost_team_id = None
        self.active_wager = None
        self._boost_cancelled = False
        self._media_paused_by_buzz = False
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
        self.fj_submissions.pop(team_id, None)
        if team_id in self.fj_order:
            idx = self.fj_order.index(team_id)
            self.fj_order.remove(team_id)
            if self.fj_review_index >= 0 and idx <= self.fj_review_index:
                self.fj_review_index -= 1

        was_buzz = self.buzz_team_id == team_id
        was_boost = self.boost_team_id == team_id
        was_pending = (
            self.pending_buzz is not None and self.pending_buzz.team_id == team_id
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
            if not was_buzz:
                self._resume_buzz_paused_media()

        if (
            self.phase is Phase.PLAYING
            and self.current_question is not None
            and not self.answered
            and self.buzz_team_id is None
            and (was_buzz or was_boost or was_pending)
        ):
            if was_buzz:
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
            if self.boost_team_id is not None and self.active_wager is not None:
                self.controller.open_buzzers(
                    allowed_team_ids={self.boost_team_id}
                )
            else:
                # Boost unassigned/unwagered: stay closed until assigned or
                # cancelled.
                self.controller.close_buzzers()
        else:
            self.controller.open_buzzers()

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

    def _resume_buzz_paused_media(self):
        if not self._media_paused_by_buzz:
            return
        self._media_paused_by_buzz = False
        try:
            self.media.resume()
        except Exception:
            logger.exception("could not resume media")

    def handle_device_kicked(self, device_id: str | None):
        """Release a held/winning buzz when the host kicks that device."""
        if not device_id or self.phase is not Phase.PLAYING:
            return
        if self.current_question is None or self.answered:
            return
        if self.pending_buzz is not None and getattr(
            self.pending_buzz, "id", None
        ) == device_id:
            self.pending_buzz = None
            self.pending_buzz_changed.emit()
            self._resume_buzz_paused_media()
            if self.buzz_team_id is None:
                self.controller.clear_buzz_winner()
                self.moderator_note.emit(
                    "Held buzz released — the kicked device is out."
                )
                self.buzz_released.emit()
        if self.buzz_device_id == device_id and self.buzz_team_id is not None:
            self.buzz_team_id = None
            self.buzz_device_name = None
            self.buzz_device_id = None
            self._resume_buzz_paused_media()
            self._reopen_buzzers_for_current_question()
            self.moderator_note.emit(
                "Buzzer released — another team can buzz now."
            )
            self.buzz_released.emit()

    # ------------------------------------------------------------------
    # media transport (moderator panel)
    # ------------------------------------------------------------------

    def pause_media(self):
        self._media_paused_by_buzz = False
        self.media.pause()

    def resume_media(self):
        self._media_paused_by_buzz = False
        self.media.resume()

    def restart_media(self):
        self._media_paused_by_buzz = False
        self.media.restart()

    def stop_media(self):
        self._media_paused_by_buzz = False
        self.media.stop()

    def open_spotify(self):
        """Open the current question's Spotify link (manual playback)."""
        if self.current_question is None or self.current_question.type != "spotify":
            return
        opener = getattr(self.media, "open_spotify", None)
        if callable(opener):
            opener()

    # ------------------------------------------------------------------
    # buzzer events (GUI thread, via controller.event)
    # ------------------------------------------------------------------

    def handle_event(self, kind: str, payload: dict):
        try:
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
            elif kind == "fj_answer":
                ev_round = payload.get("round")
                current = getattr(self.controller, "fj_round", None)
                if (
                    ev_round is not None
                    and current is not None
                    and ev_round != current
                ):
                    logger.debug(
                        "ignoring stale fj_answer from round %s (current %s)",
                        ev_round,
                        current,
                    )
                    return
                self._on_fj_answer(payload["device"], payload["wager"],
                                   payload["answer"])
            # "join"/"leave" only concern the moderator panel's device list.
        except Exception:
            logger.exception("error handling buzzer event %r", kind)

    def _on_buzz(self, device):
        if getattr(device, "kicked", False):
            return
        if self.phase is not Phase.PLAYING or self.current_question is None:
            return
        if self.buzz_team_id is not None or self.answered:
            return  # already resolved (controller gates too)
        if self.pending_buzz is not None:
            return  # first pre-read buzz already held
        question = self.current_question
        if question.boost and not self._boost_cancelled:
            # While a boost is assigned only the wager-accepted team may buzz.
            if (
                self.boost_team_id is None
                or self.active_wager is None
                or device.team_id != self.boost_team_id
            ):
                return
        if not self.read_confirmed:
            # Hold the buzz until the host confirms the reading — the question
            # is hidden on the player display while the buzz is held, and
            # media/effects freeze immediately (buzz rule 2.3).
            self._pause_media_for_buzz()
            self.pending_buzz = device
            self.pending_buzz_changed.emit()
            self.moderator_note.emit(
                f"{device.name} buzzed before the reading was confirmed — "
                "press 'Question read' to continue."
            )
            return
        self._start_answering(device)

    def _start_answering(self, device):
        self.buzz_team_id = device.team_id
        self.buzz_device_name = device.name
        self.buzz_device_id = getattr(device, "id", None)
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
            return  # already answering — too late to wager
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
        # Only the assigned team may buzz from now on.
        self.controller.open_buzzers(allowed_team_ids={self.boost_team_id})
        self.boost_wagered.emit(self.active_wager)
        self.moderator_note.emit(
            f"{self.team_name(self.boost_team_id)} wagers {self.active_wager}."
        )

    def _on_fj_answer(self, device, wager: int, answer: str):
        if getattr(device, "kicked", False):
            return
        if self.phase is not Phase.FINAL or self._review_started:
            return  # submissions closed / review already started
        if not getattr(device, "captain", False):
            logger.warning("non-captain FJ answer from %s ignored", device.name)
            return
        team_id = device.team_id
        if team_id not in self.session.teams_by_id():
            return
        if team_id in self.fj_submissions:
            self.moderator_note.emit(
                f"{self.team_name(team_id)} already submitted — duplicate ignored."
            )
            return
        if (
            not isinstance(wager, int)
            or isinstance(wager, bool)
            or not (0 <= wager <= self.fj_cap_for(team_id))
        ):
            logger.warning("out-of-range FJ wager %r ignored", wager)
            return
        answer = str(answer or "").strip()
        if not answer:
            return
        self.fj_submissions[team_id] = {"wager": int(wager), "answer": answer}
        got = len(self.fj_submissions)
        total = len(self.session.teams)
        self.moderator_note.emit(
            f"Final Jeopardy: {got}/{total} teams submitted."
        )
        self.fj_submissions_changed.emit()

    # ------------------------------------------------------------------
    # boost assignment (called by the moderator panel)
    # ------------------------------------------------------------------

    def assign_boost(self, team_id: str) -> bool:
        """Assign the current boost clue to ``team_id`` and prompt the captain."""
        if not self.is_boost or self.phase is not Phase.PLAYING or self._boost_cancelled:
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
        play_wave("dd.wav")
        self.boost_assigned.emit(team_id)
        self.moderator_note.emit(
            f"Boost assigned to {self.team_name(team_id)} — "
            "waiting for the captain's wager."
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
        had_question = self.current_question is not None
        self._teardown_question()
        if had_question:
            self.question_closed.emit()
        caps = {team.id: self.fj_cap_for(team.id) for team in self.session.teams}
        self._review_started = False
        self.fj_review_index = -1
        self.controller.prompt_fj(caps)
        self._set_phase(Phase.FINAL)
        play_wave("final.wav")
        self.moderator_note.emit(
            "Final Jeopardy — captains submit their wagers and answers."
        )

    def start_final_review(self):
        """Close submissions and begin the ascending-order review."""
        if self.phase is not Phase.FINAL or self._review_started:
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
            "wager": sub["wager"] if sub else 0,
            "answer": sub["answer"] if sub else "(no response submitted)",
            "score": self.scores.get(team_id, 0),
            "index": self.fj_review_index,
            "total": len(self.fj_order),
        })

    def fj_judge(self, correct: bool):
        """Judge the team currently under review (wrong = -wager)."""
        if self.phase is not Phase.FINAL or not self._review_started:
            return
        if self.fj_review_index < 0 or self.fj_review_index >= len(self.fj_order):
            return
        team_id = self.fj_order[self.fj_review_index]
        if team_id in self._fj_judged:
            return  # already judged — never apply a wager twice
        self._fj_judged.add(team_id)
        sub = self.fj_submissions.get(team_id)
        wager = sub["wager"] if sub else 0
        self.scores[team_id] = self.scores.get(team_id, 0) + (wager if correct else -wager)
        play_wave("applause.wav" if correct else "stumped.wav")
        self.fj_judged.emit(correct, team_id)
        self.scores_changed.emit()

    def _finish_game(self):
        self._set_phase(Phase.FINISHED)
        if not self.scores:
            self.game_finished.emit({"winners": [], "tie": False, "standings": []})
            return
        best = max(self.scores.values())
        winners = sorted(tid for tid, s in self.scores.items() if s == best)
        standings = sorted(
            ({"team_id": tid, "name": self.team_name(tid), "score": s}
             for tid, s in self.scores.items()),
            key=lambda row: -row["score"],
        )
        play_wave("applause.wav")
        self.game_finished.emit({
            "winners": winners,
            "tie": len(winners) > 1,
            "standings": standings,
        })
        if len(winners) > 1:
            self.moderator_note.emit(
                "It's a tie between "
                + ", ".join(self.team_name(t) for t in winners) + "!"
            )
        else:
            self.moderator_note.emit(
                f"Winner: {self.team_name(winners[0])}!"
            )