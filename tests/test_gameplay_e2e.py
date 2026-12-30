"""End-to-end gameplay tests: a whole NoParty game night through real parts.

The tests drive the real offscreen Qt application (``HostWindow``,
``DisplayWindow``, ``Game``, ``QuestionMediaWidget``) together with the real
tornado :class:`BuzzerController` on an ephemeral localhost port and real
WebSocket phone clients. Host actions are performed with ``QTest`` mouse
clicks; phones interact through the documented protocol (join, buzz, wager,
Final Jeopardy submission) and receive the real server responses.

Only the side effects are muted (wave playback, modal dialogs, OS media
key / URL opening).
"""

from __future__ import annotations

import asyncio
import json
import queue
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
)
from tornado.websocket import websocket_connect

from jparty import media as media_mod
from jparty.controller import BuzzerController
from jparty.game import Game, Phase
from jparty.main_display import DisplayWindow, HostWindow
from jparty.media import QuestionMediaWidget, spotify_uri
from jparty.session import load_session
from jparty.welcome_widget import make_qr_pixmap

TESTGAME = Path(__file__).resolve().parents[1] / "sessions" / "testgame"

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _LoopThread:
    """Background asyncio loop for the real tornado WebSocket clients."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="e2e-websocket-loop", daemon=True
        )
        self._thread.start()
        try:
            if not self._ready.wait(timeout=3):
                raise RuntimeError("websocket client loop did not start")
        except BaseException:
            self.close()
            raise

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.call_soon(self._ready.set)
        try:
            self.loop.run_forever()
        finally:
            pending = asyncio.all_tasks(self.loop)
            for task in pending:
                task.cancel()
            if pending:
                self.loop.run_until_complete(
                    asyncio.gather(*pending, return_exceptions=True)
                )
            self.loop.close()

    def run(self, coro, timeout=5.0):
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=timeout)

    def close(self):
        loop = self.loop
        if not loop.is_closed() and loop.is_running():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except RuntimeError:
                pass
        if self._thread.is_alive():
            self._thread.join(timeout=3)
        if (
            not loop.is_closed()
            and not loop.is_running()
            and not self._thread.is_alive()
        ):
            try:
                loop.close()
            except Exception:
                pass


class Phone:
    """One real WebSocket phone, driven from the test thread."""

    def __init__(self, loop_thread: _LoopThread, url: str):
        self.loop_thread = loop_thread
        self.url = url
        self.ws = None
        self._reader_task = None
        self._incoming: queue.Queue = queue.Queue()
        self._closed = False

    def connect(self) -> "Phone":
        async def _open():
            self.ws = await websocket_connect(self.url)
            self._reader_task = asyncio.create_task(self._reader())

        self.loop_thread.run(_open())
        return self

    async def _reader(self):
        try:
            while True:
                raw = await self.ws.read_message()
                if raw is None:
                    break
                self._incoming.put(json.loads(raw))
        except Exception:
            pass
        finally:
            self._closed = True
            self._incoming.put(None)

    def send(self, payload: dict):
        async def _write():
            result = self.ws.write_message(json.dumps(payload))
            if result is not None:
                await result

        self.loop_thread.run(_write())

    def _get(self, timeout):
        item = self._incoming.get(timeout=timeout)
        if item is None:
            self._incoming.put(None)
            raise AssertionError("websocket closed before the expected message")
        return item

    def recv(self, timeout=3.0):
        try:
            return self._get(timeout)
        except queue.Empty:
            raise AssertionError(
                f"timed out waiting for a websocket message (closed={self._closed})"
            ) from None

    def expect(self, mtype: str, timeout=3.0, **fields):
        deadline = time.monotonic() + timeout
        seen = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(
                    f"no {mtype!r} message matching {fields}; saw {seen}"
                )
            msg = self.recv(timeout=remaining)
            seen.append(msg)
            if msg.get("type") == mtype and all(
                msg.get(k) == v for k, v in fields.items()
            ):
                return msg

    def collect(self, duration=0.1):
        msgs = []
        deadline = time.monotonic() + duration
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                item = self._incoming.get(timeout=remaining)
            except queue.Empty:
                break
            if item is None:
                self._incoming.put(None)
                break
            msgs.append(item)
        return msgs

    def drain(self):
        msgs = []
        while True:
            try:
                item = self._incoming.get_nowait()
            except queue.Empty:
                break
            if item is None:
                self._incoming.put(None)
                break
            msgs.append(item)
        return msgs

    def close(self):
        async def _shutdown():
            if self._reader_task is not None:
                self._reader_task.cancel()
            if self.ws is not None:
                try:
                    self.ws.close()
                except Exception:
                    pass
            if self._reader_task is not None:
                try:
                    await asyncio.wait_for(self._reader_task, timeout=0.5)
                except Exception:
                    pass

        try:
            if self.loop_thread.loop.is_running():
                self.loop_thread.run(_shutdown(), timeout=2.0)
        except Exception:
            pass


class Night:
    """A running NoParty host/display pair plus real buzzer server."""

    def __init__(
        self,
        *,
        qapp,
        session,
        controller,
        media,
        game,
        host,
        display,
        poll_timer,
        loop_thread,
        phones,
        sounds,
        media_toggles,
        opened_urls,
        open_plan,
        question_answers,
        reveal_calls,
    ):
        self.qapp = qapp
        self.session = session
        self.controller = controller
        self.media = media
        self.game = game
        self.host = host
        self.display = display
        self.panel = host.moderator
        self.poll_timer = poll_timer
        self.loop_thread = loop_thread
        self.phones: list[Phone] = phones
        self.sounds = sounds
        self.media_toggles = media_toggles
        self.opened_urls = opened_urls
        self.open_plan = open_plan
        self.question_answers = question_answers
        self.reveal_calls = reveal_calls

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.controller.port}/buzzersocket"

    def connect(self) -> Phone:
        phone = Phone(self.loop_thread, self.url)
        self.phones.append(phone)
        return phone.connect()

    def pump(self, duration=0.05):
        deadline = time.monotonic() + duration
        while True:
            self.controller.poll_events()
            self.qapp.processEvents()
            if time.monotonic() >= deadline:
                break
            time.sleep(0.005)
        self.controller.poll_events()
        self.qapp.processEvents()

    def wait_for(self, predicate, timeout=3.0, message="condition"):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.controller.poll_events()
            self.qapp.processEvents()
            if predicate():
                return
            time.sleep(0.01)
        self.controller.poll_events()
        self.qapp.processEvents()
        if not predicate():
            raise AssertionError(f"timed out waiting for {message}")

    def wait_for_timer(self, predicate, timeout=3.0, message="condition"):
        """Wait using only the real Qt event loop / 30ms poll QTimer."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.qapp.processEvents()
            if predicate():
                return
            QTest.qWait(10)
        self.qapp.processEvents()
        if not predicate():
            raise AssertionError(f"timed out waiting for {message}")


@pytest.fixture
def night(qapp, monkeypatch):
    sounds: list[str] = []
    monkeypatch.setattr("jparty.game.play_wave", lambda name, force=False: sounds.append(name))
    monkeypatch.setattr(
        "jparty.board_widget.play_wave", lambda name, force=False: sounds.append(name)
    )
    question_answers: list = []

    def fake_question(*_args, **_kwargs):
        if question_answers:
            return question_answers.pop(0)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", staticmethod(fake_question))

    actions: list[str] = []
    opened: list[str] = []
    open_plan: list[bool] = []

    def fake_send_media_action(action):
        actions.append(action)
        return True

    def fake_open_url(url):
        opened.append(url.toString())
        if open_plan:
            return open_plan.pop(0)
        return True

    monkeypatch.setattr(
        media_mod, "send_media_action", fake_send_media_action
    )
    monkeypatch.setattr(
        media_mod.QDesktopServices, "openUrl", staticmethod(fake_open_url)
    )

    loop_thread = None
    controller = None
    media = None
    game = None
    poll_timer = None
    host = None
    display = None
    night_obj = None
    try:
        session = load_session(TESTGAME)
        loop_thread = _LoopThread()
        controller = BuzzerController(port=free_port())
        media = QuestionMediaWidget()
        game = Game(session, controller, media)

        reveal_calls: list[str] = []
        real_reveal = media.reveal

        def tracked_reveal(answer_text=None):
            reveal_calls.append(
                game.current_question.id if game.current_question else None
            )
            real_reveal()

        media.reveal = tracked_reveal

        poll_timer = controller.make_poll_timer()
        controller.event.connect(game.handle_event)
        controller.start()
        poll_timer.start()

        host = HostWindow(game, controller)
        display = DisplayWindow(game)
        host.resize(1500, 950)
        display.resize(1280, 800)
        host.show()
        display.show()
        qapp.processEvents()

        night_obj = Night(
            qapp=qapp,
            session=session,
            controller=controller,
            media=media,
            game=game,
            host=host,
            display=display,
            poll_timer=poll_timer,
            loop_thread=loop_thread,
            phones=[],
            sounds=sounds,
            media_toggles=actions,
            opened_urls=opened,
            open_plan=open_plan,
            question_answers=question_answers,
            reveal_calls=reveal_calls,
        )
        yield night_obj
    finally:
        phones = list(night_obj.phones) if night_obj is not None else []
        for phone in phones:
            try:
                phone.close()
            except Exception:
                pass
        if poll_timer is not None:
            try:
                poll_timer.stop()
            except Exception:
                pass
        try:
            qapp.processEvents()
        except Exception:
            pass
        if game is not None:
            try:
                game.reset()
            except Exception:
                pass
        if media is not None:
            try:
                media.stop()
            except Exception:
                pass
        if controller is not None:
            try:
                controller.stop()
            except Exception:
                pass
        if loop_thread is not None:
            try:
                loop_thread.close()
            except Exception:
                pass
        for window in (host, display):
            if window is None:
                continue
            try:
                window.close()
            except Exception:
                pass
            try:
                window.deleteLater()
            except Exception:
                pass
        try:
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
        except Exception:
            pass


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def _question(night: Night, qid: str):
    for board in night.session.boards:
        for category in board.categories:
            for q in category.questions:
                if q.id == qid:
                    return q
    raise AssertionError(f"question {qid!r} not found")


