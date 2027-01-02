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
    assert len(seeds) == 520 and len(maps) == 6
    for map_info in maps:
        assert os.path.isfile(os.path.join(maps_path, map_info["image"]))
    width, height = maps[0]["size"]
    for seed in seeds:
        assert seed["pois"]
        for poi in seed["pois"]:
            assert -50 <= poi["x"] <= width + 50 and -50 <= poi["y"] <= height + 50
            assert not poi["label"].endswith(": empty")


def test_filter_seeds_and_options_narrow_down():
    from lib.map_view import ANY, NONE_LABEL, filter_seeds, options_for, seed_value

    maps_path = os.path.join(os.path.dirname(__file__), "..", "resources", "maps")
    _, seeds = load_map_data(maps_path)
    assert len(filter_seeds(seeds, {})) == 520 and len(filter_seeds(seeds, {"nightlord": ANY})) == 520
    gladius = filter_seeds(seeds, {"nightlord": "Gladius"})
    assert len([s for s in gladius if not s.get("dlc")]) == 40 and all(seed_value(s, "nightlord") == "Gladius" for s in gladius)
    # Every choice offered by options_for leads to at least one pattern, and the offered choices shrink as criteria are added.
    criteria = {"nightlord": "Gladius"}
    spawns = options_for(seeds, criteria, "spawn")
    assert spawns and all(filter_seeds(seeds, {**criteria, "spawn": s}) for s in spawns)
    assert len(options_for(seeds, {}, "night1.boss")) >= len(options_for(seeds, criteria, "night1.boss"))
    # The options of a field ignore the choice made in that same field, so the user can still change it.
    assert options_for(seeds, {"nightlord": "Gladius"}, "nightlord") == options_for(seeds, {}, "nightlord")
    assert seed_value({"event": ""}, "event") == NONE_LABEL and seed_value({"night1": {"boss": "X"}}, "night1.boss") == "X"


def test_settings_roundtrip_and_damaged_files(tmp_path):
    from lib.map_view import DEFAULT_HOTKEYS, default_settings, load_settings, save_settings

    file = str(tmp_path / "s.json")
    assert load_settings(file) == default_settings()
    settings = default_settings()
    settings.update({"opacity": 55, "seed": "042", "hotkeys": {"toggle_map": "<ctrl>+<alt>+j"}})
    save_settings(file, settings)
    loaded = load_settings(file)
    assert loaded["opacity"] == 55 and loaded["seed"] == "042" and loaded["hotkeys"]["toggle_map"] == "<ctrl>+<alt>+j"
    assert loaded["hotkeys"]["toggle_overlay"] == DEFAULT_HOTKEYS["toggle_overlay"]  # keys missing from the file keep their default
    (tmp_path / "s.json").write_text('{"opacity": "not a number", "hotkeys": 5}')
    assert load_settings(file) == default_settings()
    (tmp_path / "s.json").write_text("{broken")
    assert load_settings(file) == default_settings()


def test_hotkey_actions_run_on_the_tk_thread():
    from lib.hotkeys import HotkeyManager

    class FakeRoot:
        def after(self, delay, func):
            pass

    calls = []
    manager = HotkeyManager(FakeRoot(), {"zoom_in": "<ctrl>+<alt>+=", "unknown": "<ctrl>+x"}, {"zoom_in": lambda: calls.append("zoom")})
    assert list(manager.hotkeys) == ["<ctrl>+<alt>+="]  # bindings without an action are ignored
    manager.hotkeys["<ctrl>+<alt>+="]()  # what the listener thread does when the keys are pressed
    assert calls == []  # not run on the listener thread, only queued
    manager._poll()  # what the Tk thread does regularly
    assert calls == ["zoom"]
