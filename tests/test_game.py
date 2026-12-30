"""Tests for :mod:`jparty.game` - the pure game state machine.

Uses a recording fake controller and fake media widget so the tests stay
completely headless and fast; the real controller is exercised separately in
``test_controller.py`` and the real UI in ``test_moderator.py``.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from jparty.game import (
    BOOST_MAX_WAGER,
    BOOST_MIN_WAGER,
    FJ_NEGATIVE_SCORE_CAP,
    Game,
    Phase,
)
from jparty.session import load_session

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"

TEAM_A = "quokkas"
TEAM_B = "snackpack"
TEAM_C = "narwhals"


class FakeController:
    def __init__(self):
        self.buzz_open = False
        self.allowed_team_ids = None
        self.buzz_round = 0
        self.wager_round = 0
        self.fj_round = 0
        self.clear_buzz_winner_calls = 0
        self.calls: list[tuple] = []

    def open_buzzers(self, allowed_team_ids=None):
        self.buzz_round += 1
        self.buzz_open = True
        self.allowed_team_ids = allowed_team_ids
        self.calls.append(("open_buzzers", allowed_team_ids))

    def close_buzzers(self):
        self.buzz_open = False
        self.calls.append(("close_buzzers",))

    def clear_buzz_winner(self):
        self.clear_buzz_winner_calls += 1
        self.calls.append(("clear_buzz_winner",))

    def prompt_wager(self, team_id, lo, hi, label="BOOST!"):
        self.wager_round += 1
        self.calls.append(("prompt_wager", team_id, lo, hi, label))

    def close_prompts(self):
        self.calls.append(("close_prompts",))

    def prompt_fj(self, max_wager):
        self.fj_round += 1
        self.calls.append(("prompt_fj", max_wager))

    def prompt_fj_answer(self, wagers=None):
        self.calls.append(("prompt_fj_answer", dict(wagers or {})))
        return True

    def send_answer_result(self, team_id, correct, answer):
        self.calls.append(("send_answer_result", team_id, correct, answer))

    def set_teams(self, teams):
        self.calls.append(("set_teams", [t.id for t in teams]))

    def game_started(self, name):
        self.calls.append(("game_started", name))

    def game_reset(self):
        self.calls.append(("game_reset",))

    def calls_of(self, name):
        return [c for c in self.calls if c[0] == name]


class FakeMedia:
    def __init__(self):
        self.loaded: list[str] = []
        self.cleared = 0
        self.paused = False
        self.has_media = False
        self.calls: list[str] = []
        self.reveal_answer: str | None = None

    def load(self, question, session):
        self.loaded.append(question.id)
        self.has_media = question.type != "text"
        self.paused = False
        self.calls.append("load")

    def clear(self):
        self.cleared += 1
        self.paused = False
        self.has_media = False
        self.calls.append("clear")

    def pause(self):
        self.paused = True
        self.calls.append("pause")

    def resume(self):
        self.paused = False
        self.calls.append("resume")

    def stop(self):
        self.paused = False
        self.calls.append("stop")

    def restart(self):
        self.paused = False
        self.calls.append("restart")

    def reveal(self, answer_text=None):
        self.reveal_answer = answer_text
        self.calls.append("reveal")

    def open_spotify(self):
        self.calls.append("open_spotify")


def device(name="Alice", team_id=TEAM_A, captain=False):
    return SimpleNamespace(
        id=f"dev-{name}-{team_id}",
        name=name,
        team_id=team_id,
        captain=captain,
        ws=None,
        kicked=False,
    )


@pytest.fixture
def sounds(monkeypatch):
    played: list[str] = []
    monkeypatch.setattr("jparty.game.play_wave", lambda name: played.append(name))
    return played


@pytest.fixture
def session():
    return load_session(SAMPLE_SESSION)


@pytest.fixture
def env(session, sounds):
    controller = FakeController()
    media = FakeMedia()
    game = Game(session, controller, media)
    return game, controller, media


def start(env, boards=None):
    game, controller, media = env
    if boards is None:
        boards = list(game.session.boards)
    assert game.start_game(boards)
    return game, controller, media


def first_clue(game, board_index=0, cat=None):
    """A non-boost text clue so tests stay deterministic."""
    board = game.session.boards[board_index]
    categories = board.categories if cat is None else [board.categories[cat]]
    for c in categories:
        for q in c.questions:
            if not q.boost and q.type == "text":
                return q
    for c in categories:
        for q in c.questions:
            if not q.boost:
                return q
    raise AssertionError("no non-boost clue")


def boost_clue(game):
    for board in game.session.boards:
        for category in board.categories:
            for q in category.questions:
                if q.boost:
                    return q
    raise AssertionError("sample session has no boost clue")


def test_correct_effect_answer_resumes_from_buzz_without_restart(env):
    game, _controller, media = start(env)
    question = next(
        q
        for board in game.session.boards
        for cat in board.categories
        for q in cat.questions
        if q.type in ("pixel_image", "zoom_image") and not q.boost
    )
    assert game.select_clue(question)
    game.handle_event("buzz", {"device": device()})
    assert media.calls[-1] == "pause"
    media.calls.clear()
    game.resolve_answer(True)
    assert "resume" in media.calls
    assert "restart" not in media.calls and "stop" not in media.calls


def test_language_state_is_independent_and_survives_reset(env):
    game, _controller, _media = env
    host_changes: list[str] = []
    display_changes: list[str] = []
    game.host_language_changed.connect(host_changes.append)
    game.display_language_changed.connect(display_changes.append)
    assert game.host_language == "en"
    assert game.display_language == "en"
    assert game.set_host_language("de") is True
    assert game.set_host_language("de") is False
    assert game.set_host_language("fr") is False
    assert game.display_language == "en"
    assert game.set_display_language("de") is True
    assert host_changes == ["de"]
    assert display_changes == ["de"]
    start(env)
    game.reset()
    assert game.host_language == "de"
    assert game.display_language == "de"


def test_correct_answer_uses_display_language_for_phone_and_caption(env):
    game, controller, media = env
    question = first_clue(game)
    question.translations = {
        "de": {
            "question": "Deutsche Frage?",
            "answer": "Deutsche Antwort.",
        }
    }
    start(env)
    game.set_host_language("en")
    game.set_display_language("de")
    assert game.select_clue(question)
    game.confirm_read()
    game.handle_event("buzz", {"device": device()})
    game.resolve_answer(True)
    result = controller.calls_of("send_answer_result")[-1]
    assert result[2] is True
    assert result[3] == "Deutsche Antwort."
    assert media.reveal_answer == "Deutsche Antwort."


# --------------------------------------------------------------------------
# lifecycle
# --------------------------------------------------------------------------


class TestLifecycle:
    def test_starts_in_lobby(self, env):
        game, controller, media = env
        assert game.phase is Phase.LOBBY
        assert game.current_board is None

    def test_init_registers_session_teams_with_controller(self, session, sounds):
        controller = FakeController()
        Game(session, controller, FakeMedia())
        calls = controller.calls_of("set_teams")
        assert calls and calls[-1][1] == [t.id for t in session.teams]

    def test_start_game_initialises_scores_and_teams(self, env):
        game, controller, media = start(env)
        assert game.phase is Phase.PLAYING
        assert game.scores == {TEAM_A: 0, TEAM_B: 0, TEAM_C: 0}
        assert game.board_index == 0
        assert game.current_board.id == "board-1"
        assert controller.calls_of("set_teams")
        assert controller.calls_of("game_started")

    def test_start_game_requires_boards(self, env):
        game, controller, media = env
        assert game.start_game([]) is False
        assert game.phase is Phase.LOBBY

    def test_start_game_honours_board_order(self, env):
        game, controller, media = env
        boards = list(reversed(game.session.boards))
        assert game.start_game(boards)
        assert [b.id for b in game.board_order] == [
            "board-3",
            "board-2",
            "board-1",
        ]
        assert game.current_board.id == "board-3"

    def test_reset_returns_to_lobby(self, env):
        game, controller, media = start(env)
        start_question(game, first_clue(game))
        game.reset()
        assert game.phase is Phase.LOBBY
        assert game.scores == {}
        assert game.board_order == []
        assert game.current_question is None
        assert controller.calls_of("game_reset")
        assert media.cleared >= 1

    def test_reset_clears_played_flags_for_replay(self, env):
        game, controller, media = start(env)
        q = first_clue(game)
        assert game.select_clue(q)
        game.close_question()
        assert q._played is True
        game.reset()
        assert game.start_game(game.session.boards)
        assert q._played is False
        assert game.select_clue(q) is True


def start_question(game, question):
    assert game.select_clue(question)
    game.confirm_read()
    return question


# --------------------------------------------------------------------------
# clue selection / reading / buzzing
# --------------------------------------------------------------------------


class TestClueFlow:
    def test_select_clue_loads_media_opens_buzzers_and_emits(self, env):
        game, controller, media = env
        start(env)
        q = first_clue(game)
        selected = []
        game.question_selected.connect(lambda question, board: selected.append((question, board)))
        assert game.select_clue(q)
        assert game.current_question is q
        assert game.read_confirmed is False
        assert controller.buzz_open is True
        assert media.loaded == [q.id]
        assert selected == [(q, game.session.boards[0])]
        assert q._played is True

    def test_select_clue_rejects_already_played_clue(self, env):
        game, controller, media = env
        start(env)
        q = first_clue(game)
        assert game.select_clue(q)
        game.close_question()
        assert game.select_clue(q) is False

    def test_select_clue_requires_playing_phase(self, env):
        game, controller, media = env
        q = first_clue(game)
        assert game.select_clue(q) is False

    def test_buzz_claims_floor_and_pauses_media(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        winners = []
        game.buzz_winner.connect(lambda team, name: winners.append((team, name)))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id == TEAM_A
        assert game.buzz_device_name == "Alice"
        assert media.paused is True  # buzz rule 2.3 applies immediately
        assert controller.buzz_open is False
        assert winners == [(TEAM_A, "Alice")]

    def test_second_buzz_ignored_once_team_is_answering(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id == TEAM_A

    def test_reset_buzz_releases_floor_resumes_media_and_reopens(self, env):
        game, controller, media = env
        start(env)
        q = first_clue(game)
        game.select_clue(q)
        game.confirm_read()
        released = []
        game.buzz_released.connect(lambda: released.append(True))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id == TEAM_A
        assert media.paused is True
        assert game.reset_buzz() is True
        assert game.buzz_team_id is None
        assert game.buzz_device_name is None
        assert game.buzz_device_id is None
        assert game.last_judgment is None
        assert game.answered is False
        assert game.read_confirmed is True
        assert media.paused is False
        assert controller.buzz_open is True
        assert released == [True]
        assert game.scores[TEAM_A] == 0
        assert game.reset_buzz() is False

    def test_reset_early_buzz_restores_text_without_confirming_read(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.pending_buzz is not None
        assert game.buzz_team_id == TEAM_A
        assert game.read_confirmed is False
        assert game.reset_buzz() is True
        assert game.pending_buzz is None
        assert game.buzz_team_id is None
        assert game.read_confirmed is False
        assert game.phase is Phase.PLAYING
        assert media.paused is False
        assert controller.buzz_open is True
        game.confirm_read()
        assert game.read_confirmed is True
        assert game.buzz_team_id is None

    def test_reset_buzz_resumes_media_paused_by_buzz(self, env):
        game, controller, media = env
        start(env)
        q = next(
            clue
            for board in game.session.boards
            for cat in board.categories
            for clue in cat.questions
            if clue.type == "image" and not clue.boost
        )
        game.select_clue(q)
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id == TEAM_B
        assert media.paused is True
        assert game.reset_buzz() is True
        assert game.buzz_team_id is None
        assert media.paused is False
        assert controller.buzz_open is True

    def test_reset_buzz_keeps_rebuzz_cleanup_for_locked_out_teams(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        game.confirm_read()
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        game.resolve_answer(False)  # A locked out; buzzers open for B and C
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id == TEAM_B
        assert game.reset_buzz() is True
        assert game.awaiting_rebuzz is True
        assert controller.buzz_open is True

        # Removing every remaining eligible team closes buzzers and ends play.
        game.session.teams[:] = [
            team for team in game.session.teams if team.id == TEAM_A
        ]
        game.forget_team(TEAM_B)
        game.forget_team(TEAM_C)
        assert controller.buzz_open is False
        assert game.awaiting_rebuzz is False
        assert game.answered is True

    def test_reset_buzz_rejected_for_boost_floor(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        game.handle_event(
            "wager", {"device": device("Bob", TEAM_B, True), "amount": 200}
        )
        assert game.buzz_team_id == TEAM_B
        assert game.reset_buzz() is False
        assert game.buzz_team_id == TEAM_B

    def test_buzz_ignored_without_question(self, env):
        game, controller, media = env
        start(env)
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id is None

    def test_buzz_before_read_confirmed_starts_answer_and_plays_sound(
        self, env, sounds
    ):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        winners = []
        game.buzz_winner.connect(lambda team, name: winners.append((team, name)))
        pending_events = []
        game.pending_buzz_changed.connect(lambda: pending_events.append(True))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id == TEAM_A
        assert game.buzz_device_name == "Alice"
        assert game.pending_buzz is not None
        assert game.pending_buzz.team_id == TEAM_A
        assert game.read_confirmed is False
        assert media.paused is True
        assert controller.buzz_open is False
        assert winners == [(TEAM_A, "Alice")]
        assert pending_events == [True]
        assert sounds[-1] == "buzzer.wav"

    def test_confirm_read_reveals_question_during_early_buzz(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        winners = []
        game.buzz_winner.connect(lambda team, name: winners.append((team, name)))
        pending_events = []
        game.pending_buzz_changed.connect(lambda: pending_events.append(True))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.pending_buzz is not None
        assert game.buzz_team_id == TEAM_A
        read_events = []
        game.read_confirmed_changed.connect(lambda: read_events.append(True))
        game.confirm_read()
        assert game.read_confirmed is True
        assert game.pending_buzz is None
        assert game.buzz_team_id == TEAM_A
        assert game.buzz_device_name == "Alice"
        assert media.paused is True
        assert controller.buzz_open is False
        assert winners == [(TEAM_A, "Alice")]
        assert read_events == [True]
        assert pending_events == [True, True]

    def test_early_buzz_correct_shows_question_before_show_answer(
        self, env, sounds
    ):
        game, controller, media = env
        start(env)
        q = first_clue(game)
        game.select_clue(q)
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.pending_buzz is not None
        game.resolve_answer(True)
        assert game.scores[TEAM_A] == q.value
        assert game.last_judgment is True
        assert game.answered is True
        assert game.answer_revealed is False
        assert game.read_confirmed is True
        assert game.pending_buzz is None
        assert game.buzz_team_id is None
        assert game.question_visible is True
        assert media.paused is False
        assert "reveal" not in media.calls
        assert sounds[-1] == "right.wav"

        game.reveal_answer()
        assert game.answer_revealed is True
        assert game.answered is True
        assert "reveal" in media.calls

    def test_early_buzz_wrong_reopens_buzzers_and_keeps_reading_gate(
        self, env
    ):
        game, controller, media = env
        start(env)
        q = first_clue(game)
        game.select_clue(q)
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        game.resolve_answer(False)
        assert game.scores[TEAM_A] == -q.value
        assert game.answer_revealed is False
        assert game.read_confirmed is False
        assert game.pending_buzz is None
        assert game.buzz_team_id is None
        assert game.awaiting_rebuzz is True
        assert controller.buzz_open is True
        assert media.paused is False

        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.pending_buzz is not None
        assert game.pending_buzz.team_id == TEAM_B
        assert game.buzz_team_id == TEAM_B
        assert controller.buzz_open is False

    def test_confirm_read_without_buzz_just_marks_read(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        game.confirm_read()
        assert game.read_confirmed is True
        assert game.buzz_team_id is None
        assert controller.buzz_open is True
        game.confirm_read()
        assert game.read_confirmed is True

    def test_confirm_read_ignored_without_question(self, env):
        game, controller, media = env
        start(env)
        game.confirm_read()
        assert game.read_confirmed is False

    def test_buzz_after_read_confirmed_claims_floor(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        game.confirm_read()
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id == TEAM_B
        assert game.pending_buzz is None
        assert media.paused is True
        assert controller.buzz_open is False

    @pytest.mark.parametrize(
        "qtype", ["image", "pixel_image", "zoom_image", "audio"]
    )
    def test_media_question_buzz_skips_read_confirmation(self, env, qtype):
        game, controller, media = env
        start(env)
        q = next(
            clue
            for board in game.session.boards
            for cat in board.categories
            for clue in cat.questions
            if clue.type == qtype and not clue.boost
        )
        game.select_clue(q)
        assert game.read_confirmed is True
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.pending_buzz is None
        assert game.buzz_team_id == TEAM_A
        assert media.paused is True
        assert game.question_visible is True
        assert controller.buzz_open is False

    def test_boost_question_starts_read_confirmed(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        assert game.read_confirmed is True
        assert game.pending_buzz is None

    def test_cancel_boost_requires_read_confirmation(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        game.cancel_boost()
        assert game.read_confirmed is False
        game.handle_event("buzz", {"device": device("Cara", TEAM_C)})
        assert game.buzz_team_id == TEAM_C
        assert game.pending_buzz is not None
        assert media.paused is True
        assert controller.buzz_open is False
        game.confirm_read()
        assert game.buzz_team_id == TEAM_C
        assert game.pending_buzz is None
        assert game.read_confirmed is True
        assert controller.buzz_open is False

    def test_forget_team_pending_buzz_releases_controller_lock(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.pending_buzz is not None
        game.forget_team(TEAM_A)
        assert game.pending_buzz is None
        assert controller.buzz_open is True
        assert controller.calls_of("open_buzzers")
        assert media.paused is False
        game.confirm_read()
        assert game.buzz_team_id is None

    def test_kick_releases_early_buzz(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        alice = device("Alice", TEAM_A)
        released = []
        game.buzz_released.connect(lambda: released.append(True))
        game.handle_event("buzz", {"device": alice})
        assert game.pending_buzz is not None
        assert game.buzz_team_id == TEAM_A
        game.handle_device_kicked(alice.id)
        assert game.pending_buzz is None
        assert game.buzz_team_id is None
        assert media.paused is False
        assert len(released) == 1
        assert controller.buzz_open is True
        game.confirm_read()
        assert game.buzz_team_id is None

    def test_reveal_answer_clears_pending_buzz(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(first_clue(game))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.pending_buzz is not None
        game.reveal_answer()
        assert game.pending_buzz is None
        assert game.answer_revealed is True
        assert media.paused is False
        game.confirm_read()
        assert game.buzz_team_id is None


# --------------------------------------------------------------------------
# judging & scoring (negative scoring!)
# --------------------------------------------------------------------------


class TestAnswering:
    def _buzzed(self, env, question=None):
        game, controller, media = env
        q = question or first_clue(game)
        start_question(game, q)
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        return q

    def test_correct_answer_adds_value(self, env):
        game, controller, media = env
        start(env)
        q = self._buzzed(env)
        game.resolve_answer(True)
        assert game.scores[TEAM_A] == q.value
        assert ("send_answer_result", TEAM_A, True, q.answer) in controller.calls
        assert "reveal" in media.calls
        assert "resume" in media.calls  # pause-on-buzz is lifted on judging
        assert media.paused is False

    def test_wrong_answer_subtracts_value_negative_scoring(self, env):
        game, controller, media = env
        start(env)
        q = self._buzzed(env)
        game.resolve_answer(False)
        assert game.scores[TEAM_A] == -q.value

    def test_scores_can_go_negative_over_several_clues(self, env):
        game, controller, media = env
        start(env)
        q = self._buzzed(env)
        game.resolve_answer(False)
        game.close_question()
        q2 = first_clue(game, cat=1)
        self._buzzed(env, q2)
        game.resolve_answer(False)
        assert game.scores[TEAM_A] == -(q.value + q2.value)
        assert game.scores[TEAM_A] < 0

    def test_resolve_answer_only_once(self, env):
        game, controller, media = env
        start(env)
        q = self._buzzed(env)
        game.resolve_answer(True)
        game.resolve_answer(False)
        assert game.scores[TEAM_A] == q.value

    def test_resolve_without_buzz_is_noop(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        game.resolve_answer(True)
        assert game.scores[TEAM_A] == 0

    def test_wrong_answer_hides_answer_and_reopens_for_other_teams(self, env):
        game, controller, media = env
        start(env)
        q = self._buzzed(env)
        game.resolve_answer(False)
        assert game.scores[TEAM_A] == -q.value
        assert game.answer_revealed is False
        assert game.awaiting_rebuzz is True
        assert game.answered is False
        assert controller.buzz_open is True
        assert controller.allowed_team_ids == {TEAM_B, TEAM_C}
        assert ("send_answer_result", TEAM_A, False, "") in controller.calls

        # locked-out team cannot buzz again; another team can
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id is None
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id == TEAM_B
        game.resolve_answer(True)
        assert game.scores[TEAM_B] == q.value
        assert game.answer_revealed is True
        assert game.answered is True
        assert ("send_answer_result", TEAM_B, True, q.answer) in controller.calls

    def test_wrong_answers_until_all_teams_locked_out(self, env):
        game, controller, media = env
        start(env)
        q = self._buzzed(env)
        game.resolve_answer(False)
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id == TEAM_B
        game.resolve_answer(False)
        game.handle_event("buzz", {"device": device("Cara", TEAM_C)})
        assert game.buzz_team_id == TEAM_C
        game.resolve_answer(False)
        assert game.answered is True
        assert game.awaiting_rebuzz is False
        assert controller.buzz_open is False
        assert game.answer_revealed is False
        assert all(game.scores[t] == -q.value for t in (TEAM_A, TEAM_B, TEAM_C))

    def test_reveal_answer_ends_rebuzz_and_blocks_further_buzzes(self, env):
        game, controller, media = start(env)
        q = self._buzzed(env)
        game.resolve_answer(False)
        assert game.awaiting_rebuzz is True
        assert controller.buzz_open is True
        game.reveal_answer()
        assert game.answer_revealed is True
        assert game.answered is True
        assert game.awaiting_rebuzz is False
        assert controller.buzz_open is False
        game.handle_event("buzz", {"device": device("Bob", TEAM_B)})
        assert game.buzz_team_id is None
        assert game.scores[TEAM_B] == 0

    def test_roster_changes_mid_rebuzz_reconcile_buzzers(self, env):
        from jparty.session import Team

        game, controller, media = start(env)
        self._buzzed(env)
        game.resolve_answer(False)
        assert controller.allowed_team_ids == {TEAM_B, TEAM_C}
        game.session.teams.append(Team(id="delta", name="Delta"))
        game.refresh_buzzers_after_roster_change()
        assert controller.allowed_team_ids == {TEAM_B, TEAM_C, "delta"}
        # removing all remaining eligible teams ends the waiting state
        for tid in (TEAM_B, TEAM_C, "delta"):
            game.session.teams[:] = [t for t in game.session.teams if t.id != tid]
            game.forget_team(tid)
        assert controller.buzz_open is False
        assert game.awaiting_rebuzz is False
        assert game.answered is True

    def test_kicking_boost_answering_phone_closes_buzzers_and_allows_cancel(self, env):
        game, controller, media = start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        bob = device("Bob", TEAM_B, captain=True)
        game.handle_event("wager", {"device": bob, "amount": 200})
        assert game.buzz_team_id == TEAM_B
        game.handle_device_kicked(bob.id)
        assert game.buzz_team_id is None
        assert game.boost_team_id == TEAM_B
        assert game.active_wager == 200
        assert controller.buzz_open is False
        game.cancel_boost()
        assert game.boost_team_id is None
        assert game.active_wager is None
        assert controller.buzz_open is True

    def test_boost_wrong_does_not_reopen_or_reveal_video(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        bob = device("Bob", TEAM_B, True)
        game.handle_event("wager", {"device": bob, "amount": 300})
        game.reveal_boost_question()
        game.resolve_answer(False)
        assert game.scores[TEAM_B] == -300
        assert game.answered is True
        assert game.awaiting_rebuzz is False
        assert game.answer_revealed is False
        assert controller.buzz_open is False
        assert "reveal" not in media.calls

    def test_sounds_played_for_correct_and_wrong(self, env, sounds):
        game, controller, media = env
        start(env)
        self._buzzed(env)
        game.resolve_answer(True)
        assert sounds[-1] == "right.wav"
        game.close_question()
        self._buzzed(env, first_clue(game, cat=1))
        game.resolve_answer(False)
        assert sounds[-1] == "wrong.wav"


# --------------------------------------------------------------------------
# boost
# --------------------------------------------------------------------------


class TestBoost:
    def test_boost_clue_does_not_open_buzzers(self, env):
        game, controller, media = env
        start(env)
        q = boost_clue(game)
        assert q.boost
        game.select_clue(q)
        assert controller.buzz_open is False

    def test_assign_boost_prompts_team_captain_with_flat_range(self, env):
        game, controller, media = env
        start(env)
        q = boost_clue(game)
        game.select_clue(q)
        assigned = []
        game.boost_assigned.connect(assigned.append)
        assert game.assign_boost(TEAM_B) is True
        assert game.boost_team_id == TEAM_B
        assert assigned == [TEAM_B]
        assert (
            "prompt_wager",
            TEAM_B,
            BOOST_MIN_WAGER,
            BOOST_MAX_WAGER,
            "BOOST!",
        ) in controller.calls

    def test_assign_boost_unknown_team_rejected(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        assert game.assign_boost("ghost") is False

    def test_assign_boost_requires_boost_clue(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        assert game.assign_boost(TEAM_B) is False

    def test_wager_gives_assigned_team_the_floor(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        wagered = []
        game.boost_wagered.connect(wagered.append)
        game.handle_event(
            "wager",
            {"device": device("Bob", TEAM_B, captain=True), "amount": 450},
        )
        assert game.active_wager == 450
        # no extra buzz needed: the boost team is handed the floor directly
        assert game.buzz_team_id == TEAM_B
        assert game.buzz_device_name == "Bob"
        # ...but the question (and its media) stays hidden/paused until the
        # host reveals it
        assert game.question_visible is False
        assert media.paused is True
        game.reveal_boost_question()
        assert game.question_visible is True
        assert media.paused is False
        assert controller.buzz_open is False
        assert wagered == [450]
        assert controller.calls_of("close_prompts")

    def test_wager_from_unassigned_team_ignored(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        game.handle_event("wager", {"device": device("Alice", TEAM_A), "amount": 500})
        assert game.active_wager is None
        assert controller.buzz_open is False

    def test_duplicate_wager_ignored(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        dev = device("Bob", TEAM_B, captain=True)
        game.handle_event("wager", {"device": dev, "amount": 100})
        game.handle_event("wager", {"device": dev, "amount": 900})
        assert game.active_wager == 100

    @pytest.mark.parametrize("wagered,correct,expected", [
        (600, True, 600),
        (600, False, -600),
        (0, True, 0),
        (0, False, 0),
        (1000, True, 1000),
        (1000, False, -1000),
    ])
    def test_boost_scoring_uses_wager(self, env, wagered, correct, expected):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_A)
        game.handle_event(
            "wager",
            {"device": device("Alice", TEAM_A, True), "amount": wagered},
        )
        # after the wager the boost team already has the floor, but the
        # question stays hidden until the host reveals it
        assert game.buzz_team_id == TEAM_A
        assert game.question_visible is False
        game.reveal_boost_question()
        assert game.question_visible is True
        game.resolve_answer(correct)
        assert game.scores[TEAM_A] == expected

    def test_other_team_buzz_ignored_on_boost(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        game.handle_event(
            "wager", {"device": device("Bob", TEAM_B, True), "amount": 200}
        )
        assert game.buzz_team_id == TEAM_B
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id == TEAM_B

    def test_cancel_boost_reopens_clue_for_everyone(self, env):
        game, controller, media = env
        start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        game.cancel_boost()
        assert game.boost_team_id is None
        assert game.active_wager is None
        assert controller.buzz_open is True
        assert controller.allowed_team_ids is None
        assert controller.calls_of("close_prompts")

    def test_wager_ignored_outside_boost_clue(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        game.handle_event("wager", {"device": device("Alice", TEAM_A), "amount": 100})
        assert game.active_wager is None


# --------------------------------------------------------------------------
# board progression
# --------------------------------------------------------------------------


class TestBoardProgression:
    def test_close_question_emits_and_clears(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        closed = []
        game.question_closed.connect(lambda: closed.append(True))
        game.close_question()
        assert closed == [True]
        assert game.current_question is None
        assert media.cleared >= 1
        assert game.board_index == 0

    def test_completing_board_waits_for_host_then_advances(self, env):
        game, controller, media = env
        start(env)
        finished = []
        game.board_finished.connect(lambda board: finished.append(board.id))
        board = game.session.boards[0]
        clues = [q for c in board.categories for q in c.questions]
        for q in clues[:-1]:
            q._played = True
        last = clues[-1]
        assert game.select_clue(last)
        game.close_question()
        # completing a board does NOT auto-advance any more
        assert game.board_pending_advance is True
        assert finished == []
        assert game.board_index == 0
        assert game.current_board is board
        game.continue_after_board()
        assert game.board_pending_advance is False
        assert finished == ["board-1"]
        assert game.board_index == 1
        assert game.current_board.id == "board-2"

    def test_completing_last_board_continue_starts_final(self, env):
        game, controller, media = env
        assert game.start_game([game.session.boards[0]])
        finished = []
        game.board_finished.connect(lambda board: finished.append(board.id))
        board = game.session.boards[0]
        clues = [q for c in board.categories for q in c.questions]
        for q in clues[:-1]:
            q._played = True
        game.select_clue(clues[-1])
        game.close_question()
        assert game.board_pending_advance is True
        assert game.phase is Phase.PLAYING
        assert controller.calls_of("prompt_fj") == []
        # same advance control triggers Final Jeopardy on the last board
        game.continue_after_board()
        assert finished == ["board-1"]
        assert game.board_index == 1
        assert game.board_pending_advance is False
        assert game.phase is Phase.FINAL
        assert controller.calls_of("prompt_fj")

    def test_board_pending_signal_guards_and_skip_while_pending(self, env):
        game, controller, media = env
        start(env)
        changed = []
        finished = []
        notes = []
        game.board_pending_changed.connect(lambda: changed.append(True))
        game.board_finished.connect(lambda board: finished.append(board.id))
        game.moderator_note.connect(notes.append)
        board = game.session.boards[0]
        clues = [q for c in board.categories for q in c.questions]
        for q in clues[:-1]:
            q._played = True
        game.select_clue(clues[-1])
        game.close_question()
        assert game.board_pending_advance is True
        assert changed == [True]
        assert finished == []
        # picking a next-board clue while the board is waiting is rejected
        next_clue = game.session.boards[1].categories[0].questions[0]
        assert game.select_clue(next_clue) is False
        assert game.current_question is None
        assert next_clue._played is False
        assert any("advance" in n for n in notes)
        # skipping while pending finishes the board exactly once
        game.skip_board()
        assert finished == ["board-1"]
        assert game.board_index == 1
        assert game.board_pending_advance is False
        # continuing with nothing pending mid-game is a no-op
        changed.clear()
        game.continue_after_board()
        assert game.board_index == 1
        assert finished == ["board-1"]
        assert changed == []

    def test_continue_ignored_while_question_open_and_early_final_emits_finished(self, env):
        game, controller, media = env
        assert game.start_game([game.session.boards[0]])
        finished = []
        game.board_finished.connect(lambda board: finished.append(board.id))
        board = game.session.boards[0]
        clues = [q for c in board.categories for q in c.questions]
        for q in clues[:-1]:
            q._played = True
        game.select_clue(clues[-1])
        # while a clue is open, continue_after_board must not advance/start Final
        game.board_pending_advance = True
        game.continue_after_board()
        assert game.phase is Phase.PLAYING
        assert game.current_question is clues[-1]
        assert game.board_pending_advance is True
        game.board_pending_advance = False
        game.close_question()
        assert game.board_pending_advance is True
        # early sidebar Start Final from a pending last board reports finished once
        game.start_final()
        assert game.phase is Phase.FINAL
        assert game.board_pending_advance is False
        assert finished == ["board-1"]
        assert game.board_index == 1

    def test_reset_and_load_session_clear_pending_advance(self, env):
        game, controller, media = env
        start(env)
        changed = []
        game.board_pending_changed.connect(lambda: changed.append(True))
        game.board_pending_advance = True
        game.reset()
        assert game.board_pending_advance is False
        assert game.board_order == []
        assert changed == [True]
        # otherwise pending cleared in load_session should emit too
        game.board_pending_advance = True
        changed.clear()
        assert game.load_session(game.session)
        assert game.board_pending_advance is False
        assert changed == [True]

    def test_skipped_last_board_continue_guard_with_open_question(self, env):
        game, controller, media = env
        assert game.start_game([game.session.boards[0]])
        game.skip_board()
        assert game.current_board is None
        # reopen a clue programmatically after skipping the last board
        clue = first_clue(game)
        assert game.select_clue(clue)
        game.continue_after_board()
        assert game.phase is Phase.PLAYING
        assert game.current_question is clue

    def test_skip_board_advances(self, env):
        game, controller, media = env
        start(env)
        finished = []
        game.board_finished.connect(lambda board: finished.append(board.id))
        notes = []
        game.moderator_note.connect(notes.append)
        game.skip_board()
        assert finished == ["board-1"]
        assert game.board_index == 1
        assert game.current_board.id == "board-2"

    def test_skip_last_board_leaves_no_current_board(self, env):
        game, controller, media = env
        boards = list(game.session.boards)
        game.start_game(boards)
        notes = []
        game.moderator_note.connect(notes.append)
        for _ in boards:
            game.skip_board()
        assert game.board_index == len(boards)
        assert game.current_board is None
        assert any("Final Question is ready" in n for n in notes)
        # the same continue action starts Final Question after a skipped last board
        game.continue_after_board()
        assert game.phase is Phase.FINAL

    def test_configure_boards_updates_multiplier_live(self, env):
        game, controller, media = env
        start(env)
        board = game.session.boards[0]
        changed = []
        game.board_changed.connect(lambda: changed.append(True))
        assert game.configure_boards({board.id: 2.0}, set()) is True
        assert board.multiplier == 2.0
        assert board.categories[0].questions[0].value == 200
        assert board.categories[0].questions[4].value == 1000
        assert changed == [True]

    def test_configure_boards_skips_future_board(self, env):
        game, controller, media = env
        start(env)
        third = game.board_order[2]
        assert game.configure_boards({}, {third.id}) is True
        assert third not in game.board_order
        assert game.current_board is game.session.boards[0]
        game.skip_board()
        game.skip_board()
        assert game.current_board is None
        game.continue_after_board()
        assert game.phase is Phase.FINAL

    def test_configure_boards_requires_no_open_question(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        board = game.session.boards[0]
        old = board.multiplier
        assert game.configure_boards({board.id: 2.0}, set()) is False
        assert board.multiplier == old

    def test_skip_board_ignored_outside_playing(self, env):
        game, controller, media = env
        game.skip_board()
        assert game.board_index == 0


# --------------------------------------------------------------------------
# moderator extras
# --------------------------------------------------------------------------


class TestModeratorExtras:
    def test_adjust_score_adds_and_deducts(self, env):
        game, controller, media = env
        start(env)
        changed = []
        game.scores_changed.connect(lambda: changed.append(True))
        game.adjust_score(TEAM_B, 300)
        game.adjust_score(TEAM_B, -50)
        assert game.scores[TEAM_B] == 250
        assert len(changed) == 2

    def test_adjust_score_unknown_team_noop(self, env):
        game, controller, media = env
        start(env)
        game.adjust_score("ghost", 100)
        assert "ghost" not in game.scores

    def test_media_transport_delegates(self, env):
        game, controller, media = env
        start(env)
        start_question(game, first_clue(game))
        game.pause_media()
        assert media.paused is True
        game.resume_media()
        assert media.paused is False
        game.restart_media()
        game.stop_media()
        assert media.calls[-3:] == ["resume", "restart", "stop"]

    def test_handle_event_ignores_join_and_leave(self, env):
        game, controller, media = env
        start(env)
        game.handle_event("join", {"device": device(), "rebound": False})
        game.handle_event("leave", {"device": device()})
        assert game.current_question is None

    def test_open_spotify_only_for_spotify_questions(self, env):
        game, controller, media = start(env)
        game.select_clue(first_clue(game))
        game.open_spotify()
        assert "open_spotify" not in media.calls
        game.current_question.type = "spotify"
        game.open_spotify()
        assert media.calls[-1] == "open_spotify"


# --------------------------------------------------------------------------
# Final Jeopardy
# --------------------------------------------------------------------------


class TestFinalJeopardy:
    def _start_final(self, env):
        game, controller, media = start(env)
        game.adjust_score(TEAM_A, 500)
        game.adjust_score(TEAM_B, -300)
        # TEAM_C stays at 0
        game.start_final()
        return game, controller, media

    def _wager_all(self, game, wagers=None):
        wagers = wagers or {TEAM_A: 500, TEAM_B: 1000, TEAM_C: 0}
        for team_id, amount in wagers.items():
            game.handle_event(
                "fj_wager",
                {
                    "device": device(team_id, team_id, captain=True),
                    "wager": amount,
                },
            )

    def test_start_final_caps_per_team(self, env):
        game, controller, media = self._start_final(env)
        assert game.phase is Phase.FINAL
        caps = controller.calls_of("prompt_fj")[-1][1]
        assert caps == {TEAM_A: 500, TEAM_B: FJ_NEGATIVE_SCORE_CAP, TEAM_C: 0}
        assert game.final_question_revealed is False
        assert game.fj_wagers == {}
        assert game.fj_submissions == {}

    def test_fj_cap_helper(self, env):
        game, controller, media = start(env)
        game.adjust_score(TEAM_A, 750)
        game.adjust_score(TEAM_B, -1)
        assert game.fj_cap_for(TEAM_A) == 750
        assert game.fj_cap_for(TEAM_B) == FJ_NEGATIVE_SCORE_CAP
        assert game.fj_cap_for(TEAM_C) == 0

    def test_start_final_requires_playing(self, env):
        game, controller, media = env
        game.start_final()
        assert game.phase is Phase.LOBBY

    def test_fj_wagers_can_be_edited_until_all_in_and_reveal(self, env):
        game, controller, media = self._start_final(env)
        alice = device("Alice", TEAM_A, captain=True)
        game.handle_event("fj_wager", {"device": alice, "wager": 200})
        game.handle_event("fj_wager", {"device": alice, "wager": 300})
        assert game.fj_wagers == {TEAM_A: 300}
        assert game.all_final_wagers_in() is False
        assert game.reveal_final_question() is False
        self._wager_all(game, {TEAM_B: 1000, TEAM_C: 0})
        assert game.all_final_wagers_in() is True
        assert game.reveal_final_question() is True
        assert game.final_question_revealed is True
        assert controller.calls_of("prompt_fj_answer")[-1][1] == {
            TEAM_A: 300,
            TEAM_B: 1000,
            TEAM_C: 0,
        }
        assert game.reveal_final_question() is False
        game.handle_event("fj_wager", {"device": alice, "wager": 400})
        assert game.fj_wagers[TEAM_A] == 300

    def test_unchanged_fj_wager_does_not_reemit_signals(self, env):
        game, controller, media = self._start_final(env)
        events = []
        notes = []
        game.fj_submissions_changed.connect(lambda: events.append(True))
        game.moderator_note.connect(notes.append)
        alice = device("Alice", TEAM_A, captain=True)
        game.handle_event("fj_wager", {"device": alice, "wager": 100})
        assert len(events) == 1
        events.clear()
        notes.clear()
        game.handle_event("fj_wager", {"device": alice, "wager": 100})
        assert events == []
        assert notes == []
        game.handle_event("fj_wager", {"device": alice, "wager": 200})
        assert len(events) == 1
        assert notes

    def test_reveal_and_review_drain_queued_controller_events(self, env):
        game, controller, media = self._start_final(env)
        pending = []

        def poll():
            while pending:
                kind, payload = pending.pop(0)
                game.handle_event(kind, payload)

        controller.poll_events = poll
        game.handle_event(
            "fj_wager",
            {"device": device("Alice", TEAM_A, True), "wager": 500},
        )
        game.handle_event(
            "fj_wager",
            {"device": device("Bob", TEAM_B, True), "wager": 1000},
        )
        # The third wager is accepted by the controller but still queued.
        pending.append((
            "fj_wager",
            {"device": device("Cara", TEAM_C, True), "wager": 0},
        ))
        assert game.reveal_final_question() is True
        assert game.fj_wagers == {TEAM_A: 500, TEAM_B: 1000, TEAM_C: 0}

        # An accepted answer is still queued when the host starts review.
        pending.append((
            "fj_answer",
            {"device": device("Alice", TEAM_A, True), "answer": "A ans"},
        ))
        reviews = []
        game.fj_review_team.connect(reviews.append)
        game.start_final_review()
        assert game.fj_submissions == {
            TEAM_A: {"wager": 500, "answer": "A ans"}
        }
        assert reviews[0]["team_id"] == TEAM_B
        assert TEAM_B in game._fj_judged
        game.fj_advance()
        assert reviews[-1]["team_id"] == TEAM_C
        assert TEAM_C in game._fj_judged
        game.fj_advance()
        assert reviews[-1]["team_id"] == TEAM_A
        assert TEAM_A not in game._fj_judged
        game.fj_judge(True)
        assert game.scores[TEAM_A] == 1000

    def test_fj_submissions_and_duplicate_ignored(self, env):
        game, controller, media = self._start_final(env)
        dev = device("Alice", TEAM_A, captain=True)
        self._wager_all(game, {TEAM_A: 400, TEAM_B: 1000, TEAM_C: 0})
        game.handle_event("fj_answer", {"device": dev, "answer": "Too early"})
        assert game.fj_submissions == {}
        assert game.reveal_final_question() is True
        game.handle_event("fj_answer", {"device": dev, "answer": "Quokka"})
        game.handle_event("fj_answer", {"device": dev, "answer": "Other"})
        assert game.fj_submissions == {TEAM_A: {"wager": 400, "answer": "Quokka"}}

    def test_fj_submission_ignored_outside_final(self, env):
        game, controller, media = env
        start(env)
        game.handle_event(
            "fj_answer",
            {"device": device("Alice", TEAM_A, True), "answer": "x"},
        )
        assert game.fj_submissions == {}

    def test_review_in_ascending_score_order_and_judging(self, env):
        game, controller, media = self._start_final(env)
        self._wager_all(game, {TEAM_A: 500, TEAM_B: 1000, TEAM_C: 0})
        assert game.reveal_final_question() is True
        # A=500, B=-300, C=0  -> ascending: B, C, A
        game.handle_event(
            "fj_answer",
            {"device": device("Bob", TEAM_B, True), "answer": "B ans"},
        )
        game.handle_event(
            "fj_answer",
            {"device": device("Cara", TEAM_C, True), "answer": "C ans"},
        )
        game.handle_event(
            "fj_answer",
            {"device": device("Alice", TEAM_A, True), "answer": "A ans"},
        )
        reviews = []
        game.fj_review_team.connect(reviews.append)
        finished = []
        game.game_finished.connect(finished.append)

        game.start_final_review()
        assert controller.calls_of("close_prompts")
        assert len(reviews) == 1
        assert reviews[0]["team_id"] == TEAM_B
        assert reviews[0]["wager"] == 1000
        assert reviews[0]["index"] == 0 and reviews[0]["total"] == 3

        # B correct: -300 + 1000 = 700
        game.fj_judge(True)
        assert game.scores[TEAM_B] == 700
        game.fj_advance()
        assert reviews[-1]["team_id"] == TEAM_C

        # C wrong with wager 0: score unchanged
        game.fj_judge(False)
        assert game.scores[TEAM_C] == 0
        game.fj_advance()
        assert reviews[-1]["team_id"] == TEAM_A

        # A wrong: 500 - 500 = 0
        game.fj_judge(False)
        assert game.scores[TEAM_A] == 0
        game.fj_advance()

        assert game.phase is Phase.FINISHED
        assert len(finished) == 1
        payload = finished[0]
        assert payload["winners"] == [TEAM_B]
        assert payload["tie"] is False
        standings = payload["standings"]
        assert standings[0]["team_id"] == TEAM_B
        assert {row["team_id"] for row in standings[1:]} == {TEAM_A, TEAM_C}

    def test_tie_when_scores_equal(self, env):
        game, controller, media = start(env)
        game.start_final()
        self._wager_all(game, {TEAM_A: 0, TEAM_B: 0, TEAM_C: 0})
        assert game.reveal_final_question() is True
        game.start_final_review()
        finished = []
        game.game_finished.connect(finished.append)
        for _ in range(3):
            game.fj_advance()
        assert finished[0]["tie"] is True
        assert set(finished[0]["winners"]) == {TEAM_A, TEAM_B, TEAM_C}

    def test_missing_answer_loses_locked_wager(self, env):
        game, controller, media = self._start_final(env)
        self._wager_all(game)
        assert game.reveal_final_question() is True
        reviews = []
        game.fj_review_team.connect(reviews.append)
        game.start_final_review()
        assert reviews[0]["team_id"] == TEAM_B
        assert reviews[0]["wager"] == 1000
        assert "no response" in reviews[0]["answer"].lower()
        assert game.scores[TEAM_B] == -1300
        assert TEAM_B in game._fj_judged
        game.fj_judge(True)  # already auto-judged wrong
        assert game.scores[TEAM_B] == -1300
        game.fj_advance()
        assert reviews[-1]["team_id"] == TEAM_C
        assert game.scores[TEAM_C] == 0
        game.fj_advance()
        assert reviews[-1]["team_id"] == TEAM_A
        assert game.scores[TEAM_A] == 0
        finished = []
        game.game_finished.connect(finished.append)
        game.fj_advance()
        assert game.phase is Phase.FINISHED
        assert len(finished) == 1

    def test_fj_judge_requires_review_started(self, env):
        game, controller, media = self._start_final(env)
        game.fj_judge(True)  # no-op, index < 0
        assert game.scores[TEAM_A] == 500


# --------------------------------------------------------------------------
# audit regressions
# --------------------------------------------------------------------------


class TestAuditRegressions:
    def test_boost_cancel_then_reassign_rejected(self, env):
        game, controller, media = start(env)
        q = boost_clue(game)
        game.select_clue(q)
        game.assign_boost(TEAM_B)
        game.cancel_boost()
        assert game.assign_boost(TEAM_A) is False
        assert game.boost_team_id is None
        assert controller.buzz_open is True
        assert controller.allowed_team_ids is None
        # the cancelled boost clue plays as a normal clue for anyone
        assert game.read_confirmed is False
        game.confirm_read()
        game.handle_event("buzz", {"device": device("Cara", TEAM_C)})
        assert game.buzz_team_id == TEAM_C
        game.resolve_answer(True)
        assert game.scores[TEAM_C] == q.value

    def test_duplicate_wager_after_floor_assigned_ignored(self, env):
        game, controller, media = start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        bob = device("Bob", TEAM_B, True)
        game.handle_event("wager", {"device": bob, "amount": 100})
        game.handle_event("wager", {"device": bob, "amount": 900})
        assert game.active_wager == 100

    def test_kicked_device_events_ignored(self, env):
        game, controller, media = start(env)
        start_question(game, first_clue(game))
        dev = device("Alice", TEAM_A)
        dev.kicked = True
        game.handle_event("buzz", {"device": dev})
        assert game.buzz_team_id is None

    def test_forget_team_after_answer_does_not_reopen_clue(self, env):
        game, controller, media = start(env)
        start_question(game, first_clue(game))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        game.resolve_answer(True)
        assert game.answered is True
        controller.calls.clear()
        controller.buzz_open = False
        game.forget_team(TEAM_A)
        assert game.answered is True
        assert controller.buzz_open is False
        assert ("open_buzzers", None) not in controller.calls

    def test_forget_team_boost_clears_stale_buzzers(self, env):
        game, controller, media = start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        game.handle_event(
            "wager", {"device": device("Bob", TEAM_B, True), "amount": 200}
        )
        assert game.buzz_team_id == TEAM_B
        game.forget_team(TEAM_B)
        assert game.boost_team_id is None
        assert game.active_wager is None
        assert game.buzz_team_id is None
        assert controller.buzz_open is False

    def test_forget_team_active_buzz_releases_floor(self, env):
        game, controller, media = start(env)
        start_question(game, first_clue(game))
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert game.buzz_team_id == TEAM_A
        game.forget_team(TEAM_A)
        assert game.buzz_team_id is None
        # buzzers are reopened for everyone (which resets the first-buzz lock)
        assert controller.buzz_open is True
        assert controller.calls_of("open_buzzers")

    def test_stale_buzz_round_ignored(self, env):
        game, controller, media = start(env)
        start_question(game, first_clue(game))
        controller.buzz_round = 4
        game.handle_event(
            "buzz", {"device": device("Alice", TEAM_A), "round": 3}
        )
        assert game.buzz_team_id is None

    def test_start_final_closes_open_question(self, env):
        game, controller, media = start(env)
        start_question(game, first_clue(game))
        closed = []
        game.question_closed.connect(lambda: closed.append(True))
        game.start_final()
        assert closed == [True]
        assert game.current_question is None

    def test_start_final_review_not_reentrant(self, env):
        game, controller, media = start(env)
        game.start_final()
        game.start_final_review()  # hidden question blocks review
        assert game._review_started is False
        for team in game.session.teams:
            game.handle_event(
                "fj_wager",
                {
                    "device": device(team.id, team.id, captain=True),
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        game.start_final_review()
        first_idx = game.fj_review_index
        game.fj_judge(False)
        game.start_final_review()
        assert game.fj_review_index == first_idx

    def test_adjust_score_ignored_outside_playing(self, env):
        game, controller, media = start(env)
        game.start_final()
        before = dict(game.scores)
        game.adjust_score(TEAM_A, 999)
        assert game.scores == before

    def test_fj_submissions_changed_signal(self, env):
        game, controller, media = start(env)
        game.adjust_score(TEAM_A, 500)
        game.start_final()
        events = []
        game.fj_submissions_changed.connect(lambda: events.append(True))
        game.handle_event(
            "fj_wager",
            {
                "device": device("Alice", TEAM_A, True),
                "wager": 100,
            },
        )
        assert len(events) == 1
        for team_id in (TEAM_B, TEAM_C):
            game.handle_event(
                "fj_wager",
                {
                    "device": device(team_id, team_id, True),
                    "wager": 0,
                },
            )
        events.clear()
        assert game.reveal_final_question() is True
        assert len(events) == 1
        events.clear()
        game.handle_event(
            "fj_answer",
            {
                "device": device("Alice", TEAM_A, True),
                "answer": "x",
            },
        )
        assert len(events) == 1

    def test_cancel_boost_refused_after_wager_floor(self, env):
        game, controller, media = start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        bob = device("Bob", TEAM_B, captain=True)
        game.handle_event("wager", {"device": bob, "amount": 100})
        assert game.buzz_team_id == TEAM_B
        game.cancel_boost()
        assert game.boost_team_id == TEAM_B
        assert game.active_wager == 100
        assert game.buzz_team_id == TEAM_B

    def test_kick_releases_active_buzz(self, env):
        game, controller, media = start(env)
        game.select_clue(first_clue(game))
        game.confirm_read()
        released = []
        game.buzz_released.connect(lambda: released.append(True))
        alice = device("Alice", TEAM_A)
        game.handle_event("buzz", {"device": alice})
        assert game.buzz_team_id == TEAM_A
        assert media.paused is True
        game.handle_device_kicked(alice.id)
        assert game.buzz_team_id is None
        assert game.buzz_device_id is None
        assert media.paused is False  # media resumes for the reopened clue
        assert controller.buzz_open is True
        assert len(released) == 1
        game.handle_event("buzz", {"device": device("Cara", TEAM_C)})
        assert game.buzz_team_id == TEAM_C

    def test_forget_team_emits_boost_cancelled(self, env):
        game, controller, media = start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)
        events = []
        game.boost_cancelled.connect(lambda: events.append(True))
        game.forget_team(TEAM_B)
        assert events
        assert game.boost_team_id is None

    def test_review_started_guard_survives_team_removal(self, env):
        game, controller, media = start(env)
        game.start_final()
        for team in game.session.teams:
            game.handle_event(
                "fj_wager",
                {
                    "device": device(team.id, team.id, captain=True),
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        game.start_final_review()
        first = game.fj_order[game.fj_review_index]
        game.fj_judge(False)
        game.forget_team(first)
        assert game._review_started is True
        order_before = list(game.fj_order)
        judged_before = set(game._fj_judged)
        game.start_final_review()  # must be a no-op
        assert game.fj_order == order_before
        assert game._fj_judged == judged_before

    def test_stale_wager_round_ignored(self, env):
        game, controller, media = start(env)
        game.select_clue(boost_clue(game))
        game.assign_boost(TEAM_B)  # wager_round -> 1
        assert controller.wager_round == 1
        bob = device("Bob", TEAM_B, captain=True)
        controller.wager_round = 2  # a newer prompt exists
        game.handle_event(
            "wager", {"device": bob, "amount": 100, "round": 1}
        )
        assert game.active_wager is None

    def test_stale_fj_round_ignored(self, env):
        game, controller, media = start(env)
        game.adjust_score(TEAM_A, 500)
        game.start_final()  # fj_round -> 1
        assert controller.fj_round == 1
        controller.fj_round = 2  # newer FJ prompt exists
        game.handle_event(
            "fj_wager",
            {
                "device": device("Alice", TEAM_A, True),
                "wager": 100,
                "round": 1,
            },
        )
        assert game.fj_wagers == {}

    def test_resolve_resumes_buzz_paused_media(self, env):
        game, controller, media = start(env)
        game.select_clue(first_clue(game))
        game.confirm_read()
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        assert media.paused is True
        game.resolve_answer(True)
        assert media.paused is False

    def test_resolve_keeps_host_paused_media_paused(self, env):
        game, controller, media = start(env)
        game.select_clue(first_clue(game))
        game.pause_media()  # host paused before the buzz
        game.confirm_read()
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        game.resolve_answer(False)
        assert media.paused is True

    def test_host_transport_during_answering_clears_buzz_pause_flag(self, env):
        game, controller, media = start(env)
        game.select_clue(first_clue(game))
        game.confirm_read()
        game.handle_event("buzz", {"device": device("Alice", TEAM_A)})
        game.resume_media()  # host resumes the buzz-paused media
        game.pause_media()   # host pauses again
        game.resolve_answer(True)
        assert media.paused is True

    def test_removing_all_teams_in_review_finishes_game(self, env):
        game, controller, media = start(env)
        game.start_final()
        for team in game.session.teams:
            game.handle_event(
                "fj_wager",
                {
                    "device": device(team.id, team.id, captain=True),
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        game.start_final_review()
        for team_id in list(game.scores):
            game.forget_team(team_id)
        assert game.phase is Phase.FINISHED
