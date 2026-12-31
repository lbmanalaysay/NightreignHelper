"""
Tells the map types apart. The five maps share most of their artwork, so the feature matcher finds the right zoom and position with
almost any of them but often picks the wrong type. Each special map differs from the default one in one area, so only that area is
compared, block by block (which ignores the icons, the night circle and the overlay drawn over parts of it).
"""

from os import path

import cv2
import numpy as np

SIZE = 768   # the maps are compared at half size
BLOCK = 32
# Where each special map differs from the default one, in the 1536 px space of the map images: (left, top, right, bottom)
AREAS = {
    "crater": (530, 207, 1018, 760),
    "rotted_woods": (780, 780, 1330, 1300),
    "noklateo": (160, 812, 730, 1320),
    "mountaintop": (190, 195, 737, 773),
}
MIN_BLOCKS = 12      # less of an area than this on screen (zoomed in) is not enough to judge it
MIN_SCORE = 0.12     # how much better than the default map the special one has to match
MIN_WINS = 0.6       # ... and in how many of the blocks
MIN_MATCH = 0.25     # the winner also has to really look like the screen, or this is not the map at all


def _ncc(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean()
    b = b - b.mean()
    denominator = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum()) / denominator if denominator > 1e-6 else 0.0


class VariantClassifier:
    def __init__(self, maps_path: str):
        self.maps_path = maps_path
        self._blocks: dict[str, list] | None = None  # variant -> [(y, x, special block, default block)]

    def _load(self, name: str) -> np.ndarray | None:
        image = cv2.imread(path.join(self.maps_path, f"{name}.webp"), cv2.IMREAD_GRAYSCALE)
        if image is None:
            return None
        image = cv2.resize(image, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(image, (0, 0), 1.0).astype(np.float32)

    def _prepare(self) -> dict[str, list]:
        if self._blocks is None:
            self._blocks = {}
            default = self._load("default")
            for variant, (left, top, right, bottom) in AREAS.items():
                special = self._load(variant)
                if special is None or default is None:
                    continue
                blocks = []
                for y in range(top // 2, bottom // 2 - BLOCK + 1, BLOCK):
                    for x in range(left // 2, right // 2 - BLOCK + 1, BLOCK):
                        s, d = special[y:y + BLOCK, x:x + BLOCK], default[y:y + BLOCK, x:x + BLOCK]
                        if _ncc(s, d) < 0.6:  # only blocks that actually look different on the two maps
                            blocks.append((y, x, s, d))
                self._blocks[variant] = blocks
        return self._blocks

    def _warp(self, panel: np.ndarray, scale: float, x: float, y: float) -> tuple[np.ndarray, np.ndarray]:
        """The picture of the panel brought back onto the map images (half size), and which part of them it covers."""
        self._prepare()
        matrix = np.float32([[scale * 2, 0, x], [0, scale * 2, y]])
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        seen = cv2.warpAffine(panel, matrix, (SIZE, SIZE), flags=flags, borderValue=0)
        seen = cv2.GaussianBlur(seen, (0, 0), 1.0).astype(np.float32)
        visible = cv2.warpAffine(np.full(panel.shape[:2], 255, np.uint8), matrix, (SIZE, SIZE), flags=flags, borderValue=0)
        return seen, visible

    def scores(self, panel: np.ndarray, scale: float, x: float, y: float) -> dict[str, tuple[float, float, float, float] | None]:
        """
        `panel` is the grayscale picture of the map panel, in which panel = map * scale + (x, y).
        Returns (score, share of blocks won, match with it, match with the default) per special map, or None where too little of its area is visible.
        """
        self._prepare()
        seen, visible = self._warp(panel, scale, x, y)
        result: dict[str, tuple[float, float, float, float] | None] = {}
        for variant, blocks in self._blocks.items():
            differences = []
            for by, bx, special, default in blocks:
                if visible[by:by + BLOCK, bx:bx + BLOCK].min() < 255:
                    continue
                block = seen[by:by + BLOCK, bx:bx + BLOCK]
                if block.std() < 4:
                    continue
                differences.append((_ncc(block, special), _ncc(block, default)))
            if len(differences) < MIN_BLOCKS:
                result[variant] = None
                continue
            pairs = np.array(differences)
            d = pairs[:, 0] - pairs[:, 1]
            result[variant] = (float(np.median(d)), float((d > 0).mean()), float(np.median(pairs[:, 0])), float(np.median(pairs[:, 1])))
        return result

    @staticmethod
    def classify(scores: dict, previous: str | None = None) -> str | None:
        """
        The map type, or None when the visible part of the map is not enough to tell. `previous` is the type proven earlier,
        which is kept while its own area is off screen (zoomed in).
        """
        found = [(s[0], v) for v, s in scores.items() if s is not None and s[0] >= MIN_SCORE and s[1] >= MIN_WINS and s[2] >= MIN_MATCH]
        if found:
            return max(found)[1]
        seen = [s for s in scores.values() if s is not None]
        if seen and len(seen) == len(scores) and float(np.median([s[3] for s in seen])) >= MIN_MATCH:
            return "default"  # every special area is visible and shows the default map
        if previous == "default" or (previous in scores and scores[previous] is None):
            return previous
        return None
