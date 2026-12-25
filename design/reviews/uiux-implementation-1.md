# NoParty - Fusion Theme Implementation: UI/UX Audit (1)

**Verdict: Close, but not yet faithful enough to sign off. One blocker, six should-fixes.**
The fusion system is recognisably in place - palette, single-border painted cards, pixel
board values, score-card layout, stage stickers, buzzer slab and host hierarchy all match
the signed-off 06-fusion mockup in structure. What regressed is scale and identity:
TV score numerals shrank back to the pre-sign-off size, the buzzed-in player tag never
reached the TV scoreboard, the welcome ticket/roster composition collapsed, and the
editor still marks boost with the star the user crossed out. Fix the blocker and
should-fixes S1–S6, re-capture (including the editor Boards tab, which is missing),
then re-review. No git state changed; port 8080 untouched; this is the only file written.

**Scope/method:** all 18 captures in `design/implementation-captures/fusion/`, the
06-fusion contact sheet + full-res welcome/question screens in
`design/screenshots/06-fusion/`, `design/proposals/06-fusion/mockup.html`,
`design/BRIEF-fusion-06.md`, approved review `cd-fusion-06.md` (incl. addendum sign-off),
`design/references/annotations-01-05.png`, and the fusion code paths
(`theme.py`, `scoreboard.py`, `welcome_widget.py`, `onboarding.py`, `question_widget.py`,
`board_widget.py`, `moderator.py`, `editor.py`, `final_display.py`, buzzer templates/CSS,
`main.py` config). Captures use the testgame session (Alpha/Beta/Gamma, room `85QA`),
so name/value differences from the mockup's Sample Game Night are expected and not findings.
Contrast ratios recomputed from tokens.

---

## Annotation & sticker compliance

| User mark / requirement | Implementation verdict |
|---|---|
| No random stars | **Pass on TV/host/buzzer** - no decorative star in any capture; grep `★` in `jparty/` finds only `editor.py:737` (see S6) and the functional star icon on Make-captain buttons (`moderator.py:1352`), which the mockup also carries. |
| No double borders / bezels / bulbs / corner baubles | **Pass.** One painted 4px border + hard shadow per card (`theme.py:220-245`); no bulb rows or cabinet frames anywhere. The score box inside the score card and the sticker's own border are mockup-sanctioned, not double borders. |
| Pixel font kept (PARTY, board values, scores, BUZZ, wordmark) | **Mostly pass, two size/placement misses** - see font audit below and blocker B1. |
| Score strip style ("I really like the style of the scores") | **Layout pass, size fail** - tab + name left + boxed numeral right is correct (`scoreboard.py:25-71,142-180`); numerals are half the signed-off size (B1). |
| Boost underline kept (host/editor only, per addendum) | **Pass on board/host, fail in editor** - TV tiles bare pixel values (`board_widget.py:167-184` underline gated on `self.host`), host preview underlined, editor still uses `★` (S6). |
| No "Scan to join" in fusion lobby | **Pass.** No such text in lobby captures or code; only the buzzer join page's lower-case instructional tip (`buzzer/templates/index.html:46`, "Tip: scan the QR code…"), which is phone-side help, not lobby copy. `tests/test_onboarding.py:491` asserts the lobby string's absence. |
| Stickers restored per user request (QUESTION!/BUZZED IN!/ANSWER!/FINAL!) | **Pass, with polish notes.** Present on exactly the right stages and screens: `question_widget.py:824-837` (QUESTION! coral → BUZZED IN! coral → ANSWER! yellow) and `final_display.py:119-125` (FINAL! / review ANSWER!, yellow). Captures confirm each. Colours match `mockup.html:553,569,589,605`. They are unrotated and fixed 22px (`question_widget.py:180,202`) where the mockup rotates −4° at 24px - tidier, not a clash. Two caveats: sticker text does not scale with display scale, and a 5-line question's top line can run under the sticker (inner top inset is only 7.5% of card height, `question_widget.py:321-326`). |

