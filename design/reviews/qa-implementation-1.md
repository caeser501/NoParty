# QA Audit - Fusion Theme Implementation (`ui-redesign`)

**Scope:** READ-ONLY audit of the fusion-theme implementation of proposal 06
(`design/proposals/06-fusion/mockup.html`, `design/BRIEF-fusion-06.md`,
`design/reviews/cd-fusion-06.md`) as the default theme, with `classic` kept
selectable via `config.json`. Files audited: `jparty/theme.py`, `main.py`,
`board_widget.py`, `scoreboard.py`, `question_widget.py`, `final_display.py`,
`welcome_widget.py`, `onboarding.py`, `moderator.py`, `media.py`,
`transitions.py`, `icons.py`, `utils.py`, `controller.py`,
`jparty/buzzer/templates/index.html`, `jparty/buzzer/static/fusion.css`,
bundled fonts, `NoParty.spec`, `README.md`, `AGENTS.md`, `tests/test_theme.py`.

**Method:** code/diff read against `main`; full test suite; targeted
offscreen-Qt probes and a live buzzer-server probe on port **8097** (8080
never touched) with all scratch scripts/screenshots/builds confined to
`C:\Users\Julius\AppData\Local\Temp\opencode\`. No app code, tests, or configs
were edited. Note: the working tree received concurrent edits to
`scoreboard.py` / `welcome_widget.py` / `moderator.py` / `onboarding.py`
during the audit; every finding below was re-verified against the tree as it
stood at the end (final suite run after those edits).

## Verdict

**No blockers. Ship-blocking: none.** The implementation is functionally
sound in both themes: config selection, theme switching at the token/QSS/icon
level, buzzer rendering, stickers, animations, and frozen-bundle data layout
all verified. Three should-fix items (one real classic-layout regression, one
real fusion colour-cue regression, one test-coverage gap) and several
minor items below. Overall the fusion default and the classic fallback both
work; nothing found breaks gameplay, joining, or session handling.

---

## Verified - evidence

### Test suite
- `.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short` → **294 passed**
  (run twice, 12.2s and 11.9s, after final edits). Matches the expected count.

### Config parsing (`jparty/main.py:127-194`, `theme.py:120-125`)
Probed with temp config files (logging captured):
- Missing file / `{}` → no `theme` key → `apply_theme(None)` defaults to fusion
  at runtime (`main.py:242,306`, `theme.py:1006-1008`). ✔
- `"classic"` / `"Classic"` / `"  Fusion  "` → canonicalised correctly. ✔
- Int `3`, bool, list, dict, `""` → warning logged
  (`config: 'theme' must be a string; using default`), key absent → fusion. ✔
- Unknown string (`"vaporwave"`) → warning
  (`must be one of fusion, classic; using default`), absent → fusion. ✔
- `null` → silently absent → fusion (no warning; acceptable).
- Hyphenated keys work for the underscore keys via `get()` aliasing
  (`main.py:141-145`): `{"single-screen": true}` → `single_screen=True`. ✔
  Theme *values* accept the documented aliases (benign extra, see N3).
- Repo `config.json` now carries `"theme": "fusion"`.

### Classic preservation (vs `git show main:jparty/theme.py`)
- Executed the `main` theme module in isolation and compared:
  **`theme.stylesheet("classic")` is byte-identical to `main`'s `STYLESHEET`**,
  and all 24 classic tokens (`BG`…`TEAM_CARD_BORDER`, `theme.py:39-63`) match
  `main` exactly. `display_font` in classic still yields Bahnschrift. ✔
- `jparty/buzzer/static/style.css` is byte-identical to `main` (8,915 bytes). ✔
- Classic paint/animation branches verified intact in probes (gradient page
  background, rounded cards, 360ms flip, 340ms overlay, 300ms transition,
  classic board delays - see Animations).

### Theme switching (`theme.py:1006-1014`) and icons (`icons.py:230-239`)
- `apply_theme(app, "fusion")` → tokens (`INK=#101014`, `PAPER=#FFF4D6`,
  `CAT_COLORS` 5 colours), fusion QSS installed (`app.styleSheet()` matches),
  `app.property("noparty_theme")=="fusion"`,
  `display_font`→Space Grotesk, `pixel_font`→Press Start 2P. ✔
- → `"classic"` restores classic tokens/QSS (`ACCENT=#f7c77e`, `BG=#200a50`),
  Bahnschrift display/pixel fonts; → `"fusion"` again restores fusion cleanly.
  `apply_theme(None)` defaults to fusion. ✔
