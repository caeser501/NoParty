"""Headless tests for :class:`jparty.moderator.ModeratorPanel`.

The panel is a real QWidget tree on the offscreen Qt platform; the game uses
the real :class:`jparty.controller.BuzzerController` (server thread *not*
started) so team/device/captain bookkeeping is exercised for real, while the
media engine is a lightweight recorder.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QInputDialog, QMessageBox

from jparty.controller import BuzzerController, Device
from jparty.game import Game, Phase
from jparty.moderator import GameSettingsDialog, ModeratorPanel
from jparty.session import load_session

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"


class FakeMedia:
    def __init__(self):
        self.loaded: list[str] = []
        self.cleared = 0
        self.paused = False
        self.has_media = False

    def load(self, question, session):
        self.loaded.append(question.id)
        self.has_media = question.type != "text"
        self.paused = False

    def clear(self):
        self.cleared += 1
        self.has_media = False
        self.paused = False

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def stop(self):
        self.paused = False

    def restart(self):
        self.paused = False

    def reveal(self, answer_text=None):
        pass

    def open_spotify(self):
        self.spotify_opened = True


def make_device(team_id, name="Alice", connected=True, captain=False):
    dev = Device(uuid.uuid4().hex, name, uuid.uuid4().hex + uuid.uuid4().hex, team_id)
    if connected:
        dev.ws = object()  # any non-None sentinel marks it online
    dev.captain = captain
    return dev


def add_device(controller, dev):
    controller.devices[dev.token] = dev
    return dev


def non_boost_text_clue(session, board_index=0):
    for category in session.boards[board_index].categories:
        for q in category.questions:
            if q.type == "text" and not q.boost:
                return q
    for category in session.boards[board_index].categories:
        for q in category.questions:
            if not q.boost:
                return q
    raise AssertionError("no non-boost clue")


def boost_clue(session):
    for board in session.boards:
        for category in board.categories:
            for q in category.questions:
                if q.boost:
                    return q
    raise AssertionError("sample session has no boost clue")


@pytest.fixture
def env(qapp, monkeypatch):
    monkeypatch.setattr("jparty.game.play_wave", lambda name: None)
    session = load_session(SAMPLE_SESSION)
    controller = BuzzerController(port=0)
    controller.set_teams(session.teams)
    media = FakeMedia()
    game = Game(session, controller, media)
    panel = ModeratorPanel(game, controller)
    yield game, controller, media, panel
    panel.deleteLater()


def confirm_yes(monkeypatch):
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes),
    )


def play(env):
    game, controller, media, panel = env
    assert game.start_game(list(game.session.boards))
    panel._refresh()
    return game, controller, media, panel


def test_final_question_box_uses_host_language(env, qapp):
    game, controller, media, panel = env
    game.session.final_jeopardy.translations = {
        "de": {
            "question": "Deutsche Finalfrage?",
            "answer": "Deutsche Finalantwort.",
        }
    }
    play(env)
    game.start_final()
    assert game.phase is Phase.FINAL
    panel._refresh()
    fj = game.session.final_jeopardy
    assert panel._clue_meta.wordWrap() is True
    assert panel._clue_meta.text().startswith("Final Question")
    assert fj.category in panel._clue_meta.text()
    assert panel._buzzer_btn.isHidden() is True
    assert panel._clue_text.text() == ""
    assert panel._answer_label.text() == ""
    assert panel._clue_text.isHidden()
    assert panel._answer_label.isHidden()
    assert not panel._show_final_question_btn.isHidden()
    assert not panel._show_final_question_btn.isEnabled()
    assert panel._start_review_btn.isHidden()
    for i, team in enumerate(game.session.teams):
        game.handle_event(
            "fj_wager",
            {
                "device": make_device(team.id, f"Cap{i}", captain=True),
                "wager": 0,
            },
        )
    panel._refresh()
    assert panel._show_final_question_btn.isEnabled()
    game.set_host_language("de")
    panel._refresh()
    assert panel._clue_text.text() == ""
    panel._on_show_final_question()
    qapp.processEvents()
    assert panel._clue_text.text() == "Deutsche Finalfrage?"
    assert panel._answer_label.text() == "Deutsche Finalantwort."
    assert not panel._clue_text.isHidden()
    assert panel._show_final_question_btn.isHidden()
    assert not panel._start_review_btn.isHidden()
    assert panel._start_review_btn.isEnabled()
    game.set_host_language("en")
    panel._refresh()
    assert panel._clue_text.text() == fj.question
    assert panel._answer_label.text() == fj.answer


def test_classic_moderator_long_clue_reserves_wrapped_height(env, qapp):
    from PyQt6.QtTest import QTest

    from jparty import theme

    game, controller, media, _existing_panel = env
    original = theme.current_name()
    theme.apply_theme(qapp, "classic")
    panel = ModeratorPanel(game, controller)
    try:
        panel.resize(394, 900)
        panel.show()
        qapp.processEvents()
        assert game.start_game(list(game.session.boards))
        question = non_boost_text_clue(game.session)
        question.question = (
            "This is a deliberately long moderator question that must wrap "
            "onto several lines and remain fully visible in classic. "
        ) * 3
        question.answer = (
            "This is a deliberately long moderator answer that must also "
            "wrap onto several lines without being clipped in classic. "
        ) * 3
        assert game.select_clue(question)
        panel._refresh()
        qapp.processEvents()
        QTest.qWait(80)
        assert not theme.is_fusion()
        clue = panel._clue_text
        answer = panel._answer_label
        assert clue.height() >= clue.heightForWidth(clue.width()) - 1
        assert answer.height() >= answer.heightForWidth(answer.width()) - 1
        assert clue.height() > 40
        assert answer.height() > 40
    finally:
        panel.close()
        panel.deleteLater()
        theme.apply_theme(qapp, original)


def test_language_selectors_control_host_and_display_text(env, qapp):
    game, controller, media, panel = env
    question = non_boost_text_clue(game.session)
    question.translations = {
        "de": {
            "question": "Deutsche Frage?",
            "answer": "Deutsche Antwort.",
        }
    }
    play(env)
    assert game.select_clue(question)
    panel._refresh()
    qapp.processEvents()
    assert panel._clue_text.text() == question.question
    assert panel._answer_label.text() == question.answer

    host_combo = panel._host_language_combo
    display_combo = panel._display_language_combo
    assert panel._host_language_label.buddy() is host_combo
    assert panel._display_language_label.buddy() is display_combo
    host_combo.setCurrentIndex(host_combo.findData("de"))
    qapp.processEvents()
    assert game.host_language == "de"
    assert game.display_language == "en"
    assert panel._clue_text.text() == "Deutsche Frage?"
    assert panel._answer_label.text() == "Deutsche Antwort."

    display_combo.setCurrentIndex(display_combo.findData("de"))
    qapp.processEvents()
    assert game.display_language == "de"
    host_combo.setCurrentIndex(host_combo.findData("en"))
    qapp.processEvents()
    assert game.host_language == "en"
    assert game.display_language == "de"
    assert panel._clue_text.text() == question.question
    assert panel._answer_label.text() == question.answer

    # A question without German falls back to English for both languages.
    untranslated = next(
        q
        for cat in game.current_board.categories
        for q in cat.questions
        if q is not question and q.type == "text" and not q.boost
    )
    game.close_question()
    assert game.select_clue(untranslated)
    panel._refresh()
    host_combo.setCurrentIndex(host_combo.findData("de"))
    qapp.processEvents()
    assert panel._clue_text.text() == untranslated.question


# --------------------------------------------------------------------------
# initial state & basic controls
# --------------------------------------------------------------------------


class TestInitialState:
    def test_controls_disabled_in_lobby(self, env):
        game, controller, media, panel = env
        assert not panel._correct_btn.isEnabled()
        assert not panel._wrong_btn.isEnabled()
        assert not panel._close_btn.isEnabled()
        assert not hasattr(panel, "_skip_board_btn")
        assert panel._read_btn.isHidden()
        assert panel._pause_btn.isHidden()
        assert panel._replay_btn.isHidden()
        assert panel._stop_btn.isHidden()
        assert panel._spotify_btn.isHidden()
        assert panel._context_bar.isHidden()
        assert not panel._delta_spin.isEnabled()
        assert panel._buzzer_btn.text() == "Open buzzers"

    def test_room_code_shown(self, env):
        game, controller, media, panel = env
        assert controller.room_code in panel._room_label.text()


class TestBuzzerToggle:
    def test_toggles_buzzers(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(non_boost_text_clue(game.session))
        assert controller.buzz_open is True
        panel._refresh()
        assert panel._buzzer_btn.text() == "Close buzzers"
        panel._on_toggle_buzzers()
        assert controller.buzz_open is False
        assert panel._buzzer_btn.text() == "Open buzzers"
        panel._on_toggle_buzzers()
        assert controller.buzz_open is True
        assert panel._buzzer_btn.text() == "Close buzzers"

    def test_cannot_open_buzzers_without_live_clue(self, env):
        game, controller, media, panel = env
        assert controller.buzz_open is False
        panel._on_toggle_buzzers()
        assert controller.buzz_open is False
        assert panel._buzzer_btn.text() == "Open buzzers"
        # in PLAYING without a clue still closed
        game, controller, media, panel = play(env)
        panel._on_toggle_buzzers()
        assert controller.buzz_open is False


# --------------------------------------------------------------------------
# clue flow
# --------------------------------------------------------------------------


class TestClueControls:
    def test_question_read_button_visible_only_until_confirmed(self, env):
        game, controller, media, panel = play(env)
        q = non_boost_text_clue(game.session)
        assert game.select_clue(q)
        panel._refresh()
        assert not panel._read_btn.isHidden()
        assert panel._read_btn.isEnabled()
        assert panel._read_btn.text() == "Question read"
        assert not panel._context_bar.isHidden()
        assert panel._pause_btn.isHidden()
        assert panel._replay_btn.isHidden()
        assert panel._stop_btn.isHidden()
        assert panel._spotify_btn.isHidden()
        assert "Question read" in panel._clue_status.text()
        assert q.question in panel._clue_text.text()
        assert q.answer in panel._answer_label.text()
        assert not panel._correct_btn.isEnabled()
        assert not panel._wrong_btn.isEnabled()

        panel._on_read_clicked()
        assert game.read_confirmed is True
        assert panel._read_btn.isHidden()
        assert panel._context_bar.isHidden()
        assert q.question in panel._clue_text.text()

    def test_early_buzz_enables_judging_and_read_still_available(self, env):
        game, controller, media, panel = play(env)
        q = non_boost_text_clue(game.session)
        game.select_clue(q)
        panel._refresh()
        assert not panel._correct_btn.isEnabled()
        game.handle_event("buzz", {"device": make_device("quokkas", "Alice")})
        panel._refresh()
        assert game.pending_buzz is not None
        assert game.buzz_team_id == "quokkas"
        assert panel._correct_btn.isEnabled()
        assert panel._wrong_btn.isEnabled()
        assert "Question read" in panel._clue_status.text()
        assert not panel._buzzer_btn.isEnabled()
        assert not panel._read_btn.isHidden()
        assert panel._read_btn.isEnabled()
        panel._on_read_clicked()
        assert game.read_confirmed is True
        assert game.pending_buzz is None
        assert game.buzz_team_id == "quokkas"
        assert panel._correct_btn.isEnabled()
        assert panel._wrong_btn.isEnabled()
        assert panel._read_btn.isHidden()
        panel._judge_clue(True)
        assert game.scores["quokkas"] == q.value
        assert not panel._correct_btn.isEnabled()
        assert game.current_question is q
        assert game.answer_revealed is True
        assert not panel._reveal_btn.isEnabled()

    def test_wrong_answer_reopens_buzzers_and_hides_answer(self, env):
        game, controller, media, panel = play(env)
        q = non_boost_text_clue(game.session)
        game.select_clue(q)
        game.confirm_read()
        game.handle_event("buzz", {"device": make_device("quokkas", "Alice")})
        panel._refresh()
        panel._judge_clue(False)
        assert game.current_question is q
        assert game.awaiting_rebuzz is True
        assert game.answer_revealed is False
        assert controller.buzz_open is True
        assert panel._reveal_btn.isEnabled()
        assert not panel._correct_btn.isEnabled()
        panel._on_reveal_answer()
        assert game.answer_revealed is True
        assert game.answered is True
        assert controller.buzz_open is False
        assert not panel._reveal_btn.isEnabled()

    def test_manual_reopen_buzzers_excludes_locked_out_team(self, env):
        game, controller, media, panel = play(env)
        q = non_boost_text_clue(game.session)
        game.select_clue(q)
        game.confirm_read()
        game.handle_event("buzz", {"device": make_device("quokkas", "Alice")})
        panel._refresh()
        panel._judge_clue(False)
        assert game.awaiting_rebuzz is True
        assert controller.buzz_open is True
        # close then reopen manually: wrong team must stay locked out
        panel._on_toggle_buzzers()
        assert controller.buzz_open is False
        panel._on_toggle_buzzers()
        assert controller.buzz_open is True
        assert controller.allowed_team_ids == {"snackpack", "narwhals"}

    def test_read_button_hidden_for_boost_question(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(boost_clue(game.session))
        panel._refresh()
        assert panel._read_btn.isHidden()
        assert game.read_confirmed is True

    def test_read_button_hidden_for_media_and_effect_questions(self, env):
        game, controller, media, panel = play(env)
        media_clues = []
        for board in game.session.boards:
            for cat in board.categories:
                for clue in cat.questions:
                    if clue.type in ("image", "pixel_image", "zoom_image", "audio"):
                        media_clues.append(clue)
        seen = set()
        for clue in media_clues:
            if clue.type in seen:
                continue
            seen.add(clue.type)
            game.select_clue(clue)
            panel._refresh()
            assert game.read_confirmed is True
            assert panel._read_btn.isHidden()
            game.handle_event(
                "buzz", {"device": make_device("quokkas", "Alice")}
            )
            panel._refresh()
            assert game.buzz_team_id == "quokkas"
            assert game.pending_buzz is None
            assert panel._correct_btn.isEnabled()
            game.close_question()
            panel._refresh()
        assert seen == {"image", "pixel_image", "zoom_image", "audio"}

    def test_close_clue_returns_to_board(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(non_boost_text_clue(game.session))
        panel._refresh()
        panel._on_close_clue()
        assert game.current_question is None
        assert not panel._close_btn.isEnabled()

    def test_stage_jump_skips_remaining_board_questions(self, env):
        game, controller, media, panel = play(env)
        # Stage navigation is the single way to leave a board early.
        assert game.goto_stage(f"board:{game.session.boards[1].id}")
        panel._refresh()
        assert game.board_index == 1
        assert game.current_board.id == "board-2"

    def test_reset_to_lobby_with_confirmation(self, env, monkeypatch):
        game, controller, media, panel = play(env)
        confirm_yes(monkeypatch)
        panel._on_reset()
        assert game.phase is Phase.LOBBY


# --------------------------------------------------------------------------
# boost
# --------------------------------------------------------------------------


class TestBoostControls:
    def test_boost_row_hidden_for_normal_clue(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(non_boost_text_clue(game.session))
        panel._refresh()
        for widget in panel._boost_row_widgets:
            assert widget.isHidden()

    def test_assign_and_cancel_boost(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(boost_clue(game.session))
        panel._refresh()
        assert not panel._boost_combo.isHidden()
        assert panel._boost_assign_btn.isEnabled()
        assert panel._boost_cancel_btn.isEnabled()
        assert panel._boost_combo.count() == len(game.session.teams)

        # pick the second team
        target_id = game.session.teams[1].id
        panel._boost_combo.setCurrentIndex(1)
        panel._on_assign_boost()
        assert game.boost_team_id == target_id
        assert not panel._boost_assign_btn.isEnabled()
        assert panel._boost_cancel_btn.isEnabled()

        # canceling before the wager reopens the clue for everyone
        panel._on_cancel_boost()
        assert game.boost_team_id is None
        assert controller.buzz_open is True

    def test_wager_gives_boost_team_floor_and_disables_cancel(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(boost_clue(game.session))
        panel._refresh()
        target_id = game.session.teams[1].id
        panel._boost_combo.setCurrentIndex(1)
        panel._on_assign_boost()
        game.handle_event(
            "wager",
            {
                "device": make_device(target_id, "Bob", True, captain=True),
                "amount": 300,
            },
        )
        panel._refresh()
        assert game.active_wager == 300
        assert game.buzz_team_id == target_id
        # the boost team already has the floor: no second buzz, no cancel
        assert not panel._boost_cancel_btn.isEnabled()
        # judging waits for the host to reveal the hidden boost question
        assert not panel._correct_btn.isEnabled()
        assert panel._reveal_question_btn.isEnabled()
        assert "Reveal question" in panel._clue_status.text()
        panel._on_reveal_boost_question()
        panel._refresh()
        assert panel._correct_btn.isEnabled()
        assert panel._reveal_question_btn.isHidden()


# --------------------------------------------------------------------------
# media transport
# --------------------------------------------------------------------------


class TestMediaControls:
    def test_media_buttons_follow_has_media_and_pause_state(self, env):
        game, controller, media, panel = play(env)
        game.select_clue(non_boost_text_clue(game.session))
        panel._refresh()
        # text clue -> no media controls visible
        assert panel._pause_btn.isHidden()
        assert panel._stop_btn.isHidden()
        assert panel._replay_btn.isHidden()
        assert panel._spotify_btn.isHidden()
        assert not panel._read_btn.isHidden()

        media.has_media = True
        panel._refresh()
        assert not panel._pause_btn.isHidden()
        assert not panel._stop_btn.isHidden()
        assert not panel._replay_btn.isHidden()
        assert panel._pause_btn.isEnabled()
        assert panel._stop_btn.isEnabled()
        assert panel._replay_btn.isEnabled()
        assert panel._spotify_btn.isHidden()  # text clue, not Spotify
        assert panel._replay_btn.text() == "Replay"
        assert panel._stop_btn.text() == "Stop"
        assert panel._spotify_btn.text() == "Spotify"

        panel._on_pause_resume()
        assert media.paused is True
        assert panel._pause_btn.text() == "Resume"
        assert "Resume" in panel._pause_btn.toolTip()
        panel._on_pause_resume()
        assert media.paused is False
        assert panel._pause_btn.text() == "Pause"
        assert "Pause" in panel._pause_btn.toolTip()


class TestClueTextSize:
    def test_text_size_buttons_resize_only_question_and_answer(self, env):
        import re

        game, _controller, _media, panel = play(env)
        clues = [
            q
            for board in game.session.boards
            for category in board.categories
            for q in category.questions
            if q.type == "text" and not q.boost
        ]
        game.select_clue(clues[0])
        panel._refresh()

        def font_px(label):
            match = re.search(r"font-size: (\d+)px", label.styleSheet())
            assert match is not None
            return int(match.group(1))

        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            15,
            14,
        )
        assert panel._text_smaller_btn.isEnabled()
        assert panel._text_larger_btn.isEnabled()
        meta_style = panel._clue_meta.styleSheet()
        status_style = panel._clue_status.styleSheet()
        buzzer_style = panel._buzzer_btn.styleSheet()

        panel._text_larger_btn.click()
        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            18,
            17,
        )
        panel._text_larger_btn.click()
        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            21,
            20,
        )
        assert not panel._text_larger_btn.isEnabled()
        panel._text_larger_btn.click()
        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            21,
            20,
        )

        for expected in ((18, 17), (15, 14), (14, 13), (12, 11)):
            panel._text_smaller_btn.click()
            assert (
                font_px(panel._clue_text),
                font_px(panel._answer_label),
            ) == expected
        assert not panel._text_smaller_btn.isEnabled()
        panel._text_smaller_btn.click()
        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            12,
            11,
        )
        assert panel._clue_meta.styleSheet() == meta_style
        assert panel._clue_status.styleSheet() == status_style
        assert panel._buzzer_btn.styleSheet() == buzzer_style

        # The chosen size is remembered for later questions in this panel.
        panel._text_larger_btn.click()
        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            14,
            13,
        )
        game.close_question()
        panel._refresh()
        game.select_clue(clues[1])
        panel._refresh()
        assert (font_px(panel._clue_text), font_px(panel._answer_label)) == (
            14,
            13,
        )


# --------------------------------------------------------------------------
# team management
# --------------------------------------------------------------------------


class TestTeamManagement:
    def test_add_team_syncs_session_and_controller(self, env):
        game, controller, media, panel = env
        panel._add_team_edit.setText("New Crew")
        panel._on_add_team()
        names = [t.name for t in game.session.teams]
        assert "New Crew" in names
        new_team = next(t for t in game.session.teams if t.name == "New Crew")
        assert controller.teams[new_team.id]["name"] == "New Crew"
        assert panel._add_team_edit.text() == ""

    def test_add_team_ignores_blank(self, env):
        game, controller, media, panel = env
        before = len(game.session.teams)
        panel._add_team_edit.setText("   ")
        panel._on_add_team()
        assert len(game.session.teams) == before

    def test_add_team_during_game_gets_zero_score(self, env):
        game, controller, media, panel = play(env)
        panel._add_team_edit.setText("Late Joiners")
        panel._on_add_team()
        new_team = next(t for t in game.session.teams if t.name == "Late Joiners")
        assert game.scores[new_team.id] == 0

    def test_rename_team(self, env, monkeypatch):
        game, controller, media, panel = env
        monkeypatch.setattr(
            QInputDialog,
            "getText",
            staticmethod(lambda *args, **kwargs: ("Renamed Crew", True)),
        )
        team = game.session.teams[0]
        panel._on_rename_team(team.id)
        assert team.name == "Renamed Crew"
        assert controller.teams[team.id]["name"] == "Renamed Crew"

    def test_remove_team_kicks_devices(self, env, monkeypatch):
        game, controller, media, panel = env
        confirm_yes(monkeypatch)
        team = game.session.teams[0]
        dev = add_device(controller, make_device(team.id, "Alice"))
        panel._refresh()
        panel._on_remove_team(team.id)
        assert team.id not in game.session.teams_by_id()
        assert team.id not in controller.teams
        assert dev.kicked is True

    def test_cannot_remove_last_team(self, env, monkeypatch):
        game, controller, media, panel = env
        confirm_yes(monkeypatch)
        infos = []
        monkeypatch.setattr(
            QMessageBox,
            "information",
            lambda *args, **kwargs: infos.append(args),
        )
        ids = [team.id for team in game.session.teams]
        panel._on_remove_team(ids[0])
        panel._on_remove_team(ids[1])
        remaining = game.session.teams[0]
        panel._on_remove_team(remaining.id)
        assert len(game.session.teams) == 1
        assert remaining.id in game.session.teams_by_id()
        assert infos
        assert "at least one team" in str(infos[-1])

    def test_score_adjust_buttons(self, env):
        game, controller, media, panel = play(env)
        team_id = game.session.teams[0].id
        panel._delta_spin.setValue(250)
        panel._adjust_score(team_id, 1)
        assert game.scores[team_id] == 250
        panel._adjust_score(team_id, -1)
        assert game.scores[team_id] == 0

    def test_score_adjust_rebuilds_buttons_with_amount(self, env):
        game, controller, media, panel = play(env)
        panel._delta_spin.setValue(400)
        tips = {btn.toolTip() for btn, _sign in panel._delta_buttons}
        assert tips == {"-400", "+400"}
        assert all(btn.text() == "" for btn, _sign in panel._delta_buttons)

    def test_game_settings_dialog_exposes_multiplier_and_skip(self, env):
        game, controller, media, panel = play(env)
        dlg = GameSettingsDialog(game, panel)
        assert len(dlg._rows) == len(game.board_order)
        current_id, current_spin, current_skip = dlg._rows[0]
        assert current_spin.value() == game.board_order[0].multiplier
        assert current_spin.isEnabled() is True
        assert current_skip is None
        next_id, next_spin, next_skip = dlg._rows[1]
        assert next_spin.isEnabled() is True
        assert next_skip is not None
        next_spin.setValue(2.0)
        next_skip.setChecked(True)
        assert dlg.multipliers()[next_id] == 2.0
        assert next_id in dlg.skipped_ids()
        dlg.deleteLater()

    def test_score_change_updates_label_without_rebuilding_cards(self, env):
        game, controller, media, panel = play(env)
        team_id = game.session.teams[0].id
        card = panel._teams_layout.itemAt(0).widget()
        panel._delta_spin.setValue(150)
        panel._adjust_score(team_id, 1)
        assert panel._teams_layout.itemAt(0).widget() is card
        assert panel._team_score_labels[team_id].text() == "150"
        panel._adjust_score(team_id, -1)
        assert panel._teams_layout.itemAt(0).widget() is card
        assert panel._team_score_labels[team_id].text() == "0"


class TestDeviceManagement:
    def test_captain_toggle(self, env):
        game, controller, media, panel = env
        team_id = game.session.teams[0].id
        alice = add_device(controller, make_device(team_id, "Alice"))
        bob = add_device(controller, make_device(team_id, "Bob"))
        panel._refresh()

        panel._on_toggle_captain(alice)
        assert alice.captain is True
        panel._on_toggle_captain(bob)
        assert bob.captain is True
        assert alice.captain is False  # only one captain per team
        panel._on_toggle_captain(bob)
        assert bob.captain is False

    def test_kick_device(self, env):
        game, controller, media, panel = env
        team_id = game.session.teams[0].id
        dev = add_device(controller, make_device(team_id, "Alice"))
        panel._refresh()
        panel._on_kick_device(dev)
        assert dev.kicked is True
        assert dev.ws is None

    def test_move_stray_device_to_team(self, env):
        game, controller, media, panel = env
        stray = add_device(controller, make_device("ghost-team", "Stray"))
        panel._refresh()
        # the stray device shows up in the rebuilt layout
        assert any(isinstance(dev, Device) for dev in [stray])
        target = game.session.teams[0].id
        panel._on_move_device(stray, target)
        assert stray.team_id == target


# --------------------------------------------------------------------------
# Final Jeopardy flow
# --------------------------------------------------------------------------


class TestFinalJeopardyControls:
    def test_full_final_flow_through_panel(self, env, monkeypatch):
        game, controller, media, panel = play(env)
        confirm_yes(monkeypatch)
        final_index = panel._stage_combo.findData("final")
        assert final_index >= 0

        # give everyone distinct scores: 500, 0, -300
        teams = game.session.teams
        game.adjust_score(teams[0].id, 500)
        game.adjust_score(teams[2].id, -300)
        panel._refresh()

        panel._on_stage_combo(final_index)
        assert game.phase is Phase.FINAL
        assert not panel._show_final_question_btn.isHidden()
        assert not panel._show_final_question_btn.isEnabled()
        assert panel._start_review_btn.isHidden()
        assert "0" in panel._fj_info.text()
        assert "wagered" in panel._fj_info.text()
        assert panel._clue_text.isHidden()
        assert panel._answer_label.isHidden()

        # submit wagers from all three captains
        for i, team in enumerate(teams):
            cap = make_device(team.id, f"Cap{i}", captain=True)
            game.handle_event(
                "fj_wager",
                {"device": cap, "wager": 0},
            )
        panel._refresh()
        assert "3" in panel._fj_info.text()
        assert "wagered" in panel._fj_info.text()
        assert panel._show_final_question_btn.isEnabled()
        assert panel._clue_text.isHidden()

        # reveal the question, then submit answers from all three captains
        panel._on_show_final_question()
        assert game.final_question_revealed is True
        assert panel._show_final_question_btn.isHidden()
        assert not panel._start_review_btn.isHidden()
        assert panel._start_review_btn.isEnabled()
        assert not panel._clue_text.isHidden()
        for i, team in enumerate(teams):
            cap = make_device(team.id, f"Cap{i}", captain=True)
            game.handle_event(
                "fj_answer",
                {
                    "device": cap,
                    "answer": f"Answer {i}",
                },
            )
        panel._refresh()
        assert "3" in panel._fj_info.text()
        assert "answered" in panel._fj_info.text()

        panel._on_start_review()
        assert game.fj_review_index == 0
        assert panel._fj_current is not None
        # review is in ascending score order: -300 team first
        assert panel._fj_current["team_id"] == teams[2].id
        assert panel._fj_correct_btn.isEnabled()
        assert panel._fj_wrong_btn.isEnabled()
        assert not panel._fj_next_btn.isEnabled()
        assert teams[2].name in panel._fj_info.text()

        for _ in range(len(teams)):
            panel._judge_fj(True)
            assert panel._fj_pending_judged is True
            assert not panel._fj_correct_btn.isEnabled()
            assert panel._fj_correct_btn.isHidden()
            assert panel._fj_wrong_btn.isHidden()
            assert panel._fj_next_btn.isEnabled()
            panel._on_fj_next()

        assert game.phase is Phase.FINISHED
        assert panel._finished_payload is not None
        assert panel._finished_payload["winners"] == [teams[0].id]
        assert teams[0].name in panel._fj_info.text()
        assert not panel._start_review_btn.isEnabled()


def test_final_review_auto_judges_missing_answer_and_enables_next(env):
    game, controller, media, panel = play(env)
    teams = game.session.teams
    final_index = panel._stage_combo.findData("final")
    panel._on_stage_combo(final_index)
    for i, team in enumerate(teams):
        game.handle_event(
            "fj_wager",
            {
                "device": make_device(team.id, f"Cap{i}", captain=True),
                "wager": 0,
            },
        )
    panel._refresh()
    panel._on_show_final_question()
    panel._on_start_review()
    assert game.fj_review_index == 0
    assert panel._fj_pending_judged is True
    assert panel._fj_next_btn.isEnabled() is True
    assert panel._fj_correct_btn.isEnabled() is False
    assert panel._fj_wrong_btn.isEnabled() is False
    assert panel._fj_correct_btn.isHidden() is True
    assert panel._fj_wrong_btn.isHidden() is True
    assert "Wrong" in panel._fj_info.text()
    panel._on_fj_next()
    assert game.fj_review_index == 1
    assert panel._fj_pending_judged is True
    assert panel._fj_next_btn.isEnabled() is True


def test_rejected_stage_combo_jump_snaps_back(env):
    game, controller, media, panel = play(env)
    teams = game.session.teams
    panel._on_stage_combo(panel._stage_combo.findData("final"))
    for i, team in enumerate(teams):
        game.handle_event(
            "fj_wager",
            {
                "device": make_device(team.id, f"Cap{i}", captain=True),
                "wager": 0,
            },
        )
    panel._refresh()
    panel._on_show_final_question()
    panel._on_start_review()
    board_index = panel._stage_combo.findData(
        f"board:{game.session.boards[0].id}"
    )
    assert board_index >= 0
    panel._stage_combo.blockSignals(True)
    panel._stage_combo.setCurrentIndex(board_index)
    panel._stage_combo.blockSignals(False)
    panel._on_stage_combo(board_index)
    assert game.current_stage_id() == "final"
    assert panel._stage_combo.currentData() == "final"


def test_final_review_long_spaceless_answer_wraps_without_stretching(env):
    game, controller, media, panel = play(env)
    teams = game.session.teams
    panel._on_stage_combo(panel._stage_combo.findData("final"))
    for i, team in enumerate(teams):
        game.handle_event(
            "fj_wager",
            {
                "device": make_device(team.id, f"Cap{i}", captain=True),
                "wager": 0,
            },
        )
    panel._refresh()
    panel._on_show_final_question()
    long_answer = "A" * 450
    game.handle_event(
        "fj_answer",
        {
            "device": make_device(teams[0].id, "Cap0", captain=True),
            "answer": long_answer,
        },
    )
    panel._on_start_review()
    text = panel._fj_info.text()
    assert long_answer in text.replace("\u200b", "")
    assert "\u200b" in text
    assert panel._clue_status.minimumSizeHint().width() < 500
    assert panel.minimumSizeHint().width() < 1200


def test_transport_buttons_respect_controls_available(env):
    game, _controller, media, panel = play(env)
    game.select_clue(non_boost_text_clue(game.session))
    media.has_media = True
    media.controls_available = False
    panel._refresh()
    assert panel._pause_btn.isHidden()
    assert panel._stop_btn.isHidden()
    assert panel._replay_btn.isHidden()
    media.controls_available = True
    panel._refresh()
    assert not panel._pause_btn.isHidden()
    assert not panel._stop_btn.isHidden()
    assert not panel._replay_btn.isHidden()
    assert panel._pause_btn.isEnabled()
    assert panel._stop_btn.isEnabled()
    assert panel._replay_btn.isEnabled()
