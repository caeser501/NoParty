"""Tornado buzzer server (protocol v2 - see docs/buzzer-protocol.md).

Runs the WebSocket server in a background thread. Events arriving from
phones are queued and drained by the Qt main thread (see :meth:`poll_events`
/ the ``event`` pyqtSignal), so game logic always executes on the GUI
thread. Host-side API methods may be called from the GUI thread and
marshal sends onto the tornado loop with ``call_soon_threadsafe``.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import queue
import secrets
import socket
import threading
import time
import uuid

import tornado.escape
import tornado.web
import tornado.websocket

from PyQt6.QtCore import QObject, pyqtSignal

from jparty import theme
from jparty.constants import (
    DEVICE_OFFLINE_GRACE_SEC,
    EVENT_POLL_MS,
    PORT,
    ROOM_CODE_LENGTH,
)

logger = logging.getLogger(__name__)

_ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I
_MAX_WS_CONNECTIONS = 256
_MAX_DEVICES = 512
_MAX_FJ_ANSWER = 500
_ROOM_FAIL_LIMIT = 100
_ROOM_FAIL_WINDOW = 10.0
_ROOM_BLOCK_SECONDS = 30.0
_WS_MSG_LIMIT_PER_SEC = 50


def generate_room_code() -> str:
    return "".join(secrets.choice(_ROOM_ALPHABET) for _ in range(ROOM_CODE_LENGTH))


def local_ip() -> str:
    """Best-effort LAN IP of this machine (no packet is actually sent)."""
    for target in (
        ("8.8.8.8", 80),
        ("10.255.255.255", 1),
        ("192.168.0.1", 1),
        ("172.16.0.1", 1),
    ):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        except OSError:
            continue
        try:
            s.connect(target)
            ip = s.getsockname()[0]
            if _usable_lan_ip(ip):
                return ip
        except OSError:
            pass
        finally:
            s.close()
    # Offline (no default route): fall back to the hostname's IPv4 address.
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if _usable_lan_ip(ip):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def _usable_lan_ip(ip: str) -> bool:
    """True for a non-loopback, non-link-local, deliverable IPv4 address."""
    if not ip:
        return False
    try:
        addr = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return not (
        addr.is_loopback
        or addr.is_link_local
        or addr.is_unspecified
        or addr.is_multicast
        or addr.is_reserved
    )


class Device:
    """One phone (or browser tab) registered with a team."""

    def __init__(self, device_id: str, name: str, token: str, team_id: str):
        self.id = device_id
        self.name = name
        self.token = token
        self.team_id = team_id
        self.captain = False
        self.ws: tornado.websocket.WebSocketHandler | None = None
        self.disconnected_at: float | None = None
        self.kicked = False

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "team_id": self.team_id,
            "captain": self.captain,
            "connected": self.ws is not None,
            "kicked": self.kicked,
        }


class DeviceSnapshot:
    """Immutable copy of a device taken when an event is enqueued.

    GUI-thread handlers use this so later host edits (rename / move / kick)
    cannot retroactively change who buzzed or wagered. Carries ``ws`` and
    ``kicked`` so it stays duck-compatible with :class:`Device`.
    """

    __slots__ = ("id", "name", "team_id", "captain", "ws", "kicked")

    def __init__(self, device: "Device"):
        self.id = device.id
        self.name = device.name
        self.team_id = device.team_id
        self.captain = device.captain
        self.ws = device.ws
        self.kicked = device.kicked


class BuzzerController(QObject):
    """Owns the WebSocket server and the device registry.

    Emits ``event(kind, payload)`` on the GUI thread for:
      ``"join"``      {"device": Device, "rebound": bool}
      ``"leave"``     {"device": Device}
      ``"buzz"``      {"device": DeviceSnapshot, "round": int}
      ``"wager"``     {"device": DeviceSnapshot, "amount": int, "round": int}
      ``"fj_wager"``  {"device": DeviceSnapshot, "wager": int, "round": int}
      ``"fj_answer"`` {"device": DeviceSnapshot, "answer": str, "round": int}
    """

    event = pyqtSignal(str, dict)

    def __init__(self, port: int = PORT, public_url: str | None = None):
        super().__init__()
        self.port = port
        self.public_url = public_url.strip().rstrip("/") if public_url else None
        self.room_code = generate_room_code()

        #: guards the shared registry/state between the GUI and tornado threads
        self._lock = threading.RLock()

        #: team_id -> {"id": ..., "name": ...}  (mirrors session teams)
        self.teams: dict[str, dict] = {}
        #: device token -> Device
        self.devices: dict[str, Device] = {}

        # buzz gating state (set by the game)
        self.buzz_open = False
        self.allowed_team_ids: set[str] | None = None  # None = every team
        self._buzz_winner: str | None = None  # device id of first valid buzz
        self._buzz_test_mode = False  # onboarding buzzer test: accept every buzz
        # incremented every time buzzers open; stamped on accepted buzz events
        # so a stale queued buzz cannot attach to the next clue
        self.buzz_round = 0
        # incremented on every wager prompt; stamped on wager events so a
        # stale queued wager cannot be applied to the next boost clue
        self.wager_round = 0
        self._wager_accepted_round: int | None = None
        # incremented on every FJ prompt; stamped on FJ submissions
        self.fj_round = 0
        self._game_started_name: str | None = None

        # open prompts
        self._wager_team_id: str | None = None
        self._wager_range: tuple[int, int] = (0, 1000)
        self._wager_label = "BOOST!"
        self._fj_open = False
        self._fj_stage: str | None = None  # "wager" | "answer"
        self._fj_max_wager = 0
        self._fj_wagers: dict[str, int] = {}
        self._fj_submitted: set[str] = set()

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server = None
        self._events: queue.Queue = queue.Queue()
        self._stopped = threading.Event()
        self._ready = threading.Event()
        self._startup_error: BaseException | None = None
        self._ws_connections: set = set()

    def _room_attempt_allowed(self, ws) -> bool:
        # Persistent NAT/tunnel clients share one IP, so throttle only the
        # offending socket; internet-facing brute force is CrowdSec/Pangolin's job.
        now = time.monotonic()
        if now < getattr(ws, "_room_block_until", 0.0):
            return False
        if now - getattr(ws, "_room_fail_window", 0.0) > _ROOM_FAIL_WINDOW:
            ws._room_fail_window = now
            ws._room_failures = 0
        return True

    def _note_room_failure(self, ws):
        now = time.monotonic()
        if now - getattr(ws, "_room_fail_window", 0.0) > _ROOM_FAIL_WINDOW:
            ws._room_fail_window = now
            ws._room_failures = 0
        ws._room_failures = getattr(ws, "_room_failures", 0) + 1
        if ws._room_failures >= _ROOM_FAIL_LIMIT:
            ws._room_block_until = now + _ROOM_BLOCK_SECONDS
            ws._room_failures = 0

    def _note_room_success(self, ws):
        ws._room_failures = 0

    # ------------------------------------------------------------------
    # join URLs (QR code / welcome screen)
    # ------------------------------------------------------------------

    def _with_room(self, base: str) -> str:
        return f"{base.rstrip('/')}/?room={self.room_code}"

    def join_urls(self) -> list[tuple[str, str]]:
        """``[(label, url), ...]`` - public tunnel URL first (if configured),
        then the direct LAN fallback. Both include ``?room=CODE``."""
        urls: list[tuple[str, str]] = []
        if self.public_url:
            urls.append(("Public link", self._with_room(self.public_url)))
        urls.append(
            ("Local network", self._with_room(f"http://{local_ip()}:{self.port}"))
        )
        return urls

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def start(self):
        """Start the tornado server in a daemon thread.

        Waits until the listening socket is bound and re-raises any startup
        error (e.g. ``PermissionError`` or ``OSError`` for a busy port) on the
        calling thread.
        """
        if self._thread is not None:
            return
        self._ready.clear()
        self._startup_error = None
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="buzzer-server"
        )
        self._thread.start()
        if not self._ready.wait(timeout=5.0):
            raise RuntimeError("buzzer server did not start in time")
        if self._startup_error is not None:
            err = self._startup_error
            self._thread.join(timeout=2.0)
            self._thread = None
            raise err
        logger.debug("buzzer server starting on port %s (room %s)", self.port, self.room_code)

    def stop(self):
        """Stop the tornado server and join its thread (GUI shutdown)."""
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except RuntimeError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    def _run(self):
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            app = self._make_app()
            self._listen(app)
        except BaseException as e:  # noqa: BLE001 - reported to start()
            self._startup_error = e
            self._ready.set()
            logger.exception("buzzer server failed to start on port %s", self.port)
            if self._loop is not None and not self._loop.is_closed():
                try:
                    self._loop.close()
                except Exception:
                    pass
            return
        self._ready.set()
        try:
            self._loop.run_forever()
        finally:
            try:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            except Exception:
                pass
            self._loop.close()

    def _listen(self, app):
        self._server = app.listen(self.port)
        logger.info("buzzer server listening on :%s", self.port)

    def _make_app(self) -> tornado.web.Application:
        import os

        from jparty import environ  # noqa: F401  (sets up static paths)

        template_path = environ.get_template_path()
        static_path = environ.get_static_path()
        app = tornado.web.Application(
            [
                (r"/", MainHandler),
                (r"/buzzersocket", BuzzerSocketHandler),
            ],
            template_path=template_path,
            static_path=static_path,
            cookie_secret=secrets.token_hex(32),
            websocket_max_message_size=16384,
        )
        app.controller = self
        return app

    # ------------------------------------------------------------------
    # host-side team management
    # ------------------------------------------------------------------

    def set_teams(self, teams):
        """Replace the team roster from the session (lobby reset)."""
        with self._lock:
            self.teams = {t.id: {"id": t.id, "name": t.name} for t in teams}

    def add_team(self, name: str) -> dict | None:
        team_id = "team-" + uuid.uuid4().hex[:8]
        with self._lock:
            self.teams[team_id] = {"id": team_id, "name": name}
        return {"id": team_id, "name": name}

    def rename_team(self, team_id: str, name: str):
        with self._lock:
            if team_id not in self.teams:
                return
            self.teams[team_id]["name"] = name
            for dev in self.devices_for_team(team_id):
                if not dev.kicked:
                    self._send(dev, {"type": "team_changed", "team": dict(self.teams[team_id]),
                                     "captain": dev.captain})

    def remove_team(self, team_id: str):
        with self._lock:
            self.teams.pop(team_id, None)
            for dev in list(self.devices.values()):
                if dev.team_id == team_id:
                    self.kick(dev)

    def devices_for_team(self, team_id: str) -> list[Device]:
        with self._lock:
            return [d for d in self.devices.values() if d.team_id == team_id]

    def set_captain(self, device: Device, captain: bool):
        """Designate (or clear) the captain of a device's team."""
        with self._lock:
            if device.kicked:
                return
            if captain:
                for other in self.devices_for_team(device.team_id):
                    if other is not device and other.captain:
                        other.captain = False
                        self._send(other, {"type": "captain_changed", "captain": False})
            device.captain = captain
            self._send(device, {"type": "captain_changed", "captain": captain})
            if captain and not device.kicked:
                # Replay an open wager/FJ prompt to the newly appointed captain.
                if self._wager_team_id == device.team_id:
                    lo, hi = self._wager_range
                    self._send(device, {
                        "type": "prompt_wager", "min": lo, "max": hi,
                        "question": self._wager_label,
                    })
                elif self._fj_stage == "wager":
                    payload = {
                        "type": "prompt_fj",
                        "max_wager": self._fj_cap_for(device),
                    }
                    if device.team_id in self._fj_wagers:
                        payload["wager"] = self._fj_wagers[device.team_id]
                    self._send(device, payload)
                elif (
                    self._fj_stage == "answer"
                    and device.team_id not in self._fj_submitted
                    and device.team_id in self._fj_wagers
                ):
                    self._send(device, {
                        "type": "prompt_fj_answer",
                        "wager": self._fj_wagers[device.team_id],
                    })

    def move_device(self, device: Device, team_id: str):
        with self._lock:
            if team_id not in self.teams or device.kicked:
                return
            device.team_id = team_id
            device.captain = False
            self._send(device, {
                "type": "team_changed", "team": dict(self.teams[team_id]),
                "captain": False,
            })

    def kick(self, device: Device):
        with self._lock:
            device.kicked = True
            device.captain = False
            ws, device.ws = device.ws, None
            # Forget the kicked device so the phone can join again fresh
            # (the browser also clears its token; old tokens start a new device).
            if self.devices.get(device.token) is device:
                del self.devices[device.token]
        if ws is not None:
            self._send_and_close(ws, {"type": "kicked", "reason": "Removed by host"})

    # ------------------------------------------------------------------
    # host-side game state
    # ------------------------------------------------------------------

    def game_started(self, session_name: str):
        with self._lock:
            self._game_started_name = session_name
            for dev in list(self.devices.values()):
                if not dev.kicked:
                    self._send(dev, {"type": "game_started", "session": session_name})

    def game_reset(self):
        with self._lock:
            self._game_started_name = None
            self.buzz_open = False
            self.allowed_team_ids = None
            self._buzz_winner = None
            self._buzz_test_mode = False
            self._wager_team_id = None
            self._wager_accepted_round = None
            self._fj_open = False
            self._fj_stage = None
            self._fj_wagers = {}
            self._fj_submitted = set()
            for dev in list(self.devices.values()):
                if not dev.kicked:
                    self._send(dev, {"type": "game_reset"})

    def open_buzzers(self, allowed_team_ids: set[str] | None = None):
        with self._lock:
            self.buzz_round += 1
            self._buzz_winner = None
            self._buzz_test_mode = False
            self.allowed_team_ids = allowed_team_ids
            self.buzz_open = True
            self._broadcast({"type": "buzz_open", "open": True})

    def open_test_buzzers(self):
        """Accept repeated buzzes from every team during onboarding."""
        with self._lock:
            self.buzz_round += 1
            self._buzz_winner = None
            self._buzz_test_mode = True
            self.allowed_team_ids = None
            self.buzz_open = True
            self._broadcast({"type": "buzz_open", "open": True})

    def close_buzzers(self):
        with self._lock:
            self.buzz_open = False
            self._buzz_winner = None
            self._buzz_test_mode = False
            self._broadcast({"type": "buzz_open", "open": False})

    def clear_buzz_winner(self):
        """Release the first-buzz lock while keeping buzzers open.

        Used when the device that buzzed is removed by the host: other teams
        should still be able to buzz on the same clue.
        """
        with self._lock:
            self._buzz_winner = None

    def prompt_wager(self, team_id: str, lo: int, hi: int, label: str = "BOOST!"):
        with self._lock:
            self.wager_round += 1
            self._wager_accepted_round = None
            self._wager_team_id = team_id
            self._wager_range = (lo, hi)
            self._wager_label = label
            for dev in self.devices_for_team(team_id):
                if dev.captain and not dev.kicked:
                    self._send(dev, {
                        "type": "prompt_wager", "min": lo, "max": hi, "question": label,
                    })

    def close_prompts(self):
        with self._lock:
            self._wager_team_id = None
            self._wager_accepted_round = None
            self._fj_open = False
            self._fj_stage = None
            self._fj_wagers = {}
            self._fj_submitted = set()
            self._broadcast({"type": "prompt_closed"})

    def prompt_fj(self, max_wager):
        """Open Final Jeopardy category/wager stage for all team captains.

        ``max_wager`` is either a single int applied to every team, or a
        ``{team_id: max_wager}`` dict - the game uses the per-team form so
        each captain can wager 0 to their team's score (up to 1000 when a
        team's score is negative).
        """
        with self._lock:
            self._fj_open = True
            self._fj_stage = "wager"
            self.fj_round += 1
            self._fj_max_wager = max_wager
            self._fj_wagers = {}
            self._fj_submitted = set()
            for dev in list(self.devices.values()):
                if dev.captain and not dev.kicked:
                    cap = self._fj_cap_for(dev)
                    self._send(dev, {"type": "prompt_fj", "max_wager": cap})

    def prompt_fj_answer(self, wagers=None) -> bool:
        """Switch captains to the Final Question answer form after reveal."""
        with self._lock:
            if self._fj_stage != "wager":
                return False
            self._fj_stage = "answer"
            self._fj_wagers = {
                str(team_id): int(value)
                for team_id, value in (wagers or {}).items()
            }
            self._fj_submitted = set()
            for dev in list(self.devices.values()):
                if (
                    dev.captain
                    and not dev.kicked
                    and dev.team_id in self._fj_wagers
                ):
                    self._send(dev, {
                        "type": "prompt_fj_answer",
                        "wager": self._fj_wagers[dev.team_id],
                    })
            return True

    def _fj_cap_for(self, dev) -> int:
        if isinstance(self._fj_max_wager, dict):
            return int(self._fj_max_wager.get(dev.team_id, 0))
        return int(self._fj_max_wager)

    def send_answer_result(self, team_id: str, correct: bool, answer: str):
        with self._lock:
            for dev in self.devices_for_team(team_id):
                if not dev.kicked:
                    self._send(dev, {
                        "type": "answer_result", "correct": correct, "answer": answer,
                    })

    # ------------------------------------------------------------------
    # incoming messages (run on the tornado loop thread)
    # ------------------------------------------------------------------

    def _handle(self, ws: tornado.websocket.WebSocketHandler, msg: dict):
        mtype = msg.get("type")
        if not isinstance(mtype, str):
            self._send(ws, {"type": "error", "code": "bad_message",
                            "message": "message type must be a string"})
            return
        try:
            with self._lock:
                if mtype == "get_teams":
                    self._on_get_teams(ws, msg)
                elif mtype == "join":
                    self._on_join(ws, msg)
                elif mtype == "buzz":
                    self._on_buzz(ws, msg)
                elif mtype == "wager":
                    self._on_wager(ws, msg)
                elif mtype == "fj_wager":
                    self._on_fj_wager(ws, msg)
                elif mtype == "fj_answer":
                    self._on_fj_answer(ws, msg)
                elif mtype == "detach":
                    self._on_detach(ws)
                elif mtype == "ping":
                    self._send(ws, {"type": "pong"})
                else:
                    self._send(ws, {"type": "error", "code": "unknown_type",
                                    "message": "unknown message type"})
        except Exception:
            logger.exception("error handling buzzer message (%s)", type(msg).__name__)
            self._send(ws, {"type": "error", "code": "server_error",
                            "message": "internal server error"})

    def _find_device(self, ws) -> Device | None:
        with self._lock:
            for dev in self.devices.values():
                if dev.ws is ws:
                    return dev
            return None

    @staticmethod
    def _snapshot(device: Device) -> DeviceSnapshot:
        return DeviceSnapshot(device)

    def _check_room(self, ws, msg) -> str | None:
        raw = msg.get("room_code")
        if not isinstance(raw, str):
            self._send(ws, {"type": "error", "code": "bad_room",
                            "message": "Wrong room code. Check the host screen."})
            return None
        if not self._room_attempt_allowed(ws):
            self._send(ws, {"type": "error", "code": "rate_limited",
                            "message": "Too many attempts. Wait a moment."})
            return None
        room = raw.strip().upper()
        if room != self.room_code:
            self._note_room_failure(ws)
            self._send(ws, {"type": "error", "code": "bad_room",
                            "message": "Wrong room code. Check the host screen."})
            return None
        self._note_room_success(ws)
        return room

    def _on_get_teams(self, ws, msg):
        room = self._check_room(ws, msg)
        if room is None:
            return
        self._send(ws, {
            "type": "teams",
            "room_code": room,
            "teams": [self.teams[k] for k in self.teams],
        })

    def _on_join(self, ws, msg):
        room = self._check_room(ws, msg)
        if room is None:
            return
        team_id = msg.get("team_id")
        if not isinstance(team_id, str) or team_id not in self.teams:
            self._send(ws, {"type": "error", "code": "bad_team",
                            "message": "That team does not exist."})
            return
        raw_name = msg.get("name")
        if not isinstance(raw_name, str):
            self._send(ws, {"type": "error", "code": "bad_name",
                            "message": "Please enter a name (1-40 characters)."})
            return
        name = raw_name.strip()
        if (
            not name
            or len(name) > 40
            or any(
                ord(ch) < 32 or 127 <= ord(ch) <= 159
                for ch in name
            )
        ):
            self._send(ws, {"type": "error", "code": "bad_name",
                            "message": "Please enter a name (1-40 characters)."})
            return

        raw_token = msg.get("token")
        if raw_token is not None and not isinstance(raw_token, str):
            self._send(ws, {"type": "error", "code": "bad_message",
                            "message": "invalid token"})
            return
        token = raw_token or ""
        device = self.devices.get(token) if token and len(token) == 32 else None
        rebound = False
        # A kicked device is removed from the registry (and a stale kicked
        # reference is ignored), so the phone can always join again fresh.
        if device is not None and device.kicked:
            device = None
        if device is not None:
            # rebind: update name/team, but keep captaincy only for an
            # unchanged name on the same team
            name_changed = device.name != name
            device.name = name
            if device.team_id != team_id:
                device.team_id = team_id
                device.captain = False
            elif name_changed:
                device.captain = False
            rebound = True
        else:
            if len(self.devices) >= _MAX_DEVICES:
                self._send(ws, {"type": "error", "code": "room_full",
                                "message": "The room is full."})
                return
            device = Device(uuid.uuid4().hex, name, secrets.token_hex(16), team_id)
            self.devices[device.token] = device

        # close any previous socket for this device
        old_ws = device.ws
        device.ws = ws
        device.disconnected_at = None

        # Work out any open prompt for this device before replying so joined
        # carries the authoritative prompt state and the client can keep drafts.
        prompt = None
        if device.captain and not device.kicked:
            if self._wager_team_id == team_id:
                prompt = "wager"
            elif self._fj_stage == "wager":
                prompt = "fj"
            elif (
                self._fj_stage == "answer"
                and team_id not in self._fj_submitted
                and team_id in self._fj_wagers
            ):
                prompt = "fj_answer"
        self._send(ws, {
            "type": "joined",
            "token": device.token,
            "device": {"id": device.id, "name": device.name},
            "team": dict(self.teams[team_id]),
            "captain": device.captain,
            "buzz_open": self.buzz_open,
            "game_started": self._game_started_name,
            "prompt": prompt,
        })
        # Replay any open prompt so late joiners / reconnecting captains get it.
        if prompt == "wager":
            lo, hi = self._wager_range
            self._send(ws, {
                "type": "prompt_wager",
                "min": lo,
                "max": hi,
                "question": self._wager_label,
            })
        elif prompt == "fj":
            payload = {
                "type": "prompt_fj",
                "max_wager": self._fj_cap_for(device),
            }
            if device.team_id in self._fj_wagers:
                payload["wager"] = self._fj_wagers[device.team_id]
            self._send(ws, payload)
        elif prompt == "fj_answer":
            self._send(ws, {
                "type": "prompt_fj_answer",
                "wager": self._fj_wagers[device.team_id],
            })
        self._events.put(("join", {"device": self._snapshot(device), "rebound": rebound}))
        logger.info("device joined: %s (%s) team=%s", name, device.id[:8], team_id)
        if old_ws is not None and old_ws is not ws:
            try:
                old_ws.close()
            except Exception:
                pass

    def _on_buzz(self, ws, msg):
        device = self._find_device(ws)
        if device is None or device.kicked:
            return
        if not self.buzz_open:
            self._send(ws, {"type": "buzz_result", "accepted": False, "reason": "closed"})
            return
        if self._buzz_test_mode:
            if device.team_id not in self.teams:
                self._send(ws, {"type": "buzz_result", "accepted": False, "reason": "locked"})
                return
            self._send(ws, {"type": "buzz_result", "accepted": True})
            self._events.put(("buzz", {
                "device": self._snapshot(device), "round": self.buzz_round,
            }))
            logger.debug("test buzz by %s (%s)", device.name, device.id[:8])
            return
        if self._buzz_winner is not None:
            self._send(ws, {"type": "buzz_result", "accepted": False, "reason": "too_late"})
            return
        if self.allowed_team_ids is not None and device.team_id not in self.allowed_team_ids:
            self._send(ws, {"type": "buzz_result", "accepted": False, "reason": "locked"})
            return
        self._buzz_winner = device.id
        self._send(ws, {"type": "buzz_result", "accepted": True})
        self._events.put(("buzz", {
            "device": self._snapshot(device), "round": self.buzz_round,
        }))
        logger.info("buzz by %s (%s)", device.name, device.id[:8])

    def _on_wager(self, ws, msg):
        device = self._find_device(ws)
        if device is None or device.kicked:
            return
        if not device.captain:
            self._send(ws, {"type": "error", "code": "not_captain",
                            "message": "Only the team captain can wager."})
            return
        if self._wager_team_id is None or device.team_id != self._wager_team_id:
            self._send(ws, {"type": "error", "code": "no_prompt",
                            "message": "No wager is open right now."})
            return
        amount = msg.get("amount")
        lo, hi = self._wager_range
        if not isinstance(amount, int) or isinstance(amount, bool) or not (lo <= amount <= hi):
            self._send(ws, {"type": "error", "code": "bad_wager",
                            "message": f"Wager must be a whole number between {lo} and {hi}."})
            return
        self._wager_team_id = None  # one wager only
        self._wager_accepted_round = self.wager_round
        self._send(ws, {"type": "wager_accepted", "amount": amount})
        self._events.put(("wager", {
            "device": self._snapshot(device), "amount": amount,
            "round": self.wager_round,
        }))
        logger.info("wager %s by %s", amount, device.name)

    def _on_fj_wager(self, ws, msg):
        device = self._find_device(ws)
        if device is None or device.kicked:
            return
        if not device.captain:
            self._send(ws, {"type": "error", "code": "not_captain",
                            "message": "Only the team captain can wager in the Final Question."})
            return
        if self._fj_stage != "wager":
            self._send(ws, {"type": "error", "code": "wagers_closed",
                            "message": "Final Question wagers are closed."})
            return
        wager = msg.get("wager")
        cap = self._fj_cap_for(device)
        if not isinstance(wager, int) or isinstance(wager, bool) or not (0 <= wager <= cap):
            self._send(ws, {"type": "error", "code": "bad_wager",
                            "message": f"Wager must be between 0 and {cap}."})
            return
        self._fj_wagers[device.team_id] = wager
        self._send(ws, {"type": "fj_wager_accepted", "wager": wager})
        self._events.put(("fj_wager", {
            "device": self._snapshot(device), "wager": wager,
            "round": self.fj_round,
        }))
        logger.info("FJ wager from %s: %s", device.name, wager)

    def _on_fj_answer(self, ws, msg):
        device = self._find_device(ws)
        if device is None or device.kicked:
            return
        if not device.captain:
            self._send(ws, {"type": "error", "code": "not_captain",
                            "message": "Only the team captain can submit the Final Question."})
            return
        if self._fj_stage != "answer":
            self._send(ws, {"type": "error", "code": "no_prompt",
                            "message": "Final Question submission is closed."})
            return
        if device.team_id not in self._fj_wagers:
            self._send(ws, {"type": "error", "code": "no_prompt",
                            "message": "Final Question submission is closed."})
            return
        if device.team_id in self._fj_submitted:
            self._send(ws, {"type": "error", "code": "duplicate",
                            "message": "Your team already submitted."})
            return
        raw_answer = msg.get("answer")
        if not isinstance(raw_answer, str):
            self._send(ws, {"type": "error", "code": "bad_answer",
                            "message": "Please enter your response."})
            return
        answer = raw_answer.strip()
        if len(answer) > _MAX_FJ_ANSWER:
            self._send(ws, {"type": "error", "code": "bad_answer",
                            "message": f"Keep responses under {_MAX_FJ_ANSWER} characters."})
            return
        if not answer:
            self._send(ws, {"type": "error", "code": "bad_answer",
                            "message": "Please enter your response."})
            return
        self._fj_submitted.add(device.team_id)
        self._send(ws, {"type": "fj_accepted"})
        self._events.put(("fj_answer", {
            "device": self._snapshot(device), "answer": answer,
            "round": self.fj_round,
        }))
        logger.info("FJ answer from %s", device.name)

    def _on_detach(self, ws):
        device = self._find_device(ws)
        if device is not None:
            device.ws = None
            device.disconnected_at = time.monotonic()
            self._events.put(("leave", {"device": self._snapshot(device)}))

    # ------------------------------------------------------------------
    # sending (thread-safe from the GUI thread)
    # ------------------------------------------------------------------

    def _send(self, target, msg: dict):
        """Send a JSON message to a Device or WebSocketHandler."""
        ws = target.ws if isinstance(target, Device) else target
        if ws is None:
            return
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def do_send():
            try:
                ws.write_message(msg)
            except Exception:
                logger.debug("failed to send to client", exc_info=True)

        try:
            loop.call_soon_threadsafe(do_send)
        except RuntimeError:
            pass  # loop shutting down

    def _send_and_close(self, ws: tornado.websocket.WebSocketHandler, msg: dict):
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def do():
            try:
                ws.write_message(msg)
            except Exception:
                pass
            try:
                ws.close()
            except Exception:
                pass

        try:
            loop.call_soon_threadsafe(do)
        except RuntimeError:
            pass

    def _broadcast(self, msg: dict):
        with self._lock:
            targets = [
                dev.ws
                for dev in self.devices.values()
                if not dev.kicked and dev.ws is not None
            ]
        loop = self._loop
        if not targets or loop is None or loop.is_closed():
            return

        def do_broadcast():
            for ws in targets:
                try:
                    ws.write_message(msg)
                except Exception:
                    logger.debug("failed to broadcast to client", exc_info=True)

        try:
            loop.call_soon_threadsafe(do_broadcast)
        except RuntimeError:
            pass

    # ------------------------------------------------------------------
    # GUI-thread event pump
    # ------------------------------------------------------------------

    def expire_disconnected_devices(self, now: float | None = None) -> list:
        """Drop devices whose offline grace period has elapsed."""
        now = time.monotonic() if now is None else float(now)
        expired = []
        with self._lock:
            for token, dev in list(self.devices.items()):
                if dev.kicked or dev.ws is not None:
                    continue
                since = getattr(dev, "disconnected_at", None)
                if since is None or now - since < DEVICE_OFFLINE_GRACE_SEC:
                    continue
                del self.devices[token]
                expired.append(self._snapshot(dev))
        return expired

    def poll_events(self):
        """Drain pending events; called from the GUI thread on a QTimer.

        Buzz/wager/FJ events from a device that has since been kicked (or
        whose team was removed) are dropped here so a kick landing between
        the controller accepting a message and the next poll cannot hand the
        floor to a kicked device.
        """
        for snapshot in self.expire_disconnected_devices():
            try:
                self.event.emit("leave", {"device": snapshot})
            except RuntimeError:
                logger.exception("failed to emit buzzer event leave")
        while True:
            try:
                kind, payload = self._events.get_nowait()
            except queue.Empty:
                return
            if kind in (
                "buzz", "wager", "fj_wager", "fj_answer"
            ) and not self._device_active(payload):
                self._rollback_dropped_event(kind, payload)
                logger.debug("dropping stale %s event from inactive device", kind)
                continue
            try:
                self.event.emit(kind, payload)
            except RuntimeError:
                logger.exception("failed to emit buzzer event %s", kind)

    def _device_active(self, payload: dict) -> bool:
        """True unless the event's device is now kicked or has no team."""
        snap = payload.get("device")
        device_id = getattr(snap, "id", None)
        if not device_id:
            return True
        with self._lock:
            for dev in self.devices.values():
                if dev.id == device_id:
                    return (not dev.kicked) and dev.team_id in self.teams
        return False

    def _rollback_dropped_event(self, kind: str, payload: dict):
        """Undo controller-side consumption for an event dropped as stale."""
        snap = payload.get("device")
        team_id = getattr(snap, "team_id", None)
        with self._lock:
            if kind == "buzz":
                if self._buzz_winner == getattr(snap, "id", None):
                    # Release the first-buzz lock so another team can still
                    # buzz on this clue.
                    self._buzz_winner = None
            elif kind == "wager":
                # Restore the prompt only if the host did not close/cancel the
                # boost in the meantime and the same prompt round is current.
                if (
                    team_id in self.teams
                    and self._wager_accepted_round == payload.get("round")
                    and payload.get("round") == self.wager_round
                ):
                    self._wager_accepted_round = None
                    self._wager_team_id = team_id
                    lo, hi = self._wager_range
                    for dev in list(self.devices.values()):
                        if (
                            dev.team_id == team_id
                            and dev.captain
                            and not dev.kicked
                        ):
                            self._send(dev, {
                                "type": "prompt_wager",
                                "min": lo,
                                "max": hi,
                                "question": self._wager_label,
                            })
            elif kind == "fj_wager":
                if (
                    payload.get("round") is not None
                    and payload.get("round") != self.fj_round
                ):
                    return
                if team_id is not None and self._fj_stage == "wager":
                    self._fj_wagers.pop(team_id, None)
            elif kind == "fj_answer":
                # Free the submission slot only for the current FJ answer
                # stage; a stale dropped answer from an older round is ignored.
                if (
                    payload.get("round") is not None
                    and payload.get("round") != self.fj_round
                ):
                    return
                if team_id is not None and self._fj_stage == "answer":
                    self._fj_submitted.discard(team_id)
                    for dev in list(self.devices.values()):
                        if (
                            dev.team_id == team_id
                            and dev.captain
                            and not dev.kicked
                            and team_id in self._fj_wagers
                        ):
                            self._send(dev, {
                                "type": "prompt_fj_answer",
                                "wager": self._fj_wagers[team_id],
                            })

    def make_poll_timer(self):
        from PyQt6.QtCore import QTimer

        timer = QTimer()
        timer.setInterval(EVENT_POLL_MS)
        timer.timeout.connect(self.poll_events)
        return timer


