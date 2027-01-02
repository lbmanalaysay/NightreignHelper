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
    assert ids[0] == "000" and [s["id"] for s in seeds() if not s.get("dlc")][-1] == "319"
    assert len(set(ids)) == len(ids) == 520 and sum(bool(s.get("dlc")) for s in seeds()) == 200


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


def test_normal_churches_and_small_camps_are_hidden_except_caravans():
    from lib.labels import hidden_label

    assert hidden_label({"category": "minor_base", "label": "X: Church - Normal"})
    assert hidden_label({"category": "minor_base", "label": "X: Small Camp - Dogs"})
    assert not hidden_label({"category": "minor_base", "label": "X: Small Camp - Caravans"})
    assert not hidden_label({"category": "major_base", "label": "X: Camp - Royal Army Knights"})


def test_language_names_are_readable():
    from lib.constants import LANGUAGE_NAMES, LANGUAGES

    assert set(LANGUAGES) == set(LANGUAGE_NAMES) and LANGUAGE_NAMES["engus"] == "English"


def test_evergaol_and_field_boss_places():
    seeds = {s["id"]: s for s in json.load(open(MAPS, encoding="utf-8"))["seeds"]}
    where = {p["label"].split(":")[0]: (p["x"], p["y"], p["category"]) for p in seeds["019"]["pois"] if p["category"] in ("evergaol", "field_boss")}
    assert where["Mistwood"][:2] == (1213.5, 749.0)
    assert where["Northeast Tunnel Entrance"][:2] == (970.0, 556.0) and where["Mistwood"][2] == "evergaol"
    assert where["Mistwood Spectral Hawk"][:2] == (1043.8, 1198.1) and where["Lake Field Boss"][:2] == (663.8, 1095.0)


def test_night_boss_labels_by_length():
    from lib.labels import poi_text

    label = "Night 1: 1. Demi-Human Queen and Swordmaster"
    assert poi_text("night_circle", label, "tiny") == "N1 Queen & Sword"
