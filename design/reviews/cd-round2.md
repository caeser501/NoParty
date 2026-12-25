# NoParty UI Redesign - Creative Director Review, Round 2 (Sign-off)

**Scope:** Five revised proposals, now 9 screens each (welcome, board, question, buzzed,
reveal, final, host, editor, buzzer). Compared against `design/reviews/cd-round1.md`.
Builders' summaries were treated as claims to verify, not as evidence.

**Method / evidence actually inspected**

- New `sheet.png` for all five proposals, plus full-resolution screens for every changed or
  flagged surface: 01 welcome/buzzed/reveal/final/host/editor; 02 welcome/board/buzzed/
  reveal/host/editor; 03 welcome/board/question/buzzed/reveal/final/host/editor;
  04 welcome/question/buzzed/reveal/host/editor/buzzer; 05 welcome/board/buzzed/reveal/
  final/host/editor. Unchanged screens were checked on the sheets.
- Round-2 zoom crops in temp `C:\Users\Julius\AppData\Local\Temp\opencode\creative_director\round2\`
  (`05-buzzed-corner.png`, `02-buzzed-pill.png`, `02-board-live.png`, `04-buzzer-top.png`,
  `03-score-strip.png`, `01-host-panel-r2.png`, `03-host-panel-r2.png`).
- Contrast recomputed from the new CSS tokens (WCAG luminance). Key round-2 values:
  04 black on `#3D7BFF` 5.48:1, white on `#2456CC` 6.41:1, white on `#7C3AED` 5.70:1,
  yellow on black buzzer pill 19.69:1; 02 white on sky-safe stops `#3A6EA5` 5.31:1 /
  `#1E4E79` 8.67:1; 03 pink-safe `#FF3D8B` on panel `#241B4D` 4.70:1 (Wrong), black on
  pink `#FF006E` 5.48:1, black on cyan 16.75:1, black on green `#3DFF9A` 15.97:1;
  01 black on reveal green 7.56:1. **All previously failing pairs now pass AA.**
- Source audit: all five files contain the 9 `data-screen` sections including `buzzed` and
  `reveal`; aria-label counts round 2: 01 = 88, 02 = 71 (was 27), 03 = 19 in source with
  runtime-generated tile labels (`mockup.html:667`), 04 = 66 (was 14), 05 = 83.
  `focus-visible` and `prefers-reduced-motion` present in all five.
- No live app touched (nothing on port 8080), no git run, no repo files edited other than
  this review. Screenshots remain static captures - motion/focus/pressed behaviour is
  still unverified (see Deferred section).

## Round-2 score table (round 1 in parentheses)

| Proposal | Style | Distinct. | Hierarchy | Craft | A11y/Fidelity | Total | Round-1 total → change |
|---|---:|---:|---:|---:|---:|---:|---|
| 01 Neobrutalism | 9 (9) | 8 (7) | 9 (8) | 8 (6) | 9 (8) | **43** | 38 → +5 |
| 02 Colorful Retro | 9 (8) | 9 (8) | 8 (6) | 8 (6) | 8 (6) | **42** | 34 → +8 |
| 03 Retro-Futurism | 9 (9) | 9 (9) | 7 (5) | 8 (7) | 7 (5) | **40** | 35 → +5 |
| 04 Pixel Art | 8 (8) | 8 (8) | 8 (6) | 7 (6) | 8 (5) | **39** | 33 → +6 |
| 05 Neo-Brutal Arcade | 8 (7) | 8 (6) | 8 (6) | 7 (5) | 9 (8) | **40** | 32 → +8 |

**Sign-off summary: all five are SIGNED OFF for the shortlist.** Every round-1 blocker was
verified fixed in the rendered screenshots (not just in builder summaries), and the two new
screens work in all five. Remaining items below are post-selection polish, not presentation
embarrassments. I am not holding anyone back this round, and I have listed the residual
polish honestly per proposal so the winning builder inherits a clear punch list.

**Round-2 ranking: 01 > 02 > 03 = 05 > 04.** 03 and 05 tie on points with opposite
strengths (03 atmosphere/distinctiveness, 05 TV legibility/accessibility); they are framed
differently below rather than forced into a single order.

---

## 01 - Neobrutalism: SIGNED OFF (+5)

**Pick this if** you want the supplied neobrutalist tokens executed literally, with the
clearest couch and host-operator legibility in the round.

### Round-1 blockers - verified fixed

- Clipped blue square → now sits fully on-screen behind the QR card (welcome full-res);
  reads as a deliberate layered sticker, no longer guillotined at the viewport edge.
- Tofu squares → final pill now uses three `○` progress circles before `0 / 3 submitted`
  (final full-res); clean and self-explanatory.
- Blue shadow sliver on black buttons → Close buzzers / Next stage / Save now carry black
  shadows (host/editor full-res); no stray blue underline.
