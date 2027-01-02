"""
The map overlay: a transparent window over the game that draws only dots and labels (no map image, no background).

Locked mode: clicks go through to the game. Edit mode: drag to move, mouse wheel to resize, to line the dots up by hand.
`paint_pois` draws without needing a window, so it can also be rendered onto screenshots (tests, previews).
"""

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from lib import diag
from lib.cleared import DRAGONS, can_be_cleared
from lib.labels import CATEGORY_COLORS, poi_text
from lib.timer_overlay import hide_from_capture

BASE_UNIT_HEIGHT = 1080
DEFAULT_SCALE = 0.48  # of the map at 1080p, found by matching the game's own map
DEFAULT_OFFSET = (1091.1, 175.2)
MIN_FIT_SCALE = 0.46  # the smallest zoom of the game's map at 1080p (it fits the panel)


@dataclass
class OverlayOptions:
    label_level: str = "short"  # full, short, tiny
    show_labels: bool = True
    dot_size: float = 5.0  # radius in pixels at 1080p
    font_size: float = 11.0  # points-ish at 1080p
    opacity: float = 1.0
    font_family: str = "Segoe UI"
    font_bold: bool = True
    categories: dict = field(default_factory=dict)  # category -> bool, missing means shown
    colors: dict = field(default_factory=dict)  # category -> "#rrggbb" overrides
    overrides: dict = field(default_factory=dict)  # label overrides from label_overrides.json


def default_calibration(width: int, height: int) -> dict:
    """Where the map sits at its default zoom, for this screen size (the interface scales with height and is centered)."""
    unit = height / BASE_UNIT_HEIGHT
    return {"scale": DEFAULT_SCALE * unit, "x": DEFAULT_OFFSET[0] * unit + (width - 1920 * unit) / 2, "y": DEFAULT_OFFSET[1] * unit}


def min_scale(height: int) -> float:
    return MIN_FIT_SCALE * height / BASE_UNIT_HEIGHT


def category_shown(options: OverlayOptions, category: str) -> bool:
    return bool(options.categories.get(category, True))


CATEGORY_PRIORITY = ["spawn", "night_circle", "boss", "field_boss", "evergaol", "castle", "major_base", "minor_base", "rotted_woods", "other"]


def _label_positions(dot_x: float, dot_y: float, radius: float, width: float, height: float, gap: float):
    """Places to try for a label, nearest first: right, left, above, below, the four corners, then the same one step further away."""
    for step in (0, 1, 2):
        d = radius + gap + step * (height * 0.9)
        yield dot_x + d, dot_y - height / 2, step  # right
        yield dot_x - d - width, dot_y - height / 2, step  # left
        yield dot_x - width / 2, dot_y - d - height, step  # above
        yield dot_x - width / 2, dot_y + d, step  # below
        yield dot_x + d * 0.75, dot_y - d * 0.75 - height, step  # upper right
        yield dot_x - d * 0.75 - width, dot_y - d * 0.75 - height, step  # upper left
        yield dot_x + d * 0.75, dot_y + d * 0.75, step  # lower right
        yield dot_x - d * 0.75 - width, dot_y + d * 0.75, step  # lower left


def poi_key(poi: dict) -> str:
    return f"{round(poi['x'])},{round(poi['y'])}"


