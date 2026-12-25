"""Theme rendering regression guards."""

from jparty import theme


def test_qss_borders_are_opaque_to_avoid_corner_seam_artifacts():
    # Semi-transparent QSS borders double-blend at rounded-corner joins in
    # Qt's stylesheet renderer, leaving bright seam pixels (team cards showed
    # notched corners). Keep border declarations opaque.
    offenders = [
        line.strip()
        for line in theme.STYLESHEET.splitlines()
        if "border" in line and "rgba(" in line
    ]
    assert offenders == []


def test_team_card_border_matches_opaque_token():
    assert f"border: 2px solid {theme.TEAM_CARD_BORDER};" in theme.STYLESHEET
