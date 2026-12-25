# NoParty UI Redesign - Style References

Research collected before creating the mockups (branch `ui-redesign`).
The goal is a fresh visual language for NoParty (local party trivia: PyQt6 host
laptop + TV player display, Tornado phone buzzer). Layouts and behaviour should
stay recognizable so the restyle remains shippable; visual craft is the focus.

---

## 1. Neobrutalism

**Provided**
- https://www.uistyleguide.com/style/neubrutalism - live demo + CSS/prompt
  (tokens below).
- Provided prompt: Neobrutalism CSS tokens and rules.

**Found**
- https://neubrutalism.com/ - definitive guide: three-tier hard shadows
  (3px chips / 5px cards / 8px hero), 3px canonical stroke, border as semantics,
  "loud display + calm body" type pairing, flat categorical color, broken-but-not-random layout.
- https://www.neubrutalism.dev/ - Tailwind/shadcn component kit; grid backgrounds,
  thick black borders, offset shadows on every control.
- https://www.kraftbase.com/blog/neubrutalism-web-design - live teardown of Gumroad
  and other adopters.
- https://www.figma.com/community/file/1702990470895724799/bold-free-neo-brutalist-ui-kit
  - BOLD neo-brutalist UI kit (2px borders, hard offset shadows, vibrant fills).
- Brand touchstones: Gumroad, Figma marketing, Panda CSS, Tony's Chocolonely.

**Tokens / takeaways**
- Palette: `#FFEB3B` yellow, `#FF5252` red, `#2196F3` blue, `#000000` black,
  `#4CAF50` green, `#FF9800` orange, paper `#FFFBEB`.
- Type: Space Grotesk 400/700 (Space Grotesk 700 is the heavy display weight).
- Shape: 3–4px solid black borders, radius 0, hard offset shadows with **zero blur**
  (4px buttons, 6–8px cards/panels).
- Motion: hover lifts `translate(-2px,-2px)` and grows shadow; active presses
  `translate(4px,4px)` and kills shadow; 100ms ease; disabled under reduced motion.
- Accessibility: black text on every bright fill; white text only on black.
  Focus ring `4px solid #000` with `4px` offset (or inverted on dark fills).
  Don't rely on color alone for state.

---

## 2. Colorful Retro ("24 Retro UI Elements" / Y2K PC)

**Provided**
- https://motionarray.com/graphics/24-retro-ui-elements-2224773/ - "24 Retro UI
  Elements": old retro PC screen in Y2K style, retro-wave/vaporwave vintage
  elements, nostalgic computer interface icons (tags: stickers & doodles, web &
  apps, cartoon, flat, retro & vintage).

**Found**
- https://www.uistyleguide.com/style/y2k-aesthetic - bubblegum/chrome Y2K:
  `#FF69B4`, `#00FFFF`, `#C0C0C0` chrome, `#9400D3`, `#FFD700`, `#FF1493`;
  stacked hard text-shadows, glossy gradient capsule buttons, metallic badges,
  24px radii, Arial Black / heavy geometric sans.
- https://www.uistyleguide.com/style/vaporwave - sunset gradient field
  `#FF71CE / #01CDFE / #05FFA1 / #B967FF / #FFFB96`, scanlines, wide tracking,
  frosted glass panels, glitch accents.
- https://www.setproduct.com/blog/retro-ui-design-guide - six construction
  systems (System/Win95 bevel, Terminal, Pixel, Y2K/Aqua gel, Early web, Device
  chrome). Y2K/Aqua: hard-stop gloss at 50%, capsule primaries, `#F0F0F0` base,
  `#D9E4F5` panels, `#4A90D9` action (darken to `#2F6FA8` for text contrast).
- https://save.design/elements/retro-websites - CRT, Y2K chrome and retro web examples.
- Cultural touchstones (reference only, do not copy assets): Poolsuite FM,
  Windows93, Infinite Mac, early-2000s media players and desktop OS chrome.

**Tokens / takeaways**
- Candy palette: hot pink, cyan/aqua, violet, lemon yellow, sky blue, chrome/silver,
  cream/off-white surfaces. High saturation, but body text stays dark ink on light
  surfaces or white on deep violet/navy.
- OS nostalgia: window title bars with mini/max/close buttons, beveled edges,
  inset fields, gel/gloss capsule buttons, chunky icon stickers, sparkles and stars.
- Type: Archivo Black / Arial Black for logos/headers, clean humanist sans for body,
  chunky monospace/pixel labels for OS readouts.
- Motion: hover glow, press-down scale; keep subtle and reduced-motion safe.
- Watch contrast: white on cyan/pink/yellow fails - use dark ink on bright fills.

---

## 3. Retro-Futurism

**Provided**
- https://www.uistyleguide.com/style/retro-futurism - live demo + CSS/prompt.

**Found**
- https://github.com/Imetomi/retro-futuristic-ui-design - CRT terminal with curved
  screen, amber phosphor glow, scanlines, specular highlight; LCD device variant.