def _card_for(host: HostWindow, question):
    board = host.board_widget._board
    for ci, category in enumerate(board.categories):
        for ri, q in enumerate(category.questions):
            if q is question:
                return host.board_widget.question_cards[ci][ri]
    raise AssertionError(f"no board card for question {question.id}")


def _click(widget, qapp, *, visible=False, enabled=True):
    if enabled:
        assert widget.isEnabled(), f"{widget.text() if hasattr(widget, 'text') else widget} is disabled"
    if visible:
        assert widget.isVisible(), f"{widget.text() if hasattr(widget, 'text') else widget} is not visible"
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    qapp.processEvents()


def _goto_final(night):
    panel = night.panel
    game = night.game
    index = panel._stage_combo.findData("final")
    assert index >= 0
    panel._on_stage_combo(index)
    night.qapp.processEvents()
    assert game.phase is Phase.FINAL


def _find_device_row(night: Night, name: str):
    """Return (labels, buttons-by-text) for a device row in the panel."""
    container = night.panel._teams_container
    layout = container.layout()
    if layout is None:
        return None
    for i in range(layout.count()):
        card = layout.itemAt(i).widget()
        if card is None or not isinstance(card, QFrame):
            continue
        card_layout = card.layout()
        if card_layout is None:
            continue
        for j in range(card_layout.count()):
            row = card_layout.itemAt(j).layout()
            if not isinstance(row, QHBoxLayout):
                continue
            labels = []
            buttons = {}
            for k in range(row.count()):
                widget = row.itemAt(k).widget()
                if isinstance(widget, QLabel):
                    labels.append(widget)
                elif isinstance(widget, QPushButton):
                    buttons[widget.text()] = widget
            if "Kick" not in buttons:
                continue
            if any(name in label.text() for label in labels):
                return labels, buttons
    return None


def _device_row(night: Night, name: str):
    row = _find_device_row(night, name)
    if row is None:
        raise AssertionError(f"no panel row for device {name!r}")
    return row


def _has_device_row(night: Night, name: str) -> bool:
    return _find_device_row(night, name) is not None


def _make_captain(night: Night, phone: Phone, token: str, name: str):
    labels, buttons = _device_row(night, name)
    if any(text.startswith("Captain") for text in buttons):
        return
    assert "Make captain" in buttons, buttons
    _click(buttons["Make captain"], night.qapp, visible=True)
    assert night.controller.devices[token].captain is True
    assert phone.expect("captain_changed") == {
        "type": "captain_changed",
        "captain": True,
    }
    night.wait_for(
        lambda: any(
            text.startswith("Captain") for text in _device_row(night, name)[1]
        ),
        message=f"{name} captain button to update",
    )
    labels, _ = _device_row(night, name)
    assert any("captain" in label.text().lower() for label in labels)


def _join(night: Night, phone: Phone, team_id: str, name: str, token=None):
    msg = {
        "type": "join",
        "room_code": night.controller.room_code,
        "team_id": team_id,
        "name": name,
    }
    if token is not None:
        msg["token"] = token
    phone.send(msg)
    return phone.expect("joined")


def _expect_error(phone: Phone, code: str):
    msg = phone.expect("error", code=code)
    assert msg["type"] == "error" and msg["code"] == code
    assert msg.get("message")
    return msg


def _assert_no_text(messages, *texts):
    for msg in messages:
        blob = json.dumps(msg)
        for text in texts:
            assert text not in blob, f"leaked {text!r} in phone output {msg}"


# --------------------------------------------------------------------------
# Full game night
# --------------------------------------------------------------------------


