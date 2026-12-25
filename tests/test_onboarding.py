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

        panel._on_toggle_test_buzzers()
        qapp.processEvents()
        assert game.phase is Phase.PLAYING
        assert game.buzzer_test_active is True
        assert controller.buzz_open is True and controller._buzz_test_mode is True
        assert panel._test_buzzers_btn.text() == "Stop test buzzers"
        assert not panel._next_btn.isEnabled()
        assert display.current_page == "onboarding"
        assert display.stack.currentWidget() is display.onboarding_pages[2]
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
        assert display.current_page == "board"
        assert display.board_widget._board is session.boards[1]
        panel.deleteLater()
        display.close()
        display.deleteLater()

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

        panel._on_stage_step(1)
        assert game.onboarding_index == 1
        panel._on_stage_combo(panel._stage_combo.findData("final"))
        assert game.phase is Phase.FINAL
        panel._refresh()
        # Final Question controls live in the Current question box.
        assert panel._start_review_btn.parent() is not None
        assert not panel._start_review_btn.isHidden()
        assert panel._clue_meta.text().startswith("Final Question")
        assert session.final_jeopardy.question in panel._clue_text.text()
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
        assert display.category_label.text() == session.final_jeopardy.category.upper()
        assert display.tag_label.text() == "FINAL QUESTION"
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
        game.assign_boost(session.teams[0].id)
        assert ("boost.wav", False) in sounds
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
