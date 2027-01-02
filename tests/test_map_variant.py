"""The map type is decided by the area where each special map differs, and unchanged text is recognized as such."""

from os import path

import cv2
import numpy as np
import pytest

from lib.map_tracker import VARIANTS, MapTracker
from lib.misc import same_picture

MAPS = path.join(path.dirname(path.dirname(path.abspath(__file__))), "resources", "maps")


LIMVELD = [v for v in VARIANTS if v != "great_hollow"]  # the Great Hollow shares no artwork with Limveld


@pytest.mark.parametrize("variant", LIMVELD)
def test_wrong_map_type_is_corrected(variant):
    """The maps share so much that a wrong one still matches; its own area has to put the type right."""
    image = cv2.imread(path.join(MAPS, f"{variant}.webp"), cv2.IMREAD_GRAYSCALE)
    panel = cv2.resize(image, None, fx=0.48, fy=0.48, interpolation=cv2.INTER_AREA)
    tracker = MapTracker(MAPS, "full")
    for wrong in LIMVELD:
        tracker.forget()
        placement = tracker.locate(panel, [wrong], (0, 0))
        assert tracker.check_type(panel, placement, (0, 0)).variant == variant


@pytest.mark.parametrize("variant", ["default", "great_hollow"])
def test_great_hollow_and_limveld_are_told_apart(variant):
    image = cv2.imread(path.join(MAPS, f"{variant}.webp"), cv2.IMREAD_GRAYSCALE)
    panel = cv2.resize(image, None, fx=0.55, fy=0.55, interpolation=cv2.INTER_AREA)
    assert MapTracker(MAPS, "full").locate(panel, None, (0, 0)).variant == variant


def test_same_picture_sees_a_changed_name():
    def text(name):
        picture = np.full((32, 384), 255, np.uint8)
        cv2.putText(picture, name, (4, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 0, 2)
        return picture

    assert not same_picture(None, text("Greatsword"))
    assert same_picture(text("Greatsword"), text("Greatsword"))
    assert not same_picture(text("Lordsworn's Greatsword"), text("Lordsworn's Straight Sword"))
