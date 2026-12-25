# NoParty UI Redesign - Creative Director Review, Round 1

**Scope:** Five mockup proposals (`01-neobrutalism`, `02-colorful-retro`, `03-retro-futurism`,
`04-pixel-art`, `05-neo-brutal-arcade`), each on `design/proposals/<slug>/mockup.html`,
rendered at 1920x1080 (buzzer 390x844).

**Method / evidence actually inspected**

- `design/BRIEF.md`, `design/references/references.md`, and the original app screenshots in
  `screenshots/` (`lobby.png`, `board.png`, `question.png`, `final.png`, `host-question.png`,
  `host-final.png`) for content/flow fidelity.
- Every proposal `sheet.png` **and** every full-resolution screen (welcome, board, question,
  final, host, editor, buzzer = 35 screens), not just thumbnails.
- Zoomed crops made in the approved temp folder
  `C:\Users\Julius\AppData\Local\Temp\opencode\creative_director\`
  (`01-welcome-corner.png`, `01-host-panel.png`, `02-board-tile-corner.png`,
  `02-buzzer-corner.png`, `03-host-panel.png`, `04-host-panel.png`, `05-host-panel.png`,
  `05-question-corner.png`, `05-welcome-qr.png`). The defect calls below come from those crops
  and the full-res frames, especially the host panels, editor grids, and score strips.
- HTML/CSS audit per file: tokens, `focus-visible`, `prefers-reduced-motion`, aria-labels,
  `<label>` association, tabs semantics, and a required-string check. **All required copy and
  controls from the brief are present in all five files** (Show join QR, Start tunnel, Test
  buzzers, Close question, Show answer, Correct, Wrong, Close buzzers, Pause, Replay, Stop,
  Spotify, Adjust points, Make captain, Kick, Rename, Remove, Add team, Settings, Reset to
  lobby, Boards/Final Question tabs, Cancel/Save, BUZZ, Connected, Captain, 0 / 3 submitted,
  sample question/answer). No proposal is missing a brief control; the problems are visual.
- Contrast ratios quoted below were computed from the CSS token hex values (WCAG relative
  luminance). Gradient cases are reported as solid-endpoint ranges. Screenshots are static:
  hover/pressed/focus states and transition frames were **not** rendered by any proposal, so
  motion quality (press-down travel, ghosting, overshoot) is unverified this round (see
  "Still needs runtime verification").
- Nothing on port 8080 was touched; no repo files were edited other than this review file; no git commands were run.

**How to read the scores:** Style fidelity = faithfulness to the named reference/tokens.
Distinctiveness = recognisable at a glance, not a generic template. Hierarchy & legibility =
TV read from ~3 m plus host-operator scanning. Craft/polish = alignment, clipping, seams,
dead space, invented filler. Accessibility & fidelity = AA contrast, focus/aria/reduced-motion,
and brief compliance. `/10` each.

## Score table

| Proposal | Style fidelity | Distinctiveness | Hierarchy & legibility | Craft / polish | Accessibility & fidelity | Total /50 | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| 01 Neobrutalism | 9 | 7 | 8 | 6 | 8 | **38** | Fix first - strongest overall, shippable after a craft pass |
| 02 Colorful Retro / Y2K PC | 8 | 8 | 6 | 6 | 6 | **34** | Fix first - most party energy, danger hierarchy needs work |
| 03 Retro-Futurism | 9 | 9 | 5 | 7 | 5 | **35** | Needs another visual pass - best mood, worst TV score legibility |
| 04 Pixel Art | 8 | 8 | 6 | 6 | 5 | **33** | Fix first - charming, but contrast + narrow question column hold it back |
| 05 Neo-Brutal Arcade | 7 | 6 | 6 | 5 | 8 | **32** | Needs another pass - derivative of 01 with compositing flaws |

**Ranking for a living-room party game: 01 > 02 > 05 > 03 > 04** (rationale in Cross-proposal
section). 03 out-scores 05 on style/distinctiveness but ranks below it for this product because
its failures sit exactly where the game is read (TV score strip, host Correct/Wrong/Reset).

---

## 01 - Neobrutalism

**Verdict: Fix first.** The most faithful and most legible round entry; held back by sticker
noise, a clipped decoration, and three competing "primary" buttons in the host panel.

### Scores: Style 9 · Distinctiveness 7 · Hierarchy 8 · Craft 6 · Accessibility/fidelity 8

Tokens are verbatim from the brief (`mockup.html:12-14`: paper `#FFFBEB`, yellow/red/blue/
green/orange, 4px black borders), Space Grotesk throughout (`:18`), sharp corners forced
globally (`:16`), 100 ms press-down (`:36-37`), black text on bright fills, white only on
black. Focus is a proper 4px ring with an inverted variant on black buttons (`:26-27`), and
reduced-motion kills transforms and stickers (`:369-374`). Aria is the joint-best in the
round (84 `aria-label` occurrences; every board tile is labelled category+value).

### What genuinely works

- **Board (full-res):** the clearest TV board in the round. Values ~70 px Space Grotesk 700 on
  white, category headers in flat categorical colour with black text (computed contrast:
  black on blue 6.72:1, on red 6.58:1, on green 7.56:1, on orange 9.74:1 - all pass), and the
  score strip is the model the others should copy: team name left, score as a huge 58 px
  numeral (`.tscore`, `:63-67`) in a white box at right. Readable from a couch, full stop.
- **Question/final:** giant sentence-case type on yellow/blue, black on those fills passes
  easily, and the top active line is the only header (brief-compliant). Final's blue card
  differentiates the stage by colour in a way that is unmistakable at a glance in the contact sheet.
- **Welcome:** split black/yellow wordmark is a real custom treatment (not a font swap);
  QR + `PARTY` + both URLs are all present and the QR card hierarchy (SCAN tag, QR, primary
  URL pill, local fallback) is exactly right. Team roster cards at the bottom are clean.
- **Host:** best operator panel in the round - answer is a distinct yellow highlight, status
  is text + shape + "OPEN" pill (not colour-only), Close buzzers is a black block, Remove/
  Reset are red, editor is a genuinely usable form with labelled inputs (`:743-771`).

### Blockers

