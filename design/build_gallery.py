"""Build design/index.html - a simple gallery of the 5 proposal mockups.

Run from repo root after render_mockups.py:
    .venv\\Scripts\\python.exe design\\build_gallery.py
"""

from __future__ import annotations

import html
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "design"
PROPOSALS = DESIGN / "proposals"
SHOTS = DESIGN / "screenshots"

META = [
    {
        "slug": "01-neobrutalism",
        "name": "01 · Neobrutalism",
        "tagline": "Paper, thick black outlines, hard offset shadows and pop-art candy blocks. The supplied Neobrutalism reference, taken literally.",
        "palette": ["#FFFBEB", "#FFEB3B", "#FF5252", "#2196F3", "#4CAF50", "#FF9800", "#000000"],
        "font": "Space Grotesk",
        "role": "Flagship · pure neobrutalism",
        "pick": "you want the specified neobrutalist system executed cleanly - readable from the couch and the host panel alike.",
        "score": "43 / 50",
        "qt": "Qt port cost: low",
    },
    {
        "slug": "02-colorful-retro",
        "name": "02 · Colorful Retro / Y2K PC",
        "tagline": "Bubblegum-bright early-2000s desktop: glossy gel buttons, chunky window chrome, chrome letters and pixel stickers.",
        "palette": ["#FF4FA3", "#29E0FF", "#7C4DFF", "#FFE14D", "#4A90D9", "#C0C0C0", "#1B1140"],
        "font": "Archivo Black + Space Grotesk",
        "role": "Evolution · closest to today's look",
        "pick": "you want the current violet/cream identity grown up with Y2K party energy - least surprise for existing hosts.",
        "score": "42 / 50",
        "qt": "Qt port cost: medium (gel gradients)",
    },
    {
        "slug": "03-retro-futurism",
        "name": "03 · Retro-Futurism",
        "tagline": "80s synthwave CRT: deep night, scanlines, neon cyan/pink glow, horizon grid and glow-in-the-dark terminal readouts.",
        "palette": ["#1A1A2E", "#00FFFF", "#FF006E", "#FF3D8B", "#0080FF", "#FFD700", "#FF10F0"],
        "font": "Orbitron + Share Tech Mono",
        "role": "Night broadcast · most atmospheric",
        "pick": "the TV should feel like tuning into a synthwave transmission - mood first, accept the hardest Qt port.",
        "score": "40 / 50",
        "qt": "Qt port cost: high (glow / RGB-split / CRT effects)",
    },
    {
        "slug": "04-pixel-art",
        "name": "04 · Pixel Art",
        "tagline": "16-bit arcade cartridge: beveled pixel frames, hard black drop shadows and Press Start 2P on a midnight field.",
        "palette": ["#0F0F23", "#FF5555", "#55FF55", "#3D7BFF", "#FFFF55", "#FFFFFF", "#000000"],
        "font": "Press Start 2P + Space Grotesk",
        "role": "16-bit arcade · most nostalgic",
        "pick": "charm and nostalgia is the pitch - accept pixel-font bundling and a darker room.",
        "score": "39 / 50",
        "qt": "Qt port cost: medium–high (font bundles, bevels, pixel crispness)",
    },
    {
        "slug": "05-neo-brutal-arcade",
        "name": "05 · Neo-Brutal Arcade",
        "tagline": "Hybrid: neobrutalist outlines and press-down blocks on warm paper, pumped up with arcade marquee colour and pixel stickers.",
        "palette": ["#FFF4D6", "#FFD23F", "#FF5252", "#2196F3", "#3DDC97", "#FF9800", "#101014"],
        "font": "Space Grotesk + Press Start 2P accents",
        "role": "Arcade cabinet · hybrid",
        "pick": "you want 01's clarity framed as a coin-op cabinet, with a stage colour readable across the room.",
        "score": "40 / 50",
        "qt": "Qt port cost: low–medium",
    },
    {
        "slug": "06-fusion",
        "name": "06 · Fusion - Neobrutalism × Neo-Brutal Arcade",
        "tagline": "Your chosen direction: 01's clean neobrutalist base fused with 05's arcade palette, pixel display type and score-card style - no stars, no double borders, no extra ornaments; boost kept as an underline; pixel numerals restored for the big TV scores and board values.",
        "palette": ["#FFF4D6", "#FFFBF0", "#FFD23F", "#FF5252", "#2196F3", "#3DDC97", "#FF9800", "#101014"],
        "font": "Space Grotesk + Press Start 2P",
        "role": "Chosen fusion · 01 × 05",
        "pick": "you want 01's clarity with 05's arcade flavour, built to your green/red annotation notes.",
        "score": "42 / 50",
        "status": "signed off - fusion review + cleanup",
        "qt": "Qt port cost: low–medium",
    },
]

SCREENS = ["welcome", "board", "question", "buzzed", "reveal", "final", "host", "editor", "buzzer"]


