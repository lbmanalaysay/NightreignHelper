from types import SimpleNamespace

import cv2
import numpy as np

from lib.cleared import ClearedTracker, key

PLACE = SimpleNamespace(variant="default", scale=0.48, x=0.0, y=0.0)  # the normal zoom on a 1080p screen
RUINS = {"x": 100 / 0.48, "y": 100 / 0.48, "category": "major_base", "label": "X: Ruins"}
CHURCH = {"x": 200 / 0.48, "y": 100 / 0.48, "category": "minor_base", "label": "X: Church - Fire"}


def picture(circle: bool):
    panel = np.full((300, 300, 3), (90, 110, 110), np.uint8)
    for at in (RUINS, CHURCH):
        if circle:
            cv2.circle(panel, (round(at["x"] * 0.48), round(at["y"] * 0.48)), 5, (40, 190, 240), -1)  # gold (BGR)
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


def test_field_boss_is_found_beside_its_point_and_a_grace_is_not_a_dragon():
    boss = {"x": 150 / 0.48, "y": 150 / 0.48, "category": "field_boss", "label": "X: Dragon"}
    tracker = ClearedTracker("resources", (1920, 1080))
    dragon = cv2.imread("resources/cleared/dragon_gray_64.png")
    panel = picture(False)
    panel[126:149, 126:149] = dragon  # drawn up and to the left of the point, as the game often does
    assert tracker.look(panel, (0, 0), PLACE, [boss]) == {key(boss): True}
    assert len(tracker.positions) == 1 and tracker.positions[0].startswith("default,X: Dragon,")  # the dot is off its icon
    tracker.look(panel, (0, 0), PLACE, [boss])
    assert len(tracker.positions) == 1  # written down once
    land = cv2.resize(cv2.imread("resources/maps/default.webp"), None, fx=0.48, fy=0.48, interpolation=cv2.INTER_AREA)
    grace = land[200:500, 200:500].copy()
    grace[136:165, 136:165] = cv2.imread("tests/data/grace.png")  # a site of grace as the game draws it
    assert tracker.look(grace, (0, 0), PLACE, [boss]) == {key(boss): False}


def test_zoomed_map_is_not_judged():
    zoomed = SimpleNamespace(scale=1.2, x=0.0, y=0.0)
    assert ClearedTracker("resources", (1920, 1080)).look(picture(True), (0, 0), zoomed, [RUINS]) == {}


def test_blue_rise_is_cleared_and_dark_rise_is_not():
    rise = {"x": 40 / 0.48, "y": 45 / 0.48, "category": "minor_base", "label": "X: Sorcerer's Rise"}
    tracker = ClearedTracker("resources", (1920, 1080))
    for name, expected in (("rise_cleared", True), ("rise_dark", False)):
        tower = cv2.imread(f"tests/data/{name}.png")  # cut from a screenshot, the point of the pattern in the middle
        panel = np.full((300, 300, 3), (90, 110, 110), np.uint8)
        panel[: tower.shape[0], : tower.shape[1]] = tower
        assert tracker.look(panel, (0, 0), PLACE, [rise]) == {key(rise): expected}


def test_township_and_hidden_places_are_left_alone():
    labels = ("X: Township", "X: Church - Normal", "X: Small Camp - Beastmen")
    places = [{**CHURCH, "label": label} for label in labels]
    assert ClearedTracker("resources", (1920, 1080)).look(picture(True), (0, 0), PLACE, places) == {}


def test_rotted_woods_boss_is_cleared_like_a_field_boss():
    boss = {"x": 150 / 0.48, "y": 150 / 0.48, "category": "rotted_woods", "label": "Center: Putrid Ancestral Followers"}
    panel = picture(False)
    panel[126:149, 126:149] = cv2.imread("resources/cleared/dragon_red_64.png")
    assert ClearedTracker("resources", (1920, 1080)).look(panel, (0, 0), PLACE, [boss]) == {key(boss): True}
