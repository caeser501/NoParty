"""Fusion-theme widget and buzzer-template smoke tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import tornado.template

from jparty import theme
from jparty.board_widget import BoardWidget
from jparty.controller import BuzzerController
from jparty.environ import get_template_path
from jparty.final_display import FinalDisplay
from jparty.game import Game
from jparty.media import QuestionMediaWidget
from jparty.question_widget import QuestionWidget
from jparty.scoreboard import ScoreBoard
from jparty.session import load_session
from jparty.welcome_widget import WelcomeScreen

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"


@pytest.fixture
def fusion_env(qapp, monkeypatch):
    original = theme.current_name()
    theme.apply_theme(qapp, "fusion")
    monkeypatch.setattr("jparty.game.play_wave", lambda *a, **k: None)
    session = load_session(SAMPLE_SESSION)
    controller = BuzzerController(port=0)
    media = QuestionMediaWidget()
    game = Game(session, controller, media)
    controller.event.connect(game.handle_event)
    try:
        yield game, controller, session, qapp
    finally:
        game.reset()
        media.deleteLater()
        theme.apply_theme(qapp, original if original != "fusion" else "classic")


def _open_first_text_question(game, session):
    boards = list(session.boards)
    assert game.start_onboarding(boards)
    assert game.goto_stage(f"board:{boards[0].id}")
    question = next(
        q
        for cat in boards[0].categories
        for q in cat.questions
        if q.type == "text"
    )
    assert game.select_clue(question)
    return question


def test_fusion_board_uses_pixel_tv_values_and_sans_host_preview(fusion_env):
    game, _controller, session, _qapp = fusion_env
    tv = BoardWidget(game, host=False)
    host = BoardWidget(game, host=True)
    assert tv.question_cards[0][0].label.font().family() == "Press Start 2P"
    assert host.question_cards[0][0].label.font().family() == "Space Grotesk"
    assert tv.category_cards[0].accent_color == theme.CAT_COLORS[0]
    assert host.category_cards[0].accent_color == theme.CAT_COLORS[0]
    tv.deleteLater()
    host.deleteLater()


def test_fusion_scoreboard_uses_pixel_tv_scores_and_negative_colour(fusion_env):
    game, _controller, session, qapp = fusion_env
    team = session.teams[0]
    game.scores[team.id] = -400
    board = ScoreBoard(game)
    board.resize(1900, 200)
    board.show()
    qapp.processEvents()
    label = board._score_labels[team.id]
    style = label.styleSheet()
    assert "Press Start 2P" in style
    assert theme.BAD in style
    assert "52px" in style
    board.set_compact(True)
    qapp.processEvents()
    style = board._score_labels[team.id].styleSheet()
    assert "Space Grotesk" in style
    assert "Press Start 2P" not in style
    board.close()
    board.deleteLater()


def test_host_final_progress_tracks_submissions_signals(fusion_env):
    from jparty.game import Phase
    from jparty.moderator import ModeratorPanel

    game, controller, session, _qapp = fusion_env
    game.phase = Phase.FINAL
    game.final_question_revealed = False
    game.fj_wagers.clear()
    game.fj_submissions.clear()
    panel = ModeratorPanel(game, controller)
    team_a, team_b = session.teams[0], session.teams[1]
    game.fj_wagers[team_a.id] = 100
    game.fj_submissions_changed.emit()
    assert panel._clue_status.text() == f"1 / {len(session.teams)} wagered"
    game.fj_wagers[team_b.id] = 200
    game.fj_submissions_changed.emit()
    assert panel._clue_status.text() == f"2 / {len(session.teams)} wagered"
    game.final_question_revealed = True
    game.fj_submissions[team_a.id] = {"answer": "A", "wager": 100}
    game.fj_submissions_changed.emit()
    assert panel._clue_status.text() == f"1 / {len(session.teams)} answered"
    panel.deleteLater()


def test_fusion_long_scores_fit_without_clipping(fusion_env):
    from PyQt6.QtGui import QFontMetrics
    from PyQt6.QtTest import QTest

    game, _controller, session, _qapp = fusion_env
    team = session.teams[0]
    game.scores[team.id] = 123456
    board = ScoreBoard(game)
    board.resize(1800, 200)
    board.show()
    QTest.qWait(80)
    box = board._score_boxes[team.id]
    label = board._score_labels[team.id]
    assert box.minimumWidth() > 112
    font = theme.pixel_font(board._fusion_sizes[team.id])
    assert QFontMetrics(font).horizontalAdvance(label.text()) <= box.minimumWidth()
    board.close()
    board.deleteLater()


def test_fusion_question_stickers_follow_state(fusion_env):
    game, _controller, session, _qapp = fusion_env
    widget = QuestionWidget(game)
    _open_first_text_question(game, session)
    widget.refresh()
    assert widget.card.sticker is not None
    assert widget.card.sticker._text == "QUESTION!"

    team = session.teams[1]
    game.buzz_team_id = team.id
    game.buzz_device_name = "Bob"
    game.buzz_winner.emit(team.id, "Bob")
    widget.refresh()
    assert widget.card.sticker._text == "BUZZED IN!"

    game.reveal_answer()
    widget.refresh()
    assert widget.card.sticker._text == "ANSWER!"
    widget.deleteLater()


def test_fusion_roster_stays_visible_without_players_and_after_disconnect(fusion_env):
    from jparty.controller import Device

    game, controller, session, qapp = fusion_env
    welcome = WelcomeScreen(game)
    welcome.set_scale(1.0)
    welcome.show()
    qapp.processEvents()
    assert welcome.roster.height() >= 120
    assert [label.text() for label in welcome.roster._name_labels.values()] == [
        team.name for team in session.teams
    ]
    assert len(welcome.roster._empty_labels) == len(session.teams)
    team = session.teams[0]
    dev = Device("dev-test", "Alice", "t" * 32, team.id)
    dev.ws = object()
    controller.devices[dev.token] = dev
    game.devices_changed.emit()
    qapp.processEvents()
    assert welcome.roster._user_labels[(team.id, dev.id)].text() == "Alice"
    del controller.devices[dev.token]
    game.devices_changed.emit()
    qapp.processEvents()
    assert welcome.roster.height() >= 120
    assert team.name in [
        label.text() for label in welcome.roster._name_labels.values()
    ]
    welcome.close()
    welcome.deleteLater()


def test_fusion_final_stickers_and_submitted_pill(fusion_env):
    game, _controller, _session, _qapp = fusion_env
    display = FinalDisplay(game)
    display.set_scale(1.0)
    assert display.submit_card.sticker._text == "FINAL!"
    assert display.review_card.sticker._text == "ANSWER!"
    assert display._submit_pill is not None
    assert "font-size: 28px" in display.submissions_label.styleSheet()
    assert "border-radius" not in display.submissions_label.styleSheet()
    display.deleteLater()


def test_fusion_welcome_layout_has_no_scan_text(fusion_env):
    game, _controller, session, qapp = fusion_env
    welcome = WelcomeScreen(game)
    welcome.set_scale(1.0)
    qapp.processEvents()
    assert welcome.ticket_panel is not None
    assert welcome.qr_panel is not None
    assert welcome.qr_figure is not None
    assert welcome.code_label.text() == getattr(game.controller, "room_code", "----")
    from PyQt6.QtWidgets import QLabel

    texts = " ".join(lbl.text() for lbl in welcome.findChildren(QLabel)).lower()
    assert "scan to join" not in texts
    welcome.deleteLater()


def test_fusion_sticker_hidden_on_media_and_boost_face(fusion_env):
    from PyQt6.QtTest import QTest

    game, _controller, session, _qapp = fusion_env
    widget = QuestionWidget(game)
    widget.resize(1200, 700)
    widget.show()
    _open_first_text_question(game, session)
    widget.refresh()
    QTest.qWait(260)
    sticker = widget.card.sticker
    assert sticker is not None
    assert sticker.isVisible()
    question = game.current_question
    question.boost = True
    game.boost_question_revealed = False
    game._boost_cancelled = False
    widget.refresh()
    QTest.qWait(200)
    assert not sticker.isVisible()
    question.boost = False
    widget.refresh()
    QTest.qWait(260)
    assert sticker.isVisible()
    widget.close()
    widget.deleteLater()


def test_fusion_dialog_buttons_get_unclipped_shadow(fusion_env):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import (
        QDialog,
        QDialogButtonBox,
        QMessageBox,
        QPushButton,
        QVBoxLayout,
    )

    qapp = fusion_env[3]
    box = QMessageBox()
    box.setText("Reset to lobby?")
    box.setStandardButtons(
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    )
    box.show()
    QTest.qWait(40)
    buttons = box.findChildren(QPushButton)
    assert len(buttons) >= 2
    for btn in buttons:
        effect = btn.graphicsEffect()
        assert effect is not None
        assert effect.blurRadius() == 0
    for dbb in box.findChildren(QDialogButtonBox):
        margins = dbb.layout().contentsMargins()
        assert margins.right() >= 6 and margins.bottom() >= 6
    box.close()
    box.deleteLater()

    dlg = QDialog()
    lay = QVBoxLayout(dlg)
    dbb = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    lay.addWidget(dbb)
    dlg.show()
    QTest.qWait(40)
    for btn in dbb.buttons():
        assert btn.graphicsEffect() is not None
    margins = dbb.layout().contentsMargins()
    assert margins.right() >= 6 and margins.bottom() >= 6
    dlg.close()
    dlg.deleteLater()
    qapp.processEvents()


def test_buzzer_template_selects_fusion_or_classic_stylesheet():
    loader = tornado.template.Loader(get_template_path())
    template = loader.load("index.html")
    fusion_html = template.generate(
        theme="fusion", static_url=lambda p: p
    ).decode("utf-8")
    classic_html = template.generate(
        theme="classic", static_url=lambda p: p
    ).decode("utf-8")
    assert 'data-theme="fusion"' in fusion_html
    assert 'href="fusion.css"' in fusion_html
    assert 'class="theme-fusion"' in fusion_html
    assert 'data-theme="classic"' in classic_html
    assert 'href="style.css"' in classic_html
    assert 'class="theme-classic"' in classic_html


def test_fusion_format_score_compacts_millions():
    from jparty.utils import format_score

    assert format_score(0) == "0"
    assert format_score(100) == "100"
    assert format_score(-400) == "-400"
    assert format_score(33_750) == "33,750"
    assert format_score(123_456) == "123,456"
    assert format_score(1_000_000) == "1M"
    assert format_score(1_300_000) == "1.3M"
    assert format_score(-1_300_000) == "-1.3M"
    assert format_score(1_050_000) == "1.1M"
    assert format_score(1_150_000) == "1.2M"
    assert format_score(1_250_000) == "1.3M"


def test_fusion_wrapped_name_truncates_only_when_no_space(fusion_env):
    from PyQt6.QtGui import QFontMetrics

    from jparty.utils import ElidedLabel, wrapped_elided_lines

    fm = QFontMetrics(theme.display_font(21))
    normal = wrapped_elided_lines("The Snack Pack", fm, 200, 80)
    assert normal == ["The Snack Pack"]
    tight = wrapped_elided_lines(
        "The Extraordinarily Long Team Name", fm, 80, int(fm.lineSpacing())
    )
    assert tight and tight[-1].endswith("...")
    label = ElidedLabel("A very long team name")
    assert label.text() == "A very long team name"


def test_fusion_wrapped_truncation_always_ends_with_ellipsis(fusion_env):
    from PyQt6.QtGui import QFontMetrics

    from jparty.utils import wrapped_elided_lines

    fm = QFontMetrics(theme.display_font(16))
    full = "Another Very Long Team Name Here"
    lines = wrapped_elided_lines(full, fm, 98, 76)
    assert " ".join(lines) != full
    assert lines[-1].endswith("...")
    tight = wrapped_elided_lines(full, fm, 80, int(fm.lineSpacing()))
    assert tight[-1].endswith("...")


def test_fusion_five_team_scoreboard_wraps_and_fits(fusion_env):
    from PyQt6.QtTest import QTest

    from jparty.session import Team

    game, _controller, session, qapp = fusion_env
    session.teams.append(Team(id="delta", name="The Extraordinarily Long Team Name"))
    session.teams.append(Team(id="epsilon", name="Another Very Long Team Name Here"))
    game.start_game([session.boards[0]])
    scores = [100, -400, 1_300_000, 123_456, -98_765]
    for team, score in zip(session.teams, scores):
        game.scores[team.id] = score
    game.scores_changed.emit()

    board = ScoreBoard(game)
    board.resize(1800, 320)
    board.show()
    qapp.processEvents()
    QTest.qWait(80)
    assert (board._grid_cols, board._grid_rows) == (3, 2)
    assert board._score_labels[session.teams[2].id].text() == "1.3M"
    for team_id, card in board._cards.items():
        box = board._score_boxes[team_id]
        name = board._name_labels[team_id]
        assert box.geometry().right() <= card.width()
        assert name.geometry().right() <= card.width()
        assert box.geometry().x() >= name.geometry().right()
        assert name.text() == next(
            t.name for t in session.teams if t.id == team_id
        )
        assert name.geometry().height() <= name.maximumHeight()

    board.set_compact(True)
    board.resize(900, 240)
    qapp.processEvents()
    QTest.qWait(80)
    assert (board._grid_cols, board._grid_rows) == (3, 2)
    for team_id, card in board._cards.items():
        box = board._score_boxes[team_id]
        assert box.geometry().right() <= card.width()
    board.close()
    board.deleteLater()


def test_fusion_board_complete_banner_is_visible_over_board(fusion_env):
    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    widget = BoardWidget(game, host=False)
    widget.resize(1280, 720)
    widget.show()
    widget.load_board(session.boards[0])
    game.board_pending_advance = True
    game.board_pending_changed.emit()
    qapp.processEvents()
    QTest.qWait(50)
    banner = widget._complete_banner
    assert banner is not None
    assert banner.isVisible()
    assert widget.rect().contains(banner.geometry())
    game.board_pending_advance = False
    game.board_pending_changed.emit()
    qapp.processEvents()
    assert not banner.isVisible()
    widget.close()
    widget.deleteLater()


def test_fusion_host_long_category_names_wrap_readably(fusion_env):
    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    session.boards[0].categories[0].name = "The Extraordinarily Long Category Name"
    widget = BoardWidget(game, host=True)
    widget.resize(946, 700)
    widget.show()
    widget.load_board(session.boards[0])
    qapp.processEvents()
    QTest.qWait(80)
    card = widget.category_cards[0]
    label = card.label
    assert label.wordWrap()
    assert label.font().pixelSize() >= 11
    assert label.width() <= card.width() - 12
    from PyQt6.QtCore import Qt

    bounds = label.fontMetrics().boundingRect(
        label.rect(),
        int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
        label.text(),
    )
    assert label.width() - bounds.width() >= 4
    widget.close()
    widget.deleteLater()


def test_fusion_finished_tie_status_reserves_wrapped_height(fusion_env):
    from PyQt6.QtTest import QTest

    from jparty.game import Phase
    from jparty.moderator import ModeratorPanel

    game, controller, session, qapp = fusion_env
    panel = ModeratorPanel(game, controller)
    panel.resize(560, 900)
    panel.show()
    qapp.processEvents()
    game.phase = Phase.FINISHED
    game.game_finished.emit({
        "winners": [t.id for t in session.teams],
        "tie": True,
        "standings": [],
    })
    qapp.processEvents()
    QTest.qWait(50)
    status = panel._clue_status
    assert status.text().startswith("Tie: ")
    for team in session.teams:
        assert team.name in status.text()
    assert status.height() >= status.heightForWidth(status.width()) - 1
    panel.close()
    panel.deleteLater()


def test_fusion_moderator_long_clue_and_answer_reserve_wrapped_height(
    fusion_env,
):
    from PyQt6.QtTest import QTest

    from jparty.moderator import ModeratorPanel

    game, controller, session, qapp = fusion_env
    panel = ModeratorPanel(game, controller)
    panel.resize(430, 900)
    panel.show()
    qapp.processEvents()
    question = _open_first_text_question(game, session)
    question.translations = {
        "de": {
            "question": (
                "Dies ist eine sehr lange deutsche Frage, die über mehrere "
                "Zeilen umbrechen muss und dabei nichts abschneiden darf. "
            )
            * 5,
            "answer": (
                "Diese ebenfalls lange deutsche Antwort muss vollständig "
                "sichtbar bleiben und darf nicht überdeckt werden. "
            )
            * 3,
        }
    }
    game.set_host_language("de")
    panel._refresh()
    qapp.processEvents()
    QTest.qWait(80)
    clue = panel._clue_text
    answer = panel._answer_label
    assert clue.text().startswith("Dies ist eine sehr lange")
    assert clue.height() >= clue.heightForWidth(clue.width()) - 1
    assert answer.height() >= answer.heightForWidth(answer.width()) - 1
    panel.close()
    panel.deleteLater()


def test_fusion_session_editor_fits_small_laptop_window(fusion_env, tmp_path):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QScrollArea

    from jparty.editor import SessionEditorDialog, new_session_data

    _game, _controller, _session, qapp = fusion_env
    dlg = SessionEditorDialog(new_session_data("Small Screen"), tmp_path)
    dlg.show()
    qapp.processEvents()
    dlg.resize(1280, 720)
    qapp.processEvents()
    QTest.qWait(80)
    assert dlg.width() <= 1280
    assert dlg.height() <= 720
    assert dlg.minimumSizeHint().width() <= 1280
    assert dlg.minimumSizeHint().height() <= 720
    assert isinstance(dlg.boards_tab, QScrollArea)
    save = dlg.buttons.button(dlg.buttons.StandardButton.Save)
    bottom = save.mapTo(dlg, save.rect().bottomRight()).y()
    assert bottom <= dlg.height()
    dlg.close()
    dlg.deleteLater()


def test_fusion_final_sticker_does_not_cover_text_on_small_display(fusion_env):
    from PyQt6.QtCore import QRectF
    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    assert game.start_game([session.boards[0]])
    game.start_final()
    display = FinalDisplay(game)
    display.resize(1280, 720)
    display.set_scale(min(1280 / 1920.0, 720 / 1080.0))
    display.show()
    qapp.processEvents()
    QTest.qWait(250)
    card = display.submit_card
    assert card._front
    sticker = QRectF(card.sticker.geometry())
    lines = card.fusion_text_line_rects()
    assert lines
    assert not any(line.intersects(sticker) for line in lines)
    display.close()
    display.deleteLater()


def test_fusion_flip_hides_sticker_while_flipping(fusion_env):
    from PyQt6.QtTest import QTest

    from jparty.question_widget import FlipCard

    _game, _controller, _session, qapp = fusion_env
    card = FlipCard()
    card.resize(640, 420)
    card.show()
    qapp.processEvents()
    card.set_sticker("ANSWER!", theme.YELLOW)
    QTest.qWait(220)
    assert card.sticker.isVisible()
    card.show_back("A long answer", animate=True)
    card.set_flip(0.5)
    assert not card.sticker.isVisible()
    card._anim.stop()
    card.set_flip(1.0)
    assert card.sticker.isVisible()
    card.close()
    card.deleteLater()


def test_fusion_boost_sticker_uses_boosted_wording(fusion_env):
    game, _controller, session, qapp = fusion_env
    widget = QuestionWidget(game)
    widget.resize(1200, 700)
    widget.show()
    _open_first_text_question(game, session)
    q = game.current_question
    q.boost = True
    game._boost_cancelled = False
    game.boost_question_revealed = True
    game.buzz_team_id = session.teams[0].id
    game.buzz_device_name = "Alice"
    widget.refresh()
    qapp.processEvents()
    assert widget.card.sticker._text == "BOOSTED!"
    widget.close()
    widget.deleteLater()


def test_fusion_missing_audio_and_unstarted_spotify_controls_unavailable(
    fusion_env, tmp_path
):
    from types import SimpleNamespace

    from jparty.session import FinalJeopardy, Question, Session

    _game, _controller, _session, _qapp = fusion_env
    session = Session(
        path=tmp_path,
        name="s",
        schema_version=1,
        teams=[],
        boards=[],
        final_jeopardy=FinalJeopardy("", "", ""),
    )
    audio = Question(
        id="missing",
        type="audio",
        question="Q",
        answer="A",
        value=100,
        audio="media/missing.wav",
    )
    media = QuestionMediaWidget()
    media._player = SimpleNamespace()
    media.load(audio, session)
    assert media.has_media
    assert not media.controls_available
    spotify = Question(
        id="sp",
        type="spotify",
        question="Q",
        answer="A",
        value=100,
        url="https://open.spotify.com/track/ABC",
    )
    media.load(spotify, session)
    assert media.has_media
    assert not media.controls_available
    media._spotify_started = True
    assert media.controls_available
    media.deleteLater()


def test_fusion_buzzer_css_lifts_toast_above_buzz_footer():
    css = (
        Path(__file__).resolve().parents[1]
        / "jparty"
        / "buzzer"
        / "static"
        / "fusion.css"
    ).read_text(encoding="utf-8")
    assert 'body[data-page="buzz"] .toast' in css


def test_fusion_finished_status_shrinks_after_tie_to_winner(fusion_env):
    from PyQt6.QtTest import QTest

    from jparty.game import Phase
    from jparty.moderator import ModeratorPanel

    game, controller, session, qapp = fusion_env
    panel = ModeratorPanel(game, controller)
    panel.resize(360, 900)
    panel.show()
    qapp.processEvents()
    game.phase = Phase.FINISHED
    game.game_finished.emit({
        "winners": [t.id for t in session.teams],
        "tie": True,
        "standings": [],
    })
    qapp.processEvents()
    QTest.qWait(50)
    status = panel._clue_status
    tie_height = status.height()
    assert tie_height > 32
    game.game_finished.emit({
        "winners": [session.teams[0].id],
        "tie": False,
        "standings": [],
    })
    qapp.processEvents()
    QTest.qWait(50)
    assert status.text() == f"Winner: {session.teams[0].name}"
    assert status.height() < tie_height
    assert status.height() >= status.heightForWidth(status.width()) - 1
    panel.close()
    panel.deleteLater()


def test_fusion_moderator_long_device_name_elides_without_overflow(fusion_env):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLabel

    from jparty.controller import Device
    from jparty.moderator import ModeratorPanel

    game, controller, session, qapp = fusion_env
    name = "AVeryLongPlayerNameWithoutAnySpaces123456"
    dev = Device("longdev", name, "z" * 32, session.teams[0].id)
    dev.ws = object()
    controller.devices[dev.token] = dev
    panel = ModeratorPanel(game, controller)
    panel.resize(560, 900)
    panel.show()
    game.devices_changed.emit()
    qapp.processEvents()
    QTest.qWait(80)
    assert panel.minimumSizeHint().width() <= 560
    assert any(name in label.toolTip() for label in panel.findChildren(QLabel))
    panel.close()
    panel.deleteLater()


def test_fusion_display_window_resizes_windowed_with_five_teams(fusion_env):
    from PyQt6.QtTest import QTest

    from jparty.main_display import DisplayWindow
    from jparty.session import Team

    game, _controller, session, qapp = fusion_env
    session.teams.append(Team(id="delta", name="The Extraordinarily Long Team Name"))
    session.teams.append(Team(id="epsilon", name="Another Very Long Team Name Here"))
    game.start_game([session.boards[0]])
    display = DisplayWindow(game)
    display.show()
    qapp.processEvents()
    display.resize(1280, 720)
    qapp.processEvents()
    QTest.qWait(80)
    assert (display.width(), display.height()) == (1280, 720)
    display.resize(1920, 1080)
    qapp.processEvents()
    QTest.qWait(80)
    assert (display.width(), display.height()) == (1920, 1080)
    display.close()
    display.deleteLater()


def test_fusion_editor_category_header_shrinks_text_to_fit(fusion_env):
    from PyQt6.QtGui import QFontMetrics

    from jparty.editor import _FusionCatButton

    _game, _controller, _session, _qapp = fusion_env
    btn = _FusionCatButton("Spotify & Controls", theme.YELLOW)
    btn.resize(130, 46)
    text_w = btn.width() - 18
    font = btn._fit_font(text_w)
    assert font.pixelSize() < 20
    assert QFontMetrics(font).horizontalAdvance(btn.text()) <= text_w


def test_fusion_primary_buttons_define_hover_styles(fusion_env):
    from PyQt6.QtWidgets import QPushButton

    from jparty.controller import Device
    from jparty.moderator import ModeratorPanel

    game, controller, session, qapp = fusion_env
    panel = ModeratorPanel(game, controller)
    team = session.teams[0]
    dev = Device("dev-hover", "Alice", "t" * 32, team.id)
    dev.ws = object()
    controller.devices[dev.token] = dev
    panel._refresh()
    qapp.processEvents()
    for button in (panel._correct_btn, panel._wrong_btn, panel._reset_btn):
        assert "QPushButton:hover" in button.styleSheet()
    remove_btn = next(
        button
        for button in panel.findChildren(QPushButton)
        if button.text() == "Remove"
    )
    captain_btn = next(
        button
        for button in panel.findChildren(QPushButton)
        if button.text() == "Make captain"
    )
    assert "QPushButton:hover" in remove_btn.styleSheet()
    assert "QPushButton:hover" in captain_btn.styleSheet()
    panel.deleteLater()


def test_fusion_scoreboard_buzz_tag_does_not_resize_cards(fusion_env):
    from types import SimpleNamespace

    game, _controller, session, qapp = fusion_env
    board = ScoreBoard(game)
    board.set_scale(1.0)
    board.resize(1400, 168)
    board.show()
    assert game.start_game([session.boards[0]])
    q = next(
        clue
        for cat in session.boards[0].categories
        for clue in cat.questions
        if clue.type == "text" and not clue.boost
    )
    assert game.select_clue(q)
    game.confirm_read()
    qapp.processEvents()
    before_heights = {
        tid: (card.height(), card.sizeHint().height(), card.layout().minimumSize().height())
        for tid, card in board._cards.items()
    }
    before_tags = {
        tid: tag.height() for tid, tag in board._buzz_tags.items()
    }
    before_board_hint = board.sizeHint().height()

    game.handle_event(
        "buzz",
        {
            "device": SimpleNamespace(
                id="dev-stable",
                name="Alice",
                team_id=session.teams[0].id,
                captain=False,
                kicked=False,
                ws=None,
            )
        },
    )
    qapp.processEvents()
    for tid, card in board._cards.items():
        assert (
            card.height(),
            card.sizeHint().height(),
            card.layout().minimumSize().height(),
        ) == before_heights[tid]
        assert board._buzz_tags[tid].height() == before_tags[tid]
    assert board.sizeHint().height() == before_board_hint
    tag = board._buzz_tags[session.teams[0].id]
    box = board._score_boxes[session.teams[0].id]
    card = board._cards[session.teams[0].id]
    box_offset = max(1, int(round(4 * board._scale)))
    assert tag.y() + tag.height() == box.y() + box.height() - box_offset
    assert card.height() - (tag.y() + tag.height()) >= 24
    assert not tag.isHidden()
    assert tag.text() == "BUZZED IN \u00b7 ALICE"
    assert all(
        board._buzz_tags[tid].text() == ""
        for tid in board._buzz_tags
        if tid != session.teams[0].id
    )
    board.close()
    board.deleteLater()


def test_fusion_question_header_pins_value_to_right(fusion_env):
    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    widget = QuestionWidget(game)
    widget.resize(1600, 900)
    widget.show()
    _open_first_text_question(game, session)
    game.confirm_read()
    qapp.processEvents()
    QTest.qWait(40)
    pill = widget.stage_pill
    assert pill is not None
    assert pill.width() > widget.width() // 2
    assert widget.category_label.geometry().x() < pill.width() // 2
    assert widget.value_label.geometry().x() > pill.width() // 2
    value_right = widget.value_label.geometry().x() + widget.value_label.width()
    assert pill.width() - value_right <= 32
    widget.close()
    widget.deleteLater()


def test_fusion_question_header_elides_very_long_category(fusion_env):
    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    session.boards[0].categories[0].name = "X" * 2000
    widget = QuestionWidget(game)
    widget.set_scale(1.0)
    widget.resize(1920, 1080)
    widget.show()
    q = session.boards[0].categories[0].questions[0]
    assert game.start_game([session.boards[0]])
    assert game.select_clue(q)
    game.confirm_read()
    qapp.processEvents()
    QTest.qWait(60)
    pill = widget.stage_pill
    value_right = (
        widget.value_label.geometry().x() + widget.value_label.width()
    )
    assert value_right <= pill.width()
    assert pill.width() - value_right <= 32
    assert widget.category_label.text().endswith("...")
    assert len(widget.category_label.text()) <= 512
    assert widget.category_label.toolTip()
    assert len(widget.category_label.toolTip()) <= 512
    widget.close()
    widget.deleteLater()


def test_fusion_question_status_floats_inside_card(fusion_env):
    from types import SimpleNamespace

    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    widget = QuestionWidget(game)
    widget.resize(1400, 700)
    widget.show()
    assert game.start_game([session.boards[0]])
    q = next(
        clue
        for cat in session.boards[0].categories
        for clue in cat.questions
        if clue.type == "text" and not clue.boost
    )
    assert game.select_clue(q)
    game.confirm_read()
    QTest.qWait(50)
    card_before = widget.card.geometry()
    assert widget.status_label.text() == ""
    assert widget.status_label.isHidden() is False
    assert card_before.contains(widget.status_label.geometry())

    game.handle_event(
        "buzz",
        {
            "device": SimpleNamespace(
                id="dev-status",
                name="Alice",
                team_id=session.teams[0].id,
                captain=False,
                kicked=False,
                ws=None,
            )
        },
    )
    game.resolve_answer(False)
    QTest.qWait(50)
    assert widget.status_label.text() == "Wrong"
    assert widget.card.geometry() == card_before
    assert card_before.contains(widget.status_label.geometry())
    widget.close()
    widget.deleteLater()


def test_fusion_question_card_gap_to_scoreboard_not_bigger_than_top_gap(
    fusion_env,
):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtTest import QTest

    from jparty.main_display import DisplayWindow

    game, _controller, session, qapp = fusion_env
    win = DisplayWindow(game)
    win.resize(1920, 1080)
    win.show()
    qapp.processEvents()
    assert game.start_game([session.boards[0]])
    q = next(
        clue
        for cat in session.boards[0].categories
        for clue in cat.questions
        if clue.type == "image" and not clue.boost
    )
    assert game.select_clue(q)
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


def test_fusion_boost_badge_cancel_keeps_header_pill_stable(fusion_env):
    from PyQt6.QtTest import QTest

    game, _controller, session, qapp = fusion_env
    widget = QuestionWidget(game)
    widget.resize(1400, 700)
    widget.show()
    board = next(
        board
        for board in session.boards
        if any(clue.boost for cat in board.categories for clue in cat.questions)
    )
    assert game.start_game([board])
    clue = next(
        clue
        for cat in board.categories
        for clue in cat.questions
        if clue.boost
    )
    assert game.select_clue(clue)
    QTest.qWait(50)
    before = (
        widget.stage_pill.geometry(),
        widget.category_label.geometry(),
        widget.value_label.geometry(),
        widget.boost_badge.geometry(),
    )
    assert widget.boost_badge.text() == "BOOST"
    game.cancel_boost()
    qapp.processEvents()
    assert widget.boost_badge.text() == ""
    assert not widget.boost_badge.isHidden()
    assert (
        widget.stage_pill.geometry(),
        widget.category_label.geometry(),
        widget.value_label.geometry(),
        widget.boost_badge.geometry(),
    ) == before
    widget.close()
    widget.deleteLater()


def test_fusion_lobby_roster_height_stable_for_first_four_players(fusion_env):
    from jparty.controller import Device

    game, controller, session, qapp = fusion_env
    welcome = WelcomeScreen(game)
    welcome.set_scale(1.0)
    welcome.show()
    qapp.processEvents()
    before = (
        welcome.roster.height(),
        welcome.roster.geometry(),
        welcome.ticket_panel.geometry(),
        welcome.qr_panel.geometry(),
    )
    team = session.teams[0]
    for index, name in enumerate(("Alice", "Bob", "Cara", "Dan")):
        dev = Device(
            f"dev-roster-{index}",
            name,
            f"{name:0<32}"[:32],
            team.id,
        )
        dev.ws = object()
        controller.devices[dev.token] = dev
        game.devices_changed.emit()
        qapp.processEvents()
        assert (
            welcome.roster.height(),
            welcome.roster.geometry(),
            welcome.ticket_panel.geometry(),
            welcome.qr_panel.geometry(),
        ) == before
    welcome.close()
    welcome.deleteLater()


def test_fusion_tile_controls_respect_media_availability(fusion_env):
    from types import SimpleNamespace

    from jparty.board_widget import ClueTileControls

    _game, _controller, _session, _qapp = fusion_env
    media = SimpleNamespace(paused=False, controls_available=False, has_media=True)
    question = SimpleNamespace(type="audio", boost=False)
    fake_game = SimpleNamespace(
        current_question=question,
        media=media,
        _boost_cancelled=False,
        boost_question_revealed=True,
        restart_media=lambda: None,
        cycle_effect_speed=lambda: None,
        open_spotify=lambda: None,
    )
    controls = ClueTileControls(fake_game)
    controls.sync()
    assert controls.pause_btn.isHidden()
    assert controls.replay_btn.isHidden()
    assert controls.spotify_btn.isHidden()

    question.type = "spotify"
    controls.sync()
    assert not controls.spotify_btn.isHidden()
    assert controls.pause_btn.isHidden()
    assert controls.replay_btn.isHidden()

    media.controls_available = True
    question.type = "audio"
    controls.sync()
    assert not controls.pause_btn.isHidden()
    assert not controls.replay_btn.isHidden()
    assert controls.speed_btn.isHidden()
    question.type = "pixel_image"
    controls.resize(100, 80)
    controls.sync()
    controls._fit_buttons()
    visible = (
        controls.pause_btn,
        controls.replay_btn,
        controls.speed_btn,
    )
    assert all(not button.isHidden() for button in visible)
    for button in visible:
        assert controls.rect().contains(button.geometry())
    assert (
        visible[1].geometry().left() - visible[0].geometry().right() > 1
    )
    assert (
        visible[2].geometry().left() - visible[1].geometry().right() > 1
    )
    controls.deleteLater()


def test_fusion_flow_nav_icon_colors_match_button_text(fusion_env):
    from collections import Counter

    from PyQt6.QtGui import QImage

    from jparty.moderator import ModeratorPanel

    game, controller, session, qapp = fusion_env
    panel = ModeratorPanel(game, controller)
    assert game.start_onboarding(list(session.boards))
    panel._refresh()
    qapp.processEvents()

    def dominant_opaque_color(button):
        img = button.icon().pixmap(24, 24).toImage().convertToFormat(
            QImage.Format.Format_RGBA8888
        )
        counts = Counter()
        for y in range(img.height()):
            for x in range(img.width()):
                c = img.pixelColor(x, y)
                if c.alpha() == 255:
                    counts[(c.red(), c.green(), c.blue())] += 1
        return counts.most_common(1)[0][0]

    ink = (16, 16, 20)
    disabled = (0x7A, 0x74, 0x80)
    # First onboarding page: Previous disabled, Next enabled.
    assert not panel._prev_btn.isEnabled() and panel._next_btn.isEnabled()
    assert dominant_opaque_color(panel._prev_btn) == disabled
    assert dominant_opaque_color(panel._next_btn) == ink
    # Next onboarding page: Previous enabled and black like its label text.
    assert game.navigate_stage(1)
    panel._refresh()
    qapp.processEvents()
    assert panel._prev_btn.isEnabled()
    assert dominant_opaque_color(panel._prev_btn) == ink
    # Final stage: Next disabled and gray like its disabled label text.
    assert game.goto_stage("final")
    panel._refresh()
    qapp.processEvents()
    assert not panel._next_btn.isEnabled()
    assert dominant_opaque_color(panel._next_btn) == disabled
    panel.deleteLater()


def test_buzzer_final_question_assets_use_two_stage_flow():
    root = Path(__file__).resolve().parents[1] / "jparty" / "buzzer"
    html = (root / "templates" / "index.html").read_text(encoding="utf-8")
    js = (root / "static" / "buzzer.js").read_text(encoding="utf-8")
    for element_id in (
        "page-fj-wait",
        "page-fj-answer",
        "fj-wager-form",
        "fj-change-wager-button",
        "fj-answer-form",
    ):
        assert f'id="{element_id}"' in html
    for token in (
        "prompt_fj_answer",
        "fj_wager_accepted",
        "handleFJChangeWager",
    ):
        assert token in js
    assert "Change wager" in html
    assert 'type: "fj_wager"' in js
    assert 'type: "fj_answer", answer: answer' in js
    assert "user-scalable=no" not in html
    assert "maximum-scale" not in html
    assert 'aria-label="Final wager 25% of maximum"' in html
    classic_css = (root / "static" / "style.css").read_text(encoding="utf-8")
    assert "--primary: #2a63d6;" in classic_css


def test_buzzer_cue_starts_immediately_and_phone_header_has_no_dash():
    import wave
    from pathlib import Path

    import numpy as np

    root = Path(__file__).resolve().parents[1]
    with wave.open(str(root / "jparty" / "data" / "buzzer.wav"), "rb") as w:
        assert w.getframerate() == 44100
        assert w.getnchannels() == 2 and w.getsampwidth() == 2
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    audio = np.frombuffer(raw, dtype="<i2").reshape(-1, 2).astype(np.float32)
    first_10ms = audio[: int(sr * 0.01)]
    assert float(np.sqrt((first_10ms ** 2).mean())) > 100

    js = (root / "jparty" / "buzzer" / "static" / "buzzer.js").read_text(
        encoding="utf-8"
    )
    assert '"- " + msg.game_started' not in js
    assert '"- " + msg.session' not in js
    assert 'els.sessionLabel.textContent = msg.game_started || "";' in js
    assert 'els.sessionLabel.textContent = msg.session || "";' in js


def test_fusion_disconnected_player_grace_then_drop(fusion_env):
    import time

    from jparty.controller import Device
    from jparty.onboarding import connected_devices

    game, controller, session, qapp = fusion_env
    team = session.teams[0]
    dev = Device("dev-grace", "Alice", "g" * 32, team.id)
    dev.ws = object()
    controller.devices[dev.token] = dev
    assert game.start_game([session.boards[0]])
    welcome = WelcomeScreen(game)
    welcome.set_scale(1.0)
    welcome.show()
    game.devices_changed.emit()
    qapp.processEvents()
    assert welcome.roster._user_labels[(team.id, dev.id)].text() == "Alice"

    # Brief disconnect (phone lock): keep the player visible as offline.
    dev.ws = None
    dev.disconnected_at = time.monotonic()
    game.devices_changed.emit()
    qapp.processEvents()
    label = welcome.roster._user_labels[(team.id, dev.id)]
    assert label.text() == "Alice"
    assert bool(label.property("offline")) is True
    assert label.toolTip() == "offline - reconnecting"
    assert connected_devices(game) == [dev]

    # Still disconnected after the grace period: remove from roster + controller.
    dev.disconnected_at -= 61
    controller.poll_events()
    qapp.processEvents()
    assert dev.token not in controller.devices
    assert (team.id, dev.id) not in welcome.roster._user_labels
    empty = welcome.roster._empty_labels.get(team.id)
    assert empty is not None and empty.text() == "No players yet"
    welcome.close()
    welcome.deleteLater()


def test_fusion_host_played_question_is_greyed_and_replay_confirms(fusion_env):
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtTest import QTest

    from jparty.board_widget import BoardWidget
    from jparty.game import Phase

    game, controller, session, qapp = fusion_env
    board = session.boards[0]
    q = board.categories[0].questions[0]
    host = BoardWidget(game, host=True)
    display = BoardWidget(game, host=False)
    assert game.start_game([board])
    host.load_board(board)
    display.load_board(board)
    qapp.processEvents()

    assert game.select_clue(q)
    qapp.processEvents()
    host.refresh()
    display.refresh()
    qapp.processEvents()
    game.close_question()
    qapp.processEvents()
    host.refresh()
    display.refresh()
    qapp.processEvents()

    assert q._played is True
    hcard = host.card_for_question(q)
    dcard = display.card_for_question(q)
    assert hcard is not None and dcard is not None
    assert hcard.text == str(q.value)
    assert dcard.text == ""
    assert hcard._is_host_played()
    host.resize(900, 700)
    host.show()
    qapp.processEvents()
    QTest.qWait(60)
    assert hcard.label.font().pixelSize() >= 30
    closed_px = hcard.label.font().pixelSize()
    assert (
        hcard.label.palette().color(QPalette.ColorRole.WindowText)
        == QColor(theme.DISABLED)
    )
    assert f"color: {theme.DISABLED};" in hcard.label.styleSheet()

    prompts = []
    host._confirm_replay_question = lambda question: prompts.append(question) or False
    host._on_card_clicked(q)
    assert prompts == [q]
    assert game.current_question is None
    assert q._played is True

    host._confirm_replay_question = lambda question: prompts.append(question) or True
    host._on_card_clicked(q)
    assert prompts == [q, q]
    assert game.current_question is q
    assert game.phase is Phase.PLAYING
    assert q._played is True
    assert controller.buzz_open is True
    host.refresh()
    qapp.processEvents()
    assert hcard.label.styleSheet() == ""

    assert game.current_question is q
    assert "currently open question" in host._replay_confirmation_text(q)
    game.close_question()
    assert game.current_question is None
    assert "currently open question" not in host._replay_confirmation_text(q)
    host.refresh()
    qapp.processEvents()
    QTest.qWait(60)
    assert hcard.text == str(q.value)
    assert hcard.label.font().pixelSize() == closed_px
    host.close()
    host.deleteLater()
    display.deleteLater()
