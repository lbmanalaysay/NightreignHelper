import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib.controller import ControllerManager, describe_hotkey, pad_hotkey_text, parse_pad_hotkey
from lib.keys import to_hotkey
from lib.map_view import NOTHING, apply_constraints, informative_places, labels_at, load_map_data, load_settings


def test_pad_hotkey_round_trip_and_text():
    assert parse_pad_hotkey("pad:back+dpad_up") == {"back", "dpad_up"}
    assert pad_hotkey_text({"dpad_up", "back"}) == "pad:dpad_up+back"
    assert parse_pad_hotkey("pad:nonsense") == frozenset()
    assert describe_hotkey("pad:back+dpad_up") == "View+\u2191"
    assert describe_hotkey("<ctrl>+<alt>+m") == "Ctrl+Alt+M"


class FakeRoot:
    def after(self, *_):
        pass


def test_controller_combo_fires_once_until_released():
    manager = ControllerManager(FakeRoot())
    fired = []
    manager.set_bindings({"go": "pad:back+dpad_up", "kb": "<ctrl>+m"}, {"go": lambda: fired.append(1), "kb": lambda: None})
    assert list(manager.bindings) == [frozenset({"back", "dpad_up"})]
    states = iter([{"back"}, {"back", "dpad_up"}, {"back", "dpad_up"}, {"back", "dpad_up"}, set(), {"back", "dpad_up"}] + [set()] * 200)
    manager.reader = lambda: next(states, set())
    manager.start()
    time.sleep(0.5)
    manager.stop()
    while not manager.queue.empty():
        manager.queue.get()()
    assert fired == [1, 1]


def test_key_conversion():
    assert to_hotkey("M", True, True, False) == "<ctrl>+<alt>+m"
    assert to_hotkey("F5", False, False, False) == "<f5>"
    assert to_hotkey("PageDown", True, False, True) == "<ctrl>+<shift>+<page_down>"
    assert to_hotkey("Control", True, False, False) == ""


def test_plotting_narrows_patterns():
    _, seeds = load_map_data(os.path.join(os.path.dirname(__file__), "..", "resources", "maps"))
    seeds = [s for s in seeds if s["map"] == "crater"]
    poi = seeds[0]["pois"][0]
    options = labels_at(seeds, poi["x"], poi["y"])
    assert sum(n for _, n in options) >= len(seeds)  # every pattern is counted at least once
    label = next(l for l, _ in options if l != NOTHING)
    narrowed = apply_constraints(seeds, [{"x": poi["x"], "y": poi["y"], "label": label}])
    assert seeds[0] in narrowed and 0 < len(narrowed) <= len(seeds)
    nothing = apply_constraints(seeds, [{"x": poi["x"], "y": poi["y"], "label": NOTHING}])
    assert not set(map(id, narrowed)) & set(map(id, nothing))
    assert informative_places(seeds)[0][2] > 1


def test_settings_defaults(tmp_path):
    settings = load_settings(str(tmp_path / "missing.json"))
    assert settings["preset"] == "balanced" and settings["label_level"] == "short" and settings["auto_show"] is True
