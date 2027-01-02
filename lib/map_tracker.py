"""
Finds where the in-game map is on the screen (which map variant, zoom and position) by matching it against our own map images.

The in-game map and resources/maps/*.webp use the same artwork, so SIFT features of the visible map panel can be matched to the features
of our maps, giving scale + offset (the map is never rotated). The overlay then draws its dots at exactly those positions, and follows
the game's zoom and scrolling. Everything here is independent of Qt, so it can be tested with screenshots.
"""

from dataclasses import dataclass
from os import path
from time import perf_counter

import cv2
import numpy as np

from lib.map_variant import VariantClassifier

MAP_SIZE = 1536  # pixels of resources/maps/*.webp, which is the coordinate system of the POIs
REFERENCE_SCALE = 0.5  # the reference maps are matched at half size: the map is about 0.48 of its size on a 1080p screen
# Where the in-game map panel is, as fractions of a 1920x1080 screen: (left, top, right, bottom). Only this area is looked at.
DEFAULT_PANEL = (1090 / 1920, 165 / 1080, 1835 / 1920, 920 / 1080)
MIN_INLIERS = 12
SURE_INLIERS = 40  # with this many matches on the default map the other references need not be tried
VARIANTS = ["default", "mountaintop", "crater", "rotted_woods", "noklateo", "great_hollow"]

# low: the least work (good for weak PCs), balanced: the default, full: the most responsive.
PERFORMANCE_PRESETS: dict[str, dict] = {
    "low": {"tracking_hz": 3, "process_height": 360, "max_features": 700},
    "balanced": {"tracking_hz": 8, "process_height": 480, "max_features": 1000},
    "full": {"tracking_hz": 15, "process_height": 640, "max_features": 1500},
}


@dataclass
class MapPlacement:
    """screen = map * scale + (x, y), for map coordinates in the 1536 px space of the map images."""

    variant: str
    scale: float
    x: float
    y: float
    inliers: int
    seconds: float = 0.0

    def to_screen(self, mx: float, my: float) -> tuple[float, float]:
        return mx * self.scale + self.x, my * self.scale + self.y


