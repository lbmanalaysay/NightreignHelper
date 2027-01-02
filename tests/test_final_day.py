"""After Day 2 the Nightlord's weaknesses stay on the map screen; the timer names the day, the ring and its state."""

from lib import timer_feature as tf
from lib.map_feature import MapFeature
from tests.test_timer import make


def test_weaknesses_stay_after_day_two():
    f = MapFeature.__new__(MapFeature)
    f.settings = {"criteria": {"nightlord": "Libra"}, "map_enabled": True, "edit_mode": False, "follow_game_map": True}
    f.reset_session = lambda: f.settings.update(criteria={})
    f.end_run()
    assert f.run_over and f.final_lord == "Libra" and f._wanted()  # the map is still looked for, to place the icons
    f.end_run()  # a run in which no Nightlord was recognized shows nothing, not the one of the run before
    assert f.final_lord == "" and not f._wanted()


def test_timer_names_day_ring_and_state():
    _, t, _ = make()
    for day, elapsed, ring, state in ((1, 10, 1, "Open"), (1, 300, 1, "Closing"), (2, 500, 2, "Open"), (2, 700, 2, "Closing")):
        t.start(day, elapsed)
        assert t.view()["label"] == f"Day {day} - Ring {ring}\n{state}"
