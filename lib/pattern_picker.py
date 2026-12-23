"""
"Find pattern" window: click places on the map and say what the game shows there; the patterns that do not match disappear.
Highlighted rings are the places where the remaining patterns differ the most, so those are the best places to look at first.
"""

from os import path

import cv2
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from lib.labels import CATEGORY_COLORS, nightlord_label, poi_text
from lib.map_view import ANY, NOTHING, POI_RADIUS, SEED_FIELDS, apply_constraints, filter_seeds, informative_places, labels_at, options_for
from lib.poi_icons import PoiIcons
from lib.ui_widgets import ACCENT, BG, STYLE, muted

MAP_SIZE = 1536


def load_map_image(maps_path: str, map_id: str) -> QImage | None:
    image = cv2.imread(path.join(maps_path, f"{map_id}.webp"))  # opencv reads webp itself, so no Qt image plugin is needed
    if image is None:
        return None
    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    height, width = image.shape[:2]
    return QImage(image.data, width, height, 3 * width, QImage.Format.Format_RGB888).copy()


def load_icon(file_path: str) -> QIcon | None:
    image = cv2.imread(file_path, cv2.IMREAD_UNCHANGED)
    if image is None or image.ndim != 3 or image.shape[2] != 4:
        return None
    rgba = cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA)
    height, width = rgba.shape[:2]
    return QIcon(QPixmap.fromImage(QImage(rgba.data, width, height, 4 * width, QImage.Format.Format_RGBA8888).copy()))


def circle_icon(color: str, ring: bool = False) -> QIcon:
    pixmap = QPixmap(28, 28)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 3 if ring else 1))
    painter.setBrush(Qt.BrushStyle.NoBrush if ring else QColor(color))
    painter.drawEllipse(5, 5, 18, 18)
    painter.end()
    return QIcon(pixmap)


FIELDS_SHOWN = ("map", "nightlord", "spawn")  # what the game shows at the start; events and night bosses only happen later