- `load_fonts()` registers both families
  (`QFontDatabase.families()` contains "Space Grotesk" and "Press Start 2P"). ✔
- Icon cache is theme-aware: key `(name, tint, theme)` - the same `play` icon
  under classic and fusion are distinct cached objects with differing pixmaps;
  switching back returns the original classic icon object. ✔
- Startup ordering is correct: `main.py:306` applies the theme (and loads
  fonts) *before* any widget is constructed (`main.py:327-348`) and before
  `app.setFont(QFont(theme.FONT_BODY, 11))` at `main.py:307`.

### Buzzer web app (`controller.py:997-998`, `templates/index.html:2,6,9,12`)
Live `BuzzerController` on port 8097, HTTP-fetched both themes:
- Fusion: `data-theme="fusion"`, `<body class="theme-fusion">`,
  `theme-color=#FFF4D6`, stylesheet `/static/fusion.css…`. ✔
- After runtime `set_theme("classic")`: `data-theme="classic"`,
  `theme-fusion`→`theme-classic`, `style.css`, `theme-color=#0f1115`. ✔
  (Controller reads `theme.current_name()` per request, so the phone page
  follows the host theme without a server restart.)
- Assets: `fusion.css`, `style.css`, `buzzer.js`, and all three
  `fonts/*.ttf` return **200** with correct byte sizes. The only `url()`s in
  `fusion.css` are the three bundled fonts (lines 7, 14, 21) - **no broken
  asset references**. A deliberately missing font correctly 404s. ✔
- Selector coverage: every class in classic `style.css` exists in
  `fusion.css` (none missing); every class the template/JS toggles
  (`hidden`, `pressed`, toast variants) is styled in fusion; every `$("id")`
  in `buzzer.js` exists in the template. No template errors in either theme. ✔

### Stickers (`question_widget.py:164-205,824-837`, `final_display.py:124-125`)
With a real `Game` on the sample session, widgets shown (offscreen):
- Fusion question card: after select → `QUESTION!` (visible), after buzz →
  `BUZZED IN!`, after `reveal_answer()` → `ANSWER!`. ✔ (Screenshot confirms
  the ANSWER! sticker rendered on the yellow card.)
- Fusion final display: submit card `FINAL!`, review card `ANSWER!`. ✔
- Classic (fresh construction): `FlipCard.sticker is None` in both widgets;
  no sticker text at any state; submit/review front/back colour overrides
  are `None`. ✔

### Animations
- Board reveal (`board_widget.py:519-550`): `_tile_reveal_delay` is symmetric
  (`(0,1)==(1,0)`, `(0,2)==(2,0)`) and diagonal-monotonic in both themes -
  fusion `120+(col+row)*36`, classic `170+(col+row)*46`. Loaded-board probe
  produced **30 reveal groups** with exact expected durations: fusion headers
  190–318ms, tiles 370…658ms; classic headers 220–348ms, tiles 470…838ms.
  Top-left→bottom-right ordering preserved. ✔
- Transitions (`transitions.py:44-55`): fusion default 230ms/0.06 slide,
  classic is exactly the original `TransitionSpec()` (300ms/0.055). ✔
- Flip (`question_widget.py` `FlipCard`): fusion 300ms OutCubic, classic
  360ms InOutCubic. Scale overlay (`ScaleOverlay`): fusion 270ms, classic
  340ms. Both `AnimatedStackedWidget` call sites use the theme default. ✔

### Frozen build & dev resources (`NoParty.spec:16-20`, `environ.py:11-27`)
- Spec datas now include `("jparty/data/fonts/*", "data/fonts")` alongside
  the existing `("jparty/data/*", "data")` and `("jparty/buzzer", "buzzer")`.
- Dev: `resource_path("fonts/<file>")` resolves to existing files for all
  three fonts (114,428 / 116,056 / 118,204 bytes). ✔
- Isolated PyInstaller 6.14.2 probe build in temp using the *same* datas
  patterns bundled `data/fonts/PressStart2P-Regular.ttf`,
  `buzzer/static/fusion.css` and `buzzer/static/fonts/*.ttf` at exactly the
  `_MEIPASS` paths `resource_path` / `get_static_path` compute. The pattern
  works; overlapping globs caused no failure. ✔

### Copy rules
- No `"Scan to join"` anywhere in `jparty/` (source grep; the phone page's
  pre-existing "scan the QR code…" hint is unchanged buzzer copy, not lobby
  copy). Fusion lobby probe labels: `NoParty`, session name, `ROOM CODE`,
  code, URL - no scan-to-join text. ✔
