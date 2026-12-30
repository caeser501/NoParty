"""Integration tests for the protocol-v2 buzzer server (:mod:`jparty.controller`).

Starts the real tornado server in its background thread on a free localhost
port and talks to it with real WebSocket clients, asserting the wire contract
documented in ``docs/buzzer-protocol.md``.
"""

from __future__ import annotations

import asyncio
import json
import socket
import sys
import time
from pathlib import Path

import pytest
from tornado.websocket import websocket_connect

from jparty.controller import BuzzerController
from jparty.session import load_session

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Harness:
    """Owns a running controller plus an event recorder on the Qt side."""

    def __init__(self, qapp):
        self.session = load_session(SAMPLE_SESSION)
        self.port = free_port()
        self.controller = BuzzerController(port=self.port)
        self.controller.set_teams(self.session.teams)
        self.events: list[tuple[str, dict]] = []
        self.controller.event.connect(
            lambda kind, payload: self.events.append((kind, payload))
        )
        self.controller.start()
        deadline = time.time() + 5
        while time.time() < deadline:
            loop = getattr(self.controller, "_loop", None)
            server = getattr(self.controller, "_server", None)
            if loop is not None and server is not None and loop.is_running():
                break
            time.sleep(0.01)
        else:
            raise RuntimeError("buzzer server did not start in time")

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}/buzzersocket"

    def poll(self) -> None:
        # give the server thread a moment to enqueue the event
        time.sleep(0.03)
        self.controller.poll_events()

    def events_of(self, kind: str) -> list[dict]:
        self.poll()
        return [payload for k, payload in self.events if k == kind]

    def close(self):
        loop = self.controller._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self.controller._thread is not None:
            self.controller._thread.join(timeout=3)


@pytest.fixture
def harness(qapp):
    h = Harness(qapp)
    yield h
    h.close()


async def recv(ws, timeout=3):
    raw = await asyncio.wait_for(ws.read_message(), timeout)
    assert raw is not None, "websocket closed unexpectedly"
    return json.loads(raw)


async def join(ws, room_code, team_id, name, token=None):
    msg = {
        "type": "join",
        "room_code": room_code,
        "team_id": team_id,
        "name": name,
    }
    if token:
        msg["token"] = token
    await ws.write_message(json.dumps(msg))
    return await recv(ws)


async def connect(harness):
    return await websocket_connect(harness.url)


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------
# handshake / teams
# --------------------------------------------------------------------------


