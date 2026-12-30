# Creating a NoParty session

A NoParty _session_ is a plain folder containing a `session.json` file and,
optionally, a `media/` directory with the files its questions refer to. There
is no binary format and no build step: you write JSON (and copy media files),
run the validator, and the session is ready to play.

Players join a running game with the room code shown by the host and pick one
of the session's teams; questions assigned as boosts are answered by a single
team, wagered by that team's captain. This guide covers everything you need
to author a session from scratch or from the bundled sample.

## 1. Folder layout

Each session is one folder:

```text
sessions/
  my-game/                  <- the session folder
    session.json            <- the whole game definition
    media/                  <- optional; media files live here by convention
      space.png
      tone.wav
      clip.mp4
```

Rules:

- `session.json` must sit directly inside the session folder.
- Media paths in the JSON are **relative to the session folder** (for
  example `"media/space.png"`) and **may not escape it** - no absolute paths
  and no `..` segments. The validator rejects those even if the file exists.
- `media/` is the conventional place for referenced files, but any path
  inside the session folder works as long as it stays inside it.
- A session with only `text` questions needs no `media/` directory at all.

## 2. Top-level JSON fields

`session.json` is a single JSON object with five fields:

| Field             | Type   | Rule                                                                 |
| ----------------- | ------ | -------------------------------------------------------------------- |
| `schema_version`  | int    | Must be `1`.                                                         |
| `name`            | string | Non-empty; shown in the app and used in the `game_started` message.  |
| `teams`           | list   | At least 1 entry, each `{"id": ..., "name": ...}`; non-empty names and **unique ids**. |
| `boards`          | list   | At least 1 board (see [Boards](#3-boards-and-question-values)).         |
| `final_jeopardy`  | object | `{"category", "question", "answer"}`, all non-empty strings.        |

Team `id`s are stable identifiers players' devices bind to when they join;
pick short, memorable strings (`"alpha"`, `"quokkas"`, ...) and keep them
unique. Team `name`s are the display labels.

Skeleton (boards abbreviated - see the next section for the full shape):

```json
{
  "schema_version": 1,
  "name": "Game Night 2026",
  "teams": [
    {"id": "alpha", "name": "Team Alpha"},
    {"id": "beta", "name": "Team Beta"}
  ],
  "boards": [
    {
      "id": "board-1",
      "name": "Round 1",
      "multiplier": 1.0,
      "categories": [ "... exactly 5 categories ..." ]
    }
  ],
  "final_jeopardy": {
    "category": "Final Topic",
    "question": "...",
    "answer": "..."
  }
}
```

## 3. Boards and question values

Each entry in `boards` has `id` (non-empty string, **unique** across
boards), `name` (non-empty string) and `multiplier` (a finite number > 0;
if omitted it defaults to `1.0`). Every board has **exactly 5 categories**,
and every category has **exactly 5 questions** - a 5x5 board, 25 questions.
Category names must be non-empty strings.

```json
{
  "id": "board-1",
  "name": "Warm-Up Round",
  "multiplier": 1.0,
  "categories": [
    {
      "name": "History",
      "questions": [
        {"id": "b1c1q1", "type": "text", "question": "...", "answer": "..."},
        {"id": "b1c1q2", "type": "text", "question": "...", "answer": "..."},
        {"id": "b1c1q3", "type": "text", "question": "...", "answer": "..."},
        {"id": "b1c1q4", "type": "text", "question": "...", "answer": "..."},
        {"id": "b1c1q5", "type": "text", "question": "...", "answer": "..."}
      ]
    }
  ]
}
```

> In this snippet only the first category is spelled out; a real board
> needs four more, each with exactly five questions.

### Question values are computed, not stored

Do **not** write a `value` (or `points`) field in the JSON - the validator
rejects unknown question fields. A question's value is computed at load time
from its row and the board `multiplier`:

```text
value = [100, 200, 300, 400, 500][row] * multiplier     (rounded to int)
```

where `row` is 0 for the first question in a category, …, 4 for the last.
Examples:

| Multiplier | Row values                     |
| ---------- | ------------------------------ |
| `1.0`      | 100 / 200 / 300 / 400 / 500    |
| `1.5`      | 150 / 300 / 450 / 600 / 750    |
| `2.0`      | 200 / 400 / 600 / 800 / 1000   |

## 4. Questions

Every question has these fields:

| Field      | Rule                                                                 |
| ---------- | -------------------------------------------------------------------- |
| `id`       | Non-empty string, **unique across the whole session** (all boards).  |
| `type`     | One of the question types below.                                     |
| `question` | Non-empty string; the English question as shown/read aloud.          |
| `answer`   | Non-empty string; the English correct response.                      |
| `boost`    | Optional boolean (default `false`). See below.                       |
| `translations` | Optional language blocks. Currently only `de` is supported, with non-empty `question` and `answer` strings: `{"de": {"question": "...", "answer": "..."}}`. Missing translations fall back to English. |

Question `id`s are often written systematically, e.g. `b1c2q5` = board 1,
category 2, question 5, which makes them easy to keep unique as you edit.

### Boost questions

`boost: true` replaces the classic Daily Double: the moderator assigns
that question to one team, and that team's **captain** (the one designated
captain device for the team) wagers an amount from **0 to 1000** before
answering. Other teams cannot buzz on a boost question. Leave `boost` out
(or set it to `false`) for a normal question anyone can buzz on.

### Question types and their extra fields

On top of the common fields above, each `type` allows exactly the fields
listed here. **Unknown/extra fields for a type are rejected by the
validator**, so don't add fields a type doesn't use (for example, an
`image` on a `text` question, or a stray `value` anywhere).

| Type                 | Extra fields                                                                 |
| -------------------- | ---------------------------------------------------------------------------- |
| `text`               | - none.                                                                      |
| `image`              | `image` (required): path to the picture shown with the question.                 |
| `pixel_image`        | `image` (required) and `duration` (seconds > 0, default `12`); either legacy `pixel_size` (int 2..1000000, default `40`) for a linear reveal from that block size to clear, or `keyframes`: 2 to 128 objects with strictly increasing `percent` (`0`..`100`), `pixel_size` (int 1..1000000, where `1` is clear), and optional `easing` (`ease` default, or `linear`). Pixel block sizes are measured in source-image pixels, so the editor preview, fullscreen preview, and player display show the same mosaic at any screen size. Each keyframe's easing applies to the segment toward the next keyframe. |
| `zoom_image`         | `image` (required) and `duration` (default `12`). Either legacy fields `start_zoom` (default `6`), `end_zoom` (default `1`), `focus_x` / `focus_y` (`0`..`1`, default `0.5` = centre) with `1000000 >= start_zoom > end_zoom >= 1`, or `keyframes`: 2 to 128 objects with strictly increasing `percent` (`0`..`100`), `zoom` (`1`..`1000000`), `focus_x` / `focus_y` (`0`..`1`), and optional `easing` (`ease` default, or `linear`). Each keyframe's easing applies to the segment toward the next keyframe; zoom and focus move in straight lines between keyframes. |
| `video`              | `video` (required): path to the clip shown with the question.                    |
| `audio`              | `audio` (required in the JSON): path to the clip played with the question. A missing audio file is only a **warning** at load time, not an error (see [Media rules](#5-media-rules)). |
| `audio_video_reveal` | `video` (required): a single video file with an audio track. Its audio plays with the picture hidden during the question; the video is revealed when the answer resolves. |
| `image_video_reveal` | `image` + `video` (both required): the image is shown during the question, and the video is revealed when the answer resolves. |
| `spotify`            | `url` (required): must start with `https://open.spotify.com/` or `spotify:`. The host plays it manually on their own device; the app only stores the link. An optional timestamp (`?t=15`, `?t=1m30s`, or `#0:15`) is applied best-effort on Windows by seeking Spotify through Windows media controls once the target track is active; unsupported clients start at 0:00. |

For any non-text media question, the media stays visible when the answer is
revealed and the answer text appears as a compact caption underneath it
(the caption sits under the image, video, visualizer, or revealed video).
The two reveal types only swap in their hidden video (and play it) on a
correct answer or **Show answer**, never on a wrong answer.

A few examples:

```json
{
  "id": "b1c2q5",
  "type": "pixel_image",
  "question": "This animal's stripes are as unique as a fingerprint - no two are alike. Which big cat is being revealed?",
  "answer": "The tiger.",
  "image": "media/pixel.png",
  "duration": 8,
  "keyframes": [
    {
      "percent": 0,
      "pixel_size": 24,
      "easing": "ease"
    },
    {
      "percent": 55,
      "pixel_size": 8,
      "easing": "linear"
    },
    {
      "percent": 100,
      "pixel_size": 1
    }
  ]
}
```

```json
{
  "id": "b2c3q3",
  "type": "zoom_image",
  "question": "This image starts far away and slowly zooms in. Which ancient stone circle in England is revealed?",
  "answer": "Stonehenge.",
  "image": "media/zoom.png",
  "duration": 10,
  "keyframes": [
    {
      "percent": 0,
      "zoom": 8,
      "focus_x": 0.38,
      "focus_y": 0.55,
      "easing": "ease"
    },
    {
      "percent": 55,
      "zoom": 3,
      "focus_x": 0.45,
      "focus_y": 0.55,
      "easing": "linear"
    },
    {
      "percent": 100,
      "zoom": 1.5,
      "focus_x": 0.5,
      "focus_y": 0.55
    }
  ]
}
```

```json
{
  "id": "b1c4q1",
  "type": "image_video_reveal",
  "question": "Guess the hidden clip from the image. What is the name of the show?",
  "answer": "MYSTERY SHOW",
  "image": "media/clue.png",
  "video": "media/reveal.mp4"
}
```

```json
{
  "id": "b2c4q2",
  "type": "text",
  "question": "In bowling, how many pins are set up on the lane?",
  "answer": "Ten.",
  "boost": true
}
```

## 5. Media rules

- **Relative paths only.** Media paths are resolved against the session
  folder. Absolute paths and paths containing `..` are rejected, so a
  session folder stays self-contained and portable.
- **Non-audio media must exist** when the session loads. A missing image
  or video file is an error and the session will not load (including the
  video of `audio_video_reveal` and both fields of `image_video_reveal`).
- **Missing audio files are only a warning.** The session still loads and
  the question simply plays without sound, so placeholder or optional audio is
  safe to reference.
- Common formats: **PNG/JPG** for images, **MP4/WebM** for video and
  **WAV/MP3** for audio. These are recommendations, not extensions the
  validator enforces; actual playback depends on what the display machine
  supports.
- Audio playback in particular depends on the host OS's QtMultimedia
  backend, so test audio questions on the machine you will host from. If a
  format has no backend there, the question still loads (missing/unplayable
  audio never blocks the game).

## 6. Validation

Validate a session from the repo root with the bundled CLI. Use the
virtualenv interpreter if you have one, otherwise plain `python`:

```powershell
.\.venv\Scripts\python.exe -m jparty.session sessions/sample
```

```bash
python -m jparty.session sessions/sample
```

Replace `sessions/sample` with your session folder. A valid session prints
one `OK` line and exits with status 0:

```text
OK   sessions/sample: 'Sample Game Night', 3 teams, 3 boards x 5x5 (75 questions), 1 final question
```

On failure it prints `FAIL <folder>` followed by **every** problem found -
the validator reports all errors together in a single run, so you can fix
them all at once instead of one run per error. Typical problems include a
wrong `schema_version`, duplicate team/board/question ids, a board that is
not exactly 5x5, an unknown field for a question type, an out-of-range
effect setting, a media path escaping the session folder, or a missing
non-audio media file. Fix the listed items (paths in the messages use
positions such as `boards[0].categories[2].questions[4]`), then re-run.

## 7. Sample session walkthrough

`sessions/sample` is a complete, valid session you can copy as a starting
template:

```text
sessions/sample/
  session.json
  media/
    checker.png
    pixel.png
    space.png
    tone.wav
    zoom.png
```

- **Session name:** `Sample Game Night`
- **Teams:** Quizzy Quokkas (`quokkas`), The Snack Pack (`snackpack`) and
  Neon Narwhals (`narwhals`)
- **Boards:** Warm-Up Round (multiplier `1.0`, values 100–500), Double
  Trouble (multiplier `1.5`, values 150–750) and Champion Round
  (multiplier `2.0`, values 200–1000), each a full 5x5 board.
- **Question mix:** mostly `text`, plus a `pixel_image` (tiger) and a
  `zoom_image` (Stonehenge) with custom effect settings, `image` questions
  (space view, checkerboard) and an `audio` question (a short two-note tone).
- **Boost questions:** three `boost: true` questions - the bowling-pins question
  in Double Trouble, the Hamlet question in Champion Round, and a "Would You
  Rather" question in Champion Round.
- **Final Question:** category "Party Legend".

`final_jeopardy` also accepts the same optional `translations` object for its
`question` and `answer` fields. Category names are not translated. In the
host panel, the two language selectors independently choose the question and
answer language shown to the host and on the player display; choices stay for
the rest of the app session and reset to English on restart.

The placeholder images and tone were generated by
`scripts/make_sample_media.py`, a pure-Python script (PNGs written with
`zlib`/`struct`, the tone with the built-in `wave` module, no PIL needed).
Re-running it regenerates the same five files in `sessions/sample/media/`:

```powershell
.\.venv\Scripts\python.exe scripts\make_sample_media.py
```

To use the sample as a template, copy the whole folder, then edit the
copies of `session.json` and `media/`:

```powershell
Copy-Item -Recurse sessions/sample sessions/my-game
```

Keep the question-id pattern (`b<board>c<category>q<row>`) or any other
consistent scheme, and replace or delete media files your edited questions
no longer reference.

## 8. Editing in the app

The host lobby also has a built-in GUI editor - no JSON needed:

- Question and Final Question editors include **English** and **Deutsch**
  tabs for question and answer text. German is optional; if one German field
  is filled, both must be filled before saving.
- **New session…** asks for a name and a parent folder, then opens the
  editor with a valid 5×5 skeleton session (two placeholder teams, one
  board). Saving writes `session.json` into a fresh folder under the parent.
- **Edit session…** opens the currently loaded session for editing.

The editor has three tabs:

- **Teams** - add, rename and remove teams (ids are generated from names).
- **Boards** - add/remove boards, set the board name and multiplier, click a
  category header to rename it, and click any question cell to edit the
  question. The question editor exposes the type picker, question/answer, the
  boost flag, media pickers (chosen files are copied into the session's
  `media/` folder), the Spotify link field, the image/video fields for
  reveal questions, and the pixelation/zoom parameters. The grid always
  previews the computed question values for the
  current multiplier.
- **Final Question** - category, question and answer.

Saving validates everything with the same rules as the CLI validator and
refuses to write if any required field or non-audio media file is missing.
After a successful save the lobby reloads the session automatically.

## 9. Quick-start checklist

1. **Copy the sample folder** (or create a new folder) under `sessions/`
   and keep `session.json` plus a `media/` directory side by side.
2. **Edit the top level:** set `schema_version` to `1`, give the session a
   `name`, define your `teams` (unique ids), and write the
   `final_jeopardy` category/question/answer.
3. **Edit the boards:** each board needs an `id`, `name` and `multiplier`,
   exactly 5 categories with exactly 5 questions each. Remember question
   values come from the multiplier - never store them. Mark any boost
   questions with `"boost": true`.
4. **Add media files** to `media/` and reference them with relative paths
   such as `"media/space.png"`. Only add fields the question type allows.
5. **Run the validator** from the repo root and fix everything it reports:

   ```powershell
   .\.venv\Scripts\python.exe -m jparty.session sessions/my-game
   ```

6. **Start the app** and pick your session on the welcome screen. Share
   the room code with players so their devices can join and choose a team.
