# NoParty UI Redesign - Shared Mockup Brief

This file is the source of truth for the 5 proposal mockups on branch
`ui-redesign`. Every proposal is a **visual redesign only**: keep the existing
screens, copy, data, controls and flows. Do not invent features, remove
controls, change wording (except tiny helper labels that improve clarity) or
change game behaviour.

The real app: PyQt6 desktop app (host laptop + full-screen TV player display)
plus a mobile Tornado buzzer web app. Fonts load from Google Fonts in the
mockups (internet is available when rendering); no other network assets.

## Deliverable per proposal

- Path: `design/proposals/<slug>/mockup.html` (single self-contained file).
- CSS inline in `<style>` or a local stylesheet in the same folder.
- Inline SVG / CSS art only - **no external images**, no JS libraries.
- Google Fonts via `<link>` (with sensible fallbacks).
- All screens live in the DOM as `.screen` elements with `data-screen="…"`.
- Required `?screen=` values: `welcome`, `board`, `question`, `buzzed`, `reveal`,
  `final`, `host`, `editor`, `buzzer`. Default (no query) shows `welcome`.
  (`buzzed` and `reveal` were added in round 2 after creative-director review.)

### Screen-switching contract (must work exactly)

```html
<html lang="en">
  ...
  <section class="screen" data-screen="welcome">…</section>
  <section class="screen" data-screen="board">…</section>
  <section class="screen" data-screen="question">…</section>
  <section class="screen" data-screen="buzzed">…</section>
  <section class="screen" data-screen="reveal">…</section>
  <section class="screen" data-screen="final">…</section>
  <section class="screen" data-screen="host">…</section>
  <section class="screen" data-screen="editor">…</section>
  <section class="screen" data-screen="buzzer">…</section>
  <script>
    (function () {
      const want = new URLSearchParams(location.search).get('screen') || 'welcome';
      document.querySelectorAll('.screen').forEach(function (el) {
        const on = el.getAttribute('data-screen') === want;
        el.classList.toggle('is-active', on);
        el.hidden = !on;
      });
      document.body.dataset.view = want;
      document.documentElement.dataset.view = want;
    })();
  </script>
</html>
```

CSS contract:
- `html, body { margin:0; padding:0; overflow:hidden; }`
- `.screen { display:none; } .screen.is-active { display:block; }`
- Desktop screens (`welcome`, `board`, `question`, `buzzed`, `reveal`, `final`,
  `host`, `editor`) are designed for exactly **1920×1080 CSS px** (`width:1920px;
  height:1080px; overflow:hidden`).
- The `buzzer` screen is designed for exactly **390×844 CSS px** (`width:390px;
  height:844px; overflow:hidden`).
- Nothing may overflow or scroll at those sizes.
- JS must be harmless if it runs after load; no timers needed for layout.
- Animations are decorative only: the screenshot must look complete with
  animations at rest. Include `@media (prefers-reduced-motion: reduce)` rules.
- Do not add a proposal title/chrome/labels inside the screens themselves -
  screenshots should look like real product screens. (The gallery wraps them.)

## Shared sample data (use verbatim)

- Game/session: **Sample Game Night**
- Room code: **PARTY**
- Join URL: `https://noparty.example.com/?room=PARTY`
- Local fallback: `Local fallback: http://192.168.1.20:8080/?room=PARTY`
- Teams (name → players → score):
  1. **Quizzy Quokkas** - Alice, Ava - 0
  2. **The Snack Pack** - Bob - 0
  3. **Neon Narwhals** - Cara - 0
- Categories (left → right):
  1. **Snack Attack**
  2. **Animal Antics**
  3. **Cartoon Chaos**
  4. **Everyday Objects**
  5. **Silly Science**
- Board values per category (top → bottom): **100, 200, 300, 400, 500**
  (plain numbers, never `$`, no unit suffixes).
- Example question: category **Animal Antics**, value **100**,
  question **How many hearts does an octopus have?**,
  answer **Three - two for the gills, one for the body.**
- Final Question: category **Party Legend**,
  question **According to party legend, what do you call a session that loads without a single error?**,
  answer **A sample-perfect one!**, status **0 / 3 submitted**,
  max wager examples in phone/editor copy: 1000 (or 750).

### Naming rules (project-wide)
- Use **question** (never "clue") and **Final Question** in UI copy. Internal
  JSON key `final_jeopardy` is not user-visible.