- "Final Question" used in UI (`final_display.py:158` tag, template h2,
  moderator/game strings); remaining "Final Jeopardy" hits are docstrings /
  the internal `final_jeopardy` JSON key, per naming rules. ✔
- Point values are plain numbers: question `value_label == "100"`, board
  tiles and scoreboard use `str(value)`; **no currency `$` in any Python UI
  string or template** (only the `$()` getElementById helper in untouched
  `buzzer.js`). ✔

### Fusion construction smoke (no suite coverage - see S3)
Constructed and showed, in fusion and classic, with a real `Game`:
`WelcomeScreen`, `QuestionWidget`, `FinalDisplay`, `BoardWidget`,
`ScoreBoard` (fusion cards `_FusionScoreCard`, compact host strip
`host.scoreboard.property("compact")==True` in fusion / falsy in classic),
`TeamRosterWidget`, `TemplateBoardGraphic`, `OnboardingProgress`,
`ModeratorPanel` (`objectName=="moderatorPanel"` in fusion only),
`HostWindow`, `DisplayWindow`. All constructed and refreshed without
exceptions in both themes. ✔

---

## Defects

### Blockers
**None.**

### Should-fix

**S1 - Classic lobby lost its trailing stretch (classic-only layout regression).**
`jparty/welcome_widget.py:133-137`: the classic branch adds spacing + roster
but not the final `root.addStretch(1)` that `main` had after the roster
(top *and* bottom stretch centred the lobby block). Probe: classic root
layout has exactly one stretch spacer (item 0); at 1600×900 the title sits
at y≈400 and the URL at the very bottom edge, vs the centred composition in
the repo's original `screenshots/lobby.png`. With devices joined (roster
height > 0) the block is pushed further down against the bottom margin.
Fusion is unaffected (its layout is intentional). *Minimal fix:* add
`root.addStretch(1)` after `root.addWidget(self.roster, 0)` in the
`if not theme.is_fusion():` branch.

**S2 - Fusion negative scores lose their red colour.**
`jparty/scoreboard.py:133-143` `_fusion_score_style()` builds the score
label's *inline* stylesheet from only `highlighted/compact/size`; inline
styles override the app QSS rule `QLabel#teamScore[negative="true"]`
(`theme.py:681`, colour `BAD`) that `refresh()` still maintains via the
`negative` property (`scoreboard.py:281-283`) and that works in classic.
Probe with score −400 in fusion: inline stylesheet is
`background:#101014; color:#FFFFFF` (highlighted) / `color:#101014`
(non-highlighted) - never `BAD` - while classic shows red via QSS.
The minus sign still conveys negativity, so impact is a lost colour cue,
not lost information. *Minimal fix:* thread `negative` into
`_fusion_score_style()` (fg = `theme.BAD` when negative and not highlighted)
and pass `bool(label.property("negative"))` at the three call sites
(lines 202, 296, 371), re-applying the style when `negative` toggles.

**S3 - No automated fusion widget coverage (test gap).**
`tests/` references fusion only in `tests/test_theme.py` (tokens, QSS
strings, config parsing). Because the import-time theme is classic
(`theme.py:117,1027`) and no test calls `apply_theme("fusion")` before
constructing widgets, the 294-test suite effectively exercises classic
construction paths; every fusion-only branch (welcome/final/question
stickers, fusion score cards, board fusion paint, onboarding template,
moderator fusion styles, buzzer `fusion.css` selection) is unguarded.
My probes constructed all of them successfully, but a regression there
would pass CI today. *Minimal fix:* add a fusion smoke test mirroring the
`test_display` fixture pattern - `theme.set_theme("fusion")` fixture,
construct the main widgets, assert sticker texts/state transitions and
`stylesheet("classic") == <main QSS>`-style token guards, restore theme in
`finally` (as `test_theme.py:56-57` already does).

### Nice-to-have

**N1 - Classic roster font weights changed unconditionally.**
`jparty/onboarding.py:136-137` now sets `rosterUser`/`rosterEmpty` to
weight 700 in *both* themes; `main` used 800/600. Minor classic deviation
from "classic remains original"; make the weights theme-conditional if
strict classic fidelity is required.

**N2 - `FONT_PIXEL` leaks into classic.**
`theme.py:137` sets `FONT_PIXEL = "Press Start 2P"` unconditionally, while
`pixel_font()` in classic correctly falls back to Bahnschrift. `FONT_PIXEL`
is referenced nowhere else today (grep), so this is latent only; set it
per-theme (`"Press Start 2P"` / `"Bahnschrift"`) for consistency.

