<img src="resources/icon.png" align="right" height="100"/>

# NoParty

NoParty is a local-first fork of [JParty](https://github.com/stuartthomas25/JParty) for playing a _Jeopardy!_-style party game with phones as buzzers.

Unlike upstream JParty, NoParty does **not** download games from J-Archive or the Wayback Machine. Games are self-contained local **session folders**: a `session.json` plus optional media files (normally in `media/`). Everything runs from the host laptop, including the buzzer web app and WebSocket server.

## Screenshots

Screenshots below use the default `fusion` theme.

| Lobby | Onboarding: Start |
| --- | --- |
| ![Lobby QR screen](screenshots/lobby.png) | ![Onboarding start](screenshots/onboarding-start.png) |
| **How to play** | **Buzzer test** |
| ![How to play](screenshots/onboarding-basics.png) | ![Buzzer test](screenshots/onboarding-buzzer.png) |
| **Ready** | **Player board** |
| ![Ready](screenshots/onboarding-ready.png) | ![Player board](screenshots/board.png) |
| **Question** | **Answer reveal** |
| ![Question card](screenshots/question.png) | ![Answer reveal](screenshots/question-answer.png) |
| **Final Question** | **Final Question review** |
| ![Final Question screen](screenshots/final.png) | ![Final Question review](screenshots/final-review.png) |
| **Host board and moderator panel** | **Host question view** |
| ![Host window](screenshots/host-board.png) | ![Host question view](screenshots/host-question.png) |

![Host window with Final Question open](screenshots/host-final.png)

## Requirements

- **Windows 10/11** for the full feature set: the WASAPI system-audio visualizer uses `numpy` and `PyAudioWPatch`, and explicit Spotify play/pause uses `winrt-Windows.Media.Control`. Core Qt game logic and the test suite can run on Linux/macOS with platform-appropriate dependencies; CI runs the headless test suite on Windows, the supported target for play.
- **Python 3.13** (as used by `environment.yml` and CI).
- Dependencies from `requirements.txt`:
  - `PyQt6`, `tornado`, `segno` - UI, buzzer server, QR codes
  - `numpy`, `PyAudioWPatch` - Windows WASAPI loopback audio visualizer
  - `winrt-Windows.Media.Control` - explicit Windows media-session control for Spotify
  - `pyinstaller` - Windows build
- `requirements-dev.txt` adds `pytest`.
- Two displays recommended (host panel + player display), or use `--single-screen`.
- A phone/tablet per team on the same network, or remote phones through an HTTPS tunnel.
- Optional: the [Pangolin](https://pangolin.net) CLI on `PATH` if you want NoParty's built-in `pangolin up site` Start/Stop control.

## Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe run.py
```

With the bundled `config.json`, NoParty starts on `sessions/testgame`. If no `session` is configured (or `config.json` is absent), it loads `sessions/sample` if present, otherwise the first valid session under `sessions/`; if none are valid the lobby opens with no session loaded and you can pick/create one there.

### Command-line flags

| Flag | Meaning |
| --- | --- |
| `--session PATH` | Load a specific session folder (must contain `session.json`). |
| `--single-screen` | Use one display: maximized host window plus a windowed player display. |
| `--no-audio-check` | Continue even if no audio output device is detected. |
| `--public-url URL` | Public HTTPS base URL for the lobby QR/link (for example a Pangolin tunnel). |
| `--port PORT` | Buzzer server port (default `8080`). |

Flags override `config.json` defaults. `auto_start_tunnel` has no command-line flag; set it in `config.json`.

### `config.json`

NoParty reads optional launch defaults from `config.json` **next to `NoParty.exe`** in a frozen build, or from the **current working directory** when run from source. Relative `session` paths resolve relative to the config file's folder. Missing/bad values are logged and ignored.

```json
{
  "session": "sessions/testgame",
  "port": 8080,
  "public_url": "",
  "single_screen": false,
  "no_audio_check": false,
  "auto_start_tunnel": false,
  "theme": "fusion"
}
```

| Field | Type | Description |
| --- | --- | --- |
| `session` | string | Session folder to load at startup. |
| `port` | int `1`–`65535` | Buzzer server port (default `8080`). |
| `public_url` | string | Optional public HTTPS URL used for the primary join link/QR. |
| `single_screen` | bool | Same as `--single-screen`. |
| `no_audio_check` | bool | Same as `--no-audio-check`. |
| `auto_start_tunnel` | bool | Start `pangolin up site` with NoParty (default `false`). |
| `theme` | string | Visual theme for the desktop app and phone buzzer: `fusion` (default, neobrutalist arcade) or `classic` (original purple/gold). Missing or unknown values fall back to `fusion`. |

## Build for Windows

With `.venv` populated from `requirements.txt`:

```powershell
.\build_windows.bat
```

This runs PyInstaller with `NoParty.spec` and produces:

```text
dist\NoParty\NoParty.exe
dist\NoParty\config.json      (copied from the repo root)
dist\NoParty\sessions\        (copied from the repo's sessions/)
```

## Sessions

A session is just a folder:

```text
sessions\my-game\
  session.json
  media\          (optional; referenced by relative paths)
```

- `session.json` is validated on load. It defines teams (any number ≥ 1), boards (5×5), multipliers, questions, and the final question.
- Media paths are relative to the session folder and may not escape it. Missing non-audio media fails validation; missing audio is only a warning.
- Question types: `text`, `image`, `pixel_image`, `zoom_image`, `video`, `audio`, `audio_video_reveal`, `image_video_reveal`, and `spotify`.
- Question values are computed from row and board multiplier; they are not stored in JSON.
- **Naming:** the player-facing feature is **Final Question**, and questions are called questions. The internal JSON/code key `final_jeopardy` exists for compatibility only.
- Validate a session with:
  ```powershell
  .\.venv\Scripts\python.exe -m jparty.session sessions/my-game
  ```

Bundled sessions:

- `sessions/sample` - compact starter session with text/image/pixel/zoom/audio and boosts.
- `sessions/testgame` - full feature tour covering every question type, boosts, a missing-audio case, and Final Question; see [`sessions/testgame/README.md`](sessions/testgame/README.md).

See [`docs/authoring-guide.md`](docs/authoring-guide.md) for the complete JSON schema, validation rules, and the built-in GUI session editor.

## Phones, buzzers, and remote play

- NoParty serves a buzzer web app and WebSocket endpoint (`/`, `/buzzersocket`) on the host laptop.
- The lobby shows a **4-character room code** and QR code. Phones open the URL (with `?room=CODE` pre-filled), enter a name, and pick a team.
- Multiple phones can join the same team. Devices are remembered with a cookie; the host can move, kick, or appoint one **captain per team** from the moderator panel.
- By default the link is the host's LAN address. Setting `public_url` (or `--public-url`) makes the public HTTPS URL the primary QR/link while still showing the LAN address as a local fallback.
- For remote phones, expose the laptop's port through your own Pangolin HTTPS tunnel/WSS setup. See [`docs/pangolin-setup.md`](docs/pangolin-setup.md). No Pangolin setup is bundled.
- If you use the built-in tunnel control, NoParty assumes you already have a working `pangolin up site` on `PATH` and configured in Pangolin. The moderator panel has a **Start tunnel / Stop tunnel** toggle; `auto_start_tunnel` starts it with the app. NoParty starts only `pangolin up site`, logs failures and keeps running locally, and stops only its own child process tree on exit. No tunnel configuration is created or managed by NoParty.

If LAN phones cannot reach the QR link, check that they are on the same Wi-Fi network and allow Python through Windows Defender Firewall on private networks, or use the Pangolin HTTPS tunnel.

## Gameplay features

- Flexible team count (add, rename, or remove teams in the lobby/panel), with any number of phones per team. The lobby and onboarding start/ready pages use the same compact team-card strip as the board scoreboard, with connected player names listed horizontally inside each team card instead of scores.
- Host opens/closes buzzers and adjudicates questions; a buzz pauses playing media/effects in place. An accidental active buzz can be released with **Reset buzz** without scoring or locking out the team; it resumes media and reopens eligible buzzers. On `pixel_image` and `zoom_image` questions, both host media control bars include an icon-only speed toggle that cycles the running reveal through 1x, 2x, and 3x (one, two, or three play triangles) and resets to 1x for each newly opened question. The Current question box in the host panel has A- and A+ buttons that resize only its question and answer text together across five steps, keeping the chosen size for the rest of the app run.
- **Pre-game onboarding pages:** Start (large title + compact team roster strip), How to play (illustrative mini board), Buzzer test (stage-style team columns with chunky player pills; every player's pill and team card lights up on every buzz, with unlimited repeat buzzes and a buzzer cue each time; the host panel team cards show each team's onboarding buzz count (e.g. "2 buzzes") for picking the first team), and Ready (next advances to board 1). Before the first question has been opened, **Previous** from Board 1 steps back into onboarding; once any question is opened, onboarding stays one-way and Reset to lobby replays it.
- **Unified moderator flow:** **Previous / Next** buttons and a stage dropdown jump across onboarding pages, boards and the Final Question. Board changes build up via a diagonal top-left → bottom-right tile wave.
- **Mid-game buzzer test:** the moderator panel's compact two-row controls include a **Test buzzers** toggle during boards. It temporarily shows the buzzer test page with all phones able to buzz repeatedly, clears any join QR, locks stage/tile/advance actions, and returns to the exact board in progress (blocked while a question is open).
- **Question-style Final Question:** the Final Question uses the same card stage and cream FlipCard as normal questions, and its controls live inside the **Current question** box (no separate Final Question panel).
- **Boost questions** replace Daily Doubles: assign the boost to a team, that team's **captain** wagers 0–1000, then the host reveals the hidden question; the assigned team has the floor.
- **Text question reading:** text questions stay visible while the host reads them. An early buzz before confirmation still starts the answer immediately: the buzzer sounds, the text hides (empty card, keeping any buzzed-in sticker), and Correct/Wrong are available. If judged correct, the question reappears so the host can finish reading before **Show answer** reveals the answer; a wrong early answer reopens the buzzers, and **Question read** or **Spacebar** can reveal the text manually (Space is reserved for this, while Enter activates focused host buttons). Media, effect, image and Spotify questions skip read confirmation and simply pause media/effects on buzz. Only usable read/media actions appear in the host panel's shared contextual row; unused buttons are hidden rather than left disabled. Boost questions use **Reveal question** instead.
- **Wrong answers** lock out only the team that answered wrong and reopen buzzers for remaining teams; the answer is not revealed until a correct answer or **Show answer**.
- Supports **image**, **video**, **audio**, **pixel_image**, **zoom_image**, **audio_video_reveal**, **image_video_reveal** and **Spotify** questions; media fills the question tile, non-text answers stay visible as a compact caption beneath the media, `audio_video_reveal` plays its video's audio with the picture hidden during the question, then reveals the video; both reveal types show their video only on resolution/show-answer, not on a wrong answer. On the player display, the main question/media card fills the space between the header and team cards (the gap beneath the card matches the gap above it), and Correct/Wrong floats as a compact badge in the card's top-right corner without resizing the card. Effect questions support per-keyframe pixel-size (pixel_image) and zoom/focus (zoom_image) timelines with ease or linear segments.
- The question header keeps the category on the left and the value pinned to the right edge, so changing category length never moves the score number.
- Question and answer text (including Final Question) can have optional English and German versions. The moderator panel has independent Host text and Display text language selectors that switch live at any point, with English fallback for missing translations; the editor exposes them as English and Deutsch tabs.
- **Spotify** questions open the host's desktop Spotify app from a `spotify:` URI; optional `?t=` timestamps are applied best-effort by seeking Spotify through Windows media controls after the track loads. The host gets explicit play/pause controls (not a toggle) and an auto-ranging audio visualizer driven by Windows WASAPI system loopback that adapts to quiet or loud playback.
- **Final Question** runs in stages: the category is shown first while captains wager (editable until reveal, capped by score and up to 1000 when negative), then the host reveals the question once every team has wagered and captains answer. The host starts review and judges teams in ascending score order to reach a winner or tie; a locked wager with no answer loses the wager.
- Host-driven board advance: after the last question on a board, the host chooses **Next board** or **Start Final Question**; boards can also be skipped/reordered in the lobby.
- **Settings…** dialog during play updates upcoming/current board multipliers dynamically and can skip future boards.
- Lobby session picker, host panel score adjustments, and the built-in session editor (with a resizable preview sidebar, live effect previews, timeline scrubbing, pixel and zoom keyframe timelines/inspectors with ease or linear segments, a focus-path map, video scrubbing, and a fullscreen in-game media preview at final player-display size) are included; for the detailed host checklist see [`docs/manual-checklist.md`](docs/manual-checklist.md) and the wire format in [`docs/buzzer-protocol.md`](docs/buzzer-protocol.md).

## Assets and license

- NoParty is a fork of [JParty](https://github.com/stuartthomas25/JParty) and is licensed under the GNU GPLv3; see [`LICENSE`](LICENSE).
- The four bundled sound cues live in `jparty/data/` as tracked WAV files - `boost.wav`, `buzzer.wav`, `right.wav`, `wrong.wav`.
- The bundled session media in `sessions/` is generated by the scripts in `scripts/` (for example `make_testgame.py`).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

Current suite: **439 tests** (verified passing in this checkout).
