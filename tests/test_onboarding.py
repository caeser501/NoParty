"""Tests for the onboarding flow, stage navigation, lobby roster and sounds."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from jparty import audio as audio_mod
from jparty.board_widget import BoardWidget
from jparty.controller import BuzzerController, Device
from jparty.final_display import FinalDisplay
from jparty.game import Game, ONBOARDING_PAGES, Phase
from jparty.main_display import DisplayWindow, HostWindow
from jparty.media import QuestionMediaWidget
from jparty.moderator import ModeratorPanel
from jparty.onboarding import (
    BuzzerTestGrid,
    OnboardingBasicsPage,
    OnboardingBuzzerPage,
    OnboardingReadyPage,
    OnboardingStartPage,
    TeamRosterWidget,
    TemplateBoardGraphic,
)
from jparty.question_widget import FlipCard
from jparty.session import load_session
from jparty.transitions import AnimatedStackedWidget, PopEffect, TransitionSpec
from jparty.welcome_widget import WelcomeScreen

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"


def _device(team_id: str, name: str = "Alice") -> Device:
    dev = Device(f"id-{name}", name, f"{name:0<32}"[:32], team_id)
    dev.ws = object()
    return dev


@pytest.fixture
def setup(qapp, monkeypatch):
    sounds = []
    monkeypatch.setattr(
        "jparty.game.play_wave", lambda name, force=False: sounds.append((name, force))
    )
    session = load_session(SAMPLE_SESSION)
    controller = BuzzerController(port=0)
    media = QuestionMediaWidget()
    game = Game(session, controller, media)
    controller.event.connect(game.handle_event)
    yield game, controller, media, sounds, session
    game.reset()
    media.deleteLater()


class TestStageFlow:
    def test_onboarding_then_boards_then_final_navigation(self, setup):
        game, controller, media, _sounds, session = setup
        assert game.start_onboarding(list(session.boards))
        assert game.phase is Phase.ONBOARDING
        assert game.onboarding_index == 0
        stages = game.flow_stages()
        ids = [sid for sid, _label in stages]
        assert ids[:4] == [f"onboarding:{i}" for i in range(4)]
        assert ids[4:7] == [f"board:{b.id}" for b in session.boards]
        assert ids[-1] == "final"

        # Next/previous and dropdown jumps across onboarding pages.
        assert game.navigate_stage(1)
        assert game.onboarding_index == 1
        assert game.navigate_stage(1)
        assert game.onboarding_index == 2
        assert game.goto_stage("onboarding:0")
        assert game.onboarding_index == 0
        assert game.navigate_stage(1) and game.onboarding_index == 1
        assert game.navigate_stage(-1) and game.onboarding_index == 0
        assert game.navigate_stage(-1) is False  # already at start

        # Jump straight to a board; onboarding ends on that board.
        assert game.goto_stage(f"board:{session.boards[1].id}")
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[1]
        assert [sid for sid, _ in game.flow_stages()] == [
            *(f"board:{b.id}" for b in session.boards),
            "final",
        ]
        assert not game.goto_stage("onboarding:2")
        assert game.phase is Phase.PLAYING
        assert game.navigate_stage(-1)
        assert game.current_board is session.boards[0]
        assert game.navigate_stage(1)
        assert game.current_board is session.boards[1]
        assert game.goto_stage("final")
        assert game.phase is Phase.FINAL
        assert game.navigate_stage(1) is False  # final is the last stage
        # Previous from Final returns to the board we came from, not blindly
        # the last board in the session.
        assert game.navigate_stage(-1)
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[1]
        assert game.goto_stage("final")
        # Leaving Final is allowed only before review starts.
        assert game.goto_stage(f"board:{session.boards[0].id}")
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[0]

    def test_ready_page_next_starts_first_board(self, setup):
        game, controller, media, _sounds, session = setup
        game.start_onboarding(list(session.boards))
        assert game.goto_onboarding(3)
        assert game.onboarding_index == 3
        assert game.navigate_stage(1)
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[0]
        assert game.current_stage_id() == f"board:{session.boards[0].id}"

    def test_board_one_steps_back_to_onboarding_before_first_question(self, setup, qapp):
        game, controller, media, sounds, session = setup
        display = DisplayWindow(game)
        panel = ModeratorPanel(game, controller)
        display.show()
        game.start_onboarding(list(session.boards))
        assert game.goto_onboarding(3)
        assert game.navigate_stage(1)
        qapp.processEvents()
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[0]
        assert display.current_page == "board"
        # Until the first question opens, Board 1 can step back into onboarding.
        panel._refresh()
        assert panel._prev_btn.isEnabled()
        assert panel._stage_combo.findData("onboarding:0") >= 0
        assert game.navigate_stage(-1)
        qapp.processEvents()
        assert game.phase is Phase.ONBOARDING
        assert game.onboarding_index == 3  # Previous lands on Ready
        assert display.current_page == "onboarding"
        assert display.stack.currentWidget() is display.onboarding_pages[3]
        assert game.navigate_stage(1)
        qapp.processEvents()
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[0]
        assert display.current_page == "board"
        # Jumping straight to Buzzer test reopens test buzzers; returning to
        # the board closes them again without losing board progress.
        assert game.goto_stage("onboarding:2")
        assert controller.buzz_open is True and controller._buzz_test_mode is True
        assert game.navigate_stage(1)
        assert controller.buzz_open is False and controller._buzz_test_mode is False
        assert game.navigate_stage(1)
        assert game.phase is Phase.PLAYING and game.current_board is session.boards[0]

        # Opening the first question closes the onboarding door for good.
        q = next(
            q
            for c in session.boards[0].categories
            for q in c.questions
            if q.type == "text" and not q.boost
        )
        assert game.select_clue(q)
        panel._refresh()
        assert panel._stage_combo.findData("onboarding:0") < 0
        assert not game.goto_stage("onboarding:2")
        game.close_question()
        assert [sid for sid, _ in game.flow_stages()] == [
            *(f"board:{b.id}" for b in session.boards),
            "final",
        ]
        panel._refresh()
        assert not panel._prev_btn.isEnabled()
        assert not game.navigate_stage(-1)
        panel.deleteLater()
        display.close()
        display.deleteLater()

    def test_midgame_test_buzzers_toggle_and_restore_board(self, setup, qapp):
        game, controller, media, sounds, session = setup
        display = DisplayWindow(game)
        panel = ModeratorPanel(game, controller)
        display.show()
        game.start_game(list(session.boards))
        assert game.goto_stage(f"board:{session.boards[1].id}")
        qapp.processEvents()
        assert display.current_page == "board"
        assert display.board_widget._board is session.boards[1]

        text_q = next(
            q
            for c in session.boards[1].categories
            for q in c.questions
            if q.type == "text" and not q.boost
        )
        game.select_clue(text_q)
        panel._refresh()
        assert not panel._test_buzzers_btn.isEnabled()
        assert not game.start_buzzer_test()
        assert game.phase is Phase.PLAYING
        game.close_question()
        panel._refresh()
        assert panel._test_buzzers_btn.isEnabled()

        # Starting a test while the join QR is shown clears the QR so the
        # player display actually shows the buzzer test page.
        game.toggle_join_screen(True)
        qapp.processEvents()
        assert game.join_screen_requested is True
        panel._on_toggle_test_buzzers()
        qapp.processEvents()
        assert game.phase is Phase.PLAYING
        assert game.buzzer_test_active is True
        assert game.join_screen_requested is False
        assert controller.buzz_open is True and controller._buzz_test_mode is True
        assert panel._test_buzzers_btn.text() == "Stop test"
        assert panel._test_buzzers_btn.property("active") is True
        assert panel._buzzer_btn.text() == "Open buzzers"
        assert not panel._next_btn.isEnabled()
        assert not panel._settings_btn.isEnabled()
        assert panel._clue_group.isHidden()
        assert display.current_page == "onboarding"
        assert display.stack.currentWidget() is display.onboarding_pages[2]
        assert display.onboarding_pages[2].progress.isHidden() is False
        assert display.onboarding_pages[2].progress.blank is True
        # While testing, host tile clicks / stage jumps cannot consume a clue
        # or leave the test page.
        assert not game.select_clue(text_q)
        assert not game.goto_stage(f"board:{session.boards[2].id}")
        assert not game.navigate_stage(1)
        assert not game.continue_after_board()
        before_multiplier = session.boards[1].multiplier
        assert not game.configure_boards(
            {session.boards[1].id: before_multiplier + 1.0}, set()
        )
        assert session.boards[1].multiplier == before_multiplier
        panel._on_toggle_buzzers()
        assert controller.buzz_open is True
        assert controller._buzz_test_mode is True
        assert game.buzzer_test_active is True
        bob = _device(session.teams[1].id, "Bob")
        controller.devices[bob.token] = bob
        game.devices_changed.emit()
        controller._on_buzz(bob.ws, {"type": "buzz"})
        controller.poll_events()
        qapp.processEvents()
        assert ("buzzer.wav", True) in sounds

        panel._on_toggle_test_buzzers()
        qapp.processEvents()
        assert game.buzzer_test_active is False
        assert game.phase is Phase.PLAYING
        assert game.current_board is session.boards[1]
        assert controller.buzz_open is False
        assert controller._buzz_test_mode is False
        assert panel._clue_group.isHidden() is False
        assert panel._test_buzzers_btn.property("active") is False
        assert display.current_page == "board"
        assert display.board_widget._board is session.boards[1]
        panel.deleteLater()
        display.close()
        display.deleteLater()

    def test_buzzer_test_hides_host_advance_banner(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        win = HostWindow(game, controller)
        win.show()
        game.start_game(list(session.boards))
        game.board_pending_advance = True
        game.board_pending_changed.emit()
        qapp.processEvents()
        assert not win.advance_bar.isHidden()
        assert game.start_buzzer_test()
        qapp.processEvents()
        assert win.advance_bar.isHidden()
        assert not game.continue_after_board()
        assert game.buzzer_test_active is True
        assert game.stop_buzzer_test()
        qapp.processEvents()
        assert not win.advance_bar.isHidden()
        win.close()
        win.deleteLater()

    def test_moderator_flow_controls_unified_and_final_not_separate_box(self, setup):
        game, controller, media, _sounds, session = setup
        panel = ModeratorPanel(game, controller)
        assert not hasattr(panel, "_start_final_btn")
        assert panel._fj_info is panel._clue_status
        assert panel._fj_correct_btn is panel._correct_btn
        assert panel._fj_wrong_btn is panel._wrong_btn
        assert game.start_onboarding(list(session.boards))
        panel._refresh()
        labels = [panel._stage_combo.itemText(i) for i in range(panel._stage_combo.count())]
        assert labels[:4] == [
            "1. Start page",
            "2. How to play",
            "3. Buzzer test",
            "4. Ready",
        ]
        assert labels[-1].endswith("Final Question")
        assert panel.flow_bar.parent() is panel  # standalone panel fallback
        assert not panel._prev_btn.isEnabled()
        assert panel._next_btn.isEnabled()
        assert panel._next_btn.layoutDirection() == Qt.LayoutDirection.RightToLeft

        panel._on_stage_step(1)
        assert game.onboarding_index == 1
        panel._on_stage_combo(panel._stage_combo.findData("final"))
        assert game.phase is Phase.FINAL
        panel._refresh()
        # Final Question controls live in the Current question box; the
        # category is shown first and the question stays hidden until wagers
        # are in and the host reveals it.
        assert panel._show_final_question_btn.parent() is not None
        assert not panel._show_final_question_btn.isHidden()
        assert not panel._show_final_question_btn.isEnabled()
        assert panel._start_review_btn.isHidden()
        assert panel._clue_meta.text().startswith("Final Question")
        assert panel._clue_text.text() == ""
        assert panel._clue_text.isHidden()
        assert panel._answer_label.isHidden()
        for i, team in enumerate(session.teams):
            cap = _device(team.id, f"Cap{i}")
            cap.captain = True
            game.handle_event(
                "fj_wager",
                {
                    "device": cap,
                    "wager": 0,
                },
            )
        panel._refresh()
        assert panel._show_final_question_btn.isEnabled()
        panel._on_show_final_question()
        assert session.final_jeopardy.question in panel._clue_text.text()
        assert panel._show_final_question_btn.isHidden()
        assert not panel._start_review_btn.isHidden()
        assert panel._start_review_btn.isEnabled()
        panel._on_stage_combo(panel._stage_combo.findData("final"))
        assert panel._start_review_btn.isEnabled()
        panel._on_start_review()
        panel._refresh()
        assert not panel._prev_btn.isEnabled()
        assert not panel._next_btn.isEnabled()
        assert not panel._stage_combo.isEnabled()
        snapshot = (
            dict(game.scores),
            game.fj_review_index,
            list(game.fj_order),
        )
        assert not game.navigate_stage(-1)
        assert not game.goto_stage(f"board:{session.boards[0].id}")
        assert (
            dict(game.scores),
            game.fj_review_index,
            list(game.fj_order),
        ) == snapshot
        panel.deleteLater()

    def test_display_shows_each_onboarding_page(self, setup):
        game, controller, media, _sounds, session = setup
        win = DisplayWindow(game)
        win.show()
        game.start_onboarding(list(session.boards))
        assert win.current_page == "onboarding"
        assert isinstance(win.onboarding_pages[0], OnboardingStartPage)
        assert isinstance(win.onboarding_pages[1], OnboardingBasicsPage)
        assert isinstance(win.onboarding_pages[2], OnboardingBuzzerPage)
        assert isinstance(win.onboarding_pages[3], OnboardingReadyPage)
        for i in range(4):
            if i:
                game.goto_onboarding(i)
            assert win.stack.currentWidget() is win.onboarding_pages[i]
        assert isinstance(win.onboarding_pages[1].graphic, TemplateBoardGraphic)
        # The page only carries its heading + imagery (no explanatory copy).
        texts = [
            w.text().strip()
            for w in win.onboarding_pages[1].findChildren(
                type(win.welcome.session_label)
            )
            if w.text().strip()
        ]
        assert texts == ["How to play"]
        win.close()
        win.deleteLater()


class TestBuzzerTestPage:
    def test_repeated_test_buzzes_accepted_sound_and_light_up(self, setup, qapp):
        game, controller, media, sounds, session = setup
        page = OnboardingBuzzerPage(game)
        assert isinstance(page.roster, BuzzerTestGrid)
        page.show()
        qapp.processEvents()
        alice = _device(session.teams[0].id, "Alice")
        bob = _device(session.teams[1].id, "Bob")
        controller.devices[alice.token] = alice
        controller.devices[bob.token] = bob
        game.devices_changed.emit()
        game.start_onboarding(list(session.boards))
        game.goto_onboarding(2)
        assert controller.buzz_open is True
        assert controller._buzz_test_mode is True

        for dev in (alice, alice, bob):
            controller._on_buzz(dev.ws, {"type": "buzz"})
        QTest.qWait(30)
        controller.poll_events()
        assert controller._buzz_winner is None
        # Every accepted test buzz plays the buzzer again, bypassing debounce.
        buzzer = [entry for entry in sounds if entry[0] == "buzzer.wav"]
        assert len(buzzer) == 3
        assert all(force for _name, force in buzzer)
        assert game.buzzer_test_counts == {
            session.teams[0].id: 2,
            session.teams[1].id: 1,
        }
        assert page.roster._user_labels[(alice.team_id, alice.id)].property("lit") is True
        assert page.roster._user_labels[(bob.team_id, bob.id)].property("lit") is True

        # Leaving the buzzer page closes test mode and stops accepting buzzes.
        game.goto_onboarding(3)
        assert controller.buzz_open is False
        assert controller._buzz_test_mode is False
        controller._on_buzz(alice.ws, {"type": "buzz"})
        controller.poll_events()
        assert len([s for s in sounds if s[0] == "buzzer.wav"]) == 3
        # Re-entering the buzzer page reopens test mode.
        game.goto_onboarding(2)
        assert controller.buzz_open is True
        assert controller._buzz_test_mode is True
        # Reset from the test page cleanly returns to the lobby.
        game.reset()
        assert game.phase is Phase.LOBBY
        assert game.onboarding_index == 0
        assert controller._buzz_test_mode is False
        page.deleteLater()

    def test_progress_slot_stays_stable_for_midgame_buzzer_test(
        self, setup, qapp
    ):
        game, controller, media, _sounds, session = setup
        page = OnboardingBuzzerPage(game)
        page.resize(1600, 900)
        page.show()
        game.start_onboarding(list(session.boards))
        game.goto_onboarding(2)
        page.refresh()
        qapp.processEvents()
        assert page.progress.isHidden() is False
        assert page.progress.blank is False
        before = (
            page.title_label.geometry(),
            page.subtitle_label.geometry(),
            page.roster.geometry(),
            page.last_buzz_label.geometry(),
            page.progress.geometry(),
        )
        game.start_game(list(session.boards))
        assert game.start_buzzer_test()
        page.refresh()
        qapp.processEvents()
        assert page.progress.isHidden() is False
        assert page.progress.blank is True
        assert (
            page.title_label.geometry(),
            page.subtitle_label.geometry(),
            page.roster.geometry(),
            page.last_buzz_label.geometry(),
            page.progress.geometry(),
        ) == before
        game.stop_buzzer_test()
        page.deleteLater()

    def test_buzzer_test_counts_show_on_host_team_cards_only_during_onboarding(
        self, setup, qapp
    ):
        game, controller, media, _sounds, session = setup
        win = HostWindow(game, controller)
        win.show()
        game.start_onboarding(list(session.boards))
        game.goto_onboarding(2)
        panel = win.moderator
        team_a, team_b = session.teams[:2]
        alice = _device(team_a.id, "Alice")
        bob = _device(team_b.id, "Bob")
        controller.devices[alice.token] = alice
        controller.devices[bob.token] = bob
        game.devices_changed.emit()
        panel._refresh()
        qapp.processEvents()
        labels = panel._team_score_labels
        assert labels[team_a.id].text() == "0 buzzes"
        assert "Buzzer test buzzes" in labels[team_a.id].toolTip()

        for dev in (alice, alice, bob):
            controller._on_buzz(dev.ws, {"type": "buzz"})
            controller.poll_events()
            qapp.processEvents()
        assert game.buzzer_test_counts == {team_a.id: 2, team_b.id: 1}
        assert labels[team_a.id].text() == "2 buzzes"
        assert labels[team_b.id].text() == "1 buzz"
        assert "2" in labels[team_a.id].toolTip()

        # Once onboarding ends the same badges show scores again.
        game.goto_onboarding(3)
        assert game.finish_onboarding()
        panel._refresh()
        qapp.processEvents()
        assert game.phase is Phase.PLAYING
        labels = panel._team_score_labels
        assert labels[team_a.id].text() == "0"
        assert labels[team_a.id].toolTip() == "Score"

        # Mid-game test buzzers do not change the onboarding counts.
        assert game.start_buzzer_test()
        controller._on_buzz(bob.ws, {"type": "buzz"})
        controller.poll_events()
        qapp.processEvents()
        assert game.buzzer_test_counts == {team_a.id: 2, team_b.id: 1}
        assert game.stop_buzzer_test()

        # A fresh onboarding run starts the counts at zero.
        game.reset()
        assert game.buzzer_test_counts == {}
        assert game.start_onboarding(list(session.boards))
        game.goto_onboarding(2)
        panel._refresh()
        qapp.processEvents()
        labels = panel._team_score_labels
        assert labels[team_a.id].text() == "0 buzzes"
        assert labels[team_b.id].text() == "0 buzzes"
        win.close()
        win.deleteLater()

    def test_normal_buzz_plays_buzzer_sound(self, setup):
        game, controller, media, sounds, session = setup
        game.start_game([session.boards[0]])
        q = next(
            q
            for c in session.boards[0].categories
            for q in c.questions
            if q.type == "text" and not q.boost
        )
        game.select_clue(q)
        game.confirm_read()
        dev = _device(session.teams[0].id, "Alice")
        game.handle_event("buzz", {"device": dev})
        assert ("buzzer.wav", False) in sounds

    def test_hidden_rosters_defer_refresh_until_shown(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        welcome = WelcomeScreen(game)  # starts hidden
        alice = _device(session.teams[0].id, "Alice")
        controller.devices[alice.token] = alice
        game.devices_changed.emit()
        assert welcome.roster._dirty is True
        assert (alice.team_id, alice.id) not in welcome.roster._user_labels
        welcome.show()
        qapp.processEvents()
        assert welcome.roster._dirty is False
        assert welcome.roster._user_labels[(alice.team_id, alice.id)].text() == "Alice"
        welcome.close()
        welcome.deleteLater()

    def test_roster_placeholder_hides_immediately_when_players_join(
        self, setup, qapp
    ):
        game, controller, media, _sounds, session = setup
        roster = TeamRosterWidget(game)
        roster.resize(1200, 160)
        roster.show()
        qapp.processEvents()
        team = session.teams[0]
        placeholder = roster._empty_labels[team.id]
        assert not placeholder.isHidden()
        alice = _device(team.id, "Alice")
        controller.devices[alice.token] = alice
        game.devices_changed.emit()
        assert placeholder.isHidden()
        roster.close()
        roster.deleteLater()

    def test_roster_wraps_and_grows_for_many_players(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        names = ["Alice", "Ava", "Alex", "Amy", "Aaron", "Anna"]
        for i, name in enumerate(names):
            dev = _device(session.teams[0].id, name)
            controller.devices[dev.token] = dev
        roster = TeamRosterWidget(game)
        roster.resize(1200, 100)
        roster.show()
        game.devices_changed.emit()
        qapp.processEvents()
        assert len(roster._user_labels) == len(names)
        assert roster.height() >= 140  # 3 rows of 2 names
        # Labels are arranged in a 2-column grid rather than one clipped row.
        grid = roster._users_layouts[session.teams[0].id]
        assert grid.count() == len(names)
        roster.close()
        roster.deleteLater()

    def test_buzzer_grid_spans_single_player_and_switches_to_one_col_for_many_teams(
        self, setup, qapp
    ):
        game, controller, media, _sounds, session = setup
        bob = _device(session.teams[1].id, "Bob")
        controller.devices[bob.token] = bob
        grid = BuzzerTestGrid(game)
        grid.resize(1600, 500)
        grid.show()
        game.devices_changed.emit()
        qapp.processEvents()
        layout = grid._grids[session.teams[1].id]
        item = layout.itemAtPosition(0, 0)
        assert item is not None
        assert layout.getItemPosition(layout.indexOf(item.widget()))[:2] == (0, 0)
        assert layout.getItemPosition(layout.indexOf(item.widget()))[2:] == (1, 2)
        grid.close()
        grid.deleteLater()


class TestLobbyAndTransitions:
    def test_lobby_roster_cards_and_no_scan_text(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        alice = _device(session.teams[0].id, "Alice")
        controller.devices[alice.token] = alice
        game.devices_changed.emit()
        welcome = WelcomeScreen(game)
        welcome.show()
        qapp.processEvents()
        assert isinstance(welcome.roster, TeamRosterWidget)
        assert welcome.roster.height() <= 120
        assert welcome.roster._user_labels[(alice.team_id, alice.id)].text() == "Alice"
        assert not hasattr(welcome, "hint_label")
        assert "Scan to join" not in " ".join(
            w.text() for w in welcome.findChildren(type(welcome.session_label))
        )
        welcome.deleteLater()

    def test_final_display_reuses_flipcard_design(self, setup):
        game, controller, media, _sounds, session = setup
        display = FinalDisplay(game)
        assert isinstance(display.submit_card, FlipCard)
        assert isinstance(display.review_card, FlipCard)
        game.start_game([session.boards[0]])
        game.start_final()
        cat = session.final_jeopardy.category
        assert display.category_label.text() == ""
        assert display.tag_label.text() == "FINAL QUESTION"
        assert display.submit_card._front == cat.upper()
        for i, team in enumerate(session.teams):
            cap = _device(team.id, f"Cap{i}")
            cap.captain = True
            game.handle_event(
                "fj_wager",
                {
                    "device": cap,
                    "wager": 0,
                },
            )
        assert game.reveal_final_question() is True
        assert display.category_label.text() == cat.upper()
        assert display.submit_card._front == session.final_jeopardy.question
        display.deleteLater()

    def test_sound_cue_set_is_only_four_events(self, setup):
        game, controller, media, sounds, session = setup
        board_index = next(
            i
            for i, b in enumerate(session.boards)
            if any(q.boost for c in b.categories for q in c.questions)
        )
        game.start_game([session.boards[board_index]])
        boost = next(
            q
            for b in session.boards[board_index:board_index + 1]
            for c in b.categories
            for q in c.questions
            if q.boost
        )
        game.select_clue(boost)
        # The boost cue plays as soon as the boost question opens, not when a
        # team is assigned.
        assert sounds.count(("boost.wav", False)) == 1
        game.assign_boost(session.teams[0].id)
        assert sounds.count(("boost.wav", False)) == 1
        # Correct/wrong cues are already covered by gameplay tests; verify the
        # data set contains only the four requested cue files.
        data_dir = Path(__file__).resolve().parents[1] / "jparty" / "data"
        assert sorted(p.name for p in data_dir.glob("*.wav")) == [
            "boost.wav",
            "buzzer.wav",
            "right.wav",
            "wrong.wav",
        ]

    def test_board_reveal_is_diagonal_top_left_to_bottom_right(self, setup):
        game, controller, media, _sounds, session = setup
        board = BoardWidget(game)
        assert board._tile_reveal_delay(0, 0) < board._tile_reveal_delay(1, 0)
        assert board._tile_reveal_delay(0, 0) < board._tile_reveal_delay(0, 1)
        assert board._tile_reveal_delay(0, 4) == board._tile_reveal_delay(4, 0)
        assert board._tile_reveal_delay(4, 4) == max(
            board._tile_reveal_delay(c, r) for c in range(5) for r in range(5)
        )
        board.deleteLater()

    def test_animated_stack_transitions_without_style_coupling(self, qapp):
        from PyQt6.QtWidgets import QWidget

        stack = AnimatedStackedWidget()
        stack.transition = TransitionSpec(duration_ms=80, slide_fraction=0.1)
        old = QWidget()
        new = QWidget()
        old.resize(200, 120)
        new.resize(200, 120)
        stack.addWidget(old)
        stack.addWidget(new)
        stack.resize(200, 120)
        stack.show()
        qapp.processEvents()
        stack.transition_to(new, direction=1)
        assert stack.currentWidget() is new
        assert stack._overlay is not None
        changed = []
        stack.transition_content(lambda: changed.append(True), direction=-1)
        assert changed == [True]
        assert stack._overlay is not None
        QTest.qWait(120)
        stack.close()
        stack.deleteLater()

    def test_pop_effect_tracks_scale_and_opacity(self, qapp):
        from PyQt6.QtWidgets import QLabel

        label = QLabel("x")
        effect = PopEffect(label)
        effect.set_scale(0.5)
        effect.set_opacity(0.25)
        assert effect.get_scale() == 0.5
        assert effect.get_opacity() == 0.25
        label.deleteLater()

    def test_first_board_after_onboarding_still_reveals(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        win = DisplayWindow(game)
        win.resize(1280, 800)
        win.show()
        qapp.processEvents()
        game.start_onboarding(list(session.boards))
        game.goto_onboarding(3)
        qapp.processEvents()
        assert game.navigate_stage(1)
        qapp.processEvents()
        QTest.qWait(30)
        assert win.board_widget._reveal_groups
        assert any(
            child.__class__.__name__ == "_PopOverlay" and not child.isHidden()
            for child in win.board_widget.children()
        )
        win.close()
        win.deleteLater()

    def test_first_board_after_onboarding_reveals_on_host(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        win = HostWindow(game, controller)
        win.show()
        qapp.processEvents()
        game.start_onboarding(list(session.boards))
        qapp.processEvents()
        QTest.qWait(950)  # let the host's onboarding-time reveal finish
        game.goto_onboarding(3)
        qapp.processEvents()
        assert game.navigate_stage(1)
        qapp.processEvents()
        QTest.qWait(30)
        assert win.board_widget._reveal_groups
        assert any(
            child.__class__.__name__ == "_PopOverlay" and not child.isHidden()
            for child in win.board_widget.children()
        )
        win.close()
        win.deleteLater()

    def test_pop_in_overlay_allows_overshoot_without_clipping(self, setup, qapp):
        game, controller, media, _sounds, session = setup
        board = BoardWidget(game)
        board.resize(900, 600)
        board.load_board(session.boards[0])
        board.show()
        qapp.processEvents()
        QTest.qWait(20)
        card = board.question_cards[0][0]
        base = card.geometry()
        assert board._reveal_groups
        overlay = next(
            child
            for child in board.children()
            if child.__class__.__name__ == "_PopOverlay"
            and child.geometry().center() == base.center()
        )
        # The overlay lives on the board (not inside the card), so its peak
        # overshoot is not clipped to the card's original rectangle.
        assert overlay.parent() is board
        overlay.set_pop_rect(base.adjusted(-8, -8, 8, 8))
        assert overlay.geometry().width() == base.width() + 16
        board.refresh()
        assert card.graphicsEffect() is None
        assert not [
            child
            for child in board.children()
            if child.__class__.__name__ == "_PopOverlay" and not child.isHidden()
        ]
        board.close()
        board.deleteLater()

    def test_balanced_button_row_fills_width(self, qapp):
        from PyQt6.QtWidgets import QPushButton, QVBoxLayout, QWidget
        from jparty.utils import add_balanced_button_row

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        buttons = [QPushButton(text) for text in ("One", "Two", "Three")]
        add_balanced_button_row(lay, *buttons)
        container.resize(600, 120)
        container.show()
        qapp.processEvents()
        assert len({b.geometry().y() for b in buttons}) == 1
        assert buttons[0].geometry().left() == 0
        assert buttons[-1].geometry().right() == container.width() - 1
        assert max(b.width() for b in buttons) - min(b.width() for b in buttons) <= 1
        assert all(b.property("compact") is True for b in buttons)
        container.close()
        container.deleteLater()

    def test_moderator_controls_share_contextual_row_and_hide_unused(
        self, setup, qapp
    ):
        game, controller, media, _sounds, session = setup
        win = HostWindow(game, controller)
        win.show()
        qapp.processEvents()
        panel = win.moderator
        bar = panel._controls_bar
        contextual = (
            panel._read_btn,
            panel._pause_btn,
            panel._replay_btn,
            panel._stop_btn,
            panel._spotify_btn,
        )
        for size in ((1500, 950), (1080, 700)):
            win.resize(*size)
            qapp.processEvents()
            # Lobby: no contextual actions are shown; only the buzzer row.
            assert all(button.isHidden() for button in contextual)
            assert panel._context_bar.isHidden()
            assert panel._buzzer_btn.geometry().left() == 0
            assert panel._buzzer_btn.geometry().right() == bar.width() - 1

        # Start a game: an unread text question shows only Question read in the
        # shared contextual row, then the row disappears once confirmed.
        assert game.start_game(list(session.boards))
        text_q = next(
            q
            for cat in game.current_board.categories
            for q in cat.questions
            if q.type == "text" and not q.boost
        )
        game.select_clue(text_q)
        panel._refresh()
        qapp.processEvents()
        assert not panel._read_btn.isHidden()
        assert all(button.isHidden() for button in contextual[1:])
        assert not panel._context_bar.isHidden()
        assert panel._read_btn.geometry().left() == 0
        assert panel._read_btn.geometry().right() == panel._context_bar.width() - 1
        panel.confirm_read()
        qapp.processEvents()
        assert panel._read_btn.isHidden()
        assert panel._context_bar.isHidden()
        game.close_question()
        panel._refresh()

        # A media/effect question shows its transport buttons in that same row.
        effect_q = next(
            q
            for board in session.boards
            for cat in board.categories
            for q in cat.questions
            if q.type == "pixel_image" and not q.boost
        )
        game.select_clue(effect_q)
        panel._refresh()
        qapp.processEvents()
        assert panel._read_btn.isHidden()
        assert panel._spotify_btn.isHidden()
        visible = [panel._pause_btn, panel._replay_btn, panel._stop_btn]
        assert all(not button.isHidden() for button in visible)
        assert all(button.isEnabled() for button in visible)
        assert not panel._context_bar.isHidden()
        assert len({button.geometry().y() for button in visible}) == 1
        assert visible[0].geometry().left() == 0
        assert (
            visible[-1].geometry().right()
            == panel._context_bar.width() - 1
        )
        widths = {button.width() for button in visible}
        assert max(widths) - min(widths) <= 1
        game.close_question()
        panel._refresh()
        qapp.processEvents()
        assert all(button.isHidden() for button in contextual)
        assert panel._context_bar.isHidden()
        assert panel._buzzer_btn.geometry().left() == 0
        assert panel._buzzer_btn.geometry().right() == bar.width() - 1

        # Other formerly left-aligned button groups fill their container too.
        qr = [
            win.moderator._qr_btn,
            win.moderator._tunnel_btn,
            win.moderator._test_buzzers_btn,
        ]
        assert len({b.geometry().y() for b in qr}) == 1
        assert max(b.width() for b in qr) - min(b.width() for b in qr) <= 1
        assert qr[-1].geometry().right() == win.moderator.width() - 9
        clue = [win.moderator._close_btn, win.moderator._reveal_btn]
        assert clue[0].geometry().y() == clue[1].geometry().y()
        assert abs(clue[0].width() - clue[1].width()) <= 1
        assert win.moderator._correct_btn.geometry().y() == (
            win.moderator._wrong_btn.geometry().y()
        )
        assert abs(
            win.moderator._correct_btn.width()
            - win.moderator._wrong_btn.width()
        ) <= 1
        win.close()
        win.deleteLater()


def test_show_join_qr_is_available_during_onboarding(setup, qapp):
    game, controller, _media, _sounds, session = setup
    display = DisplayWindow(game)
    panel = ModeratorPanel(game, controller)
    display.show()
    qapp.processEvents()
    assert game.start_onboarding(list(session.boards))
    qapp.processEvents()

    for idx in range(4):
        if idx:
            assert game.goto_onboarding(idx)
            qapp.processEvents()
        panel._refresh()
        assert panel._qr_btn.isEnabled(), idx
        assert panel._qr_btn.text() == "Show join QR"

    assert game.goto_onboarding(1)
    qapp.processEvents()
    panel._refresh()
    assert display.stack.currentWidget() is display.onboarding_pages[1]

    panel._qr_btn.click()
    qapp.processEvents()
    assert game.join_screen_requested is True
    assert display.current_page == "welcome"
    assert not display.welcome.qr_label.pixmap().isNull()
    assert panel._qr_btn.text() == "Hide join QR"

    panel._qr_btn.click()
    qapp.processEvents()
    assert game.join_screen_requested is False
    assert display.current_page == "onboarding"
    assert display.stack.currentWidget() is display.onboarding_pages[1]
    assert panel._qr_btn.text() == "Show join QR"

    # Showing the overlay then moving to the next slide hides it again.
    panel._qr_btn.click()
    qapp.processEvents()
    assert game.join_screen_requested is True
    assert game.navigate_stage(1)
    qapp.processEvents()
    assert game.join_screen_requested is False
    assert display.current_page == "onboarding"
    assert display.stack.currentWidget() is display.onboarding_pages[2]

    # Starting Board 1 from an onboarding QR overlay also clears it.
    panel._qr_btn.click()
    qapp.processEvents()
    assert game.join_screen_requested is True
    assert game.goto_stage(f"board:{session.boards[0].id}")
    qapp.processEvents()
    assert game.join_screen_requested is False
    assert display.current_page == "board"
    display.close()
    panel.deleteLater()
    display.deleteLater()