def paint_pois(painter: QPainter, pois: list[dict], scale: float, x: float, y: float, options: OverlayOptions, screen_height: int,
               hidden: frozenset | set = frozenset(), show_hidden: bool = False, rects_out: list | None = None, icons_clear: bool = False) -> int:
    """
    Draws all dots, then the labels. Every label looks for a free place around its dot (right, left, above, below, the corners, then further
    away with a thin line to its dot), so that labels do not cover each other or other dots; a label is only left out if nothing is free.
    Important places (spawn, bosses) choose first. Returns how many labels were drawn.
    `icons_clear`: the overlay is part of the screen captures, so nothing may cover an icon that is read for "cleared": a wide ring
    around it instead of the dot, and no label on it.
    """
    unit = screen_height / BASE_UNIT_HEIGHT
    radius = options.dot_size * unit
    font = QFont(options.font_family or "Segoe UI", 1)
    font.setPixelSize(max(8, round(options.font_size * 1.35 * unit)))
    font.setBold(options.font_bold)
    painter.setFont(font)
    metrics = QFontMetricsF(font)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setOpacity(options.opacity)
    shown = []  # (poi, screen x, screen y, color)
    placed: list[QRectF] = []
    for poi in pois:
        category = poi.get("category", "other")
        if not category_shown(options, category):
            continue
        sx, sy = poi["x"] * scale + x, poi["y"] * scale + y
        color = QColor(options.colors.get(category) or CATEGORY_COLORS.get(category, "#ffffff"))
        if category == "night_circle":  # a bigger ring, not filled: the center of the circle where the night boss waits
            ring = max(10 * unit, 50 * scale)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(0, 0, 0, 200), max(4.0, 4.5 * unit)))
            painter.drawEllipse(QPointF(sx, sy), ring, ring)
            painter.setPen(QPen(color, max(2.0, 2.4 * unit)))
            painter.drawEllipse(QPointF(sx, sy), ring, ring)
            placed.append(QRectF(sx - 3, sy - 3, 6, 6))
            shown.append((poi, sx, sy, color))
            continue
        if icons_clear and can_be_cleared(poi):
            keep = (30 if "Rise" in poi.get("label", "") or category in DRAGONS else 15) * unit
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, max(1.0, 1.4 * unit)))
            painter.drawEllipse(QPointF(sx, sy), keep, keep)
            placed.append(QRectF(sx - keep, sy - keep, 2 * keep, 2 * keep))
            shown.append((poi, sx, sy, color))
            continue
        painter.setPen(QPen(QColor(0, 0, 0, 230), max(1.5, 1.8 * unit)))
        painter.setBrush(color)
        painter.drawEllipse(QPointF(sx, sy), radius, radius)
        placed.append(QRectF(sx - radius - 1, sy - radius - 1, 2 * radius + 2, 2 * radius + 2))  # labels stay off the dots
        shown.append((poi, sx, sy, color))
    if not options.show_labels:
        return 0
    rank = {name: i for i, name in enumerate(CATEGORY_PRIORITY)}
    shown.sort(key=lambda item: rank.get(item[0].get("category", "other"), len(rank)))
    gap = 3 * unit
    drawn = 0
    for poi, sx, sy, color in shown:
        category = poi.get("category", "other")
        levels = [options.label_level] + (["short"] if options.label_level == "full" else [])
        chosen = None
        for level in levels:  # a long label that fits nowhere falls back to the short one
            text = poi_text(category, poi.get("label", ""), level, options.overrides)
            if not text:
                break
            width, height = metrics.horizontalAdvance(text), metrics.height()
            reach = radius
            if icons_clear and can_be_cleared(poi):
                reach = (30 if "Rise" in poi.get("label", "") or category in DRAGONS else 15) * unit
            for lx, ly, step in _label_positions(sx, sy, reach, width, height, gap):
                rect = QRectF(lx, ly, width, height)
                if not any(rect.intersects(other) for other in placed):
                    chosen = (text, rect, step)
                    break
            if chosen:
                break
        if not chosen:
            continue
        text, rect, step = chosen
        key = poi_key(poi)
        if rects_out is not None:
            rects_out.append((rect, key))
        faded = key in hidden
        if faded and not show_hidden:  # the player took this label away: the dot stays, the text is gone
            placed.append(rect.adjusted(-2, -1, 2, 1))
            continue
        painter.setOpacity(options.opacity * (0.35 if faded else 1.0))
        placed.append(rect.adjusted(-2, -1, 2, 1))
        if step:  # a thin line from the dot to a label that had to move away
            nearest = QPointF(min(max(sx, rect.left()), rect.right()), min(max(sy, rect.top()), rect.bottom()))
            painter.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 170), max(1.0, 1.2 * unit)))
            painter.drawLine(QPointF(sx, sy), nearest)
        path = QPainterPath()
        path.addText(rect.left(), rect.top() + metrics.ascent(), font, text)
        painter.setPen(QPen(QColor(0, 0, 0, 235), max(2.5, 3.0 * unit), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)
        drawn += 1
    return drawn


class MapOverlay(QWidget):
    """Full-screen transparent window. Call set_placement() with the map position and set_pois() with the points to show."""

    def __init__(self, screen_size: tuple[int, int], options: OverlayOptions | None = None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.screen_size = screen_size
        self.options = options or OverlayOptions()
        self.in_captures = False  # shown in screenshots too (the player's choice)
        self.unseen = False  # True: out of screen captures, so dots may sit on the icons
        self.pois: list[dict] = []
        self.calibration = default_calibration(*screen_size)
        self.placement: tuple[float, float, float] | None = None  # (scale, x, y) from the tracker; None = use the calibration
        self.edit_mode = False
        self._drag_from: QPointF | None = None
        self.hidden: set[str] = set()  # keys of the labels the player took away
        self.click_mode = False
        self.on_label_click = None  # callback(key) in click mode
        self.label_rects: list[tuple[QRectF, str]] = []
        self.night_lines: list[tuple[str, str]] = []  # white text next to the Nightlord icon of the game's map screen
        self.matchups: list[tuple[str, str, list[str]]] = []  # (title, color, icon files): Nightlord weak / resist / immune
        self._icons: dict[str, QPixmap] = {}
        self.debug: dict | None = None  # {"rects": [(name, (x0, y0, x1, y1), "#rrggbb")], "frame": (x, y, w, h) | None, "text": str}
        self.resize(*screen_size)
        self.move(0, 0)
        self.set_locked(True)

    # ---- state ---------------------------------------------------------------------------------------------------------------------
    def current(self) -> tuple[float, float, float]:
        return self.placement or (self.calibration["scale"], self.calibration["x"], self.calibration["y"])

    def set_pois(self, pois: list[dict]) -> None:
        self.pois = pois
        self.update()

    def set_placement(self, placement: tuple[float, float, float] | None) -> None:
        if placement != self.placement:
            self.placement = placement
            self.update()

    def set_night_lines(self, lines: list[tuple[str, str]]) -> None:
        if lines != self.night_lines:
            self.night_lines = lines
            self.update()

    def set_matchups(self, rows: list[tuple[str, str, list[str]]]) -> None:
        if rows != self.matchups:
            self.matchups = rows
            self.update()

    def set_debug(self, debug: dict | None) -> None:
        if debug != self.debug:
            self.debug = debug
            self.update()

    def set_in_captures(self, on: bool) -> None:
        if on != self.in_captures:
            self.in_captures = on
            self._update_capture()
            self.update()

    def _update_capture(self) -> None:
        unseen = hide_from_capture(self, not self.in_captures)
        if unseen != self.unseen:
            self.unseen = unseen
            diag.log("map", f"overlay hidden from screen captures: {'yes' if unseen else 'no'}")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._update_capture()  # again every time: changing window flags makes a new window

    def set_options(self, options: OverlayOptions) -> None:
        self.options = options
        self.update()

    def set_locked(self, locked: bool) -> None:
        """Locked: clicks pass through to the game. Unlocked (edit mode): the overlay takes the mouse so it can be moved and resized."""
        self.edit_mode = not locked
        self._update_input()

    def set_click_mode(self, on: bool) -> None:
        """Click mode: the overlay takes the mouse, so that a click on a label takes it away (or brings it back)."""
        self.click_mode = on
        self._update_input()

    def set_hidden(self, hidden: set[str]) -> None:
        if hidden != self.hidden:
            self.hidden = set(hidden)
            self.update()

    def label_at(self, x: float, y: float) -> str | None:
        point = QPointF(x, y)
        for rect, key in self.label_rects:
            if rect.adjusted(-4, -3, 4, 3).contains(point):
                return key
        return None

    def _update_input(self) -> None:
        passthrough = not (self.edit_mode or self.click_mode)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, passthrough)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, passthrough)
        if self.isVisible():
            self.show()  # changing window flags hides the window
        self.update()

    def nudge(self, dx: float = 0, dy: float = 0, zoom: float = 1.0) -> None:
        scale, x, y = self.current()
        new_scale = max(min_scale(self.screen_size[1]) * 0.5, scale * zoom)
        # Zoom around the middle of the map panel so the dots stay roughly in place
        cx, cy = self.screen_size[0] * 0.64, self.screen_size[1] * 0.5
        x, y = cx - (cx - x) * new_scale / scale + dx, cy - (cy - y) * new_scale / scale + dy
        self.calibration = {"scale": new_scale, "x": x, "y": y}
        self.placement = None
        self.update()

    def reset_calibration(self) -> None:
        self.calibration = default_calibration(*self.screen_size)
        self.update()

    # ---- editing with the mouse ----------------------------------------------------------------------------------------------------
    def mousePressEvent(self, event):
        if self.click_mode and not self.edit_mode:
            key = self.label_at(event.position().x(), event.position().y())
            if key is not None and self.on_label_click:
                self.on_label_click(key)
            return
        if self.edit_mode:
            self._drag_from = event.position()

    def mouseMoveEvent(self, event):
        if self.edit_mode and self._drag_from is not None:
            delta = event.position() - self._drag_from
            self._drag_from = event.position()
            self.nudge(delta.x(), delta.y())

    def mouseReleaseEvent(self, event):
        self._drag_from = None

    def wheelEvent(self, event):
        if self.edit_mode:
            self.nudge(zoom=1.01 if event.angleDelta().y() > 0 else 1 / 1.01)

    # ---- drawing -------------------------------------------------------------------------------------------------------------------
    def _outlined(self, painter: QPainter, x: float, y: float, font: QFont, text: str, color: str, unit: float) -> None:
        path = QPainterPath()
        path.addText(x, y, font, text)
        painter.setPen(QPen(QColor(0, 0, 0, 235), max(2.5, 3.0 * unit), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPath(path)

    def _paint_night_lines(self, painter: QPainter) -> None:
        """
        At the bottom of the game's map panel: beside the Nightlord icon what the Nightlord is weak to, resists and ignores (icons);
        against the right margin the recognition status, Nightlord, map and the two Night bosses.
        """
        width, height = self.screen_size
        unit = height / BASE_UNIT_HEIGHT
        font = QFont(self.options.font_family or "Segoe UI", 1)
        font.setPixelSize(max(10, round(self.options.font_size * 1.5 * unit)))
        font.setBold(self.options.font_bold)
        metrics = QFontMetricsF(font)
        origin = (width - 1920 * unit) / 2  # the game is 16:9 in the middle of a wider screen
        left = origin + 1255 * unit  # right of the Nightlord icon (the panel is at 1090..1835 on 1080p)
        right = origin + 1822 * unit
        top = 805 * unit
        painter.setOpacity(1.0)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        size, row = 26 * unit, 30 * unit
        label_width = max((metrics.horizontalAdvance(title) for title, _, _ in self.matchups), default=0) + 8 * unit
        used = left
        for i, (title, color, icons) in enumerate(self.matchups):
            y = top + i * row
            self._outlined(painter, left, y + size / 2 + metrics.capHeight() / 2, font, title, color, unit)
            for n, name in enumerate(icons):
                picture = self._icons.setdefault(name, QPixmap(name))
                x = left + label_width + n * (size + 2 * unit)
                painter.drawPixmap(QRectF(x, y, size, size), picture, QRectF(picture.rect()))
                used = max(used, x + size)

        for i, (line, color) in enumerate(self.night_lines):
            fitted, line_width = QFont(font), metrics.horizontalAdvance(line)
            room = right - used - 12 * unit
            if line_width > room:  # a long boss name gets smaller rather than running into the icons
                fitted.setPixelSize(max(9, int(font.pixelSize() * room / line_width)))
                line_width = QFontMetricsF(fitted).horizontalAdvance(line)
            self._outlined(painter, right - line_width, top + i * metrics.height() * 1.15 + metrics.ascent(), fitted, line, color, unit)

    def _paint_debug(self, painter: QPainter) -> None:
        """Debug view: the places that are read, where the tracker thinks the map is, and what the detection says."""
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setFont(QFont("Segoe UI", 10))
        for name, (x0, y0, x1, y1), color in self.debug.get("rects", []):
            painter.setPen(QPen(QColor(color), 2))
            painter.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
            painter.drawText(QPointF(x0 + 4, y0 + 14), name)
        frame = self.debug.get("frame")
        if frame:
            painter.setPen(QPen(QColor("#3ddc84"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(*frame))
        text = self.debug.get("text", "")
        if text:
            lines = text.split("\n")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 190))
            painter.drawRect(QRectF(20, 60, 430, 18 * len(lines) + 12))
            painter.setPen(QColor("#ffffff"))
            for i, line in enumerate(lines):
                painter.drawText(QPointF(30, 80 + 18 * i), line)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)  # no background at all
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        scale, x, y = self.current()
        self.label_rects = []
        paint_pois(painter, self.pois, scale, x, y, self.options, self.screen_size[1], self.hidden, self.click_mode, self.label_rects, not self.unseen)
        if self.click_mode:
            painter.setOpacity(1.0)
            painter.setFont(QFont(self.options.font_family or "Segoe UI", 12))
            painter.setPen(QColor(255, 255, 255, 230))
            painter.drawText(20, 30, "Click mode: click a label to take it away or bring it back. Press the hotkey again to go on playing.")
        if self.night_lines and self.options.show_labels:
            self._paint_night_lines(painter)
        if self.debug:
            self._paint_debug(painter)
        if self.edit_mode:  # a thin frame so the player can see the window while editing; it never shows in locked mode
            painter.setOpacity(1.0)
            painter.setPen(QPen(QColor(255, 255, 255, 140), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
            painter.setFont(QFont("Segoe UI", 12))
            painter.setPen(QColor(255, 255, 255, 220))
            painter.drawText(20, 30, "Edit mode: drag to move, wheel to resize. Lock when the dots sit on the game icons.")
        painter.end()