- Wrong demoted to white/red-outline, Correct sole solid green, Next stage is a yellow
  primary at top-right (host full-res). Hierarchy now matches the brief.
- Selected tile's unexplained square → now a white star on a black tag, legible at full-res
  on both TV board and host preview.
- Arrow/corner squares/red wordmark pixel removed; editor single-select now reads via yellow
  fill + thick left bar; Rename pills capped and centred; category headers equalised
  (Everyday Objects fits one line in the host preview); mini wordmark lockup added to the
  host titlebar.

### New screens

- **Buzzed:** excellent. `BUZZED IN!` tag on the card **plus** a black `★ BUZZED IN - BOB`
  pill inside the Snack Pack score card - colour, shape and text cues together.
- **Reveal:** green card (`ANSWER!` tag, black on `#4CAF50` = 7.56:1), unmistakably
  different from the yellow question card at sheet size. Best reveal differentiation in the round (tied with 05).

### Post-selection polish (not blockers)

- Welcome centre is now a large empty cream field between PARTY and the QR card (arrow
  deleted, join cue shortened to "Scan to join"). Consider widening the room-code block or
  restoring a short cue line at implementation.
- Editor: Add/Remove moved up and a legend mini-cell added, but a ~180 px gap remains
  between Remove and the legend box. Minor.

---

## 02 - Colorful Retro: SIGNED OFF (+8, largest improvement)

**Pick this if** you want an evolution of the current violet/cream identity with Y2K party
energy - lowest migration surprise for existing hosts.

### Round-1 blockers - verified fixed

- LIVE badge now inset inside the selected tile (board full-res + `02-board-live.png`
  crop): continuous yellow outline, no seam through the badge.
- Remove is now solid red-deep `#C9184A` with white text; Reset same treatment; Wrong is a
  red outline; Correct mint and a lemon Next stage finally give the host panel a readable
  primary/danger grammar (host full-res).
- Sky-safe gradient (`.sky-safe`, `mockup.html:48`): lightest stop `#3A6EA5` gives white
  5.31:1 - Silly Science, Next stage and Save all pass now.
- TV score strip rebuilt exactly as prescribed: name left, 52 px Archivo numeral in a lemon
  pill at right (board/question/final full-res).
- OS window chrome removed from welcome/host (kept only on the editor dialog, where it is
  a real window); duplicate room pill gone; invented `AUTO-SAVE`/session-footer copy gone;
  tile aria-labels added (source aria count 27 → 71); editor footer Cancel+Save grouped at
  right; left column filled with a boosted-cell legend mini-cell; heart corner motif unified.

### New screens

- **Buzzed:** Snack Pack card fills pink, score pill stays lemon, and a black
  `★ BUZZED IN` pill (lemon text) tabs over the card's top border. At zoom (`02-buzzed-pill.png`)
  the pill cleanly covers the border segment - it reads as a deliberate sticker tab, not a
  seam defect. Non-colour cue present.
- **Reveal:** yellow marker-highlight answer on the cream card - the most charming reveal
  treatment in the round, and clearly distinct from the plain question card.

### Post-selection polish (not blockers)

- Welcome `ROOM CODE` label is still small Silkscreen, though legible at full-res now that
  the window bar above it is gone.
- Buzzer heart was replaced by a starburst - good; the heart sticker on the QR card corner
  (welcome) slightly overlaps the pink header in a way that is intentional-looking. Fine.

---

## 03 - Retro-Futurism: SIGNED OFF (+5), with the largest post-selection polish note

**Pick this if** you want a dark broadcast/synthwave night - a TV that looks like a
transmission you tune into. Accept the Qt-port cost (below) as the price of the mood.

### Round-1 blockers - verified fixed