def test_full_game_night_end_to_end(night, monkeypatch):
    from jparty import media as media_mod

    seek_calls = []
    monkeypatch.setattr(media_mod.sys, "platform", "win32")
    monkeypatch.setattr(
        media_mod, "_spotify_identity_sync",
        lambda: ("Old Track", "Old Artist"),
    )
    monkeypatch.setattr(
        media_mod, "start_spotify_seek",
        lambda seconds, before=None, cancel_event=None: seek_calls.append(
            (seconds, before, cancel_event)
        ),
    )
    qapp = night.qapp
    c = night.controller
    game = night.game
    media = night.media
    host = night.host
    display = night.display
    panel = night.panel

    # The real 30ms QTimer must be what pumps controller events in production.
    assert night.poll_timer.isActive()
    assert night.poll_timer.interval() == 30

    # ---- 1) Lobby: teams over WebSocket, join, Start game click ----------
    teams_expected = {
        "alpha": "Alpha Testers",
        "beta": "Beta Buzzers",
        "gamma": "Gamma Gamers",
    }
    assert {t.id: t.name for t in game.session.teams} == teams_expected

    alice = night.connect()
    alice.send({"type": "get_teams", "room_code": c.room_code})
    teams_msg = alice.expect("teams")
    assert teams_msg["room_code"] == c.room_code
    assert [(t["id"], t["name"]) for t in teams_msg["teams"]] == list(
        teams_expected.items()
    )

    joined_a = _join(night, alice, "alpha", "Alice")
    assert joined_a["team"] == {"id": "alpha", "name": "Alpha Testers"}
    assert joined_a["device"]["name"] == "Alice"
    assert joined_a["captain"] is False
    assert joined_a["buzz_open"] is False
    assert joined_a["game_started"] is None
    token_a = joined_a["token"]
    assert len(token_a) == 32

    bob = night.connect()
    joined_b = _join(night, bob, "beta", "Bob")
    assert joined_b["team"] == {"id": "beta", "name": "Beta Buzzers"}
    token_b = joined_b["token"]
    assert len(token_b) == 32 and token_b != token_a

    cara = night.connect()
    joined_c = _join(night, cara, "gamma", "Cara")
    assert joined_c["team"] == {"id": "gamma", "name": "Gamma Gamers"}
    token_c = joined_c["token"]
    assert len(token_c) == 32 and token_c not in (token_a, token_b)

    night.wait_for(lambda: len(c.devices) == 3, message="all three joins processed")
    night.wait_for(lambda: _has_device_row(night, "Alice"), message="panel rows")
    assert _has_device_row(night, "Bob") and _has_device_row(night, "Cara")
    assert set(c.devices) == {token_a, token_b, token_c}
    assert c.devices[token_a].team_id == "alpha"
    assert c.devices[token_b].team_id == "beta"
    assert c.devices[token_c].team_id == "gamma"

    # Lobby display is the welcome/join screen, host is on the setup page.
    assert game.phase is Phase.LOBBY
    assert host.current_page == "setup"
    assert display.current_page == "welcome"
    assert display.welcome.code_label.text() == c.room_code
    assert display.welcome.qr_label.pixmap().isNull() is False
    assert display.welcome.url_label.text() == c.join_urls()[0][1]
    expected_qr = make_qr_pixmap(
        c.join_urls()[0][1], display.welcome._qr_size
    )
    assert (
        display.welcome.qr_label.pixmap().toImage() == expected_qr.toImage()
    ), "welcome QR payload must encode the controller's primary join URL"

    start_btn = host.setup.start_btn
    assert start_btn.isEnabled()
    _click(start_btn, qapp, visible=True)
    assert game.phase is Phase.ONBOARDING
    assert display.current_page == "onboarding"
    assert display.stack.currentWidget() is display.onboarding_pages[0]
    # Step through the onboarding pages via the unified navigator.
    for expected in (1, 2, 3):
        panel._on_stage_step(1)
        qapp.processEvents()
        assert game.onboarding_index == expected
        assert display.stack.currentWidget() is display.onboarding_pages[expected]
    panel._on_stage_step(1)
    qapp.processEvents()
    assert game.phase is Phase.PLAYING
    assert host.current_page == "board"
    assert display.current_page == "board"
    assert game.board_order == list(game.session.boards)
    assert game.current_board.id == "board-1"
    assert game.scores == {"alpha": 0, "beta": 0, "gamma": 0}
    for phone in (alice, bob, cara):
        msg = phone.expect("game_started")
        assert msg["session"] == game.session.name

    expected_scores = {"alpha": 0, "beta": 0, "gamma": 0}

    # ---- 2) Normal clue: buzz, wrong, lockout, rebuzz, correct, close ----
    q1 = _question(night, "b1c1q1")
    assert q1.type == "text" and q1.boost is False and q1.value == 100
    card1 = _card_for(host, q1)
    _click(card1, qapp, visible=True)
    assert game.current_question is q1
    assert display.current_page == "question"
    assert display.question_widget.question_label.text() == q1.question
    assert c.buzz_open is True
    assert game.read_confirmed is False
    assert not panel._read_btn.isHidden() and panel._read_btn.isEnabled()
    assert panel._correct_btn.isEnabled() is False
    assert panel._wrong_btn.isEnabled() is False

    # Early buzz before the reading is confirmed still starts a real answer:
    # the buzzer sounds, the text hides, and the host can judge right away.
    alice.drain()
    alice.send({"type": "buzz"})
    assert alice.expect("buzz_result") == {"type": "buzz_result", "accepted": True}
    night.wait_for(
        lambda: game.pending_buzz is not None and game.buzz_team_id == "alpha",
        message="Alice early buzz to start answering",
    )
    assert game.read_confirmed is False
    assert display.question_widget.question_label.text() == ""
    assert display.question_widget.card._front == ""
    assert panel._correct_btn.isEnabled()
    assert panel._wrong_btn.isEnabled()
    assert not panel._read_btn.isHidden() and panel._read_btn.isEnabled()
    assert night.sounds[-1] == "buzzer.wav"
    assert game.buzz_device_name == "Alice"
    assert game.buzz_device_id == c.devices[token_a].id
    assert c.buzz_open is False
    assert media.paused is True
    assert display.question_widget.status_label.text() == ""

    # Host judges Wrong directly while the question is still unread.
    bob.drain()
    _click(panel._wrong_btn, qapp, visible=True)
    expected_scores["alpha"] -= q1.value
    assert game.scores["alpha"] == -q1.value == expected_scores["alpha"]
    assert game.answer_revealed is False
    assert game.answered is False
    assert game.awaiting_rebuzz is True
    assert game.read_confirmed is False
    assert game.pending_buzz is None
    assert game.last_judgment is False
    assert game.buzz_team_id is None
    assert "alpha" in game.locked_out_team_ids
    assert display.question_widget.question_label.text() == q1.question
    assert display.question_widget.card._front == q1.question
    assert display.question_widget.answer_label.text() == ""
    assert display.question_widget.status_label.property("result") == "wrong"
    assert night.sounds[-1] == "wrong.wav"
    assert c.buzz_open is True
    assert c.allowed_team_ids == {"beta", "gamma"}
    assert alice.expect("answer_result") == {
        "type": "answer_result",
        "correct": False,
        "answer": "",
    }
    night.pump(0.05)
    assert not any(
        m.get("type") == "answer_result" for m in bob.collect(0.08)
    ), "wrong answer result must only go to the answering team"

    # Locked-out team A is rejected with reason "locked".
    alice.send({"type": "buzz"})
    assert alice.expect("buzz_result") == {
        "type": "buzz_result",
        "accepted": False,
        "reason": "locked",
    }
    night.pump(0.03)
    assert game.buzz_team_id is None

    # Team B buzzes early too (reading still not confirmed) and gets to answer.
    bob.send({"type": "buzz"})
    assert bob.expect("buzz_result") == {"type": "buzz_result", "accepted": True}
    night.wait_for(
        lambda: game.pending_buzz is not None and game.buzz_team_id == "beta",
        message="Bob early buzz to start answering",
    )
    assert game.read_confirmed is False
    assert display.question_widget.question_label.text() == ""
    assert display.question_widget.card._front == ""
    assert game.buzz_device_name == "Bob"
    assert game.buzz_device_id == c.devices[token_b].id
    assert c.buzz_open is False
    assert media.paused is True
    assert panel._correct_btn.isEnabled()
    assert panel._wrong_btn.isEnabled()
    assert night.sounds[-1] == "buzzer.wav"

    # Host judges Correct from the moderator panel; the clicked tile only
    # carries media-specific controls (none for this text clue).
    controls = host.board_widget._controls
    assert host.board_widget._control_card is card1
    assert controls.isVisible() is False
    alice.drain()
    _click(panel._correct_btn, qapp, visible=True)
    expected_scores["beta"] += q1.value
    assert game.scores["beta"] == q1.value == expected_scores["beta"]
    assert game.answer_revealed is False
    assert game.answered is True
    assert game.last_judgment is True
    assert game.read_confirmed is True
    assert game.pending_buzz is None
    assert game.buzz_team_id is None
    assert display.question_widget.question_label.text() == q1.question
    assert display.question_widget.card._front == q1.question
    assert display.question_widget.answer_label.text() == ""
    assert display.question_widget.status_label.property("result") == "correct"
    assert night.sounds[-1] == "right.wav"
    assert c.buzz_open is False
    assert bob.expect("answer_result") == {
        "type": "answer_result",
        "correct": True,
        "answer": q1.answer,
    }
    night.pump(0.05)
    assert not any(
        m.get("type") == "answer_result" for m in alice.collect(0.08)
    ), "correct answer result must only go to the answering team"

    # Show answer now reveals the answer after the re-shown question.
    assert panel._reveal_btn.isEnabled()
    assert panel._read_btn.isHidden()
    _click(panel._reveal_btn, qapp, visible=True)
    assert game.answer_revealed is True
    assert q1.answer in display.question_widget.answer_label.text()
    assert not panel._reveal_btn.isEnabled()

    # Close the clue from the moderator panel.
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert display.current_page == "board"
    # Host keeps played questions visible as greyed-out replay targets;
    # the player display strips them completely.
    assert card1.text == str(q1.value)
    display_card1 = display.board_widget.card_for_question(q1)
    assert display_card1 is not None and display_card1.text == ""
    assert q1._played is True
    assert controls.isVisible() is False

    # ---- 3) Boost clue: assign, captain wagers, floor, reveal, judge -----
    _make_captain(night, cara, token_c, "Cara")

    qb = _question(night, "b1c1q3")
    assert qb.type == "text" and qb.boost is True and qb.value == 300
    card_b = _card_for(host, qb)
    for phone in (alice, bob, cara):
        phone.drain()
    _click(card_b, qapp, visible=True)
    assert game.current_question is qb
    assert game.question_visible is False
    assert display.current_page == "question"
    assert display.question_widget.question_label.text() == ""
    assert qb.question not in display.question_widget.question_label.text()
    assert display.question_widget.answer_label.text() == ""
    assert qb.answer not in display.question_widget.answer_label.text()
    assert media.paused is True
    assert media.isHidden() is True
    assert c.buzz_open is False
    assert panel._correct_btn.isEnabled() is False
    assert panel._boost_combo.isVisible()
    assert panel._boost_assign_btn.isEnabled()
    controls = host.board_widget._controls
    assert host.board_widget._control_card is card_b
    assert controls.isVisible() is False
    assert panel._reveal_question_btn.isEnabled() is False
    night.pump(0.03)
    for phone in (alice, bob, cara):
        _assert_no_text(phone.collect(0.02), qb.question, qb.answer)

    # Boost buzzers stay closed before the wager.
    alice.drain()
    alice.send({"type": "buzz"})
    assert alice.expect("buzz_result") == {
        "type": "buzz_result",
        "accepted": False,
        "reason": "closed",
    }

    # Assign via the combo box + Assign boost button.
    combo = panel._boost_combo
    idx = combo.findData("gamma")
    assert idx >= 0
    combo.setCurrentIndex(idx)
    qapp.processEvents()
    _click(panel._boost_assign_btn, qapp, visible=True)
    assert game.boost_team_id == "gamma"
    assert game.active_wager is None
    assert c._wager_team_id == "gamma"
    assert cara.expect("prompt_wager") == {
        "type": "prompt_wager",
        "min": 0,
        "max": 1000,
        "question": "BOOST!",
    }
    night.wait_for(
        lambda: panel._boost_combo.isEnabled() is False,
        message="boost assignment to lock the combo",
    )
    assert game.question_visible is False
    assert panel._reveal_question_btn.isEnabled() is False
    assert controls.isVisible() is False

    # Captain wagers over the real WebSocket; the team gets the floor with
    # no extra buzz.
    wager = 400
    cara.send({"type": "wager", "amount": wager})
    assert cara.expect("wager_accepted") == {
        "type": "wager_accepted",
        "amount": wager,
    }
    night.wait_for(
        lambda: game.buzz_team_id == "gamma",
        message="boost team to receive the floor after wagering",
    )
    assert game.active_wager == wager
    assert game.boost_team_id == "gamma"
    assert game.buzz_device_name == "Cara"
    assert game.buzz_device_id == c.devices[token_c].id
    assert game.answered is False
    assert c.buzz_open is False
    assert media.paused is True
    assert game.question_visible is False
    assert display.question_widget.question_label.text() != qb.question
    assert display.question_widget.answer_label.text() == ""
    assert panel._reveal_question_btn.isEnabled()
    assert controls.isVisible() is False
    assert panel._correct_btn.isEnabled() is False
    night.pump(0.05)
    for phone in (alice, bob, cara):
        _assert_no_text(phone.collect(0.02), qb.question, qb.answer)

    # Host clicks Reveal question in the moderator panel under the clue text.
    _click(panel._reveal_question_btn, qapp, visible=True)
    assert game.boost_question_revealed is True
    assert game.question_visible is True
    assert display.question_widget.question_label.text() == qb.question
    assert media.isHidden() is False
    assert media.paused is False
    assert panel._reveal_question_btn.isHidden() is True
    assert controls.isVisible() is False
    assert panel._correct_btn.isEnabled() and panel._wrong_btn.isEnabled()

    # Host judges Correct from the moderator panel; boost scores the wager.
    _click(panel._correct_btn, qapp, visible=True)
    expected_scores["gamma"] += wager
    assert game.scores["gamma"] == wager == expected_scores["gamma"]
    assert game.answer_revealed is True
    assert game.answered is True
    assert qb.answer in display.question_widget.answer_label.text()
    assert cara.expect("answer_result") == {
        "type": "answer_result",
        "correct": True,
        "answer": qb.answer,
    }
    assert c.buzz_open is False
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert display.current_page == "board"

    # ---- 4) Media effects, audio_video_reveal and missing audio ----------
    qp = _question(night, "b1c2q1")
    assert qp.type == "pixel_image" and qp.boost is False and qp.value == 100
    card_p = _card_for(host, qp)
    _click(card_p, qapp, visible=True)
    assert game.current_question is qp
    assert display.current_page == "question"
    assert media.has_media is True
    assert media._full_pixmap is not None
    assert media.paused is False
    assert media._timer.isActive() is True
    controls = host.board_widget._controls
    assert host.board_widget._control_card is card_p
    assert controls.pause_btn.isVisible() and controls.replay_btn.isVisible()
    assert controls.speed_btn.isVisible()
    assert panel._speed_btn.isVisible()
    _click(controls.speed_btn, qapp, visible=True)
    assert media.effect_speed == 2
    _click(panel._speed_btn, qapp, visible=True)
    assert media.effect_speed == 3
    _click(panel._speed_btn, qapp, visible=True)
    assert media.effect_speed == 1

    night.wait_for(
        lambda: media._effect_elapsed > 0, timeout=1.5, message="effect to tick"
    )
    elapsed_paused = media._effect_elapsed
    _click(controls.pause_btn, qapp, visible=True)
    assert media.paused is True
    assert media._timer.isActive() is False
    assert media._effect_running is True
    assert media._effect_elapsed == elapsed_paused
    night.pump(0.1)
    assert media._effect_elapsed == elapsed_paused, "paused effect must stay frozen"

    # Replay via the clue-tile button resets and restarts the effect.
    _click(controls.replay_btn, qapp, visible=True)
    assert media.paused is False
    assert media._timer.isActive() is True
    assert media._effect_elapsed < elapsed_paused

    # Pause button also resumes when paused.
    _click(controls.pause_btn, qapp, visible=True)
    assert media.paused is True and media._timer.isActive() is False
    _click(controls.pause_btn, qapp, visible=True)
    assert media.paused is False and media._timer.isActive() is True

    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert media._full_pixmap is None
    assert media._timer.isActive() is False
    assert media._image_label.isHidden() is True

    qiv = _question(night, "b1c4q1")
    assert qiv.type == "image_video_reveal" and qiv.value == 100
    card_iv = _card_for(host, qiv)
    _click(card_iv, qapp, visible=True)
    assert game.current_question is qiv
    assert display.current_page == "question"
    assert media._full_pixmap is not None
    assert media._image_label.isHidden() is False
    assert media._video_widget.isHidden() is True
    assert media._video_revealed is False
    assert media.controls_available is False
    assert media._answer_caption.isHidden() is True
    assert panel._pause_btn.isHidden() is True
    assert panel._replay_btn.isHidden() is True
    assert panel._speed_btn.isHidden() is True
    assert panel._stop_btn.isHidden() is True
    assert panel._spotify_btn.isHidden() is True
    assert panel._context_bar.isHidden() is True
    assert display.question_widget.answer_label.text() == ""
    assert panel._read_btn.isHidden() is True

    _click(panel._reveal_btn, qapp, visible=True)
    assert game.answer_revealed is True
    assert panel._read_btn.isHidden() is True
    assert media._video_revealed is True
    assert media._image_label.isHidden() is True
    assert media._video_widget.isHidden() is False
    assert media._answer_caption.isHidden() is False
    assert media._answer_caption.text() == qiv.answer
    assert qiv.answer in display.question_widget.answer_label.text()
    controls = host.board_widget._controls
    assert media.controls_available is True
    assert not panel._context_bar.isHidden()
    assert not panel._pause_btn.isHidden() and panel._pause_btn.isEnabled()
    assert not panel._replay_btn.isHidden() and panel._replay_btn.isEnabled()
    assert not panel._stop_btn.isHidden() and panel._stop_btn.isEnabled()
    assert panel._context_bar.isHidden() is False
    assert panel._spotify_btn.isHidden() is True
    assert host.board_widget._control_card is card_iv
    assert controls.pause_btn.isVisible() and controls.replay_btn.isVisible()
    assert panel._pause_btn.text() == "Pause"
    _click(panel._pause_btn, qapp, visible=True)
    assert media.paused is True
    assert panel._pause_btn.text() == "Resume"
    _click(panel._pause_btn, qapp, visible=True)
    assert media.paused is False
    assert panel._pause_btn.text() == "Pause"
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert media._answer_caption.isHidden() is True
    assert panel._context_bar.isHidden() is True
    assert all(
        button.isHidden()
        for button in (
            panel._read_btn,
            panel._pause_btn,
            panel._replay_btn,
            panel._stop_btn,
            panel._spotify_btn,
        )
    )

    qav = _question(night, "b1c4q4")
    assert qav.type == "audio_video_reveal" and qav.value == 400
    assert qav.boost is False
    card_av = _card_for(host, qav)
    _click(card_av, qapp, visible=True)
    assert game.current_question is qav
    assert display.current_page == "question"
    assert media._video_revealed is False
    assert media._video_widget.isHidden() is True
    assert media.paused is False
    assert c.buzz_open is True
    assert game.read_confirmed is True
    assert panel._read_btn.isHidden() is True
    controls = host.board_widget._controls
    assert host.board_widget._control_card is card_av
    assert controls.pause_btn.isVisible()

    reveals_before = len(night.reveal_calls)
    alice.drain()
    alice.send({"type": "buzz"})
    assert alice.expect("buzz_result") == {"type": "buzz_result", "accepted": True}
    night.wait_for(lambda: game.buzz_team_id == "alpha", message="reveal buzz")
    assert game.pending_buzz is None
    assert media.paused is True
    assert media._video_revealed is False
    assert media._video_widget.isHidden() is True
    assert panel._wrong_btn.isEnabled() is True
    assert panel._read_btn.isHidden() is True
    assert display.question_widget.status_label.text() == ""

    # Wrong from the moderator panel: answer/video stay hidden.
    _click(panel._wrong_btn, qapp, visible=True)
    expected_scores["alpha"] -= qav.value
    assert game.scores["alpha"] == expected_scores["alpha"] == -500
    assert game.answer_revealed is False
    assert game.awaiting_rebuzz is True
    assert media._video_revealed is False
    assert media._video_widget.isHidden() is True
    assert len(night.reveal_calls) == reveals_before
    assert display.question_widget.answer_label.text() == ""
    assert alice.expect("answer_result") == {
        "type": "answer_result",
        "correct": False,
        "answer": "",
    }

    # Show answer reveals the answer and the video (real media.reveal call).
    assert panel._reveal_btn.isEnabled()
    _click(panel._reveal_btn, qapp, visible=True)
    assert game.answer_revealed is True
    assert game.answered is True
    assert c.buzz_open is False
    assert len(night.reveal_calls) == reveals_before + 1
    assert night.reveal_calls[-1] == qav.id
    assert media._video_revealed is True
    assert media._video_widget.isHidden() is False
    assert media._answer_caption.isHidden() is False
    assert media._answer_caption.text() == qav.answer
    assert qav.answer in display.question_widget.answer_label.text()
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None

    # Deliberately missing audio loads with a placeholder, not a crash.
    qmiss = _question(night, "b1c3q3")
    assert qmiss.type == "audio" and qmiss.value == 300
    card_m = _card_for(host, qmiss)
    _click(card_m, qapp, visible=True)
    assert game.current_question is qmiss
    assert display.current_page == "question"
    assert media._image_label.isHidden() is False
    assert "unavailable" in media._image_label.text()
    assert display.question_widget.question_label.text() == qmiss.question
    assert c.buzz_open is True
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None

    # ---- 5) Spotify question: Open in Spotify app + buzz media toggle ----
    qs = _question(night, "b1c5q1")
    assert qs.type == "spotify" and qs.value == 100
    card_s = _card_for(host, qs)
    _click(card_s, qapp, visible=True)
    assert game.current_question is qs
    assert display.current_page == "question"
    assert not hasattr(media, "_spotify_label")
    assert not hasattr(media, "_spotify_button")
    assert not media._visualizer.isHidden()
    assert not panel._spotify_btn.isHidden()
    assert panel._spotify_btn.isEnabled()
    assert panel._pause_btn.isHidden()
    assert panel._replay_btn.isHidden()
    assert panel._stop_btn.isHidden()
    assert night.opened_urls == []
    assert night.media_toggles == []

    expected_uri = "spotify:track:4cOdK2wGLETKBW3PvgPWqT"
    assert spotify_uri(qs.url) == expected_uri
    _click(panel._spotify_btn, qapp, visible=True)
    assert night.opened_urls == [expected_uri]
    assert media._spotify_started is True
    assert media._visualizer._timer.isActive()
    assert night.media_toggles == []
    assert seek_calls and seek_calls[-1][0] == 15

    # If the spotify: protocol handler is unavailable, fall back to https.
    night.open_plan.extend([False, True])
    _click(panel._spotify_btn, qapp, visible=True)
    assert night.opened_urls == [
        expected_uri,
        expected_uri,
        qs.url,
    ]
    assert media._spotify_started is True
    assert game.read_confirmed is True
    assert panel._read_btn.isHidden() is True

    bob.drain()
    bob.send({"type": "buzz"})
    assert bob.expect("buzz_result") == {"type": "buzz_result", "accepted": True}
    night.wait_for(lambda: game.buzz_team_id == "beta", message="Spotify buzz")
    assert media.paused is True
    assert media._spotify_paused is True
    assert night.media_toggles == ["pause"]
    assert "resume" in panel._pause_btn.text().lower()

    # Opening Spotify is blocked while the buzz floor is frozen, and Reset buzz
    # resumes the Spotify session and brings back its open button.
    assert panel._spotify_btn.isHidden()
    opened_before = list(night.opened_urls)
    game.open_spotify()
    assert night.opened_urls == opened_before
    assert not panel._reset_buzz_btn.isHidden()
    _click(panel._reset_buzz_btn, qapp, visible=True)
    assert game.buzz_team_id is None
    assert media.paused is False
    assert media._spotify_paused is False
    assert night.media_toggles == ["pause", "play"]
    assert panel._reset_buzz_btn.isHidden()
    assert not panel._spotify_btn.isHidden()

    # Buzz again and judge Correct normally.
    bob.drain()
    bob.send({"type": "buzz"})
    assert bob.expect("buzz_result") == {"type": "buzz_result", "accepted": True}
    night.wait_for(lambda: game.buzz_team_id == "beta", message="Spotify buzz again")
    assert media.paused is True
    assert media._spotify_paused is True
    assert night.media_toggles == ["pause", "play", "pause"]

    controls = host.board_widget._controls
    assert host.board_widget._control_card is card_s
    assert controls.pause_btn.isVisible()
    assert controls.spotify_btn.isVisible()
    assert not controls.replay_btn.isVisible()
    assert panel._correct_btn.isEnabled()
    _click(panel._correct_btn, qapp, visible=True)
    expected_scores["beta"] += qs.value
    assert game.scores["beta"] == expected_scores["beta"] == 200
    assert game.answer_revealed is True
    assert media.paused is False
    assert media._spotify_paused is False
    assert night.media_toggles == ["pause", "play", "pause", "play"]
    assert qs.answer in display.question_widget.answer_label.text()
    assert bob.expect("answer_result") == {
        "type": "answer_result",
        "correct": True,
        "answer": qs.answer,
    }
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert night.media_toggles == ["pause", "play", "pause", "play", "pause"]

    # ---- 6) Show/Hide join QR, then a clue hides it ----------------------
    assert game.current_question is None
    assert panel._qr_btn.isEnabled()
    _click(panel._qr_btn, qapp, visible=True)
    assert game.join_screen_requested is True
    assert display.current_page == "welcome"
    assert display.welcome.qr_label.pixmap().isNull() is False
    qr_image = make_qr_pixmap(c.join_urls()[0][1], display.welcome._qr_size)
    assert (
        display.welcome.qr_label.pixmap().toImage() == qr_image.toImage()
    ), "re-shown join QR must encode the primary join URL"
    assert display.welcome.code_label.text() == c.room_code
    assert panel._qr_btn.text() == "Hide join QR"

    # Toggle the join screen off again from the panel.
    _click(panel._qr_btn, qapp, visible=True)
    assert game.join_screen_requested is False
    assert display.current_page == "board"
    assert panel._qr_btn.text() == "Show join QR"
    assert panel._qr_btn.isEnabled()

    # Show it once more; selecting a clue must still hide it automatically.
    _click(panel._qr_btn, qapp, visible=True)
    assert game.join_screen_requested is True
    assert display.current_page == "welcome"
    assert panel._qr_btn.text() == "Hide join QR"

    qimg = _question(night, "b1c1q4")
    assert qimg.type == "image" and qimg.boost is False and qimg.value == 400
    card_img = _card_for(host, qimg)
    _click(card_img, qapp, visible=True)
    assert game.current_question is qimg
    assert game.join_screen_requested is False
    assert display.current_page == "question"
    assert panel._qr_btn.isEnabled() is False
    assert media._full_pixmap is not None
    assert media._image_label.isHidden() is False
    assert display.question_widget.question_label.text() == qimg.question
    controls = host.board_widget._controls
    assert host.board_widget._control_card is card_img
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert display.current_page == "board"
    assert panel._qr_btn.isEnabled() is True

    # ---- 7) Kick + rejoin with the old token = fresh device --------------
    assert c.devices[token_c].captain is True
    old_dev = c.devices[token_c]
    old_token = token_c
    _, buttons = _device_row(night, "Cara")
    assert "Kick" in buttons
    _click(buttons["Kick"], qapp, visible=True)
    kicked = cara.expect("kicked")
    assert kicked["type"] == "kicked" and kicked.get("reason")
    assert old_dev.kicked is True
    assert old_token not in c.devices
    night.wait_for(lambda: len(c.devices) == 2, message="kick to update registry")
    night.wait_for(
        lambda: not _has_device_row(night, "Cara"),
        message="kicked device row to disappear",
    )
    assert c.devices[token_a].ws is not None
    assert c.devices[token_b].ws is not None

    # The same old token joins again as a fresh, non-captain device.
    cara2 = night.connect()
    joined2 = _join(night, cara2, "gamma", "Cara", token=old_token)
    new_token = joined2["token"]
    assert new_token != old_token and len(new_token) == 32
    assert joined2["device"]["name"] == "Cara"
    assert joined2["team"] == {"id": "gamma", "name": "Gamma Gamers"}
    assert joined2["captain"] is False
    assert joined2["game_started"] == game.session.name
    assert joined2["buzz_open"] is False
    assert old_token not in c.devices
    assert new_token in c.devices
    new_dev = c.devices[new_token]
    assert new_dev.id != old_dev.id
    assert new_dev.name == "Cara"
    assert new_dev.team_id == "gamma"
    assert new_dev.kicked is False
    assert new_dev.ws is not None
    assert len(c.devices) == 3
    night.wait_for(
        lambda: _has_device_row(night, "Cara"), message="rejoined device row"
    )
    labels, buttons = _device_row(night, "Cara")
    assert "Make captain" in buttons
    assert any(label.toolTip() == "online" for label in labels)

    # ---- 8) Final Jeopardy: submissions, review, finished page -----------
    assert expected_scores == {"alpha": -500, "beta": 200, "gamma": 400}
    assert game.scores == expected_scores

    _make_captain(night, alice, token_a, "Alice")
    _make_captain(night, bob, token_b, "Bob")
    _make_captain(night, cara2, new_token, "Cara")

    finished_payloads = []
    game.game_finished.connect(finished_payloads.append)

    alice.drain()
    bob.drain()
    cara2.drain()
    assert panel._stage_combo.findData("final") >= 0

    # Jump to Final Question through the unified stage navigator.
    _goto_final(night)
    assert game.phase is Phase.FINAL
    assert game._review_started is False
    assert game.final_question_revealed is False
    assert display.current_page == "final"
    fd = display.final_display
    assert fd.stack.currentWidget() is fd.page_submit
    assert fd.category_label.text() == ""
    assert fd.submit_card._front == game.session.final_jeopardy.category.upper()
    assert fd.submissions_label.text() == "0 / 3 wagered"
    assert panel._next_btn.isEnabled() is False
    assert panel._start_review_btn.isVisible() is False
    assert panel._show_final_question_btn.isVisible() is True
    assert panel._show_final_question_btn.isEnabled() is False
    assert panel._clue_text.isHidden()
    assert panel._answer_label.isHidden()

    # Per-team caps: negative team up to 1000, others up to their score.
    assert alice.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 1000}
    assert bob.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 200}
    assert cara2.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 400}

    # Wagers are editable until the host reveals the question.
    alice.send({"type": "fj_wager", "wager": 900})
    assert alice.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 900,
    }
    alice.send({"type": "fj_wager", "wager": 1000})
    assert alice.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 1000,
    }
    bob.send({"type": "fj_wager", "wager": 200})
    assert bob.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 200,
    }
    cara2.send({"type": "fj_wager", "wager": 400})
    assert cara2.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 400,
    }
    night.wait_for(
        lambda: len(game.fj_wagers) == 3, message="FJ wagers processed"
    )
    assert game.fj_wagers == {"alpha": 1000, "beta": 200, "gamma": 400}
    assert "3 / 3" in fd.submissions_label.text()
    assert panel._show_final_question_btn.isEnabled() is True

    _click(panel._show_final_question_btn, qapp, visible=True)
    assert game.final_question_revealed is True
    assert fd.submit_card._front == game.session.final_jeopardy.question
    assert fd.category_label.text() == game.session.final_jeopardy.category.upper()
    assert fd.submissions_label.text() == "0 / 3 answered"
    assert panel._clue_text.text() == game.session.final_jeopardy.question
    assert alice.expect("prompt_fj_answer") == {
        "type": "prompt_fj_answer",
        "wager": 1000,
    }
    assert bob.expect("prompt_fj_answer") == {
        "type": "prompt_fj_answer",
        "wager": 200,
    }
    assert cara2.expect("prompt_fj_answer") == {
        "type": "prompt_fj_answer",
        "wager": 400,
    }

    alice.send({"type": "fj_answer", "answer": "Final Jeopardy"})
    assert alice.expect("fj_accepted") == {"type": "fj_accepted"}
    bob.send({"type": "fj_answer", "answer": "Final Jeopardy"})
    assert bob.expect("fj_accepted") == {"type": "fj_accepted"}
    cara2.send({"type": "fj_answer", "answer": "Wrong guess"})
    assert cara2.expect("fj_accepted") == {"type": "fj_accepted"}
    night.wait_for(
        lambda: len(game.fj_submissions) == 3, message="FJ submissions processed"
    )
    assert game.fj_submissions == {
        "alpha": {"wager": 1000, "answer": "Final Jeopardy"},
        "beta": {"wager": 200, "answer": "Final Jeopardy"},
        "gamma": {"wager": 400, "answer": "Wrong guess"},
    }
    assert "3 / 3" in fd.submissions_label.text()

    _click(panel._start_review_btn, qapp, visible=True)
    assert game._review_started is True
    assert game.fj_order == ["alpha", "beta", "gamma"]
    assert game.fj_review_index == 0
    assert display.current_page == "final"
    assert fd.stack.currentWidget() is fd.page_review
    assert fd.review_progress.text() == "Team 1 of 3"
    assert fd.review_team_label.text() == "Alpha Testers"
    assert "1000" in fd.review_wager_label.text()
    assert "-500" in fd.review_wager_label.text()
    assert fd.review_card._front == "Final Jeopardy"
    assert "Waiting" in fd.verdict_label.text()
    assert panel._start_review_btn.isVisible() is False
    assert panel._fj_correct_btn.isEnabled() and panel._fj_wrong_btn.isEnabled()
    assert panel._fj_next_btn.isEnabled() is False
    assert "[1/3] Alpha Testers" in panel._fj_info.text()

    # Team 1 (Alpha): Correct, then Next team.
    _click(panel._fj_correct_btn, qapp, visible=True)
    expected_scores["alpha"] += 1000
    assert game.scores["alpha"] == expected_scores["alpha"] == 500
    assert fd.verdict_label.property("result") == "correct"
    assert "Correct" in fd.verdict_label.text()
    assert panel._fj_next_btn.isEnabled() is True
    assert panel._fj_correct_btn.isEnabled() is False
    _click(panel._fj_next_btn, qapp, visible=True)
    assert game.fj_review_index == 1
    assert fd.review_progress.text() == "Team 2 of 3"
    assert fd.review_team_label.text() == "Beta Buzzers"
    assert "200" in fd.review_wager_label.text()
    assert fd.review_card._front == "Final Jeopardy"
    assert "Waiting" in fd.verdict_label.text()
    assert panel._fj_next_btn.isEnabled() is False
    assert panel._fj_correct_btn.isEnabled() is True

    # Team 2 (Beta): Correct, then Next team.
    _click(panel._fj_correct_btn, qapp, visible=True)
    expected_scores["beta"] += 200
    assert game.scores["beta"] == expected_scores["beta"] == 400
    assert fd.verdict_label.property("result") == "correct"
    _click(panel._fj_next_btn, qapp, visible=True)
    assert game.fj_review_index == 2
    assert fd.review_progress.text() == "Team 3 of 3"
    assert fd.review_team_label.text() == "Gamma Gamers"
    assert "400" in fd.review_wager_label.text()
    assert fd.review_card._front == "Wrong guess"
    assert "Waiting" in fd.verdict_label.text()

    # Team 3 (Gamma): Wrong, then Next team finishes the game.
    _click(panel._fj_wrong_btn, qapp, visible=True)
    expected_scores["gamma"] -= 400
    assert game.scores["gamma"] == expected_scores["gamma"] == 0
    assert fd.verdict_label.property("result") == "wrong"
    assert "Wrong" in fd.verdict_label.text()
    assert panel._fj_next_btn.isEnabled() is True
    _click(panel._fj_next_btn, qapp, visible=True)

    assert game.phase is Phase.FINISHED
    assert game.scores == expected_scores == {"alpha": 500, "beta": 400, "gamma": 0}
    assert finished_payloads and finished_payloads[-1]["winners"] == ["alpha"]
    assert finished_payloads[-1]["tie"] is False
    assert display.current_page == "final"
    assert fd.stack.currentWidget() is fd.page_finished
    assert fd.finish_title.text() == "WINNER!"
    assert fd.finish_winners.text() == "Alpha Testers"
    standings = fd.finish_standings.text()
    assert "Alpha Testers" in standings and "500" in standings
    assert "Beta Buzzers" in standings and "400" in standings
    assert "Gamma Gamers" in standings and "0" in standings
    assert "Winner" in panel._fj_info.text()
    assert "Alpha Testers" in panel._fj_info.text()
    assert panel._fj_next_btn.isVisible() is False
    assert panel._stage_combo.isEnabled() is False
    assert panel._next_btn.isEnabled() is False