class TestHandshake:
    def test_get_teams_requires_room_code_and_returns_teams(self, harness):
        async def scenario():
            ws = await connect(harness)
            try:
                await ws.write_message(
                    json.dumps({"type": "get_teams", "room_code": "ZZZZ"})
                )
                resp = await recv(ws)
                assert resp["type"] == "error"
                assert resp["code"] == "bad_room"

                await ws.write_message(
                    json.dumps(
                        {"type": "get_teams", "room_code": harness.controller.room_code}
                    )
                )
                resp = await recv(ws)
                assert resp["type"] == "teams"
                assert resp["room_code"] == harness.controller.room_code
                assert [t["id"] for t in resp["teams"]] == [
                    "quokkas",
                    "snackpack",
                    "narwhals",
                ]
            finally:
                ws.close()

        run(scenario())

    def test_unknown_message_type_errors(self, harness):
        async def scenario():
            ws = await connect(harness)
            try:
                await ws.write_message(json.dumps({"type": "frobnicate"}))
                resp = await recv(ws)
                assert resp["type"] == "error"
                assert resp["code"] == "unknown_type"
            finally:
                ws.close()

        run(scenario())

    def test_malformed_field_types_are_rejected_cleanly(self, harness):
        async def scenario():
            ws = await connect(harness)
            try:
                await ws.write_message(
                    json.dumps({"type": "get_teams", "room_code": {"x": 1}})
                )
                assert (await recv(ws))["code"] == "bad_room"
                await ws.write_message(
                    json.dumps(
                        {
                            "type": "join",
                            "room_code": harness.controller.room_code,
                            "team_id": "quokkas",
                            "name": {"x": 1},
                        }
                    )
                )
                assert (await recv(ws))["code"] == "bad_name"
                await ws.write_message(
                    json.dumps(
                        {
                            "type": "join",
                            "room_code": harness.controller.room_code,
                            "team_id": ["x"],
                            "name": "Alice",
                        }
                    )
                )
                assert (await recv(ws))["code"] == "bad_team"
            finally:
                ws.close()

        run(scenario())

    def test_room_code_guessing_is_throttled(self, harness, monkeypatch):
        monkeypatch.setattr("jparty.controller._WS_MSG_LIMIT_PER_SEC", 200)
        async def scenario():
            ws = await connect(harness)
            ws2 = await connect(harness)
            try:
                for _ in range(100):
                    await ws.write_message(
                        json.dumps({"type": "get_teams", "room_code": "WRONG"})
                    )
                    assert (await recv(ws))["code"] == "bad_room"
                await ws.write_message(
                    json.dumps(
                        {"type": "get_teams", "room_code": harness.controller.room_code}
                    )
                )
                assert (await recv(ws))["code"] == "rate_limited"
                # other sockets (e.g. other players behind the same NAT/tunnel)
                # are unaffected
                await ws2.write_message(
                    json.dumps(
                        {"type": "get_teams", "room_code": harness.controller.room_code}
                    )
                )
                assert (await recv(ws2))["type"] == "teams"
            finally:
                ws.close()
                ws2.close()

        run(scenario())


# --------------------------------------------------------------------------
# joins
# --------------------------------------------------------------------------


