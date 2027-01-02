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

# Keyboard hotkeys use the pynput format ("<ctrl>+<alt>+m"); controller buttons are written "pad:back+dpad_up" (see lib/controller.py).
# The keys that earlier versions came with. They are no longer set by default (the player chooses); a saved binding equal to one of these is cleared once.
LEGACY_HOTKEYS: dict[str, str] = {'toggle_overlay': '<ctrl>+<alt>+m', 'next_pattern': '<ctrl>+<alt>+<page_down>', 'previous_pattern': '<ctrl>+<alt>+<page_up>', 'toggle_labels': '<ctrl>+<alt>+l', 'cycle_label_level': '<ctrl>+<alt>+k', 'toggle_edit': '<ctrl>+<alt>+e', 'retry_detect': '<ctrl>+<alt>+r', 'toggle_recognition': '<ctrl>+<alt>+p', 'toggle_click_mode': '<ctrl>+<alt>+c', 'hide_label_at_cursor': '<ctrl>+<alt>+h', 'timer_start': '<ctrl>+<alt>+t', 'timer_plus': '<ctrl>+<alt>+<up>', 'timer_minus': '<ctrl>+<alt>+<down>', 'timer_reset': '<ctrl>+<alt>+<backspace>', 'toggle_timer': '', 'toggle_timer_edit': '', 'toggle_map_detection': '', 'toggle_armament_detection': '', 'toggle_character_detection': '', 'toggle_advanced_mode': '', 'toggle_detailed_scaling': ''}
LEGACY_PAD_HOTKEYS: dict[str, str] = {'toggle_overlay': 'pad:back+dpad_up', 'next_pattern': 'pad:back+dpad_right', 'previous_pattern': 'pad:back+dpad_left', 'toggle_labels': 'pad:back+dpad_down', 'retry_detect': 'pad:back+y', 'toggle_recognition': 'pad:back+x', 'toggle_click_mode': '', 'hide_label_at_cursor': '', 'timer_start': '', 'timer_plus': '', 'timer_minus': '', 'timer_reset': '', 'toggle_timer': '', 'toggle_timer_edit': '', 'toggle_map_detection': '', 'toggle_armament_detection': '', 'toggle_character_detection': '', 'toggle_advanced_mode': '', 'toggle_detailed_scaling': ''}

DEFAULT_HOTKEYS: dict[str, str] = {name: "" for name in LEGACY_HOTKEYS}  # no default keys: every player sets their own
DEFAULT_PAD_HOTKEYS: dict[str, str] = {name: "" for name in LEGACY_PAD_HOTKEYS}


def default_settings() -> dict:
    return {
        "geometry": "900x700+40+40",
        "opacity": 90,
        "categories": {},
        "criteria": {},
        "seed": "",
        "hotkeys": dict(DEFAULT_HOTKEYS),
        "pad_hotkeys": dict(DEFAULT_PAD_HOTKEYS),
        "constraints": [],  # what the player plotted: [{"x":..,"y":..,"label":".."|null}], see apply_constraints
        "overlay_enabled": False,
        "auto_show": True,  # show the overlay only while the game's map is open
        "follow_game_map": True,  # follow the zoom and scrolling of the game's map
        "show_labels": True,
        "label_level": "short",
        "dot_size": 5,
        "font_size": 11,
        "colors": {},
        "preset": "balanced",
        "nightlord_override": "",  # "" = recognize the Nightlord from the portrait
        "map_override": "",  # "" = recognize the map type automatically, otherwise the id of the map the player chose
        "auto_identify": True,
    "debug_view": False,  # draw the detection areas on the overlay
    "hide_cleared": True,  # take off places the game shows as cleared
    "show_in_captures": False,  # the overlays in screenshots and recordings (the helper then sees them too)
    "lobby_reset": True,  # start fresh (map and timer) when the Expeditions menu opens
    "hide_when_away": True,  # hide the overlays and pause the screen reading while another program is in front
    "map_enabled": True,  # the "Map" checkbox next to Overlay detection
    "recognition_mode": "fast",  # fast: check the 2-3 most telling buildings first; reliable: always compare all of them
    "font_family": "Segoe UI",
    "font_bold": True,
        "auto_overlay": True,  # and turn the overlay on once the pattern is known
        "calibration": {},  # manual alignment per screen size: {"1920x1080": {"scale":..,"x":..,"y":..}}
        "criteria_map": "",
        "timer": {},  # see lib/timer_feature.py
        "hotkeys_migrated": False,
    }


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
            if key in ("hotkeys", "pad_hotkeys"):
                if isinstance(value, dict):
                    settings[key].update({k: v for k, v in value.items() if isinstance(k, str) and isinstance(v, str)})
            elif key in settings and isinstance(value, type(settings[key])):
                settings[key] = value
    return settings