def test_qtimer_poll_delivers_events_without_manual_poll(night):
    """Production relies on the 30ms QTimer to drain controller events."""
    qapp = night.qapp
    c = night.controller
    game = night.game
    host = night.host
    panel = night.panel

    assert night.poll_timer.isActive()
    assert night.poll_timer.interval() == 30

    alice = night.connect()
    bob = night.connect()
    _join(night, alice, "alpha", "Alice")
    _join(night, bob, "beta", "Bob")
    night.wait_for_timer(
        lambda: len(c.devices) == 2, message="QTimer to deliver join events"
    )
    night.wait_for_timer(
        lambda: _has_device_row(night, "Alice") and _has_device_row(night, "Bob"),
        message="panel rows from the poll timer",
    )

    _click(host.setup.start_btn, qapp, visible=True)
    assert game.phase is Phase.ONBOARDING
    assert game.finish_onboarding()
    qapp.processEvents()
    assert game.phase is Phase.PLAYING
    for phone in (alice, bob):
        phone.expect("game_started")

    q1 = _question(night, "b1c1q1")
    _click(_card_for(host, q1), qapp, visible=True)
    _click(panel._read_btn, qapp, visible=True)
    alice.send({"type": "buzz"})
    assert alice.expect("buzz_result") == {"type": "buzz_result", "accepted": True}
    night.wait_for_timer(
        lambda: game.buzz_team_id == "alpha", message="QTimer to deliver buzz event"
    )
    assert game.buzz_device_name == "Alice"
    assert c.buzz_open is False

    _click(panel._wrong_btn, qapp, visible=True)
    assert game.scores["alpha"] == -q1.value
    assert night.sounds[-1] == "wrong.wav"


