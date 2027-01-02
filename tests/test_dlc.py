"""Patterns of The Forsaken Hollows sit beside the old ones and are marked "-DLC"."""

from os import path

from lib.map_feature import seed_number
from lib.map_view import load_map_data

MAPS = path.join(path.dirname(path.dirname(path.abspath(__file__))), "resources", "maps")


def test_only_dlc_patterns_are_marked():
    _, seeds = load_map_data(MAPS)
    old = [s for s in seeds if not s.get("dlc")]
    new = [s for s in seeds if s.get("dlc")]
    assert len(old) == 320 and len(new) == 200
    assert seed_number(old[0]) == "000" and all(seed_number(s).endswith("-DLC") for s in new)
    assert {s["nightlord"] for s in new} >= {"Harmonia", "Straghess"}
    assert sum(s["map"] == "great_hollow" for s in new) == 80 and all(s["map"] != "great_hollow" for s in old)
