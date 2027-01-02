"""
Labels of the map overlay: shorter texts (3 levels), readable category colors and the Nightlord names.

Levels: "full" (as in the data), "short" (what is there, recognizable) and "tiny" (as short as possible, e.g. "Wtchdgs" for Watchdogs).
Anything can be changed with a `label_overrides.json` file: {"Erdtree Burial Watchdogs": {"short": "Watchdogs", "tiny": "Wtchdogs"}}.
"""

from json import load
from re import sub

LEVELS = ["full", "short", "tiny"]

# Nightlord -> boss name, as listed on https://eldenring.wiki.gg/wiki/Nightlords
NIGHTLORD_BOSS: dict[str, str] = {
    "Gladius": "Tricephalos",
    "Adel": "Gaping Jaw",
    "Gnoster": "Sentient Pest",
    "Maris": "Augur",
    "Libra": "Equilibrious Beast",
    "Fulghor": "Darkdrift Knight",
    "Caligo": "Fissure in the Fog",
    "Heolstor": "Night Aspect",
    "Harmonia": "Balancers",  # The Forsaken Hollows
    "Straghess": "Dreglord",
}


def nightlord_label(name: str, show_name: bool = True) -> str:
    """'Tricephalos (Gladius)'. Unknown names are returned as they are."""
    boss = NIGHTLORD_BOSS.get(name)
    if boss is None:
        return name
    return f"{boss} ({name})" if show_name else boss


# Colors of the categories. They are drawn with a dark outline, and all of them have a contrast of at least 7:1 against black.
CATEGORY_COLORS: dict[str, str] = {
    "spawn": "#3ddc84",
    "castle": "#ffb02e",
    "major_base": "#4db6ff",
    "minor_base": "#6fe3d0",
    "evergaol": "#d38bff",
    "boss": "#ff6e66",
    "field_boss": "#ff9fb2",
    "rotted_woods": "#d2ad84",
    "night_circle": "#ffffff",
    "other": "#d9dee8",
}
CATEGORY_NAMES: dict[str, str] = {
    "spawn": "Spawn", "castle": "Castle", "major_base": "Major bases", "minor_base": "Minor bases", "evergaol": "Evergaols",
    "boss": "Arena bosses", "field_boss": "Field bosses", "rotted_woods": "Rotted woods", "night_circle": "Night circles", "other": "Other",
}


def contrast_against_black(color: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return (0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b) + 0.05) / 0.05


