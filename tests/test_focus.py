from lib.focus import GameFocus


def focus(*windows):
    seq = iter(windows)
    f = GameFocus(probe=lambda: next(seq), own_pid=1)
    return [f.update() for _ in windows]


def test_hides_only_outside_game_and_helper():
    assert focus((5, "nightreign.exe"), (7, "chrome.exe"), (1, "nightreignhelper.exe"), None, (5, "nightreign.exe")) == [True, False, True, True, True]


def test_never_hides_before_the_game_was_seen():
    assert focus((7, "chrome.exe"), (8, "explorer.exe")) == [True, True]


def test_unreadable_window_keeps_overlays():
    assert focus((5, "nightreign.exe"), (9, "")) == [True, True]