- No in-game session headers on the player display/board except the required
  active category/value line on the question stage.
- Do not show prices or currency symbols on point values.

---

## Screen specs

### 1. `welcome` - Player display lobby (1920×1080)
Passive lobby shown on the TV while players join.
Must contain:
- **NoParty** wordmark/brand treatment.
- Session name **Sample Game Night**.
- Label **ROOM CODE** and the code **PARTY** (prominent).
- A QR-code block (~300×300 px; draw an inline SVG/CSS QR-like pattern that
  reads as a QR code: three corner finder squares + dense pixel modules, dark
  modules on light background; it does not need to scan).
- Join URL `https://noparty.example.com/?room=PARTY` and
  `Local fallback: http://192.168.1.20:8080/?room=PARTY`.
- Three horizontal team roster cards along the lower area: team name + player
  names (Quizzy Quokkas: Alice · Ava; The Snack Pack: Bob; Neon Narwhals: Cara).
- Do NOT add any "Scan to join" text or label anywhere: the real lobby has
  none (`tests/test_onboarding.py` asserts its absence). The QR, room code,
  join URL and local fallback are the join affordances; don't add a join cue
  sentence either.
Mood: inviting party-night title card / lobby; makes the QR + code the hero.

### 2. `board` - Player display game board (1920×1080)
The main TV board.
Must contain:
- 5 category headers across the top.
- 5×5 grid of value tiles (100–500). Values are huge and readable from the couch.
- Bottom score strip with 3 team cards: name + score **0**.
- Show one tile in a hover/selected state (e.g. **Animal Antics · 100**) to
  demonstrate the interactive affordance, while keeping all other tiles clearly
  interactive and readable.
- No extra session header/chrome beyond what the board needs.

### 3. `question` - Player display question stage (1920×1080)
Question is open; answer is still hidden from players.
Must contain:
- Top active line: **ANIMAL ANTICS · 100** (category + value; the only allowed
  header on the player display).
- Giant question card / stage with **How many hearts does an octopus have?** in
  large display type. Answer NOT shown.
- Bottom score strip with the 3 team cards (name + 0).
Mood: dramatic reveal, maximum legibility; the question is the hero.

### 3b. `buzzed` - Player display, a team has buzzed in (1920×1080)
Same question stage as `question`, with **The Snack Pack** (player Bob) buzzed
in as the answering team (mirrors the real app's `scoreboard` highlight for
`game.buzz_team_id`).
Must contain:
- Top active line: **ANIMAL ANTICS · 100**.
- Giant question card with **How many hearts does an octopus have?** - still
  the question, answer hidden.
- Bottom score strip where **The Snack Pack** card is clearly in the
  highlighted/buzzed state. Use a text/shape cue in addition to colour (e.g.
  a "BUZZED IN" pill or tag), so the state is not colour-only. The other two
  teams are quiet.

### 3c. `reveal` - Player display, answer revealed (1920×1080)
The answer-reveal stage (mirrors the real app's `question-answer` state where
the answer replaces the question on the big card).
Must contain:
- Top active line: **ANIMAL ANTICS · 100**.
- Giant card showing the answer **Three - two for the gills, one for the body.**
  (visually distinct from the question state; no verdict/team result is needed
  on this screen beyond the score strip).
- Bottom score strip with the 3 team cards (names + 0), no buzzed highlight.

### 4. `final` - Player display Final Question stage (1920×1080)
Must contain:
- Top active line: **PARTY LEGEND · FINAL QUESTION**.
- Giant card with **According to party legend, what do you call a session that loads without a single error?**
- Submission status **0 / 3 submitted** (visible near the card/stage).
- Bottom score strip with the 3 team cards (name + 0).
- Answer hidden. No timer or invented controls.

### 5. `host` - Host laptop view (1920×1080)
Dense operator view: game board on the left (~60–62%), host control panel on
the right (~38–40%) with its own header/scrolling content (it is acceptable to
show the full panel packed into the height; nothing may overflow 1080px).
Must include:
- Left: live board preview (same 5 categories + 5×5 values, active tile
  **Animal Antics / 100** highlighted) and the team score strip below (names + 0).