- https://www.pinterest.com/daleran0086/retro-futurism-ui/ - Blade Runner / Alien /
  Nostromo terminal UI collection.
- https://blog.logrocket.com/ux-design/retro-futuristic-ux-designs-bringing-back-the-future/
  - retro-futuristic UX patterns.
- https://save.design/elements/retro-websites - CRT monitor previews, glitch and
  chromatic-aberration treatments.
- https://www.reddit.com/r/RetroFuturism/comments/1qlva2p/update_2_first_complete_version_of_the_retro/
  - open-source retro-futuristic web UI kit.
- Cultural cues: 80s synthwave/outrun, arcade HUDs, CRT monitors, VHS glitch,
  NASA/chrome lettering, perspective grid horizons.

**Tokens / takeaways**
- Palette: night `#1A1A2E`, blue `#0080FF`, pink `#FF006E` (text-safe `#FF3D8B`),
  cyan `#00FFFF`, chrome `#C0C0C0`, gold `#FFD700`, magenta `#FF10F0`.
- Effects: CRT scanline overlay, neon glow on headings/borders, occasional
  RGB-split glitch, horizon grid floor / sun motif, chunky bezel framing.
- Type: Courier New / monospace for terminal labels and readouts; optional Orbitron
  or similar for big neon display headings.
- Keep body copy `#C0C0C0` or lighter on dark; cyan/pink are accent and large-type
  colors. Glow must not reduce legibility. Respect reduced motion (no glitch/flicker).

---

## 4. Pixel Art

**Provided**
- https://www.uistyleguide.com/style/pixel-art - live demo + CSS/prompt.

**Found**
- https://pixelart.school/learn/pixel-art-game-ui - "Pixel Art Game UI: a Menu
  With a Story": limited palette, 8px tile grid, 11×11 item icons, message boxes,
  shop/controls screens.
- https://interfaceingame.com/games/stardew-valley/ - Stardew Valley menus and UI.
- https://itch.io/game-assets/tag-hud/tag-pixel-art - 16-bit pixel UI/HUD packs.
- https://opengameart.org/content/2duihudskin - classic 2D RPG UI/HUD skin.
- https://www.reddit.com/r/gamedev/comments/12j4khb/what_do_you_guys_think_are_great_examples_of/
  - community favorites (Hyper Light Drifter, Celeste, Shovel Knight, Owlboy).
- https://imersastudios.com/blog/tutorials/pixel-art-games-with-beautiful-art/ -
  Celeste, Stardew Valley, Shovel Knight, Terraria breakdowns.
- Cultural touchstones: 8/16-bit arcade + SNES/GBA era menus (EarthBound, Chrono
  Trigger, Final Fantasy VI, VA-11 HALL-A).

**Tokens / takeaways**
- Palette: dark navy `#0F0F23`, plus limited bright accents `#FF0000`, `#00FF00`,
  `#0000FF`, `#FFFF00`, white, black (extend with a few 16-bit themed hues while
  staying limited and consistent).
- Shape: hard square corners, 4px white/colored frame around panels, darker inset
  bottom-right bevel, hard black drop shadow (12px offset), double-frame dialog boxes.
- Type: Press Start 2P for headings, numbers and short labels only; use VT323 /
  Silkscreen or a clean sans for longer copy. Never fake bold on bitmap faces.
- Motion: stepped/blinking cursor, stepped marquee, instant press-down
  (`translate(4px,4px)`, shadow removed). Disable blinking/blink under reduced motion.
- Accessibility: bright red/green text on dark fails for small copy; use white,
  yellow or cyan on dark, black on bright fills. Keep 44px+ tap targets on phone.

---

## Synthesis options (beyond the four pure styles)

### 5. Neo-Brutal Arcade (hybrid)
Neobrutalist construction (flat bright fills, 4px black outlines, hard offset
shadows, sharp corners, press-down interaction) combined with arcade/pixel
motifs: Press Start 2P or blocky pixel accents for numbers/labels, pixel
star/coin/checker patterns, arcade-cabinet marquee energy. Palette: warm cream
paper + ink `#101014`, arcade yellow `#FFD23F`, coral `#FF5252`, electric blue
`#2196F3`, mint green `#3DDC97`, orange `#FF9800`, violet `#7C3AED`.

---

## Cross-cutting constraints (all proposals)
- WCAG AA contrast: 4.5:1 for normal text, 3:1 for large text/UI boundaries.
- Visible `:focus-visible` ring on every interactive control.
- Icon-only controls get `aria-label`; keep semantic buttons/headings/labels.
- Honour `prefers-reduced-motion` for every animation (blink, glitch, marquee, press).
- No color-only state: add text/shape/icon cues.
- TV display is read from ~3 m: values/category names/question must be large and
  high contrast. Host panel is dense: hierarchy and grouping matter more than
  decoration there. Phone buzzer has one giant, unmistakable tap target.
