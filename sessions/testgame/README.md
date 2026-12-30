# NoParty Testgame - All Features

A ready-to-play session that exercises every NoParty feature. Start the app
directly on it:

```powershell
.\.venv\Scripts\python.exe run.py --session sessions/testgame
```

(Add `--single-screen` if you only have one monitor.)

## What is in it

- **3 teams:** Alpha Testers, Beta Buzzers, Gamma Gamers.
- **3 boards** at ×1.0 / ×1.5 / ×2.0 - test skipping/reordering them in the
  host lobby before starting.
- **75 questions** using every question type: `text`, `image`, `pixel_image`,
  `zoom_image`, `video`, `audio`, `audio_video_reveal`, `image_video_reveal`,
  `spotify`.
- **Boost questions** on every board - across the session they cover text, image,
  audio and audio-video-reveal boosts.
- A deliberately **missing audio file** (`optional_missing_audio.wav`) to
  verify audio is optional (session loads, question shows “audio unavailable”).
- **Final Question** question.

## Quick tour (Board 1 - Feature Tour)

| Category / row | What it tests |
| --- | --- |
| Text & Basics 100 | Plain text question; visible immediately, any buzz claims the floor and pauses media/effects |
| Text & Basics 200 | Negative scoring (miss a 200-point question from 0 → −200) |
| Text & Basics 300 | **Boost** (text): assign → captain wagers 0–1000 → that team gets the floor, question stays hidden until you press **Reveal question** in the host panel under the question text |
| Text & Basics 400 | Image question (`image_rainbow.png`) |
| Text & Basics 500 | **Boost** image question |
| Effects 100 | `pixel_image` slow reveal (60 px blocks, 10 s) |
| Effects 200 | `pixel_image` faster reveal (20 px blocks, 5 s) |
| Effects 300 | `zoom_image` slow zoom-out (×8 → ×1, 10 s) |
| Effects 400 | `zoom_image` faster zoom (×4 → ×1.2, 6 s) |
| Effects 500 | Long `pixel_image` reveal (10 px blocks, 20 s) for Pause / Replay / speed testing |
| Audio 100–200 | `audio` clip (`beeps.wav`); buzz pauses it |
| Audio 300 | Missing audio → warning only, placeholder on display |
| Audio 400 | **Boost** audio question |
| Audio 500 | Pause / Resume / Stop / Replay controls |
| Video & Reveal 100 | `image_video_reveal`: image first; the answer video appears after a correct answer or “Show answer” (not on a wrong answer), with the answer caption beneath it |
| Video & Reveal 200–300 | `video` clip (`video_clip.mp4`); buzz pauses at frame, resume/replay |
| Video & Reveal 400 | `audio_video_reveal`: single video file; audio plays with the picture hidden first; the video appears after a correct answer or “Show answer” (not on a wrong answer), with the answer caption beneath it |
| Video & Reveal 500 | **Boost** `audio_video_reveal` |
| Spotify & Controls 100–200 | `spotify`: **Spotify** opens the `spotify:` URI directly in the desktop app; buzz explicitly pauses Spotify (Windows media session) and judging/resume continues it; closing the question pauses it |
| Spotify & Controls 300–500 | Custom point adjust, mixed image, wrong-answer flow (answer hidden, other teams can still buzz; host decides “Show answer” / Close question) |

## Timed effects / media notes

- **Pixelation** starts at `pixel_size` px blocks and shrinks to clear over
  `duration` seconds.
- **Zoom** uses the legacy `start_zoom`/`end_zoom` fallback here and zooms out to `end_zoom` over `duration`
  seconds.
- **Any buzz** freezes video/audio/effects at their current frame immediately;
  judging (or the host Pause/Resume) continues from there.
- **Text question reading confirmation:** text questions show **Question read** in
  the host panel (or press Spacebar when the host window is focused). An early
  buzz hides the text card, plays the buzzer immediately, and still lets the
  host judge Correct/Wrong. A correct early answer shows the question again for
  reading before **Show answer** reveals it; a wrong one reopens the buzzers.
  Media, effect, image and Spotify questions buzz immediately with no read
  step; boost questions use **Reveal question** instead. An active accidental
  buzz can be cleared with **Reset buzz** (no score change, media resumes,
  buzzers reopen). During onboarding the host team cards show each team's
  total buzzer-test count. Spacebar is reserved for text-read confirmation;
  Enter activates a focused host button.
- **Wrong answers don't reveal the answer.** The buzzed team is locked out of
  that question and the buzzers reopen for the remaining teams; the answer (and any
  `audio_video_reveal` / `image_video_reveal` video) only appears on a correct
  answer or when the host presses **Show answer**.
- **Boosts skip the buzz and hide the question:** assign the boost, let the
  captain wager; the team has the floor immediately, but the question (and its
  media) stay hidden on the player display until the host presses **Reveal
  question** in the host panel under the question text.
- **Board advance is host-driven:** after the last question on a board closes, a
  host banner offers **Next board** (or **Start Final Question** on the last
  board, in the same place). The fixed stage bar's **Next stage**/dropdown can
  also jump to another board or Final Question directly.
- **Media controls live in the clicked question tile:** only Play/Pause,
  Replay, and for `pixel_image`/`zoom_image` the one/two/three-triangle effect
  speed toggle (or Play/Pause + Spotify for Spotify questions) appear there. Shared
  controls - Correct / Wrong, Show answer, Close question and the boost controls
  (Assign / Reveal question / Cancel) - stay in the host panel under the
  question text; **Show join QR** swaps the player display back to the lobby
  QR between questions.
- **Host question text size:** A- / A+ buttons at the top-right of the host
  panel's **Current question** box resize only its question and answer text
  together across five steps and remember the chosen size for the app run.
- Video/audio files were generated by `scripts/make_testgame.py` (Qt images,
  standard-library WAVs, ffmpeg MP4s). Re-run it to regenerate everything.

## Buzzer / remote play

- Phones on the same Wi-Fi: scan the QR code or open the LAN URL shown on the
  lobby screen, enter the room code and pick a team.
- Phones anywhere: see `docs/pangolin-setup.md` for exposing the laptop's
  port 8080 through your Pangolin server, launching with `--public-url` or
  `public_url` in `config.json`, and the built-in **Start tunnel / Stop tunnel**
  control.
