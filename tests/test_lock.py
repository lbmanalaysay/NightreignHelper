from lib.hotkeys import HotkeyManager
from lib.map_feature import MapFeature


class Scorer:
    def __init__(self, ranked):
        self.ranked = ranked

    def rank(self, *_args, **_kw):
        return self.ranked


def locked(ranked):
    f = MapFeature.__new__(MapFeature)
    f.seeds, f.locked, f.scorer, f.log = [], ("default", "Gladius", "016"), Scorer(ranked), lambda _t: None
    return f.verify_lock(None, None, (0, 0))


def test_lock_kept_broken_or_unsure():
    assert locked([(0.6, "016"), (0.4, "003")]) is True
    assert locked([(0.6, "003"), (0.4, "016")]) is False  # another pattern fits clearly better: a new expedition
    assert locked([(0.2, "003"), (0.1, "016")]) is None  # nothing fits: a fading or covered map
    assert locked([]) is None


def test_two_actions_never_share_a_key():
    f = MapFeature.__new__(MapFeature)
    f.settings = {"hotkeys": {"a": "<f5>", "b": ""}, "pad_hotkeys": {}}
    f.rebind, f.save, f.listeners = lambda: None, lambda: None, []
    f.set_binding("b", "<f5>", False)
    assert f.settings["hotkeys"] == {"a": "", "b": "<f5>"}


def test_empty_hotkeys_are_skipped():
    assert list(HotkeyManager(None, {"a": "", "b": "<f5>"}, {"a": print, "b": print}).hotkeys) == ["<f5>"]
