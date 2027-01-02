"""
Recognizes the pattern from what the game's map screen shows, so nothing has to be plotted by hand:
  - the Nightlord portrait in the corner of the map (feature matching against resources/icons/nightlords),
  - the spawn point: the blue ring is looked for at the spawn point of each remaining pattern.
The map variant comes from lib/map_tracker.py. Every result has a confidence; when it is not clear nothing is applied and the player plots by hand.
"""

from os import path

import cv2
import numpy as np

# Where the Nightlord portrait is on a 1920x1080 screen (left, top, right, bottom); the interface scales with the height of the screen.
PORTRAIT_REGION = (1085, 735, 1285, 935)
MIN_PORTRAIT_INLIERS = 6
PORTRAIT_MARGIN = 2.5  # the best Nightlord needs this many times the inliers of the second best
SPAWN_MIN_SCORE = 12.0
SPAWN_MARGIN = 8.0  # the best spawn point needs this much more "blueness" than the second best


def scaled_region(region: tuple[int, int, int, int], width: int, height: int) -> tuple[int, int, int, int]:
    unit = height / 1080
    shift = (width - 1920 * unit) / 2
    left, top, right, bottom = region
    return int(left * unit + shift), int(top * unit), int(right * unit + shift), int(bottom * unit)


class NightlordMatcher:
    def __init__(self, icons_dir: str, names: list[str]):
        self.sift = cv2.SIFT_create()
        self.bf = cv2.BFMatcher()
        self.icons: dict[str, tuple] = {}
        self.plain: dict[str, np.ndarray] = {}
        for name in names:
            image = cv2.imread(path.join(icons_dir, f"{name}.webp"), cv2.IMREAD_GRAYSCALE)
            if image is None:
                continue
            self.plain[name] = image
            image = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            keypoints, descriptors = self.sift.detectAndCompute(image, None)
            if descriptors is not None:
                self.icons[name] = (np.float32([k.pt for k in keypoints]), descriptors)

    def detect(self, gray_region: np.ndarray, screen_height: int = 1080) -> tuple[str, int] | None:
        """Returns (name, strength) of the Nightlord shown in the picture of the portrait area, or None when it is not clear."""
        found = self._detect_features(gray_region, screen_height)
        return found or self._detect_template(gray_region, screen_height)

    def _detect_template(self, gray_region: np.ndarray, screen_height: int) -> tuple[str, int] | None:
        """Second opinion when the feature match is not clear: the icon of each Nightlord slid over the area at a few sizes."""
        if gray_region.size == 0 or not self.plain:
            return None
        factor = 1080 / max(1, screen_height)
        region = cv2.resize(gray_region, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
        scores: dict[str, float] = {}
        for name, icon in self.plain.items():
            best = -1.0
            for size in range(76, 113, 6):
                if size >= min(region.shape[:2]):
                    continue
                template = cv2.resize(icon, (size, size), interpolation=cv2.INTER_AREA)
                best = max(best, float(cv2.minMaxLoc(cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED))[1]))
            scores[name] = best
        ranked = sorted(scores.items(), key=lambda item: -item[1])
        if len(ranked) < 2 or ranked[0][1] < 0.36 or ranked[0][1] - ranked[1][1] < 0.07:
            return None
        return ranked[0][0], int(ranked[0][1] * 100)

    def _detect_features(self, gray_region: np.ndarray, screen_height: int = 1080) -> tuple[str, int] | None:
        if gray_region.size == 0 or not self.icons:
            return None
        factor = 2.0 * 1080 / max(1, screen_height)  # always compare at the size of a 1080p screen, enlarged twice
        region = cv2.resize(gray_region, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        keypoints, descriptors = self.sift.detectAndCompute(region, None)
        if descriptors is None or len(keypoints) < 8:
            return None
        points = np.float32([k.pt for k in keypoints])
        scores: dict[str, int] = {}
        for name, (icon_points, icon_descriptors) in self.icons.items():
            matches = self.bf.knnMatch(icon_descriptors, descriptors, k=2)
            good = [m[0] for m in matches if len(m) == 2 and m[0].distance < 0.75 * m[1].distance]
            count = 0
            if len(good) >= 4:
                src = icon_points[[m.queryIdx for m in good]]
                dst = points[[m.trainIdx for m in good]]
                transform, inliers = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4)
                count = int(inliers.sum()) if inliers is not None else 0
            scores[name] = count
        ranked = sorted(scores.items(), key=lambda item: -item[1])
        best, second = ranked[0], (ranked[1] if len(ranked) > 1 else ("", 0))
        if best[1] < MIN_PORTRAIT_INLIERS or best[1] < PORTRAIT_MARGIN * max(1, second[1]):
            return None
        return best