---

## Pixel font audit (where intended vs where it landed)

| Surface | Mockup (signed-off) | Implementation | Verdict |
|---|---|---|---|
| `NoParty` wordmark | 66px pixel, marquee bar (`mockup.html:83`) | 52×scale in welcome bar (`welcome_widget.py:297`); 92×scale on onboarding start (`onboarding.py:716`) | Pass on welcome (slightly small); onboarding is extra-mockup, fine. |
| Room code `PARTY` | 166px pixel (`mockup.html:99`) | 108×scale (`welcome_widget.py:311`) - capture glyphs ≈65px tall, ~420px wide vs mockup ~1000px wide | **Too small, and top-clustered leaving the ticket ~60% empty (S3).** |
| TV board values | 56px pixel (`mockup.html:134`) | Pixel, autosized to ~0.58×tile height (`board_widget.py:49-50,132-135`) - capture glyphs are large and crisp | **Pass - better than mockup.** |
| TV score numerals | 52px pixel in 112×84 box, card ≥128px tall (addendum fix from 44px) | 38×scale pixel in 96×72 box, card min-height 84 (`scoreboard.py:138,151-173,313`) - capture `0` glyph ≈24px tall | **BLOCKER B1.** |
| Host preview values | Space Grotesk 700 52px (`mockup.html:197-200`) | Sans `display_font` when `host=True` (`board_widget.py:134`) | Pass. |
| Host preview scores | Sans 38px (`mockup.html:207-210`) | **Pixel** - same `_fusion_score_style` for compact and TV (`scoreboard.py:132-140`), 27px compact | **Fail (B1b).** Dense operator view must be sans per brief. |
| Host panel team scores | Sans, boxed (`mockup.html:262`) | Sans but **unboxed** bare `0` at card edge (`moderator.py:1265-1269`) | Fail, minor (S7). |
| `BUZZ` phone button | 66px pixel (`mockup.html:390`) | Pixel `clamp(42px,15vw,66px)` (`fusion.css:420-421`); capture renders clean | Pass. |
| Questions / answers / final / host / editor copy | Space Grotesk 700, sentence case | Space Grotesk 700 but **forced uppercase** (`question_widget.py:139` `_draw_fitted_text` `.upper()`); onboarding headings "How to play" / "Buzzer test" / "Ready?" are pixel (`onboarding.py:848,907,954` + `theme.py:792-796`) | Uppercase is a classic holdover contradicting mockup copy (S9). Pixel sentence-headings violate "long copy stays Space Grotesk" (S5). |
| Buzzer room-code input | (not in mockup; join page extra) | Pixel 22px, letterspaced (`fusion.css:224-231`); placeholder renders as dotted pixel "E.G. ABCD" in grey | Typed codes fine; placeholder legibility polish (P7). |

---

## Blockers

### B1. TV score numerals regressed below the signed-off size; host compact scores use pixel instead of sans
- **Seen:** every TV capture (`display_board/question/buzzed/reveal/final.png`) - the
  boxed `0` is a ~24px-tall pixel glyph centred in a ~72px box inside an ~80px-tall strip,
  less than half the mockup's glyph height (sheet: box ≈110×90px, glyph ≈55px).
  The CD addendum explicitly raised this from 44→52px and verified it; the Qt port
  landed at 38px (`scoreboard.py:170,313`), with the fit loop allowed to shrink further
  to 12px (`scoreboard.py:314`).
- **Seen (host):** `host_board.png` bottom-left preview strip shows the same tiny pixel
  `0`, although the brief/mockup require sans numerals in the dense host view
  (`mockup.html:207-210`). Cause is structural: `_fusion_score_style` hard-codes
  `"Press Start 2P"` for both modes (`scoreboard.py:138`).
