"""
Which places the game's map shows as cleared, so their dot and label can be taken off:
a gold grace circle on the icon, and a Sorcerer's Rise whose tower turned blue. A field boss icon (a dragon, gray or red)
is often drawn well away from its point of the pattern, so the dragon is looked for around the point, then the circle on it.
Only the known points of the pattern are looked at, and only near the map's normal zoom (the icons change size when zoomed).
"""

from glob import glob
from math import hypot
from os import path

import cv2
import numpy as np

from lib.labels import hidden_label

CATEGORIES = ("major_base", "minor_base", "field_boss", "evergaol", "rotted_woods")  # not the castle: it is cleared part by part
GOLD_MIN, GOLD_RING_MAX = 0.18, 0.09  # share of gold pixels at the icon's middle, and in a ring around it (a golden building is no circle)
RISE_MIN, RISE_BLUE = 0.55, 0.18  # how like the tower it has to be, and how much of it light blue (a tower not cleared has none)
DRAGON_MIN = 0.42  # how like a field boss icon it has to be
DRAGON_GOLD_MIN = 0.12  # the dragon already says where to look, so a fainter circle is enough
DRAGON_REACH = 20  # pixels around the point of a field boss (at 1080p, normal zoom)
DRAGONS = ("field_boss", "rotted_woods")  # the places drawn as a dragon
OFF_MIN = 5  # a dot this many pixels (at 1080p) from its dragon icon is written down, to correct the map data later
NORMAL_SCALE = 0.48  # size of the map on a 1080p screen when it is not zoomed
ZOOM_LIMIT = 0.15
NORMAL_SCALES = {"great_hollow": 0.586}  # the same, for maps whose image has another frame
TO_HIDE, TO_SHOW = 2, 3  # readings in a row before a place is taken off, or put back


def key(poi: dict) -> str:
    return f"{round(poi['x'])},{round(poi['y'])}"  # the same as overlay_qt.poi_key


def can_be_cleared(poi: dict) -> bool:
    # a plain church has nothing to clear (a Great Church has); a Township stays labeled; what is never drawn needs no reading
    label = poi.get("label", "")
    return poi.get("category") in CATEGORIES and not hidden_label(poi) and "Township" not in label and not label.split(": ", 1)[-1].startswith("Church")


def _disk(radius: int) -> np.ndarray:
    kernel = np.zeros((2 * radius + 1,) * 2, np.float32)
    cv2.circle(kernel, (radius, radius), radius, 1, -1)
    return kernel / kernel.sum()


def _ring(inner: int, outer: int) -> np.ndarray:
    kernel = np.zeros((2 * outer + 1,) * 2, np.float32)
    cv2.circle(kernel, (outer, outer), outer, 1, -1)
    cv2.circle(kernel, (outer, outer), inner, 0, -1)
    return kernel / kernel.sum()