# What is there, in a short recognizable form. The words in front of " - " (Camp, Fort, Ruins...) are dropped first.
SHORT: dict[str, str] = {
    # castle / evergaols / bosses
    "Banished Knights": "Banished Kn", "Crucible Knights": "Crucible Kn", "Trolls": "Trolls",
    "Ancient Dragon": "Anc. Dragon", "Beastly Brigade": "Beastly", "Beastmen of Farum Azula": "Beastmen", "Bloodhound Knight": "Bloodhound",
    "Crucible Knight with Spear": "Crucible Spear", "Crucible Knight with Sword": "Crucible Sword", "Dragonkin Soldier": "Dragonkin",
    "Godskin Apostle": "Apostle", "Grave Warden Duelist": "Duelist", "Nox Warriors": "Nox", "Stoneskin Lords": "Stoneskin",
    "Ancient Hero of Zamor": "Zamor Hero", "Bell Bearing Hunter": "BB Hunter", "Black Knife Assassin": "BK Assassin", "Grafted Scion": "Scion",
    "Leonine Misbegotten": "Leonine", "Royal Revenant": "Revenant", "Ancestor Spirit": "Ancestor", "Black Blade Kindred": "BB Kindred",
    "Death Rite Bird": "Death Bird", "Demi-Human Queen": "Demi Queen", "Draconic Tree Sentinel": "Drac. Sentinel", "Erdtree Avatar": "Avatar",
    "Flying Dragon": "Fly Dragon", "Golden Hippopotamus": "Hippo", "Miranda Blossom": "Miranda", "Night's Cavalry": "Cavalry",
    "Demi-Human Swordmaster": "Swordmaster", "Giant Crows": "Crows", "Ice Dragon": "Ice Dragon", "Fire Prelates": "Prelates",
    "Fallingstar Beast": "Fallingstar", "Valiant Gargoyle": "Gargoyle", "Headless Troll": "Headless", "Black Knife Assassin": "BK Assassin",
    "Royal Carian Knight": "Carian Kn", "Tree Sentinel": "Sentinel", "Ulcerated Tree Spirit": "Ulcerated", "Putrid Ancestral Followers": "Putrid Anc.",
    # major bases (after removing "Camp - ", "Fort - ", ...)
    "Flame Chariots": "Chariots", "Frenzied Flame Troll": "Frenzy Troll", "Redmane Knights": "Redmane", "Royal Army Knights": "Royal Army",
    "Abductor Virgin": "Abductor", "Guardian Golem": "Golem", "Lordsworn Captain": "Lordsworn", "Mausoleum Knight": "Mausoleum",
    "Oracle Envoys": "Envoys", "Albinauric Archers": "Alb. Archers", "Ancient Heroes of Zamor": "Zamor Heroes", "Depraved Perfumer": "Dep. Perfumer",
    "Erdtree Burial Watchdogs": "Watchdogs", "Sanguine Noble": "Sanguine",
    # minor bases
    "Artist's Shack": "Artist", "Minor Erdtree": "Mini Erdtree", "Summonwater Approach": "Summonwater", "Northeast Mistwood": "NE Mistwood",
    "Northwest Mistwood": "NW Mistwood", "Northeast Stormhill": "NE Stormhill", "Northwest Stormhill": "NW Stormhill", "South Lake": "S Lake",
    "South Mistwood": "S Mistwood", "West Mistwood": "W Mistwood",
    "Caravans": "Caravan", "Caravans and Nobles": "Caravan", "Dogs and Soldiers": "Dogs+Soldiers", "Nobles and Soldiers": "Nobles",
    "Rats and Demi-Humans": "Rats", "Wandering Nobles": "Nobles", "Foot Soldiers": "Soldiers",
    # The Forsaken Hollows
    "Battlefield Commander": "Battle Cmdr",
    "Demi-Human Queen and Swordmaster": "Queen & Sword",
    "Crucible Knight and Golden Hippopotamus": "Cruc & Hippo",
    "The Duke's Dear Freja": "Freja",
    "Grave Warden Duelists": "Duelists",
    "Black Flame Monks": "Flame Monks",
    "Ghostflame Dragon & Spiritcaller Snail": "Ghost Dragon+Snail",
    "Inquisitor & Elder Inquisitor": "Inquisitors",
    "Chief Purple Fiend & Crucible Knights": "Fiend+Crucibles",
    "Red Wolf & Ancestor Spirit": "Wolf+Ancestor",
    "Bloodbane Giant Crows & Chief Bloodfiend": "Crows+Bloodfiend",
    "Curseblade & Spider Scorpions": "Curse+Scorpions",
}
# Even shorter forms of the most common ones. Anything else is shortened by `tiny_word`.
TINY: dict[str, str] = {
    "Sorcerer's Rise": "Rise", "Hard Rise": "Rise+", "Caravan": "Carvn", "BB Hunter": "BBH", "BK Assassin": "BKA", "BB Kindred": "BBK",
    "Zamor Hero": "Zamor", "Zamor Heroes": "Zamor", "Banished Kn": "Banish", "Crucible Kn": "Crucbl", "Crucible Spear": "CrcSpr",
    "Crucible Sword": "CrcSwd", "Drac. Sentinel": "DrSent", "Event": "Ev",
}
RISE_TINY = {"Above Door": "Door", "Fleeing Stump": "Stump", "Fog Door": "Fog Door", "Imp Statue": "Imp", "Missing Statue": "Statue", "Pool Reflection": "Pool",
             "Unlit Candle": "Candle", "Windy Trees": "Windy", "Withered Trees": "Withered"}