def save_settings(settings_path: str, settings: dict) -> None:
    try:
        with open(settings_path, "w", encoding="utf-8") as file:
            dump(settings, file, indent=2)
    except OSError:
        pass  # Settings are a convenience, never a reason to fail


# ---- Plotting: narrowing the patterns down with what the player sees on the in-game map -------------------------------------------------

from lib.labels import building_type, simple_poi

POI_RADIUS = 12.0  # map pixels: two points closer than this are "the same place" (the points of different patterns can differ a little)
NOTHING = "(nothing here)"


def _near(poi: dict, x: float, y: float, radius: float) -> bool:
    return (poi["x"] - x) ** 2 + (poi["y"] - y) ** 2 <= radius * radius


def _same_label(poi_label: str, wanted: str) -> bool:
    return poi_label == wanted or simple_poi(poi_label) == wanted


def labels_at(seeds: list[dict], x: float, y: float, radius: float = POI_RADIUS) -> list[tuple[str, int]]:
    """What the remaining patterns have at a place on the map, as [(label, number of patterns)] with the most common first."""
    counts: dict[str, int] = {}
    for seed in seeds:
        found = {p.get("label", "") for p in seed.get("pois", []) if _near(p, x, y, radius)}
        for label in found or {NOTHING}:
            counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def apply_constraints(seeds: list[dict], constraints: list[dict], radius: float = POI_RADIUS) -> list[dict]:
    """Patterns that have, at every plotted place, the label the player saw there (label NOTHING or None: nothing is there)."""
    result = seeds
    for c in constraints:
        x, y, label = c["x"], c["y"], c.get("label") or NOTHING
        if label == NOTHING:
            result = [s for s in result if not any(_near(p, x, y, radius) for p in s.get("pois", []))]
        else:
            result = [s for s in result if any(_near(p, x, y, radius) and _same_label(p.get("label", ""), label) for p in s.get("pois", []))]
    return result


def informative_places(seeds: list[dict], limit: int = 40, buildings_only: bool = False) -> list[tuple[float, float, int]]:
    """
    Places where the remaining patterns differ the most, as [(x, y, number of different things there)]. The plotting window highlights them,
    so the player knows where to look first. Places are the points of the patterns merged by distance.
    """
    clusters: list[list] = []  # [x, y, set of labels]
    for seed in seeds:
        for p in seed.get("pois", []):
            if buildings_only and not building_type(p.get("label", "")):
                continue
            for c in clusters:
                if _near(p, c[0], c[1], POI_RADIUS):
                    c[2].add(simple_poi(p.get("label", "")) if buildings_only else p.get("label", ""))
                    break
            else:
                clusters.append([p["x"], p["y"], {simple_poi(p.get("label", "")) if buildings_only else p.get("label", "")}])
    scored = []
    for x, y, labels in clusters:
        scored.append((x, y, len(labels) + (1 if any(not any(_near(p, x, y, POI_RADIUS) for p in s.get("pois", [])) for s in seeds) else 0)))
    scored.sort(key=lambda t: -t[2])
    return scored[:limit]
