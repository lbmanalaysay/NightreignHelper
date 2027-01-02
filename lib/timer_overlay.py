"""The timer window: always on top, small, can be moved and resized (Edit position), clicks go through to the game otherwise."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

BASE_W, BASE_H = 330, 120
MIN_SCALE, MAX_SCALE = 0.25, 4.0
HANDLE = 22  # size of the grab corner (screen pixels) in edit mode


def click_through(widget: QWidget, on: bool) -> None:
    """Mouse clicks go through the window to the game (Windows: WS_EX_TRANSPARENT; elsewhere the Qt flag)."""
    try:
        from ctypes import windll

        hwnd = int(widget.winId())
        style = windll.user32.GetWindowLongW(hwnd, -20)
        style = (style | 0x20 | 0x80000) if on else (style & ~0x20)
        windll.user32.SetWindowLongW(hwnd, -20, style)
    except Exception:
        widget.setWindowFlag(Qt.WindowType.WindowTransparentForInput, on)
        if widget.isVisible():
            widget.show()


def hide_from_capture(widget: QWidget, hide: bool) -> bool:
    """
    Keeps a window of ours out of screen captures (it stays on the monitor), so that the helper never reads its own dots and labels.
    True when it is out of them. Needs Windows 10 2004; older versions would capture a black window instead, so they are left alone.
    """
    try:
        from ctypes import windll
        from sys import getwindowsversion

        if getwindowsversion().build < 19041:
            return False
        done = windll.user32.SetWindowDisplayAffinity(int(widget.winId()), 0x11 if hide else 0)  # 0x11: WDA_EXCLUDEFROMCAPTURE
        return bool(done) and hide
    except (ImportError, AttributeError, OSError):
        return False


class TimerOverlay(QWidget):
    def __init__(self, timer):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.timer = timer
        self.data = timer.view()
        self.editing = False
        self._drag: QPointF | None = None
        self._resizing = False
        self.in_captures = bool(timer.feature.settings.get("show_in_captures", False))
        self.setMouseTracking(True)
        self._apply_geometry()
        self.set_editing(False)

    def _screen_size(self) -> tuple[int, int]:
        size = self.timer.feature.screen_size
        return int(size[0]), int(size[1])

    def _apply_geometry(self) -> None:
        s = self.timer.settings
        scale = max(MIN_SCALE, min(MAX_SCALE, float(s["scale"])))
        width, height = int(BASE_W * scale), int(BASE_H * scale)
        self.resize(width, height)
        screen_w, screen_h = self._screen_size()
        x = s["x"] if s["x"] is not None else screen_w - width - 24  # default: bottom right corner
        y = s["y"] if s["y"] is not None else screen_h - height - 24
        self.move(int(max(0, min(screen_w - width, x))), int(max(0, min(screen_h - 20, y))))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        click_through(self, not self.editing)
        hide_from_capture(self, not self.in_captures)

    def set_in_captures(self, on: bool) -> None:
        if on != self.in_captures:
            self.in_captures = on
            hide_from_capture(self, not on)

    def set_view(self, data: dict) -> None:
        if data != self.data:
            self.data = data
            self.update()

    def set_editing(self, on: bool) -> None:
        self.editing = on
        click_through(self, not on)
        self.unsetCursor()
        self.update()

    def paintEvent(self, _event) -> None:
        s = self.timer.settings
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = self.width() / BASE_W
        d = self.data
        color = QColor(d["color"])
        back = QColor(10, 12, 18, int(255 * s["opacity"] / 100))
        if d.get("compact") and not self.editing:  # no countdown yet: only a small line saying what it is waiting for
            font = QFont("Segoe UI")
            font.setBold(True)
            font.setPixelSize(max(8, int(14 * k)))
            p.setFont(font)
            width = min(self.width() - 4, p.fontMetrics().horizontalAdvance(d["status"]) + 24 * k)
            pill = QRectF(self.width() - 2 - width, self.height() - 2 - 28 * k, width, 28 * k)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(back)
            p.drawRoundedRect(pill, 8 * k, 8 * k)
            p.setPen(QColor("#c9d1e0"))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, d["status"])
            return
        if d["color"] != "#ffffff":  # a warning: the frame takes its color (there is no frame otherwise)
            p.setPen(QPen(color, 3 * k))
        else:
            p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 10 * k, 10 * k)
        font = QFont("Segoe UI")
        font.setBold(True)
        p.setPen(QColor("#c9d1e0"))
        font.setPixelSize(max(8, int(14 * k)))
        p.setFont(font)
        if not d["label"]:  # while a day runs, the day is part of the big text on the right
            p.drawText(QRectF(12 * k, 6 * k, self.width() - 24 * k, 22 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d["status"])
        p.setPen(color)
        font.setPixelSize(max(10, int(52 * k)))
        p.setFont(font)
        p.drawText(QRectF(12 * k, 26 * k, 150 * k, 62 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d["main"])
        font.setPixelSize(max(9, int(21 * k)))
        p.setFont(font)
        p.setPen(QColor("#e8ecf5"))
        # two lines of the same size: "Day 1 - Ring 1" and "Open" or "Closing"
        p.drawText(QRectF(162 * k, 12 * k, 164 * k, 74 * k), Qt.AlignmentFlag.AlignCenter, d["label"])
        font.setBold(False)
        font.setPixelSize(max(8, int(12 * k)))
        p.setFont(font)
        p.setPen(QColor("#9fb0cf"))
        lines = " · ".join(x for x in (d["clock"],) if x)
        p.drawText(QRectF(12 * k, 88 * k, self.width() - 24 * k, 15 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d["event"] or lines)
        if d["event"] and lines:
            p.drawText(QRectF(12 * k, 102 * k, self.width() - 24 * k, 15 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lines)
        if self.editing:
            p.setPen(QPen(QColor("#4da3ff"), 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(1, 1, self.width() - 2, self.height() - 2))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#4da3ff"))
            w, h = self.width(), self.height()
            p.drawPolygon([QPointF(w - HANDLE, h), QPointF(w, h), QPointF(w, h - HANDLE)])  # the grab corner

    def _on_handle(self, pos) -> bool:
        return pos.x() >= self.width() - HANDLE * 1.4 and pos.y() >= self.height() - HANDLE * 1.4

    def mousePressEvent(self, event) -> None:
        if not self.editing:
            return
        if self._on_handle(event.position()):
            self._resizing = True
        else:
            self._drag = event.globalPosition() - QPointF(self.pos())

    def mouseMoveEvent(self, event) -> None:
        if not self.editing:
            return
        if self._resizing:  # drag the corner: the window grows or shrinks, keeping its shape
            width = max(BASE_W * MIN_SCALE, min(BASE_W * MAX_SCALE, event.position().x()))
            self.timer.settings["scale"] = round(width / BASE_W, 3)
            self._apply_geometry_keep_corner()
            self.update()
        elif self._drag is not None:
            at = event.globalPosition() - self._drag
            self.move(int(at.x()), int(at.y()))
        else:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._on_handle(event.position()) else Qt.CursorShape.SizeAllCursor)

    def _apply_geometry_keep_corner(self) -> None:
        s = self.timer.settings
        scale = max(MIN_SCALE, min(MAX_SCALE, float(s["scale"])))
        self.resize(int(BASE_W * scale), int(BASE_H * scale))

    def mouseReleaseEvent(self, _event) -> None:
        if self.editing and (self._drag is not None or self._resizing):
            self._drag, self._resizing = None, False
            self.timer.settings["x"], self.timer.settings["y"] = self.x(), self.y()
            self.timer.feature.save()