def test_boost_wrong_wager_deducts_via_panel_controls(night):
    qapp = night.qapp
    c = night.controller
    game = night.game
    host = night.host
    display = night.display
    panel = night.panel

    cara = night.connect()
    joined = _join(night, cara, "gamma", "Cara")
    token = joined["token"]
    night.wait_for(lambda: len(c.devices) == 1, message="Cara join processed")
    night.wait_for(lambda: _has_device_row(night, "Cara"), message="Cara panel row")
    _make_captain(night, cara, token, "Cara")

    _click(host.setup.start_btn, qapp, visible=True)
    assert game.phase is Phase.ONBOARDING
    assert game.finish_onboarding()
    qapp.processEvents()
    assert game.phase is Phase.PLAYING
    cara.expect("game_started")

    qb = _question(night, "b1c1q3")
    assert qb.boost is True and qb.value == 300
    _click(_card_for(host, qb), qapp, visible=True)
    assert game.current_question is qb
    assert game.question_visible is False
    assert display.question_widget.question_label.text() != qb.question
    assert display.question_widget.answer_label.text() == ""
    assert qb.answer not in display.question_widget.answer_label.text()

    combo = night.panel._boost_combo
    idx = combo.findData("gamma")
    assert idx >= 0
    combo.setCurrentIndex(idx)
    qapp.processEvents()
    _click(night.panel._boost_assign_btn, qapp, visible=True)
    assert cara.expect("prompt_wager") == {
        "type": "prompt_wager",
        "min": 0,
        "max": 1000,
        "question": "BOOST!",
    }
    night.wait_for(
        lambda: night.panel._boost_combo.isEnabled() is False,
        message="boost combo lock",
    )

    wager = 250
    cara.send({"type": "wager", "amount": wager})
    assert cara.expect("wager_accepted") == {
        "type": "wager_accepted",
        "amount": wager,
    }
    night.wait_for(
        lambda: game.buzz_team_id == "gamma", message="boost floor after wager"
    )
    assert game.active_wager == wager
    assert game.scores["gamma"] == 0
    assert display.question_widget.answer_label.text() == ""

    controls = host.board_widget._controls
    assert controls.isVisible() is False
    assert panel._reveal_question_btn.isEnabled()
    _click(panel._reveal_question_btn, qapp, visible=True)
    assert game.boost_question_revealed is True
    assert game.question_visible is True
    assert qb.question in display.question_widget.question_label.text()
    assert display.question_widget.answer_label.text() == ""
    assert qb.answer not in display.question_widget.answer_label.text()

    # Wrong on a boost deducts the wager, locks the floor and keeps the answer
    # hidden until the host explicitly shows it.
    _click(panel._wrong_btn, qapp, visible=True)
    assert game.scores["gamma"] == -wager
    assert game.answer_revealed is False
    assert game.answered is True
    assert game.awaiting_rebuzz is False
    assert game.last_judgment is False
    assert game.buzz_team_id is None
    assert "gamma" in game.locked_out_team_ids
    assert c.buzz_open is False
    assert display.question_widget.answer_label.text() == ""
    assert display.question_widget.status_label.property("result") == "wrong"
    assert night.sounds[-1] == "wrong.wav"
    assert cara.expect("answer_result") == {
        "type": "answer_result",
        "correct": False,
        "answer": "",
    }

    assert panel._reveal_btn.isEnabled()
    _click(panel._reveal_btn, qapp, visible=True)
    assert game.answer_revealed is True
    assert qb.answer in display.question_widget.answer_label.text()
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None


