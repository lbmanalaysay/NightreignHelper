import zipfile
from os import path

from lib import diag


def test_log_error_and_report(tmp_path):
    diag._state["ready"] = False
    diag.init(str(tmp_path), "9.9.9", screen=(1920, 1080))
    diag.log("map", "hello")
    try:
        1 / 0
    except ZeroDivisionError:
        diag.error("timer", "boom")
    text = open(path.join(str(tmp_path), "helper.log"), encoding="utf-8").read()
    assert "[map] hello" in text and "ZeroDivisionError" in text and "v9.9.9" in text
    out = diag.report(note="t")
    with zipfile.ZipFile(out) as z:
        assert "helper.log" in z.namelist() and "about.json" in z.namelist()
    diag._state["ready"] = False


def test_no_default_hotkeys_and_legacy_cleared():
    from lib.map_view import DEFAULT_HOTKEYS, DEFAULT_PAD_HOTKEYS, LEGACY_HOTKEYS

    assert not any(DEFAULT_HOTKEYS.values()) and not any(DEFAULT_PAD_HOTKEYS.values())
    assert LEGACY_HOTKEYS["toggle_overlay"]  # what older versions came with, cleared once when found unchanged in a saved file
