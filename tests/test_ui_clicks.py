"""Real UI-click tests using QTest (offscreen Qt).

These tests drive the actual widget tree with mouse/keyboard events: lobby
Start game, clicking a board clue card, moderator buttons (buzzers, judging,
Show answer, Close clue, score adjust, boost assign, media transport), and
the session editor dialogs.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QMessageBox

from jparty.controller import BuzzerController
from jparty.editor import QuestionEditorDialog, SessionEditorDialog, new_session_data
from jparty.game import Game, Phase
from jparty.main_display import DisplayWindow, HostWindow
from jparty.media import QuestionMediaWidget
from jparty.session import load_session

TESTGAME = Path(__file__).resolve().parents[1] / "sessions" / "testgame"


def _device(team_id, name="Alice", captain=False):
    dev = SimpleNamespace(
        id=f"{name}-{team_id}",
        name=name,
        team_id=team_id,
        captain=captain,
        kicked=False,
        ws=object(),
    )
    return dev


def _click(widget, qapp):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    qapp.processEvents()


def _confirm_read(ui):
    _click(ui.panel._read_btn, ui.qapp)
    assert ui.game.read_confirmed is True


@pytest.fixture
def ui(qapp, monkeypatch):
    monkeypatch.setattr("jparty.game.play_wave", lambda name: None)
    monkeypatch.setattr("jparty.board_widget.play_wave", lambda name: None)
    session = load_session(TESTGAME)
    controller = BuzzerController(port=0)
    media = QuestionMediaWidget()
    game = Game(session, controller, media)
    host = HostWindow(game, controller)
    display = DisplayWindow(game)
    host.show()
    display.show()
    qapp.processEvents()
    yield SimpleNamespace(
        game=game,
        controller=controller,
        media=media,
        host=host,
        display=display,
        panel=host.moderator,
        qapp=qapp,
    )
    game.reset()
    media.stop()
    host.close()
    display.close()
    qapp.processEvents()


def _card_for(host, question):
    for ci, cat in enumerate(game_board(host).categories):
        for ri, q in enumerate(cat.questions):
            if q is question:
                return host.board_widget.question_cards[ci][ri]
    raise AssertionError("question card not found")


def game_board(host):
    return host.board_widget._board


def _first_clue(host, *, type_=None, boost=False):
    for cat in game_board(host).categories:
        for q in cat.questions:
            if q.boost != boost:
                continue
            if type_ is None or q.type == type_:
                return q
    raise AssertionError("no matching clue")


def _start_game_by_click(ui):
    click = ui.host.setup.start_btn
    assert click.isEnabled()
    _click(click, ui.qapp)
    assert ui.game.phase is Phase.ONBOARDING
    assert ui.game.finish_onboarding()
    ui.qapp.processEvents()
    assert ui.game.phase is Phase.PLAYING


class TestLobbyAndBoardClicks:
    def test_start_game_and_open_close_clue_by_clicking(self, ui):
        _start_game_by_click(ui)
        assert ui.host.current_page == "board"
        assert ui.host.board_widget._board is ui.game.current_board

        q = _first_clue(ui.host, type_="text", boost=False)
        card = _card_for(ui.host, q)
        _click(card, ui.qapp)
        assert ui.game.current_question is q
        assert ui.display.current_page == "question"
        assert ui.display.question_widget.question_label.text() == q.question

        # Close clue button in the moderator panel
        close = ui.panel._close_btn
        assert close.isEnabled()
        _click(close, ui.qapp)
        assert ui.game.current_question is None
        assert ui.display.current_page == "board"
        assert card.text == str(q.value)  # host shows greyed replay target
        display_card = ui.display.board_widget.card_for_question(q)
        assert display_card is not None and display_card.text == ""

    def test_board_value_font_stays_big_after_opening_and_closing(self, ui):
        _start_game_by_click(ui)
        ui.display.resize(1600, 900)
        ui.qapp.processEvents()
        card = ui.host.board_widget.question_cards[0][0]
        sibling = ui.host.board_widget.question_cards[1][0]
        display_sibling = ui.display.board_widget.question_cards[1][0]
        before = sibling.label.font().pixelSize()
        display_before = display_sibling.label.font().pixelSize()
        assert before > 20
        assert display_before > 20
        _click(card, ui.qapp)
        assert ui.game.current_question is card.question
        assert sibling.label.font().pixelSize() == before
        assert display_sibling.label.font().pixelSize() == display_before
        _click(ui.panel._close_btn, ui.qapp)
        assert ui.game.current_question is None
        assert sibling.label.font().pixelSize() == before
        assert display_sibling.label.font().pixelSize() == display_before

    def test_host_board_marks_boost_with_underline_not_star(self, ui):
        _start_game_by_click(ui)
        cards = [
            card
            for column in ui.host.board_widget.question_cards
            for card in column
            if card.question is not None
        ]
        boost = next(card for card in cards if card.question.boost)
        normal = next(card for card in cards if not card.question.boost)
        assert all("★" not in card.text for card in cards)
        assert boost.label.font().underline() is True
        assert normal.label.font().underline() is False

    def test_moderator_buzzer_toggle_by_clicking(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        assert ui.controller.buzz_open is True
        assert ui.panel._buzzer_btn.text() == "Close buzzers"
        _click(ui.panel._buzzer_btn, ui.qapp)
        assert ui.controller.buzz_open is False
        assert ui.panel._buzzer_btn.text() == "Open buzzers"
        _click(ui.panel._buzzer_btn, ui.qapp)
        assert ui.controller.buzz_open is True

    def test_join_qr_button_shows_welcome_and_clue_hides_it(self, ui):
        _start_game_by_click(ui)
        assert ui.display.current_page == "board"
        _click(ui.panel._qr_btn, ui.qapp)
        assert ui.game.join_screen_requested is True
        assert ui.display.current_page == "welcome"
        assert not ui.display.welcome.qr_label.pixmap().isNull()
        assert ui.panel._qr_btn.text() == "Hide join QR"
        _click(ui.panel._qr_btn, ui.qapp)
        assert ui.display.current_page == "board"
        # showing the QR then clicking a clue hides the QR for the question
        _click(ui.panel._qr_btn, ui.qapp)
        assert ui.display.current_page == "welcome"
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        assert ui.game.join_screen_requested is False
        assert ui.display.current_page == "question"
        assert not ui.panel._qr_btn.isEnabled()
        _click(ui.panel._close_btn, ui.qapp)
        assert ui.display.current_page == "board"
        assert ui.panel._qr_btn.isEnabled()

    def test_add_team_via_moderator_ui(self, ui):
        edit = ui.panel._add_team_edit
        before = len(ui.game.session.teams)
        QTest.keyClicks(edit, "UI Clickers")
        QTest.keyClick(edit, Qt.Key.Key_Return)
        ui.qapp.processEvents()
        assert len(ui.game.session.teams) == before + 1
        assert any(t.name == "UI Clickers" for t in ui.game.session.teams)
        assert any(
            t["name"] == "UI Clickers"
            for t in ui.controller.teams.values()
        )


class TestBoardAdvanceClicks:
    def _complete_board_with_last_clue(self, ui, board, *, click_close=True):
        clues = [q for c in board.categories for q in c.questions]
        for q in clues[:-1]:
            q._played = True
        last = clues[-1]
        card = _card_for(ui.host, last)
        _click(card, ui.qapp)
        assert ui.game.current_question is last
        if click_close:
            _click(ui.panel._close_btn, ui.qapp)
        return last

    def test_board_complete_shows_next_board_prompt_and_click_advances(self, ui):
        _start_game_by_click(ui)
        board = ui.game.current_board
        self._complete_board_with_last_clue(ui, board)
        assert ui.game.board_pending_advance is True
        assert ui.game.board_index == 0
        assert ui.host.advance_bar.isVisibleTo(ui.host)
        assert ui.host.advance_btn.text() == "Next board"
        _click(ui.host.advance_btn, ui.qapp)
        assert ui.game.board_index == 1
        assert ui.game.current_board.id == "board-2"
        assert ui.host.board_widget._board.id == "board-2"
        assert ui.host.advance_bar.isHidden()

    def test_skipped_last_board_banner_starts_final(self, ui):
        ui.game.start_game([ui.game.session.boards[0]])
        ui.qapp.processEvents()
        ui.game.skip_board()
        ui.qapp.processEvents()
        assert ui.game.current_board is None
        assert ui.host.advance_bar.isVisibleTo(ui.host)
        assert ui.host.advance_btn.text() == "Start Final Question"
        _click(ui.host.advance_btn, ui.qapp)
        assert ui.game.phase is Phase.FINAL
        assert ui.display.current_page == "final"
        assert not ui.host.advance_bar.isVisibleTo(ui.host)

    def test_banner_hides_while_question_open(self, ui):
        ui.game.start_game([ui.game.session.boards[0]])
        ui.qapp.processEvents()
        ui.game.skip_board()
        ui.qapp.processEvents()
        assert ui.host.advance_bar.isVisibleTo(ui.host)
        clue = ui.game.session.boards[0].categories[0].questions[0]
        assert ui.game.select_clue(clue)
        ui.qapp.processEvents()
        assert not ui.host.advance_bar.isVisibleTo(ui.host)
        # continue is a no-op while the question is open
        ui.game.continue_after_board()
        assert ui.game.phase is Phase.PLAYING
        assert ui.game.current_question is clue

    def test_last_board_prompt_starts_final_jeopardy_from_same_button(self, ui):
        # run a one-board game so board 1 is the last board
        ui.game.start_game([ui.game.session.boards[0]])
        ui.qapp.processEvents()
        board = ui.game.current_board
        self._complete_board_with_last_clue(ui, board)
        assert ui.game.board_pending_advance is True
        assert ui.game.phase is Phase.PLAYING
        assert ui.host.advance_bar.isVisibleTo(ui.host)
        assert ui.host.advance_btn.text() == "Start Final Question"
        _click(ui.host.advance_btn, ui.qapp)
        assert ui.game.phase is Phase.FINAL
        assert ui.display.current_page == "final"
        assert not ui.host.advance_bar.isVisibleTo(ui.host)


class TestJudgingClicks:
    def test_question_read_button_click_confirms(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        assert ui.game.read_confirmed is False
        assert not ui.panel._read_btn.isHidden()
        assert ui.panel._read_btn.isEnabled()
        assert ui.display.question_widget.question_label.text() == q.question
        _confirm_read(ui)
        assert ui.panel._read_btn.isHidden()
        assert ui.panel._context_bar.isHidden()
        assert ui.display.question_widget.question_label.text() == q.question
        _click(ui.panel._close_btn, ui.qapp)

    def test_spacebar_confirms_read_after_early_buzz(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        team_id = ui.game.session.teams[0].id
        ui.game.handle_event("buzz", {"device": _device(team_id, "Alice")})
        ui.qapp.processEvents()
        assert ui.game.pending_buzz is not None
        assert ui.game.buzz_team_id == team_id
        assert ui.display.question_widget.question_label.text() == ""
        assert ui.display.question_widget.card._front == ""
        assert ui.panel._correct_btn.isEnabled()
        assert ui.panel._wrong_btn.isEnabled()
        assert ui.panel._read_btn.isEnabled()

        ui.host.raise_()
        ui.host.activateWindow()
        ui.qapp.processEvents()
        QTest.keyClick(ui.host, Qt.Key.Key_Space)
        ui.qapp.processEvents()
        assert ui.game.read_confirmed is True
        assert ui.game.pending_buzz is None
        assert ui.game.buzz_team_id == team_id
        assert ui.panel._read_btn.isHidden()
        assert not ui.panel._reset_buzz_btn.isHidden()
        assert ui.panel._reset_buzz_btn.isEnabled()
        assert not ui.panel._context_bar.isHidden()
        assert ui.display.question_widget.question_label.text() == q.question
        assert ui.panel._correct_btn.isEnabled()
        _click(ui.panel._close_btn, ui.qapp)

    def test_early_buzz_correct_shows_question_then_show_answer(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        team_id = ui.game.session.teams[0].id
        ui.game.handle_event("buzz", {"device": _device(team_id, "Alice")})
        ui.qapp.processEvents()
        assert ui.game.pending_buzz is not None
        assert ui.display.question_widget.question_label.text() == ""
        assert ui.panel._correct_btn.isEnabled()
        assert ui.panel._wrong_btn.isEnabled()

        _click(ui.panel._correct_btn, ui.qapp)
        assert ui.game.scores[team_id] == q.value
        assert ui.game.answer_revealed is False
        assert ui.game.read_confirmed is True
        assert ui.display.question_widget.question_label.text() == q.question
        assert ui.display.question_widget.card._front == q.question
        assert ui.display.question_widget.answer_label.text() == ""
        assert ui.panel._read_btn.isHidden()
        assert not ui.panel._correct_btn.isEnabled()
        assert not ui.panel._wrong_btn.isEnabled()
        assert ui.panel._reveal_btn.isEnabled()

        _click(ui.panel._reveal_btn, ui.qapp)
        assert ui.game.answer_revealed is True
        assert q.answer in ui.display.question_widget.answer_label.text()
        assert not ui.panel._reveal_btn.isEnabled()
        _click(ui.panel._close_btn, ui.qapp)

    def test_spacebar_does_not_steal_typing_in_team_name(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        edit = ui.panel._add_team_edit
        edit.setFocus()
        QTest.keyClicks(edit, "Team Space")
        ui.qapp.processEvents()
        assert edit.text() == "Team Space"
        assert ui.game.read_confirmed is False
        _click(ui.panel._close_btn, ui.qapp)

    def test_space_does_not_activate_focused_host_button_enter_does(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        _confirm_read(ui)
        reveal_btn = ui.panel._reveal_btn
        assert reveal_btn.isEnabled()
        ui.host.raise_()
        ui.host.activateWindow()
        reveal_btn.setFocus()
        ui.qapp.processEvents()
        assert ui.qapp.focusWidget() is reveal_btn
        QTest.keyClick(reveal_btn, Qt.Key.Key_Space)
        ui.qapp.processEvents()
        assert ui.game.answer_revealed is False
        assert ui.game.current_question is q
        for modifier in (
            Qt.KeyboardModifier.ShiftModifier,
            Qt.KeyboardModifier.ControlModifier,
        ):
            QTest.keyClick(
                reveal_btn, Qt.Key.Key_Space, modifier
            )
            ui.qapp.processEvents()
            assert ui.game.answer_revealed is False
            assert ui.game.current_question is q
        QTest.keyClick(reveal_btn, Qt.Key.Key_Return)
        ui.qapp.processEvents()
        assert ui.game.answer_revealed is True
        assert q.answer in ui.display.question_widget.answer_label.text()
        _click(ui.panel._close_btn, ui.qapp)

    def test_space_on_focused_button_confirms_read_instead_of_clicking(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        close_btn = ui.panel._close_btn
        ui.host.raise_()
        ui.host.activateWindow()
        close_btn.setFocus()
        ui.qapp.processEvents()
        assert ui.qapp.focusWidget() is close_btn
        QTest.keyClick(close_btn, Qt.Key.Key_Space)
        ui.qapp.processEvents()
        assert ui.game.current_question is q
        assert ui.game.read_confirmed is True
        _click(close_btn, ui.qapp)

    def test_reset_buzz_button_releases_accidental_buzz(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        _confirm_read(ui)
        team_id = ui.game.session.teams[0].id
        ui.game.handle_event("buzz", {"device": _device(team_id, "Alice")})
        ui.qapp.processEvents()
        assert ui.game.buzz_team_id == team_id
        assert not ui.panel._reset_buzz_btn.isHidden()
        assert ui.panel._reset_buzz_btn.isEnabled()
        _click(ui.panel._reset_buzz_btn, ui.qapp)
        assert ui.game.buzz_team_id is None
        assert ui.game.scores[team_id] == 0
        assert ui.controller.buzz_open is True
        assert ui.panel._reset_buzz_btn.isHidden()
        assert ui.game.current_question is q
        assert ui.display.question_widget.question_label.text() == q.question
        _click(ui.panel._close_btn, ui.qapp)

    def test_wrong_answer_keeps_answer_hidden_then_show_answer_click(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        _confirm_read(ui)
        team_id = ui.game.session.teams[0].id
        ui.game.handle_event("buzz", {"device": _device(team_id, "Alice")})
        ui.qapp.processEvents()
        assert ui.panel._wrong_btn.isEnabled()
        _click(ui.panel._wrong_btn, ui.qapp)

        assert ui.game.scores[team_id] == -q.value
        assert ui.game.answer_revealed is False
        assert ui.display.question_widget.answer_label.text() == ""
        assert "Wrong" in ui.display.question_widget.status_label.text()
        assert ui.controller.buzz_open is True  # others may still buzz

        assert ui.panel._reveal_btn.isEnabled()
        _click(ui.panel._reveal_btn, ui.qapp)
        assert ui.game.answer_revealed is True
        assert ui.game.answered is True
        assert ui.controller.buzz_open is False  # revealing ends the clue
        assert q.answer in ui.display.question_widget.answer_label.text()
        assert not ui.panel._reveal_btn.isEnabled()

        _click(ui.panel._close_btn, ui.qapp)
        assert ui.game.current_question is None

    def test_other_team_can_buzz_after_wrong_and_correct_click(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        _confirm_read(ui)
        team_a, team_b = [t.id for t in ui.game.session.teams[:2]]
        ui.game.handle_event("buzz", {"device": _device(team_a, "Alice")})
        _click(ui.panel._wrong_btn, ui.qapp)
        assert ui.game.scores[team_a] == -q.value

        ui.game.handle_event("buzz", {"device": _device(team_b, "Bob")})
        ui.qapp.processEvents()
        assert ui.game.buzz_team_id == team_b
        assert ui.panel._correct_btn.isEnabled()
        _click(ui.panel._correct_btn, ui.qapp)
        assert ui.game.scores[team_b] == q.value
        assert ui.game.answer_revealed is True
        assert q.answer in ui.display.question_widget.answer_label.text()
        _click(ui.panel._close_btn, ui.qapp)

    def test_score_adjust_buttons_by_click(self, ui):
        _start_game_by_click(ui)
        team_id = ui.game.session.teams[0].id
        ui.panel._delta_spin.setValue(250)
        plus = next(btn for btn, sign in ui.panel._delta_buttons if sign > 0)
        _click(plus, ui.qapp)
        assert ui.game.scores[team_id] == 250
        minus = next(btn for btn, sign in ui.panel._delta_buttons if sign < 0)
        _click(minus, ui.qapp)
        assert ui.game.scores[team_id] == 0


class TestMediaAndBoostClicks:
    def test_media_transport_buttons_by_click(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="pixel_image")
        _click(_card_for(ui.host, q), ui.qapp)
        assert ui.display.current_page == "question"
        controls = ui.host.board_widget._controls
        # only media-specific controls live in the clicked clue tile
        assert controls.pause_btn.isVisible()
        assert controls.replay_btn.isVisible()
        assert not controls.spotify_btn.isVisible()
        for shared in (
            "correct_btn",
            "wrong_btn",
            "reveal_question_btn",
            "cancel_boost_btn",
            "show_answer_btn",
            "close_btn",
        ):
            assert not hasattr(controls, shared)
        _click(controls.pause_btn, ui.qapp)
        assert ui.media.paused is True
        assert controls.pause_btn.toolTip() == "Resume"
        _click(controls.pause_btn, ui.qapp)
        assert ui.media.paused is False
        assert controls.pause_btn.toolTip() == "Pause"
        _click(controls.replay_btn, ui.qapp)
        _click(ui.panel._close_btn, ui.qapp)
        assert ui.game.current_question is None
        # sidebar controls still work too
        q2 = next(
            q for c in ui.host.board_widget._board.categories
            for q in c.questions
            if q.type == "pixel_image" and not q._played
        )
        _click(_card_for(ui.host, q2), ui.qapp)
        assert not ui.panel._pause_btn.isHidden()
        assert ui.panel._pause_btn.isEnabled()
        assert not ui.panel._replay_btn.isHidden()
        assert not ui.panel._stop_btn.isHidden()
        assert ui.panel._spotify_btn.isHidden()
        _click(ui.panel._pause_btn, ui.qapp)
        assert ui.media.paused is True
        _click(ui.panel._pause_btn, ui.qapp)
        assert ui.media.paused is False
        _click(ui.panel._replay_btn, ui.qapp)
        _click(ui.panel._stop_btn, ui.qapp)
        _click(ui.panel._close_btn, ui.qapp)
        assert ui.game.current_question is None
        assert ui.panel._pause_btn.isHidden()
        assert ui.panel._replay_btn.isHidden()
        assert ui.panel._stop_btn.isHidden()
        assert ui.panel._spotify_btn.isHidden()
        assert ui.panel._context_bar.isHidden()

    def test_effect_speed_toggle_by_click(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="pixel_image")
        _click(_card_for(ui.host, q), ui.qapp)
        controls = ui.host.board_widget._controls
        assert controls.speed_btn.isVisible()
        assert ui.panel._speed_btn.isVisible()
        assert ui.panel._speed_btn.isEnabled()
        assert ui.media.effect_speed == 1
        assert ui.panel._speed_btn.toolTip() == (
            "Image effect speed 1x (click for 2x)"
        )
        assert controls.speed_btn.toolTip() == (
            "Image effect speed 1x (click for 2x)"
        )

        _click(controls.speed_btn, ui.qapp)
        assert ui.media.effect_speed == 2
        assert ui.panel._speed_btn.toolTip() == (
            "Image effect speed 2x (click for 3x)"
        )
        assert ui.panel._speed_btn.accessibleName() == "Image effect speed 2x"
        assert controls.speed_btn.toolTip() == (
            "Image effect speed 2x (click for 3x)"
        )
        _click(ui.panel._speed_btn, ui.qapp)
        assert ui.media.effect_speed == 3
        assert ui.panel._speed_btn.toolTip() == (
            "Image effect speed 3x (click for 1x)"
        )
        _click(ui.panel._speed_btn, ui.qapp)
        assert ui.media.effect_speed == 1

        # Replay keeps the selected speed; the next question resets to 1x.
        _click(ui.panel._speed_btn, ui.qapp)
        assert ui.media.effect_speed == 2
        _click(ui.panel._replay_btn, ui.qapp)
        assert ui.media.effect_speed == 2
        _click(ui.panel._close_btn, ui.qapp)

        qz = _first_clue(ui.host, type_="zoom_image")
        _click(_card_for(ui.host, qz), ui.qapp)
        assert ui.media.effect_speed == 1
        assert ui.panel._speed_btn.isVisible()
        assert ui.host.board_widget._controls.speed_btn.isVisible()
        _click(ui.panel._close_btn, ui.qapp)

        qv = _first_clue(ui.host, type_="video")
        _click(_card_for(ui.host, qv), ui.qapp)
        assert ui.panel._speed_btn.isHidden()
        assert ui.host.board_widget._controls.speed_btn.isHidden()
        _click(ui.panel._close_btn, ui.qapp)

    def test_boost_assign_wager_floor_and_judge_by_click(self, ui):
        _start_game_by_click(ui)
        q = _first_clue(ui.host, type_="text", boost=True)
        board = ui.host.board_widget._board
        col = next(
            ci for ci, c in enumerate(board.categories)
            if q in c.questions
        )
        row = board.categories[col].questions.index(q)
        _click(ui.host.board_widget.question_cards[col][row], ui.qapp)

        assert not ui.panel._boost_combo.isHidden()
        target = ui.game.session.teams[1]
        idx = ui.panel._boost_combo.findData(target.id)
        ui.panel._boost_combo.setCurrentIndex(idx)
        _click(ui.panel._boost_assign_btn, ui.qapp)
        assert ui.game.boost_team_id == target.id

        ui.game.handle_event(
            "wager",
            {"device": _device(target.id, "Bob", captain=True), "amount": 400},
        )
        ui.qapp.processEvents()
        # no second buzz needed, but judging waits for the host to reveal the
        # hidden boost question from the moderator panel under the clue text
        assert ui.game.buzz_team_id == target.id
        assert ui.game.question_visible is False
        assert not ui.panel._correct_btn.isEnabled()
        assert ui.panel._boost_cancel_btn.isEnabled() is False
        controls = ui.host.board_widget._controls
        assert ui.host.board_widget._control_card is (
            ui.host.board_widget.question_cards[col][row]
        )
        # text boost has no tile media controls; reveal is a shared button
        assert not controls.isVisible()
        assert not ui.panel._reveal_question_btn.isHidden()
        assert ui.panel._reveal_question_btn.isEnabled()
        _click(ui.panel._reveal_question_btn, ui.qapp)
        assert ui.game.question_visible is True
        assert ui.panel._correct_btn.isEnabled()
        assert ui.panel._reveal_question_btn.isHidden()

        _click(ui.panel._correct_btn, ui.qapp)
        assert ui.game.scores[target.id] == 400
        assert ui.display.question_widget.answer_label.text() != ""
        _click(ui.panel._close_btn, ui.qapp)
        assert ui.game.current_question is None


    def test_media_boost_reveal_shows_tile_media_controls(self, ui):
        _start_game_by_click(ui)
        board = ui.host.board_widget._board
        bq = next(
            q
            for c in board.categories
            for q in c.questions
            if q.boost and q.type != "text"
        )
        col = next(
            ci for ci, c in enumerate(board.categories) if bq in c.questions
        )
        row = board.categories[col].questions.index(bq)
        _click(ui.host.board_widget.question_cards[col][row], ui.qapp)
        controls = ui.host.board_widget._controls
        # hidden boost: no tile media controls even for a media clue
        assert not controls.isVisible()
        target = ui.game.session.teams[1]
        ui.panel._boost_combo.setCurrentIndex(
            ui.panel._boost_combo.findData(target.id)
        )
        _click(ui.panel._boost_assign_btn, ui.qapp)
        ui.game.handle_event(
            "wager",
            {"device": _device(target.id, "Bob", captain=True), "amount": 100},
        )
        ui.qapp.processEvents()
        assert not controls.isVisible()
        assert ui.panel._reveal_question_btn.isEnabled()
        _click(ui.panel._reveal_question_btn, ui.qapp)
        assert ui.game.question_visible is True
        assert controls.isVisible()
        assert controls.pause_btn.isVisible()
        assert controls.replay_btn.isVisible()
        assert not controls.spotify_btn.isVisible()
        _click(ui.panel._close_btn, ui.qapp)

    def test_media_boost_cancel_shows_tile_media_controls(self, ui):
        _start_game_by_click(ui)
        board = ui.host.board_widget._board
        bq = next(
            q
            for c in board.categories
            for q in c.questions
            if q.boost and q.type != "text"
        )
        col = next(
            ci for ci, c in enumerate(board.categories) if bq in c.questions
        )
        row = board.categories[col].questions.index(bq)
        _click(ui.host.board_widget.question_cards[col][row], ui.qapp)
        controls = ui.host.board_widget._controls
        assert not controls.isVisible()
        _click(ui.panel._boost_cancel_btn, ui.qapp)
        assert controls.isVisible()
        assert controls.pause_btn.isVisible()
        assert controls.replay_btn.isVisible()
        _click(ui.panel._close_btn, ui.qapp)

    def test_full_game_flow_through_ui_clicks(self, ui, monkeypatch):
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
        )
        _start_game_by_click(ui)

        # 1) normal clue: wrong -> other team buzzes -> correct -> close
        q = _first_clue(ui.host, type_="text", boost=False)
        _click(_card_for(ui.host, q), ui.qapp)
        _confirm_read(ui)
        team_a, team_b = [t.id for t in ui.game.session.teams[:2]]
        ui.game.handle_event("buzz", {"device": _device(team_a, "Alice")})
        _click(ui.panel._wrong_btn, ui.qapp)
        assert ui.game.awaiting_rebuzz is True
        assert ui.display.question_widget.answer_label.text() == ""
        ui.game.handle_event("buzz", {"device": _device(team_b, "Bob")})
        ui.qapp.processEvents()
        assert ui.game.buzz_team_id == team_b
        assert ui.panel._correct_btn.isEnabled()
        _click(ui.panel._correct_btn, ui.qapp)
        assert q.answer in ui.display.question_widget.answer_label.text()
        _click(ui.panel._close_btn, ui.qapp)

        # 2) boost clue via the panel: assign -> captain wagers -> floor
        bq = next(
            q for c in ui.host.board_widget._board.categories
            for q in c.questions
            if q.boost and not q._played
        )
        col = next(
            ci for ci, c in enumerate(ui.host.board_widget._board.categories)
            if bq in c.questions
        )
        row = ui.host.board_widget._board.categories[col].questions.index(bq)
        _click(ui.host.board_widget.question_cards[col][row], ui.qapp)
        target = ui.game.session.teams[1]
        ui.panel._boost_combo.setCurrentIndex(
            ui.panel._boost_combo.findData(target.id)
        )
        _click(ui.panel._boost_assign_btn, ui.qapp)
        ui.game.handle_event(
            "wager",
            {"device": _device(target.id, "Bob", captain=True), "amount": 200},
        )
        ui.qapp.processEvents()
        assert ui.game.buzz_team_id == target.id
        # question hidden until the host clicks Reveal question in the panel
        assert ui.game.question_visible is False
        assert not ui.panel._correct_btn.isEnabled()
        controls = ui.host.board_widget._controls
        assert ui.host.board_widget._control_card is (
            ui.host.board_widget.question_cards[col][row]
        )
        assert not controls.isVisible()
        assert ui.panel._reveal_question_btn.isEnabled()
        _click(ui.panel._reveal_question_btn, ui.qapp)
        assert ui.game.question_visible is True
        assert ui.panel._correct_btn.isEnabled()
        assert ui.panel._reveal_question_btn.isHidden()
        _click(ui.panel._wrong_btn, ui.qapp)  # answer stays hidden, clue ends
        assert ui.game.answer_revealed is False
        _click(ui.panel._reveal_btn, ui.qapp)
        assert bq.answer in ui.display.question_widget.answer_label.text()
        _click(ui.panel._close_btn, ui.qapp)

        # 3) Final Question: jump via the stage dropdown, submit for all
        #    captains, review/advance via the panel buttons until finished.
        index = ui.panel._stage_combo.findData("final")
        assert index >= 0
        ui.panel._on_stage_combo(index)
        ui.qapp.processEvents()
        assert ui.game.phase is Phase.FINAL
        for team in ui.game.session.teams:
            ui.game.handle_event(
                "fj_wager",
                {
                    "device": _device(team.id, f"Cap-{team.id}", captain=True),
                    "wager": 0,
                },
            )
        ui.qapp.processEvents()
        _click(ui.panel._show_final_question_btn, ui.qapp)
        assert ui.game.final_question_revealed is True
        for team in ui.game.session.teams:
            ui.game.handle_event(
                "fj_answer",
                {
                    "device": _device(team.id, f"Cap-{team.id}", captain=True),
                    "answer": "Final answer",
                },
            )
        ui.qapp.processEvents()
        _click(ui.panel._start_review_btn, ui.qapp)
        guard = 0
        while ui.game.phase is Phase.FINAL and guard < 12:
            _click(ui.panel._fj_correct_btn, ui.qapp)
            if ui.game.phase is Phase.FINAL:
                _click(ui.panel._fj_next_btn, ui.qapp)
            guard += 1
        assert ui.game.phase is Phase.FINISHED
        assert ui.display.final_display.stack.currentWidget() is (
            ui.display.final_display.page_finished
        )


class TestEditorClicks:
    def test_editor_add_team_and_save_by_click(self, qapp, tmp_path):
        folder = tmp_path / "clicked-session"
        dlg = SessionEditorDialog(new_session_data("Click Test"), folder)
        dlg.show()
        qapp.processEvents()

        dlg.team_edit.selectAll()
        QTest.keyClicks(dlg.team_edit, "Mouse Crew")
        _click(dlg.add_team_btn, qapp)
        assert any(t["name"] == "Mouse Crew" for t in dlg.data["teams"])
        assert dlg.teams_list.count() == 3

        save = dlg.buttons.button(QDialogButtonBox.StandardButton.Save)
        _click(save, qapp)
        assert dlg.saved_path == folder / "session.json"
        assert dlg.result() == QDialog.DialogCode.Accepted
        loaded = load_session(folder)
        assert any(t.name == "Mouse Crew" for t in loaded.teams)
        dlg.close()

    def test_question_editor_save_by_click(self, qapp, tmp_path):
        dlg = QuestionEditorDialog(
            {
                "id": "q1",
                "type": "text",
                "question": "Q?",
                "answer": "A",
                "boost": False,
            },
            tmp_path,
        )
        dlg.show()
        qapp.processEvents()
        dlg.type_combo.setCurrentText("text")
        dlg.boost_check.click()
        save = dlg.buttons.button(QDialogButtonBox.StandardButton.Save)
        _click(save, qapp)
        assert dlg.result() == QDialog.DialogCode.Accepted
        assert dlg.data["boost"] is True
        dlg.close()
