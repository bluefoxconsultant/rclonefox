# SPDX-License-Identifier: GPL-3.0-or-later
"""Tray and window icons, drawn from an SVG whose facet colours can be shuffled."""
import os
import re
from .i18n import tr
from pathlib import Path

from PyQt6.QtCore import QByteArray, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtSvg import QSvgRenderer

BUILTIN = Path(__file__).parent / "assets" / "rclonefox.svg"
SIZE = 128
FADE_STEPS = 12         # in-between images per colour change
FADE_INTERVAL = 125     # ms per image: one colour change melts over 1.5 s

DEFAULT_COLOURS = {
    "down": "#ffda4453",
    "stalled": "#fff67400",
    "errors": "#ffc9a100",
    "paused": "#ff7f8c8d",
    "active": "#ff3daee9",
    "idle": "#ff27ae60",
}
_WHITE = {"white", "#fff", "#ffffff", "none"}
_FILL = re.compile(r'(<path\b[^>]*?\bfill=")([^"]+)(")')
_GRADIENT = re.compile(r'<(?:linear|radial)Gradient\b[^>]*?\bid="([^"]+)"')


def colour(tray_cfg, state):
    c = QColor((tray_cfg.get("colors") or {}).get(state) or DEFAULT_COLOURS[state])
    return c if c.isValid() else QColor(DEFAULT_COLOURS[state])


def dot_icon(col):
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawEllipse(8, 8, 16, 16)
    p.end()
    return QIcon(pm)


def _blank():
    img = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    return img


def _render_svg(text):
    img = _blank()
    renderer = QSvgRenderer(QByteArray(text.encode()))
    if renderer.isValid():
        p = QPainter(img)
        renderer.render(p, QRectF(0, 0, SIZE, SIZE))
        p.end()
    return img


def shuffle_frames(svg, vivid=False):
    """SVG variants with the coloured shapes' fills rotated among themselves.

    The first shape is treated as the backdrop and white shapes as detail; both
    stay put. With vivid, gradients defined but unused in the file join the palette.
    """
    fills = [m.group(2) for m in _FILL.finditer(svg)]
    slots = [i for i, f in enumerate(fills) if f.lower() not in _WHITE]
    if len(slots) > 2:
        slots = slots[1:]
    palette = [fills[i] for i in slots]
    if vivid:
        palette += [f"url(#{g})" for g in _GRADIENT.findall(svg) if f"url(#{g})" not in fills]
    if len(slots) < 2 or len(set(palette)) < 2:
        return [svg]
    frames = []
    for k in range(len(palette)):
        new = {slot: palette[(j + k) % len(palette)] for j, slot in enumerate(slots)}
        counter = iter(range(len(fills)))
        frames.append(_FILL.sub(lambda m: m.group(1) + new.get(next(counter), m.group(2)) + m.group(3), svg))
    return frames


def _blend(a, b, t):
    """a fading into b; t runs from 0 (all a) to 1 (all b)."""
    out = _blank()
    p = QPainter(out)
    p.drawImage(0, 0, a)
    p.setOpacity(t)
    p.drawImage(0, 0, b)
    p.end()
    return out


def crossfade(keys, steps):
    """Insert eased in-between images so the key frames melt into one another in a loop."""
    if len(keys) < 2 or steps < 2:
        return keys
    frames = []
    for i, key in enumerate(keys):
        nxt = keys[(i + 1) % len(keys)]
        for j in range(steps):
            t = j / steps
            frames.append(key if j == 0 else _blend(key, nxt, t * t * (3 - 2 * t)))
    return frames


def _grayed(img, strength=0.8):
    gray = img.convertToFormat(QImage.Format.Format_Grayscale8)
    out = _blank()
    p = QPainter(out)
    p.drawImage(0, 0, gray)
    p.setOpacity(1 - strength)
    p.drawImage(0, 0, img)
    p.setOpacity(1)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawImage(0, 0, img)
    p.end()
    return out