class MapTracker:
    _last_full = 0.0
    confirmed: str | None = None  # the map type its own special area has proven, during this expedition
    _checked_at = 0.0

    def __init__(self, maps_path: str, preset: str = "balanced", panel: tuple[float, float, float, float] = DEFAULT_PANEL):
        self.maps_path = maps_path
        self.panel = panel
        self.preset = preset
        self.sift = None
        self.references: dict[str, tuple] = {}  # variant -> (keypoint positions, descriptors)
        self.matcher = cv2.BFMatcher()
        self.last: MapPlacement | None = None
        self.classifier = VariantClassifier(maps_path)
        self.set_preset(preset)

    def set_preset(self, preset: str) -> None:
        self.preset = preset if preset in PERFORMANCE_PRESETS else "balanced"
        cfg = PERFORMANCE_PRESETS[self.preset]
        self.sift = cv2.SIFT_create(nfeatures=cfg["max_features"])
        self.references = {}  # the features depend on the settings of the detector

    def _reference(self, variant: str):
        if variant not in self.references:
            image = cv2.imread(path.join(self.maps_path, f"{variant}.webp"), cv2.IMREAD_GRAYSCALE)
            if image is None:
                self.references[variant] = (np.zeros((0, 2), np.float32), None)
            else:
                small = cv2.resize(image, None, fx=REFERENCE_SCALE, fy=REFERENCE_SCALE, interpolation=cv2.INTER_AREA)
                keypoints, descriptors = self.sift.detectAndCompute(small, None)
                self.references[variant] = (np.float32([k.pt for k in keypoints]).reshape(-1, 2), descriptors)
        return self.references[variant]

    def panel_rect(self, width: int, height: int) -> tuple[int, int, int, int]:
        # The interface scales with the height of the screen, and is centered horizontally.
        unit = height / 1080
        center_shift = (width - 1920 * unit) / 2
        left, top, right, bottom = self.panel
        return int(left * 1920 * unit + center_shift), int(top * 1080 * unit), int(right * 1920 * unit + center_shift), int(bottom * 1080 * unit)

    def locate(self, gray: np.ndarray, variants: list[str] | None = None, origin: tuple[int, int] | None = None) -> MapPlacement | None:
        """
        Finds the map in a grayscale screenshot. `variants` are the map images to try (all of them when not given, which is only needed
        for the first detection; afterwards the known variant is enough, which is five times faster).
        """
        started = perf_counter()
        if origin is None:
            height, width = gray.shape[:2]
            x0, y0, x1, y1 = self.panel_rect(width, height)
            panel = gray[y0:y1, x0:x1]
        else:  # `gray` is already only the map panel (cheaper to grab), whose top-left corner is at `origin` on the screen
            x0, y0 = origin
            panel = gray
        if panel.size == 0 or panel.mean() < 20 or panel.std() < 15:  # black or flat picture (loading screen, logo, map closed): nothing to find
            return None
        factor = min(1.0, PERFORMANCE_PRESETS[self.preset]["process_height"] / panel.shape[0])
        small = cv2.resize(panel, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA) if factor < 1 else panel
        keypoints, descriptors = self.sift.detectAndCompute(small, None)
        if descriptors is None or len(keypoints) < MIN_INLIERS:
            return None
        points = np.float32([k.pt for k in keypoints])
        best: MapPlacement | None = None
        for variant in variants or VARIANTS:
            ref_points, ref_descriptors = self._reference(variant)
            if ref_descriptors is None or len(ref_points) < MIN_INLIERS:
                continue
            matches = self.matcher.knnMatch(ref_descriptors, descriptors, k=2)
            good = [m[0] for m in matches if len(m) == 2 and m[0].distance < 0.75 * m[1].distance]
            if len(good) < MIN_INLIERS:
                continue
            src = ref_points[[m.queryIdx for m in good]]
            dst = points[[m.trainIdx for m in good]]
            transform, inliers = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.0)
            count = int(inliers.sum()) if inliers is not None else 0
            if transform is None or count < MIN_INLIERS:
                continue
            scale_small = float(np.hypot(transform[0, 0], transform[1, 0]))
            placement = MapPlacement(
                variant,
                scale=0.0,
                x=float(transform[0, 2]) / factor + x0,
                y=float(transform[1, 2]) / factor + y0,
                inliers=count,
            )
            # The reference is at half size, so one map pixel is REFERENCE_SCALE reference pixels:
            placement.scale = scale_small * REFERENCE_SCALE / factor
            if not 0.1 * panel.shape[0] / 755 <= placement.scale <= 6 * panel.shape[0] / 755:  # an impossible size is a false match
                continue
            if best is None or placement.inliers > best.inliers:
                best = placement
            if variants is None and variant == "default" and count >= SURE_INLIERS:
                break  # the position is certain; which of the five maps it is gets decided by check_type
        if best is not None:
            if variants is None:
                self.check_type(panel, best, (x0, y0))
            best.seconds = perf_counter() - started
            self.last = best
        return best

    def forget(self) -> None:
        """A new expedition: the map type has to be proven again."""
        self.last, self.confirmed, self._checked_at = None, None, 0.0

    def check_type(self, gray: np.ndarray, placement: MapPlacement, origin: tuple[int, int] | None = None) -> MapPlacement:
        """
        The feature match gives the position but often the wrong map type, since the maps share most of their artwork: the type is
        decided by the area where each special map differs from the default one.
        """
        now = perf_counter()
        if placement.variant == "great_hollow":  # its own artwork: nothing to tell apart
            self.confirmed, self._checked_at = placement.variant, now
            return placement
        if self.confirmed == placement.variant and now - self._checked_at < 0.5:
            return placement
        if origin is None:
            x0, y0, x1, y1 = self.panel_rect(gray.shape[1], gray.shape[0])
            panel = gray[y0:y1, x0:x1]
        else:
            (x0, y0), panel = origin, gray
        scores = self.classifier.scores(panel, placement.scale, placement.x - x0, placement.y - y0)
        kind = self.classifier.classify(scores, self.confirmed)
        if kind is not None:
            self.confirmed, self._checked_at = kind, now
            placement.variant = kind
        return placement

    def track(self, gray: np.ndarray, origin: tuple[int, int] | None = None, only: str | None = None) -> MapPlacement | None:
        """
        Follows the map once it has been found: only the known variant is tried, and if that fails all of them are (the map changed).
        With `only` (the player chose the map type) just that map is tried, which is faster and cannot pick a wrong one.
        """
        if only in VARIANTS:
            return self.locate(gray, [only], origin)
        if self.last is not None:
            placement = self.locate(gray, [self.last.variant], origin)
            if placement is not None:
                return self.check_type(gray, placement, origin)
            # Trying all the maps is five times slower, so after a miss (fast zooming blurs the map) it is only done once a second
            if perf_counter() - self._last_full < 1.0:
                return None
        self._last_full = perf_counter()
        return self.locate(gray, None, origin)
