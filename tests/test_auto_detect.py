import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib.auto_detect import NightlordMatcher, pick_spawn, spawn_evidence

ICONS = os.path.join(os.path.dirname(__file__), "..", "resources", "icons", "nightlords")
NAMES = ["Gladius", "Adel", "Gnoster", "Maris", "Libra", "Fulghor", "Caligo", "Heolstor"]


def test_nightlord_icon_is_recognized_when_pasted_on_a_busy_background():
    matcher = NightlordMatcher(ICONS, NAMES)
    rng = np.random.default_rng(3)
    for name in ("Gladius", "Libra", "Heolstor"):
        icon = cv2.imread(os.path.join(ICONS, f"{name}.webp"), cv2.IMREAD_GRAYSCALE)
        scene = cv2.GaussianBlur(rng.integers(60, 120, (190, 195), dtype=np.uint8), (0, 0), 2)
        icon = cv2.resize(icon, (120, 120))
        scene[30:150, 40:160] = icon
        found = matcher.detect(scene)
        assert found is not None and found[0] == name


def test_blank_area_gives_no_nightlord():
    matcher = NightlordMatcher(ICONS, NAMES)
    assert matcher.detect(np.full((190, 195), 90, np.uint8)) is None


def test_spawn_ring_found_only_where_it_is():
    image = np.full((900, 900, 3), 120, np.uint8)
    cv2.circle(image, (600, 500), 30, (220, 150, 60), -1)  # a blue disc (BGR)
    scores = spawn_evidence(image, [(300, 300), (601, 498), (700, 800)])
    assert pick_spawn(scores) == 1
    assert pick_spawn(spawn_evidence(image, [(300, 300), (700, 800)])) is None