def _glyph(p, rect, kind):
    """White symbol inside rect: check, pause, bang, cross."""
    x, y, w = rect.x(), rect.y(), rect.width()
    pen = QPen(QColor("white"), w * 0.14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pt = lambda fx, fy: QPointF(x + fx * w, y + fy * w)
    if kind == "check":
        p.drawPolyline(QPolygonF([pt(.27, .53), pt(.44, .69), pt(.74, .34)]))
    elif kind == "pause":
        p.drawLine(pt(.38, .30), pt(.38, .70))
        p.drawLine(pt(.62, .30), pt(.62, .70))
    elif kind == "cross":
        p.drawLine(pt(.32, .32), pt(.68, .68))
        p.drawLine(pt(.68, .32), pt(.32, .68))
    elif kind == "bang":
        p.drawLine(pt(.5, .25), pt(.5, .55))
        p.drawPoint(pt(.5, .75))


def short_size(n):
    """At most four characters: 640K, 82M, 8.3G, 120G, 1.2T."""
    for unit, scale in (("K", 2**10), ("M", 2**20), ("G", 2**30), ("T", 2**40)):
        value = n / scale
        if value < 999.5 or unit == "T":
            return f"{value:.1f}{unit}" if value < 9.95 and unit in "GT" else f"{max(1, round(value))}{unit}"


GLYPHS = {"idle": "check", "paused": "pause", "stalled": "bang", "errors": "bang", "down": "cross"}


class IconSet:
    """Builds and caches icons for each state from the configured artwork."""

    def __init__(self, tray_cfg):
        self.cfg = tray_cfg
        self._cache = {}
        path = os.path.expanduser(tray_cfg.get("icon") or "")
        self.frames = None
        if path and os.path.isfile(path) and not path.lower().endswith((".svg", ".svgz")):
            img = QImage(path)
            if not img.isNull():
                base = _blank()
                p = QPainter(base)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                scaled = img.scaled(SIZE, SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
                p.drawImage((SIZE - scaled.width()) // 2, (SIZE - scaled.height()) // 2, scaled)
                p.end()
                self.frames = [base]
        if self.frames is None:
            try:
                svg = Path(path if path and os.path.isfile(path) else BUILTIN).read_text()
            except (OSError, UnicodeDecodeError):
                svg = BUILTIN.read_text()
            variants = shuffle_frames(svg, bool(tray_cfg.get("vivid"))) if tray_cfg.get("animate", True) else [svg]
            self.frames = crossfade([_render_svg(v) for v in variants], FADE_STEPS)

    @property
    def frame_count(self):
        return len(self.frames)

    @property
    def frame_interval(self):
        """Milliseconds between animation frames."""
        return FADE_INTERVAL if len(self.frames) > FADE_STEPS else 900

    def app_icon(self):
        return QIcon(QPixmap.fromImage(self.frames[0]))

    def icon(self, state, count=0, frame=0, size=0):
        """Icon for a state. count and size (bytes) describe what is still waiting to upload."""
        cfg = self.cfg
        badge = cfg.get("badge", "count")
        show_count = badge in ("count", "size") and count > 0 and state == "active"
        frame = frame % len(self.frames) if state == "active" else 0
        text = ""
        if show_count and badge == "size":
            text = short_size(size)
        elif show_count:
            text = str(count) if count < 1000 else f"{count // 1000}k" if count < 100000 else "99k+"
        key = (state, text, frame)
        if key in self._cache:
            return self._cache[key]
        if len(self._cache) > 400:
            self._cache.clear()

        base = self.frames[frame]
        quiet = state in ("idle", "paused")
        if quiet and cfg.get("gray_when_synced", True):
            base = _grayed(base)
        img = _blank()
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if quiet:
            p.setOpacity(max(10, min(100, int(cfg.get("opacity", 100)))) / 100)
        p.drawImage(0, 0, base)
        p.setOpacity(1)

        col = colour(cfg, state)
        if show_count:
            font = QFont()
            font.setBold(True)
            font.setPixelSize(int(SIZE * (0.40 if len(text) <= 3 else 0.33)))
            p.setFont(font)
            w = max(SIZE * 0.5, p.fontMetrics().horizontalAdvance(text) + SIZE * 0.14)
            w = min(w, SIZE)
            rect = QRectF(SIZE - w, SIZE * 0.52, w, SIZE * 0.48)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(rect, SIZE * 0.12, SIZE * 0.12)
            p.setPen(QColor("white"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        elif state in GLYPHS and (state != "idle" or cfg.get("synced_check", True)):
            d = SIZE * 0.56
            rect = QRectF(SIZE - d, SIZE - d, d, d)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(rect)
            _glyph(p, rect, GLYPHS[state])
        p.end()
        icon = QIcon(QPixmap.fromImage(img))
        self._cache[key] = icon
        return icon