# ----------------------------------------------------------------------
# Tornado handlers
# ----------------------------------------------------------------------


class MainHandler(tornado.web.RequestHandler):
    """Serve the buzzer web app (join page)."""

    def prepare(self):
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("X-Frame-Options", "DENY")
        self.set_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'",
        )

    def get(self):
        self.render("index.html", theme=theme.current_name())


class BuzzerSocketHandler(tornado.websocket.WebSocketHandler):
    """One websocket connection per phone.

    All protocol logic lives on :class:`BuzzerController`; the handler only
    decodes/validates JSON and forwards lifecycle events. Everything here runs
    on the tornado loop thread.
    """

    def initialize(self):
        self.controller: BuzzerController = self.application.controller

    def get_compression_options(self):
        # Non-None enables compression with the default options.
        return {}

    def open(self):
        controller = self.controller
        with controller._lock:
            if len(controller._ws_connections) >= _MAX_WS_CONNECTIONS:
                self.close(1013, "server busy")
                return
            controller._ws_connections.add(self)
        self._msg_window = time.monotonic()
        self._msg_count = 0
        self.set_nodelay(True)

    def on_message(self, message):
        now = time.monotonic()
        if now - self._msg_window > 1.0:
            self._msg_window = now
            self._msg_count = 0
        self._msg_count += 1
        if self._msg_count > _WS_MSG_LIMIT_PER_SEC:
            return
        try:
            msg = tornado.escape.json_decode(message)
        except Exception:
            self.controller._send(
                self,
                {"type": "error", "code": "bad_json", "message": "invalid JSON"},
            )
            return
        if not isinstance(msg, dict):
            self.controller._send(
                self,
                {
                    "type": "error",
                    "code": "bad_message",
                    "message": "expected a JSON object",
                },
            )
            return
        self.controller._handle(self, msg)

    def on_close(self):
        controller = self.controller
        with controller._lock:
            controller._ws_connections.discard(self)
            dev = controller._find_device(self)
            if dev is None or dev.kicked:
                return
            dev.ws = None
            dev.disconnected_at = time.monotonic()
            controller._events.put(("leave", {"device": controller._snapshot(dev)}))
            logger.info("device disconnected: %s (%s)", dev.name, dev.id[:8])
