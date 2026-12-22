"""
Pure (GUI-free) logic of the map overlay: zoom/pan transform and the map data format. Kept separate from Tk so it can be unit tested.

Map data format (resources/maps/maps.json):
{
  "maps": [{"id": "crater", "name": "Crater", "image": "crater.png", "size": [2048, 2048]}],
  "seeds": [{"id": "000", "map": "crater", "pois": [{"x": 1024, "y": 800, "category": "church", "label": "Church"}]}]
}
Coordinates are pixels of the map image. "image" is optional; without it a plain grid is drawn.
"""

from dataclasses import dataclass
from json import load, dump
from os import path

MIN_SCALE = 0.2
MAX_SCALE = 8.0
ZOOM_STEP = 1.25


@dataclass
class ViewTransform:
    """Maps map coordinates to canvas coordinates: screen = map * scale + offset."""

    scale: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0

    def to_screen(self, x: float, y: float) -> tuple[float, float]:
        return x * self.scale + self.offset_x, y * self.scale + self.offset_y

    def to_map(self, sx: float, sy: float) -> tuple[float, float]:
        return (sx - self.offset_x) / self.scale, (sy - self.offset_y) / self.scale

    def pan(self, dx: float, dy: float) -> None:
        self.offset_x += dx
        self.offset_y += dy

    def zoom_at(self, sx: float, sy: float, factor: float) -> None:
        """Zooms by `factor` keeping the map point that is under the canvas position (sx, sy) fixed."""
        new_scale = min(MAX_SCALE, max(MIN_SCALE, self.scale * factor))
        mx, my = self.to_map(sx, sy)
        self.scale = new_scale
        self.offset_x = sx - mx * new_scale
        self.offset_y = sy - my * new_scale

    def fit(self, map_width: float, map_height: float, view_width: float, view_height: float) -> None:
        """Shows the whole map, centered."""
        self.scale = min(MAX_SCALE, max(MIN_SCALE, min(view_width / map_width, view_height / map_height)))
        self.offset_x = (view_width - map_width * self.scale) / 2
        self.offset_y = (view_height - map_height * self.scale) / 2

    def visible_map_rect(self, view_width: float, view_height: float) -> tuple[float, float, float, float]:
        """(left, top, right, bottom) of the part of the map that is inside the view, in map coordinates."""
        left, top = self.to_map(0, 0)
        right, bottom = self.to_map(view_width, view_height)
        return left, top, right, bottom


def load_map_data(maps_path: str) -> tuple[list[dict], list[dict]]:
    """Returns (maps, seeds). A missing or invalid file gives empty lists, so the overlay can still open."""
    try:
        with open(path.join(maps_path, "maps.json"), "r", encoding="utf-8") as file:
            data = load(file)
    except (OSError, ValueError):
        return [], []
    maps = [m for m in data.get("maps", []) if isinstance(m, dict) and "id" in m and "size" in m]
    map_ids = {m["id"] for m in maps}
    seeds = [s for s in data.get("seeds", []) if isinstance(s, dict) and s.get("map") in map_ids and "id" in s]
    return maps, seeds


# ---- Finding a pattern from what is visible in the game --------------------------------------------------------------------------------

# The facts of a pattern that can be seen in the game, in the order they are shown in the "Find pattern" panel: (field, label).
SEED_FIELDS: list[tuple[str, str]] = [
    ("nightlord", "Nightlord"),
    ("map", "Map"),
    ("spawn", "Spawn point"),
    ("event", "Special event"),
    ("night1.boss", "Night 1 boss"),
    ("night1.circle", "Night 1 circle"),
    ("night2.boss", "Night 2 boss"),
    ("night2.circle", "Night 2 circle"),
]
ANY = "Any"
NONE_LABEL = "None"


def seed_value(seed: dict, field: str) -> str:
    """Value of a field of a seed ("night1.boss" looks inside the "night1" entry). Empty values are shown as "None"."""
    value: object = seed
    for part in field.split("."):
        value = value.get(part, "") if isinstance(value, dict) else ""
    return str(value).strip() or NONE_LABEL


def filter_seeds(seeds: list[dict], criteria: dict[str, str]) -> list[dict]:
    """Seeds that match every criterion; criteria with the value ANY (or missing) are ignored."""
    return [s for s in seeds if all(value == ANY or seed_value(s, field) == value for field, value in criteria.items())]


def options_for(seeds: list[dict], criteria: dict[str, str], field: str) -> list[str]:
    """
    Values the given field can still have, given all the OTHER criteria. Used to fill each dropdown of the "Find pattern" panel, so a
    choice that would match no pattern is never offered.
    """
    others = {f: v for f, v in criteria.items() if f != field}
    return sorted({seed_value(s, field) for s in filter_seeds(seeds, others)})


# ---- Settings ---------------------------------------------------------------------------------------------------------------------------

DEFAULT_HOTKEYS: dict[str, str] = {
    "toggle_map": "<ctrl>+<alt>+m",
    "zoom_in": "<ctrl>+<alt>+=",
    "zoom_out": "<ctrl>+<alt>+-",
    "fit": "<ctrl>+<alt>+0",
    "pan_left": "<ctrl>+<alt>+<left>",
    "pan_right": "<ctrl>+<alt>+<right>",
    "pan_up": "<ctrl>+<alt>+<up>",
    "pan_down": "<ctrl>+<alt>+<down>",
    "next_pattern": "<ctrl>+<alt>+<page_down>",
    "previous_pattern": "<ctrl>+<alt>+<page_up>",
}


def default_settings() -> dict:
    return {"geometry": "900x700+40+40", "opacity": 90, "categories": {}, "criteria": {}, "seed": "", "hotkeys": dict(DEFAULT_HOTKEYS)}


def load_settings(settings_path: str) -> dict:
    """Saved settings merged over the defaults. A missing or damaged file gives the defaults."""
    settings = default_settings()
    try:
        with open(settings_path, "r", encoding="utf-8") as file:
            saved = load(file)
    except (OSError, ValueError):
        return settings
    if isinstance(saved, dict):
        for key, value in saved.items():
            if key == "hotkeys" and isinstance(value, dict):
                settings["hotkeys"].update({k: v for k, v in value.items() if isinstance(k, str) and isinstance(v, str)})
            elif key in settings and isinstance(value, type(settings[key])):
                settings[key] = value
    return settings


def save_settings(settings_path: str, settings: dict) -> None:
    try:
        with open(settings_path, "w", encoding="utf-8") as file:
            dump(settings, file, indent=2)
    except OSError:
        pass  # Settings are a convenience, never a reason to fail
