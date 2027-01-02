"""
Adds The Forsaken Hollows patterns to resources/maps/maps.json: the 120 new Limveld patterns and the 80 Great Hollow ones.

Usage: python tools/add_dlc_data.py <path to andrii-baldyniuk/nightreign-seed-finder>

The pattern lists come from https://github.com/andrii-baldyniuk/nightreign-seed-finder (community data). The positions of the Great Hollow
places were read from the pattern maps of https://thefifthmatt.github.io/nightreign/, which share the 1536 px space of our maps.
The 320 patterns already in maps.json are not touched; they are also used to check the conversion.
"""

import csv
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import poi_icons as PoiIcons

MAPS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "maps", "maps.json")
SLOTS = os.path.join(os.path.dirname(MAPS), "seed_slots.json")
VARIANT = {"Default": "default", "Mountaintop": "mountaintop", "Crater": "crater", "Rotted Woods": "rotted_woods", "Noklateo": "noklateo"}
# names of the lists -> the names the program already uses
NAMES = {
    "Demihuman Queen": "Demi-Human Queen", "Demihuman Queen & Swordmaster": "Demi-Human Queen and Swordmaster", "Golden Hippo": "Golden Hippopotamus",
    "Crucible Knight & Hippo": "Crucible Knight and Golden Hippopotamus", "Duke's Dear Freja": "The Duke's Dear Freja",
    "Spear Crucible Knight": "Crucible Knight with Spear", "Sword Crucible Knight": "Crucible Knight with Sword",
}
NIGHT_NAMES = {**NAMES, "Night's Cavalries": "Night's Cavalry Duo", "Dancer": "Dancer of the Boreal Valley",
               "DBW & Curseblade": "Curseblade and Divine Beast Warrior", "Demons": "Demon Princes"}
FIELD_LOCATION = {"Field Boss Lake": "Lake Field Boss", "Field Boss Southwest of Lake": "Far Southwest of Lake"}
PREFIXES = (("Major Base ", "major_base"), ("Minor Base ", "minor_base"), ("Evergaol ", "evergaol"), ("Field Boss ", "field_boss"), ("Rotted Woods ", "rotted_woods"))
# night circles that no earlier pattern has (read from the pattern maps)
CIRCLES = {"Mountaintops": (613, 607), "Crater": (729, 286), "Northeast Rotted Woods": (1119, 846), "West Rotted Woods": (940, 1054),
           "Noklateo": (674, 854)}

# ---- Great Hollow ------------------------------------------------------------------------------------------------------------------------
GH_SPAWN = {"Southwest": (410, 1066), "Northeast": (1121, 458), "South": (697, 1226)}
GH_NIGHT1 = {"East": (950, 860), "North": (715, 670), "South": (543, 1030)}
GH_NIGHT2 = {"Divine Tower": (894, 500)}
# column -> (x, y, category)
GH_PLACES = {
    "Northwest Castle": (551, 465, "castle"), "Northwest Castle Basement": (508, 431, "boss"), "Southeast Castle": (980, 1007, "castle"),
    "Southeast Ruin": (1252, 1200, "major_base"), "West Ruin": (392, 906, "major_base"),
    "Northeast Great Church": (1186, 643, "major_base"), "South Great Church": (884, 1292, "major_base"),
    "Field Boss East of West Ruin": (551, 933, "field_boss"), "Field Boss In Crystal Pillar": (680, 879, "field_boss"),
    "Field Boss North of Crystal Pillar": (688, 835, "field_boss"), "Field Boss North of West Ruin Lower": (439, 774, "field_boss"),
    "Field Boss North of West Ruin Upper": (374, 823, "field_boss"), "Field Boss Northernmost": (710, 529, "field_boss"),
    "Field Boss South of Crystal Pillar": (717, 998, "field_boss"), "Field Boss South of Divine Tower": (906, 747, "field_boss"),
    "Field Boss Underground Center": (1264, 1072, "field_boss"), "Field Boss Underground East": (1378, 1109, "field_boss"),
    "Field Boss Underground North": (1252, 941, "field_boss"),
    "Minor Base South": (557, 1194, "minor_base"), "Minor Base South of Divine Tower": (944, 796, "minor_base"),
    "Minor Base Underground": (1372, 1031, "minor_base"), "Minor Base West": (540, 806, "minor_base"),
}
GH_TEMPLES = {"Northwest Temple": (402, 655), "Southeast Temple": (1094, 1056)}  # three floors each, drawn one under the other


LORDS = {"Dreglord": "Straghess"}  # the program names the Nightlords, not their expeditions


def rows(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig") as file:
        return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(file)]


def building(value: str) -> str:
    """The way the program writes what is at a place."""
    if value == "Church":
        return "Church - Normal"
    if value == "Caravan":
        return "Small Camp - Caravans"
    if value == "Town":
        return "Township - Township"
    for short, full in (("Rise: ", "Sorcerer's Rise - "), ("Ruined Rise: ", "Difficult Sorcerer's Rise - "), ("Ruin: ", "Ruins - "), ("Great Church: ", "Great Church - ")):
        if value.startswith(short):
            return full + value[len(short):].replace(" & Building", " Building").replace("Withered & Trees", "Withered Trees")
    return NAMES.get(value, value)


