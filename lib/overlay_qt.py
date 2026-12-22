"""
The map overlay: a transparent window over the game that draws only dots and labels (no map image, no background).

Locked mode: clicks go through to the game. Edit mode: drag to move, mouse wheel to resize, to line the dots up by hand.
`paint_pois` draws without needing a window, so it can also be rendered onto screenshots (tests, previews).
"""

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from lib.labels import CATEGORY_COLORS, poi_text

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


def paint_pois(painter: QPainter, pois: list[dict], scale: float, x: float, y: float, options: OverlayOptions, screen_height: int) -> int:
    """Draws all dots and labels. Returns how many labels were drawn. Labels that would cover another label are skipped."""
    unit = screen_height / BASE_UNIT_HEIGHT
    radius = options.dot_size * unit
    font = QFont("Segoe UI", 1)
    font.setPixelSize(max(8, round(options.font_size * 1.35 * unit)))
    font.setBold(True)
    painter.setFont(font)
    metrics = QFontMetricsF(font)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setOpacity(options.opacity)
    placed: list[QRectF] = []
    drawn = 0
    for poi in pois:
        category = poi.get("category", "other")
        if not category_shown(options, category):
            continue
        sx, sy = poi["x"] * scale + x, poi["y"] * scale + y
        color = QColor(options.colors.get(category) or CATEGORY_COLORS.get(category, "#ffffff"))
        painter.setPen(QPen(QColor(0, 0, 0, 230), max(1.5, 1.8 * unit)))
        painter.setBrush(color)
        painter.drawEllipse(QPointF(sx, sy), radius, radius)
        if not options.show_labels:
            continue
        text = poi_text(category, poi.get("label", ""), options.label_level, options.overrides)
        if not text:
            continue
        width, height = metrics.horizontalAdvance(text), metrics.height()
        rect = QRectF(sx + radius + 3 * unit, sy - height / 2, width, height)
        if any(rect.intersects(other) for other in placed):
            rect.moveLeft(sx - radius - 3 * unit - width)  # try the left side
            if any(rect.intersects(other) for other in placed):
                continue
        placed.append(rect.adjusted(-2, -1, 2, 1))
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
        self.pois: list[dict] = []
        self.calibration = default_calibration(*screen_size)
        self.placement: tuple[float, float, float] | None = None  # (scale, x, y) from the tracker; None = use the calibration
        self.edit_mode = False
        self._drag_from: QPointF | None = None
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

    def set_options(self, options: OverlayOptions) -> None:
        self.options = options
        self.update()

    def set_locked(self, locked: bool) -> None:
        """Locked: clicks pass through to the game. Unlocked (edit mode): the overlay takes the mouse so it can be moved and resized."""
        self.edit_mode = not locked
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, locked)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, locked)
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
    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)  # no background at all
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        scale, x, y = self.current()
        paint_pois(painter, self.pois, scale, x, y, self.options, self.screen_size[1])
        if self.edit_mode:  # a thin frame so the player can see the window while editing; it never shows in locked mode
            painter.setOpacity(1.0)
            painter.setPen(QPen(QColor(255, 255, 255, 140), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
            painter.setFont(QFont("Segoe UI", 12))
            painter.setPen(QColor(255, 255, 255, 220))
            painter.drawText(20, 30, "Edit mode: drag to move, wheel to resize. Lock when the dots sit on the game icons.")
        painter.end()