EVENT_PLACE_TINY = {"Northeast Mistwood": "NE Mistwd", "Northwest Mistwood": "NW Mistwd", "West Mistwood": "W Mistwd", "South Mistwood": "S Mistwd",
                    "Northeast Stormhill": "NE Stormhl", "Northwest Stormhill": "NW Stormhl", "Minor Erdtree": "MiniErdtree", "Summonwater Approach": "Summonwater",
                    "Artist's Shack": "Artist", "South Lake": "S Lake"}
# The tiny texts, by the name of the thing (after "Ruins - ", "Fort - "...): short, but still recognizable words.
TINY_BY_NAME = {
    "Ancestor Spirit": "Ancestor", "Ancient Dragon": "Dragon", "Ancient Hero of Zamor": "Zamor", "Ancient Heroes of Zamor": "Zamor", "Banished Knights": "Banished",
    "Beastly Brigade": "Beastly", "Beastmen of Farum Azula": "Beastmen", "Bell Bearing Hunter": "BB Hunter", "Black Blade Kindred": "Kindred",
    "Black Knife Assassin": "Assassin", "Bloodhound Knight": "Bloodhound", "Flame Chariots": "Chariots", "Elder Lion": "Lion", "Frenzied Flame Troll": "Frenzy Troll",
    "Leonine Misbegotten": "Leonin", "Redmane Knights": "Redmane", "Royal Army Knights": "Army", "Crucible Knight with Spear": "Crc Spear",
    "Crucible Knight with Sword": "Crc Sword", "Crucible Knights": "Crucible", "Crystalians": "Crystal", "Death Rite Bird": "Death Bird", "Demi-Human Queen": "Queen",
    "Demi-Human Swordmaster": "Swordmaster", "Draconic Tree Sentinel": "Drac. Sent.", "Dragonkin Soldier": "Dragonkin", "Erdtree Avatar": "Avatar",
    "Fallingstar Beast": "Fallingstar", "Fire Prelates": "Prelates", "Flying Dragon": "Fly Dragon", "Abductor Virgin": "Abductor", "Guardian Golem": "Golem",
    "Lordsworn Captain": "Lordsworn", "Giant Crows": "Crows", "Godskin Apostle": "Apostle", "Godskin Noble": "Godskin Nbl", "Golden Hippopotamus": "Hippo",
    "Grafted Scion": "Scion", "Grave Warden Duelist": "Duelist", "Fire Monk": "Monk", "Mausoleum Knight": "Mausoleum", "Oracle Envoys": "Envoys",
    "Headless Troll": "Headless", "Ice Dragon": "Ice Dragon", "Magma Wyrm": "Wyrm", "Miranda Blossom": "Flower", "Night's Cavalry": "Cavalry", "Nox Warriors": "Nox",
    "Putrid Ancestral Followers": "Putrid", "Royal Carian Knight": "Carian", "Royal Revenant": "Revenant", "Albinauric Archers": "Archers", "Albinaurics": "Albinauric",
    "Battlemages": "Mages", "Depraved Perfumer": "Perfumer", "Erdtree Burial Watchdogs": "Watchdogs", "Sanguine Noble": "Sanguine", "Stoneskin Lords": "Stoneskin",
    "Tree Sentinel": "Sentinel", "Ulcerated Tree Spirit": "Ulcerated", "Valiant Gargoyle": "Gargoyle", "Caravans": "Caravan", "Caravans and Nobles": "Caravan",
    "Church - Rats": "Rats", "Rats": "Rats", "Godskin Duo": "Godskin Duo", "Frenzied Flame Troll ": "Frenzy Troll",
    "Battlefield Commander": "Commander",
    "Demi-Human Queen and Swordmaster": "Queen+Sword",
    "Crucible Knight and Golden Hippopotamus": "Cruc+Hippo",
    "The Duke's Dear Freja": "Freja",
    "Grave Warden Duelists": "Duelists",
    "Black Flame Monks": "Monks",
    "Ghostflame Dragon & Spiritcaller Snail": "Dragon+Snail",
    "Inquisitor & Elder Inquisitor": "Inquisitors",
    "Chief Purple Fiend & Crucible Knights": "Fiend+Cruc",
    "Red Wolf & Ancestor Spirit": "Wolf+Ancestor",
    "Bloodbane Giant Crows & Chief Bloodfiend": "Crows+Fiend",
    "Curseblade & Spider Scorpions": "Curse+Scorp",
}
_FILLER = {"of", "the", "and", "with"}


