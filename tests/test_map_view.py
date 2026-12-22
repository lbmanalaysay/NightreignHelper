import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib.map_view import MAX_SCALE, MIN_SCALE, ViewTransform, load_map_data


def test_zoom_keeps_point_under_cursor_fixed():
    view = ViewTransform(scale=1.0, offset_x=30, offset_y=-10)
    before = view.to_map(200, 150)
    view.zoom_at(200, 150, 2.0)
    after = view.to_map(200, 150)
    assert abs(before[0] - after[0]) < 1e-9 and abs(before[1] - after[1]) < 1e-9
    assert view.scale == 2.0


def test_zoom_is_clamped():
    view = ViewTransform()
    view.zoom_at(0, 0, 1000)
    assert view.scale == MAX_SCALE
    view.zoom_at(0, 0, 1e-9)
    assert view.scale == MIN_SCALE


def test_fit_centers_whole_map():
    view = ViewTransform()
    view.fit(2000, 1000, 800, 800)
    assert view.scale == 0.4
    assert view.to_screen(0, 0) == (0, 200)
    assert view.to_screen(2000, 1000) == (800, 600)


def test_pan_and_roundtrip():
    view = ViewTransform(scale=3)
    view.pan(10, 20)
    assert view.to_map(*view.to_screen(5, 7)) == (5, 7)


def test_load_map_data_handles_missing_and_bad_files(tmp_path):
    assert load_map_data(str(tmp_path)) == ([], [])
    (tmp_path / "maps.json").write_text("not json")
    assert load_map_data(str(tmp_path)) == ([], [])
    (tmp_path / "maps.json").write_text('{"maps":[{"id":"a","size":[1,1]}],"seeds":[{"id":"1","map":"a"},{"id":"2","map":"zzz"}]}')
    maps, seeds = load_map_data(str(tmp_path))
    assert len(maps) == 1 and [s["id"] for s in seeds] == ["1"]


def test_bundled_map_data_is_complete():
    maps_path = os.path.join(os.path.dirname(__file__), "..", "resources", "maps")
    maps, seeds = load_map_data(maps_path)
    assert len(seeds) == 320 and len(maps) == 5
    for map_info in maps:
        assert os.path.isfile(os.path.join(maps_path, map_info["image"]))
    width, height = maps[0]["size"]
    for seed in seeds:
        assert seed["pois"]
        for poi in seed["pois"]:
            assert -50 <= poi["x"] <= width + 50 and -50 <= poi["y"] <= height + 50
            assert not poi["label"].endswith(": empty")
