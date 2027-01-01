from types import SimpleNamespace
from lib import timer_feature as tf


class Fake:
    def __init__(self):
        self.settings = {}
        self.resets = 0
        self.saves = 0
        self.data_path = "/tmp"
        self.screen_size = (1920, 1080)

    def save(self):
        self.saves += 1

    def end_run(self):
        self.resets += 1


class Root:
    def after(self, _ms, fn=None):
        pass


def make():
    f = Fake()
    f.root = Root()
    t = tf.TimerFeature(f)
    t.update_overlay = lambda: None
    played = []
    t.sound.play = lambda root, beeps, volume, custom: played.append(beeps)
    return f, t, played


def test_defaults_fill_partial_settings():
    s = {"timer": {"volume": 10, "levels": [{"seconds": 90}]}}
    out = tf.timer_settings(s)
    assert out["volume"] == 10 and out["levels"][0]["seconds"] == 90 and out["levels"][0]["beeps"] == 1 and len(out["levels"]) == 3


def test_clock():
    assert tf.clock(0) == "00:00" and tf.clock(59.2) == "01:00" and tf.clock(450) == "07:30"


def test_match_text():
    assert tf.match_text("The Night's tide grows stronger.") == "tide1"
    assert tf.match_text("Rains gather, portending the tide of Night.") == "tide2"
    assert tf.match_text("DAY II") == "day2" and tf.match_text("DAY 1") == "day1"
    assert tf.match_text("You are in day 1 of a long journey through the lands") is None


def test_warnings_and_colors():
    f, t, played = make()
    t.start(1, 380)  # 70 s before the first closed ring (450)
    t._warn(t.elapsed())
    assert played == [] and t.color == tf.NORMAL_COLOR
    t.t0 -= 12  # 58 s left
    t._warn(t.elapsed())
    assert played == [1] and t.color == tf.LEVEL_COLORS[0]
    t.t0 -= 30
    t._warn(t.elapsed())
    assert played == [1, 2] and t.color == tf.LEVEL_COLORS[1]
    t.t0 -= 20
    t._warn(t.elapsed())
    assert played == [1, 2, 3] and t.color == tf.LEVEL_COLORS[2]
    t._warn(t.elapsed())
    assert played == [1, 2, 3]  # never twice


def test_late_start_does_not_spam():
    f, t, played = make()
    t.start(1, 442)  # 8 s left: warnings 1 and 2 are long past (skipped), warning 3 just passed
    t._warn(t.elapsed())
    assert played == [3]


def test_sync_and_day_flow():
    f, t, played = make()
    t.sync("tide1")
    assert t.state == "running" and t.day == 1 and abs(t.elapsed() - 270) < 1
    t.t0 -= 700  # day over
    t.tick()
    assert t.state == "boss" and f.resets == 0
    t.start()
    assert t.day == 2 and t.state == "running"
    t.t0 -= 900
    t.tick()
    assert t.state == "done" and f.resets == 1


def test_view_event_window_and_adjust():
    f, t, _ = make()
    assert t.view()["main"] == "--:--"
    t.start(1, 100)
    v = t.view()
    assert v["main"] == "02:50" and "opens" in v["event"]
    t.adjust(10)
    assert abs(t.elapsed() - 110) < 1
    t.start(2, 130)
    assert "now" in t.view()["event"]


def test_beep_file(tmp_path):
    p = str(tmp_path / "b.wav")
    tf.make_beep(p, 50)
    import wave

    with wave.open(p) as w:
        assert w.getnframes() > 1000


def test_new_defaults():
    s = tf.timer_settings({})
    assert s["volume"] == 10 and s["opacity"] == 20 and s["scale"] == 0.5 and s["x"] is None and s["levels"][1]["seconds"] == 30


def test_adjust_does_not_save():
    f, t, _ = make()
    t.start(1, 100)
    saved = f.saves
    for _ in range(20):
        t.adjust(1)
    assert f.saves == saved and abs(t.elapsed() - 120) < 1


def test_read_areas_cover_the_game_text():
    from types import SimpleNamespace
    from lib.timer_feature import TimerFeature

    # where the text sits in a 1920x1080 screenshot: the tide messages (one and two lines) and the DAY banner
    texts = [(1588, 180, 1881, 203), (1617, 160, 1881, 215), (820, 565, 1105, 638)]
    for scale in (1, 4 / 3, 2):
        screen = SimpleNamespace(screen_size=(int(1920 * scale), int(1080 * scale)))
        boxes = [box for box, _kind in TimerFeature._regions(SimpleNamespace(feature=screen))]
        for left, top, right, bottom in texts:
            assert any(b[0] <= left * scale and b[1] <= top * scale and b[2] >= right * scale and b[3] >= bottom * scale for b in boxes)


def test_countdown_stands_still_while_adjusting(monkeypatch):
    from lib import timer_feature

    now = [1000.0]
    monkeypatch.setattr(timer_feature, "monotonic", lambda: now[0])
    queued = []
    feature = SimpleNamespace(root=SimpleNamespace(after=lambda _ms, f: queued.append(f)), settings={}, data_path="", save=lambda: None, screen_size=(1920, 1080), away=False)
    timer = timer_feature.TimerFeature(feature)
    timer.update_overlay = lambda: None
    timer.start(1, 100.0)
    down = [True]
    timer.hold_adjust("", -1, lambda: down[0])
    now[0] += 2
    assert timer.elapsed() == 99  # frozen: only the adjustment moved it
    down[0] = False
    queued.pop()()
    assert timer.elapsed() == 101  # released: the 2 seconds are taken off


def test_overlay_is_hidden_in_the_lobby_and_before_the_game_is_seen():
    from types import SimpleNamespace

    from lib.timer_feature import TimerFeature

    feature = SimpleNamespace(away=False, in_lobby=False, settings={}, focus=SimpleNamespace(probed=True, seen_game=False))
    timer = SimpleNamespace(settings={"show": True}, edit_mode=False, state="waiting", feature=feature)
    assert TimerFeature.overlay_hidden(timer)  # the game was not started yet
    feature.focus.seen_game = True
    assert not TimerFeature.overlay_hidden(timer)
    feature.in_lobby = True
    assert TimerFeature.overlay_hidden(timer)
    timer.edit_mode = True
    assert not TimerFeature.overlay_hidden(timer)


def test_after_day_2_everything_stops_until_a_new_day_1(monkeypatch):
    from lib.timer_feature import TimerFeature

    feature = SimpleNamespace(root=None, settings={}, data_path="", save=lambda: None, screen_size=(1920, 1080), away=False)
    feature.end_run = lambda: setattr(feature, "run_over", True)
    timer = TimerFeature(feature)
    timer.update_overlay = lambda: None
    timer.start(1)
    timer._day_over()
    timer._seen("day1")  # the DAY II banner with its strokes read as one
    assert (timer.day, timer.state) == (2, "running")
    timer._day_over()
    assert feature.run_over and timer.state == "done"
    timer._seen("day2")
    assert feature.run_over
    timer._seen("day1")
    assert not feature.run_over and (timer.day, timer.state) == (1, "running")
