import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import detailed_scaling as ds
from lib.characters import find_character_by_name, load_all_character_specs
from lib.constants import DEFAULT_LANGUAGE

RESOURCES = os.path.join(os.path.dirname(__file__), "..", "resources")
load_all_character_specs(RESOURCES, DEFAULT_LANGUAGE)

KATANA = {"type": "armament", "STR": 13, "DEX": 73, "INT": 0, "FAI": 0, "ARC": 0}
STAFF = {"type": "armament", "STR": 0, "DEX": 0, "INT": 100, "FAI": 0, "ARC": 0}


def test_basic_icons_strongest_first_and_skip_zero():
    assert ds.get_basic_label_icons({}, KATANA) == [ds.ATTRIBUTE_ICONS["DEX"], ds.ATTRIBUTE_ICONS["STR"]]
    assert ds.get_basic_label_icons({}, {"type": "item"}) == []


def test_advanced_text_marks_favored_attributes():
    duchess = find_character_by_name("Duchess")  # best attributes: INT 42, DEX 41
    text = ds.get_advanced_label_text(duchess, KATANA)
    assert text.splitlines()[0] == "Duchess (INT 42/DEX 41)"
    assert text.splitlines()[1] == f"STR 13/{ds.FAVORED_ICON}DEX 73/{ds.FAVORED_ICON}INT --/FAI --/ARC --"


def test_tie_keeps_attribute_order():
    recluse = find_character_by_name("Recluse")  # INT and FAI are both 51
    assert ds.get_advanced_label_text(recluse, STAFF).splitlines()[0] == "Recluse (INT 51/FAI 51)"


def test_character_without_numeric_table_uses_letter_ratings():
    scholar = find_character_by_name("Scholar")  # DLC character
    text = ds.get_advanced_label_text(scholar, STAFF)
    assert text.splitlines()[0].startswith("Scholar (ARC S/")


def test_non_armament_has_no_text():
    assert ds.get_advanced_label_text(find_character_by_name("Wylder"), {"type": "talisman"}) == ""
