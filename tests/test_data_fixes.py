import json
from os import path

import numpy as np

from lib.labels import poi_text

MAPS = path.join(path.dirname(__file__), "..", "resources", "maps", "maps.json")


def seeds():
    with open(MAPS, encoding="utf-8") as file:
        return json.load(file)["seeds"]


def test_every_seed_has_two_night_circles_and_no_fake_buildings():
    for seed in seeds():
        assert sum(p["category"] == "night_circle" for p in seed["pois"]) == 2
        assert not any("Fake Building" in p["label"] for p in seed["pois"])


def test_ids_start_at_zero_like_the_official_numbering():
    ids = [s["id"] for s in seeds()]
    assert ids[0] == "000" and ids[-1] == "319"


def test_special_maps_have_their_fixed_bosses():
    for seed in seeds():
        fixed = {"mountaintop": 8, "crater": 7, "noklateo": 8}.get(seed["map"])
        if fixed:
            assert sum(p["label"].startswith(seed["map"].title() + ": ") for p in seed["pois"]) == fixed


def test_night_circle_text_is_short():
    assert poi_text("night_circle", "Night 2: 2. Outland Commander", "tiny") == "N2 Outland"
    assert len(poi_text("night_circle", "Night 2: 2. Outland Commander", "short")) <= 20


def test_black_picture_is_not_a_map(tmp_path):
    from lib.map_tracker import MapTracker

    tracker = MapTracker(path.join(path.dirname(MAPS)))
    assert tracker.locate(np.zeros((755, 745), np.uint8), None, (1090, 165)) is None