def column_place(column: str) -> tuple[str, str] | None:
    """(category, location) of a column of the Limveld list."""
    if column == "Castle":
        return "castle", "Castle"
    if column == "Castle Basement":
        return "boss", column
    if column == "Castle Rooftop":
        return "field_boss", column
    for prefix, category in PREFIXES:
        if column.startswith(prefix):
            return category, FIELD_LOCATION.get(column, column[len(prefix):])
    return None


def learn(seeds: list[dict]) -> tuple[dict, dict, dict]:
    """Positions the program already knows: places by (category, location), spawns and night circles by name."""
    places, spawns, circles = {}, {}, {}
    for seed in seeds:
        for poi in seed["pois"]:
            location = poi["label"].split(": ", 1)[0]
            if poi["category"] == "spawn":
                spawns[seed["spawn"]] = (poi["x"], poi["y"])
            elif poi["category"] == "night_circle":
                circles[seed["night1" if location == "Night 1" else "night2"]["circle"]] = (poi["x"], poi["y"])
            else:
                places.setdefault((poi["category"], location), Counter())[(poi["x"], poi["y"])] += 1
    return {k: v.most_common(1)[0][0] for k, v in places.items()}, spawns, circles


def shifted_places(seeds: list[dict]) -> dict[str, list[dict]]:
    """The field bosses of a shifted area (mountaintop, crater, Noklateo) are the same in every pattern of that map, but not in the list."""
    common: dict[str, dict] = {}
    for seed in seeds:
        here = {(p["x"], p["y"], p["label"]): p for p in seed["pois"] if p["category"] == "field_boss"
                and p["label"].split(": ", 1)[0] in ("Mountaintop", "Crater", "Noklateo")}
        before = common.get(seed["map"])
        common[seed["map"]] = here if before is None else {k: v for k, v in before.items() if k in here}
    return {name: list(points.values()) for name, points in common.items()}


def circle_name(name: str, circles: dict) -> str:
    """The list says "South Lake" where the earlier patterns say "South Lake Night Circle"."""
    long_name = f"{name} Night Circle"
    return long_name if name not in circles and long_name in circles else name


def night_pois(seed: dict, circles: dict[int, dict]) -> list[dict]:
    pois = []
    for night in (1, 2):
        entry = seed[f"night{night}"]
        at = circles[night].get(entry["circle"])
        if at and entry["boss"]:
            pois.append({"x": at[0], "y": at[1], "category": "night_circle", "label": f"Night {night}: {night}. {entry['boss']}"})
    return pois


def base_seed(row: dict, places: dict, spawns: dict, circles: dict, shifted: dict, missing: Counter) -> dict:
    seed = {"id": f"{int(row['ID']):03d}", "map": VARIANT[row["Shifting Earth"]], "nightlord": LORDS.get(row["Nightlord"], row["Nightlord"]), "spawn": row["Spawn Point"],
            "event": row["Special Event"] or "empty",
            "night1": {"boss": NIGHT_NAMES.get(row["Night 1 Boss"], row["Night 1 Boss"]), "circle": circle_name(row["Night 1 Circle"], circles)},
            "night2": {"boss": NIGHT_NAMES.get(row["Night 2 Boss"], row["Night 2 Boss"]), "circle": circle_name(row["Night 2 Circle"], circles)}}
    pois = []
    if row["Spawn Point"] in spawns:
        x, y = spawns[row["Spawn Point"]]
        pois.append({"x": x, "y": y, "category": "spawn", "label": f"Spawn: {row['Spawn Point']}"})
    else:
        missing["spawn " + row["Spawn Point"]] += 1
    for column, value in row.items():
        place = column_place(column)
        if not place or not value or column == "Rotted Woods Blessing":
            continue
        if place not in places:
            missing[column] += 1
            continue
        x, y = places[place]
        pois.append({"x": x, "y": y, "category": place[0], "label": f"{place[1]}: {building(value)}"})
    for night in (1, 2):
        if seed[f"night{night}"]["circle"] not in circles:
            missing["circle " + seed[f"night{night}"]["circle"]] += 1
    seed["pois"] = pois + [dict(p) for p in shifted.get(seed["map"], [])] + night_pois(seed, {1: circles, 2: circles})
    return seed


