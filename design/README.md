# NoParty UI Redesign Workspace

All redesign work for this effort lives on branch **`ui-redesign`** (created off
`main` at `6527e53`). `main` is untouched.

## Layout

| Path | What it is |
| --- | --- |
| `design/index.html` | Gallery of all proposals (contact sheets + links to interactive mockups). Open this first. |
| `design/references/references.md` | Style references (user-provided + additional references found), tokens and takeaways. |
| `design/references/annotations-01-05.png` | The user's annotated 01/05 sheets (green = keep, red = remove) that defined the fusion. |
| `design/BRIEF.md` | Shared mockup brief: required screens, sample data, copy rules, technical contract. |
| `design/BRIEF-fusion-06.md` | Fusion brief (01 × 05) built from the annotations. |
| `design/reviews/` | Creative-director reviews (`cd-round1.md`, `cd-round2.md`, `cd-fusion-06.md` incl. sign-off addendum). |
| `design/proposals/<slug>/mockup.html` | Self-contained HTML mockup with all 7 screens (`?screen=welcome\|board\|question\|final\|host\|editor\|buzzer`). |
| `design/screenshots/<slug>/` | Rendered PNGs from the mockups (`welcome`, `board`, `question`, `final`, `host`, `editor` at 1920×1080; `buzzer` at 390×844) + `sheet.png` contact sheet. |
| `design/reviews/` | Creative-director reviews and revision notes. |
| `design/render_mockups.py` | Renders every screen through headless Chrome (Google Fonts need network; Pillow makes the contact sheet). |
| `design/build_gallery.py` | Regenerates `design/index.html`. |

## Proposal slugs

| Slug | Direction |
| --- | --- |
| `01-neobrutalism` | Pure Neobrutalism (provided reference CSS/prompt) |
| `02-colorful-retro` | Colorful Retro / Y2K PC ("24 Retro UI Elements" + Y2K / Vaporwave) |
| `03-retro-futurism` | Retro-Futurism (80s synthwave / CRT sci-fi) |
| `04-pixel-art` | Pixel Art (8/16-bit arcade) |
| `05-neo-brutal-arcade` | Hybrid: Neo-Brutalism + arcade/pixel motifs |
| `06-fusion` | **Selected direction** - fusion of 01 + 05: neobrutalist base with arcade palette, pixel display type, 05 score strip; no stars/bezels/double borders; boost underline only in operator views; no "Scan to join" text. |

## Commands (PowerShell, from repo root)

```powershell
# Render one proposal (screenshots + contact sheet)
.\.venv\Scripts\python.exe design\render_mockups.py --slug 01-neobrutalism

# Render all proposals
.\.venv\Scripts\python.exe design\render_mockups.py --all

# Rebuild the gallery
.\.venv\Scripts\python.exe design\build_gallery.py
```

## Process

1. References gathered (`references.md`) before mockups.
2. Five proposal mockups built by subagents on Muse Ember 1.1 (paid model; free
   variant only for low-effort tasks).
3. Rendered and reviewed with the `creative-director` subagent; builders iterate
   on the concrete critique until the director signs off.
4. Shortlist shown to the user for selection; implementation happens on this
   branch only after a direction is chosen, with `qa-expert` and UI/UX audit
   passes.

## Theme switching requirement (from user, 2026-12-25)

- The **current purple/gold style stays available** as an option (`classic`).
- The **new design chosen from the shortlist becomes the default**.
- Theme is selected via `config.json` (e.g. `"theme": "<new>" | "classic"`,
  default to the new theme when the key is missing/unknown). `main.py` already
  has a validated `load_config()` and calls `apply_theme(app)`; the buzzer web
  app (`jparty/buzzer/static/style.css`) has its own palette and must follow
  the same selected theme. Implementation must keep all colours in
  `jparty/theme.py` (or a theme module) rather than adding more inline hex.
- Mockups only need to cover the new directions; the classic option is the
  existing app as it looks today.

## Status

- [x] Branch `ui-redesign` created; references collected.
- [x] Five proposal mockups rendered at 1920×1080 + 390×844 (7 screens each).
- [x] Creative-director review round 1 (`reviews/cd-round1.md`).
- [x] Round 2: builders fixed CD blockers/should-fixes + added `buzzed` and `reveal` screens (9 screens each).
- [x] Creative-director review round 2 sign-off (`reviews/cd-round2.md`) - all five signed off.
- [x] Shortlist shown to user (gallery `design/index.html`; user chose a fusion of 01 + 05).
- [x] User annotations on 01/05 saved (`references/annotations-01-05.png`); fusion brief written (`BRIEF-fusion-06.md`).
- [x] Proposal 06 (`06-fusion`) built and rendered (9 screens).
- [x] Creative-director fusion review (`reviews/cd-fusion-06.md`, 42/50) + cleanup pass + final sign-off.
- [ ] Implementation of 06-fusion (theme-selectable, new = default) with QA/UI-UX audits.
  - [x] Theme system (`jparty/theme.py` fusion + classic), config `theme` key, bundled fonts.
  - [x] PyQt screens themed: welcome, board, score strip, question/buzzed/reveal/final (stickers, pills), host panel, editor, onboarding, media visualizer, icons.
  - [x] Motion: diagonal tile reveal timings, page slide/fade, card flip, scale overlay tuned per theme.
  - [x] Buzzer web app: `fusion.css` + bundled fonts; `classic` keeps original `style.css`.
  - [x] Implementation captures: `design/implementation-captures/fusion/` (incl. `compare-sheet.png` mockup side-by-side).
  - [x] Audits: `reviews/qa-implementation-1.md`, `reviews/uiux-implementation-1.md`, `reviews/cd-implementation-1.md`; fixes applied (300 tests pass).
  - [ ] User runtime testing on Windows / real phone.