class ClearedTracker:
    def __init__(self, resources_path: str, screen_size: tuple[int, int]):
        self.unit = screen_size[1] / 1080
        rise = cv2.imread(path.join(resources_path, "cleared", "rise.png"))
        self.rise = None if rise is None else cv2.cvtColor(rise, cv2.COLOR_BGR2GRAY)
        # gray and red dragon, each at a few sizes
        dragons = (cv2.imread(name) for name in sorted(glob(path.join(resources_path, "cleared", "dragon_*.png"))))
        self.dragons = [picture for picture in dragons if picture is not None]
        self.positions: list[str] = []  # new "variant,label,x,y,icon x,icon y,pixels off,likeness" lines, taken by the map feature
        self._noted: set = set()
        self.reset()

    def reset(self) -> None:
        self.keys: frozenset = frozenset()
        self._streak: dict[str, int] = {}

    def look(self, panel: np.ndarray, origin: tuple[int, int], placement, pois: list[dict]) -> dict[str, bool]:
        """{key: looks cleared} for every point that is inside the map panel right now."""
        if abs(placement.scale / self.unit / NORMAL_SCALES.get(getattr(placement, "variant", ""), NORMAL_SCALE) - 1) > ZOOM_LIMIT:
            return {}  # zoomed: what was found earlier stays
        if abs(self.unit - 1) > 0.01:
            panel = cv2.resize(panel, None, fx=1 / self.unit, fy=1 / self.unit, interpolation=cv2.INTER_AREA if self.unit > 1 else cv2.INTER_CUBIC)
        hsv = cv2.cvtColor(cv2.GaussianBlur(panel, (0, 0), 0.7), cv2.COLOR_BGR2HSV)
        gold = (cv2.inRange(hsv, (14, 120, 120), (32, 255, 255)) > 0).astype(np.float32)
        middle, around = cv2.filter2D(gold, -1, _disk(4)), cv2.filter2D(gold, -1, _ring(9, 12))
        height, width = gold.shape
        found = {}
        for poi in pois:
            if not can_be_cleared(poi):
                continue
            x = int(round((poi["x"] * placement.scale + placement.x - origin[0]) / self.unit))
            y = int(round((poi["y"] * placement.scale + placement.y - origin[1]) / self.unit))
            if not (25 <= x < width - 25 and 35 <= y < height - 35):
                continue
            if "Rise" in poi.get("label", ""):
                if self.rise is None:
                    continue
                found[key(poi)] = self._rise_cleared(panel[y - 30 : y + 31, x - 20 : x + 21])
            elif poi.get("category") in DRAGONS:
                self._best = (0.0, x, y)
                found[key(poi)] = self._dragon_cleared(panel, middle, around, x, y)
                self._note_position(poi, placement, origin, x, y)
            else:
                window = middle[y - 6 : y + 7, x - 6 : x + 7]
                at = np.unravel_index(window.argmax(), window.shape)
                found[key(poi)] = bool(window[at] >= GOLD_MIN and around[y - 6 + at[0], x - 6 + at[1]] <= GOLD_RING_MAX)
        return found

    def _note_position(self, poi: dict, placement, origin: tuple[int, int], x: int, y: int) -> None:
        """Writes down, once, where the dragon icon really is when the dot is not on it."""
        score, cx, cy = self._best
        off = hypot(cx - x, cy - y)
        name = (placement.variant, key(poi))
        if score < DRAGON_MIN or off < OFF_MIN or name in self._noted:
            return
        self._noted.add(name)
        found_x = (origin[0] + cx * self.unit - placement.x) / placement.scale
        found_y = (origin[1] + cy * self.unit - placement.y) / placement.scale
        label = poi.get("label", "").replace(",", ";")
        self.positions.append(f"{placement.variant},{label},{poi['x']},{poi['y']},{found_x:.1f},{found_y:.1f},{off:.0f},{score:.2f}")

    def _rise_cleared(self, area: np.ndarray) -> bool:
        """The tower of a Sorcerer's Rise near the point, and it is light blue."""
        match = np.nan_to_num(cv2.matchTemplate(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY), self.rise, cv2.TM_CCOEFF_NORMED))
        _, value, _, (x, y) = cv2.minMaxLoc(match)
        height, width = self.rise.shape
        tower = cv2.cvtColor(area[y : y + height, x : x + width], cv2.COLOR_BGR2HSV)
        return value >= RISE_MIN and cv2.countNonZero(cv2.inRange(tower, (90, 50, 80), (125, 255, 255))) >= RISE_BLUE * width * height

    def _dragon_cleared(self, panel: np.ndarray, middle: np.ndarray, around: np.ndarray, x: int, y: int) -> bool:
        """A dragon icon near the point with the gold circle on it. A grace of its own nearby is not a dragon."""
        for picture in self.dragons:
            half = picture.shape[0] // 2
            left, top = max(0, x - DRAGON_REACH - half), max(0, y - DRAGON_REACH - half)
            area = panel[top : y + DRAGON_REACH + half + 1, left : x + DRAGON_REACH + half + 1]
            if area.shape[0] < picture.shape[0] or area.shape[1] < picture.shape[1]:
                continue
            match = np.nan_to_num(cv2.matchTemplate(area, picture, cv2.TM_CCOEFF_NORMED))
            for _ in range(3):  # there can be more than one dragon around the point
                _, value, _, (mx, my) = cv2.minMaxLoc(match)
                cx, cy = left + mx + half, top + my + half
                if value > self._best[0]:
                    self._best = (value, cx, cy)
                if value < DRAGON_MIN:
                    break
                window = middle[cy - 3 : cy + 4, cx - 3 : cx + 4]
                if window.size:
                    at = np.unravel_index(window.argmax(), window.shape)
                    if window[at] >= DRAGON_GOLD_MIN and around[cy - 3 + at[0], cx - 3 + at[1]] <= GOLD_RING_MAX:
                        return True
                match[max(0, my - 10) : my + 11, max(0, mx - 10) : mx + 11] = 0
        return False

    def update(self, panel: np.ndarray, origin: tuple[int, int], placement, pois: list[dict]) -> bool:
        """Counts this reading in. True when the set of cleared places changed."""
        cleared = set(self.keys)
        for name, yes in self.look(panel, origin, placement, pois).items():
            streak = self._streak.get(name, 0)
            streak = max(streak, 0) + 1 if yes else min(streak, 0) - 1
            self._streak[name] = streak
            if streak >= TO_HIDE:
                cleared.add(name)
            elif streak <= -TO_SHOW:
                cleared.discard(name)
        changed = cleared != self.keys
        self.keys = frozenset(cleared)
        return changed
