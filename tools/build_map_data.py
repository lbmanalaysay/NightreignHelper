"""
Builds resources/maps from a checkout of NikVince/nightreign-map-router (MIT License, https://github.com/NikVince/nightreign-map-router).

Usage: python tools/build_map_data.py <path to nightreign-map-router> [output folder]

It stitches the map tiles of each map variant into one image, converts the 320 map patterns to `maps.json`, and copies the POI icons.
The map pattern data in that project comes from thefifthmatt's Nightreign map pattern spreadsheet; the tiles and icons are game assets
(c) FromSoftware / Bandai Namco, so keep this project non-commercial.
"""

import glob
import json
import os
import re
import shutil
import sys

from PIL import Image

TILE = 256
GRID = 6
MAP_SIZE = TILE * GRID  # 1536 px
LEFT_BOUND, ACTIVE_WIDTH = 507, 1690  # the POI coordinates of the router live in a 1690 px wide space that starts at x=507
# "Shifting Earth" value of the patterns -> (map id, display name, tiles folder)
VARIANTS = {
    "Default": ("default", "Default", "default_map_tiles"),
    "Mountaintop": ("mountaintop", "The Mountaintop", "the_mountaintop_shifted_map_tiles"),
    "Crater": ("crater", "The Crater", "the_crater_shifted_map_tiles"),
    "Rotted Woods": ("rotted_woods", "The Rotted Woods", "the_rotten_woods_shifted_map_tiles"),
    "Noklateo": ("noklateo", "Noklateo, the Shrouded City", "noklateo_shifted_map_tiles"),
}
ALIASES = {"Castle Castle": "Castle", "Field Boss Castle Rooftop": "Arena Boss Castle Rooftop"}
CATEGORY_BY_PREFIX = {
    "Castle": "castle", "Major Base": "major_base", "Minor Base": "minor_base", "Evergaol": "evergaol", "Arena Boss": "boss",
    "Field Boss": "field_boss", "Rotted Woods": "rotted_woods",
}


def to_map(x: float, y: float) -> tuple[float, float]:
    return round((x - LEFT_BOUND) / ACTIVE_WIDTH * MAP_SIZE, 1), round(y / ACTIVE_WIDTH * MAP_SIZE, 1)


def load_name_map(router: str) -> dict[str, tuple[float, float]]:
    text = open(os.path.join(router, "public/assets/maps/coordinates_backup/poi_name_coordinate_map.js"), encoding="utf-8").read()
    return {m.group(1): (float(m.group(2)), float(m.group(3))) for m in re.finditer(r'"([^"]+)":\s*\{\s*x:\s*([\d.]+),\s*y:\s*([\d.]+)\s*\}', text)}


def stitch(router: str, folder: str, out_file: str) -> None:
    image = Image.new("RGB", (MAP_SIZE, MAP_SIZE))
    # Tile names are MENU_MapTile_L0_<column>_<row>, and the row number counts from the bottom of the map (verified by checking that
    # the edges of neighbouring tiles match).
    for col in range(GRID):
        for row in range(GRID):
            tile = os.path.join(router, "public/assets/maps", folder, f"MENU_MapTile_L0_{col:02d}_{row:02d}_webp.webp")
            image.paste(Image.open(tile).convert("RGB"), (col * TILE, (GRID - 1 - row) * TILE))
    image.save(out_file, "WEBP", quality=88)


def main() -> None:
    router = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "..", "resources", "maps")
    os.makedirs(out, exist_ok=True)
    names = load_name_map(router)
    maps = [{"id": v[0], "name": v[1], "image": f"{v[0]}.webp", "size": [MAP_SIZE, MAP_SIZE]} for v in VARIANTS.values()]
    for _, (map_id, _, folder) in VARIANTS.items():
        stitch(router, folder, os.path.join(out, f"{map_id}.webp"))

    seeds, unresolved = [], 0
    for file in sorted(glob.glob(os.path.join(router, "reference_material/pattern_layouts/layout_*.json"))):
        layout = json.load(open(file, encoding="utf-8"))
        pois = []
        spawn = names.get(f"Spawn Point {layout['Spawn Point']}")
        if spawn:
            x, y = to_map(*spawn)
            pois.append({"x": x, "y": y, "category": "spawn", "label": f"Spawn: {layout['Spawn Point']}"})
        for key, entry in layout.items():
            if not isinstance(entry, dict) or "location" not in entry:
                continue
            if str(entry.get("value", "")).strip().lower() in ("", "empty"):
                continue  # this location has nothing in this pattern (e.g. Rotted Woods points on other maps)
            lookup = key.replace(" - ", " ")
            coords = names.get(ALIASES.get(lookup, lookup))
            if coords is None:
                unresolved += 1
                continue
            x, y = to_map(*coords)
            prefix = key.split(" - ")[0]
            pois.append({"x": x, "y": y, "category": CATEGORY_BY_PREFIX.get(prefix, "other"), "label": f"{entry['location']}: {entry['value']}"})
        seeds.append({
            "id": f"{int(layout['Layout Number']):03d}",
            "map": VARIANTS[layout["Shifting Earth"]][0],
            "nightlord": layout["Nightlord"],
            "spawn": layout.get("Spawn Point", ""),
            "event": layout.get("Special Event") or "",
            "night1": {"boss": layout.get("Night 1 Boss", ""), "circle": layout.get("Night 1 Circle", "")},
            "night2": {"boss": layout.get("Night 2 Boss", ""), "circle": layout.get("Night 2 Circle", "")},
            "pois": pois,
        })
    json.dump({"maps": maps, "seeds": seeds}, open(os.path.join(out, "maps.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"{len(seeds)} seeds, {len(maps)} maps, {unresolved} entries without coordinates")
    shutil.copy(os.path.join(router, "LICENSE"), os.path.join(out, "LICENSE-nightreign-map-router.txt"))


if __name__ == "__main__":
    main()
