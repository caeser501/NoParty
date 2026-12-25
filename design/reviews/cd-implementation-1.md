# Fusion Theme - Creative-Director Implementation Review #1

**Verdict: Fix first (targeted pass, no re-layout).** The implemented fusion is recognisable
and structurally faithful - pixel type, colours, stickers, score-strip shape, boost
underlines in operator views, clean buzzer - but three systemic drifts make it read at a
glance as "01 colours on classic construction" rather than the signed-off mockup: the TV
score strip renders at half its designed height, the welcome ticket/QR composition leaves
the lobby mostly empty, and the host panel is thin-bordered flat Qt styling with only the
colours changed. All three are token/QSS-level fixes (sizes, borders, label alignment),
not layout rewrites. Fix the five items in "Top fixes" and this is presentable; ship the
deferred runtime checks (native Windows capture, real TV/phone) alongside.

**Evidence:** all 18 captures in `design/implementation-captures/fusion/` (display ×10 incl.
onboarding, host ×6, editor, buzzer ×2), compared with `design/screenshots/06-fusion/` and
`design/reviews/cd-fusion-06.md`; zoom crops in temp
`C:\Users\Julius\AppData\Local\Temp\opencode\creative_director\impl1\`
(score strip, host panel, welcome code/teams, buzzed strip). Token/size citations from
`jparty/scoreboard.py`, `jparty/welcome_widget.py`, `jparty/theme.py`. Captures are
offscreen Qt: pixel/Space Grotesk fonts evidently load (pixel glyphs render correctly),
but exact metrics, emoji/icon glyphs and shadows must be re-verified natively (below).
Capture-data artefacts not counted as defects: room URL port `:0`, host "buzzed (None)"
player name, buzzer-join "Connecting..." state, stage-selector prefix differences between
host captures.

## Top fixes (highest impact, feasible without re-layout)

1. **TV score strip at half size - the user's favourite element.** Mockup: 128px strip,
   30px names, 52px pixel numerals in 112×84 boxes. Implementation: strip ~70px tall,
   names ~24px, pixel `0` glyph ~28px (`impl1-score-strip.png` crop). Root cause is sizing
   tokens, not layout: card `minHeight 84*scale`, name 25px, score base 38px in a 96×72 box
   (`scoreboard.py:152,163,170-173`) - and the parent display layouts then squeeze the strip
   below even that. Fix: raise the scoreboard allocation in the board/question/final display
   layouts to ~128px at 1080p, score base 38→52px, box 96×72→112×84, name 25→30px (all
   scale-relative numbers in the same function). This single change closes most of the
   perceived drift on five screens.
2. **Welcome lobby composition is mostly empty.** Structure/colours are right (marquee,
   ticket, QR card, tab team cards, no "Scan to join"), but: room code renders at 108px
   top-left (`welcome_widget.py:309-312`, mockup 166px) with the lower ~55% of the ticket
   panel empty; the QR pixmap renders ~270px in a tall card (label fixed 320px at `:342`
   but scaled down to fit, mockup 350px); team cards are short (~70px) with the team name
   tiny at top-left and player names **centred** mid-card - two floating labels instead of
   the mockup's left-aligned stack. Fixes: vertically centre the ticket content (stretch
   above/below the label stack), code 108→150px, let the QR label use its full fixed size
   (or enlarge the card's share), and rebuild team cards as one left-aligned column
   (name 28px bold over players 24px) at ~110px height. All layout/QSS inside
   `welcome_widget.py` + roster widget.
3. **Host panel construction didn't change - only colours did.** Mockup: 3px ink borders,
   hard shadows, bold grotesque hierarchy. Implementation (`impl1-host-panel.png` crop):
   1–2px grey/black borders, no shadows, default-weight small text, native spinbox arrows,
   and the team −/+ steppers stretch ~180px wide each (the exact defect flagged in round 1
   for 05). Colour hierarchy survives (Next stage yellow, Correct mint, Wrong outline,
   Close buzzers ink, Remove/Reset coral - keep all of that). Feasible pass: one shared
   fusion QSS for host buttons (3px solid ink border, Space Grotesk 700, keep fills),
   fix −/+ to ~44px fixed width, and give "Buzzers open." its mockup treatment (mint pill
   + OPEN tag, or at minimum a green square + text). Shadows on every button are not
   required - border weight + type will carry the look.
4. **Buzzed team tag missing on TV.** Implementation buzzed state flips the card yellow and
   inverts the score box (good), and the restored `BUZZED IN!` stage sticker fires - but
   the mockup's `BUZZED IN · BOB` tag under the team name is absent, so the score strip
   relies on fill+inversion alone. The highlighted-team state is already tracked in
   `scoreboard.py` (`:132-140,261-268`); add the small ink tag label under the name when
   highlighted (22px mockup size). Related small item: final's `0 / 3 submitted` renders as
   plain grey text under the card - put it in the mockup's bordered pill with the three dots
   (a bordered QLabel; dots optional if fiddly, border is the point).
5. **Editor: Boards tab is unverified, and Save/Cancel missed the mockup.** The supplied
   capture is the Teams tab only, so the 5×5 grid, boost underlines and legend from the
   mockup have no implementation evidence yet. What is visible: Save is a white button with
   a green tick, sitting **left** of Cancel and **outside/below the dialog frame** - mockup
   and brief have Cancel left, Save as the black primary at right inside the frame. Fix the
   QSS/order/placement, then capture the Boards tab for review. (Teams tab itself is
   functional: yellow selected row, hint text, Add/Rename/Remove row.)

## Screen-by-screen vs mockup

**Display welcome.** Matches: marquee header + session tag, ticket panel, dashed rule, QR
card, team tab cards, pixel wordmark/code, no lobby "Scan to join". Gaps: fix #2 above
(code size/position, QR size, team-card label layout) - this is the first screen the user
will judge, and at thumbnail size it currently reads emptier than the mockup.

**Display board.** Matches: pixel values (crisp, legible in capture), 05-palette headers
one-line, no TV boost underlines, score-strip shape. Gaps: strip scale (fix #1); no
selected tile in this idle capture (state, not a defect - mockup's yellow selected tile is
demonstrated on question/host captures instead).

**Display question / buzzed / reveal / final.** Matches: stage colours, hero typography
(real all-caps content fills the cards well), restored stickers (QUESTION!/BUZZED IN!/
ANSWER!/FINAL! - per the user's later direction, correctly present; sticker text is small
(~20px) but legible at full-res, decorative rather than informational). Gaps: top line is
two separate boxes (category + value) instead of the mockup's unified pill with coloured
shadow - minor, reads fine; buzzed score-card tag missing (fix #4); final submitted text
unpilled (fix #4); reveal capture keeps the buzzed highlight on the strip - confirm that is
intended state logic (who buzzed) rather than stale state; score strip scale (fix #1) on all four.

**Host (lobby/board/question/buzzed/reveal/final).** Matches: colour hierarchy, preview
sans values with boost underlines on the correct tiles, compact score strip, answer
highlight, all controls present including Settings/Reset. Gaps: fix #3 (construction,
steppers, status pill). Smaller items: player rows render green small text with a leading
icon glyph (offscreen may substitute the native emoji/icon - verify natively; contrast of
that green on cream is borderline at 15px); "Room: 85QA" is plain text vs mockup's black
chip (trivial QSS); Adjust-points native spin arrows are cramped (acceptable Qt constraint,
or replace with the mockup's − value + buttons if already planned); in `host_final.png` the
preview's top-left tile (Text & Basics 100) appears blank/hidden - verify on native whether
that is intended final-stage behaviour or a missing tile widget. Lobby left panel (session
picker) is a real-app screen with no mockup counterpart: pixel title + yellow Start button
land well; the boards checklist's large white void is the native list widget - acceptable.

**Editor.** See fix #5. Teams tab visible evidence: tabs (Teams active yellow), selected
row yellow, hint text - all fine. Boards grid, legend, and Save/Cancel placement need the
styling pass + a Boards-tab capture.

**Onboarding (start/basics/buzzer-test).** Fusion colours/pixel titles applied
consistently; basics demo board reads well. Gaps are polish: team cards repeat the
centred-players layout (fix #2 covers the shared card code if unified), buzzer-test cards
lack the coloured tabs the welcome cards have, and large vertical voids around centred
content (real-screen constraint; acceptable).

**Phone buzzer (join + buzz).** Closest screen to the mockup: status bar with dot+text,
pixel BUZZ ink-on-coral, TAP TO BUZZ pill, hard shadows, team footer. Check whether the
`Captain` tag renders in captain view (absent in the buzz capture - may be a non-captain
capture state; verify before flagging as missing). Join screen: pixel placeholder in the
room-code field is dotted but phone-legible; the disabled-looking team dropdown is correct
pre-room-code state.

## Candid assessment

Faithful enough in structure and palette that no re-layout is needed, but **not yet
faithful enough to show without the targeted pass above** - the user already spotted drift
once, and the three systemic items (score-strip scale, welcome emptiness/team-card layout,
host-panel construction) are exactly what a side-by-side with the sheet will reveal.
None requires new layout work: scoreboard/welcome sizing tokens, one host QSS pass, one
missing buzzed tag + submitted pill, editor Save/Cancel + a Boards capture. That is a
day-scale cleanup, after which this should match the mockup convincingly.

## Must verify on real Windows backend / phone (offscreen limits)

- Native capture vs widget grab: shadows, QSS borders, and font metrics (Space Grotesk
  fallback in offscreen inflates/deflates wraps - host panel text and long team/category
  names must be re-checked natively, plus minimum host-window width).
- Icon glyphs that offscreen substitutes: player-row icons, ★/✓/✕/⬢-style symbols in host
  buttons, the `!` in buzzer-join title, dropdown arrows.
- Real TV at 3 m in a lit room: pixel board values and the (post-fix) 52px pixel scores;
  sticker text legibility; submitted-pill text.
- Real phone: buzzer pressed state and Captain tag in captain view, join flow states,
  touch targets after any strip-height changes.
- Motion: board tile enter, question→buzzed→reveal transitions and the buzzed card lift -
  settled captures cannot show ghosting/corner artefacts; capture mid-transition frames.
- The `host_final` preview tile hole noted above.

---

## Addendum - re-check after fix pass

**Verdict: Ready to show the user for testing.** All five items from the review above are
resolved in the new captures, and no new mockup-mismatch was introduced on the TV screens.
Two remaining visible gaps (host footer below the fold in question states; editor
Save/Cancel sitting outside the dialog frame) are small, feasible fixes that should land
before a polished demo, but neither blocks user testing. Details below; evidence is the
updated capture set in `design/implementation-captures/fusion/` (incl. new `editor.png`
Boards tab and `editor_teams.png`) plus crops in temp `…\creative_director\impl1\impl2-*`.

### Previous top fixes - verified resolved

1. **Score strip ✅.** TV strip is now ~110–128px: 30px names, boxed pixel numerals at 52px
   (glyph visibly larger, `display_board/question/buzzed` full-res). Host compact strip is
   a bold sans numeral in a box - correct per the dense-host rule (`host_question.png`).
   Negative-score red styling could not be verified (all scores 0 in captures).
2. **Welcome ✅.** Room code renders at 150px and the ticket block is vertically centred;
   QR is ~340px inside a white framed figure in a 470px panel; roster cards are 104px with
   coloured tabs and left-aligned name (27px) over players (22px) - the centred-players
   layout defect is gone. Remaining empty space in ticket/QR panels is now framed negative
   space comparable to the mockup. No "Scan to join" (also verified in source last round).
3. **Host panel construction ✅ (with one overflow regression, below).** Ink borders on
   buttons/cards, black-bordered `hostTeamCard`s, boxed team scores, dark-ink player rows,
   mint `Buzzers open.` pill, fixed ~44px −/+ steppers replacing the wide fields, and
   correct disabled styling (Correct/Wrong pale-but-bordered before a buzz; Reset pale in
   lobby, coral in game). Colour hierarchy unchanged and correct.
4. **Buzzed tag + final pill ✅.** TV buzzed card now carries the black `BUZZED IN · BOB`
   tag under the name (legible at full-res) on top of fill + inverted score box; reveal
   correctly clears the highlight (Beta card back to cream in `display_reveal.png` - the
   `answer_revealed_changed` refresh works). Final's `0 / 3 submitted` is now a bordered
   pill (dots omitted; acceptable simplification). Stage header is now the mockup's single
   pill with coloured hard shadow and yellow value chip; stickers are rotated with hard
   shadows as directed.
5. **Editor ✅ mostly.** Opens on Boards tab (yellow active), coloured category headers,
   boosted cells underlined with legend "Underlined value = boosted question" directly
   under Add board/Remove, dialog 1400×880 (capture size confirms), Cancel left / black
   Save right in that order. `editor_teams.png` also captured; Teams/Boards/Final tabs all
   present. Two cosmetics: boosted cells underline the whole cell text (value + snippet),
   not only the value as the legend wording implies - visually clearer, arguably fine; and
   the board list remains top-aligned rows over a large empty list-widget area (native
   constraint, acceptable). The footer placement issue is listed as gap #2 below.

### Remaining gaps (prioritized)

1. **Should-fix before a polished demo - host footer falls below the fold.** The taller
   bordered team cards push `Settings…` / `Reset to lobby…` off the bottom of the 1080p
   host window in question/buzzed/reveal/final states (`impl2-host-footer.png` crop ends at
   the Add-team row; in `host_final.png` the Reset button is half-clipped by the window
   edge). Lobby/board states still fit. If the panel scrolls, the controls remain reachable
   but invisible - the mockup packs everything into 1080. Smallest fix: pin the
   Settings/Reset row outside/below the scroll area (sticky footer), or reclaim ~70px by
   trimming team-card padding/player-row margins. Do this first; it is the only regression
   introduced by the fix pass.
2. **Should-fix - editor Save/Cancel sit outside the dialog frame.** In both editor
   captures the Cancel/Save row renders below the dialog's bottom border, bottom-left, on
   the page background. Order and Save styling are now correct; placement reads as a layout
   bug. Fix: move the button row into the dialog layout (inside the frame, bottom-right).
3. **Verify - blank tile in host final preview.** `host_final.png` still shows an empty
   cell where Text & Basics 100 belongs (all other states show it). Confirm whether the
   final-stage preview intentionally blanks that tile; if not, render an empty bordered
   cell so the grid has no hole. Everything else in the preview (sans values, boost
   underlines, compact strip) matches the mockup.

### Sign-off statement

Previous blockers: **resolved** (score strip, welcome composition, host construction,
buzzed tag + final pill, editor Boards evidence). Remaining items are the host-footer
overflow (gap 1), editor footer placement (gap 2), and the final-preview tile check
(gap 3) - all small and feasible, none a reason to withhold the build from user testing.
**Ready to show the user for testing**, with gap 1 fixed first if the demo will sit in the
question-open host state at 1080p. Native-backend verification (fonts/shadows at real DPI,
motion frames, real phone captain view, real-QR scan) remains as noted in the review above;
nothing in this re-check changes that list.