def tiny_word(word: str) -> str:
    """'Watchdogs' -> 'Wtchdgs': first letter, then only the consonants. Short words stay as they are."""
    if len(word) <= 5 or not word.isalpha():
        return word
    return word[0] + sub(r"[aeiouAEIOU]", "", word[1:])


def split_value(poi_label: str) -> str:
    """The data has labels like 'Location: value'; the overlay only needs the value."""
    return poi_label.split(": ", 1)[1] if ": " in poi_label else poi_label


def load_overrides(overrides_path: str) -> dict:
    try:
        with open(overrides_path, "r", encoding="utf-8") as file:
            data = load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# Night bosses: (short label, tiny label)
NIGHT_BOSS_SHORT: dict[str, tuple[str, str]] = {
    "Ancient Dragon": ("Ancient Dragon", "Anc Dragon"),
    "Battlefield Commander": ("Battle Cmdr", "Battlefield"),
    "Bell Bearing Hunter": ("Bell Hunter", "BB Hunter"),
    "Centipede Demon": ("Centipede", "Centipede"),
    "Crucible Knight and Golden Hippopotamus": ("Cruc & Hippo", "Cruc+Hippo"),
    "Dancer of the Boreal Valley": ("Dancer", "Dancer"),
    "Death Rite Bird": ("Rite Bird", "Rite Bird"),
    "Demi-Human Queen and Swordmaster": ("Queen & Sword", "Queen & Sword"),
    "Draconic Tree Sentinel and Royal Cavalrymen": ("Drac & Cavalry", "Drac & Cav"),
    "Dragonkin Soldier": ("Dragonkin", "Dragonkin"),
    "Fallingstar Beast": ("Fallingstar", "Fallingstar"),
    "Gaping Dragon": ("Gaping Dragon", "Gaping"),
    "Godskin Duo": ("Godskin Duo", "Godskin"),
    "Grafted Monarch": ("Monarch", "Monarch"),
    "Great Wyrm": ("Great Wyrm", "Wyrm"),
    "Morgott": ("Morgott", "Morgott"),
    "Nameless King": ("Nameless King", "Nameless"),
    "Night's Cavalry Duo": ("Cavalry Duo", "Cav Duo"),
    "Outland Commander": ("Outland Cmdr", "Outland"),
    "Royal Revenant": ("Revenant", "Revenant"),
    "Smelter Demon": ("Smelter Demon", "Smelter"),
    "The Duke's Dear Freja": ("Freja", "Freja"),
    "Tibia Mariner": ("Tibia Mariner", "Mariner"),
    "Tree Sentinel and Royal Cavalrymen": ("Sentinel & Cav", "Sent & Cav"),
    "Ulcerated Tree Spirit": ("Ulcerated", "Ulcerated"),
    "Valiant Gargoyle": ("Gargoyle", "Gargoyle"),
    "Wormface": ("Wormface", "Wormface"),
}


