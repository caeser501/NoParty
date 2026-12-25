"""Render proposal mockups to PNG screenshots + contact sheets.

Usage (from repo root):
    .venv\\Scripts\\python.exe design\\render_mockups.py --slug 01-neobrutalism
    .venv\\Scripts\\python.exe design\\render_mockups.py --all

Each proposal lives in design/proposals/<slug>/mockup.html and exposes screens
via ?screen=<name>. Output: design/screenshots/<slug>/<screen>.png and sheet.png.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROPOSALS = ROOT / "design" / "proposals"
OUT_ROOT = ROOT / "design" / "screenshots"

DESKTOP = (1920, 1080)
PHONE = (390, 844)
SCREENS = [
    ("welcome", DESKTOP),
    ("board", DESKTOP),
    ("question", DESKTOP),
    ("buzzed", DESKTOP),
    ("reveal", DESKTOP),
    ("final", DESKTOP),
    ("host", DESKTOP),
    ("editor", DESKTOP),
    ("buzzer", PHONE),
]
DESKTOP_SCREENS = [name for name, size in SCREENS if size == DESKTOP]

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
    shutil.which("chromium-browser") or "",
]


def find_chrome() -> str:
    for candidate in CHROME_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit("Chrome/Edge not found for headless rendering.")


def render_screen(chrome: str, html: Path, out: Path, size: tuple[int, int], profile: Path) -> None:
    w, h = size
    url = html.resolve().as_uri() + "?screen=" + out.stem
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--user-data-dir=" + str(profile),
        f"--window-size={w},{h}",
        "--virtual-time-budget=4000",
        f"--screenshot={out}",
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not out.is_file():
        raise RuntimeError(
            f"Chrome did not write {out}\nstdout: {proc.stdout[-500:]}\nstderr: {proc.stderr[-800:]}"
        )


def check_png(out: Path, size: tuple[int, int]) -> tuple[int, int]:
    try:
        from PIL import Image
    except Exception as exc:  # pragma: no cover
        raise SystemExit("Pillow is required for contact sheets (PIL import failed: %s)" % exc)
    with Image.open(out) as im:
        return im.size


def build_sheet(slug: str, shots_dir: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    cell_w, cell_h, label_h, gap = 800, 450, 30, 14
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 18)
    except Exception:
        font = ImageFont.load_default()

    cols = 2
    rows = max(1, (len(DESKTOP_SCREENS) + cols - 1) // cols)
    left_w = cols * cell_w + (cols + 1) * gap
    phone_w = 330
    grid_h = rows * (cell_h + label_h) + (rows + 1) * gap
    canvas_w = left_w + phone_w + gap
    canvas = Image.new("RGB", (canvas_w, grid_h), "#d9d9e3")
    draw = ImageDraw.Draw(canvas)

    for idx, name in enumerate(DESKTOP_SCREENS):
        path = shots_dir / f"{name}.png"
        if not path.is_file():
            continue
        col, row = idx % cols, idx // cols
        x = gap + col * (cell_w + gap)
        y = gap + row * (cell_h + label_h + gap)
        with Image.open(path) as im:
            thumb = im.convert("RGB").resize((cell_w, cell_h), Image.LANCZOS)
            canvas.paste(thumb, (x, y + label_h))
            draw.rectangle([x, y + label_h, x + cell_w - 1, y + label_h + cell_h - 1], outline="#555566")
        draw.text((x + 2, y + 4), f"{slug} - {name}", fill="#111122", font=font)

    phone_path = shots_dir / "buzzer.png"
    if phone_path.is_file():
        px = left_w
        py = gap
        draw.text((px + 2, py + 4), "buzzer (390×844)", fill="#111122", font=font)
        with Image.open(phone_path) as im:
            max_h = grid_h - gap * 2 - label_h
            scale = min(1.0, max_h / im.height)
            tw, th = int(im.width * scale), int(im.height * scale)
            thumb = im.convert("RGB").resize((tw, th), Image.LANCZOS)
            canvas.paste(thumb, (px + (phone_w - tw) // 2, py + label_h))
            draw.rectangle(
                [px + (phone_w - tw) // 2, py + label_h, px + (phone_w - tw) // 2 + tw - 1, py + label_h + th - 1],
                outline="#555566",
            )

    sheet = shots_dir / "sheet.png"
    canvas.save(sheet)
    print(f"  sheet: {sheet.relative_to(ROOT)} ({canvas_w}x{grid_h})")


def render_slug(chrome: str, slug: str) -> None:
    html = PROPOSALS / slug / "mockup.html"
    if not html.is_file():
        print(f"SKIP {slug}: {html} missing")
        return
    shots_dir = OUT_ROOT / slug
    shots_dir.mkdir(parents=True, exist_ok=True)
    print(f"Rendering {slug} ...")
    with tempfile.TemporaryDirectory(prefix="noparty-chrome-") as tmp:
        profile = Path(tmp) / "profile"
        for name, size in SCREENS:
            out = shots_dir / f"{name}.png"
            render_screen(chrome, html, out, size, profile)
            got = check_png(out, size)
            note = "" if got == size else f"  [!] expected {size}, got {got}"
            print(f"  {name}: {out.relative_to(ROOT)} {got[0]}x{got[1]}{note}")
    build_sheet(slug, shots_dir)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--slug", action="append", help="proposal folder name (repeatable)")
    parser.add_argument("--all", action="store_true", help="render every proposal folder that has mockup.html")
    args = parser.parse_args()
    chrome = find_chrome()
    if args.all or not args.slug:
        slugs = sorted(p.name for p in PROPOSALS.iterdir() if (p / "mockup.html").is_file()) if PROPOSALS.is_dir() else []
    else:
        slugs = args.slug
    if not slugs:
        print("No proposals found.")
        return 1
    for slug in slugs:
        render_slug(chrome, slug)
    return 0


if __name__ == "__main__":
    sys.exit(main())