def test_all_teams_locked_out_after_wrong_answers(night):
    qapp = night.qapp
    c = night.controller
    game = night.game
    host = night.host
    display = night.display
    panel = night.panel

    phones = {}
    for team_id, name in (
        ("alpha", "Alice"),
        ("beta", "Bob"),
        ("gamma", "Cara"),
    ):
        phone = night.connect()
        _join(night, phone, team_id, name)
        phones[team_id] = phone
    night.wait_for(lambda: len(c.devices) == 3, message="all joins processed")
    night.wait_for(
        lambda: all(
            _has_device_row(night, n) for n in ("Alice", "Bob", "Cara")
        ),
        message="all device rows",
    )
    _click(host.setup.start_btn, qapp, visible=True)
    assert game.phase is Phase.ONBOARDING
    assert game.finish_onboarding()
    qapp.processEvents()
    assert game.phase is Phase.PLAYING
    for phone in phones.values():
        phone.expect("game_started")

    q1 = _question(night, "b1c1q1")
    _click(_card_for(host, q1), qapp, visible=True)
    assert game.current_question is q1
    assert c.buzz_open is True
    _click(panel._read_btn, qapp, visible=True)

    controls = host.board_widget._controls
    locked = set()
    for i, team_id in enumerate(("alpha", "beta", "gamma")):
        phone = phones[team_id]
        phone.drain()
        phone.send({"type": "buzz"})
        assert phone.expect("buzz_result") == {
            "type": "buzz_result",
            "accepted": True,
        }
        night.wait_for(
            lambda tid=team_id: game.buzz_team_id == tid,
            message=f"{team_id} buzz delivery",
        )
        # Wrong always comes from the moderator panel under the clue text.
        _click(panel._wrong_btn, qapp, visible=True)
        locked.add(team_id)
        assert game.locked_out_team_ids == locked
        assert game.scores[team_id] == -q1.value
        assert game.answer_revealed is False
        assert display.question_widget.answer_label.text() == ""
        assert night.sounds[-1] == "wrong.wav"
        assert phone.expect("answer_result") == {
            "type": "answer_result",
            "correct": False,
            "answer": "",
        }
        if i < 2:
            assert game.answered is False
            assert game.awaiting_rebuzz is True
            assert c.buzz_open is True
            assert game.buzz_team_id is None
        else:
            assert game.answered is True
            assert game.awaiting_rebuzz is False
            assert c.buzz_open is False
            assert game.last_judgment is False
            assert game.buzz_team_id is None

    assert locked == {"alpha", "beta", "gamma"}
    assert c.buzz_open is False
    assert game.answer_revealed is False
    assert display.question_widget.answer_label.text() == ""

    # Every buzzer is closed once all three teams answered wrong.
    alice = phones["alpha"]
    alice.drain()
    alice.send({"type": "buzz"})
    assert alice.expect("buzz_result") == {
        "type": "buzz_result",
        "accepted": False,
        "reason": "closed",
    }
    night.pump(0.03)
    assert game.buzz_team_id is None

    assert panel._reveal_btn.isEnabled()
    _click(panel._reveal_btn, qapp, visible=True)
    assert game.answer_revealed is True
    assert game.answered is True
    assert c.buzz_open is False
    assert q1.answer in display.question_widget.answer_label.text()
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None