def poi_text(category: str, poi_label: str, level: str = "short", overrides: dict | None = None) -> str:
    """The text shown next to a dot. `poi_label` is the label of the data ('Location: value')."""
    value = split_value(poi_label)
    if category == "spawn":
        return "Spawn" if level != "full" else f"Spawn: {value.removeprefix('Spawn: ')}"
    if level == "full":
        if value.partition(" - ")[0].endswith("Sorcerer's Rise") and " - " in value:
            kind_, _, detail_ = value.partition(" - ")
            return f"{'Hard ' if kind_.startswith('Difficult') else ''}SR - {detail_}"
        return value
    if category == "night_circle":  # "1. Tibia Mariner" -> "N1 Tibia Mariner", shortened when needed
        number, _, boss = value.partition(". ")
        if boss in NIGHT_BOSS_SHORT:
            return f"N{number} {NIGHT_BOSS_SHORT[boss][0 if level == 'short' else 1]}"
        limit = 20 if level == "short" else 14
        words = [w for w in boss.split() if w.lower() not in _FILLER]
        text = f"N{number} {' '.join(words)}"
        while len(text) > limit and len(words) > 1:
            words.pop()
            text = f"N{number} {' '.join(words)}"
        return text[:limit]
    kind, _, detail = value.partition(" - ")
    detail = detail or kind
    for key in (value, detail):  # an override can be written with the full value or with its detail ("Watchdogs" in "Ruins - Watchdogs")
        if overrides and key in overrides and level in overrides[key]:
            return overrides[key][level]

    if kind.endswith("Sorcerer's Rise") and detail != kind:  # long: "SR - Fleeing Stump", short: "Fleeing Stump", tiny: "Stump"
        hard = kind.startswith("Difficult")
        if hard:
            text = {"short": "Hard Rise", "tiny": "Rise+"}[level]
        else:
            text = detail if level == "short" else RISE_TINY.get(detail, detail)
        if overrides and text in overrides and level in overrides[text]:
            return overrides[text][level]
        return text
    if level == "tiny":
        place = detail if kind == "Map Event" else ""
        if kind == "Map Event":
            return f"Ev {EVENT_PLACE_TINY.get(place, place)}"[:14]
        if detail in TINY_BY_NAME:
            return TINY_BY_NAME[detail]
    prefix = ""
    if kind == "Map Event":
        prefix, body = "Event", SHORT.get(detail, detail)
    elif kind == "Church":
        prefix, body = "Church", "" if detail == "Normal" else SHORT.get(detail, detail)
    elif kind.endswith("Sorcerer's Rise"):
        body = "Hard Rise" if kind.startswith("Difficult") else "Sorcerer's Rise"
    elif kind == "Township":
        body = "Township"
    else:
        body = SHORT.get(detail, detail)
    if level == "tiny":
        if body in TINY:
            body = TINY[body]
        else:
            words = [w for w in body.replace("+", " ").split() if w.lower() not in _FILLER]
            body = " ".join(TINY.get(w, tiny_word(w)) for w in words)
        prefix = {"Event": "Ev"}.get(prefix, prefix)
    text = f"{prefix}: {body}" if prefix and body else (prefix or body)
    if overrides and text in overrides and level in overrides[text]:
        return overrides[text][level]
    return text


BUILDING_TYPES = ("Smith", "Marsh", "Great Church", "Church", "Fort", "Camp", "Ruins", "Township", "Sorcerer's Rise")  # places that have a building icon on the map


def building_type(label: str) -> str:
    """"Lake: Church - Normal" -> "Church"; "" when the label is not a building with an icon (small camps, bosses, map events)."""
    body = label.split(": ", 1)[-1]
    kind = body.split(" - ", 1)[0].strip()
    return kind if kind in BUILDING_TYPES else ""


def simple_poi(label: str) -> str:
    """
    The label as the player recognizes it from the icon, without the region name: "Lake: Church - Normal" -> "Church",
    "Minor Erdtree: Fort - Crystalians" -> "Fort - Crystalians", "Below Summonwater Hawk: Sorcerer's Rise - Above Door" -> "Sorcerer's Rise".
    Buildings whose detail only says where something is (Normal, Above Door, Township) lose the detail; the ones with a boss keep it.
    """
    body = label.split(": ", 1)[-1] if building_type(label) else label
    kind, _, detail = body.partition(" - ")
    if building_type(label) and (not detail or detail in ("Normal", "Township") or kind in ("Church", "Sorcerer's Rise", "Township")):
        return kind.strip()
    return body.strip()


def hidden_label(poi: dict) -> bool:
    """Normal churches and small camps (except the caravans) are not drawn: they are only used to find the pattern."""
    if poi.get("category") != "minor_base":
        return False
    value = poi.get("label", "").split(": ", 1)[-1]
    return value == "Church - Normal" or (value.startswith("Small Camp - ") and not value.endswith(("Caravans", "Caravans and Nobles")))