def hollow_seed(row: dict) -> dict:
    seed = {"id": f"{int(row['ID']):03d}", "map": "great_hollow", "nightlord": LORDS.get(row["Nightlord"], row["Nightlord"]), "spawn": row["Spawn Point"],
            "event": row["Special Event"] or "empty",
            "night1": {"boss": NIGHT_NAMES.get(row["Night 1 Boss"], row["Night 1 Boss"]), "circle": row["Night 1 Circle"]},
            "night2": {"boss": NIGHT_NAMES.get(row["Night 2 Boss"], row["Night 2 Boss"]), "circle": row["Night 2 Circle"]}}
    x, y = GH_SPAWN[row["Spawn Point"]]
    pois = [{"x": x, "y": y, "category": "spawn", "label": f"Spawn: {row['Spawn Point']}"}]
    for column, (x, y, category) in GH_PLACES.items():
        if row.get(column):
            location = column.removeprefix("Field Boss ").removeprefix("Minor Base ")
            pois.append({"x": x, "y": y, "category": category, "label": f"{location}: {building(row[column])}"})
    for temple, (x, y) in GH_TEMPLES.items():
        for floor in (1, 2, 3):
            value = row.get(f"{temple} Floor {floor}")
            if value:
                pois.append({"x": x, "y": y + (floor - 2) * 34, "category": "boss", "label": f"{temple} F{floor}: {building(value)}"})
    seed["pois"] = pois + night_pois(seed, {1: GH_NIGHT1, 2: GH_NIGHT2})
    return seed


# ---- building icons: what the recognition compares with the screen (seed_slots.json) ------------------------------------------------------
BUILDING_ICON = {"Great Church": "greatchurch", "Church": "church", "Fort": "fort", "Camp": "mainencampment", "Ruins": "ruins",
                 "Township": "township", "Sorcerer's Rise": "sorcerers", "Difficult Sorcerer's Rise": "sorcerers", "Smith": "smith", "Marsh": "marsh"}


def add_slots(old: list[dict], new: list[dict]) -> None:
    """Gives every new pattern its building icons, learned from the icons the earlier patterns have for the same buildings."""
    with open(SLOTS, encoding="utf-8") as file:
        table = json.load(file)
    coords = {k: v for k, v in table["coords"].items() if not k.startswith("G")}
    scale, offset = PoiIcons.SLOT_SCALE, PoiIcons.SLOT_OFFSET
    at = lambda slot: (coords[slot][0] * scale[0] + offset[0], coords[slot][1] * scale[1] + offset[1])
    limveld = list(coords)
    known: dict[str, Counter] = {}
    for seed in old:
        for slot, icon in table["seeds"].get(seed["id"], {}).items():
            x, y = at(slot)
            for poi in seed["pois"]:
                if poi["category"] in ("major_base", "minor_base") and (poi["x"] - x) ** 2 + (poi["y"] - y) ** 2 < 400:
                    known.setdefault(poi["label"].split(": ", 1)[1], Counter())[icon] += 1
    hollow = {}
    for number, (x, y, _) in enumerate(v for v in GH_PLACES.values() if v[2] in ("major_base", "minor_base")):
        hollow[(x, y)] = slot = f"G{number:02d}"
        coords[slot] = [round((x - offset[0]) / scale[0], 1), round((y - offset[1]) / scale[1], 1)]
    for seed in new:
        slots = {}
        for poi in seed["pois"]:
            if poi["category"] not in ("major_base", "minor_base"):
                continue
            value = poi["label"].split(": ", 1)[1]
            kind = value.split(" - ")[0]
            icon = known[value].most_common(1)[0][0] if value in known else BUILDING_ICON.get(kind)
            if not icon or icon == "spawn":
                continue
            if seed["map"] == "great_hollow":
                slots[hollow[(poi["x"], poi["y"])]] = icon
            else:
                near = min(limveld, key=lambda s: (at(s)[0] - poi["x"]) ** 2 + (at(s)[1] - poi["y"]) ** 2)
                if (at(near)[0] - poi["x"]) ** 2 + (at(near)[1] - poi["y"]) ** 2 < 400:
                    slots[near] = icon
        table["seeds"][seed["id"]] = slots
    with open(SLOTS, "w", encoding="utf-8") as file:
        json.dump({"coords": coords, "seeds": table["seeds"]}, file, separators=(",", ":"))


def main() -> None:
    source = sys.argv[1]
    with open(MAPS, encoding="utf-8") as file:
        data = json.load(file)
    old = [s for s in data["seeds"] if not s.get("dlc")]
    places, spawns, circles = learn(old)
    circles.update(CIRCLES)
    shifted = shifted_places(old)
    missing: Counter = Counter()
    new = [base_seed(r, places, spawns, circles, shifted, missing) for r in rows(os.path.join(source, "data", "map_patterns_base.csv")) if int(r["ID"]) >= 1000]
    new += [hollow_seed(r) for r in rows(os.path.join(source, "data", "map_patterns_gh.csv"))]
    for seed in new:
        seed["dlc"] = True
    add_slots(old, new)
    maps = [m for m in data["maps"] if m["id"] != "great_hollow"] + [{"id": "great_hollow", "name": "The Great Hollow", "image": "great_hollow.webp", "size": [1536, 1536]}]
    with open(MAPS, "w", encoding="utf-8") as file:
        json.dump({"maps": maps, "seeds": old + sorted(new, key=lambda s: int(s["id"]))}, file, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(old)} + {len(new)} patterns; without a position: {dict(missing)}")


if __name__ == "__main__":
    main()