def test_invalid_wager_and_fj_prompt_errors(night):
    qapp = night.qapp
    c = night.controller
    game = night.game
    host = night.host
    display = night.display
    panel = night.panel

    alice = night.connect()
    joined_a = _join(night, alice, "alpha", "Alice")
    bob = night.connect()
    joined_b = _join(night, bob, "beta", "Bob")
    cara = night.connect()
    joined_c = _join(night, cara, "gamma", "Cara")
    night.wait_for(lambda: len(c.devices) == 3, message="joins processed")
    night.wait_for(
        lambda: all(
            _has_device_row(night, n) for n in ("Alice", "Bob", "Cara")
        ),
        message="device rows",
    )
    _click(host.setup.start_btn, qapp, visible=True)
    assert game.phase is Phase.ONBOARDING
    assert game.finish_onboarding()
    qapp.processEvents()
    assert game.phase is Phase.PLAYING
    for phone in (alice, bob, cara):
        phone.expect("game_started")

    # Bob and Cara are captains; Alice (non-captain) stays with Alpha.
    _make_captain(night, bob, joined_b["token"], "Bob")
    _make_captain(night, cara, joined_c["token"], "Cara")
    assert joined_a["token"] in c.devices and c.devices[joined_a["token"]].captain is False

    qb = _question(night, "b1c1q3")
    _click(_card_for(host, qb), qapp, visible=True)
    combo = panel._boost_combo
    idx = combo.findData("gamma")
    assert idx >= 0
    combo.setCurrentIndex(idx)
    qapp.processEvents()
    _click(panel._boost_assign_btn, qapp, visible=True)
    assert cara.expect("prompt_wager")["type"] == "prompt_wager"
    night.wait_for(
        lambda: panel._boost_combo.isEnabled() is False,
        message="boost assignment lock",
    )
    for phone in (alice, bob, cara):
        phone.drain()

    wager_round = c.wager_round

    def assert_boost_unchanged():
        assert game.boost_team_id == "gamma"
        assert game.active_wager is None
        assert game.buzz_team_id is None
        assert game.buzz_device_id is None
        assert game.answered is False
        assert game.scores == {"alpha": 0, "beta": 0, "gamma": 0}
        assert c._wager_team_id == "gamma"
        assert c._wager_accepted_round is None
        assert c.wager_round == wager_round

    # Non-captain wager.
    alice.send({"type": "wager", "amount": 100})
    _expect_error(alice, "not_captain")
    night.pump(0.03)
    assert_boost_unchanged()

    # Captain of a different (stray) team.
    bob.send({"type": "wager", "amount": 100})
    _expect_error(bob, "no_prompt")
    night.pump(0.03)
    assert_boost_unchanged()

    # Out-of-range wagers (too high / negative) leave the prompt open.
    for bad_amount in (1001, -1):
        cara.send({"type": "wager", "amount": bad_amount})
        _expect_error(cara, "bad_wager")
        night.pump(0.03)
        assert_boost_unchanged()

    # The valid wager still succeeds, proving earlier errors changed nothing.
    cara.send({"type": "wager", "amount": 300})
    assert cara.expect("wager_accepted") == {
        "type": "wager_accepted",
        "amount": 300,
    }
    night.wait_for(
        lambda: game.buzz_team_id == "gamma", message="valid boost wager accepted"
    )
    assert game.active_wager == 300
    assert game.scores == {"alpha": 0, "beta": 0, "gamma": 0}
    assert c._wager_team_id is None
    _click(panel._close_btn, qapp, visible=True)
    assert game.current_question is None
    assert game.phase is Phase.PLAYING

    for phone in (alice, bob, cara):
        phone.drain()
    _goto_final(night)
    assert bob.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 0}
    assert cara.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 0}
    night.pump(0.03)
    assert not any(
        m.get("type") == "prompt_fj" for m in alice.collect(0.05)
    ), "non-captain must not get a prompt_fj"

    def assert_fj_unchanged(expected=None):
        assert game.fj_wagers == (expected or {})
        assert game.fj_submissions == {}
        assert game.phase is Phase.FINAL
        assert game._review_started is False
        assert game.final_question_revealed is False
        assert game.scores == {"alpha": 0, "beta": 0, "gamma": 0}
        assert c._fj_stage == "wager"
        assert c._fj_open is True

    assert_fj_unchanged()

    # Non-captain FJ wager.
    alice.send({"type": "fj_wager", "wager": 0})
    _expect_error(alice, "not_captain")
    night.pump(0.03)
    assert_fj_unchanged()

    # Over-cap FJ wager (Beta's cap is 0).
    bob.send({"type": "fj_wager", "wager": 1})
    _expect_error(bob, "bad_wager")
    night.pump(0.03)
    assert_fj_unchanged()

    # Answers are rejected before the question is revealed.
    bob.send({"type": "fj_answer", "answer": "Too early"})
    _expect_error(bob, "no_prompt")
    night.pump(0.03)
    assert_fj_unchanged()

    # First valid wager is accepted and can still be changed.
    bob.send({"type": "fj_wager", "wager": 0})
    assert bob.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 0,
    }
    night.wait_for(
        lambda: "beta" in game.fj_wagers,
        message="valid FJ wager processed",
    )
    assert_fj_unchanged({"beta": 0})
    assert "1 / 3" in display.final_display.submissions_label.text()
    bob.send({"type": "fj_wager", "wager": 0})
    assert bob.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 0,
    }

    # Promote Alice too so every team can complete wagering, then reveal.
    _make_captain(night, alice, joined_a["token"], "Alice")
    assert alice.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 0}
    alice.send({"type": "fj_wager", "wager": 0})
    assert alice.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 0,
    }
    cara.send({"type": "fj_wager", "wager": 0})
    assert cara.expect("fj_wager_accepted") == {
        "type": "fj_wager_accepted",
        "wager": 0,
    }
    night.wait_for(
        lambda: len(game.fj_wagers) == 3, message="all FJ wagers processed"
    )
    assert game.fj_wagers == {"alpha": 0, "beta": 0, "gamma": 0}
    assert panel._show_final_question_btn.isEnabled() is True

    _click(panel._show_final_question_btn, qapp, visible=True)
    assert game.final_question_revealed is True
    for phone in (alice, bob, cara):
        assert phone.expect("prompt_fj_answer") == {
            "type": "prompt_fj_answer",
            "wager": 0,
        }
    assert "0 / 3" in display.final_display.submissions_label.text()

    # Invalid answer length/blank rejected, valid answer accepted once.
    bob.send({"type": "fj_answer", "answer": " "})
    _expect_error(bob, "bad_answer")
    night.pump(0.03)
    assert game.fj_submissions == {}
    bob.send({"type": "fj_answer", "answer": "Right"})
    assert bob.expect("fj_accepted") == {"type": "fj_accepted"}
    night.wait_for(
        lambda: "beta" in game.fj_submissions,
        message="valid FJ answer processed",
    )
    assert game.fj_submissions == {"beta": {"wager": 0, "answer": "Right"}}
    assert "1 / 3" in display.final_display.submissions_label.text()

    # Duplicate answer is rejected without overwriting it.
    bob.send({"type": "fj_answer", "answer": "Duplicate"})
    _expect_error(bob, "duplicate")
    night.pump(0.05)
    assert game.fj_submissions == {"beta": {"wager": 0, "answer": "Right"}}
    assert game.fj_submissions["beta"]["answer"] == "Right"
    assert "1 / 3" in display.final_display.submissions_label.text()


