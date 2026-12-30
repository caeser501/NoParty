"""Theme rendering and selection regression guards."""

from __future__ import annotations

from jparty import theme
from jparty.main import load_config


def test_qss_borders_are_opaque_to_avoid_corner_seam_artifacts():
    # Semi-transparent QSS borders double-blend at rounded-corner joins in
    # Qt's stylesheet renderer, leaving bright seam pixels (team cards showed
    # notched corners). Keep border declarations opaque.
    for name in theme.THEME_NAMES:
        offenders = [
            line.strip()
            for line in theme.stylesheet(name).splitlines()
            if "border" in line and "rgba(" in line
        ]
        assert offenders == [], name


def test_team_card_border_matches_opaque_token():
    classic = theme.stylesheet("classic")
    assert f"border: 2px solid {theme._CLASSIC_TOKENS['TEAM_CARD_BORDER']};" in classic
    fusion = theme.stylesheet("fusion")
    assert f"border: 3px solid {theme._FUSION_TOKENS['INK']};" in fusion
    # Fusion team cards are custom-painted (hard_shadow_draw); their QSS is
    # transparent so no stale cream square shows inside the hard shadow.
    assert "QFrame#teamCard {\n    background: transparent;\n    border: none;\n}" in fusion


def test_theme_styles_focus_and_classic_tabs():
    fusion = theme.stylesheet("fusion")
    classic = theme.stylesheet("classic")
    for qss in (fusion, classic):
        assert "QComboBox:focus" in qss
        assert "QTabBar::tab:focus" in qss
        assert "QPushButton:focus" in qss
    assert "QTabWidget::pane" in classic
    assert "QTabBar::tab:selected" in classic
    assert (
        "QTabBar::tab:selected:focus {\n"
        f"    border: 2px solid {theme._CLASSIC_TOKENS['TEXT']};\n"
        "}"
    ) in classic


def test_normalize_theme_defaults_to_fusion_and_accepts_classic():
    assert theme.DEFAULT_THEME == "fusion"
    assert theme.normalize_theme(None) == "fusion"
    assert theme.normalize_theme("") == "fusion"
    assert theme.normalize_theme("classic") == "classic"
    assert theme.normalize_theme("Classic") == "classic"
    assert theme.normalize_theme("fusion") == "fusion"
    assert theme.normalize_theme("unknown-theme") == "fusion"


def test_set_theme_switches_tokens_and_fonts_without_leaking():
    original = theme.current_name()
    try:
        theme.set_theme("fusion")
        assert theme.is_fusion()
        assert theme.INK == "#101014"
        assert theme.PAPER == "#FFF4D6"
        assert theme.CORAL == "#FF5252"
        assert theme.MINT == "#3DDC97"
        assert len(theme.CAT_COLORS) == 5
        assert theme.pixel_font(24).family() == "Press Start 2P"

        theme.set_theme("classic")
        assert not theme.is_fusion()
        assert theme.ACCENT == "#f7c77e"
        assert theme.BG == "#200a50"
        assert theme.display_font(24).family() == "Bahnschrift"
    finally:
        theme.set_theme(original)


def test_fusion_stylesheet_uses_pixel_display_accents_and_flat_ink():
    fusion = theme.stylesheet("fusion")
    assert '"Press Start 2P"' in fusion
    assert "#101014" in fusion
    theme.set_theme("fusion")
    assert theme.body_font().family() == "Space Grotesk"
    # no soft radii on key fusion surfaces
    assert "QPushButton {\n    background: #FFFFFF;\n    color: #101014;\n    border: 3px solid #101014;\n    border-radius: 0;" in fusion


def test_no_em_dashes_in_repo_text_files():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    skip = {
        ".git", ".venv", "dist", "build", "__pycache__", ".pytest_cache",
        "node_modules", ".mypy_cache", ".ruff_cache",
    }
    exts = {
        ".py", ".md", ".json", ".html", ".css", ".js", ".txt", ".spec",
        ".bat", ".yml", ".yaml",
    }
    offenders = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in exts:
            continue
        if any(part in skip for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "\u2014" in text:
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


def test_load_config_parses_theme_values(tmp_path, caplog):
    def cfg(data):
        path = tmp_path / "config.json"
        path.write_text(data, encoding="utf-8")
        return load_config(path)

    assert cfg('{"theme": "classic"}')["theme"] == "classic"
    assert cfg('{"theme": "fusion"}')["theme"] == "fusion"
    assert cfg('{"theme": "Fusion"}')["theme"] == "fusion"
    assert "theme" not in cfg("{}")
    assert "theme" not in cfg('{"theme": 3}')
    assert "theme" not in cfg('{"theme": "vaporwave"}')
    assert "theme" not in cfg('{"theme": ""}')


def test_pixel_font_survives_widget_stylesheet_polish(qapp):
    """Explicit pixel/display fonts must not be overridden by base QSS."""
    from PyQt6.QtWidgets import QLabel, QWidget

    original = theme.current_name()
    try:
        for name in theme.THEME_NAMES:
            theme.apply_theme(qapp, name)
            parent = QWidget()
            label = QLabel("123", parent)
            font = theme.pixel_font(24) if name == "fusion" else theme.display_font(24)
            label.setFont(font)
            parent.show()
            qapp.processEvents()
            assert label.font().pixelSize() == 24
            assert label.font().family() == font.family()
            parent.close()
    finally:
        theme.apply_theme(qapp, original if original in theme.THEME_NAMES else "fusion")
