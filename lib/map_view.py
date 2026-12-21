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
from json import load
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
