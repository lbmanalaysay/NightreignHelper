"""
Built-in "Detailed Scaling" mode, toggled with a button in the control window.

Based on the "detailed scaling" extension by SKCrawford (extensions/detailed_scaling.py), reworked to work for every character
(including the ones added by the DLC) and in every language.

- Basic mode: one icon per scaling attribute of the armament, strongest first.
- Advanced text: a line with the character's favored attributes, and a line with the armament's scaling values, where the
  attributes favored by the character are marked with a star.
"""

ATTRIBUTES: list[str] = ["STR", "DEX", "INT", "FAI", "ARC"]

# How many icons to display in the armament's graphic, in descending order of scaling.
HOW_MANY_ICONS: int = 5
# How many of the character's best attributes are considered "favored".
HOW_MANY_FAVORED_ATTRS: int = 2

FAVORED_ICON = "\u2b50"  # star
ATTRIBUTE_ICONS: dict[str, str] = {
    "STR": "\U0001f4aa",  # flexed bicep
    "DEX": "\U0001f91a",  # hand
    "INT": "\U0001f393",  # mortarboard
    "FAI": "\U0001f506",  # sun
    "ARC": "\U0001f4ab",  # shooting star
}

# Level 15 starting attributes of each nightfarer (STR, DEX, INT, FAI, ARC), keyed by the English name. They may change through the demon merchant.
# Characters that are not listed here fall back to the letter ratings of resources/characters.json.
BASE_ATTRIBUTES: dict[str, tuple[int, int, int, int, int]] = {
    "WYLDER": (50, 40, 15, 15, 10),
    "GUARDIAN": (39, 29, 10, 21, 10),
    "IRONEYE": (19, 57, 7, 13, 13),
    "DUCHESS": (11, 41, 42, 27, 11),
    "RAIDER": (68, 19, 3, 12, 10),
    "REVENANT": (21, 21, 30, 51, 12),
    "RECLUSE": (12, 19, 51, 51, 10),
    "EXECUTOR": (25, 63, 8, 6, 28),
}

_RATING_VALUES = {"S": 32, "A": 16, "B": 8, "C": 4, "D": 2, "E": 1}


def _best_attributes(values: dict[str, int], how_many: int) -> list[str]:
    # Python's sort is stable, so ties keep the STR, DEX, INT, FAI, ARC order.
    return sorted(ATTRIBUTES, key=lambda attr: values[attr], reverse=True)[:how_many]


def get_character_attributes(character_spec: dict) -> tuple[dict[str, str], list[str]]:
    """
    Returns how each of the character's best attributes should be displayed (e.g. {"STR": "50"}), and the names of those attributes,
    strongest first.
    """
    name = str(character_spec.get("name_en", character_spec.get("name", ""))).upper()
    if name in BASE_ATTRIBUTES:
        values = dict(zip(ATTRIBUTES, BASE_ATTRIBUTES[name]))
        best = _best_attributes(values, HOW_MANY_FAVORED_ATTRS)
        return {attr: str(values[attr]) for attr in best}, best
    ratings = {attr: character_spec.get(attr, "") for attr in ATTRIBUTES}
    best = _best_attributes({attr: _RATING_VALUES.get(ratings[attr], 0) for attr in ATTRIBUTES}, HOW_MANY_FAVORED_ATTRS)
    return {attr: ratings[attr] or "--" for attr in best}, best


def _armament_attributes(grabbable_spec: dict) -> dict[str, int]:
    return {attr: int(grabbable_spec.get(attr, 0) or 0) for attr in ATTRIBUTES}


def get_basic_label_icons(character_spec: dict, grabbable_spec: dict) -> list[str]:
    if grabbable_spec.get("type") != "armament":
        return []
    values = _armament_attributes(grabbable_spec)
    return [ATTRIBUTE_ICONS[attr] for attr in _best_attributes(values, HOW_MANY_ICONS) if values[attr] > 0]


def get_advanced_label_text(character_spec: dict, grabbable_spec: dict) -> str:
    if grabbable_spec.get("type") != "armament":
        return ""
    display, favored = get_character_attributes(character_spec)
    character_name = str(character_spec.get("name", "")).title()
    character_line = f"{character_name} ({'/'.join(f'{attr} {display[attr]}' for attr in favored)})"

    values = _armament_attributes(grabbable_spec)
    armament_line = "/".join(f"{FAVORED_ICON if attr in favored else ''}{attr} {values[attr] if values[attr] > 0 else '--'}" for attr in ATTRIBUTES)
    return f"{character_line}\n{armament_line}"
