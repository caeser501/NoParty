# NoParty - Proposal 06 Fusion: Pre-implementation Review

**Verdict: Ready to implement after one minor cleanup pass. No blockers.**
06-fusion honours every annotation (no stars, no bezels/bulbs/double borders, pixel type
back on the big readouts, 05's score strip, boost underline kept and unified), reads as a
clean evolution of 01 rather than a mash-up, and passes contrast/accessibility checks.
The fixes below are small (two TV micro-label sizes, welcome composition, editor legend
spacing) and can be folded into the implementation pass without a re-review round.
Implementation can start on the strength of these mockups, subject to the runtime checks
listed at the end (real-TV pixel-numeral photograph, Qt font/shadow port, motion frames).

**Scope/method:** all 9 full-res screens + `sheet.png` in `design/screenshots/06-fusion/`,
`design/BRIEF-fusion-06.md`, `design/references/annotations-01-05.png`, 01/05 round-2
renders for comparison, and `design/proposals/06-fusion/mockup.html` source. Zoom crops in
temp `C:\Users\Julius\AppData\Local\Temp\opencode\creative_director\round2\fusion06\`
(board values, score strip, buzzed tag, welcome PARTY, buzzer word). Contrast recomputed
from tokens. Nothing on port 8080 touched; no git; no repo files edited other than this review.

## Annotation compliance - verified in renders and source

| User mark | Verification |
|---|---|
| "no random stars" | **Pass.** No decorative star anywhere in the 9 renders. Source search: the only `★` glyphs are the four functional `★ Make captain` buttons (host, `mockup.html:727-765`) - required copy from the brief, not stickers. No star SVGs, no corner stars, no selected-tile star tag. |
| "random boxes are too much" / "no double border or random adon things" | **Pass.** No cabinet bezels, bulb rows, halftone dots or corner sticker boxes. Code search for `bulb/halftone/bezel` finds nothing; every card is one 4px ink border + one hard offset shadow (e.g. `.stage-card{border:var(--bd); box-shadow:10px 10px 0 ink}` `:167-169`). Allowed functional labels present and clean: stage pill, `BUZZED IN · BOB` tag, `0 / 3 submitted` pill, status pills, editor legend. No `QUESTION!/ANSWER!/FINAL!` corner stickers. |
| "YES Pixel font I like" | **Pass.** Press Start 2P on wordmark (66px, `:82`), `PARTY` (166px, `:98`), TV board values (56px, tile CSS), TV score numerals (44px, `:61`), `BUZZ` (66px, `:387`). Dense host/editor stays Space Grotesk 700 per brief (`:197,207`). |
| "I really like the style of the scores here" (05 strip) | **Pass, on all five TV screens.** Cream card, coloured left tab, team name left, white bordered score box right (`.score-card/.score-tab/.tscore`, `:53-65`), plus the compact host version with sans numerals (`:203-209`). |
| "keep the underline for boost" | **Pass and unified.** Same boosted set (Animal Antics 100, Cartoon Chaos 200/300, Everyday Objects 400, Snack Attack 500) carries an ink underline bar on the TV board (`.boost-bar` 118×12px, `:148-151`), in the host preview (84×9px, `:201`), and as text underline in the editor (`.is-boost`, `:334`) with legend "Underlined value = boosted question" (`:826-828`). Tiles and editor cells also carry the boost in aria/screen-reader text (`:520-533,627-646,856-879`). |
| Pixel score numbers back | **Pass.** TV scores are Press Start again (44px), answering the user's question - with the round-1 lesson applied: they are big boxed numerals now, not tiny chips. See legibility note below. |

## Scores

| Category | Score /10 | Basis |
|---|---:|---|
| Style fidelity (to fusion brief + annotations) | **9** | Every keep/remove instruction honoured; 01 construction + 05 palette/pixel/score-strip fused coherently. |
| Distinctiveness | **8** | Clearly 01's clean silhouette, but pixel board values, pixel PARTY/wordmark and the ticket score strip separate it from both 01 and 05 sheets at a glance. |
| Hierarchy & legibility | **8** | Space Grotesk question/reveal/final are the heroes; pixel board values legible (crop-verified); pixel scores and two TV micro-tags are the small end (below). Host hierarchy correct throughout. |
| Craft / polish | **8** | Single-border discipline everywhere, no clipping, no leftover decoration; welcome/editor negative space is the only remaining untidiness. |
| Accessibility & fidelity | **9** | All contrast pairs ≥5.95:1 (table below); 82 aria-labels incl. every tile; focus-visible with inverted dark variant; reduced-motion block; all required copy/controls present, no invented status copy. |
| **Total** | **42 / 50** | (For scale: 01 round 2 = 43, 02 = 42 - fusion is in the same band, with the user's chosen direction.) |

## Screen-by-screen findings

### Welcome - clean, pixel hero lands, composition left-heavy
Yellow marquee bar (pixel `NoParty` left, `Sample Game Night` tag right, single border +
hard shadow, no bulbs), mint `ROOM CODE` tag, giant pixel `PARTY`, dashed ticket
perforation, both URLs, join cue; QR card with black `SCAN TO JOIN` tag; three ticket team
cards with coloured left tabs. No stars/doodles/cabinet. Two composition notes (polish):
the marquee centre (~900px of empty yellow between wordmark and session tag) and the ticket
panel's right side (content cluster ends ~450px before the panel edge; the dashed rule
frames the void so it reads as a ticket stub - acceptable, but centring the ticket-inner
block or enlarging PARTY toward ~190px would fill it). The QR card also carries generous
empty space above/below the code (content is vertically centred). Nothing is clipped.

### Board - pixel values legible at full-res; boost underline consistent
Press Start 56px values crop cleanly (`06-board-values.png`): 1, 2, 3, 4, 5 and 0 are all
distinct glyphs with no ambiguity at render size; on a 1080p TV at 3 m these are ~56px
(~3.5 cm on a 55" set) high-contrast ink-on-cream numerals - readable, if chunkier/less
dominant than 01's 70px sans. Category headers fit one line each at fixed height in the
05 palette (yellow/blue/coral/mint/orange, ink text). Selected tile = yellow fill + lifted
shadow, no star. Boost underlines align on the same baseline row-by-row (verified in crop -
boosted and plain tiles share baselines). Score strip is the 05 layout the user circled:
tab + name left, boxed pixel `0` right.

### Question / Buzzed / Reveal / Final - the fusion at its best
Single-border stage cards, no corner stickers, no stars. Question (164px Space Grotesk on
yellow, `:174`), reveal (148px on mint, `:175`) and final (108px on blue, `:176`) are
unambiguous heroes. Top pill (white text on ink, yellow value chip; shadow colour shifts
coral→mint→blue per stage - a tidy system, not a double border). `0 / 3 submitted` pill sits
below the final card with clear margin, three CSS dots + text. **Buzzed:** Snack Pack card
flips to yellow fill, its score box inverts to ink with a white pixel `0`, and a black
`BUZZED IN · BOB` tag sits under the name - three cues (fill, inversion, text), none of them
colour-only. One size problem: the buzz tag is 16px (`:73`), illegible from a couch (see fixes).

### Host - hierarchy exactly as prescribed, dense but readable
Next stage yellow primary (top-right), banner yellow, answer highlighted, `Buzzers open.`
with square + text + `OPEN` tag, Correct mint solid, Wrong white/red-outline, Close buzzers
ink (with the inverted focus variant applied, `:699`), Pause/Replay/Stop/Spotify quiet,
Adjust points stepper, team rows with small square −/+ steppers, centred Rename, coral
Remove, player rows with `★ Make captain` / Kick, Add team, Settings… and coral Reset to
lobby… all present and inside the frame. Left preview uses sans values (dense, per brief),
05-palette headers, yellow selected tile with boost underline matching the TV board's
boosted set, and the compact score strip. Mini NoParty lockup in the title fits cleanly.
No stars, no double frames.

### Editor - usable form, underline language carried through
Title bar with EDIT tag and coral close, labelled session/board/multiplier fields, tabs
with Boards active (yellow), single-select board list (yellow fill + bar), Add/Remove moved
up under the list, hint line, 5×5 grid with underlined boosted values and a legend box
(`Underlined value = boosted question` with a mini-cell example), Cancel/Save right-aligned
(Save ink with white text and the dark focus variant, `:891`). Snippets truncate with
ellipses, nothing clipped. The legend is pinned to the column bottom (`margin-top:auto`,
`:326`), leaving a ~170px gap under Remove - the same inherited gap as 01; polish only.

### Buzzer - clean, dominant, no leftover decoration
Cream status card (green dot + `Connected` text, session tag), giant coral slab with pixel
`BUZZ` in ink (ink on coral = 5.95:1, large text) and a black `TAP TO BUZZ` pill, footer
team name + black `Captain` tag. No stars, bulbs or clipped strips (contrast with 04's
round-2 buzzer). Targets are phone-scale; status is not colour-only.

## Contrast (computed, ink `#101014` unless stated)

| Pair | Ratio | Verdict |
|---|---:|---|
| ink on yellow `#FFD23F` | 13.15:1 | AA pass |
| ink on coral `#FF5252` | 5.95:1 | AA pass |
| ink on blue `#2196F3` | 6.08:1 | AA pass |
| ink on mint `#3DDC97` | 10.74:1 | AA pass |
| ink on orange `#FF9800` | 8.81:1 | AA pass |
| ink on cream/white/paper | 17.3–19.0:1 | AA pass |
| white on ink (pills, Save, Captain) | 18.98:1 | AA pass |

No low-contrast micro-labels by colour. The two small TV texts below are *size* problems,
not contrast failures. Host/editor 15–16px labels are laptop-distance text, consistent with
01 and acceptable for an operator tool.

## Accessibility / code audit

- Focus: global 4px ink ring with 4px offset (`:26`); `.btn-dark` inverted ring for the two
  ink buttons actually used (Close buzzers `:699`, Save `:891`). No rendered focus state
  exists in the captures - verify visually during implementation.
- Reduced motion: block at `:404-409` kills transitions/animations and hover/active/
  selected transforms.
- Aria: 82 labels; every TV/host tile is `Category, value` (+ `, boosted` where underlined,
  `aria-pressed` on the selected host tile); icon-only steppers labelled; editor boosted
  cells carry visually-hidden "boosted" text. Tabs use tablist semantics (from 01 base).
- Copy/data: required-string audit finds nothing missing and no invented status copy
  (no AUTO-SAVE/session-file/insert-coin artefacts from other proposals). No `$` on values.
  The small helper "per correct answer" beside Adjust points is within the brief's
  tiny-helper-label allowance.

## Prioritized fixes

### Blockers
**None.** Nothing here would embarrass the user, break a required control, or fail AA.

### Should-fix (one cleanup pass, before or during implementation)
1. **Buzzed tag too small for its screen.** `.buzz-tag` at 16px (`mockup.html:73`) cannot be
   read from 3 m; it is the text leg of the non-colour cue. Raise to ~24px Space Grotesk 700
   (keep the ink pill), and let `.score-card` min-height grow (~108→128px, `:55`) so name +
   tag stack keeps air. The yellow fill and inverted score box mean this is not a blocker -
   but the tag should earn its place.
2. **QR tag pixel text at 15px** (`.qr-tag`, `:111`): dotted and illegible at TV distance.
   It is supplementary (the sans join cue below the URLs carries the message), but either
   bump it to ~20px pixel or restyle as sans 700 22px. One-token change.
3. **Pixel score numeral legibility headroom.** 44px Press Start (`:60-62`) renders a `0`
   glyph only ~30px tall inside a 96×72px box - readable in crops, but it is the smallest
   hero readout on every TV screen and perceptibly weaker than 01's boxed numeral. The user
   asked for pixel scores back; give them presence: try 52px pixel in a taller box
   (min-width already allows multi-digit growth, `:62` - verified, no overflow risk for
   4-digit scores), then confirm with a real-TV photo at 3 m. If 52px crowds the name,
   keep 44px; do not go smaller.

### Post-selection polish
4. Welcome composition: centre the marquee group or enlarge pixel `PARTY` (~166→190px) so
   the ticket panel fills; reduce QR-card vertical void (align content to top with the tag,
   or enlarge QR). Team ticket cards are similarly left-clustered - acceptable ticket style,
   optionally centre the name/player block.
5. Editor legend gap: move the boost legend up directly under Add/Remove instead of pinning
   it to the column bottom (`margin-top:auto`, `:326`), or stretch board rows to fill.
6. Buzzed score-card rhythm: with the tag added, Snack Pack's name/tag stack sits top-aligned
   while neighbours centre - centre the stack vertically once fix 1 lands.
7. Tile hover fill (yellow, `:143`) equals the selected fill; the selected tile's lift +
   thicker shadow distinguishes it, so this is cosmetic - consider a cream-darken hover on
   the TV board only if it ever feels ambiguous in motion captures.

## Aesthetic judgment

This reads as intended: **01's clean, confident construction wearing 05's arcade accent
colours and pixel display type - an evolution, not a mash-up.** The discipline that makes
it work is subtraction relative to 05 (every bauble the user crossed out is gone) plus one
strong borrowed idea executed exactly (the ticket score strip) and one user-kept mechanic
disguised as decoration removed (boost underline everywhere, with a legend where it matters).
At sheet size it is recognisably distinct from both parents: pixel board/score numerals and
the yellow marquee header separate it from 01; the absence of bezels, bulbs and stars
separates it from 05. The remaining untidiness is negative space on welcome/editor, not
style drift.

## Implementation readiness + deferred runtime verification

**Implementation can start now.** Suggested order: (1) the three should-fixes above as a
single token/CSS pass; (2) Qt port - bundle Press Start 2P + Space Grotesk as font files
(metrics at 56/44px pixel sizes are the risk, not availability), hard shadows via graphics
effects or painted offsets, press-down transforms on widgets; focus rings rendered and
checked on ink fills; (3) runtime verification that mockups cannot provide: a real-TV
photograph at 3 m in a lit room for pixel board values (56px) and scores (44/52px) -
especially `0` vs `8`-less confusion and multi-digit scores; motion/transition frames for
question→buzzed→reveal (ghosting at card corners under the lift/shadow changes); focus and
pressed states on the buzzer; long category/team names and three-line questions in the
fixed-height headers/cards; minimum host-window width. A real QR scan test at the welcome
card's code size closes the last unverified welcome item.

---

## Addendum - post-review cleanup (final check)

**Verdict: SIGN OFF for implementation.** Both user corrections and all three should-fixes
from the review above are correctly in place in the rendered screenshots and source. No new
regressions found. The minor cosmetics noted at the end of this addendum do not block building.

### User corrections - verified

- **No "Scan to join" anywhere.** Source search for `Scan to join` / `SCAN TO JOIN` /
  `join-cue` / `qr-tag` returns zero matches in `mockup.html`. Welcome render confirms: QR
  tag and cue line are gone; welcome is marquee bar → ticket panel (ROOM CODE, pixel PARTY,
  dashed rule, join URL, local fallback) → QR card → team ticket cards. QR is enlarged
  (~350px code, centred in its card). The host panel's required `Show join QR` utility
  button remains - that is a brief-mandated control label, not lobby copy.
- **No boost underlines on the TV board.** Board render shows plain pixel values on every
  tile (selected Animal Antics 100 = yellow fill, no underline, no star). Source confirms:
  TV tiles (`mockup.html:507-531`) are bare `Category, value` buttons with no `.boost-bar`
  spans and no ", boosted" in aria-labels. Boost underline remains exactly where the user
  wants it - operator views only: host preview tiles (`:621-640`, with boosted aria-labels)
  and editor cells + legend (`:822,850-873`; the legend text "Underlined value = boosted
  question" is unchanged and now correctly scoped to the editor).

### Cleanup items from the review above - verified

- **Buzzed tag legibility:** `.buzz-tag` is now 22px (`:71-75`, was 16px); render shows
  "BUZZED IN · BOB" clearly legible at full-res, with the yellow fill + inverted score box
  as redundant cues. Score card `min-height:128px` (`:55`) gives name + tag room; the stack
  sits centred in the taller card.
- **Pixel scores enlarged:** `.tscore` is 52px Press Start in a 112×84px box (`:61-64`,
  was 44px/96×72). Board/question/buzzed renders show a visibly larger, clearer `0`; the
  taller strip (128px) compresses board tiles and stage cards slightly but everything still
  fits 1080px with margins - no clipping on board, question, buzzed, reveal or final
  (checked on sheet + full-res). Host compact strip is unaffected (still Space Grotesk
  38px, `:206-209`, per the dense-host rule).
- **Editor void fixed:** board rows now `flex:1 1 0` (`:312-317`) so Warm-Up/Main/Last fill
  the column height and rhythm-match the grid; the boost legend sits directly under
  Add board/Remove (`margin-top:0`, `:322`) instead of pinned to the bottom. Editor render
  confirms no dead space and no clipping.
- Dead CSS for the removed join cue/QR tag is gone (zero matches above).

### Annotation compliance re-checked

No decorative stars (only the required `★ Make captain` host buttons), no double borders/
bezels/bulb rows/halftone/corner stickers, single 4px borders throughout. Pixel font remains
on wordmark, PARTY, TV board values, TV score numerals and BUZZ. The 05-style score strip is
unchanged in layout on all TV screens. Contrast pairs are untouched by the cleanup (all
≥5.95:1 as computed in the review above); focus-visible, reduced-motion and tile aria-labels
were not altered adversely (TV tile labels simplified only by removing ", boosted", as directed).

### Cosmetic notes (do not block implementation)

- The buzzed tag bar now stretches wider than its text (text left-aligned in a long black
  bar under the team name). It reads as an intentional label bar; hugging the text would be
  tidier, but it is not worth a re-render cycle.
- Welcome ticket panel retains negative space below the fallback URL and right of PARTY
  (ticket-stub framing; the dashed rule spans it). Acceptable and consistent with the
  original lobby's sparsity.
- The global `.boost-bar` rule (`:143`) is now only exercised by host-preview tiles via the
  `.host-left` override (`:196`) - harmless shared CSS, no visual effect on the TV board.

### Sign-off

**SIGN OFF for implementation.** Proceed to build on 06-fusion as rendered, with the
runtime checks already listed in the review above (real-TV 3 m photograph for the 52px
pixel scores and 56px board values, Qt font-bundle/shadow port, motion/focus frames,
long-text stress, real-QR scan). No further mockup round is needed.
