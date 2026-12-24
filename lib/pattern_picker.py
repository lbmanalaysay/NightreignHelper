"""
"Find pattern" window: click places on the map and say what the game shows there; the patterns that do not match disappear.
Highlighted rings are the places where the remaining patterns differ the most, so those are the best places to look at first.
"""

from os import path

import cv2
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from lib.labels import CATEGORY_COLORS, nightlord_label, poi_text
from lib.labels import simple_poi
from lib.map_view import ANY, NOTHING, POI_RADIUS, apply_constraints, filter_seeds, informative_places, seed_value
from lib.poi_icons import PoiIcons
from lib.ui_widgets import make_frameless, ACCENT, BG, STYLE, NoScrollComboBox, muted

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




class MapCanvas(QWidget):
    """The map with the places that can be clicked: first the spawn points, then the buildings where the remaining patterns differ."""

    def __init__(self, feature, on_place):
        super().__init__()
        self.feature = feature
        self.on_place = on_place
        self.image: QImage | None = None
        self.image_id = ""
        self.mode = "buildings"  # or "spawn"
        self.places: list[tuple[float, float, int]] = []  # (x, y, number of different things there)
        self.pixmaps: dict[tuple[int, int], QPixmap] = {}  # icon of each place, by rounded position
        self.hint = ""
        self.selected: tuple[float, float] | None = None
        self.setMinimumSize(520, 520)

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
        # Only the circled places can be chosen
        clickable = self.places if self.mode == "spawn" else [p for p in self.places if p[2] > 1]
        best = min(clickable, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2, default=None)
        if best is not None and (best[0] - x) ** 2 + (best[1] - y) ** 2 < (POI_RADIUS * 2.5) ** 2:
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
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.hint or "Choose the map type in the main window\n(or open the in-game map)")
            return
        r = self._rect()
        painter.drawImage(r, self.image)
        for x, y, count in self.places:
            if self.mode == "buildings" and count <= 1:
                painter.setPen(Qt.PenStyle.NoPen)  # the same in every remaining pattern: nothing to choose here
                painter.setBrush(QColor(255, 255, 255, 90))
                painter.drawEllipse(self._to_screen(x, y), 3, 3)
                continue
            center = self._to_screen(x, y)
            radius = 15 if self.mode == "spawn" else 14
            painter.setPen(QPen(QColor(79, 209, 197, 240), 2.5))
            painter.setBrush(QColor(40, 70, 130, 215) if self.mode == "spawn" else QColor(10, 14, 22, 190))
            painter.drawEllipse(center, radius, radius)
            pixmap = self.pixmaps.get((round(x), round(y)))
            if pixmap is not None:
                painter.drawPixmap(QRectF(center.x() - 11, center.y() - 11, 22, 22), pixmap, QRectF(pixmap.rect()))
        for c in self.feature.constraints:
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.setBrush(QColor(61, 220, 132, 230))
            painter.drawEllipse(self._to_screen(c["x"], c["y"]), 6, 6)
        if self.selected:
            painter.setPen(QPen(QColor("#ffffff"), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self._to_screen(*self.selected), 19, 19)


def _icon_pixmap(icon: QIcon | None) -> QPixmap | None:
    return icon.pixmap(44, 44) if icon else None


class PatternPicker(QWidget):
    def __init__(self, feature):
        super().__init__()
        self.feature = feature
        self.icons: dict = {}
        self.poi_icons = feature.poi_icons
        self.building_icons: dict = {}
        self.setWindowTitle("Find pattern")
        self.setStyleSheet(STYLE)
        self.resize(1080, 700)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        content = QWidget()
        root = QHBoxLayout(content)
        outer.addWidget(content, 1)
        make_frameless(self, "Find pattern", outer)
        self.canvas = MapCanvas(feature, self.place_clicked)
        root.addWidget(self.canvas, 3)
        side = QVBoxLayout()
        root.addLayout(side, 2)
        self.auto_label = muted(QLabel(""))
        side.addWidget(self.auto_label)
        again = QPushButton("Recognize again")
        again.clicked.connect(feature.retry_detect)
        side.addWidget(again)
        self.step_label = QLabel("")
        self.step_label.setStyleSheet("font-weight: 700; font-size: 14px;")
        self.step_label.setWordWrap(True)
        side.addWidget(self.step_label)
        self.spawn_label = muted(QLabel(""))
        side.addWidget(self.spawn_label)
        self.change_spawn = QPushButton("Change spawn point")
        self.change_spawn.clicked.connect(self.clear_spawn)
        side.addWidget(self.change_spawn)
        self.choices = NoScrollComboBox()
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
        self.show_button.clicked.connect(lambda: self.feature.toggle_overlay())
        clear = QPushButton("Clear")
        clear.setProperty("danger", True)
        clear.clicked.connect(self.clear)
        buttons.addWidget(self.show_button, 2)
        buttons.addWidget(clear, 1)
        side.addLayout(buttons)
        side.addStretch(1)
        feature.listeners.append(self.refresh)
        self.selected_place: tuple[float, float] | None = None
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.feature.detect_requested = True

    def hideEvent(self, event):
        super().hideEvent(event)
        self.feature.detect_requested = False

    def closeEvent(self, event):
        self.hide()
        event.ignore()  # the window is reused

    # ---- actions -------------------------------------------------------------------------------------------------------------------
    def place_clicked(self, x: float, y: float) -> None:
        f = self.feature
        if self.canvas.mode == "spawn":
            names = {seed_value(s, "spawn") for s in f.candidates() for p in s["pois"] if p.get("category") == "spawn" and (p["x"] - x) ** 2 + (p["y"] - y) ** 2 < 4}
            if names:
                self.selected_place = None
                f.set_criterion("spawn", sorted(names)[0])
            return
        self.selected_place = (x, y)
        self.fill_choices()

    def clear_spawn(self) -> None:
        f = self.feature
        f.settings["constraints"] = []
        f.settings["criteria"].pop("spawn", None)
        f.unpin()
        f.index = 0
        f.changed()

    def clear(self) -> None:
        self.selected_place = None
        self.feature.reset_criteria()

    def choice_chosen(self, _index: int) -> None:
        label = self.choices.currentData()
        if self.selected_place and label is not None:
            self.feature.add_constraint(*self.selected_place, label)

    # ---- choices -------------------------------------------------------------------------------------------------------------------
    def choices_at(self, seeds: list[dict], x: float, y: float) -> list[tuple[str, int, str]]:
        """What the remaining patterns have at a place, grouped by what the player recognizes: [(simple label, patterns, example full label)]."""
        counts: dict[str, set] = {}
        examples: dict[str, str] = {}
        for seed in seeds:
            found = [p for p in seed.get("pois", []) if (p["x"] - x) ** 2 + (p["y"] - y) ** 2 <= POI_RADIUS**2]
            for key, example in ({(simple_poi(p.get("label", "")), p.get("label", "")) for p in found} or {(NOTHING, NOTHING)}):
                counts.setdefault(key, set()).add(seed["id"])
                examples.setdefault(key, example)
        return sorted(((k, len(v), examples[k]) for k, v in counts.items()), key=lambda t: (-t[1], t[0]))

    def fill_choices(self) -> None:
        self.choices.blockSignals(True)
        self.choices.clear()
        f = self.feature
        if not self.selected_place:
            self.choices.addItem("Click a circled building on the map…", None)
            self.choices.blockSignals(False)
            return
        x, y = self.selected_place
        others = [c for c in f.constraints if (c["x"] - x) ** 2 + (c["y"] - y) ** 2 > POI_RADIUS**2]
        base = apply_constraints(filter_seeds(f.seeds, f.criteria), others)
        self.choices.addItem("What do you see here?", None)
        current = next((c.get("label") for c in f.constraints if (c["x"] - x) ** 2 + (c["y"] - y) ** 2 <= POI_RADIUS**2), None)
        for label, count, example in self.choices_at(base, x, y):
            self.choices.addItem(self.label_icon(base, x, y, example), f"{label}   ({count})", label)
            if label == current:
                self.choices.setCurrentIndex(self.choices.count() - 1)
        self.choices.blockSignals(False)

    def building_icon(self, name: str | None) -> QIcon | None:
        if not name:
            return None
        if name not in self.building_icons:
            self.building_icons[name] = load_icon(self.poi_icons.icon_file(name))
        return self.building_icons[name]

    def label_icon(self, seeds: list[dict], x: float, y: float, label: str) -> QIcon:
        """The building icon of the game for this label (fort, magic fort, church...), or a dot in the color of its category."""
        if label == NOTHING:
            return circle_icon("#8a93a6", ring=True)
        icon = self.building_icon(self.poi_icons.icon_for_label(seeds, x, y, label))
        if icon:
            return icon
        category = next((p.get("category", "other") for s in seeds for p in s.get("pois", []) if p.get("label") == label and (p["x"] - x) ** 2 + (p["y"] - y) ** 2 <= POI_RADIUS**2), "other")
        return circle_icon(CATEGORY_COLORS.get(category, "#ffffff"))

    # ---- view ----------------------------------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        f = self.feature
        found = f.candidates()
        criteria = f.criteria
        auto = f.detection_text() + (("\n" + f.auto_info) if f.auto_info else "")
        self.auto_label.setText(auto)
        maps = {s["map"] for s in found}
        map_id = next(iter(maps)) if len(maps) == 1 else ""
        self.canvas.set_map(map_id)
        has_spawn = bool(criteria.get("spawn"))
        spawn_mode = not has_spawn and len(found) > 1
        self.canvas.mode = "spawn" if spawn_mode else "buildings"
        self.canvas.pixmaps = {}
        if spawn_mode:
            spots: dict[tuple[int, int], tuple[float, float]] = {}
            for s in found:
                for p in s["pois"]:
                    if p.get("category") == "spawn":
                        spots[(round(p["x"]), round(p["y"]))] = (p["x"], p["y"])
            self.canvas.places = [(x, y, 1) for x, y in spots.values()]
            spawn_pix = _icon_pixmap(self.building_icon("spawn"))
            for key in spots:
                self.canvas.pixmaps[key] = spawn_pix
            self.step_label.setText("Where did you spawn?\nClick the circle on the map.")
            self.spawn_label.setText("")
        else:
            places = informative_places(found, 500, buildings_only=True) if map_id and len(found) > 1 else []
            self.canvas.places = places
            for x, y, count in places:
                if count > 1:
                    top = self.choices_at(found, x, y)[0]
                    self.canvas.pixmaps[(round(x), round(y))] = _icon_pixmap(self.building_icon(self.poi_icons.icon_for_label(found, x, y, top[2])))
            self.step_label.setText("Click a circled building, then pick what you see there." if len(found) > 1 else "Pattern found.")
            self.spawn_label.setText(f"Spawn: {criteria['spawn']}" if has_spawn else "")
        self.change_spawn.setVisible(has_spawn)
        self.canvas.selected = self.selected_place if not spawn_mode else None
        self.choices.setVisible(not spawn_mode and len(found) > 1)
        self.fill_choices()
        self.answers.clear()
        for c in f.constraints:
            self.answers.addItem(f"✕  {c.get('label')}")
        count = len(found)
        if count == 0:
            self.result_label.setText("No pattern matches. Click an answer above to remove it.")
        elif count == 1:
            self.result_label.setText("Found it: 1 pattern.")
        else:
            self.result_label.setText(f"{count} patterns possible")
        self.patterns.clear()
        if count <= 12:
            for seed in found:
                self.patterns.addItem(f.seed_title(seed))
        self.show_button.setText("Hide overlay" if f.settings["overlay_enabled"] else "Show overlay")
        self.canvas.update()
