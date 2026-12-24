"""The timer window: always on top, small, can be moved and resized (Edit position), clicks go through to the game otherwise."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

BASE_W, BASE_H = 300, 120


class TimerOverlay(QWidget):
    def __init__(self, timer):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.timer = timer
        self.data = timer.view()
        self.editing = False
        self._drag: QPointF | None = None
        self._apply_geometry()
        self.set_editing(False)

    def _apply_geometry(self) -> None:
        s = self.timer.settings
        scale = max(0.5, min(4.0, float(s["scale"])))
        self.resize(int(BASE_W * scale), int(BASE_H * scale))
        self.move(int(s["x"]), int(s["y"]))

    def set_view(self, data: dict) -> None:
        if data != self.data:
            self.data = data
            self.update()

    def set_editing(self, on: bool) -> None:
        self.editing = on
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not on)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not on)
        if self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, _event) -> None:
        s = self.timer.settings
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = self.width() / BASE_W
        d = self.data
        color = QColor(d["color"])
        back = QColor(10, 12, 18, int(255 * s["opacity"] / 100))
        p.setPen(QPen(color if d["color"] != "#ffffff" else QColor(255, 255, 255, 60), 2 * k))
        p.setBrush(back)
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 10 * k, 10 * k)
        font = QFont("Segoe UI")
        font.setBold(True)
        p.setPen(QColor("#c9d1e0"))
        font.setPixelSize(max(8, int(14 * k)))
        p.setFont(font)
        p.drawText(QRectF(12 * k, 6 * k, self.width() - 24 * k, 22 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d["status"])
        p.setPen(color)
        font.setPixelSize(max(10, int(52 * k)))
        p.setFont(font)
        p.drawText(QRectF(12 * k, 26 * k, 150 * k, 62 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d["main"])
        font.setPixelSize(max(8, int(14 * k)))
        p.setFont(font)
        p.setPen(QColor("#e8ecf5"))
        p.drawText(QRectF(165 * k, 30 * k, 128 * k, 56 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, d["label"])
        font.setBold(False)
        font.setPixelSize(max(8, int(12 * k)))
        p.setFont(font)
        p.setPen(QColor("#9fb0cf"))
        lines = " · ".join(x for x in (d["clock"],) if x)
        p.drawText(QRectF(12 * k, 88 * k, self.width() - 24 * k, 15 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d["event"] or lines)
        if d["event"] and lines:
            p.drawText(QRectF(12 * k, 102 * k, self.width() - 24 * k, 15 * k), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lines)
        if self.editing:
            p.setPen(QPen(QColor("#4da3ff"), 2 * k, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(1, 1, self.width() - 2, self.height() - 2))

    def mousePressEvent(self, event) -> None:
        if self.editing:
            self._drag = event.globalPosition() - QPointF(self.pos())

    def mouseMoveEvent(self, event) -> None:
        if self.editing and self._drag is not None:
            at = event.globalPosition() - self._drag
            self.move(int(at.x()), int(at.y()))

    def mouseReleaseEvent(self, _event) -> None:
        if self.editing and self._drag is not None:
            self._drag = None
            self.timer.settings["x"], self.timer.settings["y"] = self.x(), self.y()
            self.timer.feature.save()

    def wheelEvent(self, event) -> None:
        if self.editing:
            s = self.timer.settings
            s["scale"] = round(max(0.5, min(4.0, s["scale"] * (1.08 if event.angleDelta().y() > 0 else 1 / 1.08))), 3)
            self._apply_geometry()
            self.timer.feature.save()
            self.update()
