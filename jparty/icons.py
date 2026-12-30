"""Small built-in vector icons for NoParty buttons.

Icons are painted with QPainter (no external image/CDN assets) and cached per
name, so controls can show crisp icons at any DPI without bundling files.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from jparty import theme

_CACHE: dict[tuple[str, str | None, str], QIcon] = {}


def _draw(name: str, size: int, tint: str | None = None) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    u = s / 24.0  # design on a 24px grid
    p.scale(u, u)

    override = QColor(tint) if tint else None
    text = override or QColor(theme.TEXT)
    accent = override or QColor(theme.ACCENT)
    good = override or QColor(theme.GOOD)
    bad = override or QColor(theme.BAD)
    muted = QColor(theme.MUTED)

    def pen(color, width=2.0, cap=Qt.PenCapStyle.RoundCap):
        p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, cap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)

    def line(x1, y1, x2, y2):
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    if name == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(text)
        path = QPainterPath()
        path.moveTo(7, 4)
        path.lineTo(20, 12)
        path.lineTo(7, 20)
        path.closeSubpath()
        p.drawPath(path)
    elif name in ("speed_1", "speed_2", "speed_3"):
        count = int(name.rsplit("_", 1)[1])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(text)
        if count == 1:
            spans = [(7.0, 19.5)]
            top, bottom = 4.0, 20.0
        elif count == 2:
            spans = [(4.0, 11.0), (13.0, 20.0)]
            top, bottom = 4.5, 19.5
        else:
            spans = [(2.5, 7.5), (9.5, 14.5), (16.5, 21.5)]
            top, bottom = 5.0, 19.0
        for left, right in spans:
            path = QPainterPath()
            path.moveTo(left, top)
            path.lineTo(right, 12.0)
            path.lineTo(left, bottom)
            path.closeSubpath()
            p.drawPath(path)
    elif name == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(6, 5, 4.5, 14), 1, 1)
        p.drawRoundedRect(QRectF(13.5, 5, 4.5, 14), 1, 1)
    elif name == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bad)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 1.5, 1.5)
    elif name in ("replay", "reset"):
        pen(accent, 2.4)
        p.drawArc(QRectF(4, 4, 16, 16), 55 * 16, 285 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        path = QPainterPath()
        if name == "reset":
            path.moveTo(4, 9)
            path.lineTo(4, 3.5)
            path.lineTo(9.5, 3.5)
            path.closeSubpath()
        else:
            path.moveTo(18.5, 4.5)
            path.lineTo(20.5, 9.5)
            path.lineTo(15.2, 8.5)
            path.closeSubpath()
        p.drawPath(path)
    elif name == "spotify":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1db954"))
        p.drawEllipse(QRectF(2, 2, 20, 20))
        pen(QColor("#0b1a10"), 2.0)
        p.drawArc(QRectF(6.5, 7.0, 12.5, 8.5), 25 * 16, 130 * 16)
        p.drawArc(QRectF(7.0, 10.5, 11.5, 8.0), 25 * 16, 130 * 16)
        p.drawArc(QRectF(7.5, 14.0, 10.0, 6.5), 25 * 16, 130 * 16)
    elif name == "qr":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(text)
        for x, y in ((3, 3), (15, 3), (3, 15)):
            p.setBrush(Qt.BrushStyle.NoBrush)
            pen(text, 2.0)
            p.drawRect(QRectF(x, y, 6, 6))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(text)
            p.drawRect(QRectF(x + 2, y + 2, 2, 2))
        for x, y in ((15, 15), (19, 15), (15, 19), (19, 19), (11, 11), (19, 11)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(text)
            p.drawRect(QRectF(x, y, 2.3, 2.3))
    elif name == "check":
        pen(good, 3.0)
        p.drawPolyline([QPointF(4, 12.5), QPointF(9.5, 18), QPointF(20, 6.5)])
    elif name == "cross":
        pen(bad, 3.0)
        line(5, 5, 19, 19)
        line(19, 5, 5, 19)
    elif name == "eye":
        pen(accent, 2.0)
        path = QPainterPath()
        path.moveTo(2.5, 12)
        path.quadTo(12, 2.5, 21.5, 12)
        path.quadTo(12, 21.5, 2.5, 12)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QRectF(8.5, 8.5, 7, 7))
        p.setBrush(QColor(theme.BG))
        p.drawEllipse(QRectF(10.7, 10.7, 2.6, 2.6))
    elif name == "back":
        pen(text, 2.4)
        line(5, 12, 19, 12)
        p.drawPolyline([QPointF(11, 6), QPointF(5, 12), QPointF(11, 18)])
    elif name == "next":
        pen(text, 2.4)
        line(5, 12, 19, 12)
        p.drawPolyline([QPointF(13, 6), QPointF(19, 12), QPointF(13, 18)])
    elif name in ("up", "down"):
        pen(text, 2.6)
        if name == "up":
            p.drawPolyline([QPointF(5, 15), QPointF(12, 8), QPointF(19, 15)])
        else:
            p.drawPolyline([QPointF(5, 9), QPointF(12, 16), QPointF(19, 9)])
    elif name in ("add", "plus"):
        pen(good, 2.8)
        line(12, 5, 12, 19)
        line(5, 12, 19, 12)
    elif name == "minus":
        pen(text, 2.8)
        line(5, 12, 19, 12)
    elif name == "remove":
        pen(bad, 2.2)
        p.drawRoundedRect(QRectF(6, 7, 12, 13), 1.5, 1.5)
        line(4.5, 6.5, 19.5, 6.5)
        line(9.5, 4.5, 14.5, 4.5)
        line(10, 10.5, 10, 16.5)
        line(14, 10.5, 14, 16.5)
    elif name == "edit":
        pen(accent, 2.2)
        p.drawPolyline([
            QPointF(4, 20), QPointF(5.5, 15), QPointF(16.5, 4),
            QPointF(20, 7.5), QPointF(9, 18.5), QPointF(4, 20),
        ])
    elif name == "star":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        path = QPainterPath()
        import math

        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            r = 9.5 if i % 2 == 0 else 4.2
            pt = QPointF(12 + r * math.cos(ang), 12 + r * math.sin(ang))
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "boost":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        path = QPainterPath()
        path.moveTo(13, 2.5)
        path.lineTo(5.5, 13.5)
        path.lineTo(11, 13.5)
        path.lineTo(9.5, 21.5)
        path.lineTo(18.5, 10)
        path.lineTo(12.5, 10)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "kick":
        pen(bad, 2.2)
        p.drawRoundedRect(QRectF(4, 4, 10, 16), 1.5, 1.5)
        line(10, 12, 21, 12)
        p.drawPolyline([QPointF(17, 8), QPointF(21, 12), QPointF(17, 16)])
    elif name == "buzzer":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QRectF(6, 6, 12, 12))
        pen(accent, 2.0)
        p.drawArc(QRectF(3, 3, 18, 18), 30 * 16, 120 * 16)
        p.drawArc(QRectF(3, 3, 18, 18), 210 * 16, 120 * 16)
    elif name == "fullscreen":
        pen(accent, 2.4)
        # Four corner brackets opening outward.
        p.drawPolyline([QPointF(4, 9), QPointF(4, 4), QPointF(9, 4)])
        p.drawPolyline([QPointF(15, 4), QPointF(20, 4), QPointF(20, 9)])
        p.drawPolyline([QPointF(20, 15), QPointF(20, 20), QPointF(15, 20)])
        p.drawPolyline([QPointF(9, 20), QPointF(4, 20), QPointF(4, 15)])
    elif name == "exit_fullscreen":
        pen(accent, 2.4)
        # Inward corner chevrons matching the fullscreen bracket weight.
        p.drawPolyline([QPointF(4, 10), QPointF(10, 10), QPointF(10, 4)])
        p.drawPolyline([QPointF(20, 14), QPointF(14, 14), QPointF(14, 20)])
        line(10, 10, 4, 4)
        line(14, 14, 20, 20)
    elif name == "folder":
        pen(accent, 2.0)
        path = QPainterPath()
        path.moveTo(3, 6)
        path.lineTo(9, 6)
        path.lineTo(11, 8)
        path.lineTo(21, 8)
        path.lineTo(21, 19)
        path.lineTo(3, 19)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "eye_slash":
        pen(muted, 2.0)
        p.drawArc(QRectF(2.5, 5, 19, 14), 200 * 16, -220 * 16)
        line(4, 4, 20, 20)
    elif name == "speaker":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(text)
        path = QPainterPath()
        path.moveTo(3, 9)
        path.lineTo(8, 9)
        path.lineTo(13, 5)
        path.lineTo(13, 19)
        path.lineTo(8, 15)
        path.lineTo(3, 15)
        path.closeSubpath()
        p.drawPath(path)
        pen(accent, 1.8)
        p.drawArc(QRectF(13, 7, 7, 10), -60 * 16, 120 * 16)
    else:
        # fallback: dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(text)
        p.drawEllipse(QRectF(8, 8, 8, 8))

    p.end()
    return pm


def get_icon(name: str, tint: str | None = None) -> QIcon:
    """Return a cached QIcon for ``name`` (painted from vector shapes)."""
    key = (name, tint, theme.current_name())
    if key in _CACHE:
        return _CACHE[key]
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64):
        icon.addPixmap(_draw(name, size, tint))
    _CACHE[key] = icon
    return icon
