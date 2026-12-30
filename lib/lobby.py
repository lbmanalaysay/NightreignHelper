"""Recognizes the Expeditions menu (where the Nightlord is chosen): what was found belongs to the last expedition."""

from os import path
from typing import Callable

import cv2
import numpy as np

TITLE_X, TITLE_Y = 136, 52  # where the word "Expeditions" is on a 1920x1080 screen
MARGIN = 14
THRESHOLD = 0.75


class LobbyDetector:
    """A small picture comparison on the title only (English game text), scaled to the screen; 16:9 area in the middle."""

    def __init__(self, resources_path: str, screen_size: tuple[int, int]):
        self.template = None
        template = cv2.imread(path.join(resources_path, "lobby", "expeditions.png"), cv2.IMREAD_GRAYSCALE)
        if template is None:
            return
        width, height = screen_size
        scale = min(width / 1920, height / 1080)
        self.template = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
        left = (width - 1920 * scale) / 2 + (TITLE_X - MARGIN) * scale
        top = (height - 1080 * scale) / 2 + (TITLE_Y - MARGIN) * scale
        h, w = self.template.shape
        self.bbox = (int(left), int(top), int(left + w + 2 * MARGIN * scale) + 1, int(top + h + 2 * MARGIN * scale) + 1)

    def score(self, grab: Callable[[tuple[int, int, int, int]], np.ndarray]) -> float:
        if self.template is None:
            return 0.0
        area = cv2.cvtColor(grab(self.bbox), cv2.COLOR_BGR2GRAY)
        if area.shape[0] < self.template.shape[0] or area.shape[1] < self.template.shape[1] or area.std() < 4:
            return 0.0  # a flat (black, loading) screen matches nothing
        return float(cv2.matchTemplate(area, self.template, cv2.TM_CCOEFF_NORMED).max())

    def visible(self, grab) -> bool:
        return self.score(grab) >= THRESHOLD
