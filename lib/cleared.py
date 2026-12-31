"""
Which places the game's map shows as cleared, so their dot and label can be taken off:
a gold grace circle on the icon (small) or instead of it (field bosses), and a Sorcerer's Rise whose tower turned blue.
Only the known points of the pattern are looked at, a few pixels around each one.
"""

from os import path

import cv2
import numpy as np

CATEGORIES = ("major_base", "minor_base", "field_boss", "evergaol")  # not the castle: it is cleared part by part
GOLD_MIN, GOLD_RING_MAX = 0.18, 0.09  # share of gold pixels at the icon's middle, and in a ring around it (a golden building is no circle)
RISE_MIN = 0.72  # how like the blue tower it has to be
TO_HIDE, TO_SHOW = 2, 3  # readings in a row before a place is taken off, or put back


def key(poi: dict) -> str:
    return f"{round(poi['x'])},{round(poi['y'])}"  # the same as overlay_qt.poi_key


def can_be_cleared(poi: dict) -> bool:
    # a plain church has nothing to clear (a Great Church has)
    return poi.get("category") in CATEGORIES and not poi.get("label", "").split(": ", 1)[-1].startswith("Church")


def _disk(radius: int) -> np.ndarray:
    kernel = np.zeros((2 * radius + 1,) * 2, np.float32)
    cv2.circle(kernel, (radius, radius), radius, 1, -1)
    return kernel / kernel.sum()


def _ring(inner: int, outer: int) -> np.ndarray:
    kernel = np.zeros((2 * outer + 1,) * 2, np.float32)
    cv2.circle(kernel, (outer, outer), outer, 1, -1)
    cv2.circle(kernel, (outer, outer), inner, 0, -1)
    return kernel / kernel.sum()


def _blue(picture: np.ndarray) -> np.ndarray:
    mask = cv2.inRange(cv2.cvtColor(picture, cv2.COLOR_BGR2HSV), (95, 70, 60), (118, 255, 255))
    return cv2.GaussianBlur(mask, (0, 0), 1.0)


class ClearedTracker:
    def __init__(self, resources_path: str, screen_size: tuple[int, int]):
        self.unit = screen_size[1] / 1080
        rise = cv2.imread(path.join(resources_path, "cleared", "rise.png"))
        self.rise = None if rise is None else _blue(rise)
        self.reset()

    def reset(self) -> None:
        self.keys: frozenset = frozenset()
        self._streak: dict[str, int] = {}

    def look(self, panel: np.ndarray, origin: tuple[int, int], placement, pois: list[dict]) -> dict[str, bool]:
        """{key: looks cleared} for every point that is inside the map panel right now."""
        if abs(self.unit - 1) > 0.01:
            panel = cv2.resize(panel, None, fx=1 / self.unit, fy=1 / self.unit, interpolation=cv2.INTER_AREA if self.unit > 1 else cv2.INTER_CUBIC)
        hsv = cv2.cvtColor(cv2.GaussianBlur(panel, (0, 0), 0.7), cv2.COLOR_BGR2HSV)
        gold = (cv2.inRange(hsv, (14, 120, 120), (32, 255, 255)) > 0).astype(np.float32)
        middle, around = cv2.filter2D(gold, -1, _disk(4)), cv2.filter2D(gold, -1, _ring(9, 12))
        blue = _blue(panel)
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
                area = blue[y - 30 : y + 31, x - 20 : x + 21]
                found[key(poi)] = float(np.nan_to_num(cv2.matchTemplate(area, self.rise, cv2.TM_CCOEFF_NORMED)).max()) >= RISE_MIN
            else:
                window = middle[y - 6 : y + 7, x - 6 : x + 7]
                at = np.unravel_index(window.argmax(), window.shape)
                found[key(poi)] = bool(window[at] >= GOLD_MIN and around[y - 6 + at[0], x - 6 + at[1]] <= GOLD_RING_MAX)
        return found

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