1. **Welcome, top-right blue square is clipped flat by the viewport edge.**
   `mockup.html:381` is `top:-70px` on a 180 px square, so the shape is guillotined at y=0 and
   reads as a cropping accident, not a deliberate bleed (see full-res welcome, top-right).
   Smallest fix: move it fully on-screen (`top:28px`) or delete it. Do not ship a half-shape
   whose cut edge aligns with the screen edge.
2. **Final, the `0 / 3 submitted` pill starts with three empty square glyphs** that
   render like missing-font tofu boxes. There is no legend explaining them, and at TV distance
   they read as a rendering bug. Smallest fix: replace with three CSS circles that visibly
   fill as teams submit, or simply delete the glyphs and keep the text (as the original app
   does in `screenshots/final.png`).
3. **Host, black primary buttons carry a stray blue shadow sliver.**
   `.btn-black{box-shadow:5px 5px 0 var(--blue)}` (`:38-40`) means Close buzzers, Next stage
   and the editor Save button show a thin blue line along their bottom/right edges against the
   panel (visible in the `01-host-panel.png` crop: a blue underline under Close buzzers and
   under Next stage). It reads as a compositing leak, not a shadow, and it is inconsistent
   with every other button's black shadow. Smallest fix: black shadow on `.btn-black`; keep
   the blue only in the `:focus-visible` ring (`:27`), where it belongs.

### Should-fix

4. **Host primary pile-up.** Correct (solid green), Wrong (solid red) and Close buzzers
   (solid black) are three full-width, full-saturation blocks competing in adjacent rows,
   while the brief's other primary, Next stage, is the smallest button in the panel. Demote
   Wrong to a white button with a thick red border/text; Correct stays the one solid green
   action. Danger (Remove/Reset) already reads correctly in red - keep that, it works.
5. **Board selected tile has an unexplained tiny black square** in its top-right corner
   (full-res board, Animal Antics 100). At full-res it looks like a notification dot or a
   missing icon. Replace with the editor boost-star language or a corner tick; as-is it is
   the only selected-state affordance besides the yellow fill, and it does not explain itself.
6. **Welcome centre void + floating orange arrow.** The rotated arrow tile (`:396`) floats in
   ~500 px of empty cream between the room code and the QR card, pointing at nothing in
   particular. Either butt the arrow against the QR card edge so it literally points at the
   code, or delete it and let the layout breathe. Same for the two tiny squares bottom-right
   of the question card - delete.
7. **Wordmark stray red pixel.** `.wm-party::after` (`:77-79`) puts a 16 px red square under
   the descender of "y", which at the `01-welcome-corner.png` crop looks like a dead pixel or
   a dropped full stop. Remove it, or align it as a deliberate period on the baseline.
8. **Editor board list uses checkbox glyphs for a single-select list** (tick box on Warm-Up
   Round, empty boxes on the others). That implies multi-select/toggle behaviour the real
   dialog does not have. Use a left border bar or radio dot for the selected board.
9. **Rename pills in host team rows are ~340 px wide with the label floating right-of-centre**
   and a dead left half (see `01-host-panel.png` crop). The button reads as a text field.
   Cap Rename to its content width and give the slack to the −/+ steppers.
10. **Host preview header "Everyday Objects" wraps to two lines** while the other four
    headers are one line, so the header row's baseline is ragged (this mirrors the original
    app's own wrap in `screenshots/host-question.png`, so it is parity, not a regression -
    still worth one line-height fix: give all five headers a fixed two-line min-height).

### Nice-to-have

- The tilted `PARTY TRIVIA NIGHT` tag + star cluster top-left of welcome is crowded and the
  star overlaps the tag's corner. Nudge the star up/right or drop it.
- Editor cells truncate with an ellipsis correctly (good), but the value type is top-aligned
  with the snippet pinned to the cell bottom in tall rows - align snippet directly under value.

**Elevation direction:** this is a competent, faithful template execution. To stop it feeling
like the Gumroad page it cites, commit to one owned motif beyond the template: e.g. category
headers that carry a small custom glyph per category consistently across board/host/editor
(currently colour is the only differentiator), or a wordmark lockup used in the host titlebar
too (currently plain text there).

---

## 02 - Colorful Retro / Y2K PC

**Verdict: Fix first.** The most party-like atmosphere in the round and a genuinely distinct
gel/sticker/window system - but its danger hierarchy is backwards in the host panel and fake
OS chrome keeps appearing on screens that are not windows.

### Scores: Style 8 · Distinctiveness 8 · Hierarchy 6 · Craft 6 · Accessibility/fidelity 6

Archivo Black + Space Grotesk + Silkscreen (`mockup.html:9`), pink `#FF4FA3`/aqua/lemon/
violet palette (`:12-16`), glossy gel buttons with a hard-stop highlight (`:33-39`), window
title bars (`:49-57`), checker strips and sparkle stickers. Focus ring is strong (`:23-24`,
violet outline + lemon halo, plus a tile-specific ring `:108`), reduced-motion present
(`:250`), tabs have full `tablist` semantics (`:538-541`).

### What genuinely works

- **Board:** violet field with gel tiles is the closest any proposal gets to the original
  app's identity while restyling it (original `screenshots/board.png` is also violet/cream/
  pill tiles) - this will feel recognisable to existing users and still clearly new. Lemon
  numerals on deep violet have excellent contrast, category pills are candy-distinct, and
  the selected tile's pink fill + `★ LIVE` badge is immediately findable.
- **Question/final:** cream cards on violet dotted field, dark ink on cream, huge type. The
  final's pink `PARTY LEGEND · FINAL QUESTION` pill correctly signals "different stage".
- **Welcome:** the pink-mauve `NoParty` with chromatic offset shadow is a real wordmark
  treatment, `PARTY` in a lemon pill is the right hero, and the QR window with pink title bar
  is charming. This is the best-looking welcome at thumbnail size after 01.
- **Buzzer:** pink gel slab with ink `BUZZ`, heart above, yellow `TAP ME!` pill, and a proper
  connected status pill (dot + text). Unmistakable and thumb-sized.
- **Editor grid:** readable snippets (two-line clamp, `:219`), clear selected cell (pink
  outline on Animal Antics 100), labelled inputs (`:534-566`). The densest editor cells in
  the round that remain legible.