def spawn_evidence(bgr: np.ndarray, centers: list[tuple[float, float]], unit: float = 1.0) -> list[float]:
    """
    How much the blue spawn ring is at each center (screen pixels in `bgr`): bluish inside a disc minus bluish in the ring around it.
    The circle that shrinks over the map is a thin line, so it adds almost nothing to the disc.
    """
    blue = np.clip(bgr[..., 0].astype(np.float32) - (bgr[..., 1].astype(np.float32) + bgr[..., 2].astype(np.float32)) / 2, 0, 255)
    inner, outer_low, outer_high, step = 34 * unit, 40 * unit, 70 * unit, max(1, int(4 * unit))
    scores = []
    for cx, cy in centers:
        best = -999.0
        for dx in range(-int(8 * unit), int(8 * unit) + 1, step):
            for dy in range(-int(8 * unit), int(8 * unit) + 1, step):
                x, y = cx + dx, cy + dy
                x0, y0 = int(max(0, x - outer_high)), int(max(0, y - outer_high))
                patch = blue[y0 : int(y + outer_high) + 1, x0 : int(x + outer_high) + 1]
                if patch.size == 0:
                    continue
                yy, xx = np.mgrid[0 : patch.shape[0], 0 : patch.shape[1]]
                d = np.hypot(xx + x0 - x, yy + y0 - y)
                inside, ring = patch[d < inner], patch[(d >= outer_low) & (d < outer_high)]
                if inside.size and ring.size:
                    best = max(best, float(inside.mean() - ring.mean()))
        scores.append(best)
    return scores


def pick_spawn(scores: list[float]) -> int | None:
    """Index of the clearly best spawn point, or None."""
    if not scores:
        return None
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    best = scores[order[0]]
    second = scores[order[1]] if len(order) > 1 else -999.0
    if best >= SPAWN_MIN_SCORE and best - second >= SPAWN_MARGIN:
        return order[0]
    return None


# ---- the building icons: which whole pattern fits what the screen shows ------------------------------------------------------------------

ICON_MIN_SCORE = 0.30  # average match of the icons of the best pattern
ICON_FAST_MARGIN = 0.10  # the fast check looks at fewer icons, so the winner must be clearer
ICON_MARGIN = 0.04  # and how much better it must be than the second best
ICON_SEARCH = 6  # screen pixels around the expected place (the table of places is only exact to about 8 map pixels)
# How wide the game draws each kind of building, in pixels of the map images (measured on screenshots of the game)
ICON_SIZES = {"church": 96, "sorcerers": 98, "township": 96, "ruins": 94, "mainencampment": 104, "greatchurch": 90, "fort": 82, "smith": 80, "marsh": 80}