def build() -> Path:
    cards = []
    metas = sorted(META, key=lambda m: (m["slug"] != "06-fusion", m["slug"]))
    for meta in metas:
        slug = meta["slug"]
        has_mockup = (PROPOSALS / slug / "mockup.html").is_file()
        sheet = SHOTS / slug / "sheet.png"
        swatches = "".join(
            f'<span class="sw" style="background:{html.escape(c)}" title="{html.escape(c)}"></span>'
            for c in meta["palette"]
        )
        links = []
        if has_mockup:
            links.append(f'<a class="btn" href="proposals/{slug}/mockup.html?screen=welcome" target="_blank">Open mockup ↗</a>')
            for screen in SCREENS:
                links.append(f'<a class="pill" href="proposals/{slug}/mockup.html?screen={screen}" target="_blank">{screen}</a>')
        sheet_html = (
            f'<a href="proposals/{slug}/mockup.html?screen=welcome" target="_blank">'
            f'<img src="screenshots/{slug}/sheet.png" alt="{html.escape(meta["name"])} contact sheet" loading="lazy"></a>'
            if sheet.is_file()
            else '<div class="pending">Screenshots not rendered yet.</div>'
        )
        cards.append(
            f"""
    <section class="proposal" id="{slug}">
      <div class="head">
        <div>
          <h2>{html.escape(meta['name'])} <span class="role">{html.escape(meta['role'])}</span></h2>
          <p class="tagline">{html.escape(meta['tagline'])}</p>
          <p class="pick"><strong>Pick this if</strong> {html.escape(meta['pick'])}</p>
          <div class="meta">
            <span class="font">Creative-director score {html.escape(meta['score'])} · {html.escape(meta.get('status', 'signed off'))}</span>
            <span class="font">{html.escape(meta['qt'])}</span>
            <span class="font">{html.escape(meta['font'])}</span>
            <span class="swatches">{swatches}</span>
          </div>
        </div>
      </div>
      {sheet_html}
      <div class="links">{''.join(links)}</div>
    </section>"""
        )

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NoParty UI Redesign - Proposal Gallery</title>
<style>
  :root {{ --ink:#17131f; --muted:#5d5670; --paper:#f6f3ea; --card:#ffffff; --line:#1b1626; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--paper); color:var(--ink); font-family:"Segoe UI", system-ui, sans-serif; line-height:1.45; }}
  header.top {{ padding:36px clamp(18px,4vw,56px) 22px; border-bottom:4px solid var(--line); background:#fff; }}
  h1 {{ margin:0 0 6px; font-size:clamp(28px,4vw,46px); letter-spacing:-.02em; }}
  .lede {{ margin:0; color:var(--muted); max-width:80ch; }}
  .topnav {{ margin-top:14px; display:flex; flex-wrap:wrap; gap:10px; }}
  .topnav a {{ color:var(--ink); font-weight:700; }}
  main {{ padding:clamp(18px,3vw,40px); display:grid; gap:34px; }}
  .proposal {{ background:var(--card); border:3px solid var(--line); border-radius:14px; padding:clamp(14px,2vw,24px); box-shadow:0 8px 0 rgba(23,19,31,.12); }}
  .proposal h2 {{ margin:0 0 4px; font-size:clamp(22px,2.4vw,32px); }}
  .tagline {{ margin:0 0 8px; color:var(--muted); max-width:95ch; }}
  .pick {{ margin:0 0 10px; max-width:95ch; }}
  .role {{ font-size:14px; font-weight:700; color:#5d3fd3; background:#efe9ff; border:1px solid #cbbcf4; border-radius:999px; padding:3px 10px; vertical-align:middle; white-space:nowrap; }}
  .meta {{ display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin-bottom:14px; font-size:14px; }}
  .font {{ font-weight:700; background:#f0ecdf; border:1px solid #cfc7b5; border-radius:8px; padding:4px 10px; }}
  .swatches {{ display:inline-flex; gap:6px; }}
  .sw {{ width:24px; height:24px; border-radius:6px; border:1px solid rgba(0,0,0,.35); display:inline-block; }}
  .proposal img {{ width:100%; height:auto; display:block; border:1px solid #d8d2c4; border-radius:8px; }}
  .pending {{ padding:40px; text-align:center; color:var(--muted); border:2px dashed #cfc7b5; border-radius:10px; }}
  .links {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; align-items:center; }}
  .btn {{ background:var(--ink); color:#fff; text-decoration:none; font-weight:700; padding:8px 14px; border-radius:8px; }}
  .pill {{ color:var(--ink); text-decoration:none; font-weight:600; padding:6px 11px; border:1px solid #cfc7b5; border-radius:999px; font-size:14px; background:#faf7ee; }}
  .pill:hover, .btn:hover {{ filter:brightness(1.15); }}
</style>
</head>
<body>
<header class="top">
  <h1>NoParty UI Redesign - Proposals</h1>
  <p class="lede">Five original directions plus the user-selected <strong>06 · Fusion (Neobrutalism × Neo-Brutal Arcade)</strong> - the selected direction is listed first. Each proposal covers the player display (lobby, board, question, buzzed, reveal, Final Question), the host panel, the session editor and the phone buzzer. Mockups keep the existing content and flows; only the visual design changes.</p>
  <div class="topnav">
    <a href="references/references.md">Style references</a>
    <a href="BRIEF.md">Shared mockup brief</a>
    <a href="reviews/cd-round1.md">Creative-director round 1</a>
    <a href="reviews/cd-round2.md">Round 2 sign-off</a>
    <a href="reviews/cd-fusion-06.md">Fusion review (06)</a>
    <a href="BRIEF-fusion-06.md">Fusion brief</a>
    <a href="README.md">How to render</a>
  </div>
</header>
<main>
{''.join(cards)}
</main>
</body>
</html>
"""
    out = DESIGN / "index.html"
    out.write_text(doc, encoding="utf-8")
    return out


if __name__ == "__main__":
    path = build()
    print("wrote", path.relative_to(ROOT))