### Blockers

1. **Board selected tile: the `★ LIVE` badge sits exactly on the tile's yellow double-border.**
   In the `02-board-tile-corner.png` crop the badge straddles the border line, creating a
   seam/double-contour that reads as a rendering glitch rather than a sticker. Smallest fix:
   inset the badge fully inside the tile (10 px margin from both edges) and keep the yellow
   outline continuous, or drop the yellow outline and keep the badge on the edge - not both.
2. **Host danger hierarchy is inverted.** Remove buttons are pale-pink fills at the same
   visual weight as the mint Correct button, so the destructive action reads *softer* than
   the affirmative one. Only Reset to lobby (solid red-deep) actually looks dangerous.
   Brief requires danger to be distinct. Smallest fix: Remove becomes `--red-deep #C9184A`
   fill with white text (white on `#C9184A` is about 5.6:1, passes), or a white button with a
   3 px red-deep border and red-deep bold text. Do not leave it pink-fill.
3. **White text on the sky-blue gel gradient fails where the gloss lands.** Solid `#2F6FA8`
   behind white is 5.30:1 (passes), but the gel highlight lightens the top half toward
   `#4A90D9`, where white is 3.34:1. Affected: "Silly Science" category pill (board),
   Next stage (host), Save (editor). Smallest fix: darken the sky gradient stops so the
   lightest stop under text reaches at least 4.5:1 with white, or switch those three labels
   to ink text. Check the rendered frame, not just the token.
4. **TV score strip buries the score.** Team name ~24 px centred with a ~28 px purple `0`
   underneath and team colour reduced to a 4 px top stripe (board/question/final, full-res).
   The number - the thing players actually watch - is the smallest text in the strip.
   Smallest fix: name left-aligned, score right-aligned at 48 px+, in a lemon/cream pill;
   keep the colour stripe as a left border. This is the same fix 01 already demonstrates.

### Should-fix

5. **Fake OS window bar on non-window screens.** Welcome and host carry a `NoParty Desktop`
   title bar with minimise/maximise/close squares (`:49-57`, `:269`) - on a fullscreen TV
   lobby and in a laptop host panel, fake window controls are meaningless chrome, and the
   `SAMPLE GAME NIGHT` sub-pill repeats the session name 40 px below at 12 px Silkscreen
   (illegible at 3 m). Keep window chrome **only** on the editor dialog (a real window);
   delete it from welcome/host. Host also shows the room pill twice (title bar + next to
   "Host - Sample Game Night") - keep one.
6. **Welcome centre is a sticker void.** Heart, sparkle and circle doodles float in ~600 px
   of empty cream between the PARTY block and the QR card with no alignment grid. Either
   anchor stickers to the margins/corners or enlarge the PARTY/QR heroes to fill the centre.
   As-is it reads as leftover template space.
7. **Invented status copy that implies features:** `AUTO-SAVE: OFF` in the editor
   (`:536`), `SESSION.JSON · LOCAL` footer (`:613`), and the QR caption
   `POINT · SHOOT · PLAY!` at 13 px Silkscreen on welcome. None of these exist in the brief
   or the app; "AUTO-SAVE: OFF" actively misleads. Delete all three.
8. **Silkscreen micro-labels are too small for the font.** `ROOM CODE` (welcome), the
   `CURRENT QUESTION` eyebrow (host, `:149-151`), `STEPPER READY` (`:461`) render at
   12–13 px in a dotted pixel face - at arm's length on the host laptop they are squint-text,
   and on the TV welcome they are unreadable. Minimum fix: those labels become Space Grotesk
   700 at 15 px+, or Silkscreen at 18 px+. A pixel face at 12 px is below its legible size.
9. **Board/host tiles have no aria-labels** - 25 buttons all announcing just "100" to "500"
   (`:324` and host equivalents). 01 and 05 label every tile `Category, value`. Add the same
   (02 has only 27 aria-labels in source vs 01's 84); this is a copy-pattern fix, not a redesign.
10. **Editor footer is ragged:** Cancel is centred, Save is pinned to the far-right edge, so
    the primary action is divorced from its pair. Right-align Cancel+Save as a group with a
    12 px gap. The editor's left column is also ~45% empty below the board list (heart/star
    doodle + `★ BOOSTED CELLS ★` legend at 11 px) - either move Add/Remove up under the list
    or turn that space into a real boosted-cell legend showing a mini filled cell.
11. **Question vs final decoration drifts:** question card gets a pink heart top-left and cyan
    heart bottom-right; final gets only a small star top-left. Pick one corner-motif grammar
    for stage cards and apply it to both.
12. **Host gel pills all look alike.** Show join QR / Start tunnel / Test buzzers, Close
    question / Show answer / Correct / Wrong and Close/Mute buzzers / Pause / Replay are nine
    near-identical capsules; only colour separates Correct (mint) from Wrong (pale pink,
    see blocker 2). Brief wants Correct/Close buzzers/Next stage to dominate - currently
    Next stage (dark blue, top-right) is the *quietest* primary. Make Next stage lemon/ink
    filled and slightly larger; demote Wrong to outline once Remove is fixed.

### Nice-to-have

- The gloss band across board tiles sits high and is fine at full-res (numbers clear it), but
  verify in the Qt port - see feasibility note under Cross-proposal.
- Buzzer heart icon: cute, but a heart on the buzzer is semantically off-message in a timed
  tap moment; a star matches the rest of the sticker system better. Optional.

**Elevation direction:** commit to the Y2K PC conceit or drop the window bars - right now
02 is "gel buttons + stickers" on TV screens (good) plus "desktop windows" on host/editor
(mixed metaphor). One metaphor per surface would sharpen distinctiveness further.

---

## 03 - Retro-Futurism

**Verdict: Needs another visual pass.** The most distinctive mood in the round (night, neon,
synthwave sun/grid, CRT chrome text), and the board at thumbnail size is striking - but its
TV score numeral does not read as a numeral, its host danger actions fail contrast, and an
animated scanline sweeps across the QR code. Atmosphere first, legibility second is the wrong
order for a game read from a couch.

### Scores: Style 9 · Distinctiveness 9 · Hierarchy 5 · Craft 7 · Accessibility/fidelity 5

