from lib.labels import simple_poi


def test_simple_poi():
    assert simple_poi("Below Summonwater Hawk: Church - Normal") == "Church"
    assert simple_poi("Minor Erdtree: Fort - Crystalians") == "Fort - Crystalians"
    assert simple_poi("Lake: Sorcerer's Rise - Above Door") == "Sorcerer's Rise"