**N3 - Undocumented config aliases.**
`theme.py:25-35` silently accepts `arcade`, `default`, `original`,
`neobrutalism`, `neo-brutal-arcade`, etc., while README documents only
`fusion`/`classic` and the warning text (`main.py:188-191`) lists only
those two. Harmless (aliases map onto documented themes; invalid values
still warn and fall back). Either document the aliases or drop them.

**N4 - Runtime theme switching is necessarily partial (by design - confirm).**
`apply_theme` switches tokens/QSS/palette/fonts cleanly (verified), but
widgets capture theme structure at construction: `FlipCard` creates its
sticker only if fusion at construction (`question_widget.py`), `WelcomeScreen`
picks a builder once, `CategoryCard` captures its palette, animation
durations are bound at construction. An in-process fusion→classic switch
therefore leaves a hybrid UI (e.g. a visible `QUESTION!` sticker that
`_sync_sticker`'s early return never hides). This is **not user-reachable**
today - selection is startup-only (`main.py:306` before construction; no
runtime switch UI) - recorded so nobody later assumes `apply_theme` alone
is a live switch. No fix needed unless live switching is ever planned
(which would require rebuilding widgets, not just re-QSS).

**N5 - Observation, confirm intent: stickers vs proposal.**
`cd-fusion-06.md:24` approved "no corner stickers", yet the implementation
adds `QUESTION!/BUZZED IN!/ANSWER!/FINAL!` stickers. The audit brief treats
stickers as required behaviour, so this is not counted as a defect - but
the deviation from the signed-off annotation should be a conscious product
decision on record.

---

## Residual risks - need real Windows / runtime verification

1. **Native Qt rendering.** All probes ran on the offscreen platform, which
   substitutes fonts (classic screenshots render in a pixel face offscreen -
   an artifact; fresh-process classic correctly reports Segoe UI/Bahnschrift
   families). Real Windows backend checks still needed for: actual
   Space Grotesk / Press Start 2P metrics at TV sizes, hard-shadow painting,
   rounded-corner seams, long category/team names, multi-line questions,
   minimum host-window size, and second-monitor fullscreen layout.
2. **Real phone/browser.** `fusion.css` was verified over HTTP, but a real
   phone must confirm: the three `.ttf` files served as
   `application/octet-stream` actually load via `@font-face` in mobile
   Safari/Chrome, tap-target feel and press transforms, and the unchanged
   WebSocket join/buzz/wager/fj flows under the fusion stylesheet.
3. **Frozen build not rebuilt here.** The existing `dist/NoParty/_internal`
   bundle predates fusion (no `fusion.css`, no fonts - confirmed). The spec
   pattern is proven by the isolated probe build, but `NoParty.exe` itself
   was not rebuilt in this read-only audit. After `build_windows.bat`:
   verify `_internal/data/fonts/*.ttf`, `_internal/buzzer/static/fusion.css`
   and `.../static/fonts/*.ttf` exist, launch the frozen app with both
   `"theme": "fusion"` and `"classic"` in the `config.json` next to the exe,
   and confirm fonts render (no fallback) in both.
4. **Audio/media.** Fusion touches only the visualizer colours and disables
   the blurred drop shadow (`utils.add_shadow`); no audio logic changed.
   Sound cues, media questions, Spotify/system-audio tap still need a real
   device pass (suite is headless/mocked).
5. **Real QR scan.** Fusion QR pixmaps generate correctly (join URL content
   unchanged), but an actual phone scan at the fusion QR size (~320×scale)
   was not performed.
6. **Motion frames.** Durations/delays are verified programmatically; peak/
   transition-frame ghosting at card corners (the CD review's deferred
   motion check) needs native captures - creative-director territory.

## Hypotheses checked and cleared

- Import-time classic default (`theme.py:117`) leaking into the real app -
  cleared: `main()` applies the configured theme before constructing any
  widget or starting the buzzer server.
- Fusion code assuming non-empty `CAT_COLORS`/`TEAM_COLORS` (emptied in
  classic) - cleared: all uses are inside `is_fusion()` branches or guarded.
- `fusion.css` referencing missing assets/classes - cleared (see Buzzer).
- Roster invisible in lobby screenshots - pre-existing behaviour
  (`TeamRosterWidget` height is 0 with no connected devices), identical in
  classic; not a fusion defect.
- Classic offscreen screenshots showing pixel type - offscreen font
  substitution artifact, not a classic regression (families resolve to
  Segoe UI/Bahnschrift in a fresh classic process).

---

## Addendum - fixes verified (QA re-check)

Re-check method: full suite + targeted offscreen probes (temp only, no code
edits, no git state, port 8080 untouched). **300 passed** (294 + 6 new
fusion tests, 17.4s).

- **S1 fixed.** `welcome_widget.py:138` restores `root.addStretch(1)` after
  the classic roster. Probe: classic layout now has stretch spacers at both
  ends (items 0 and 11); at 1600×900 the title sits at y≈209 (was ≈400),
  i.e. centred again.
- **S2 fixed.** `_fusion_score_style(..., negative=False)` (`scoreboard.py:134-139`)
  uses `theme.BAD` for non-highlighted negatives; negative is threaded
  through refresh (`:284-305`, re-applied on toggle), the highlight path
  (`:316-320`), and `_fit_all_fusion` (`:393-400`, reads the label property).
  Probe: fusion −400 / −250 → `color:#B42332` at 52px Press Start 2P (TV) /
  34px Space Grotesk (compact), toggles correctly both ways; highlighted
  negatives stay white-on-ink (by design). Scoreboard also now listens to
  `answer_revealed_changed` (`scoreboard.py:98`), and the buzzed tag
  (`BUZZED IN · <name>`, TV only) shows/hides correctly in probes.
- **S3 fixed.** `tests/test_fusion_theme.py` adds the 6 claimed tests (board
  pixel-TV/sans-host fonts + accent colours, scoreboard pixel/negative/compact,
  question sticker flow QUESTION!→BUZZED IN!→ANSWER!, final stickers +
  submitted pill, welcome fusion layout with no "Scan to join", buzzer
  template stylesheet selection). All pass in the suite; the fixture restores
  the prior theme in `finally`.
- **N1/N2 fixed.** Classic roster weights restored to 800/600
  (`onboarding.py:140-145`; fusion keeps 700/700). `FONT_PIXEL` is now
  per-theme: `"Press Start 2P"` fusion / `"Bahnschrift"` classic
  (`theme.py:137`), matching `pixel_font()`.
- **StagePill / stickers.** Question widget has exactly one `StagePill`
  containing category + value + boost badge (`question_widget.py:513-521`);
  final submit and review pages each have one (`final_display.py:170-180`).
  Stickers are now rotated −4° (`question_widget.py:216-218`) with enlarged
  bounds - offscreen grab confirms no clipping.
- **Editor (fusion).** Boards is the default tab (index 1, `editor.py:523-524`;
  classic still defaults to Teams), category headers use `CAT_COLORS`
  (`:758-764`), boosted cells are underlined in fusion (`:784-787`, probed
  with a forced-boost cell: underline True only on boosted cells) vs `★`
  prefix in classic (`:778-779`), legend present in fusion only (`:641-649`),
  Save/Cancel restyled (ink Save, 42px min height, `:76-97`).
- **Host panel (fusion).** All inline disabled selectors corrected to
  `QPushButton:disabled` (no bare `QPushButton disabled` remains anywhere in
  `jparty/`); team steppers fixed at 44px wide (probe: 6 buttons at 44px for
  3 teams, `moderator.py:1333-1343`); team scores boxed
  (`moderator.py:1291-1295`); clue status pill via `_style_clue_status`
  (`moderator.py:1036-1049`). Classic branches unchanged.

**Remaining / latent (none blocking, no regressions found):**
- Buzz-tag hypothesis cleared as unreachable: the tag logic
  (`scoreboard.py:326-331`) doesn't check phase, but `start_final()`
  tears down `buzz_device_name` (`game.py:1414` via `_teardown_question`),
  so a stale name cannot appear during Final review in the real flow.
  Optional hardening: gate the tag on `Phase.PLAYING`.
- Nit: in `ScoreBoard.refresh` the highlight branch reads the loop-local
  `negative` variable (`scoreboard.py:318`); if a team ever had a card
  without a score label it would leak the previous team's value (or
  `NameError` on the first team). Unreachable today - cards and labels are
  always created together.
- Visual nit (offscreen grab, scale 1.0): team names sit ~1px from the
  coloured tab edge (`left_pad` 30px vs tab+border ≈31px), so the first
  glyph touches the tab divider. CD polish territory.
- Unchanged residual risks from the main report still apply (native Windows
  rendering, real phone, frozen rebuild/smoke, audio, real QR scan).
