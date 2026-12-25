# NoParty Agent Guide

## Project

NoParty is a local-first, Windows-focused fork of JParty: a PyQt6 party
trivia game for the host laptop plus a Tornado WebSocket buzzer app for
phones. Games are local session folders (`session.json` + optional `media/`);
do not add J-Archive, Wayback, or other archive retrieval.

- **Runtime:** Python 3.13, PyQt6 (`QtWidgets`, `QtMultimedia`, `QtNetwork`),
  Tornado, `segno`, `numpy`, `PyAudioWPatch`, `winrt-Windows.Media.Control`.
- **Naming:** use **question** (not "clue") and **Final Question** in UI/docs.
  The internal `final_jeopardy` JSON key is retained only for compatibility.
- **UI:** point values are plain numbers (no `$` or unit suffixes). Shared
  colours/fonts/spacing live in `jparty/theme.py`; use the vector icons in
  `jparty/icons.py`. Keep the player display/board free of in-game session
  headers except the required active category/value line.
- **Sessions:** add media via `media/` relative paths only; missing audio is a
  warning, missing other media is a validation error. Preserve unknown JSON
  keys when editing sessions; saves must stay atomic.
- **Audio:** the four bundled sound cues are tracked WAV files directly in
  `jparty/data/` (`boost.wav`, `buzzer.wav`, `right.wav`, `wrong.wav`,
  44.1 kHz 16-bit stereo PCM); keep their filenames. Windows system-audio
  visualizer uses WASAPI loopback; WinRT media calls must stay bounded so the
  GUI cannot hang.
- **Tunnel:** optional Pangolin control runs only `pangolin up site` as its own
  child tree; failures must be logged and must never block/stop the app.
  Never kill unrelated `pangolin` processes or add tunnel setup/config to the
  app.

## Commands (PowerShell)

```powershell
# Run from source (live multi-screen app; do not pass --single-screen)
.\.venv\Scripts\python.exe run.py --session sessions/testgame

# Headless test suite
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short

# Validate a session folder
.\.venv\Scripts\python.exe -m jparty.session sessions/testgame

# Rebuild the Windows onedir bundle -> dist\NoParty\NoParty.exe
cmd /c build_windows.bat

```

`config.json` provides launch defaults (`session`, `port`, `public_url`,
`single_screen`, `no_audio_check`, `auto_start_tunnel`, `theme`); explicit CLI flags
override the non-theme ones. `theme` is `"fusion"` (default; neobrutalist
arcade, proposal 06) or `"classic"` (original purple/gold); selection is
startup-time and applies to the desktop UI and buzzer web app. Frozen builds read `config.json` next to `NoParty.exe`; source
runs read it from the working directory.

## Working behaviour

- Read the relevant code and tests before changing anything. Make the
  smallest change that fully solves the task; preserve existing style and
  user work. Do not broaden scope with speculative rewrites.
- Ask before adding dependencies, making network calls, or expanding build /
  release scope. Local test/build commands are fine.
- When a task leaves visual, UX, animation, copy, or gameplay behaviour open,
  explicitly ask the user how it should look/work before implementing rather
  than silently guessing. Keep asking whenever new open choices appear.
- Once code changes are complete, run the full test suite plus the relevant
  audits/quality checks for the changed surface (performance, QA/playtesting,
  security, UI/visual checks, or frozen-build smoke tests as applicable) before
  reporting the work as done. Rarely are none relevant: start at least one
  appropriate audit after normal changes, and only skip audits for genuinely
  trivial/minor changes. Report exactly what was validated and what still
  needs real-device/runtime verification.
- Treat input as untrusted: keep plain-text labels for user/game content,
  validate session/media paths, and avoid exposing local details in logs or
  crash reports. Never commit secrets, personal paths, logs, `.venv/`, or
  build outputs.
- Never use em dashes (U+2014) anywhere in code, comments, UI copy, docs,
  session data, or replies. Use a hyphen, comma, colon, or parentheses
  instead.
- Verify behaviour with focused tests and run the full suite after code
  changes. For UI/audio/media changes, validate with the real Windows Qt
  backend where possible (offscreen screenshots show tofu fonts). Rebuild
  the Windows bundle when release outputs should stay current.
- Keep durable project facts in repo docs. Do not alter the external plan or
  treat prior audit findings as current without rechecking the code.
- Use installed skills when their trigger matches:
  - `performance-engineer` - latency, hot paths, rendering, scalability.
  - `qa-expert` - risk-based test strategy, playtesting, release gating.
  - `security-auditor` - security review and hardening.
  - `creative-director` - visual quality, composition, motion/game feel, and
    real rendered screenshot/animation-frame review.
  - `ponytail` - lazy-senior minimal-change implementation.
  - `browser` - in-app browser automation and inspection.
  - `report` - filing OpenCode issues.

When a change touches visible UI, motion, or layout, run a
`creative-director` review on real rendered captures (including peak animation
and transition frames, zoomed rounded-corner crops, on-screen captures, and
multiple window sizes), not just a code/heuristic check.

## Audit/subagent behaviour

When asked to audit or run a QA/performance/security review, act
evidence-driven and read-only unless asked to fix:

1. Scope the surface and inspect the actual code/tests first.
2. Run existing checks and targeted experiments; record reproducible numbers
   or exact file/line evidence. Separate confirmed findings from hypotheses.
3. For runtime probes use alternate ports (e.g. 8096+); never kill the live
   dev app on port 8080 or processes you did not start. Keep scratch files
   out of tracked repo paths.
4. Report prioritized findings (severity, impact, smallest fix, what was
   verified vs still needs real-device/runtime verification). Do not propose
   broad rewrites for marginal gains.
