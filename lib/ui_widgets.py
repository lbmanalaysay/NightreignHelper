"""Small reusable pieces of the modern interface: theme, animated toggle switch, collapsible section, slider and bind rows."""

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractButton, QSizeGrip, QComboBox, QFontComboBox, QFrame, QHBoxLayout, QLabel, QSlider, QToolButton, QVBoxLayout, QWidget, QSpinBox

BG = "#11141b"
CARD = "#1a1f2a"
CARD_HOVER = "#222939"
TEXT = "#e8ecf3"
MUTED = "#8a93a6"
ACCENT = "#4fd1c5"
DANGER = "#ef5b5b"

_BASE = f"""
QWidget {{ background: {BG}; color: {TEXT}; font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 13px; }}
QLabel[muted="true"] {{ color: {MUTED}; font-size: 12px; }}
QLabel[title="true"] {{ font-size: 18px; font-weight: 700; }}
QFrame[card="true"] {{ background: {CARD}; border-radius: 12px; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: #2c3550; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {CARD_HOVER}; color: {TEXT}; border: none; padding: 4px; }}
QFrame[card="true"] QWidget, QFrame[card="true"] QLabel, QFrame[card="true"] QCheckBox {{ background: transparent; }}
"""

# Rules for the controls, written twice: once for the plain window and once inside cards (where the rule above would otherwise hide them)
_CONTROLS = f"""
QPushButton {{ background: {CARD_HOVER}; color: {TEXT}; border: none; border-radius: 8px; padding: 7px 12px; font-weight: 600; }}
QPushButton:hover {{ background: #2c3550; }}
QPushButton[accent="true"] {{ background: {ACCENT}; color: #08201e; }}
QPushButton[accent="true"]:hover {{ background: #6fe0d5; }}
QPushButton[danger="true"] {{ background: #3a1e24; color: #ff9a9a; }}
QPushButton[danger="true"]:hover {{ background: #4d262e; }}
QPushButton:disabled {{ background: #1c212d; color: #566074; }}
QComboBox {{ background: {CARD_HOVER}; color: {TEXT}; border: none; border-radius: 8px; padding: 6px 10px; min-height: 20px; }}
QComboBox QAbstractItemView {{ background: {CARD_HOVER}; color: {TEXT}; selection-background-color: {ACCENT}; selection-color: #08201e; border: none; outline: none; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QSlider::groove:horizontal {{ height: 4px; background: #2c3550; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QListWidget {{ background: {CARD}; color: {TEXT}; border: none; border-radius: 8px; padding: 4px; outline: none; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; background: transparent; }}
QListWidget::item:hover {{ background: {CARD_HOVER}; }}
QListWidget::item:selected {{ background: {ACCENT}; color: #08201e; }}
"""


def _inside_cards(rules: str) -> str:
    out = []
    for block in rules.strip().splitlines():
        selector, _, rest = block.partition(" {")
        out.append(f'QFrame[card="true"] {selector} {{' + rest)
    return "\n".join(out)


STYLE = _BASE + _CONTROLS + _inside_cards(_CONTROLS)


class NoScrollComboBox(QComboBox):
    """A drop-down that the mouse wheel does not change: the wheel scrolls the window instead."""

    def wheelEvent(self, event):
        event.ignore()


class NoScrollFontComboBox(QFontComboBox):
    """The list of the fonts installed on the computer; the mouse wheel does not change it."""

    def wheelEvent(self, event):
        event.ignore()


class NoScrollSpinBox(QSpinBox):
    """A number box that the mouse wheel does not change."""

    def wheelEvent(self, event):
        event.ignore()


class NoScrollSlider(QSlider):
    def wheelEvent(self, event):
        event.ignore()


def muted(label: QLabel) -> QLabel:
    label.setProperty("muted", True)
    label.setWordWrap(True)
    return label


