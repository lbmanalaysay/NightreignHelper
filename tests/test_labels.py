import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib.labels import CATEGORY_COLORS, LEVELS, NIGHTLORD_BOSS, contrast_against_black, nightlord_label, poi_text, split_value

MAPS = os.path.join(os.path.dirname(__file__), "..", "resources", "maps", "maps.json")


def test_examples_from_the_requirements():
    assert poi_text("minor_base", "X: Small Camp - Caravans and Nobles", "short") == "Caravan"
    assert poi_text("minor_base", "X: Small Camp - Caravans", "tiny") == "Caravan"
    assert poi_text("minor_base", "X: Sorcerer's Rise - Fleeing Stump", "tiny") == "Stump"
    assert poi_text("minor_base", "X: Sorcerer's Rise - Fleeing Stump", "short") == "Fleeing Stump"
    assert poi_text("minor_base", "X: Sorcerer's Rise - Fleeing Stump", "full") == "SR - Fleeing Stump"
    assert poi_text("minor_base", "X: Difficult Sorcerer's Rise - Imp Statue, Windy Trees, Second Floor", "short") == "Hard Rise"
    assert poi_text("major_base", "X: Ruins - Erdtree Burial Watchdogs", "short") == "Watchdogs"
    assert poi_text("major_base", "X: Ruins - Erdtree Burial Watchdogs", "tiny") == "Watchdogs"
    assert poi_text("major_base", "X: Great Church - Fire Monk", "tiny") == "Monk"
    assert poi_text("field_boss", "X: Magma Wyrm", "tiny") == "Wyrm"
    assert poi_text("major_base", "X: Ruins - Erdtree Burial Watchdogs", "full") == "Ruins - Erdtree Burial Watchdogs"


def test_overrides_win():
    overrides = {"Erdtree Burial Watchdogs": {"tiny": "Wtchdogs"}, "Caravan": {"short": "Caravan!"}}
    assert poi_text("major_base", "X: Ruins - Erdtree Burial Watchdogs", "tiny", overrides) == "Wtchdogs"
    assert poi_text("minor_base", "X: Small Camp - Caravans", "short", overrides) == "Caravan!"


def test_every_label_in_the_data_gets_shorter_and_stays_readable():
    seeds = json.load(open(MAPS, encoding="utf-8"))["seeds"]
    seen = {(p["category"], p["label"]) for s in seeds for p in s["pois"]}
    for category, label in seen:
        full, short, tiny = (poi_text(category, label, level) for level in LEVELS)
        assert short and tiny
        assert len(short) <= 20 and len(tiny) <= 14, (label, short, tiny)
        assert len(short) <= len(split_value(label)) or category == "spawn"
        assert len(tiny) <= len(short) + 1


def test_tiny_labels_of_one_category_stay_distinguishable():
    seeds = json.load(open(MAPS, encoding="utf-8"))["seeds"]
    values = {c: {split_value(p["label"]) for s in seeds for p in s["pois"] if p["category"] == c} for c in ("evergaol", "boss", "field_boss", "castle")}
    for category, vals in values.items():
        tinies = [poi_text(category, "X: " + v, "tiny") for v in vals]
        assert len(set(tinies)) == len(tinies), (category, sorted(tinies))


def test_colors_are_readable_and_nightlords_have_boss_names():
    assert all(contrast_against_black(c) >= 7 for c in CATEGORY_COLORS.values())
    assert len(set(CATEGORY_COLORS.values())) == len(CATEGORY_COLORS)
    seeds = json.load(open(MAPS, encoding="utf-8"))["seeds"]
    assert {s["nightlord"] for s in seeds} == set(NIGHTLORD_BOSS)
    assert nightlord_label("Gladius") == "Tricephalos (Gladius)" and nightlord_label("Adel", show_name=False) == "Gaping Jaw"
