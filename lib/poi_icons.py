"""Which building icon (castle, church, ruins...) each place of a pattern has, from the slot table of the pattern data (resources/maps/seed_slots.json)."""

import json
from collections import Counter
from os import path

# Slot coordinates of the table -> pixels of the map images (fitted on the pattern data; good to about 8 px)
SLOT_SCALE = (1.545, 1.561)
SLOT_OFFSET = (-4.0, -10.4)
MAX_DISTANCE = 32.0


class PoiIcons:
    def __init__(self, maps_path: str):
        self.coords: dict[str, list[float]] = {}
        self.seeds: dict[str, dict[str, str]] = {}
        try:
            with open(path.join(maps_path, "seed_slots.json"), encoding="utf-8") as file:
                data = json.load(file)
            self.coords, self.seeds = data["coords"], data["seeds"]
        except (OSError, ValueError, KeyError):
            pass  # without the table the interface simply shows no icons
        self.icons_dir = path.join(path.dirname(maps_path), "icons", "buildings")

    def slot_to_map(self, slot: str) -> tuple[float, float]:
        cx, cy = self.coords[slot]
        return cx * SLOT_SCALE[0] + SLOT_OFFSET[0], cy * SLOT_SCALE[1] + SLOT_OFFSET[1]

    def icon_name(self, seed: dict, x: float, y: float) -> str | None:
        """Icon of the building of this pattern nearest to (x, y) on the map, or None when there is none close enough."""
        slots = self.seeds.get(str(seed.get("id")), {})
        best, best_d = None, MAX_DISTANCE**2
        for slot, icon in slots.items():
            cx, cy = self.coords.get(slot, (None, None))
            if cx is None:
                continue
            d = (cx * SLOT_SCALE[0] + SLOT_OFFSET[0] - x) ** 2 + (cy * SLOT_SCALE[1] + SLOT_OFFSET[1] - y) ** 2
            if d < best_d:
                best, best_d = icon, d
        return best

    def icon_for_label(self, seeds: list[dict], x: float, y: float, label: str, radius: float = 12.0) -> str | None:
        """The icon that goes with a label at a place: the most common one among the patterns that have that label there."""
        found: Counter = Counter()
        for seed in seeds:
            for poi in seed.get("pois", []):
                if poi.get("label") == label and (poi["x"] - x) ** 2 + (poi["y"] - y) ** 2 <= radius * radius:
                    icon = self.icon_name(seed, poi["x"], poi["y"])
                    if icon:
                        found[icon] += 1
        return found.most_common(1)[0][0] if found else None

    def icon_file(self, name: str) -> str:
        return path.join(self.icons_dir, f"{name}.webp")
