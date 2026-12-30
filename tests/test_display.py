"""Headless tests for the player display / host window / media engine.

Widgets run on the offscreen Qt platform with the real
:class:`jparty.media.QuestionMediaWidget` and a non-started
:class:`jparty.controller.BuzzerController`. No sound is played.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtMultimedia import QMediaPlayer

from jparty import theme
from jparty.controller import BuzzerController, Device
from jparty.final_display import FinalDisplay
from jparty.game import Game, Phase
from jparty.main_display import DisplayWindow, HostWindow
from jparty.media import QuestionMediaWidget, spotify_start_seconds, spotify_uri
from jparty.question_widget import QuestionWidget
from jparty.scoreboard import ScoreBoard
from jparty.session import (
    FinalJeopardy,
    Question,
    Session,
    Team,
    load_session,
)
from jparty.welcome_widget import SessionSetupWidget, WelcomeScreen, make_qr_pixmap

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"

TEAM_A = "quokkas"
TEAM_B = "snackpack"
TEAM_C = "narwhals"


def make_device(name="Alice", team_id=TEAM_A, captain=False, kicked=False):
    dev = Device(name.lower() + "-id", name, "t" * 32, team_id)
    dev.captain = captain
    dev.kicked = kicked
    dev.ws = object()
    return dev


def first_clue(session, board_index=0, type_=None, boost=False):
    for category in session.boards[board_index].categories:
        for q in category.questions:
            if type_ is not None and q.type != type_:
                continue
            if q.boost != boost:
                continue
            return q
    raise AssertionError("no matching clue")


def do_play(game, board_index=0):
    # start only the first board for display tests
    assert game.start_game([game.session.boards[board_index]])


@pytest.fixture
def env(qapp, monkeypatch):
    monkeypatch.setattr("jparty.game.play_wave", lambda name: None)
    monkeypatch.setattr("jparty.board_widget.play_wave", lambda name: None)
    session = load_session(SAMPLE_SESSION)
    controller = BuzzerController(port=0)
    controller.set_teams(session.teams)
    media = QuestionMediaWidget()
    game = Game(session, controller, media)
    yield game, controller, media
    media.deleteLater()


# --------------------------------------------------------------------------
# QuestionWidget
# --------------------------------------------------------------------------


class TestQuestionWidget:
    def test_image_question_answer_keeps_media_visible_with_caption(self, env):
        game, _controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="image")
        game.select_clue(q)
        assert media._answer_caption.isHidden() is True
        game.reveal_answer()
        assert q.answer in widget.answer_label.text()
        assert media.isHidden() is False
        assert media._image_label.isHidden() is False
        assert media._answer_caption.isHidden() is False
        assert media._answer_caption.text() == q.answer
        assert widget.card._show_back is False
        widget.deleteLater()

    def test_question_visible_and_buzz_pauses_media(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        game.confirm_read()
        assert widget.question_label.text() == q.question
        assert q.boost is False
        assert widget.category_label.text() != ""
        assert widget.value_label.text() == str(q.value)
        assert widget.category_label.textFormat() == Qt.TextFormat.PlainText
        assert widget.value_label.textFormat() == Qt.TextFormat.PlainText

        game.handle_event("buzz", {"device": make_device()})
        assert game.buzz_team_id == TEAM_A
        assert widget.question_label.text() == q.question
        assert widget.status_label.text() == ""
        assert media.paused is True
        widget.deleteLater()

    def test_early_buzz_hides_text_and_starts_answer(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        assert widget.question_label.text() == q.question
        game.handle_event("buzz", {"device": make_device()})
        assert game.buzz_team_id == TEAM_A
        assert game.pending_buzz is not None
        assert game.read_confirmed is False
        assert widget.question_label.text() == ""
        assert widget.card._front == ""
        assert media.paused is True
        if widget.card.sticker is not None:
            assert widget.card.sticker._text == "BUZZED IN!"

        game.confirm_read()
        assert game.pending_buzz is None
        assert game.buzz_team_id == TEAM_A
        assert widget.question_label.text() == q.question
        assert widget.card._front == q.question
        assert media.paused is True
        widget.deleteLater()

    def test_early_buzz_correct_shows_question_until_show_answer(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        game.handle_event("buzz", {"device": make_device()})
        assert widget.card._front == ""
        game.resolve_answer(True)
        assert game.answer_revealed is False
        assert widget.question_label.text() == q.question
        assert widget.card._front == q.question
        assert widget.answer_label.text() == ""
        assert widget.status_label.text() == "Correct"
        assert widget.status_label.property("result") == "correct"

        game.reveal_answer()
        assert q.answer in widget.answer_label.text()
        assert widget.card._show_back is True
        widget.deleteLater()

    def test_media_buzz_claims_floor_without_read_confirm(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="image")
        game.select_clue(q)
        assert game.read_confirmed is True
        game.handle_event("buzz", {"device": make_device()})
        assert game.pending_buzz is None
        assert game.buzz_team_id == TEAM_A
        assert game.question_visible is True
        assert media.isHidden() is False
        assert media._image_label.isHidden() is False
        assert media.paused is True
        assert widget.status_label.text() == ""
        widget.deleteLater()

    def test_boost_wager_assigns_floor_without_second_buzz(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        board_idx = next(
            i
            for i, b in enumerate(game.session.boards)
            if any(q.boost for c in b.categories for q in c.questions)
        )
        do_play(game, board_idx)
        q = first_clue(game.session, board_index=board_idx, boost=True)
        game.select_clue(q)
        assert widget.card._front == "BOOST"
        game.assign_boost(TEAM_B)
        assert widget.card._front == "BOOST"
        bob = make_device("Bob", TEAM_B, captain=True)
        game.handle_event("wager", {"device": bob, "amount": 100})
        # the boost team has the floor immediately after wagering
        assert game.buzz_team_id == TEAM_B
        assert media.paused is True
        # question hidden until the host reveals it after the wager; the card
        # keeps the plain BOOST face throughout assignment and wagering
        assert game.question_visible is False
        assert q.question not in widget.question_label.text()
        assert widget.card._front == "BOOST"
        game.reveal_boost_question()
        assert game.question_visible is True
        assert widget.question_label.text() == q.question
        assert widget.status_label.text() == ""
        game.resolve_answer(True)
        assert game.scores[TEAM_B] == 100
        widget.deleteLater()

    def test_kick_releases_active_buzz_and_resumes_media(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        game.confirm_read()
        alice = make_device("Alice", TEAM_A)
        game.handle_event("buzz", {"device": alice})
        assert game.buzz_team_id == TEAM_A
        assert widget.question_label.text() == q.question
        assert media.paused is True
        game.handle_device_kicked(alice.id)
        assert game.buzz_team_id is None
        assert widget.question_label.text() == q.question
        assert media.paused is False
        widget.deleteLater()

    def test_buzz_and_answer_shown(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        do_play(game)
        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        game.confirm_read()
        game.handle_event("buzz", {"device": make_device()})
        assert game.buzz_team_id == TEAM_A
        assert widget.status_label.text() == ""
        assert media.paused is True

        game.resolve_answer(False)
        assert "Wrong" in widget.status_label.text()
        assert widget.answer_label.text() == ""  # no reveal on a wrong answer
        assert widget.status_label.property("result") == "wrong"
        assert game.awaiting_rebuzz is True
        # host can reveal the answer explicitly
        game.reveal_answer()
        assert q.answer in widget.answer_label.text()
        widget.deleteLater()

    def test_boost_badge(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        board_idx = next(
            i
            for i, b in enumerate(game.session.boards)
            if any(q.boost for c in b.categories for q in c.questions)
        )
        do_play(game, board_idx)
        q = first_clue(game.session, board_index=board_idx, boost=True)
        game.select_clue(q)
        assert not widget.boost_badge.isHidden()
        assert widget.boost_badge.text() == "BOOST"
        game.assign_boost(TEAM_B)
        assert widget.boost_badge.text() == "BOOST"
        widget.deleteLater()

    def test_cancelled_boost_hides_badge(self, env):
        game, controller, media = env
        widget = QuestionWidget(game)
        board_idx = next(
            i
            for i, b in enumerate(game.session.boards)
            if any(q.boost for c in b.categories for q in c.questions)
        )
        do_play(game, board_idx)
        game.select_clue(first_clue(game.session, board_index=board_idx, boost=True))
        game.cancel_boost()
        assert widget.boost_badge.text() == ""
        assert widget.boost_badge.isHidden() is (not theme.is_fusion())
        assert game._boost_cancelled is True
        widget.deleteLater()


def test_question_stage_language_switch_updates_question_and_answer_live(env):
    game, _controller, _media = env
    widget = QuestionWidget(game)
    do_play(game)
    q = first_clue(game.session, type_="text")
    q.translations = {
        "de": {
            "question": "Deutsche Frage?",
            "answer": "Deutsche Antwort.",
        }
    }
    game.select_clue(q)
    game.confirm_read()
    assert widget.card._front == q.question
    game.set_display_language("de")
    assert widget.card._front == "Deutsche Frage?"
    assert widget.question_label.text() == "Deutsche Frage?"
    game.handle_event("buzz", {"device": make_device()})
    game.resolve_answer(True)
    assert widget.card._back == "Deutsche Antwort."
    game.set_display_language("en")
    assert widget.card._back == q.answer
    assert widget.card._front == q.question
    assert widget.card._show_back is True
    widget.deleteLater()


def test_media_answer_caption_follows_display_language(env):
    game, _controller, media = env
    widget = QuestionWidget(game)
    do_play(game)
    q = first_clue(game.session, type_="image")
    q.translations = {
        "de": {
            "question": "Deutsche Bildfrage?",
            "answer": "Deutsche Bildantwort.",
        }
    }
    game.select_clue(q)
    game.set_display_language("de")
    game.reveal_answer()
    assert media._answer_caption.text() == "Deutsche Bildantwort."
    assert media._full_pixmap is not None
    renders = []
    media._render_image_frame = lambda: renders.append(1)
    game.set_display_language("en")
    assert media._answer_caption.text() == q.answer
    assert renders == []
    widget.deleteLater()


def test_answer_caption_fit_cache_reused_until_text_or_size_changes(
    qapp, monkeypatch
):
    import jparty.question_widget as question_widget
    from jparty.media import _AnswerCaption

    caption = _AnswerCaption()
    caption.resize(420, 90)
    caption.set_text("A long answer that needs fitting")
    calls = []
    original = question_widget._wrap_text

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(question_widget, "_wrap_text", counted)
    caption.show()
    qapp.processEvents()
    caption.grab()
    first = len(calls)
    assert first > 0
    caption.grab()
    assert len(calls) == first
    caption.set_text("A different answer")
    caption.grab()
    assert len(calls) > first
    before_resize = len(calls)
    caption.resize(460, 90)
    caption.grab()
    assert len(calls) > before_resize
    caption.deleteLater()


def test_final_display_question_follows_display_language(env):
    game, _controller, _media = env
    game.session.final_jeopardy.translations = {
        "de": {
            "question": "Deutsche Finalfrage?",
            "answer": "Deutsche Finalantwort.",
        }
    }
    display = FinalDisplay(game)
    assert game.start_game([game.session.boards[0]])
    game.start_final()
    assert (
        display.submit_card._front
        == game.session.final_jeopardy.category.upper()
    )
    assert display.category_label.text() == ""
    for team in game.session.teams:
        game.handle_event(
            "fj_wager",
            {
                "device": make_device(team.id, team.id, captain=True),
                "wager": 0,
            },
        )
    assert game.reveal_final_question() is True
    assert display.submit_card._front == game.session.final_jeopardy.question
    assert display.category_label.text() == (
        game.session.final_jeopardy.category.upper()
    )
    game.set_display_language("de")
    assert display.submit_card._front == "Deutsche Finalfrage?"
    assert display.category_label.text() == (
        game.session.final_jeopardy.category.upper()
    )
    display.deleteLater()


# --------------------------------------------------------------------------
# ScoreBoard
# --------------------------------------------------------------------------


class TestScoreBoard:
    def test_cards_follow_teams_scores_and_highlight(self, env):
        game, controller, media = env
        board = ScoreBoard(game)
        assert set(board._cards) == {TEAM_A, TEAM_B, TEAM_C}
        assert board._score_labels[TEAM_A].text() == "0"

        do_play(game)
        game.scores[TEAM_A] = 400
        game.scores[TEAM_B] = -300
        game.scores_changed.emit()
        assert board._score_labels[TEAM_A].text() == "400"
        assert board._score_labels[TEAM_B].text() == "-300"
        assert board._score_labels[TEAM_B].property("negative") is True

        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        game.confirm_read()
        game.handle_event("buzz", {"device": make_device(team_id=TEAM_A)})
        assert board._cards[TEAM_A].property("highlight") is True
        assert board._cards[TEAM_B].property("highlight") is False

        # team roster changes rebuild the cards
        game.session.teams.append(Team(id="new", name="New Team"))
        game.teams_changed.emit()
        assert "new" in board._cards
        board.deleteLater()


# --------------------------------------------------------------------------
# FinalDisplay
# --------------------------------------------------------------------------


class TestFinalDisplay:
    def test_submission_review_and_winner(self, env):
        game, controller, media = env
        display = FinalDisplay(game)
        do_play(game)
        game.scores[TEAM_A] = 500
        game.scores[TEAM_B] = -300
        game.scores[TEAM_C] = 100
        game.start_final()
        assert display.stack.currentWidget() is display.page_submit
        cat = game.session.final_jeopardy.category
        assert display.category_label.text() == ""
        assert display.category_label.isVisibleTo(display) is False
        assert display.tag_label.text() == "FINAL QUESTION"
        assert display.submit_card._front == cat.upper()
        assert display.submissions_label.text() == "0 / 3 wagered"

        cap_a = make_device("CapA", TEAM_A, captain=True)
        cap_b = make_device("CapB", TEAM_B, captain=True)
        cap_c = make_device("CapC", TEAM_C, captain=True)
        game.handle_event(
            "fj_wager", {"device": cap_a, "wager": 200}
        )
        assert display.submissions_label.text() == "1 / 3 wagered"
        game.handle_event("fj_wager", {"device": cap_b, "wager": 500})
        game.handle_event("fj_wager", {"device": cap_c, "wager": 100})
        assert display.submissions_label.text() == "3 / 3 wagered"
        assert game.reveal_final_question() is True
        assert display.submit_card._front == game.session.final_jeopardy.question
        assert display.category_label.text() == cat.upper()
        assert display.submissions_label.text() == "0 / 3 answered"

        game.handle_event("fj_answer", {"device": cap_a, "answer": "Blue whale"})
        assert display.submissions_label.text() == "1 / 3 answered"
        game.handle_event("fj_answer", {"device": cap_b, "answer": "B answer"})
        game.handle_event("fj_answer", {"device": cap_c, "answer": "C answer"})

        game.start_final_review()
        # ascending score order: B (-300), C (0), A (500)
        assert display.stack.currentWidget() is display.page_review
        assert display.review_team_label.text() == game.team_name(TEAM_B)
        assert "1 of 3" in display.review_progress.text()
        assert "Waiting" in display.verdict_label.text()

        game.fj_judge(False)
        assert game.scores[TEAM_B] == -800
        assert "Wrong" in display.verdict_label.text()
        assert display.verdict_label.property("result") == "wrong"
        game.fj_advance()
        assert display.review_team_label.text() == game.team_name(TEAM_C)
        game.fj_judge(True)
        assert game.scores[TEAM_C] == 200
        assert display.verdict_label.property("result") == "correct"
        game.fj_advance()
        assert display.review_team_label.text() == game.team_name(TEAM_A)
        assert "Blue whale" in display.review_card._front
        game.fj_judge(True)
        assert game.scores[TEAM_A] == 700
        game.fj_advance()

        assert game.phase is Phase.FINISHED
        assert display.stack.currentWidget() is display.page_finished
        assert display.finish_title.text() == "WINNER!"
        assert display.finish_winners.text() == game.team_name(TEAM_A)
        assert "1." in display.finish_standings.text()
        display.deleteLater()

    def test_long_category_elides_in_final_headers(self, env, qapp):
        game, controller, media = env
        long_category = (
            "A very long Final Question category that should not clip "
            "at the edges of the header pill or review header "
        )
        game.session.final_jeopardy.category = long_category
        display = FinalDisplay(game)
        display.resize(1280, 720)
        display.show()
        do_play(game)
        game.start_final()
        for team in game.session.teams:
            game.handle_event(
                "fj_wager",
                {
                    "device": make_device(team.id, team.id, captain=True),
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        qapp.processEvents()
        shown = display.category_label.text()
        assert shown.endswith("...")
        assert len(shown) < len(long_category.upper())
        assert long_category.upper() in display.category_label.toolTip()
        game.start_final_review()
        qapp.processEvents()
        review_shown = display.review_category_label.text()
        assert review_shown.endswith("...")
        assert len(review_shown) < len(long_category.upper())
        assert (
            long_category.upper()
            in display.review_category_label.toolTip()
        )
        display.close()
        display.deleteLater()

    def test_tie_finished_screen(self, env):
        game, controller, media = env
        display = FinalDisplay(game)
        do_play(game)
        game.start_final()
        for team in game.session.teams:
            game.handle_event(
                "fj_wager",
                {
                    "device": make_device(team.id, team.id, captain=True),
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        game.start_final_review()
        first = game.fj_order[0]
        assert first in game._fj_judged
        assert display.verdict_label.property("result") == "wrong"
        for _ in range(3):
            game.fj_advance()
        assert display.finish_title.text() == "IT'S A TIE!"
        names = display.finish_winners.text()
        assert game.team_name(TEAM_A) in names
        assert game.team_name(TEAM_B) in names
        display.deleteLater()


# --------------------------------------------------------------------------
# WelcomeScreen / SessionSetupWidget
# --------------------------------------------------------------------------


class TestWelcomeAndSetup:
    def test_qr_pixmap_renders(self, qapp):
        pix = make_qr_pixmap("https://example.test/?room=ABCD", 200)
        assert not pix.isNull()
        assert pix.width() == 200
        assert pix.height() == 200

    def test_welcome_shows_room_code_url_and_teams(self, env, qapp):
        game, controller, media = env
        controller.public_url = "https://tunnel.example"
        welcome = WelcomeScreen(game)
        welcome.show()
        qapp.processEvents()
        assert welcome.code_label.text() == controller.room_code
        assert controller.room_code in welcome.url_label.text()
        assert "tunnel.example" in welcome.url_label.text()
        assert controller.room_code in welcome.fallback_label.text()
        assert "Local fallback" in welcome.fallback_label.text()
        assert not welcome.qr_label.pixmap().isNull()
        names = [lbl.text() for lbl in welcome.roster._name_labels.values()]
        assert "Quizzy Quokkas" in names
        assert not hasattr(welcome, "hint_label")
        # connected phones are listed inside their team box
        from jparty.controller import Device

        dev = Device("d1", "Alice", "t" * 32, TEAM_A)
        dev.ws = object()
        controller.devices[dev.token] = dev
        game.devices_changed.emit()
        labels = [lbl.text() for lbl in welcome.roster._user_labels.values()]
        assert "Alice" in labels
        welcome.deleteLater()

    def test_session_setup_lists_boards_and_starts_game(self, env):
        game, controller, media = env
        root = SAMPLE_SESSION.parent
        setup = SessionSetupWidget(game, sessions_root=root)
        # "sample" session is listed and its 3 boards are ticked
        names = [setup.session_combo.itemText(i) for i in range(setup.session_combo.count())]
        assert "sample" in names
        assert setup.board_list.count() == len(game.session.boards)
        assert len(setup.selected_boards()) == len(game.session.boards)
        assert setup.start_btn.isEnabled()

        # untick the first board
        setup.board_list.item(0).setCheckState(Qt.CheckState.Unchecked)
        assert len(setup.selected_boards()) == len(game.session.boards) - 1

        setup._on_start()
        assert game.phase is Phase.ONBOARDING
        assert len(game.board_order) == len(game.session.boards) - 1
        assert game.board_order[0].id == "board-2"
        assert game.finish_onboarding() is True
        assert game.phase is Phase.PLAYING
        assert game.current_board.id == "board-2"
        setup.deleteLater()

    def test_session_setup_skip_board_and_order(self, env):
        game, controller, media = env
        setup = SessionSetupWidget(game, sessions_root=SAMPLE_SESSION.parent)
        # reorder: move board 0 down then check selected order
        setup.board_list.setCurrentRow(0)
        setup._move_board(1)
        ids = [b.id for b in setup.selected_boards()]
        assert ids == ["board-2", "board-1", "board-3"]
        setup.deleteLater()


# --------------------------------------------------------------------------
# DisplayWindow / HostWindow
# --------------------------------------------------------------------------


class TestWindows:
    def test_display_window_navigation(self, env):
        game, controller, media = env
        win = DisplayWindow(game)
        assert win.current_page == "welcome"
        assert win.welcome.isVisibleTo(win)
        assert not win.scoreboard.isVisibleTo(win)

        do_play(game)
        assert win.current_page == "board"
        assert win.scoreboard.isVisibleTo(win)
        assert win.board_widget._board is game.current_board

        q = first_clue(game.session, type_="text")
        game.select_clue(q)
        game.confirm_read()
        assert win.current_page == "question"
        assert win.question_widget.question_label.text() == q.question
        game.handle_event("buzz", {"device": make_device()})
        assert win.question_widget.question_label.text() == q.question
        assert game.buzz_team_id == TEAM_A

        game.resolve_answer(True)
        assert game.scores[TEAM_A] == q.value
        assert win.question_widget.status_label.property("result") == "correct"
        assert q.answer in win.question_widget.answer_label.text()
        game.close_question()
        assert win.current_page == "board"
        card = win.board_widget.question_cards[0][0]
        assert card.question is q
        assert card.question._played is True
        assert card.text == ""  # played clues blank out

        game.start_final()
        assert win.current_page == "final"
        for team in game.session.teams:
            game.handle_event(
                "fj_wager",
                {
                    "device": make_device(team.id, team.id, captain=True),
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        game.start_final_review()
        for _ in range(3):
            game.fj_advance()
        assert game.phase is Phase.FINISHED
        assert win.current_page == "final"
        assert win.final_display.stack.currentWidget() is win.final_display.page_finished

        game.reset()
        assert win.current_page == "welcome"
        assert win.board_widget._board is None
        win.deleteLater()

    def test_question_card_gap_to_scoreboard_not_bigger_than_top_gap(
        self, env, qapp
    ):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtTest import QTest

        game, _controller, media = env
        win = DisplayWindow(game)
        win.resize(1920, 1080)
        win.show()
        qapp.processEvents()
        do_play(game)
        q = first_clue(game.session, type_="image")
        game.select_clue(q)
        qapp.processEvents()
        QTest.qWait(400)
        qapp.processEvents()
        widget = win.question_widget
        header = widget._header_widget.geometry()
        card = widget.card.geometry()
        top_gap = card.top() - (header.top() + header.height())
        score_card = next(iter(win.scoreboard._cards.values()))
        score_top = (
            win.scoreboard.mapTo(win, QPoint(0, 0)).y() + score_card.y()
        )
        widget_top = widget.mapTo(win, QPoint(0, 0)).y()
        bottom_gap = score_top - (widget_top + card.top() + card.height())
        assert bottom_gap <= top_gap
        assert bottom_gap >= 0
        win.close()
        win.deleteLater()
        qapp.processEvents()

    def test_display_advances_board_after_finish(self, env):
        game, controller, media = env
        win = DisplayWindow(game)
        assert game.start_game(list(game.session.boards))
        assert win.board_widget._board.id == "board-1"
        game.skip_board()
        assert win.board_widget._board.id == "board-2"
        while game.current_board is not None:
            game.skip_board()
        assert win.current_page == "board"
        assert win.board_widget._board is None
        win.deleteLater()

    def test_host_window_switches_setup_board_and_panel(self, env):
        game, controller, media = env
        win = HostWindow(game, controller)
        assert win.current_page == "setup"
        assert win.moderator.session is game.session
        assert controller.room_code in win.moderator._room_label.text()

        do_play(game)
        assert win.current_page == "board"
        assert win.board_widget._board is game.current_board
        # Stage navigation lives outside the scrollable panel and stays visible.
        assert win.moderator.flow_bar.parent() is not win.moderator
        assert win.moderator.flow_bar.isVisibleTo(win)
        assert win.panel_scroll.widget() is win.moderator
        win.deleteLater()

    def test_loading_new_session_in_lobby_updates_widgets(self, env, tmp_path):
        game, controller, media = env
        win = HostWindow(game, controller)
        # build a minimal valid second session on disk (copy media so the
        # session validates)
        import json
        import shutil

        folder = tmp_path / "second"
        shutil.copytree(SAMPLE_SESSION, folder)
        data = json.loads((folder / "session.json").read_text(encoding="utf-8"))
        data["name"] = "Second Session"
        data["teams"] = [{"id": "solo", "name": "Solo Team"}]
        (folder / "session.json").write_text(json.dumps(data), encoding="utf-8")
        new_session = load_session(folder)
        assert game.load_session(new_session)
        assert controller.teams == {"solo": {"id": "solo", "name": "Solo Team"}}
        assert win.setup.board_list.count() == 3
        assert "Second Session" in win.header_label.text() or win.current_page == "setup"
        assert "Second Session" in win.moderator._title_label.text()
        assert game.session is new_session
        win.deleteLater()


# --------------------------------------------------------------------------
# media state machine (fake QMediaPlayer)
# --------------------------------------------------------------------------


class FakeMediaPlayer:
    """Records calls instead of touching QtMultimedia."""

    PlaybackState = QMediaPlayer.PlaybackState

    def __init__(self):
        self.state = QMediaPlayer.PlaybackState.StoppedState
        self._source = QUrl()
        self.calls = []
        self.video_output = None

    def playbackState(self):
        return self.state

    def setSource(self, url):
        self._source = url
        self.calls.append(("setSource", url))
        self.state = QMediaPlayer.PlaybackState.StoppedState

    def source(self):
        return self._source

    def play(self):
        self.calls.append("play")
        self.state = QMediaPlayer.PlaybackState.PlayingState

    def pause(self):
        self.calls.append("pause")
        self.state = QMediaPlayer.PlaybackState.PausedState

    def stop(self):
        self.calls.append("stop")
        self.state = QMediaPlayer.PlaybackState.StoppedState

    def setPosition(self, pos):
        self.calls.append(("setPosition", pos))

    def setVideoOutput(self, out):
        self.calls.append("setVideoOutput")
        self.video_output = out


def _audio_video_question(tmp_path):
    (tmp_path / "video.mp4").write_bytes(b"fake")
    session = Session(
        path=tmp_path,
        name="s",
        schema_version=1,
        teams=[],
        boards=[],
        final_jeopardy=FinalJeopardy("", "", ""),
    )
    q = Question(
        id="av",
        type="audio_video_reveal",
        question="q",
        answer="a",
        value=100,
        video="video.mp4",
    )
    return session, q


def _image_video_question(tmp_path):
    from PyQt6.QtGui import QColor, QPixmap

    pix = QPixmap(80, 60)
    pix.fill(QColor("#336699"))
    assert pix.save(str(tmp_path / "image.png"))
    (tmp_path / "clip.mp4").write_bytes(b"fake")
    session = Session(
        path=tmp_path,
        name="s",
        schema_version=1,
        teams=[],
        boards=[],
        final_jeopardy=FinalJeopardy("", "", ""),
    )
    q = Question(
        id="iv",
        type="image_video_reveal",
        question="q",
        answer="The hidden answer",
        value=100,
        image="image.png",
        video="clip.mp4",
    )
    return session, q


class TestSpotifyUri:
    def test_converts_web_links_to_app_uri_and_reads_timestamp(self):
        assert (
            spotify_uri("https://open.spotify.com/track/ABC123?t=15")
            == "spotify:track:ABC123"
        )
        assert (
            spotify_uri("https://open.spotify.com/track/ABC123")
            == "spotify:track:ABC123"
        )
        assert (
            spotify_uri("https://open.spotify.com/album/ALB9?si=x")
            == "spotify:album:ALB9"
        )
        assert spotify_uri("spotify:track:XYZ") == "spotify:track:XYZ"
        assert (
            spotify_uri("spotify:track:XYZ#0:15") == "spotify:track:XYZ"
        )
        assert spotify_uri("https://example.com/track/A") == "https://example.com/track/A"

        assert spotify_start_seconds(
            "https://open.spotify.com/track/ABC?t=15"
        ) == 15
        assert spotify_start_seconds(
            "https://open.spotify.com/track/ABC?t=1m30s"
        ) == 90
        assert spotify_start_seconds(
            "https://open.spotify.com/track/ABC?t=1:30"
        ) == 90
        assert spotify_start_seconds("spotify:track:ABC#0:15") == 15
        assert spotify_start_seconds("spotify:track:ABC#1:05") == 65
        assert spotify_start_seconds("https://open.spotify.com/track/ABC") is None
        assert spotify_start_seconds(
            "https://open.spotify.com/track/ABC?t=not-a-time"
        ) is None


class TestSpotifyPlayback:
    def _spotify_question(self, tmp_path):
        session = Session(
            path=tmp_path,
            name="s",
            schema_version=1,
            teams=[],
            boards=[],
            final_jeopardy=FinalJeopardy("", "", ""),
        )
        q = Question(
            id="sp",
            type="spotify",
            question="q",
            answer="a",
            url="https://open.spotify.com/track/ABC?t=15",
        )
        return session, q

    def test_pause_and_resume_use_os_media_key_only_when_started(
        self, qapp, tmp_path, monkeypatch
    ):
        from jparty import media as media_mod

        toggles = []
        monkeypatch.setattr(
            media_mod, "send_media_action",
            lambda action: toggles.append(action) or True,
        )
        opened = []
        monkeypatch.setattr(
            media_mod.QDesktopServices, "openUrl",
            staticmethod(lambda url: opened.append(url.toString()) or True),
        )
        monkeypatch.setattr(media_mod.sys, "platform", "win32")
        monkeypatch.setattr(
            media_mod, "_spotify_identity_sync",
            lambda: ("Old Track", "Old Artist"),
        )
        seek_calls = []
        monkeypatch.setattr(
            media_mod, "start_spotify_seek",
            lambda seconds, before=None, cancel_event=None: seek_calls.append(
                (seconds, before, cancel_event)
            ),
        )
        session, q = self._spotify_question(tmp_path)
        media = QuestionMediaWidget()
        media.load(q, session)
        assert media.has_media

        # before the host opens the link we don't blindly toggle the OS player
        media.pause()
        assert toggles == []
        assert media.paused is False

        media.open_spotify()
        assert opened == ["spotify:track:ABC"]
        assert media._spotify_started is True
        assert len(seek_calls) == 1
        assert seek_calls[0][0] == 15
        assert seek_calls[0][1] == ("Old Track", "Old Artist")
        first_cancel = seek_calls[0][2]
        assert first_cancel is not None and not first_cancel.is_set()

        media.pause()
        assert media.paused is True
        assert toggles == ["pause"]
        media.resume()
        assert media.paused is False
        assert toggles == ["pause", "play"]

        # opening the link again while paused also resumes playback
        media.pause()
        assert toggles == ["pause", "play", "pause"]
        media.open_spotify()
        assert media.paused is False
        assert toggles == ["pause", "play", "pause", "play"]
        assert len(seek_calls) == 2
        assert first_cancel.is_set()
        second_cancel = seek_calls[1][2]
        assert second_cancel is not None and not second_cancel.is_set()
        media.clear()  # closing the question explicitly pauses Spotify
        assert toggles == ["pause", "play", "pause", "play", "pause"]
        assert second_cancel.is_set()
        media.deleteLater()


class TestMediaStateMachine:
    def test_pause_resume_does_not_restart_stopped_media(self, qapp):
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        fake._source = QUrl.fromLocalFile("fake.wav")
        media._want_playing = True
        fake.state = fake.PlaybackState.PlayingState

        media.pause()
        assert media.paused is True
        assert fake.state == fake.PlaybackState.PausedState
        media.resume()
        assert media.paused is False
        assert fake.state == fake.PlaybackState.PlayingState

        # media finished (Stopped + mediaStatus EndOfMedia); pause/resume must
        # not call play again
        fake.state = fake.PlaybackState.StoppedState
        media._want_playing = False
        calls_before = list(fake.calls)
        media.pause()
        media.resume()
        assert fake.calls == calls_before
        assert fake.state == fake.PlaybackState.StoppedState
        media.deleteLater()

    def test_pause_while_loading_blocks_late_play(self, qapp):
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        fake._source = QUrl.fromLocalFile("fake.wav")
        media._want_playing = True
        # loading: play() was requested but the player is still StoppedState
        fake.state = fake.PlaybackState.StoppedState
        media.pause()
        assert media.paused is True
        assert media._resume_playback is True
        # simulate a queued play reaching PlayingState after the pause
        fake.state = fake.PlaybackState.PlayingState
        media._on_playback_state_changed(fake.PlaybackState.PlayingState)
        assert fake.state == fake.PlaybackState.PausedState
        media.resume()
        assert fake.state == fake.PlaybackState.PlayingState
        media.deleteLater()

    def test_image_video_reveal_shows_image_then_reveals_video_and_caption(
        self, qapp, tmp_path
    ):
        session, q = _image_video_question(tmp_path)
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        media.resize(900, 560)
        media.show()
        qapp.processEvents()
        media.load(q, session)
        assert media._image_label.isHidden() is False
        assert media._video_widget.isHidden() is True
        assert media._video_revealed is False
        assert media.controls_available is False
        assert media._answer_caption.isHidden() is True

        media.pause()  # buzz while the still image is showing
        assert media.paused is True
        media.reveal()
        assert media.paused is False
        assert media._video_revealed is True
        assert media._image_label.isHidden() is True
        assert media._video_widget.isHidden() is False
        assert media._answer_caption.isHidden() is False
        assert media._answer_caption.text() == q.answer
        assert fake.source() == QUrl.fromLocalFile(str(tmp_path / "clip.mp4"))
        assert fake.state == fake.PlaybackState.PlayingState
        assert media.controls_available is True

        media.pause()
        assert media.paused is True
        assert fake.state == fake.PlaybackState.PausedState
        media.resume()
        assert media.paused is False
        assert fake.state == fake.PlaybackState.PlayingState
        media.restart()
        assert fake.calls[-3:] == ["stop", ("setPosition", 0), "play"]
        media.clear()
        assert media._answer_caption.isHidden() is True
        assert media._answer_caption.text() == ""
        media.close()
        media.deleteLater()

    def test_image_video_reveal_missing_video_does_not_crash(
        self, qapp, tmp_path
    ):
        session, q = _image_video_question(tmp_path)
        (tmp_path / "clip.mp4").unlink()
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        media.load(q, session)
        media.reveal()
        assert media._video_revealed is False
        assert media.controls_available is False
        assert media._answer_caption.text() == q.answer
        media.deleteLater()

    def test_reveal_starts_video_even_after_buzz_pause(self, qapp, tmp_path):
        session, q = _audio_video_question(tmp_path)
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        media.load(q, session)
        video_url = QUrl.fromLocalFile(str(tmp_path / "video.mp4"))
        assert fake.source() == video_url
        assert fake.state == fake.PlaybackState.PlayingState  # audio started
        assert media._video_widget.isHidden() is True
        assert media._video_revealed is False
        assert not media._visualizer.isHidden()

        media.pause()  # buzz freezes playback
        assert media.paused is True
        assert fake.state == fake.PlaybackState.PausedState

        media.reveal()  # answer resolved: video appears and plays
        assert media.paused is False
        assert media._video_revealed is True
        assert not media._video_widget.isHidden()
        assert media._visualizer.isHidden()
        assert media._answer_caption.isHidden() is False
        assert media._answer_caption.text() == q.answer
        assert fake.source() == video_url
        assert fake.state == fake.PlaybackState.PlayingState
        media.deleteLater()

    def test_missing_video_in_audio_video_reveal_shows_feedback(self, qapp, tmp_path):
        session, q = _audio_video_question(tmp_path)
        (tmp_path / "video.mp4").unlink()
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        media.load(q, session)
        assert "play" not in fake.calls
        assert fake.state == fake.PlaybackState.StoppedState
        assert not media._image_label.isHidden()
        assert "Video unavailable" in media._image_label.text()
        assert media._video_widget.isHidden() is True
        assert media._video_revealed is False
        media.reveal()
        assert media._video_revealed is False
        assert media._video_widget.isHidden() is True
        assert fake.state == fake.PlaybackState.StoppedState
        media.deleteLater()

    def test_end_of_media_hides_visualizer_and_restart_restores_it(self, qapp):
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        media._question = SimpleNamespace(type="audio")
        media._visualizer.start()
        media._want_playing = True
        media._on_media_status_changed(QMediaPlayer.MediaStatus.EndOfMedia)
        assert media._visualizer.isHidden()
        assert media._want_playing is False

        fake._source = QUrl.fromLocalFile("fake.wav")
        media.restart()
        assert not media._visualizer.isHidden()
        assert media._visualizer._timer.isActive()
        assert media._image_label.isHidden()
        # restart rewinds cleanly even after EndOfMedia
        assert fake.calls[-3:] == ["stop", ("setPosition", 0), "play"]
        media.deleteLater()

    def test_invalid_audio_media_shows_unavailable(self, qapp):
        media = QuestionMediaWidget()
        fake = FakeMediaPlayer()
        media._player = fake
        media._question = SimpleNamespace(type="audio")
        media._visualizer.start()
        media._on_media_status_changed(QMediaPlayer.MediaStatus.InvalidMedia)
        assert not media._image_label.isHidden()
        assert "unavailable" in media._image_label.text()
        assert media._visualizer.isHidden()
        media.deleteLater()

    def test_adaptive_spectrum_makes_quiet_audio_visible_and_gates_silence(self):
        from jparty.media import _AdaptiveSpectrum

        shape = [1.0, 0.5, 0.2, 0.05, 0.01]
        loud = _AdaptiveSpectrum(5).levels(shape, rms=0.2, dt=0.02)
        quiet = _AdaptiveSpectrum(5).levels(
            [value * 0.001 for value in shape], rms=0.0002, dt=0.02
        )
        assert loud[0] == pytest.approx(1.0)
        assert quiet[0] == pytest.approx(1.0)
        assert quiet == pytest.approx(loud, abs=0.01)
        assert loud[1] > loud[2] > loud[3] > loud[4]
        assert _AdaptiveSpectrum(5).levels(
            [0.0] * 5, rms=0.0, dt=0.02
        ) == [0.0] * 5

    def test_adaptive_spectrum_releases_toward_quieter_playback(self):
        from jparty.media import _AdaptiveSpectrum

        shape = [1.0, 0.5, 0.2, 0.05, 0.01]
        auto = _AdaptiveSpectrum(5)
        auto.levels(shape, rms=0.2, dt=0.02)
        quieter = [value * 0.004 for value in shape]  # ~ -48 dB drop
        first = auto.levels(quieter, rms=0.0008, dt=0.02)
        assert first[0] < 0.05
        for _ in range(35):  # 0.7 s of quieter playback
            adapted = auto.levels(quieter, rms=0.0008, dt=0.02)
        assert adapted[0] > 0.75
        assert adapted[0] > first[0] + 0.5

    def test_audio_visualizer_animates_and_pauses(self, qapp):
        media = QuestionMediaWidget()
        media._question = SimpleNamespace(type="audio")
        media._visualizer.start()
        assert not media._visualizer.isHidden()
        assert media._visualizer._timer.isActive()
        media.pause()
        assert not media._visualizer._timer.isActive()
        assert not media._visualizer.isHidden()
        media.resume()
        assert media._visualizer._timer.isActive()
        media.clear()
        assert media._visualizer.isHidden()
        assert not media._visualizer._timer.isActive()
        media.deleteLater()

    def test_spotify_visualizer_runs_after_open_and_pauses(self, qapp, monkeypatch):
        media = QuestionMediaWidget()
        media._question = SimpleNamespace(
            type="spotify", url="https://open.spotify.com/track/ABC"
        )
        monkeypatch.setattr(
            "jparty.media.QDesktopServices.openUrl", lambda url: True
        )
        monkeypatch.setattr(
            "jparty.media.send_media_action", lambda action: True
        )
        assert media._visualizer.isHidden()
        media.open_spotify()
        assert media._spotify_started is True
        assert not media._visualizer.isHidden()
        assert media._visualizer._timer.isActive()
        media.pause()
        assert media._spotify_paused is True
        assert not media._visualizer._timer.isActive()
        media.resume()
        assert media._spotify_paused is False
        assert media._visualizer._timer.isActive()
        media.clear()
        assert media._visualizer.isHidden()
        media.deleteLater()

    def test_pause_freezes_effect_and_resume_continues(self, qapp, monkeypatch):
        media = QuestionMediaWidget()
        # drive the timer-less effect state directly
        media._question = SimpleNamespace(type="pixel_image")
        media._effect_duration = 10.0
        media._effect_elapsed = 2.0
        media._effect_running = True
        media._timer.start()
        media.pause()
        assert not media._timer.isActive()
        assert media._effect_running is True
        assert media._effect_elapsed == 2.0
        media.resume()
        assert media._timer.isActive()
        assert media._effect_elapsed == 2.0
        media.stop()
        assert media._effect_elapsed == 0.0
        assert not media._timer.isActive()
        media.deleteLater()

    def test_effect_speed_cycles_and_scales_elapsed(self, qapp):
        from types import SimpleNamespace

        media = QuestionMediaWidget()
        media._question = SimpleNamespace(type="pixel_image")
        media._effect_duration = 10.0
        media._effect_elapsed = 0.0
        media._effect_running = True
        media._timer.start()
        assert media.effect_speed == 1
        media._tick()
        assert media._effect_elapsed == pytest.approx(0.05)
        assert media.cycle_effect_speed() == 2
        media._tick()
        assert media._effect_elapsed == pytest.approx(0.15)
        assert media.cycle_effect_speed() == 3
        media._tick()
        assert media._effect_elapsed == pytest.approx(0.30)
        assert media.cycle_effect_speed() == 1
        assert media.cycle_effect_speed() == 2
        media.clear()
        assert media.effect_speed == 1
        media.deleteLater()

    def test_effect_frames_keep_fixed_target_geometry(self, qapp):
        from PyQt6.QtGui import QColor, QPixmap

        media = QuestionMediaWidget()
        media.resize(801, 599)
        media.show()
        qapp.processEvents()
        full = QPixmap(1000, 600)
        full.fill(QColor("#336699"))
        media._full_pixmap = full
        media._effect_duration = 10.0
        for qtype, extra in (
            ("pixel_image", {"pixel_size": 40}),
            ("zoom_image", {"start_zoom": 6.0, "end_zoom": 1.0}),
        ):
            media._question = SimpleNamespace(
                type=qtype, duration=10.0, **extra
            )
            target = media._target_rect()
            for step in range(21):
                media._effect_elapsed = 10.0 * step / 20.0
                media._render_effect_frame()
                frame = media._image_label.pixmap()
                assert not frame.isNull()
                assert (frame.width(), frame.height()) == (
                    target.width(), target.height()
                ), qtype
        media.close()
        media.deleteLater()


def test_render_effect_frame_respects_zoom_focus(qapp):
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from jparty.media import render_effect_frame

    source = QPixmap(100, 60)
    painter = QPainter(source)
    painter.fillRect(0, 0, 50, 60, QColor("#ff0000"))
    painter.fillRect(50, 0, 50, 60, QColor("#0000ff"))
    painter.end()
    target = QSize(100, 60)
    left = render_effect_frame(
        source, target, "zoom_image", 0.0,
        start_zoom=2.0, end_zoom=1.0, focus_x=0.25, focus_y=0.5,
    )
    right = render_effect_frame(
        source, target, "zoom_image", 0.0,
        start_zoom=2.0, end_zoom=1.0, focus_x=0.75, focus_y=0.5,
    )
    assert left.size() == target and right.size() == target
    lc = QColor(left.toImage().pixel(50, 30))
    rc = QColor(right.toImage().pixel(50, 30))
    assert lc.red() > lc.blue()
    assert rc.blue() > rc.red()


def test_sample_zoom_keyframes_interpolates_easing_and_pan(qapp):
    from jparty.media import sample_zoom_keyframes

    frames = [
        {
            "percent": 0.0,
            "zoom": 4.0,
            "focus_x": 0.2,
            "focus_y": 0.5,
            "easing": "linear",
        },
        {
            "percent": 50.0,
            "zoom": 2.0,
            "focus_x": 0.6,
            "focus_y": 0.5,
            "easing": "ease",
        },
        {
            "percent": 100.0,
            "zoom": 1.0,
            "focus_x": 0.8,
            "focus_y": 0.5,
            "easing": "ease",
        },
    ]
    assert sample_zoom_keyframes(frames, 0.0) == pytest.approx(
        (4.0, 0.2, 0.5)
    )
    assert sample_zoom_keyframes(frames, 0.25) == pytest.approx(
        (3.0, 0.4, 0.5)
    )
    assert sample_zoom_keyframes(frames, 0.625) == pytest.approx(
        (1.84375, 0.63125, 0.5)
    )
    assert sample_zoom_keyframes(frames, 0.75) == pytest.approx(
        (1.5, 0.7, 0.5)
    )
    assert sample_zoom_keyframes(frames, 1.0) == pytest.approx(
        (1.0, 0.8, 0.5)
    )

    eased = [
        {
            "percent": 0.0,
            "zoom": 4.0,
            "focus_x": 0.2,
            "focus_y": 0.5,
            "easing": "ease",
        },
        {
            "percent": 100.0,
            "zoom": 1.0,
            "focus_x": 0.8,
            "focus_y": 0.5,
            "easing": "ease",
        },
    ]
    assert sample_zoom_keyframes(eased, 0.25) == pytest.approx(
        (4.0 - 3.0 * 0.15625, 0.2 + 0.6 * 0.15625, 0.5)
    )
    held = [
        {
            "percent": 20.0,
            "zoom": 3.0,
            "focus_x": 0.3,
            "focus_y": 0.4,
            "easing": "linear",
        },
        {
            "percent": 80.0,
            "zoom": 1.0,
            "focus_x": 0.7,
            "focus_y": 0.6,
            "easing": "linear",
        },
    ]
    assert sample_zoom_keyframes(held, 0.0) == pytest.approx(
        (3.0, 0.3, 0.4)
    )
    assert sample_zoom_keyframes(held, 1.0) == pytest.approx(
        (1.0, 0.7, 0.6)
    )
    weird = [
        {
            "percent": 10**400,
            "zoom": "bad",
            "focus_x": None,
            "focus_y": 0.5,
            "easing": "linear",
        },
        {
            "percent": 100,
            "zoom": 10**400,
            "focus_x": 0.5,
            "focus_y": 0.5,
        },
    ]
    weird_result = sample_zoom_keyframes(weird, "bad")
    assert len(weird_result) == 3
    assert all(
        value == value and abs(value) != float("inf")
        for value in weird_result
    )


def test_sample_pixel_keyframes_easing_and_render(qapp):
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from jparty.media import render_effect_frame, sample_pixel_keyframes

    frames = [
        {
            "percent": 0.0,
            "pixel_size": 20,
            "easing": "linear",
        },
        {
            "percent": 50.0,
            "pixel_size": 4,
            "easing": "ease",
        },
        {
            "percent": 100.0,
            "pixel_size": 1,
            "easing": "ease",
        },
    ]
    assert sample_pixel_keyframes(frames, 0.0) == 20
    assert sample_pixel_keyframes(frames, 0.25) == 12
    assert sample_pixel_keyframes(frames, 0.625) == 4
    assert sample_pixel_keyframes(frames, 0.75) == 2
    assert sample_pixel_keyframes(frames, 1.0) == 1

    eased = [
        {"percent": 0.0, "pixel_size": 9, "easing": "ease"},
        {"percent": 100.0, "pixel_size": 1, "easing": "ease"},
    ]
    # smoothstep(0.25) = 0.15625 -> 9 - 8*0.15625 = 7.75 -> 8
    assert sample_pixel_keyframes(eased, 0.25) == 8

    source = QPixmap(60, 40)
    source.fill(QColor("#224466"))
    target = QSize(60, 40)
    coarse = render_effect_frame(
        source,
        target,
        "pixel_image",
        0.0,
        pixel_size=40,
        keyframes=frames,
    )
    clear = render_effect_frame(
        source,
        target,
        "pixel_image",
        1.0,
        pixel_size=40,
        keyframes=frames,
    )
    assert coarse.size() == target and clear.size() == target
    # At the end (block size 1) the output is smooth and matches the source.
    assert QColor(clear.toImage().pixel(30, 20)) == QColor("#224466")


def test_pixel_effect_blocks_use_source_image_resolution(qapp):
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from jparty.media import render_effect_frame

    source = QPixmap(120, 60)
    painter = QPainter(source)
    colors = ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#ff00ff", "#00ffff"]
    for index, color in enumerate(colors):
        col = index % 3
        row = index // 3
        painter.fillRect(col * 40, row * 30, 40, 30, QColor(color))
    painter.end()

    block = 40
    small = source.scaled(
        int(round(120 / block)), int(round(60 / block)),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    for width, height in ((300, 150), (600, 300), (900, 450)):
        target = QSize(width, height)
        expected = small.scaled(
            target,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        frame = render_effect_frame(
            source,
            target,
            "pixel_image",
            0.0,
            pixel_size=block,
        )
        assert frame.size() == target
        assert frame.toImage() == expected.toImage()


def test_render_effect_frame_uses_keyframes_over_legacy_focus(qapp):
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from jparty.media import render_effect_frame

    source = QPixmap(100, 60)
    painter = QPainter(source)
    painter.fillRect(0, 0, 50, 60, QColor("#ff0000"))
    painter.fillRect(50, 0, 50, 60, QColor("#0000ff"))
    painter.end()
    target = QSize(100, 60)
    keyframes = [
        {
            "percent": 0.0,
            "zoom": 2.0,
            "focus_x": 0.25,
            "focus_y": 0.5,
            "easing": "linear",
        },
        {
            "percent": 100.0,
            "zoom": 2.0,
            "focus_x": 0.75,
            "focus_y": 0.5,
            "easing": "linear",
        },
    ]
    left = render_effect_frame(
        source,
        target,
        "zoom_image",
        0.0,
        start_zoom=1.0,
        end_zoom=1.0,
        focus_x=0.75,
        focus_y=0.5,
        keyframes=keyframes,
    )
    right = render_effect_frame(
        source,
        target,
        "zoom_image",
        1.0,
        start_zoom=1.0,
        end_zoom=1.0,
        focus_x=0.25,
        focus_y=0.5,
        keyframes=keyframes,
    )
    lc = QColor(left.toImage().pixel(50, 30))
    rc = QColor(right.toImage().pixel(50, 30))
    assert lc.red() > lc.blue()
    assert rc.blue() > rc.red()


def test_media_effect_uses_question_keyframes(qapp):
    from types import SimpleNamespace

    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    media = QuestionMediaWidget()
    media.resize(100, 60)
    media.show()
    qapp.processEvents()
    full = QPixmap(100, 60)
    painter = QPainter(full)
    painter.fillRect(0, 0, 50, 60, QColor("#ff0000"))
    painter.fillRect(50, 0, 50, 60, QColor("#0000ff"))
    painter.end()
    media._full_pixmap = full
    media._effect_duration = 10.0
    media._effect_elapsed = 0.0
    media._question = SimpleNamespace(
        type="zoom_image",
        duration=10.0,
        start_zoom=2.0,
        end_zoom=1.0,
        focus_x=0.25,
        focus_y=0.5,
        keyframes=[
            {
                "percent": 0.0,
                "zoom": 2.0,
                "focus_x": 0.75,
                "focus_y": 0.5,
                "easing": "linear",
            },
            {
                "percent": 100.0,
                "zoom": 1.0,
                "focus_x": 0.75,
                "focus_y": 0.5,
                "easing": "linear",
            },
        ],
    )
    media._render_effect_frame()
    pixmap = media._image_label.pixmap()
    assert pixmap.size() == media._target_rect()
    color = QColor(pixmap.toImage().pixel(pixmap.width() // 2, pixmap.height() // 2))
    assert color.blue() > color.red()
    media.close()
    media.deleteLater()


def test_spotify_seek_worker_waits_for_new_track(monkeypatch):
    import types
    from types import SimpleNamespace
    import sys

    from jparty import media as media_mod

    calls = []
    property_reads = {"n": 0}

    class FakeSession:
        source_app_user_model_id = "Spotify.exe"

        async def try_get_media_properties_async(self):
            property_reads["n"] += 1
            if property_reads["n"] < 2:
                return SimpleNamespace(title="Old", artist="Artist")
            return SimpleNamespace(title="New", artist="Singer")

        async def try_change_playback_position_async(self, ticks):
            calls.append(ticks)
            return True

    class FakeManager:
        @staticmethod
        async def request_async():
            return SimpleNamespace(get_sessions=lambda: [FakeSession()])

    fake = types.ModuleType("winrt.windows.media.control")
    fake.GlobalSystemMediaTransportControlsSessionManager = FakeManager
    monkeypatch.setitem(sys.modules, "winrt.windows.media.control", fake)
    ok = media_mod._seek_spotify_position_async(
        25, ("Old", "Artist"), None, timeout=1.5
    )
    assert ok is True
    assert calls == [250_000_000]
