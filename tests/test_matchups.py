import json
from os import path

from lib.labels import NIGHTLORD_BOSS

RESOURCES = path.join(path.dirname(path.dirname(path.abspath(__file__))), "resources")


def test_every_nightlord_has_matchups_with_an_icon_for_each():
    with open(path.join(RESOURCES, "matchups.json"), encoding="utf-8") as file:
        data = json.load(file)
    assert set(NIGHTLORD_BOSS) <= set(data)
    for entry in data.values():
        for names in entry.values():
            for name in names:
                assert path.exists(path.join(RESOURCES, "icons", "damage", f"{name}.png")), name
        assert not set(entry["weak"]) & set(entry["immune"] + entry["resist"])