- **Impact:** scores are a primary TV readout. Single `0` is decipherable at full-res
  desktop distance; at 3 m on a TV, multi-digit and negative scores at ~24px glyph
  height are exactly the failure the round-2 review fixed in the mockup.
- **Smallest fix:** in `_rebuild_fusion`/`_fit_all_fusion` raise TV base to 52×scale
  (box 112×84, card min-height ~110–128×scale) and make compact use Space Grotesk 700
  38px. Keep `minimum` ≥18px so the fit loop cannot silently recreate this bug.

---

## Should-fix

### S1. Buzzed identity missing on TV; highlight leaks into reveal/final
- **Seen:** `display_buzzed.png` - Beta Buzzers card flips yellow with inverted ink
  score box (correct), and the card sticker says `BUZZED IN!`, but nobody is named.
  The mockup's black `BUZZED IN · BOB` tag (`mockup.html:71-75,576`) has no counterpart:
  `_FusionScoreCard`/`_rebuild_fusion` build only a name `QLabel` + score `QLabel`
  (`scoreboard.py:157-180`) - there is no tag widget to show. Host echo:
  `host_buzzed.png` status reads "Beta Buzzers buzzed (None)." - `moderator.py:1064`
  interpolates `g.buzz_device_name` unguarded, and it is `None` until a device buzz
  sets it (`game.py:1285`).
- **Seen:** `display_reveal.png` and `host_reveal.png` still show Beta highlighted
  yellow. `_highlight_team` returns `buzz_team_id` regardless of reveal state
  (`scoreboard.py:124-128`); mockup reveal/final strips are normal.
- **Smallest fix:** add a tag label under the name in the fusion card (hidden unless
  highlighted, text `BUZZED IN · {device}` at ~20–22×scale, ink bg/white text);
  return `None` from `_highlight_team` when `answer_revealed`; guard the moderator
  string to omit the parenthetical when the device name is `None`.

### S2. Disabled Correct/Wrong/Reset/Remove buttons keep saturated fills (selector typo)
- **Seen:** `host_lobby.png` / `host_question.png` - Correct is solid mint and looks
  clickable while no buzz is in (it is disabled, `moderator.py:918-925`).
- **Cause:** four inline stylesheets use `QPushButton disabled` (descendant selector,
  never matches) instead of `QPushButton:disabled`:
  `moderator.py:288,293,355,1301`. The inline sheet then overrides the app's disabled
  rule (`theme.py:815-819`).
- **Smallest fix:** add the colon in all four places. While there, darken the disabled
  text: `#7A7480` on cream is 4.38:1 (computed) at host 13–14px sizes - use
  `theme.MUTED` `#4A4450` (9.09:1 on cream) for the disabled foreground/border.

### S3. Welcome lobby: room code shrunk and top-clustered in a mostly-empty ticket; QR unframed
- **Seen:** `display_welcome.png` vs mockup welcome - mockup centres the ticket block
  vertically with giant PARTY (~166px) and a white-framed, bordered, shadowed QR
  (~350px). Implementation: ROOM CODE + code + dashed rule + URL huddle in the top
  third of the ticket panel (trailing `addStretch(1)`, `welcome_widget.py:259`,
  after a 108px code at `:311`); the QR panel is a tall slab with the 300px QR
  apparently floating mid-panel (`:262-272`), its quiet zone filled cream
  (`make_qr_pixmap`, `:64`) so it has no frame separating it from the panel.
- **Impact:** the room code is the lobby's primary instruction and the panel reads
  unfinished in a screenshot - the exact "composition left-heavy" polish the CD review
  flagged, amplified.
- **Smallest fix:** put stretch above and below the ticket block (or centre the inner
  layout), raise code to ~150–166×scale and URL to ~37×scale, and give the QR a white
  bordered sub-frame (a `_FusionPanel`-style white box behind `qr_label`) at ~340px.