Tokens match the reference (`mockup.html:12-15`: night `#1A1A2E`, cyan, pink `#FF006E` /
pink-safe `#FF3D8B`, gold `#FFD700`), Orbitron for display + Share Tech Mono for terminal
labels (`:9,16-17`), CRT scanline/vignette overlay (`:30-35`), synthwave floor and sun
(`:38-52`). Focus is gold (`:23`), reduced-motion kills every animation (`:343-344`, the
strongest reduced-motion block in the round), and board tiles are generated with proper
aria-labels at runtime (`:667`).

### What genuinely works

- **Welcome:** chrome-gradient `NoParty` with RGB-split fringe, huge gold `PARTY`, corner-
  bracketed QR panel and stereo team cards - this is the most "designed object" welcome in
  the round and it photographs beautifully at sheet size. The PARTY/QR hierarchy is correct.
- **Board values:** gold Orbitron numerals on deep navy tiles, selected tile hot pink with
  black numeral - findable across a dark room. Category headers with cyan/pink underlines
  are tidy.
- **Question/final cards:** centred caps display type inside a thin neon frame reads as a
  broadcast graphic; the final's pink frame/eyebrow shift correctly signals the last stage.
- **Editor:** structure is sound - clear tabs (BOARDS solid pink), labelled fields
  (`:580-607`), readable two-line cell snippets, Save as the one solid pink button bottom-right.
- **Buzzer:** hot-pink slab, black `BUZZ`, connected status with dot + text, Captain pill.
  The pink-slab-on-navy is the most thumb-grabbing buzzer at a glance (tied with 04).

### Blockers

