"""Line icons drawn with QPainter (no icon font, no third-party asset).

Drawn on a 24-unit grid with round caps, in the spirit of Material outlined
icons, and tinted with the theme colors so they follow light / dark mode.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

from ui import theme


def _poly(p: QPainter, *points: tuple[float, float], closed: bool = False) -> None:
    path = QPainterPath(QPointF(*points[0]))
    for pt in points[1:]:
        path.lineTo(QPointF(*pt))
    if closed:
        path.closeSubpath()
    p.drawPath(path)


def _dot(p: QPainter, x: float, y: float, r: float = 1.25) -> None:
    pen = p.pen()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pen.color())
    p.drawEllipse(QPointF(x, y), r, r)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pen)


def _draw(name: str, p: QPainter) -> None:
    if name == "sequence":
        for y in (6, 12, 18):
            _dot(p, 4.5, y, 1.4)
            _poly(p, (9, y), (20.5, y))
    elif name == "transition":
        _poly(p, (8, 7), (3, 12), (8, 17))
        _poly(p, (16, 7), (21, 12), (16, 17))
        _poly(p, (14, 4.5), (10, 19.5))
    elif name == "settings":
        for y, x in ((6, 15), (12, 8.5), (18, 16.5)):
            _poly(p, (3, y), (x - 2.3, y))
            _poly(p, (x + 2.3, y), (21, y))
            p.drawEllipse(QPointF(x, y), 2.3, 2.3)
    elif name == "folder":
        _poly(p, (3, 6), (9.5, 6), (11.5, 8.5), (21, 8.5), (21, 19), (3, 19), closed=True)
    elif name == "drag":
        for x in (9, 15):
            for y in (6, 12, 18):
                _dot(p, x, y, 1.5)
    elif name == "save":
        _poly(p, (12, 3.5), (12, 14.5))
        _poly(p, (7.5, 10), (12, 14.5), (16.5, 10))
        _poly(p, (4, 15), (4, 20), (20, 20), (20, 15))
    elif name == "file":
        _poly(p, (6, 3), (14, 3), (19, 8), (19, 21), (6, 21), closed=True)
        _poly(p, (14, 3), (14, 8), (19, 8))
        _poly(p, (9, 13), (16, 13))
        _poly(p, (9, 17), (14, 17))
    elif name == "generate":
        _poly(p, (6, 3), (14, 3), (19, 8), (19, 21), (6, 21), closed=True)
        _poly(p, (14, 3), (14, 8), (19, 8))
        _poly(p, (12.5, 11), (12.5, 18))
        _poly(p, (9.5, 15), (12.5, 18), (15.5, 15))
    elif name == "warning":
        _poly(p, (12, 3.5), (21.5, 20), (2.5, 20), closed=True)
        _poly(p, (12, 9.5), (12, 14))
        _dot(p, 12, 17, 1.2)
    elif name == "check":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        _poly(p, (8, 12.5), (11, 15.5), (16.5, 9.5))
    elif name == "info":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        _poly(p, (12, 11), (12, 16.5))
        _dot(p, 12, 7.8, 1.2)
    elif name == "minus":
        _poly(p, (6, 12), (18, 12))
    elif name == "plus":
        _poly(p, (6, 12), (18, 12))
        _poly(p, (12, 6), (12, 18))
    elif name == "open":
        _poly(p, (13.5, 4), (20, 4), (20, 10.5))
        _poly(p, (20, 4), (11, 13))
        _poly(p, (17, 14), (17, 20), (4, 20), (4, 7), (10, 7))
    elif name == "restore":
        p.drawArc(QRectF(4, 4, 16, 16), 150 * 16, -300 * 16)
        _poly(p, (5.1, 3.6), (5.1, 8), (9.5, 8))
    elif name == "palette":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        path = QPainterPath(QPointF(12, 3))
        path.arcTo(QRectF(3, 3, 18, 18), 90, 180)
        path.closeSubpath()
        pen = p.pen()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pen.color())
        p.drawPath(path)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
    elif name == "storage":
        _poly(p, (4, 5), (20, 5), (20, 10), (4, 10), closed=True)
        _poly(p, (4, 14), (20, 14), (20, 19), (4, 19), closed=True)
        _dot(p, 7.5, 7.5, 1.1)
        _dot(p, 7.5, 16.5, 1.1)
    elif name == "clock":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        _poly(p, (12, 7), (12, 12), (15.5, 14))
    elif name == "undo":
        p.drawArc(QRectF(6, 7, 14, 12), 90 * 16, -180 * 16)
        _poly(p, (13, 7), (5, 7))
        _poly(p, (8, 4), (5, 7), (8, 10))
        _poly(p, (13, 19), (9, 19))
    elif name == "redo":
        p.drawArc(QRectF(4, 7, 14, 12), 90 * 16, 180 * 16)
        _poly(p, (11, 7), (19, 7))
        _poly(p, (16, 4), (19, 7), (16, 10))
        _poly(p, (11, 19), (15, 19))
    elif name == "copy":
        _poly(p, (9, 8), (19, 8), (19, 20), (9, 20), closed=True)
        _poly(p, (15, 8), (15, 4), (5, 4), (5, 16), (9, 16))
    elif name == "tag":
        _poly(p, (3, 3), (11, 3), (21, 13), (13, 21), (3, 11), closed=True)
        _dot(p, 7.5, 7.5, 1.4)
    elif name == "close":
        _poly(p, (6, 6), (18, 18))
        _poly(p, (18, 6), (6, 18))
    else:  # Unknown name: draw nothing rather than fail.
        return


def pixmap(name: str, color: str, size: int = 20) -> QPixmap:
    dpr = theme.screen_dpr()
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24.0, size / 24.0)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    _draw(name, p)
    p.end()
    return pm


def icon(name: str, role: str = "fg", size: int = 20) -> QIcon:
    """Theme-tinted icon.

    role: ``fg`` (default text color), ``muted``, ``on_fg`` (for filled
    buttons) or ``nav`` (muted when off, inverted when checked).
    """
    t = theme.tokens()
    normal = {"fg": t.fg, "muted": t.muted, "on_fg": t.bg, "nav": t.muted}.get(role, t.fg)
    ico = QIcon()
    ico.addPixmap(pixmap(name, normal, size), QIcon.Mode.Normal, QIcon.State.Off)
    ico.addPixmap(pixmap(name, t.outline if role != "on_fg" else t.muted, size),
                  QIcon.Mode.Disabled, QIcon.State.Off)
    if role == "nav":
        ico.addPixmap(pixmap(name, t.fg, size), QIcon.Mode.Active, QIcon.State.Off)
        ico.addPixmap(pixmap(name, t.bg, size), QIcon.Mode.Normal, QIcon.State.On)
        ico.addPixmap(pixmap(name, t.bg, size), QIcon.Mode.Active, QIcon.State.On)
    return ico


def tinted_image(path: str, color: str, height: int) -> QPixmap:
    """Load a black PNG (logo) and tint it with ``color`` at ``height`` px."""
    dpr = theme.screen_dpr()
    src = QImage(path)
    if src.isNull():
        return QPixmap()
    target_h = int(height * dpr)
    img = src.scaledToHeight(target_h, Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(img.rect(), QColor(color))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


ICON_SIZE = QSize(20, 20)