### S4. Welcome/onboarding roster cards: team name tiny top-left, players large and centred
- **Seen:** `display_welcome.png`, `display_onboarding_start.png` - "Alpha Testers"
  sits small (~17px) in the top-left corner while "Alice Ava" renders larger (~23px),
  centred horizontally and sunk toward the card bottom; no separator between players.
- **Cause:** `_apply_label_styles` caps the team name at 17×scale but players at
  23×scale (`onboarding.py:120-126`); the name is left-aligned (`:232-236`) while the
  users grid is centred (`:169,180,248`). Mockup ticket teams are name 31px over
  players 26px, both left-aligned under it (`mockup.html:117-119`).
- **Smallest fix:** invert the caps (name ~28–31×scale, players ~22–26×scale),
  left-align the users grid under the name, keep the coloured left tab. Same widget
  serves lobby + onboarding start/ready, so one fix covers all captures.

### S5. Editor still marks boost with a star; default tab, header colours, Save hierarchy diverge
- **Seen (code):** boosted cells prepend `"★ "` to the button text
  (`editor.py:736-739`) - the one surviving ★ in the app, against the brief's
  "stars replaced by underline boost marker" + legend (`BRIEF-fusion-06.md:129-131`).
  There is no underline and no legend anywhere in `editor.py` (grep: no `setUnderline`,
  no legend label).
- **Seen (capture):** `editor.png` opens on the **Teams** tab (mockup: Boards active);
  Save is a white button with green tick left of Cancel (`editor.py:501-508`
  `QDialogButtonBox` + `_style_dialog_buttons:68-74` icons only), where the mockup
  footer is Cancel then ink/black Save right-aligned. No Boards-tab capture was
  supplied, so the 5×5 grid, boost cells and legend cannot be visually verified -
  that absence is itself a finding.
- **Code-confirmed extras:** every category header button gets the same yellow
  `boardHeaderButton` style (`editor.py:722-723`; `theme.py:842-850`) instead of the
  five arcade column colours; tabs are added Teams-first with no
  `setCurrentIndex(1)` (`editor.py:492-499`).
- **Smallest fix:** underline the value in boosted cells (needs a two-label cell or
  rich-text value - a plain `QPushButton` font would underline the snippet too),
  add the "Underlined value = boosted question" legend, select the Boards tab on
  open, colour headers per column, and style Save ink/white in fusion. Recapture
  the Boards tab.

### S6. Host panel: unboxed team scores, icon-only stretched steppers with no accessible name, full-width answer bar
- **Seen:** `host_*.png` right panel - team score is a bare `0` flush to the card's
  right edge (mockup: boxed paper chip, `mockup.html:262`); the −/+ buttons stretch
  to ~180px-wide rectangles (mockup: 44px squares); the answer highlight is a
  full-width yellow bar even for "A plain text clue" (mockup: highlight hugs the text).
- **Cause:** score label is plain bold 20px with no box (`moderator.py:1265-1269`);
  minus/plus are textless `QPushButton()` with tooltips only, laid out via
  `add_balanced_button_row` (`:1272-1305`, labels explicitly blanked at `:1375-1379`);
  the answer `QLabel`'s yellow background fills its stretched widget width (`:259-265`).
- **Smallest fix:** give the score label the boxed chip style; fix steppers to 44px
  and set `setAccessibleName(f"Decrease {team.name} score")` (tooltip then carries
  the ±delta); add the answer label with left alignment / maximum width so the
  highlight hugs the text. Also: "Buzzers open." is plain text (`:267-271,1075-1077`)
  where the mockup has mint square + text + `OPEN` tag - fold into the same pass if
  touched (polish P4).

---

## Polish

- **P1. Top pill is two islands.** Mockup: one ink pill, value chip inside it
  (`mockup.html:151-161`). Implementation: two separate bordered labels with a 14px
  gap (`question_widget.py:476-493,598-608`; same pattern `final_display.py:149-163,205-219`),
  and no coloured stage shadow (coral/mint/blue) that Qt labels can't paint via
  stylesheet. Fix: spacing 0 in fusion so the boxes join into one bar. The 14px
  `BOOST` badge (`question_widget.py:489-493,609-613`) is also below TV-readable size.