1. **TV score "0" does not read as a zero.** In board/question/final the score renders as a
   tiny (~24 px) slashed gold square (Orbitron's slashed zero at small size) centred under
   each team name, and in the host crop (`03-host-panel.png`) team scores in the panel are
   the same glyph at icon size, top-right corner. From 3 m this reads as a checkbox icon, not
   the number 0 - it is the single worst score-legibility failure in the round. Smallest fix:
   render scores in Share Tech Mono (or a non-slashed face) at 48–56 px, name left / score
   right like 01. Verify by photographing the rendered board at 3 m, not by reading the CSS.
2. **Host Correct/Wrong/Reset colour logic collapses.** Correct and Close buzzers are both
   solid hot pink (black on `#FF006E` = 5.48:1, passes - but two different primaries sharing
   the one hot colour), while Wrong, every Remove, and Reset to lobby are all pink text on
   dark panel: pink `#FF006E` on panel `#241B4D` = **4.09:1 at 15 px mono, fails AA**, and
   Reset to lobby - the most dangerous action in the app - is the quietest button on the
   panel (see crop). Smallest fix: Correct solid gold or green fill; Close buzzers keeps hot
   pink solid (it is the stage-level action); Wrong/Remove/Reset text switches to
   `--pink-safe #FF3D8B` on panel (about 5.5:1) **and** Reset gets a solid red-pink fill with
   black text so danger is not outline-only.
3. **Synthwave sun is clipped flat by the question/final card border.**
   `.q-card .sun{top:-430px}` (`:178`) inside an overflow-hidden card means the semicircle is
   guillotined by the card's top border line - full-res question/final show a flat cut edge
   where the sun meets the frame. That reads as a cropping bug. Smallest fix: inset the sun
   fully inside the card (e.g. `top:28px`, smaller radius) or remove it from the card and
   keep it only as page background.
4. **Animated scanline sweeps across the QR code.** `.scanline` animates `top:12px → 350px`
   (`:131-133`) over the QR panel (`:388`); the welcome screenshot catches it mid-QR. A pink
   bar crossing QR modules is exactly what breaks scanning, and even on a fake QR it teaches
   the eye that the code is obscured. Smallest fix: delete the scanline from the QR panel;
   keep the cyan corner brackets, which already sell "scanner" without covering modules.

### Should-fix

5. **CRT overlay stripes through small host/editor text.** The scanline/vignette pseudo-element
   (`:30-34`, 1 px lines every 3 px) sits over *everything*, and in the `03-host-panel.png`
   crop every 15 px mono label has visible horizontal banding through the glyphs. Restrict
   the CRT layer to TV screens (welcome/board/question/final) or drop its opacity to ~0.35
   of current on host/editor. Legibility of the operator tool outranks texture.
6. **All-caps Orbitron question text + RGB-split fringe.** The sample questions survive in
   caps, but real questions (the app's actual content, per `screenshots/question.png`, is
   already caps condensed) will be slower to read in wide Orbitron caps with a pink/cyan
   chromatic fringe on every glyph edge, magnified by the photocell glow. Smallest fix:
   question/final body in Share Tech Mono sentence case at display size, no RGB-split shadow
   on body text (keep it on the wordmark/headings only).
7. **Duplicated category/eyebrow noise on question/final.** The required top active line is
   repeated twice more inside the card (`>> INCOMING QUESTION`, `>> QUESTION · ANIMAL
   ANTICS <<`, plus `SYS.READY` bottom-right). Brief says the top line is the *only* allowed
   header on the player display. Delete the in-card duplicates; keep corners clean.
8. **Welcome invented dashboard filler.** Top strip `>> NOW STREAMING << · SYS.READY ·
   CH-04 · CRT-01`, the random-height equaliser bars under the URLs, and `TEAMS 03 / PLAYERS
   04 / STATUS READY` stats add broadcast flavour but no information, and the equaliser bars
   imply an audio signal that is not there. Remove the bars; if stats stay, map them to the
   roster directly below (dots per team) instead of invented readouts.
9. **Host duplicates the stage selector text** directly under the "Host - Sample Game Night"
   heading (`Board 1 of 3 · Warm-Up Round` twice, see crop top). Delete the second instance.
10. **Editor left column bottom half is empty navy.** Board list + stats block occupy the top
    ~45%; Add board/Remove are pinned to the bottom with a ~300 px void between. Move
    Add/Remove directly under the board list, or stretch the three board rows to fill.
11. **Micro filler labels below legible size:** `>> POINTS.CAL <<` at 11 px (`:518`),
    cyan-dim eyebrows at `rgba(0,255,255,.6)`. Delete rather than enlarge - they carry no
    information.
12. **Buzzer `>> Buzzers open <<` line** (`:323`, pink-safe, 0.3 em tracking, 14 px) is wide-
    tracked to the point of fragmentation on the phone. Reduce tracking to 0.12 em or set it
    in the same mono as the Connected line above it.

### Nice-to-have

- Board category headers are text-only with a 2 px underline; on the TV they read as labels
  (correct), but in the host preview the selected column header (ANIMAL ANTICS) having a pink
  underline while other columns are cyan is a subtle and good touch - keep.
- Editor's `SELECTED / MULTIPLIER / QUESTIONS` readout block is invented but genuinely useful
  in an editor; keep it only if the real dialog can populate it truthfully.

**Elevation direction:** 03 does not need more atmosphere - it needs subtraction. One
broadcast graphic (wordmark + PARTY + QR brackets) is enough; everywhere else (host, editor,
score strip) the neon should serve grouping, not decorate every edge. The proposal that
emerges if the builder deletes the top-strip/equaliser/in-card-eyebrow noise and fixes the
score numeral would be the round's most memorable - and currently it is the least usable.

---

## 04 - Pixel Art

**Verdict: Fix first.** A coherent, charming 16-bit system (bevels, Press Start, checker
strips, P1/P2/P3 badges) with a genuinely good selected-tile affordance - undermined by two
flat contrast failures, the narrowest question text in the round, and editor truncation that
looks like typing artefacts.

### Scores: Style 8 · Distinctiveness 8 · Hierarchy 6 · Craft 6 · Accessibility/fidelity 5

Palette is navy `#0F0F23` plus brights (`mockup.html:12-16`), Press Start 2P for headings/
numbers and VT323 for body (`:9,31`), 3–4 px black borders with inset bevels and hard
6–8 px shadows (`:17-18,37-44`), twinkle animation gated by reduced-motion (`:266-269`).
Focus is a 4 px yellow outline (`:36,48`). Weak spots: only 14 `aria-label`s in source
(tones of 01/05's 84/79), tiles carry no aria-labels, and only the active editor tab has
`aria-selected` (`:581-584`).

### What genuinely works

- **Board:** saturated category headers (red/green/blue/purple/yellow), navy tiles with
  yellow pixel numerals, and the selected tile - yellow fill, black numeral, red outline and
  a ▶ cursor - is the clearest selected state in the round after 02's LIVE badge. The
  P1/P2/P3 badges on the score strip are a small, genuinely useful differentiator.
- **Welcome:** marquee bar, chunky yellow/red-shadow wordmark, framed QR + PARTY panel and
  centred team cards compose like a title screen. The `PRESS START · INSERT COIN · 1UP
  READY` flavour is on-thesis for the style (its problems are listed below, but as a
  *style* gesture it lands).
- **Buzzer:** pure red slab, white pixel `BUZZ` with hard black drop, yellow stars in the
  corners, status + PARTY pill on top, Captain pill bottom-right. Highest thumb-salience
  per pixel in the round.
- **Host board preview:** category headers wrapping to two lines in the narrow preview is
  handled without clipping (unlike some rivals), and Stop (red) / Spotify (green) are
  instantly distinguishable media controls.

### Blockers

1. **Two contrast failures on small text, computed from the tokens:**
   - White on blue `--blue #3D7BFF` = **3.84:1** - fails AA for normal text. Affects the
     board's "Cartoon Chaos" header (white on blue) and host buttons `.b-blue` (`:42`):
     Show join QR, Close question.
   - Yellow `--yellow-b #FFFF55` on red `#FF0000` = **3.75:1** at 13 px Press Start - the
     buzzer's `TAP TO BUZZ IN` hint (`:250`) fails AA.
   Smallest fixes: blue headers/buttons switch to black text on `#3D7BFF` (black on that
   blue is about 5.5:1) or darken the blue to ≈`#2456CC` for white text; the buzzer hint
   becomes white text on a black pill, or black on yellow placed *below* the red slab.
   (For reference the other bright pairs pass comfortably: black on purple `#B46CFF` 6.53:1,
   green `#00FF00` "Connected" on navy 13.75:1.)
2. **Question text column is far too narrow for the card.** On question/final the text sits
   in a centred column roughly 45% of the card width, so at identical card size the glyphs
   are roughly half the effective size of 01/02/05 - the smallest question type in the round
   on the screen that most needs to be read from 3 m, with large empty card margins left and
   right. Smallest fix: widen the text measure to ~75% of the card and raise VT323 size
   about 1.3×; let long questions breathe sideways before they wrap.
3. **The word "hearts" - and only that word - is highlighted yellow in the question.**
   No system explains it (the final question has no highlight), and it changes how the
   sentence is read aloud. Remove the inline highlight entirely.
4. **Top checker strip is clipped at the viewport edge.** On welcome/board/question a
   blue/white checker band sits at y=0 and renders at roughly half its 16 px height
   (`.checker`, `:32`), looking like a screenshot crop error rather than a designed stripe -
   see full-res board top edge and the buzzer top edge. Smallest fix: inset the strip a few
   px from the edge with the black border fully visible, or remove the top strip on TV
   screens and keep it only as a footer rule (where it renders correctly on the buzzer).

### Should-fix

5. **Editor cell snippets truncate with underscores** (`How many hearts does_`,
   `Why did the chicken cross_`, `Sponge who lives_`) - the underscore reads as a text
   cursor or a typo, and several cells clip a second line mid-word. Use a proper ellipsis
   with a two-line clamp and bottom padding, as 02 does.
6. **Editor footer floats in dead space.** Cancel/Save sit below the inner white frame in a
   ~120 px band of empty navy, disconnecting the dialog's action row from its content frame.
   Pull the footer inside the frame (attached to the grid panel) or stretch the grid to fill.
7. **Score strip micro-labels waste the space the number needs.** Each team's `SCORE` label
   is 11 px cyan Press Start (`:74`) stacked over a ~28 px pixel `0`. On the TV the label
   adds nothing (name + number is self-evident) while shrinking the numeral. Drop `SCORE`
   on TV strips, enlarge the numeral to 40 px+, keep P1/P2/P3.
8. **Welcome QR pattern is too sparse to read as a QR at distance.** The module grid is
   mostly empty in the lower-right quadrant (full-res welcome), so the code reads as a few
   finder squares and scattered pixels. The brief only requires "reads as a QR", and this
   is borderline. Densify the module pattern to the ink density of the other proposals.
9. **Welcome marquee invents mechanics.** `PRESS START / INSERT COIN / 1UP READY` implies
   coin/start inputs the product does not have, and it duplicates the join information
   directly below. Keep the marquee as pure decoration (stars/hearts only) or replace the
   text with the room code/session name it is competing with.
10. **Aria gaps:** add category+value aria-labels to all 25 board tiles and host mini-tiles;
    add `aria-selected="false"` to the Teams and Final Question tabs (`:582,584` currently
    omit it). These are the cheapest accessibility points available in the round.
11. **Host preview headers all wrap to two lines** (Animal Antics, Cartoon Chaos, Everyday
    Objects, Silly Science) while the TV board headers are one line - the preview header row
    is taller and the tile grid starts lower, so host and TV boards do not visually rhyme.
    Either set the preview headers to fit one line (smaller size) or accept the wrap
    consistently with a fixed header height (04 already avoids clipping; this is polish).

### Nice-to-have

- The purple "Everyday Objects" header with black text passes contrast (6.53:1) but the
  black-on-lavender pairing is the muddiest header on the board; a white numeral-style
  treatment or darker purple with white text would lift it.
- VT323 at editor cell size is charming but the `1.00` multiplier and board names at that
  face are the least legible fields in any editor - raise those two fields' size.

**Elevation direction:** 04 is one disciplined pass away from being the round's favourite
for a games-night audience. The discipline needed is restraint about hue count (the palette
has quietly grown purple/orange/sky variants beyond the 16-bit limit the reference demands)
and using the pixel face only where 01/05 use it (numbers/labels), with a clean humanist
sans carrying long question text at TV size.

---

## 05 - Neo-Brutal Arcade

**Verdict: Needs another pass.** Accessibility plumbing is the best in the round, and the
question/final sans type is excellent - but at contact-sheet size this reads as proposal 01
with pixel numerals and stickers added, and its corner stars genuinely break the card
borders they decorate. As a *fifth* distinct option it currently does not earn its slot.

### Scores: Style 7 · Distinctiveness 6 · Hierarchy 6 · Craft 5 · Accessibility/fidelity 8

Construction is neobrutalist (warm paper `#FFF4D6`/`#FFFBEB`, ink `#101014`, 3–4 px borders,
hard offset shadows, press-down `:60-61`) with pixel accents (Press Start 2P at `:9,45`
for PARTY/wordmark/numerals), checker marquee strips (`:38-44`) and bulb-dot rows (`:76-80`).
Aria is tied-best (79 labels; every tile labelled, `:615-619`), focus ring defined with an
on-black variant (`:69-72`), reduced-motion present (`:438`), tabs fully semantic
(`:892-895`). Computed contrast for its flat pairs is uniformly strong (ink on mint
10.74:1, on yellow 13.15:1, on coral 5.95:1, on blue 6.08:1).

### What genuinely works

- **Question/final type:** Space Grotesk sentence-case at full size on yellow/blue - as
  legible as 01, and the blue final card + red `PARTY LEGEND` header pill is a clean stage
  signal. The dotted marquee row inside the card top is a distinctive, contained motif.
- **Host answer/status:** the full-width yellow answer bar + mint `Buzzers open.` pill with
  dot-and-text is the clearest "buzzers open" status treatment in the round.
- **Editor form:** labelled fields (`:806-914`), black title bar, yellow Save - a real,
  usable dialog. The board/category colour coding matches its own board exactly.
- **Buzzer:** white star over black pixel `BUZZ` on coral, white `TAP TO BUZZ` pill,
  Connected status with dot + text. Clean, high-contrast, unmistakable.
- **Welcome structure:** wordmark marquee bar, ROOM CODE block left, QR right, roster cards
  bottom - the *layout* is the best-organised welcome hierarchy in the round (its problem is
  decoration load, below).

### Blockers

1. **Corner stars break the card borders they sit on.** `.corner-star` uses `top:-24px;
   left:-24px` (and mirrored) at 104 px (`:191-195`), so each star straddles the card's
   corner. In the `05-question-corner.png` crop the card's black border line visibly cuts
   through the star's points and the star extends outside the card into the margin - a
   z-order/compositing seam that reads as a rendering bug on both question and final.
   Smallest fix: inset the stars fully inside the card (`top:10px;left:10px` etc.) so they
   sit *on* the fill without crossing the border, or remove corner stars entirely (the dot
   row already decorates the top edge). Do not leave a border line passing through a glyph.
2. **TV score numeral is the least legible element on the board.** Each team shows a tiny
   pixel `0` (~22 px) inside a coloured square to the *left* of the name, with a 10 px grey
   `TEAM 1 · SCORE` micro-label under the name (board/question/final/host footers, full-res).
   At 3 m the coloured squares dominate, names are secondary, and the actual scores are
   effectively unreadable - hierarchy inverted relative to 01's model. Smallest fix: name
   left, score right at 56 px Space Grotesk 700 in a bordered box; delete the micro-label.
3. **Host −/+ steppers are ~180 px wide empty pills.** In every team row the first two
   buttons stretch `flex:1` (see `05-host-panel.png` crop), so a single glyph floats in the
   middle of a field-sized rectangle and the row reads as four form fields, not buttons.
   For an operator under time pressure this wastes target space and mis-signals affordance.
   Smallest fix: fixed 44×44 px steppers (as 01 does), Rename keeps the flexible width.

### Should-fix

4. **Welcome decoration load competes with the hero.** The yellow marquee header has a dead
   centre dotted row and a star/joystick/coin clip-art cluster at right; the left panel
   contains a full arcade-cabinet illustration (`PLAY!`) plus a coin/star/heart icon row
   under the join cue. The QR - the brief's hero - is the quietest element on the screen.
   Remove the cabinet illustration and both icon rows; the header should be wordmark +
   session name only, left-aligned, with the dots row deleted or stretched edge-to-edge as
   a deliberate marquee rule.
5. **Final `0/3 submitted` pill straddles the card's bottom border** - half on the blue card,
   half on the cream below, its hard shadow clipped by the card edge (full-res final). It
   reads as a layout collision. Place it fully below the card with a clear margin (all
   rivals do this correctly) or fully inside the card.
6. **Pixel numerals on data the host/TV must read fast.** Board values and host mini-tiles
   are Press Start 2P, where `1` and `0` become chunky squares; the host preview numerals
   are small enough to squint at. Apply the hybrid's own logic consistently: pixel face for
   flavour (wordmark, PARTY, BUZZ, marquee), Space Grotesk 700 for all values/scores/labels.
7. **Host action row has no dominant primary.** Close question (cream), Show answer (blue),
   Correct (mint) and Wrong (coral) are four equal-weight pills in one row. Make Correct the
   single solid elevated action, Show answer a blue outline, Wrong a coral outline.
8. **Editor left column void + unfinished titlebar.** Below Remove there is ~300 px of empty
   cream; the black title bar carries five coloured dots next to the close X that mimic
   window controls without completing the set (02 and 04 draw proper −/□/×). Move
   Add/Remove up under the board list (or add the boosted-cell legend 02 lacks), and either
   draw real window buttons or drop the dots.
9. **Buzzer bulb row above the status pill** spends ~40 px of phone height on decoration
   before the Connected state. Delete it on the phone; the checker strip at the very top
   already provides the arcade cue.

### Nice-to-have

- The `PARTY` pixel wordmark's `R` glyph reads close to `A` at a glance in welcome; at
  room-code size with context it is fine, but a Space Grotesk fallback check at 3 m is worth
  30 seconds in round 2.
- Host left preview category colours match the TV board exactly - a consistency none of the
  rivals fully achieves; preserve it through the numeral fix.

**Elevation direction:** 05 must decide whether it is "01 with arcade flavour" (then it
should be presented as 01's alternate skin, not a fifth direction) or a true arcade-cabinet
system (marquee header, coin-op framing, cabinet proportions on *every* screen, not just
welcome). The dots row and checker strips are the makings of the second option; the corner
stars and clip-art are what dilute it into sticker noise on top of 01's layout.

---

## Cross-proposal assessment

### Ranking and who it is for

**1st - 01 Neobrutalism (fix first, then ship-able).** Best TV legibility in the round
(largest honest numerals, largest score, sentence-case questions), best host panel, exact
fidelity to the tokens the user supplied, and the cleanest mapping onto PyQt6/QSS
(flat fills, hard borders, no gradients or text-shadows to approximate). Its defects are
local (a clipped square, a tofu-like glyph row, a blue shadow sliver) rather than systemic.
Risk: it is the most "template-recognisable" direction - the user may feel they have seen
this page before. That is a distinctiveness risk, not a usability one.

**2nd - 02 Colorful Retro (fix first).** The warmest party atmosphere and the closest
relative of the current app's identity (violet + cream + pill tiles), which matters for a
local-first tool people already use. TV questions/board are legible; the failures are
concentrated in the host panel (danger weights, gel-pill monotony) and in invented chrome.
If the user picks on "which screen makes a room feel like a party", 02 wins welcome/buzzer.

**3rd - 05 Neo-Brutal Arcade (needs another pass).** Its accessibility plumbing and question
typography are genuinely strong, but it loses the distinctiveness test against 01 (below)
and its three blockers (border-crossing stars, buried score, field-sized steppers) are all
on surfaces players/host actually use. It is currently a variant, not a direction.

**4th - 03 Retro-Futurism (needs another visual pass).** Highest style fidelity and
distinctiveness scores, lowest usability-for-this-product scores. The mood is superb on
welcome/board thumbnails and the buzzer is excellent, but the slashed-zero score glyph, the
pink-on-dark Wrong/Reset contrast (4.09:1), the QR scanline and the sun clipped by the card
border are systemic, not local. A subtraction pass (less chrome, bigger plain numerals,
CRT only on TV) could make this the most memorable option; as rendered it is the riskiest
to ship for a couch-read product.

**5th - 04 Pixel Art (fix first, but ranked last for this product).** Charming and coherent,
with the best selected-tile cursor. Ranked last because its two computed contrast failures
sit on the host's primary buttons and the phone hint, its question measure is the smallest
in the round, and pixel faces are the hardest of the five to carry into Qt at small sizes
without custom font bundling and metric surprises. For a retro-arcade audience it would
rank higher; for a living-room TV at 3 m it asks the most of the reader.

### Overlap concerns

- **01 vs 05 - high overlap, shortlist risk.** On the contact sheet their board, question,
  host and editor silhouettes are near-identical: cream paper, black 3–4 px borders, hard
  offset shadows, coloured category headers, yellow selected tile, identical score-strip
  positions, identical editor geometry. The differences (pixel vs sans numerals, checker
  strip, corner stars, bulb dots) read at full-res but vanish at gallery/miniature size -
  exactly the size at which the user will shortlist. Showing both as separate directions
  wastes a slot and invites "01 or 05?" to be decided by a sticker. Recommendation: if 05
  survives round 2, require it to commit to the arcade-cabinet metaphor on all screens
  (marquee framing, coin-op colour blocking) so its silhouette diverges from 01, or fold
  its best ideas (dot-row motif, labelled tiles, status pill) into 01 as enhancements.
- **03 vs 04 - moderate overlap, different risks.** Both are dark-navy arcade systems with
  a giant pink/red buzzer slab and bright-on-dark labelling, so thumbnails share a mood
  ("dark retro game"). Their type systems are however opposite (Orbitron caps/mono vs
  Press Start/VT323), and their failure modes differ: 03 fails on glyph legibility
  (slashed zero, caps fringe, scanline banding), 04 fails on computed contrast (blue/white,
  yellow/red) and measure width. They are legitimately two options - but a user who picks
  "the dark one" will need round 2 to choose between glow-CRT and pixel-bevel flavours.
  Note both share the round's weakest TV score strips; whichever survives must adopt the
  01-style big-numeral score treatment.
- **02 vs the original app - deliberate continuity, worth naming.** 02's violet field,
  cream cards and pill tiles deliberately echo `screenshots/board.png` and
  `screenshots/lobby.png`. That is a virtue for migration (existing hosts will recognise
  the game instantly) but the user should be shown 02 explicitly labelled as "evolution of
  current look" versus 01/03/04 as "new look", or the comparison will be unfair.

### Strongest for a living-room party game - and why

01, because it wins the two reads that decide a party game: (1) values/questions from 3 m -
largest sentence-case type with the highest effective contrast and no decorative layers
between glyph and eye; (2) the host's mid-game glance - Correct/Wrong/Close buzzers and the
answer highlight are findable in under a second. 02 is a close second on atmosphere and
would win on a "which welcome screen sells the night" vote, but its host danger hierarchy
and buried TV scores are mid-game liabilities. The dark proposals (03/04) are the most
atmospheric in a screenshot and the least forgiving in a real lit living room (glare,
distance, older players) - that trade-off should be stated plainly to the user when they
shortlist, not discovered after implementation.

### Missing opportunities (none of the five does these)

1. **No state beyond the brief's happy path.** No proposal shows: a buzzed team lit on the
   TV board, answer reveal, wrong-answer feedback, the *disabled* Correct/Wrong state the
   real host panel uses before a buzz (`screenshots/host-question.png` shows them muted),
   a wager/answer-entry phone state, or media-question rendering. Round 2 should add at
   least a buzzed-state TV frame and an answer-reveal frame for the finalist(s) - party
   feel lives in those transitions, and none can be judged from settled frames.
2. **No stress content.** Every screen uses the short sample question and short names.
   Long category names, 3-line questions, and team names that wrap are where pixel/mono/
   caps faces (03/04/05) and fixed-height chips (02) will break first. One long-text board
   + question per finalist would settle the legibility argument with evidence.
3. **No rendered focus/hover/pressed state anywhere.** Focus CSS exists in all five files
   (verified), but no screenshot shows a focus ring, a pressed buzzer, or a tile hover -
   so ring visibility against each system's own fills (e.g. 03's gold ring on gold numerals,
   02's violet ring on violet field) is unproven. Round 2 captures must include them.
4. **Qt feasibility is unaddressed by all five.** The product is PyQt6/QSS: no CSS
   `text-shadow` (03's chrome/RGB-split text, 01/05's hard shadows need graphics effects),
   limited gradients (02's gel gloss, 03's sun/floor), and Google-Fonts pixel faces must be
   bundled font files with different metrics. 01 and 05 (flat fills + borders) port most
   directly; 02/03/04 will degrade unless round 2 includes a Qt spike for the finalist's
   three riskiest effects. The chosen direction should be picked with that cost visible.

### Cross-cutting fixes every proposal needs (one line each for builders)

- Enlarge TV score numerals to 48 px+ and move them right of the team name (03, 04, 05
  worst; 02 close behind). The 01 treatment is the reference.
- Delete invented status/microcopy (03's streaming/equaliser/eyebrow labels, 02's
  AUTO-SAVE/SESSION.JSON, 04's INSERT COIN text, 05's header clip-art row).
- Fix editor left-column dead space (all five; worst in 03/05) by moving Add/Remove up
  or adding a real boosted-cell legend.
- Give every board tile a category+value aria-label (02, 04 missing; 01/05 are the model).
- Equalise category-header height so "Everyday Objects" does not wrap alone (01, 03, 04;
  harmless in 02/05 where it fits one line).

## What already looks good across the round (preserve in round 2)

- All five: required content/controls complete; focus-visible CSS present; reduced-motion
  blocks present; buzzer is in every case the dominant phone element with a text-plus-dot
  connected status (no colour-only state on the phone in any proposal).
- 01's score strip, 02's editor cell legibility, 03's welcome wordmark/QR brackets,
  04's selected-tile cursor and P1/P2/P3 badges, 05's "Buzzers open" status pill and
  tile aria-labelling. These specific elements should survive whichever direction wins.

## Still needs runtime / real-device verification (not covered by static mockups)

- **Motion:** hover/press travel and shadow collapse (01 `:36-37`, 02 `:38-39`, 05
  `:60-61`), tile-select and board-to-question transitions at early/mid/late frames for
  ghosting or corner-seam artefacts, 03's scanline/CRT drift and 04's twinkle at rest vs
  in motion, buzzer pressed state. No transition frames exist in this round's evidence.
- **Legibility at distance/glare:** photograph finalist boards at 3 m in a lit room;
  re-check 03's slashed zero, 04's pixel numerals, 05's score squares, and every
  proposed "SCORE"/eyebrow micro-label. Dark themes (03/04) need a sunlight/glare check.
- **Real QR:** all mockup QRs are decorative per the brief. Before build, render a real
  code at each proposal's density/size and scan it from 3 m with a phone - especially
  04's sparse pattern and anywhere a scanline/decoration crosses the code area (03).
- **Phone ergonomics:** thumb reach and accidental-edge taps on each buzzer layout at
  390x844 in hand; confirm ≥44 px targets for every phone control (status/button/footer
  in 03/04 are the tightest).
- **Qt port spike:** one host panel + one TV screen per finalist rendered in real Qt/QSS
  (gel gradients 02, glow/scanlines 03, bevels 04, hard shadows 01/05) to price the
  implementation before the user commits. Offscreen Qt grabs must not be used for the
  visual verdict (font metrics differ); use the native Windows backend.
- **Long content:** long category/team names and a 3-line media question per finalist.

## Evidence index

- Sheets + full-res: `design/screenshots/<slug>/{sheet,welcome,board,question,final,host,editor,buzzer}.png` (all 35 inspected).
- Zoom crops (temp, not repo): `C:\Users\Julius\AppData\Local\Temp\opencode\creative_director\{01-welcome-corner,01-host-panel,02-board-tile-corner,02-buzzer-corner,03-host-panel,04-host-panel,05-host-panel,05-question-corner,05-welcome-qr}.png`.
- Source audits: `design/proposals/01-neobrutalism/mockup.html`,
  `02-colorful-retro/mockup.html`, `03-retro-futurism/mockup.html`,
  `04-pixel-art/mockup.html`, `05-neo-brutal-arcade/mockup.html` (line refs inline above).
- Originals compared: `screenshots/lobby.png`, `board.png`, `question.png`, `final.png`,
  `host-question.png`, `host-final.png`.