class MapCanvas(QWidget):
    def __init__(self, feature, on_place):
        super().__init__()
        self.feature = feature
        self.on_place = on_place
        self.image: QImage | None = None
        self.image_id = ""
        self.places: list[tuple[float, float, int]] = []
        self.selected: tuple[float, float] | None = None
        self.setMinimumSize(520, 520)
        self.setMouseTracking(True)

    def set_map(self, map_id: str) -> None:
        if map_id != self.image_id:
            self.image_id = map_id
            self.image = load_map_image(self.feature.maps_path, map_id) if map_id else None
        self.update()

    def _rect(self) -> QRectF:
        side = min(self.width(), self.height())
        return QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

    def _to_screen(self, x: float, y: float) -> QPointF:
        r = self._rect()
        return QPointF(r.left() + x / MAP_SIZE * r.width(), r.top() + y / MAP_SIZE * r.height())

    def _to_map(self, p: QPointF) -> tuple[float, float]:
        r = self._rect()
        return (p.x() - r.left()) / r.width() * MAP_SIZE, (p.y() - r.top()) / r.height() * MAP_SIZE

    def mousePressEvent(self, event):
        if self.image is None:
            return
        x, y = self._to_map(event.position())
        if not (0 <= x <= MAP_SIZE and 0 <= y <= MAP_SIZE):
            return
        # Only the circled places can be chosen: those are where the remaining patterns differ
        choices = [p for p in self.places if p[2] > 1]
        best = min(choices, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2, default=None)
        if best is not None and (best[0] - x) ** 2 + (best[1] - y) ** 2 < (POI_RADIUS * 2.2) ** 2:
            self.selected = (best[0], best[1])
            self.on_place(best[0], best[1])
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor(BG))
        if self.image is None:
            painter.setPen(QColor("#8a93a6"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Choose the map on the right\n(or open the in-game map and it is detected)")
            return
        r = self._rect()
        painter.drawImage(r, self.image)
        scale = r.width() / MAP_SIZE
        for x, y, count in self.places:
            if count > 1:
                painter.setPen(QPen(QColor(79, 209, 197, 230), 2))
                painter.setBrush(QColor(79, 209, 197, 35))
                painter.drawEllipse(self._to_screen(x, y), 8 + min(count, 6) * 0.8, 8 + min(count, 6) * 0.8)
            else:  # the same in every remaining pattern: nothing to choose here
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 90))
                painter.drawEllipse(self._to_screen(x, y), 3, 3)
        for c in self.feature.constraints:
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.setBrush(QColor(61, 220, 132, 230))
            painter.drawEllipse(self._to_screen(c["x"], c["y"]), 8, 8)
        if self.selected:
            painter.setPen(QPen(QColor("#ffffff"), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self._to_screen(*self.selected), 14, 14)


class PatternPicker(QWidget):
    def __init__(self, feature):
        super().__init__()
        self.feature = feature
        self.icons: dict = {}
        self.poi_icons = PoiIcons(feature.maps_path)
        self.building_icons: dict = {}
        self.setWindowTitle("Find pattern")
        self.setStyleSheet(STYLE)
        self.resize(1040, 640)
        root = QHBoxLayout(self)
        self.canvas = MapCanvas(feature, self.place_clicked)
        root.addWidget(self.canvas, 3)
        side = QVBoxLayout()
        root.addLayout(side, 2)
        side.addWidget(muted(QLabel("1. What the game shows you (optional):")))
        self.combos: dict[str, QComboBox] = {}
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        for row, (field, title) in enumerate([f for f in SEED_FIELDS if f[0] in FIELDS_SHOWN]):
            grid.addWidget(QLabel(title), row, 0)
            combo = QComboBox()
            combo.activated.connect(lambda _i, f=field: self.criterion_chosen(f))
            self.combos[field] = combo
            grid.addWidget(combo, row, 1)
        side.addLayout(grid)
        self.detected_button = QPushButton("Use the map open in the game")
        self.detected_button.clicked.connect(self.use_detected)
        side.addWidget(self.detected_button)
        side.addWidget(muted(QLabel("2. Click a place on the map, then pick what you see there:")))
        self.choices = QComboBox()
        self.choices.setIconSize(QSize(28, 28))
        self.choices.setMaxVisibleItems(24)
        self.choices.activated.connect(self.choice_chosen)
        side.addWidget(self.choices)
        side.addWidget(muted(QLabel("Your answers (click to remove):")))
        self.answers = QListWidget()
        self.answers.setMaximumHeight(90)
        self.answers.itemClicked.connect(lambda item: self.feature.remove_constraint(self.answers.row(item)))
        side.addWidget(self.answers)
        self.result_label = QLabel("")
        self.result_label.setStyleSheet("font-weight: 700;")
        self.result_label.setWordWrap(True)
        side.addWidget(self.result_label)
        self.patterns = QListWidget()
        self.patterns.setMaximumHeight(90)
        side.addWidget(self.patterns)
        buttons = QHBoxLayout()
        self.show_button = QPushButton("Show overlay")
        self.show_button.setProperty("accent", True)
        self.show_button.clicked.connect(self.show_overlay)
        clear = QPushButton("Clear")
        clear.setProperty("danger", True)
        clear.clicked.connect(self.clear)
        buttons.addWidget(self.show_button, 2)
        buttons.addWidget(clear, 1)
        side.addLayout(buttons)
        feature.listeners.append(self.refresh)
        self.selected_place: tuple[float, float] | None = None
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.feature.detect_requested = True
        variant = self.feature.detected_variant()
        if variant and not self.feature.criteria.get("map"):
            self.feature.set_criterion("map", variant)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.feature.detect_requested = False

    def closeEvent(self, event):
        self.hide()
        event.ignore()  # the window is reused

    # ---- actions -------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def display(field: str, value: str) -> str:
        if field == "map":
            return value.replace("_", " ").title()
        if field == "nightlord":
            return nightlord_label(value)  # "Tricephalos (Gladius)"
        return value

    def criterion_chosen(self, field: str) -> None:
        self.feature.set_criterion(field, self.combos[field].currentData() or ANY)

    def use_detected(self) -> None:
        variant = self.feature.detected_variant()
        if variant:
            self.feature.set_criterion("map", variant)

    def place_clicked(self, x: float, y: float) -> None:
        self.selected_place = (x, y)
        self.fill_choices()

    def fill_choices(self) -> None:
        self.choices.blockSignals(True)
        self.choices.clear()
        if not self.selected_place:
            self.choices.addItem("Click a circled place on the map…", None)
            self.choices.blockSignals(False)
            return
        x, y = self.selected_place
        f = self.feature
        others = [c for c in f.constraints if (c["x"] - x) ** 2 + (c["y"] - y) ** 2 > POI_RADIUS**2]
        base = apply_constraints(filter_seeds(f.seeds, f.criteria), others)
        self.choices.addItem("What do you see here?", None)
        current = next((c.get("label") for c in f.constraints if (c["x"] - x) ** 2 + (c["y"] - y) ** 2 <= POI_RADIUS**2), None)
        for label, count in labels_at(base, x, y):
            self.choices.addItem(self.label_icon(base, x, y, label), f"{label}   ({count})", label)
            if label == current:
                self.choices.setCurrentIndex(self.choices.count() - 1)
        self.choices.blockSignals(False)

    def label_icon(self, seeds: list[dict], x: float, y: float, label: str) -> QIcon:
        """The building icon of the game for this label (castle, church...), or a dot in the color of its category."""
        if label == NOTHING:
            return circle_icon("#8a93a6", ring=True)
        name = self.poi_icons.icon_for_label(seeds, x, y, label)
        if name:
            if name not in self.building_icons:
                self.building_icons[name] = load_icon(self.poi_icons.icon_file(name))
            if self.building_icons[name]:
                return self.building_icons[name]
        category = next((p.get("category", "other") for s in seeds for p in s.get("pois", []) if p.get("label") == label and (p["x"] - x) ** 2 + (p["y"] - y) ** 2 <= POI_RADIUS**2), "other")
        return circle_icon(CATEGORY_COLORS.get(category, "#ffffff"))

    def choice_chosen(self, _index: int) -> None:
        label = self.choices.currentData()
        if self.selected_place and label is not None:
            self.feature.add_constraint(*self.selected_place, label)

    def show_overlay(self) -> None:
        if not self.feature.settings["overlay_enabled"]:
            self.feature.toggle_overlay()

    def clear(self) -> None:
        self.selected_place = None
        self.feature.reset_criteria()

    # ---- view ----------------------------------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        f = self.feature
        criteria = f.criteria
        for field, combo in self.combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Any", ANY)
            for value in options_for(f.seeds, criteria, field):
                combo.addItem(self.display(field, value), value)
                if field == "nightlord":
                    icon = self.icons.get(value)
                    if icon is None:
                        icon = self.icons[value] = load_icon(path.join(path.dirname(f.maps_path), "icons", "nightlords", f"{value}.webp"))
                    if icon:
                        combo.setItemIcon(combo.count() - 1, icon)
            index = combo.findData(criteria.get(field, ANY))
            combo.setCurrentIndex(max(0, index))
            combo.blockSignals(False)
        self.detected_button.setVisible(bool(f.detected_variant()))
        found = f.candidates()
        map_id = criteria.get("map", ANY)
        if map_id == ANY:
            maps = {s["map"] for s in found}
            map_id = next(iter(maps)) if len(maps) == 1 else ""
        self.canvas.set_map(map_id if map_id != ANY else "")
        self.canvas.places = informative_places(found, 500) if map_id and len(found) > 1 else []
        self.fill_choices()
        self.answers.clear()
        for c in f.constraints:
            text = poi_text("other", c.get("label") or "", "full") if c.get("label") != NOTHING else NOTHING
            self.answers.addItem(f"✕  {c.get('label')}")
        count = len(found)
        if count == 0:
            self.result_label.setText("No pattern matches. Click an answer above to remove it.")
        elif count == 1:
            self.result_label.setText("Found it: 1 pattern.")
        else:
            self.result_label.setText(f"{count} patterns possible" + ("" if count <= 3 else f" (get it to 3 or fewer to show the overlay)"))
        self.patterns.clear()
        if count <= 12:
            for seed in found:
                self.patterns.addItem(f.seed_title(seed))
        self.show_button.setEnabled(f.can_show())
        self.show_button.setText("Hide overlay" if f.settings["overlay_enabled"] else "Show overlay")
        self.show_button.clicked.disconnect()
        self.show_button.clicked.connect(f.toggle_overlay if f.settings["overlay_enabled"] else self.show_overlay)
        self.show_button.setEnabled(f.can_show() or f.settings["overlay_enabled"])
        self.canvas.update()