- **P2. Played tiles vanish in the host preview.** `paintEvent` returns early for
  inactive tiles (`board_widget.py:189-191`), leaving a paper-coloured hole -
  visible top-left in `host_final.png`. Paint a bordered empty tile in fusion.
- **P3. Final submitted indicator lost its pill.** Mockup: bordered pill with three
  dots + "0 / 3 submitted" (`mockup.html:178-186`). Implementation: bare muted text
  22px (`final_display.py:51-56,220-222,326`; colour from `theme.py:754-758`).
  Contrast passes (muted/paper 8.58:1) but it reads as a caption, not a status pill.
- **P4. Host "Buzzers open." cue** - see S6 tail. Text-only status where mockup has
  square + `OPEN` tag; colour-only online dots in player rows (`moderator.py:1325-1336`,
  ●/○ glyphs - verify they render natively, see residual checks).
- **P5. Buttons/inputs have no hard shadows.** Painted cards do (`theme.hard_shadow_draw`),
  but `QPushButton`/labels/inputs are border-only (`theme.py:797-838,897-917`) - captures
  confirm host/editor controls look flat next to tile shadows. A zero-blur
  `QGraphicsDropEffect` (offset ~4) on fusion buttons would close the gap; weigh the
  repaint cost, or accept and note the flat-control look as the Qt dialect.
- **P6. Lobby left panel voids.** Boards checklist box stretches to fill ~55% empty
  height (`host_lobby.png`; `welcome_widget.py:452-470`), and the stage combo is a
  blank disabled rectangle before the game starts (`moderator.py:441-450,794-816` -
  add placeholder text "Lobby"). The empty stage combo is pre-game state, not a
  theme defect, but it reads broken in a screenshot.
- **P7. Buzzer join page.** Room-code placeholder is grey pixel type at 22px
  (`fusion.css:219-231`, `#7A7480` on white = 4.53:1, borderline) and the typed-code
  letterspacing makes "E.G. ABCD" hard to scan; the hint (`index.html:46`,
  `fusion.css:172-179`) is muted 15px - passes contrast (8.58:1) but is small.
  Footer Captain badge markup/JS exist correctly (`index.html:71`;
  `buzzer.js:85-86`) - its absence in `buzzer-buzz.png` most likely means that
  capture's player was not captain; verify on a real phone rather than treating
  it as a defect. App title "NoParty! Buzzer" in pixel (`index.html:26`) is
  wordmark-like and fine.
- **P8. Stale comments/docs.** `board_widget.py:7` still says boost uses "a star";
  `question_widget.py:3-4` describes the classic cream/purple card; `moderator.py:7`
  docstring says "Final Jeopardy" (internal only - the `host_final.png` answer bar
  text "Final Jeopardy" is testgame answer content, not an app label, and is correct).
  Update the two display docstrings while touching those files.

---

## Accessibility (Qt) - what exists, what's missing

**Buzzer web app is the strong side:** labelled inputs (`index.html:28-40`),
`role="alert"` errors, ≥52px targets (`fusion.css:40`), blue `:focus-visible` rings
(`:214-217,278-281,452-455,538-541`), `prefers-reduced-motion` block (`:577-585`),
dot **plus text** connection state. Keep.

**Desktop Qt gaps (no `setAccessibleName` anywhere in the repo - grep-verified):**

- **Icon-only buttons rely on tooltips alone:** team −/+ steppers
  (`moderator.py:1272-1281`), clue-tile transport buttons (`board_widget.py:260-269`,
  also `NoFocus` at `:267`), lobby board up/down (`welcome_widget.py:459-466`).
  Qt tooltips are not accessible names; screen readers/QT accessibility will announce
  little or nothing. Smallest fix: `setAccessibleName` on each (per-team for steppers).
