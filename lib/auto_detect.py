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
        for name in names:
            image = cv2.imread(path.join(icons_dir, f"{name}.webp"), cv2.IMREAD_GRAYSCALE)
            if image is None:
                continue
            image = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            keypoints, descriptors = self.sift.detectAndCompute(image, None)
            if descriptors is not None:
                self.icons[name] = (np.float32([k.pt for k in keypoints]), descriptors)

    def detect(self, gray_region: np.ndarray, screen_height: int = 1080) -> tuple[str, int] | None:
        """Returns (name, inliers) of the Nightlord shown in the picture of the portrait area, or None when it is not clear."""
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