class TestJoin:
    def test_join_issues_token_and_registers_device(self, harness):
        async def scenario():
            ws = await connect(harness)
            try:
                room = harness.controller.room_code
                resp = await join(ws, room, "quokkas", "Alice")
                assert resp["type"] == "joined"
                assert len(resp["token"]) == 32
                assert resp["device"]["name"] == "Alice"
                assert resp["team"]["id"] == "quokkas"
                assert resp["captain"] is False
                dev = harness.controller.devices[resp["token"]]
                assert dev.name == "Alice"
                assert dev.team_id == "quokkas"
                joins = harness.events_of("join")
                assert len(joins) == 1
                assert joins[0]["device"].id == dev.id
                assert joins[0]["rebound"] is False
            finally:
                ws.close()

        run(scenario())

    def test_join_validations(self, harness):
        async def scenario():
            ws = await connect(harness)
            try:
                room = harness.controller.room_code
                resp = await join(ws, "BAD1", "quokkas", "Alice")
                assert resp["code"] == "bad_room"
                resp = await join(ws, room, "nope", "Alice")
                assert resp["code"] == "bad_team"
                resp = await join(ws, room, "quokkas", "   ")
                assert resp["code"] == "bad_name"
                resp = await join(ws, room, "quokkas", "Alice\nforged line")
                assert resp["code"] == "bad_name"
                resp = await join(ws, room, "quokkas", "Al\x85ice")
                assert resp["code"] == "bad_name"
            finally:
                ws.close()

        run(scenario())

    def test_rebind_with_new_name_drops_captaincy(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                first = await join(ws, room, "quokkas", "Alice")
                dev = harness.controller.devices[first["token"]]
                harness.controller.set_captain(dev, True)
                await recv(ws)  # captain_changed
                second = await join(ws, room, "quokkas", "Mallory", first["token"])
                assert second["captain"] is False
                assert dev.name == "Mallory"
            finally:
                ws.close()

        run(scenario())

    def test_final_answer_length_is_capped(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                joined = await join(ws, room, "quokkas", "Alice")
                harness.events.clear()
                dev = harness.controller.devices[joined["token"]]
                harness.controller.set_captain(dev, True)
                await recv(ws)  # captain_changed
                harness.controller.prompt_fj({"quokkas": 1000})
                prompt = await recv(ws)
                assert prompt["type"] == "prompt_fj"
                await ws.write_message(
                    json.dumps({"type": "fj_wager", "wager": 0})
                )
                assert await recv(ws) == {
                    "type": "fj_wager_accepted",
                    "wager": 0,
                }
                harness.controller.prompt_fj_answer({"quokkas": 0})
                assert await recv(ws) == {
                    "type": "prompt_fj_answer",
                    "wager": 0,
                }
                await ws.write_message(
                    json.dumps({"type": "fj_answer", "answer": "x" * 501})
                )
                assert (await recv(ws))["code"] == "bad_answer"
            finally:
                ws.close()

        run(scenario())

    def test_token_rebind_updates_device(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws1 = await connect(harness)
            first = await join(ws1, room, "quokkas", "Alice")
            ws1.close()
            await asyncio.sleep(0.05)

            ws2 = await connect(harness)
            try:
                second = await join(ws2, room, "snackpack", "Alice2", token=first["token"])
                assert second["type"] == "joined"
                assert second["token"] == first["token"]
                assert second["team"]["id"] == "snackpack"
                assert second["device"]["name"] == "Alice2"
                assert len(harness.controller.devices) == 1
                joins = harness.events_of("join")
                assert any(j["rebound"] for j in joins)
            finally:
                ws2.close()

        run(scenario())


# --------------------------------------------------------------------------
# buzzing
# --------------------------------------------------------------------------


class TestBuzz:
    def test_closed_buzzers_reject_buzz(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                await join(ws, room, "quokkas", "Alice")
                await ws.write_message(json.dumps({"type": "buzz"}))
                resp = await recv(ws)
                assert resp == {"type": "buzz_result", "accepted": False, "reason": "closed"}
            finally:
                ws.close()

        run(scenario())

    def test_first_buzz_wins_and_late_buzz_rejected(self, harness):
        async def scenario():
            room = harness.controller.room_code
            a = await connect(harness)
            b = await connect(harness)
            try:
                await join(a, room, "quokkas", "Alice")
                await join(b, room, "snackpack", "Bob")

                harness.controller.open_buzzers()
                open_a = await recv(a)
                open_b = await recv(b)
                assert open_a == {"type": "buzz_open", "open": True}
                assert open_b == {"type": "buzz_open", "open": True}

                await a.write_message(json.dumps({"type": "buzz"}))
                accepted = await recv(a)
                assert accepted == {"type": "buzz_result", "accepted": True}

                await b.write_message(json.dumps({"type": "buzz"}))
                late = await recv(b)
                assert late == {
                    "type": "buzz_result",
                    "accepted": False,
                    "reason": "too_late",
                }

                buzzes = harness.events_of("buzz")
                assert len(buzzes) == 1
                assert buzzes[0]["device"].name == "Alice"
            finally:
                a.close()
                b.close()

        run(scenario())

    def test_allowed_team_gating(self, harness):
        async def scenario():
            room = harness.controller.room_code
            a = await connect(harness)
            b = await connect(harness)
            try:
                await join(a, room, "quokkas", "Alice")
                await join(b, room, "snackpack", "Bob")

                harness.controller.open_buzzers(allowed_team_ids={"snackpack"})
                await recv(a)
                await recv(b)

                await a.write_message(json.dumps({"type": "buzz"}))
                locked = await recv(a)
                assert locked == {
                    "type": "buzz_result",
                    "accepted": False,
                    "reason": "locked",
                }

                await b.write_message(json.dumps({"type": "buzz"}))
                accepted = await recv(b)
                assert accepted["accepted"] is True
            finally:
                a.close()
                b.close()

        run(scenario())

    def test_close_buzzers_broadcasts_and_rejects(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                await join(ws, room, "quokkas", "Alice")
                harness.controller.close_buzzers()
                closed = await recv(ws)
                assert closed == {"type": "buzz_open", "open": False}
                await ws.write_message(json.dumps({"type": "buzz"}))
                resp = await recv(ws)
                assert resp["reason"] == "closed"
            finally:
                ws.close()

        run(scenario())


# --------------------------------------------------------------------------
# wagers / Final Jeopardy submissions
# --------------------------------------------------------------------------


class TestPrompts:
    def test_boost_wager_flow_and_restrictions(self, harness):
        async def scenario():
            room = harness.controller.room_code
            cap = await connect(harness)
            other = await connect(harness)
            try:
                cap_info = await join(cap, room, "quokkas", "Captain")
                await join(other, room, "snackpack", "Other")
                dev = harness.controller.devices[cap_info["token"]]
                other_dev = next(
                    d
                    for d in harness.controller.devices.values()
                    if d.name == "Other"
                )
                harness.controller.set_captain(dev, True)
                assert (await recv(cap)) == {"type": "captain_changed", "captain": True}

                harness.controller.prompt_wager("quokkas", 0, 1000)
                prompt = await recv(cap)
                assert prompt == {
                    "type": "prompt_wager",
                    "min": 0,
                    "max": 1000,
                    "question": "BOOST!",
                }

                # non-captain cannot wager
                await other.write_message(
                    json.dumps({"type": "wager", "amount": 100})
                )
                resp = await recv(other)
                assert resp["type"] == "error"
                assert resp["code"] == "not_captain"

                # out of range
                await cap.write_message(json.dumps({"type": "wager", "amount": 1500}))
                resp = await recv(cap)
                assert resp["code"] == "bad_wager"
                await cap.write_message(json.dumps({"type": "wager", "amount": -1}))
                resp = await recv(cap)
                assert resp["code"] == "bad_wager"

                # valid wager
                await cap.write_message(json.dumps({"type": "wager", "amount": 500}))
                resp = await recv(cap)
                assert resp == {"type": "wager_accepted", "amount": 500}
                wagers = harness.events_of("wager")
                assert len(wagers) == 1
                assert wagers[0]["amount"] == 500
                assert wagers[0]["device"].id == dev.id

                # a captain of another team without an open prompt gets no_prompt
                harness.controller.set_captain(other_dev, True)
                await recv(other)  # captain_changed
                await other.write_message(
                    json.dumps({"type": "wager", "amount": 100})
                )
                resp = await recv(other)
                assert resp["code"] == "no_prompt"
            finally:
                cap.close()
                other.close()

        run(scenario())

    def test_prompt_closed_broadcast(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                await join(ws, room, "quokkas", "Alice")
                harness.controller.close_prompts()
                msg = await recv(ws)
                assert msg == {"type": "prompt_closed"}
            finally:
                ws.close()

        run(scenario())


class TestFinalPrompts:
    def test_per_team_fj_caps_and_submission(self, harness):
        async def scenario():
            room = harness.controller.room_code
            a = await connect(harness)
            b = await connect(harness)
            try:
                a_info = await join(a, room, "quokkas", "Alice")
                b_info = await join(b, room, "snackpack", "Bob")
                dev_a = harness.controller.devices[a_info["token"]]
                dev_b = harness.controller.devices[b_info["token"]]

                harness.controller.set_captain(dev_a, True)
                await recv(a)
                harness.controller.set_captain(dev_b, True)
                await recv(b)

                harness.controller.prompt_fj({"quokkas": 500, "snackpack": 1000})
                prompt_a = await recv(a)
                prompt_b = await recv(b)
                assert prompt_a == {"type": "prompt_fj", "max_wager": 500}
                assert prompt_b == {"type": "prompt_fj", "max_wager": 1000}

                # answers are rejected while only the wager stage is open
                await a.write_message(
                    json.dumps({"type": "fj_answer", "answer": "Too early"})
                )
                resp = await recv(a)
                assert resp["code"] == "no_prompt"

                # over the per-team cap
                await a.write_message(
                    json.dumps({"type": "fj_wager", "wager": 501})
                )
                resp = await recv(a)
                assert resp["code"] == "bad_wager"

                # wagers can be edited until the question is revealed
                await a.write_message(
                    json.dumps({"type": "fj_wager", "wager": 400})
                )
                assert await recv(a) == {
                    "type": "fj_wager_accepted",
                    "wager": 400,
                }
                await a.write_message(
                    json.dumps({"type": "fj_wager", "wager": 450})
                )
                assert await recv(a) == {
                    "type": "fj_wager_accepted",
                    "wager": 450,
                }
                wagers = harness.events_of("fj_wager")
                assert [w["wager"] for w in wagers] == [400, 450]
                assert all(w["device"].id == dev_a.id for w in wagers)

                await b.write_message(
                    json.dumps({"type": "fj_wager", "wager": 1000})
                )
                assert await recv(b) == {
                    "type": "fj_wager_accepted",
                    "wager": 1000,
                }

                harness.controller.prompt_fj_answer(
                    {"quokkas": 450, "snackpack": 1000}
                )
                assert await recv(a) == {
                    "type": "prompt_fj_answer",
                    "wager": 450,
                }
                assert await recv(b) == {
                    "type": "prompt_fj_answer",
                    "wager": 1000,
                }

                # wagers are closed once the question is revealed
                await a.write_message(
                    json.dumps({"type": "fj_wager", "wager": 500})
                )
                resp = await recv(a)
                assert resp["code"] == "wagers_closed"

                await a.write_message(
                    json.dumps({"type": "fj_answer", "answer": " "})
                )
                resp = await recv(a)
                assert resp["code"] == "bad_answer"

                await a.write_message(
                    json.dumps({"type": "fj_answer", "answer": "Quokka"})
                )
                resp = await recv(a)
                assert resp == {"type": "fj_accepted"}
                answers = harness.events_of("fj_answer")
                assert len(answers) == 1
                assert answers[0]["device"].id == dev_a.id
                assert answers[0]["answer"] == "Quokka"

                # duplicate answer after reveal is rejected
                await a.write_message(
                    json.dumps({"type": "fj_answer", "answer": "Again"})
                )
                resp = await recv(a)
                assert resp["code"] == "duplicate"

                # closed submissions
                harness.controller.close_prompts()
                await recv(a)  # prompt_closed
                await recv(b)
                await b.write_message(
                    json.dumps({"type": "fj_answer", "answer": "y"})
                )
                resp = await recv(b)
                assert resp["code"] == "no_prompt"
            finally:
                a.close()
                b.close()

        run(scenario())

    def test_fj_prompt_replay_on_rejoin(self, harness):
        async def scenario():
            room = harness.controller.room_code
            a = await connect(harness)
            a2 = None
            a3 = None
            try:
                info = await join(a, room, "quokkas", "Alice")
                dev = harness.controller.devices[info["token"]]
                harness.controller.set_captain(dev, True)
                await recv(a)  # captain_changed
                harness.controller.prompt_fj({"quokkas": 500})
                assert await recv(a) == {
                    "type": "prompt_fj",
                    "max_wager": 500,
                }
                await a.write_message(
                    json.dumps({"type": "fj_wager", "wager": 300})
                )
                assert await recv(a) == {
                    "type": "fj_wager_accepted",
                    "wager": 300,
                }

                a2 = await connect(harness)
                joined2 = await join(
                    a2, room, "quokkas", "Alice", token=info["token"]
                )
                assert joined2["prompt"] == "fj"
                assert await recv(a2) == {
                    "type": "prompt_fj",
                    "max_wager": 500,
                    "wager": 300,
                }

                assert harness.controller.prompt_fj_answer(
                    {"quokkas": 300}
                ) is True
                assert await recv(a2) == {
                    "type": "prompt_fj_answer",
                    "wager": 300,
                }
                await a2.write_message(
                    json.dumps({"type": "fj_answer", "answer": "Quokka"})
                )
                assert await recv(a2) == {"type": "fj_accepted"}

                a3 = await connect(harness)
                joined3 = await join(
                    a3, room, "quokkas", "Alice", token=info["token"]
                )
                assert joined3["prompt"] is None
            finally:
                for ws in (a, a2, a3):
                    if ws is not None:
                        ws.close()

        run(scenario())

    def test_fj_answer_requires_wager_entry_and_single_reveal_switch(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                info = await join(ws, room, "quokkas", "Alice")
                dev = harness.controller.devices[info["token"]]
                harness.controller.set_captain(dev, True)
                await recv(ws)  # captain_changed
                harness.controller.prompt_fj({"quokkas": 500})
                assert await recv(ws) == {
                    "type": "prompt_fj",
                    "max_wager": 500,
                }
                assert harness.controller.prompt_fj_answer(
                    {"snackpack": 0}
                ) is True
                assert harness.controller.prompt_fj_answer(
                    {"quokkas": 0}
                ) is False
                await ws.write_message(
                    json.dumps({"type": "fj_answer", "answer": "Quokka"})
                )
                assert (await recv(ws))["code"] == "no_prompt"
            finally:
                ws.close()

        run(scenario())

    def test_scalar_fj_cap_applies_to_everyone(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                info = await join(ws, room, "quokkas", "Alice")
                dev = harness.controller.devices[info["token"]]
                harness.controller.set_captain(dev, True)
                await recv(ws)
                harness.controller.prompt_fj(300)
                prompt = await recv(ws)
                assert prompt == {"type": "prompt_fj", "max_wager": 300}
            finally:
                ws.close()

        run(scenario())

    def test_send_answer_result_reaches_team_only(self, harness):
        async def scenario():
            room = harness.controller.room_code
            a = await connect(harness)
            b = await connect(harness)
            try:
                await join(a, room, "quokkas", "Alice")
                await join(b, room, "snackpack", "Bob")
                harness.controller.send_answer_result("quokkas", True, "Quokka")
                resp = await recv(a)
                assert resp == {
                    "type": "answer_result",
                    "correct": True,
                    "answer": "Quokka",
                }
                # b must not receive it: ask for teams and check the next message
                await b.write_message(
                    json.dumps({"type": "get_teams", "room_code": room})
                )
                resp_b = await recv(b)
                assert resp_b["type"] == "teams"
            finally:
                a.close()
                b.close()

        run(scenario())


# --------------------------------------------------------------------------
# detach / kick / team changes
# --------------------------------------------------------------------------


class TestDeviceLifecycle:
    def test_detach_emits_leave_and_marks_offline(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                info = await join(ws, room, "quokkas", "Alice")
                dev = harness.controller.devices[info["token"]]
                assert dev.ws is not None
                await ws.write_message(json.dumps({"type": "detach"}))
                await asyncio.sleep(0.1)
                leaves = harness.events_of("leave")
                assert len(leaves) == 1
                assert leaves[0]["device"].id == dev.id
                assert dev.ws is None
            finally:
                ws.close()

        run(scenario())

    def test_kicked_device_can_rejoin_fresh(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            info = await join(ws, room, "quokkas", "Alice")
            dev = harness.controller.devices[info["token"]]
            harness.controller.kick(dev)
            kicked = await recv(ws)
            assert kicked["type"] == "kicked"
            ws.close()
            await asyncio.sleep(0.05)
            assert info["token"] not in harness.controller.devices

            ws2 = await connect(harness)
            try:
                # Even a stale token starts a clean new device instead of
                # locking the phone out of the lobby forever.
                resp = await join(ws2, room, "quokkas", "Alice", token=info["token"])
                assert resp["type"] == "joined"
                assert resp["token"] != info["token"]
                assert dev.kicked is True
            finally:
                ws2.close()

        run(scenario())

    def test_rename_and_move_broadcast_team_changed(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                info = await join(ws, room, "quokkas", "Alice")
                dev = harness.controller.devices[info["token"]]

                harness.controller.rename_team("quokkas", "Quizzy Quokkas!")
                changed = await recv(ws)
                assert changed["type"] == "team_changed"
                assert changed["team"]["name"] == "Quizzy Quokkas!"
                assert changed["captain"] is False

                harness.controller.move_device(dev, "snackpack")
                moved = await recv(ws)
                assert moved["type"] == "team_changed"
                assert moved["team"]["id"] == "snackpack"
                assert dev.team_id == "snackpack"
                assert dev.captain is False
            finally:
                ws.close()

        run(scenario())

    def test_game_started_and_reset_broadcasts(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                await join(ws, room, "quokkas", "Alice")
                harness.controller.game_started("Sample Game Night")
                msg = await recv(ws)
                assert msg == {
                    "type": "game_started",
                    "session": "Sample Game Night",
                }
                harness.controller.game_reset()
                msg = await recv(ws)
                assert msg == {"type": "game_reset"}
            finally:
                ws.close()

        run(scenario())

    def test_room_code_alphabet_and_length(self, harness):
        code = harness.controller.room_code
        assert len(code) == 4
        assert all(c in "ABCDEFGHJKLMNPQRSTUVWXYZ23456789" for c in code)

    def test_join_replays_game_started_and_buzz_state(self, harness):
        async def scenario():
            room = harness.controller.room_code
            harness.controller.game_started("Test Game")
            harness.controller.open_buzzers()
            ws = await connect(harness)
            try:
                resp = await join(ws, room, "quokkas", "Late")
                assert resp["type"] == "joined"
                assert resp["game_started"] == "Test Game"
                assert resp["buzz_open"] is True
                harness.controller.close_buzzers()
                opened = await recv(ws)
                assert opened == {"type": "buzz_open", "open": False}
            finally:
                ws.close()

        run(scenario())

    def test_queued_buzz_dropped_when_device_kicked_before_poll(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                await join(ws, room, "quokkas", "Alice")
                harness.controller.open_buzzers()
                opened = await recv(ws)
                assert opened["type"] == "buzz_open"
                await ws.write_message(json.dumps({"type": "buzz"}))
                msg = await recv(ws)
                assert msg["type"] == "buzz_result"
                assert msg["accepted"] is True
                dev = next(iter(harness.controller.devices.values()))
                harness.controller.kick(dev)
                harness.events.clear()
                harness.controller.poll_events()
                assert harness.events_of("buzz") == []
                # the dropped buzz must not keep the first-buzz lock
                assert harness.controller._buzz_winner is None
            finally:
                ws.close()

        run(scenario())

    def test_wager_event_carries_round(self, harness):
        async def scenario():
            room = harness.controller.room_code
            ws = await connect(harness)
            try:
                await join(ws, room, "quokkas", "Alice")
                dev = next(iter(harness.controller.devices.values()))
                harness.controller.set_captain(dev, True)
                captain_msg = await recv(ws)
                assert captain_msg == {"type": "captain_changed", "captain": True}
                harness.controller.prompt_wager("quokkas", 0, 1000)
                prompt = await recv(ws)
                assert prompt["type"] == "prompt_wager"
                assert harness.controller.wager_round == 1
                await ws.write_message(json.dumps({"type": "wager", "amount": 250}))
                accepted = await recv(ws)
                assert accepted == {"type": "wager_accepted", "amount": 250}
                wagers = harness.events_of("wager")
                assert len(wagers) == 1
                assert wagers[0]["amount"] == 250
                assert wagers[0]["round"] == 1
            finally:
                ws.close()

        run(scenario())


class TestLocalIp:
    def test_socket_creation_failure_is_contained(self, monkeypatch):
        import jparty.controller as ctrl

        def boom(*_a, **_k):
            raise OSError("no sockets")

        monkeypatch.setattr(ctrl.socket, "socket", boom)
        monkeypatch.setattr(ctrl.socket, "getaddrinfo", boom)
        assert ctrl.local_ip() == "127.0.0.1"

    def test_returns_lan_ip(self, monkeypatch):
        import jparty.controller as ctrl

        class FakeSocket:
            def connect(self, target):
                pass

            def getsockname(self):
                return ("192.168.1.20", 0)

            def close(self):
                pass

        monkeypatch.setattr(ctrl.socket, "socket", lambda *a, **k: FakeSocket())
        assert ctrl.local_ip() == "192.168.1.20"

    def test_skips_link_local_addresses(self, monkeypatch):
        import jparty.controller as ctrl

        class FakeSocket:
            def connect(self, target):
                pass

            def getsockname(self):
                return ("169.254.83.107", 0)

            def close(self):
                pass

        monkeypatch.setattr(ctrl.socket, "socket", lambda *a, **k: FakeSocket())
        monkeypatch.setattr(
            ctrl.socket,
            "getaddrinfo",
            lambda *a, **k: [(2, 1, 6, "", ("169.254.83.107", 0))],
        )
        assert ctrl.local_ip() == "127.0.0.1"

    def test_usable_ip_filter(self):
        from jparty.controller import _usable_lan_ip

        assert _usable_lan_ip("192.168.1.5")
        assert _usable_lan_ip("10.0.0.2")
        assert not _usable_lan_ip("127.0.0.1")
        assert not _usable_lan_ip("169.254.1.2")
        assert not _usable_lan_ip("0.0.0.0")
        assert not _usable_lan_ip("255.255.255.255")
        assert not _usable_lan_ip("224.0.0.1")
        assert not _usable_lan_ip("")
        assert not _usable_lan_ip("not-an-ip")

    def test_hostname_fallback_success(self, monkeypatch):
        import jparty.controller as ctrl

        def no_socket(*_a, **_k):
            raise OSError("no sockets")

        monkeypatch.setattr(ctrl.socket, "socket", no_socket)
        monkeypatch.setattr(
            ctrl.socket,
            "getaddrinfo",
            lambda *a, **k: [(2, 1, 6, "", ("10.1.2.3", 0))],
        )
        assert ctrl.local_ip() == "10.1.2.3"

class TestOnboardingTestBuzzers:
    def test_repeated_test_buzzes_accepted_and_broadcast(self, harness):
        async def scenario():
            ws = await connect(harness)
            try:
                joined = await join(ws, harness.controller.room_code, "quokkas", "Alice")
                assert joined["type"] == "joined"
                harness.controller.open_test_buzzers()
                assert await recv(ws) == {"type": "buzz_open", "open": True}
                for _ in range(4):
                    await ws.write_message(json.dumps({"type": "buzz"}))
                    assert await recv(ws) == {"type": "buzz_result", "accepted": True}
                assert len(harness.events_of("buzz")) == 4
                harness.controller.close_buzzers()
                assert await recv(ws) == {"type": "buzz_open", "open": False}
                await ws.write_message(json.dumps({"type": "buzz"}))
                assert await recv(ws) == {
                    "type": "buzz_result", "accepted": False, "reason": "closed"
                }
                # A joined device whose team was removed cannot score test buzzes.
                harness.controller.open_test_buzzers()
                assert await recv(ws) == {"type": "buzz_open", "open": True}
                harness.controller.teams.pop("quokkas", None)
                await ws.write_message(json.dumps({"type": "buzz"}))
                assert await recv(ws) == {
                    "type": "buzz_result", "accepted": False, "reason": "locked"
                }
                harness.controller.close_buzzers()
                assert await recv(ws) == {"type": "buzz_open", "open": False}
            finally:
                ws.close()

        run(scenario())