- **Host board tiles are mouse-only custom widgets:** `QuestionCard` is a `QWidget`
  with `mousePressEvent` only (`board_widget.py:121-165,223-230`) - no focus policy,
  no keyboard activation, no accessible name like the mockup's
  `aria-label="Category, value"`. Fix: `StrongFocus` + Enter/Space handling +
  `setAccessibleName(f"{category}, {value}")` (`, boosted` when underlined).
- **Focus visibility is button-only:** fusion defines just `QPushButton:focus`
  (4px blue border, `theme.py:812-814`); inputs, combos, lists, spin boxes and tabs
  get no custom focus ring in the fusion stylesheet (`:897-954`). Add `:focus`
  variants reusing the blue treatment. No capture shows a focus state - verify by
  tabbing through host + editor on native Windows.
- **No reduced-motion handling on desktop.** `pop_in` scale/fade
  (`transitions.py:294-374`), card flip 300ms (`question_widget.py:222-226`),
  tile→card scale 270ms (`:366-368`) and the diagonal board wave
  (`board_widget.py:519-550`) all run unconditionally; nothing queries the OS
  animation setting. Minimal approach (Windows-first app): one cached helper in
  `theme.py` reading `SystemParametersInfo(SPI_GETCLIENTAREAANIMATION)` via ctypes,
  gating those durations/delays to 0 when animations are off. Document it as
  Windows-only; the buzzer already honours the web media query.

**Contrast summary (computed):** ink on yellow 13.15:1, ink on coral 5.95:1, ink on
blue 6.08:1, ink on mint 10.74:1, ink on cream ≈17:1, white on ink 18.98:1,
muted `#4A4450` on paper 8.58:1 / on cream 9.09:1, GOOD `#0B7A4B` on cream 5.21:1 -
all pass AA for their sizes. The one marginal pair is disabled `#7A7480` on cream
at **4.38:1** (S2). Remaining legibility risks are size, not colour: TV score glyphs
(B1), 22px submitted text (P3), 14px `BOOST` badge (P1), host 13–14px labels are
operator-distance and consistent with the mockup.

---

## UX / config / docs