def test_final_jeopardy_tie_page(night):
    """Zero scores / zero wagers finish with the display's tie page."""
    qapp = night.qapp
    c = night.controller
    game = night.game
    host = night.host
    display = night.display
    panel = night.panel

    alice = night.connect()
    joined_a = _join(night, alice, "alpha", "Alice")
    bob = night.connect()
    joined_b = _join(night, bob, "beta", "Bob")
    cara = night.connect()
    joined_c = _join(night, cara, "gamma", "Cara")
    tokens = {
        "Alice": joined_a["token"],
        "Bob": joined_b["token"],
        "Cara": joined_c["token"],
    }
    night.wait_for(lambda: len(c.devices) == 3, message="joins processed")
    night.wait_for(lambda: _has_device_row(night, "Cara"), message="panel rows")

    _click(host.setup.start_btn, qapp, visible=True)
    assert game.phase is Phase.ONBOARDING
    assert game.finish_onboarding()
    qapp.processEvents()
    assert game.phase is Phase.PLAYING
    for phone in (alice, bob, cara):
        phone.expect("game_started")

    _make_captain(night, alice, tokens["Alice"], "Alice")
    _make_captain(night, bob, tokens["Bob"], "Bob")
    _make_captain(night, cara, tokens["Cara"], "Cara")

    _goto_final(night)
    assert alice.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 0}
    assert bob.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 0}
    assert cara.expect("prompt_fj") == {"type": "prompt_fj", "max_wager": 0}

    for phone in (alice, bob, cara):
        phone.send({"type": "fj_wager", "wager": 0})
        assert phone.expect("fj_wager_accepted") == {
            "type": "fj_wager_accepted",
            "wager": 0,
        }
    night.wait_for(
        lambda: len(game.fj_wagers) == 3, message="FJ wagers processed"
    )
    _click(panel._show_final_question_btn, qapp, visible=True)
    for phone in (alice, bob, cara):
        assert phone.expect("prompt_fj_answer") == {
            "type": "prompt_fj_answer",
            "wager": 0,
        }

    for phone, answer in (
        (alice, "yes"),
        (bob, "no"),
        (cara, "yes"),
    ):
        phone.send({"type": "fj_answer", "answer": answer})
        assert phone.expect("fj_accepted") == {"type": "fj_accepted"}
    night.wait_for(
        lambda: len(game.fj_submissions) == 3, message="FJ submissions processed"
    )

    _click(panel._start_review_btn, qapp, visible=True)
    assert game.fj_order == ["alpha", "beta", "gamma"]
    _click(panel._fj_correct_btn, qapp, visible=True)
    _click(panel._fj_next_btn, qapp, visible=True)
    _click(panel._fj_wrong_btn, qapp, visible=True)
    _click(panel._fj_next_btn, qapp, visible=True)
    _click(panel._fj_correct_btn, qapp, visible=True)
    _click(panel._fj_next_btn, qapp, visible=True)

    assert game.phase is Phase.FINISHED
    assert game.scores == {"alpha": 0, "beta": 0, "gamma": 0}
    fd = display.final_display
    assert fd.stack.currentWidget() is fd.page_finished
    assert fd.finish_title.text() == "IT'S A TIE!"
    winners = fd.finish_winners.text()
    assert "Alpha Testers" in winners
    assert "Beta Buzzers" in winners
    assert "Gamma Gamers" in winners
    standings = fd.finish_standings.text()
    for team_name in ("Alpha Testers", "Beta Buzzers", "Gamma Gamers"):
        assert team_name in standings
    info = panel._fj_info.text().lower()
    assert "tie" in info
    for team_name in ("Alpha Testers", "Beta Buzzers", "Gamma Gamers"):
        assert team_name in panel._fj_info.text()