- Scores: Share Tech Mono numerals, name-left/score-right on TV (`03-score-strip.png` crop:
  the `0` now reads as a zero at full-res, gold on navy). Host-panel team scores are still
  small (~20 px at the panel's right edge) but are operator-at-arm's-length and adjacent to
  their steppers - polish, not a blocker.
- Host colour logic rebuilt: Correct solid green (black on `#3DFF9A` = 15.97:1), Close
  buzzers solid pink, Next stage solid cyan (16.75:1), Wrong in pink-safe on panel
  (4.70:1, passes AA), Reset to lobby solid pink with black text (5.48:1). Danger is finally
  visible.
- Sun removed from question/final/reveal cards (no clipped semicircle - question full-res
  is a clean neon frame). QR scanline removed (welcome QR is clean, corner brackets kept).
- CRT overlay is now TV-only in CSS (`mockup.html:29-32`: welcome/board/question/buzzed/
  reveal/final only; host/editor/buzzer excluded) - verified in source, host text renders
  clean in the host crop.
- Duplicate in-card eyebrows, welcome top-strip/equaliser/stats filler, and the duplicated
  host stage line are all gone.

### New screens

- **Buzzed:** pink-bordered/filled Snack Pack card with a `★ Buzzed in` pill and an
  aria-label change (`:667`) - non-colour cue present, on-system.
- **Reveal:** gold mono answer with gold frame and rule - clearly distinct from the white
  question text. Good.

### Post-selection polish (the one item I want on record)

- **Question/final type shrank when it changed face.** Sentence-case Share Tech Mono is the
  right call (round-1 recommendation), but at the rendered size (~64–84 px) the question now
  occupies a thin band in the middle of a very large empty card - on the sheet, 03's
  question/final screens look sparse next to rivals' hero type. It is legible at full-res,
  so it is not a shortlist blocker; but if 03 is selected, the first implementation task is
  to scale question/final/reveal type to ~100–110 px mono (or Orbitron caps at large size)
  and re-check multi-line questions. Similarly the welcome left panel now has an empty lower
  third where the equaliser bars used to be - negative space is acceptable there, but the
  panel dies a little below the URLs.

---

## 04 - Pixel Art: SIGNED OFF (+6)

**Pick this if** you want 16-bit arcade charm and are willing to bundle pixel fonts and
accept pixel numerals at small sizes. The friendliest dark option for a games-night audience.

### Round-1 blockers - verified fixed (contrast recomputed)

- Black on blue `#3D7BFF` = 5.48:1 (Cartoon Chaos header, host Show join QR / Close question
  now render black-on-blue in full-res); editor titlebar white on `#2456CC` = 6.41:1;
  Everyday Objects white on deepened `#7C3AED` = 5.70:1; buzzer hint yellow on black pill =
  19.69:1. All pass.
- Question/final now Space Grotesk 700 at ~75% measure (question full-res: huge white sans,
  no narrow column). The lone yellow "hearts" highlight is gone.
- Desktop top checker strips removed (board/question full-res have clean top edges, footer
  rule kept). Welcome marquee text replaced by an icon row; QR pattern visibly densified.
- Score `SCORE` micro-label dropped; pixel `0` at right of each strip now reads as a zero.
  Editor ellipses are proper `...`, footer is inside the frame, boosted-cell legend added,
  aria count 14 → 66.

### New screens

- **Buzzed:** Snack Pack card - yellow fill, red outline, black name and a red
  `▶ BUZZED IN` pill (black on `#FF5555` = 6.68:1). The strongest buzzed treatment on the
  pixel board; non-colour cue is unmistakable.
- **Reveal:** yellow card, black sans answer. Simple, loud, correct.

### Post-selection polish (not blockers)

- **Buzzer top checker strip is still clipped** at the phone viewport edge
  (`04-buzzer-top.png` crop: half-height blue/white blocks at y=0). The desktop screens were
  fixed; the phone was missed. One-line inset fix at implementation.
- Editor board-name row now ends mid-panel with dead navy space to its right (input was
  shortened); host preview headers still wrap to two lines (parity with the original app).
- Question type is now generic sans - correct for legibility, but it means 04's TV hero
  screens shed some pixel distinctiveness (welcome/board/buzzer carry the style instead).

---

## 05 - Neo-Brutal Arcade: SIGNED OFF (+8, joint-largest improvement)

**Pick this if** you want proposal 01's clarity inside an arcade-cabinet frame - colour-
blocked stage bezels and marquee energy without surrendering sans-serif legibility.

### Round-1 blockers - verified fixed

- Corner stars are now fully inside the card fill (`05-buzzed-corner.png` crop: white star
  sits on the yellow, bordered by the coral bezel and black inner frame - no line crosses
  the star, no overflow into the margin).
- TV scores rebuilt: name left, 54 px Space Grotesk numeral in a bordered box at right on
  board/question/buzzed/reveal/final (full-res). The inverted black score box on the buzzed
  Snack Pack card is a nice touch.
- Host steppers are fixed ~44 px squares; Rename keeps the flexible width (host full-res).
- Cabinet clip-art and icon rows removed from welcome; final submitted pill is now inside
  the card; editor has proper − □ × window controls and a legend; buzzer bulb row deleted;
  colours/contrast were already passing and still do.

### New screens

- **Buzzed:** coral bezel frame on the question card itself (stage-level cue) **plus** the
  Snack Pack card flipped to yellow fill with inverted score box and `★ BUZZED IN` pill.
  Redundant cues, exactly right for a noisy room.
- **Reveal:** mint card with mint bezel - stage colour-coding (ink question → coral buzzed
  → mint reveal → violet final) is now a learnable system, visible across the sheet at a glance.

### Post-selection polish (not blockers)

- Welcome left panel: with the cabinet illustration gone, the content block occupies only
  the left ~55% and the right half of the panel is empty cream (welcome full-res). At sheet
  size this reads as a layout hole. Fix at implementation by centring/widening the block or
  enlarging PARTY. This is the round's most visible empty space, but it is on the lobby
  screen's panel chrome, not on game-critical reading - hence polish, not a hold.
- Host panel team scores at top-right are still small pixel `0`s (TV strip was fixed, panel
  was not) - operator-distance acceptable, one font-size bump at implementation.
- Editor legend's boosted-cell icon is a crude lines-plus-star glyph compared with rivals'
  mini-cells. Cosmetic.

---

## Cross-proposal: 01 vs 05 resolved, and recommended shortlist framing

**Does 05 now earn its slot? Yes - narrowly, and only in its round-2 form.** In round 1,
05 was 01 with pixel numerals and stickers; showing both would have wasted a slot. The
round-2 cabinet-bezel system changed the silhouette: thick colour-coded frames (blue board,
ink question, coral buzzed, mint reveal, violet final), a full-width bulb marquee row, and a
control-deck score strip make 05 recognisable in a thumbnail next to 01's flat cream cards.
That is a genuine direction (arcade cabinet as product metaphor), not a reskin. If the user
cuts the shortlist to four, 05 is the one to fold back into 01 as an alternate skin - but
presented as five, all five earn their place:

- **01 Neobrutalism - the flagship.** "Pick this if you want the system you specified,
  executed cleanly, that any player can read from the couch and any host can run."
- **02 Colorful Retro - the evolution.** "Pick this if you want the current app's identity
  grown up with Y2K party energy, with the least surprise for your existing hosts."
- **03 Retro-Futurism - the night broadcast.** "Pick this if the TV should feel like tuning
  into a synthwave transmission - mood first, and you accept a harder Qt port."
- **04 Pixel Art - the 16-bit arcade.** "Pick this if charm and nostalgia are the pitch,
  and pixel type/font-bundling costs are acceptable."
- **05 Neo-Brutal Arcade - the cabinet.** "Pick this if you want 01's clarity framed as an
  arcade cabinet, with colour-coded stages you can read across the room."

03 vs 04 (the two dark options) are now cleanly differentiated: broadcast-neon caps/mono
vs pixel-bevels/sans-questions, and both fixed their round-1 contrast/score failures. No
proposal should be presented with a health warning; the honest differentiators to put in
front of the user are mood, evolution-vs-revolution (02 vs the rest), and implementation cost.

## Deferred to implementation / runtime (separate from shortlist readiness)

These apply to whichever proposal is selected; none of them blocks presenting the mockups:

- **Qt/QSS porting cost, per proposal:** 01 low (flat fills/borders, one font family to
  bundle); 05 low–medium (same plus Press Start accents and bezel borders); 02 medium
  (gel gradients and pill shadows need QSS gradients/QGraphicsEffects approximations;
  Archivo Black + Silkscreen to bundle); 04 medium–high (three font families, inset-bevel
  shadows need custom painting, pixel rendering must stay crisp when the real window is
  resized off 1920); 03 high (glow, RGB-split text and CRT scanlines have no QSS
  equivalent - budget for custom paint/overlay widgets; Orbitron + Share Tech Mono bundles).
- **Real QR scan test** at each proposal's code size/density from 3 m with a phone
  (04's densified pattern and all corner-bracket treatments especially).
- **3 m lit-room photographs** of the finalist board/question/score strip, including glare
  on the dark systems (03/04) - the mockup renders cannot answer this.
- **Motion and interaction frames:** hover/press travel, tile-select and
  question→buzzed→reveal transitions at early/mid/late frames (ghosting/corner seams),
  focus rings rendered against each system's own fills, buzzer pressed state. 03's CRT
  drift and 04's twinkle exist in CSS; their in-motion quality is still unverified.
- **Long-text stress:** long category/team names, three-line questions, media questions -
  still untested in all five; 03's mono question and 04's sans question are the two to
  re-check at length once type is final.
- **Responsive host window:** all mockups are fixed 1920×1080; the real host panel resizes.
  Minimum-width behaviour (especially 02's gel pills and 04's pixel host) needs a runtime pass.

## Evidence index

- Sheets + full-res (9 screens × 5): `design/screenshots/<slug>/{sheet,welcome,board,question,buzzed,reveal,final,host,editor,buzzer}.png`.
- Round-2 crops (temp): `C:\Users\Julius\AppData\Local\Temp\opencode\creative_director\round2\{05-buzzed-corner,02-buzzed-pill,02-board-live,04-buzzer-top,03-score-strip,01-host-panel-r2,03-host-panel-r2}.png`.
- Sources audited: `design/proposals/<slug>/mockup.html` (line refs inline); contrast scripts in the same temp folder (`contrast2.py`, `contrast3.py`).
- Round-1 baseline: `design/reviews/cd-round1.md`.
