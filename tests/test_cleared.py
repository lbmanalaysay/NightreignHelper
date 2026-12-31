from types import SimpleNamespace

import cv2
import numpy as np

from lib.cleared import ClearedTracker, key

PLACE = SimpleNamespace(scale=1.0, x=0.0, y=0.0)
RUINS = {"x": 100, "y": 100, "category": "major_base", "label": "X: Ruins"}
CHURCH = {"x": 200, "y": 100, "category": "minor_base", "label": "X: Church - Fire"}


def picture(circle: bool):
    panel = np.full((300, 300, 3), (90, 110, 110), np.uint8)
    for at in (RUINS, CHURCH):
        if circle:
            cv2.circle(panel, (at["x"], at["y"]), 5, (40, 190, 240), -1)  # gold (BGR)
    return panel


def test_gold_circle_clears_after_two_readings_and_returns_after_three():
    tracker = ClearedTracker("resources", (1920, 1080))
    assert not tracker.update(picture(True), (0, 0), PLACE, [RUINS, CHURCH])
    assert tracker.update(picture(True), (0, 0), PLACE, [RUINS, CHURCH])
    assert tracker.keys == {key(RUINS)}  # churches are never cleared
    for _ in range(2):
        tracker.update(picture(False), (0, 0), PLACE, [RUINS])
    assert tracker.keys
    tracker.update(picture(False), (0, 0), PLACE, [RUINS])
    assert not tracker.keys