- **`fusion` default, `classic` selectable - correct.** `config.json:8` ships
  `"fusion"`; `main.py:180-193` parses/aliases the key (unknown/missing → unset →
  `theme.DEFAULT_THEME` fusion at `theme.py:24,1006-1014`), `:242,306` applies it
  before window creation, and the buzzer serves `fusion.css` vs `style.css` from the
  same setting (`controller.py:998`, `index.html:9`). There is deliberately no CLI
  `--theme` flag (`main.py:197-248`), matching AGENTS ("explicit CLI flags override
  the non-theme ones").
- **Docs accurate.** `README.md:67-87` (config example + theme row, fallback wording
  matches `main.py` behaviour) and `AGENTS.md:49-51` both describe the shipped
  behaviour. `tests/test_theme.py:29-81` covers defaults, aliases, config parsing.
  One naming note: `theme.py:117` keeps `_theme_name = "classic"` at import time for
  legacy tests - harmless, but anything reading tokens before `apply_theme` sees
  classic values; already documented at `theme.py:1025-1027`.
- **Question text is auto-fitted and uppercased** (`question_widget.py:139,321-328`):
  a two-word answer renders enormous (`display_reveal.png` "A PLAIN TEXT CLUE" fills
  the card) while a long question shrinks toward the 14px floor. This is arguably
  better TV behaviour than the mockup's fixed sizes, but the uppercase transformation
  changes every authored question's voice versus the mockup's sentence case (S9 in
  font audit). Decide deliberately: keep autosize, drop `.upper()` in fusion.
- **Editor/session defaults:** editor opens on Teams (S5); session setup defaults are
  otherwise sane (first session/board selected, Start game 44px yellow primary,
  `welcome_widget.py:472-476`).

---

## What already matches the mockup well

- **Tokens & construction:** exact palette/paper/ink (`theme.py:76-111` vs
  `mockup.html:12-14`), flat paper, radius-0 painted cards with single 4px borders
  and hard offset shadows, press-down painted states on tiles/cards.
- **Board:** pixel TV values large and crisp; five arcade category colours in order;
  selected host tile yellow; boost underline present on host preview only, absent on
  TV tiles - exactly the addendum's scoping. Host preview values are sans (dense rule).
- **Stage cards:** yellow/mint/blue fills, ink Space Grotesk heroes, single borders,
  stickers on the right stages in the right colours (see compliance table).
- **Score strip layout & states:** coloured tab, name left, boxed numeral right;
  buzzed card yellow fill + ink score box with white numeral (`scoreboard.py:46,132-140`)
  - the borrowed 05 idea is faithfully built; only its size (B1) and missing tag (S1) fail.
- **Welcome structure:** yellow marquee bar with pixel wordmark + session tag, mint
  ROOM CODE chip, dashed perforation, URL + local fallback, QR card, three tabbed team
  cards, no "Scan to join" - all present; composition/scale are the issues (S3/S4).
- **Host hierarchy:** yellow Next-stage primary, yellow banner, answer presence,
  mint Correct / coral-outline Wrong / ink Close-buzzers row, team cards with
  Rename/Remove/captain/Kick, Settings + coral Reset - all in mockup positions.
  (Disabled-fill bug S2 notwithstanding.)
- **Buzzer:** coral slab, pixel BUZZ in ink (5.95:1), TAP TO BUZZ pill, Connected
  dot+text, session tag, team footer - the cleanest screen-to-screen port.
- **Theming plumbing:** bundled Press Start 2P + Space Grotesk for both Qt
  (`jparty/data/fonts`, `theme.py:158-174`) and web (`buzzer/static/fonts`,
  `fusion.css:5-25`); classic stylesheet preserved alongside fusion
  (`theme.py:250-579,583-978`); config/docs/tests aligned as above.

---

## Residual verification (needs real Windows/devices - offscreen captures can't prove these)

1. Native Windows Qt rendering: Press Start 2P metrics at 52px scores / 108→166px
   room code, Space Grotesk ●/○ player-status glyphs (`moderator.py:1326`), ★ icon
   rendering, and any font substitution the offscreen platform may hide.
2. Real-TV photograph at 3 m in a lit room: pixel board values, **new** 52px scores
   including 4-digit and negative values (`scoreboard.py:251` formatting), sticker
   legibility, paper-cream washout under room light/projector.
3. Real QR scan from a phone at the welcome card's size/distance, including the
   cream quiet zone (`welcome_widget.py:57-79`); normalise the capture's `:0` port
   URL artefact (harness had no server) by capturing with a live server.
4. Real phone pass: buzzer captain badge visibility (`buzzer.js:85-86`), pressed/
   disabled states, wager/Final pages, join-page placeholder readability.
5. Motion frames: question→buzzed→reveal transitions and the board diagonal wave
   (ghosting/clipping at card corners under scale animations), plus focus-ring
   captures by keyboard through host + editor, and OS reduced-animation behaviour
   once S-reduced-motion lands.
6. Stress layouts: long category names (fixed 92px/76px headers,
   `board_widget.py:337-341`), long team names in score/roster cards, 3-line
   questions and answers under the sticker, minimum host-window size crowding.
7. Classic theme visual regression - no classic captures were supplied; code paths
   are intact but "classic unchanged" is unverified visually.
8. Missing capture: editor **Boards** tab (grid, boost cells, legend) - required
   before S5 can be signed off.

---

## Addendum - fixes verified (re-check of updated captures)

**Verdict: no blocker remains. B1 and S1–S6 are resolved in the updated captures and
code; sign-off is reasonable subject to the still-pending real-device checks
(3 m TV photograph, QR scan, native-Windows rendering).** Two cosmetic residuals
below are explicitly **not** blockers and need no redesign round.

Scope: updated captures in `design/implementation-captures/fusion/` (incl.
`editor.png` Boards tab, `editor_teams.png`) plus spot code checks. Nothing else edited.

| Finding | Verdict | Evidence |
|---|---|---|
| **B1 TV scores** | **Resolved.** Card min-height 122, 52px pixel base, compact sans (`scoreboard.py:135-157,290`; capture boxes now visibly larger, `display_board.png`). Host preview numerals are sans boxed (`host_board.png` bottom strip). Negative scores now red via `theme.BAD` (`scoreboard.py:139,284-318`, code-verified; no negative capture supplied). | Pass |
| **S1 buzzed tag / highlight leak** | **Resolved.** `BUZZED IN · BOB` black tag under Beta name on buzzed TV card (`display_buzzed.png`; `scoreboard.py:98,323-331` incl. `answer_revealed_changed` refresh). Reveal captures show all cards normal again (`display_reveal.png`, `host_reveal.png`). Host buzzed status no longer prints `(None)` (`host_buzzed.png`). | Pass |
| **S2 disabled selectors** | **Resolved.** `QPushButton:disabled` everywhere (`theme.py:815-819`, `moderator.py:293,298,360,1331`); Correct/Wrong render cream/muted/ink-bordered when disabled and mint/outline only when enabled (`host_lobby.png` vs `host_buzzed.png`). Disabled text remains `#7A7480` (4.38:1) - marginal but acceptable for disabled controls; polish only. | Pass |
| **S3 welcome** | **Resolved.** Ticket block vertically centred, room code at 150px, QR 340px inside a white bordered frame, title 58px (`display_welcome.png`). 4-char codes still leave right-hand ticket space - reads as ticket stub, as in mockup. | Pass |
| **S4 roster cards** | **Resolved.** Name now larger (27px) above 22px left-aligned players with coloured tabs (`display_welcome.png`, `display_onboarding_start.png`). | Pass |
| **S5 editor** | **Resolved (fusion).** Opens on Boards, coloured category headers, legend present, black Save (`editor.png`); star gated off in fusion (`editor.py:776-787`, classic keeps `★`). Residual nit: underline covers the whole cell (value + snippet + type tag) rather than the value only as the legend wording implies - cosmetic, not a blocker. Cancel/Save sit bottom-left rather than right-aligned; cosmetic. | Pass |
| **S6 host panel** | **Resolved.** Boxed team-score chips, 44px −/+ steppers, bordered team cards, dark player labels (`host_*.png`); mint `Buzzers open.` status pill present (`host_question.png`). Answer bar still full-width - unchanged cosmetic. | Pass |
| Stage pill / stickers / final pill (bonus fixes) | **Pass.** Single unified pill with in-bar value chip and stage-coloured shadow (`display_question/buzzed/reveal/final.png`); stickers now tilted −4° (`BUZZED IN!`, `ANSWER!`, `FINAL!` all visible, no clashes); submitted indicator is now a bordered pill (`display_final.png`, dots omitted - fine). | Pass |

**Carried-over polish (unchanged, non-blocking):** played-tile hole in host preview
(`host_final.png` top-left - P2), uppercase fitted question text, pixel onboarding
headings, flat (shadow-less) Qt buttons, and the desktop a11y/reduced-motion gaps.
None blocks a game night; track separately.

**Still needs real-device verification** (unchanged from residual list): 3 m TV photo
for 52px pixel scores incl. multi-digit/negative, QR scan at distance, native
Windows glyphs (●/○ player status still renders box-like offscreen in `host_*.png`),
real-phone buzzer captain badge (still absent in `buzzer-buzz.png` - capture player
apparently not captain; verify live), focus/keyboard pass, classic-theme visual check.
