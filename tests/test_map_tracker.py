from os import path

import cv2
import numpy as np
import pytest

from lib.map_tracker import MapTracker

MAPS = path.join(path.dirname(path.dirname(path.abspath(__file__))), "resources", "maps")


@pytest.mark.parametrize("scale,x,y", [(0.48, 1091.0, 175.0), (0.9, 700.0, 100.0)])
def test_locates_map_drawn_on_a_fake_screen(scale, x, y):
    # Draw the crater map as the game would (scaled, at an offset) on a noisy 1080p screen and find it again
    screen = np.random.default_rng(1).integers(40, 90, (1080, 1920), dtype=np.uint8)
    image = cv2.imread(path.join(MAPS, "crater.webp"), cv2.IMREAD_GRAYSCALE)
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    h, w = small.shape
    x0, y0 = int(x), int(y)
    # only what is inside the map panel of the screen is visible, like in the game
    screen[y0 : y0 + h, x0 : x0 + w][: 1080 - y0, : 1920 - x0] = small[: 1080 - y0, : 1920 - x0]
    placement = MapTracker(MAPS, "full").locate(screen)
    assert placement is not None and placement.variant == "crater"
    assert abs(placement.scale - scale) < 0.02
    assert abs(placement.x - x) < 6 and abs(placement.y - y) < 6


def test_no_map_gives_none():
    blank = np.random.default_rng(2).integers(0, 255, (1080, 1920), dtype=np.uint8)
    assert MapTracker(MAPS).locate(blank) is None