class IconScorer:
    """
    Scores each candidate pattern by how well the building icons it should have (resources/maps/seed_slots.json) match the screen.
    One icon alone is often unclear, but the average over all the icons of a pattern separates the patterns well.
    The icons of the game grow with the map, so they are drawn at the scale of the map.
    """

    def __init__(self, poi_icons):
        self.poi_icons = poi_icons
        self.images: dict[str, np.ndarray] = {}
        self.cache: dict[tuple[str, int], tuple] = {}

    def _template(self, name: str, scale: float):
        key = (name, int(round(scale * 1000)))
        if key not in self.cache:
            if name not in self.images:
                self.images[name] = cv2.imread(self.poi_icons.icon_file(name), cv2.IMREAD_UNCHANGED)
            image = self.images[name]
            if image is None or image.ndim != 3 or image.shape[2] != 4:
                self.cache[key] = None
            else:
                family = "church" if name == "church_spawn" else name.split("_")[0]
                size = max(8, int(round(ICON_SIZES.get(family, 80) * scale)))
                small = cv2.resize(image, (size, size), interpolation=cv2.INTER_AREA)
                alpha = (small[..., 3] > 180).astype(np.uint8) * 255
                self.cache[key] = (small[..., :3], np.repeat(alpha[:, :, None], 3, 2))
        return self.cache[key]

    @staticmethod
    def family_name(icon: str) -> str:
        return "greatchurch" if icon.startswith("greatchurch") else "camp" if icon.startswith("mainenc") else "ruins" if icon.startswith("ruins") else {"church_spawn": "church", "fort_magic": "fort"}.get(icon, icon)

    def _family_of(self, icon: str) -> list[str]:
        if not hasattr(self, "_families"):
            self._families: dict[str, list[str]] = {}
            for slots in self.poi_icons.seeds.values():
                for name in set(slots.values()):
                    if name not in ("empty", "spawn"):
                        self._families.setdefault(self.family_name(name), [])
                        if name not in self._families[self.family_name(name)]:
                            self._families[self.family_name(name)].append(name)
        return self._families.get(self.family_name(icon), [icon])

    def score_seed(self, bgr: np.ndarray, origin: tuple[int, int], placement, seed: dict, only_slots: set | None = None) -> tuple[float, int]:
        """(average match, number of icons compared)."""
        slots = self.poi_icons.seeds.get(str(seed.get("id")), {})
        values = []
        height, width = bgr.shape[:2]
        for slot, icon in slots.items():
            if icon in ("spawn", "empty") or slot not in self.poi_icons.coords or (only_slots is not None and slot not in only_slots):
                continue
            names = self._family_of(icon) if only_slots is not None else [icon]  # the fast check only asks "which kind of building", not its element
            templates = [t for t in (self._template(name, placement.scale) for name in names) if t is not None]
            if not templates:
                continue
            cx, cy = self.poi_icons.slot_to_map(slot)
            sx, sy = placement.to_screen(cx, cy)
            sx, sy = int(sx - origin[0]), int(sy - origin[1])
            half = max(t.shape[0] for t, _ in templates) // 2 + ICON_SEARCH
            if sx - half < 0 or sy - half < 0 or sx + half > width or sy + half > height:
                continue  # the icon is outside the visible part of the map
            crop = bgr[sy - half : sy + half, sx - half : sx + half]
            best = -1.0
            for t, m in templates:
                if crop.shape[0] < t.shape[0] or crop.shape[1] < t.shape[1]:
                    continue
                result = cv2.matchTemplate(crop, t, cv2.TM_CCOEFF_NORMED, mask=m)
                best = max(best, float(np.nan_to_num(result, nan=-1, posinf=-1, neginf=-1).max()))
            values.append(best)
        return (float(np.mean(values)), len(values)) if values else (-1.0, 0)

    def rank(self, bgr: np.ndarray, origin: tuple[int, int], placement, seeds: list[dict], only_slots: set | None = None, min_icons: int = 5) -> list[tuple[float, str]]:
        ranked = [(self.score_seed(bgr, origin, placement, s, only_slots), s["id"]) for s in seeds]
        return sorted(((score, sid) for (score, count), sid in ranked if count >= min_icons), reverse=True)

    def pick_slots(self, seeds: list[dict], count: int = 3) -> set:
        """The few building places that tell the remaining patterns apart best (greedy: each step splits the groups of look-alikes the most)."""
        family = self.family_name
        usable = [slot for slot in self.poi_icons.coords if all(self.poi_icons.seeds.get(str(s.get("id")), {}).get(slot, "empty") not in ("empty", "spawn") for s in seeds)]
        groups, chosen = [[str(s.get("id")) for s in seeds]], set()
        for _ in range(count):
            best = None
            for slot in usable:
                if slot in chosen:
                    continue
                parts = []
                for group in groups:
                    split: dict[str, list[str]] = {}
                    for sid in group:
                        split.setdefault(family(self.poi_icons.seeds[sid][slot]), []).append(sid)
                    parts += list(split.values())
                score = sum(len(p) ** 2 for p in parts)
                if best is None or score < best[0]:
                    best = (score, slot, parts)
            if best is None or best[0] == sum(len(g) ** 2 for g in groups):
                break
            chosen.add(best[1])
            groups = best[2]
            if all(len(g) == 1 for g in groups):
                break
        return chosen


def pick_seed(ranked: list[tuple[float, str]], margin: float = ICON_MARGIN) -> str | None:
    """The id of the clearly best pattern, or None."""
    if not ranked:
        return None
    if len(ranked) == 1:
        return ranked[0][1] if ranked[0][0] >= ICON_MIN_SCORE else None
    if ranked[0][0] >= ICON_MIN_SCORE and ranked[0][0] - ranked[1][0] >= margin:
        return ranked[0][1]
    return None
