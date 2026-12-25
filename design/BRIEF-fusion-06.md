# Proposal 06 - Fusion: 01 Neobrutalism × 05 Neo-Brutal Arcade

User-selected direction (2026-12-25): a fusion of proposal 01 (Neobrutalism,
the base) and proposal 05 (Neo-Brutal Arcade, the arcade flavour). The user
annotated the two round-2 contact sheets:
`design/references/annotations-01-05.png` (green = keep / good, red = remove).

## What the user marked

**Keep / likes (green or "YES"):**
- 05's pixel font - especially the big Press Start 2P `PARTY` room code
  ("YES Pixel font I like").
- 05's score strip style ("I really like the style of the scores here"): cream
  card, coloured team tab on the left, team name on the left, score in its own
  bordered box on the right.
- 01's host preview boost marker ("keep the underline for boost"): keep a clear
  underline-style marker on boosted questions in the host preview (and use the
  same underline language for boost across board/editor instead of random
  star stickers).
- 01's overall clean neobrutalist construction, hierarchy and TV legibility.

**Remove (red X / notes):**
- "no random stars": remove ALL decorative stars (01's welcome star, the
  orange/red/yellow stars around question/buzzed/reveal/final, selected-tile
  star tags, 05's corner stars). No random star stickers anywhere.
- "random boxes are too much" / "no double border or random adon things":
  remove 05's cabinet bezel / double-border frames, marquee bulb dots rows, and
  decorative corner stars. One clean 4px black border per card is the rule.
- Keep the screen clean: no baubles, no invented microcopy, no decorative
  sticker boxes on stage cards (no "QUESTION!" / "FINAL!" / "ANSWER!" corner
  stickers). Only functional labels (active category/value line, buzzed-in tag,
  status, legends).

**User question:** "I really like the pixel font of 05 and we had more of it for
the score numbers before, why did we get rid of that?" - round-2 removed tiny
pixel score chips because the director found the small pixel numerals unreadable
at 3 m. For the fusion, bring the pixel font back for the big TV readouts
(score numbers and board values) at sizes that stay legible, while dense host /
editor controls keep Space Grotesk 700.

## The fusion system

Base = **01 Neobrutalism** (construction, layout, readable typography, host
panel, editor, press-down interactions). Flavour = **05's arcade palette +
Press Start 2P display type + score-card / ticket shapes**.

### Tokens
- Paper `#FFF4D6` (warm cream; flat, no halftone/dots needed), card/cream
  `#FFFBF0`, white `#FFFFFF`, ink `#101014`.
- Accents: arcade yellow `#FFD23F`, coral `#FF5252`, blue `#2196F3`, mint
  `#3DDC97`, orange `#FF9800`. (Optional violet `#7C3AED` only if needed;
  category colours are yellow/blue/coral/mint/orange like 05's board.)
- Text: ink on all bright fills; white only on ink/black. Keep AA (4.5:1 body,
  3:1 large/UI). Category headers, values, buttons must pass.
- Shape: 4px solid ink borders on cards/TV controls, 3px on dense host/editor
  controls; radius 0; hard zero-blur offset ink shadows (4–8px); press-down
  hover/active exactly like 01 (`translate(-2px,-2px)` + bigger shadow; active
  `translate(4px,4px)` + zero shadow; 100ms ease; disabled under
  `prefers-reduced-motion`).
- Focus: 4px ring with offset; inverted (yellow/white) ring on ink/black fills.

### Typography
- **Space Grotesk 400/700** (Google Fonts): all questions, answers, team names,
  host panel, editor fields, labels, body, buttons, roster. Same sizes/weight as
  01's successful TV typography (question ~164px, final ~108px answer ~148px,
  etc.).
- **Press Start 2P** (Google Fonts): the arcade accent, used generously but
  where it stays legible:
  - `NoParty` wordmark (welcome marquee bar; small lockup in host/editor title
    is nice but not required),
  - `PARTY` room code (huge, ~120px),
  - `BUZZ` phone button,
  - TV board values (all 100–500; e.g. ~50–58px) - test legibility,
  - TV team score numerals (e.g. ~38–44px inside the boxed score area),
  - small `ROOM CODE` label only (no invented "SCAN TO JOIN" label or cue -
    the real lobby has none).
  Dense host preview values, host team scores, editor grid values, steppers and
  any long copy stay Space Grotesk 700.

## Screen-by-screen direction

Reuse 01's screen structure and copy (see `design/BRIEF.md` and
`design/proposals/01-neobrutalism/mockup.html`) with these fusion changes:

1. **`welcome`** (1920×1080): 05-style yellow marquee header bar with a 4px ink
   border + hard shadow, pixel `NoParty` wordmark and a `Sample Game Night` tag
   (no bulbs, no dot row). Below: left cream ticket panel with ROOM CODE label,
   giant pixel `PARTY`, dashed perforation rule, join URL and local fallback
   (NO "Scan to join" text/label/cue - the real lobby has none); right cream QR
   card with QR. Bottom: three ticket
   team cards (coloured left tab, team name, players) - quizzy yellow tab, snack
   coral tab, narwhals blue tab. No stars/doodles/cabinet illustration.
2. **`board`** (1920×1080): 01's 5 category headers (yellow, blue, coral, mint,
   orange fills, ink text, fixed two-line height), 5×5 cream tiles with Press
   Start 2P pixel values; selected Animal Antics 100 tile = yellow fill + thicker
   shadow (no star tag); boosted tile carries a small ink underline bar under the
   value (per "keep the underline for boost"). Bottom: 05-style score strip
   (cream card, coloured left tab, team name left, white boxed pixel score
   right).
3. **`question`**: 01's giant yellow question card, single 4px border + hard
   shadow, top active-line pill with category + value (e.g. black pill with
   `ANIMAL ANTICS` and a small yellow value chip `100`), no corner stickers, no
   stars, no double border. Space Grotesk 700 question. Score strip as above.
4. **`buzzed`**: same as question; The Snack Pack score card is the highlighted
   state (yellow fill, lifted/thicker shadow) with a clear `BUZZED IN · BOB`
   text tag (use a simple shape/underline, no star). Other teams quiet.
5. **`reveal`**: mint card (`#3DDC97`) with the answer in huge ink Space Grotesk
   (`Three - two for the gills, one for the body.`), top active line unchanged;
   no "ANSWER!" box sticker; score strip normal.
6. **`final`**: blue card (`#2196F3`) with Final Question in huge ink Space
   Grotesk; `0 / 3 submitted` progress pill (three CSS dots + text) placed below
   the card with clear margin (or inside cleanly); score strip normal; top line
   `PARTY LEGEND · FINAL QUESTION`.
7. **`host`** (1920×1080): 01's dense operator panel - keep 01's layout and
   hierarchy: stage nav (`← Previous`, `Board 1 of 3 · Warm-Up Round`,
   `Next stage →` as yellow primary), `Host - Sample Game Night` + `Room: PARTY`,
   yellow banner, utility row, current-question panel (answer highlight, green
   `Buzzers open.` indicator + `OPEN` tag, Close question, Show answer, mint
   solid Correct, white/red-outline Wrong, black Close buzzers, Pause/Replay,
   Stop/Spotify, Adjust points, team management with 44px −/+ steppers, Rename,
   coral Remove, player rows, Add team, Settings / coral Reset to lobby). Left:
   host board preview with 05-palette category headers, Space Grotesk 700 tile
   values (not pixel - dense), selected Animal Antics 100 yellow with boost
   underline (no star tag), and the 05-style score strip (compact version).
   Keep the small NoParty lockup if it fits cleanly; no stars, no double frames.
8. **`editor`** (1920×1080): 01's editor dialog (title `Edit session - Sample
   Game Night`, session name field, Teams/Boards/Final Question tabs with Boards
   active, board list with single-select bar/radio, Add board/Remove moved up,
   Board name + Multiplier fields, hint, 5×5 editable grid with stars replaced by
   underline boost marker, legend `Underlined value = boosted question`, footer
   Cancel / Save right-aligned). Arcade palette touches on tabs/headers/buttons
   only; keep dense fields Space Grotesk 700.
9. **`buzzer`** (390×844): 01's clean phone layout - cream status card
   (green dot + `Connected`, `Sample Game Night`), giant coral `#FF5252` slab
   with Press Start 2P `BUZZ` in ink/white and hard shadow, `TAP TO BUZZ` pill,
   footer cream bar with team name `The Snack Pack` + `Captain` tag. No stars, no
   bulbs, no decorative boxes. Keep ≥44px targets, text+dot connection state,
   focus-visible, reduced-motion.

## Motion / accessibility / craft
- All 9 screens required (`?screen=` contract, 1920×1080 desktop, 390×844
  buzzer); all required copy verbatim from `design/BRIEF.md`.
- Hover/press visual states in CSS, `prefers-reduced-motion` disables transforms,
  visible focus rings, `aria-label="Category, value"` on all tiles, semantic
  buttons/labels, no colour-only status cues.
- No decorative stars at all. No double borders. No invented status copy.
- The sheet must read as "01 with arcade flavour": clean, confident, legible
  from the couch, still clearly distinct from both 01 and 05 sheets.

## Rendering
```
.venv\Scripts\python.exe design\render_mockups.py --slug 06-fusion
```
Writes `design/screenshots/06-fusion/<screen>.png` (9) + `sheet.png`.