- Right panel, in this order:
  - Stage nav row: **← Previous**, stage selector showing **Board 1 of 3 · Warm-Up Round** (or **1. Board - Warm-Up Round**), **Next stage →**.
  - Header **Host - Sample Game Night** with **Room: PARTY**.
  - Banner: **Board 1/3: Warm-Up Round - pick a question.**
  - Utility row: **Show join QR**, **Start tunnel**, **Test buzzers**.
  - **Current question** panel (question-open state):
    - eyebrow **Animal Antics · 100 · text**
    - question text **How many hearts does an octopus have?**
    - answer **Three - two for the gills, one for the body.** (visually distinct, e.g. accent highlight)
    - status **Buzzers open.**
    - actions: **← Close question**, **Show answer**, **✓ Correct**, **✕ Wrong**
  - Buzz controls row: **Close buzzers**, **Pause**, **Replay**
  - Media row: **Stop**, **Spotify**
  - **Adjust points: 100** (label + value/stepper)
  - Team management for all 3 teams: team name + score **0**; buttons **−**, **+**, **Rename**, **Remove**; player rows with **★ Make captain**, **Kick**.
  - Add-team row: text input placeholder **New team name** + **Add team**.
  - Footer actions: **Settings…**, **Reset to lobby…**.
- Every control needs a clear hierarchy: primary action (Correct / Close buzzers /
  Next stage) must dominate; danger actions (Remove, Reset to lobby…) must be
  distinct; status (Buzzers open) must be obvious without relying on color only.

### 6. `editor` - Session Editor dialog (1920×1080)
Host-side modal dialog for editing a session folder. Show it centered over a
dimmed/blurred version of the app backdrop (can be a simple stylized backdrop).
Dialog ~1560×940, window title **Edit session - Sample Game Night**.
Must include:
- Session name row: label **Session name** + input **Sample Game Night**.
- Tabs: **Teams**, **Boards**, **Final Question** - with **Boards** active.
- Boards tab two-column layout:
  - Left (list): boards **Warm-Up Round (×1)**, **Main Event (×2)**, **Last Call (×3)** (Warm-Up Round selected); buttons **Add board**, **Remove**.
  - Right: **Board name** input **Warm-Up Round**, **Multiplier** input **1.00**,
    hint **Click a category name to rename it, or a question to edit it.**,
    and an editable 5×5 grid: 5 category header buttons (Snack Attack, Animal
    Antics, Cartoon Chaos, Everyday Objects, Silly Science) above 25 question
    cells. Each cell shows its value and a short question snippet (e.g.
    `How many hearts does…`, `New question`, etc.) and some show a **★**
    boost marker; cells look clearly clickable/editable.
- Footer: **Cancel** and **Save** (Save is the primary action).
- The dialog must feel like a real editable form: clear fields, focusable
  controls, visible active tab, readable at 1920×1080.

### 7. `buzzer` - Phone buzzer app (390×844)
Mobile web app (touch, portrait). Show the in-game **BUZZ** screen.
Must include:
- Top status bar: connection indicator + **Connected**, session label **Sample Game Night**.
- The giant **BUZZ** button as the dominant element (fills most of the screen,
  unmistakable, 56px+ text, generous touch area, clear pressed/active affordance).
- Footer: team name **The Snack Pack** and a **Captain** badge (captain view).
- Everything works at 390×844 with no scrolling. Touch targets ≥ 44px.
- Do not change the action word: the button label is **BUZZ**.
- Also style the status bar as connected (green dot/text, but include text so
  state is not color-only).

---

## Quality bar
- One coherent design system per proposal: tokens, type scale, spacing,
   components, states, motifs.
- Faithful to the chosen style reference - push it beyond a color swap: custom
  wordmark treatment, category headers, tiles, cards, buttons, focus states.
- Distinct from the other proposals; each should be recognizable at a glance.
- Strong hierarchy per screen. Party energy on TV screens; calm, scannable
  density on the host panel and editor.
- Craft details: optical alignment, consistent radii/borders, no clipped text,
  no orphaned tiny labels, no stock emoji soup (use SVG/CSS/simple glyphs).
- Accessibility: AA contrast, focus-visible styles, aria-labels on icon-only
  controls, text cues for status, reduced-motion support.
- All copy plain text; no user data beyond the shared sample data.

## Rendering
Run from repo root (no dependencies beyond stdlib + Pillow in `.venv`):
```
.venv\Scripts\python.exe design\render_mockups.py --slug <slug>
```
Screenshots go to `design/screenshots/<slug>/<screen>.png` (1920×1080 or
390×844) and `design/screenshots/<slug>/sheet.png` (contact sheet).