class ToggleSwitch(QAbstractButton):
    """An on/off switch whose knob slides (animated)."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(44, 24)
        self._offset = 1.0 if checked else 0.0
        self._animation = QPropertyAnimation(self, b"offset", self)
        self._animation.setDuration(140)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool) -> None:
        self._animation.stop()
        self._animation.setEndValue(1.0 if on else 0.0)
        self._animation.start()

    def set_checked_silently(self, on: bool) -> None:
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._offset = 1.0 if on else 0.0
        self.update()

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        off, on = QColor("#38415a"), QColor(ACCENT)
        t = self._offset
        track = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t), int(off.blue() + (on.blue() - off.blue()) * t))
        if not self.isEnabled():
            track.setAlpha(110)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0, 2, 44, 20), 10, 10)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(2 + 20 * t, 3, 18, 18))


class ToggleRow(QWidget):
    changed = Signal(bool)

    def __init__(self, text: str, hint: str = "", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        labels = QVBoxLayout()
        labels.setSpacing(0)
        self.label = QLabel(text)
        labels.addWidget(self.label)
        if hint:
            hint_label = muted(QLabel(hint))
            hint_label.setWordWrap(True)
            labels.addWidget(hint_label)
        layout.addLayout(labels, 1)
        self.switch = ToggleSwitch()
        layout.addWidget(self.switch)
        self.switch.toggled.connect(self.changed.emit)
        self.setToolTip(hint)

    def set_value(self, on: bool) -> None:
        if self.switch.isChecked() != on:
            self.switch.set_checked_silently(on)


class SliderRow(QWidget):
    changed = Signal(int)

    def __init__(self, text: str, low: int, high: int, suffix: str = "", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        self.suffix = suffix
        layout.addWidget(QLabel(text), 2)
        self.slider = NoScrollSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(low, high)
        layout.addWidget(self.slider, 3)
        self.value_label = muted(QLabel(""))
        self.value_label.setMinimumWidth(40)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.value_label)
        self.slider.valueChanged.connect(self._moved)
        self.slider.sliderReleased.connect(lambda: self.changed.emit(self.slider.value()))
        self.slider.valueChanged.connect(lambda v: None if self.slider.isSliderDown() else self.changed.emit(v))

    def _moved(self, value: int) -> None:
        self.value_label.setText(f"{value}{self.suffix}")

    def set_value(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self._moved(value)


class Section(QFrame):
    """A card with a title that expands and collapses with a short animation."""

    def __init__(self, title: str, expanded: bool = True, parent=None):
        super().__init__(parent)
        self.setProperty("card", True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 10)
        outer.setSpacing(4)
        self.header = QToolButton()
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setStyleSheet("QToolButton { border: none; font-size: 14px; font-weight: 700; text-align: left; padding: 4px 0; background: transparent; }")
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setSizePolicy(self.header.sizePolicy().horizontalPolicy(), self.header.sizePolicy().verticalPolicy())
        outer.addWidget(self.header)
        self.summary = QWidget()  # always visible, also when the section is collapsed
        self.summary_layout = QVBoxLayout(self.summary)
        self.summary_layout.setContentsMargins(0, 0, 0, 0)
        self.summary_layout.setSpacing(6)
        outer.addWidget(self.summary)
        self.summary.setVisible(False)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(6)
        outer.addWidget(self.body)
        self.body.setMaximumHeight(16777215 if expanded else 0)
        self._animation = QPropertyAnimation(self.body, b"maximumHeight", self)
        self._animation.setDuration(180)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._animation.finished.connect(self._finished)
        self.header.toggled.connect(self._toggle)

    def add_summary(self, widget: QWidget) -> QWidget:
        self.summary_layout.addWidget(widget)
        self.summary.setVisible(True)
        return widget

    def add(self, widget: QWidget) -> QWidget:
        self.body_layout.addWidget(widget)
        return widget

    def _toggle(self, on: bool) -> None:
        self.header.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self._animation.stop()
        height = self.body.sizeHint().height()
        self._animation.setStartValue(self.body.height() if self.body.height() else 0)
        self._animation.setEndValue(height if on else 0)
        self._animation.start()

    def _finished(self) -> None:
        if self.header.isChecked():
            self.body.setMaximumHeight(16777215)  # free again, so the content can change height


class TitleBar(QWidget):
    """The window's own title bar (the system one is switched off): drag to move, minimize and close buttons."""

    def __init__(self, window: QWidget, title: str, closeable: bool = True):
        super().__init__()
        self.host_window = window
        self.setFixedHeight(36)
        self.setObjectName("titlebar")
        self.setStyleSheet(
            "#titlebar { background: #0c0f15; border-bottom: 1px solid #232a3a; }"
            "QToolButton { border: none; background: transparent; color: #aab3c5; font-size: 15px; padding: 0 14px; }"
            "QToolButton:hover { background: #1e2535; color: white; }"
            "QToolButton#closebtn:hover { background: #c0392b; color: white; }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 0, 0)
        row.setSpacing(0)
        label = QLabel(title)
        label.setStyleSheet("font-weight: 700; font-size: 13px; background: transparent;")
        row.addWidget(label, 1)
        minimize = QToolButton()
        minimize.setText("–")
        minimize.clicked.connect(window.showMinimized)
        row.addWidget(minimize)
        if closeable:
            close = QToolButton()
            close.setObjectName("closebtn")
            close.setText("✕")
            close.clicked.connect(window.close)
            row.addWidget(close)
        for button in self.findChildren(QToolButton):
            button.setFixedHeight(36)
            button.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.host_window.windowHandle() is not None:
            self.host_window.windowHandle().startSystemMove()


def shrinkable(root: QWidget) -> None:
    """Lets buttons, drop-downs and check boxes get narrower than their text wants, so the window can be made small without cutting content."""
    from PySide6.QtWidgets import QCheckBox, QPushButton, QSizePolicy

    for w in root.findChildren(QComboBox):
        w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(6)
    for w in root.findChildren(QPushButton) + root.findChildren(QCheckBox) + root.findChildren(QSpinBox):
        if w.minimumWidth() != w.maximumWidth():  # (a button with a fixed width stays as it is)
            w.setSizePolicy(QSizePolicy.Policy.Ignored if isinstance(w, QPushButton) else QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            if isinstance(w, QPushButton):
                w.setMinimumWidth(w.minimumWidth() or 36)


class EdgeResizer(QWidget):
    """Lets a frameless window be resized from any edge or corner (the system does the resizing)."""

    MARGIN = 7

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.window_ = window
        window.setMouseTracking(True)
        from PySide6.QtWidgets import QApplication

        QApplication.instance().installEventFilter(self)

    def _edges(self, global_pos):
        w = self.window_
        p = w.mapFromGlobal(global_pos.toPoint())
        m = self.MARGIN
        edges = Qt.Edge(0)
        if p.x() <= m:
            edges |= Qt.Edge.LeftEdge
        if p.x() >= w.width() - m:
            edges |= Qt.Edge.RightEdge
        if p.y() <= m:
            edges |= Qt.Edge.TopEdge
        if p.y() >= w.height() - m:
            edges |= Qt.Edge.BottomEdge
        return edges

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent

        w = self.window_
        try:
            if not w.isVisible() or not isinstance(obj, QWidget) or obj.window() is not w:
                return False
        except RuntimeError:  # the window is gone
            return False
        kind = event.type()
        if kind not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
            return False
        edges = self._edges(event.globalPosition())
        if kind == QEvent.Type.MouseMove:
            if edges == Qt.Edge(0):
                w.unsetCursor()
            elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
                w.setCursor(Qt.CursorShape.SizeHorCursor)
            elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
                w.setCursor(Qt.CursorShape.SizeVerCursor)
            elif edges in (Qt.Edge.LeftEdge | Qt.Edge.BottomEdge, Qt.Edge.RightEdge | Qt.Edge.TopEdge):
                w.setCursor(Qt.CursorShape.SizeBDiagCursor)
            else:
                w.setCursor(Qt.CursorShape.SizeFDiagCursor)
            return False
        if edges != Qt.Edge(0) and event.button() == Qt.MouseButton.LeftButton:
            handle = w.windowHandle()
            if handle is not None:
                handle.startSystemResize(edges)
                return True
        return False


def make_frameless(window: QWidget, title: str, layout: QVBoxLayout) -> None:
    """Switches the system title bar off and puts our own on top of `layout` (the window's main vertical layout), with a grip to resize."""
    window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    window.setStyleSheet(window.styleSheet() + f"\n{window.__class__.__name__} {{ border: 1px solid #232a3a; }}")
    layout.insertWidget(0, TitleBar(window, title))
    grip = QSizeGrip(window)
    grip.setFixedSize(16, 16)
    layout.addWidget(grip, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
    window._edge_resizer = EdgeResizer(window)
