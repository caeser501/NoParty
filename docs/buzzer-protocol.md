# NoParty buzzer WebSocket protocol (v2)

Endpoint: `ws(s)://host:8080/buzzersocket` - all messages are JSON objects
with a `type` field. Tornado `write_message(dict)` (JSON) is used both ways.

## Device identity

Each phone stores a 32-hex-char `token` in a long-lived cookie (`noparty_token`,
~30 days). The token identifies the *device* across reloads. A device belongs
to exactly one team at a time; the host can change that from the moderator
panel.

## Join flow (client -> server)

1. `{"type": "get_teams", "room_code": "ABCD"}`
   -> `{"type": "teams", "room_code": "ABCD",
       "teams": [{"id": "alpha", "name": "Team Alpha"}, ...]}`
   or `{"type": "error", "code": "bad_room", "message": "..."}`

   The room code is shown by the host (welcome screen + QR). The join URL may
   carry it as a query param: `/?room=ABCD` - the page pre-fills the field.

2. `{"type": "join", "room_code": "ABCD", "name": "Alice", "team_id": "alpha"}`
   -> `{"type": "joined", "token": "...", "device": {"id": "...", "name": "Alice"},
       "team": {"id": "alpha", "name": "Team Alpha"}, "captain": false,
       "buzz_open": false, "game_started": null | "Game Night 2026"}`
   or `{"type": "error", "code": "bad_room" | "bad_team" | "bad_name", "message": "..."}`

   If the request carries a known token, the existing device is re-bound:
   its name and team are updated to whatever the join message says (a device
   may switch teams by re-joining with a different `team_id`), and any
   previous socket for that device is closed. `buzz_open` / `game_started`
   let late joiners and reconnecting phones land on the right page; if an
   open wager or FJ prompt belongs to the joining captain it is replayed right
   after `joined`.

   A **kicked** device is removed from the registry: its old token is no
   longer known, so a join with it starts a fresh device (the browser clears
   the cookie on `kicked` and offers a "Join again" button). Kicking is not a
   permanent ban.

## Client -> server (after join)

- `{"type": "buzz"}` - attempt to buzz for the device's team.
- `{"type": "wager", "amount": 250}` - boost wager; **captain devices only**,
  only while the server has an open wager prompt. 0..1000 inclusive.
- `{"type": "fj_wager", "wager": 500}` - Final Question wager; **captain
  devices only**, only while the category/wager stage is open. `0 <= wager <=
  max_wager` announced in the prompt. A captain can update their wager until
  the host reveals the question.
- `{"type": "fj_answer", "answer": "what is ...?"}` - Final Question answer;
  **captain devices only**, only after the host reveals the question and while
  answer submissions are open. One answer per team.
- `{"type": "detach"}` - polite disconnect (device removal).
- `{"type": "ping"}` - keepalive heartbeats from the browser; server replies
  `{"type": "pong"}`.

## Server -> client (unsolicited)

- `{"type": "game_started", "session": "Game Night 2026"}` - game in progress;
  buzzers become active.
- `{"type": "game_reset"}` - back to lobby (host stopped the game).
- `{"type": "buzz_open", "open": true|false}` - buzzer open/closed state
  (moderator toggle). While closed, `buzz` messages are ignored with
  `{"type": "buzz_result", "accepted": false, "reason": "closed"}`.
- `{"type": "buzz_result", "accepted": true}` - sent to the device whose buzz
  won; rejections carry `{"accepted": false, "reason": ...}` where `reason` is
  one of: `"closed"` (moderator toggled the buzzer off), `"too_late"` (another
  device already won this buzz) or `"locked"` (the live question is a boost
  locked to a different team).
- `{"type": "prompt_wager", "min": 0, "max": 1000, "question": "BOOST!"}` -
  sent to the **captain** of the boost team; opens the wager form.
- `{"type": "prompt_fj", "max_wager": 750}` - sent to **all captains**; opens
  the Final Question wager form. The question is still hidden at this point.
  A replayed prompt after reload/reconnect may also include `"wager": 500` when
  that team already saved a wager, so the phone returns to its saved state.
- `{"type": "fj_wager_accepted", "wager": 500}` - echo to the captain; the
  phone shows the saved wager on a waiting screen with a Change wager option.
  Wagers can be updated until the question is revealed.
- `{"type": "prompt_fj_answer", "wager": 500}` - sent to **all captains** when
  the host reveals the question; opens the answer form with the locked wager.
- `{"type": "prompt_closed"}` - an open prompt (wager/FJ) was closed by the
  host without an answer; forms go back to waiting.
- `{"type": "wager_accepted", "amount": 250}` - echo to the captain.
- `{"type": "fj_accepted"}` - echo to the submitting captain after their Final
  Question answer is accepted.
- `{"type": "answer_result", "correct": true, "answer": "the right answer"}` -
  sent to the devices of the team that just answered (feedback only; the real
  reveal is on the main display).
- `{"type": "team_changed", "team": {"id": "...", "name": "..."}, "captain": false}`
  - host moved this device to another team.
- `{"type": "captain_changed", "captain": true|false}` - host set/removed
  captain status for this device.
- `{"type": "kicked", "reason": "..."}` - host removed this device; the client
  stops reconnecting, clears its stored token and shows the reason with a
  "Join again" button.
- `{"type": "error", "code": "...", "message": "..."}` - catch-all for invalid
  messages (e.g. `wager` from a non-captain: code `not_captain`).

## Buzz semantics

- First valid buzz wins for the whole game flow; multiple phones on the same
  team are equivalent (the first buzzer's device lights up, the team answers).
- Buzzes are only accepted when the moderator has the buzzer open AND a
  question is live AND the team is allowed to buzz (normal board question:
  any team not locked out after a wrong answer; boost question: no buzz is
  used - after the captain's wager the assigned team has the floor directly).
- A buzz pauses all question media on the display (host-side rule 2.3);
  the client does not need to do anything. On a wrong answer the answer is
  never sent in `answer_result`; buzzers reopen for the remaining teams.

## Captaincy

Exactly one device per team is the captain (host-designated from the moderator
panel). Captains receive `prompt_wager`, `prompt_fj`, and `prompt_fj_answer`
and are the only devices whose `wager`, `fj_wager`, and `fj_answer` messages
are processed. If a captain's device detaches or is kicked, captaincy does
**not** transfer automatically - the host must appoint a new captain from the
host panel. Prompts sent to a team with no captain are simply not delivered
(the host sees this and can re-appoint). Reconnecting captains receive the
current open prompt again (`joined.prompt` is `"wager"`, `"fj"`, or
`"fj_answer"`).
