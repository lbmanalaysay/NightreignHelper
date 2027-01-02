"""
The map feature: patterns, settings, overlay window, tracking of the game's map, keyboard and controller hotkeys.
The control panel and the pattern window only call this class, so all the rules live here (and can be tested without a window).
"""

import json
from os import listdir, makedirs, path, remove
from time import strftime
from threading import Lock, Thread, Event
from time import perf_counter, sleep
from typing import Callable

import cv2
import numpy as np

from lib import diag
from lib.focus import GameFocus
from lib.constants import CHARACTER_DETECTION, DETECTION_BOXES
from lib.cleared import ClearedTracker, key as cleared_key
from lib.lobby import LobbyDetector
from lib.auto_detect import ICON_FAST_MARGIN, ICON_MARGIN, ICON_MIN_SCORE, PORTRAIT_REGION, IconScorer, NightlordMatcher, pick_seed, pick_spawn, scaled_region, spawn_evidence
from lib.poi_icons import PoiIcons
from lib.labels import LEVELS, load_overrides, nightlord_label, hidden_label
from lib.map_tracker import PERFORMANCE_PRESETS, MapPlacement, MapTracker
from lib.map_view import (
    LEGACY_HOTKEYS,
    LEGACY_PAD_HOTKEYS,
    apply_constraints,
    filter_seeds,
    load_map_data,
    load_settings,
    save_settings,
    seed_value,
)

AUTO_ATTEMPTS = 4  # tries to recognize the pattern each time the game map is opened
MAX_PATTERNS_FOR_OVERLAY = 3  # the overlay is offered when the plotted facts leave this many patterns or fewer
LOST_AFTER = {"low": 1.5, "balanced": 0.9, "full": 0.45}  # the game map counts as closed when it was not seen for this long (by performance setting)
REVERIFY_AFTER = 30.0  # seconds with the map closed after which a locked pattern is checked against the buildings again
LOCK_BROKEN_MARGIN = 0.08  # another pattern fitting this much better than the locked one means it is a new expedition
LOOK_EVERY = {"low": 0.5, "balanced": 0.3, "full": 0.12}  # how often the screen is checked while the map is closed
VISUAL_KEYS = {"opacity", "dot_size", "font_size"}
ACTIONS = {
    "toggle_overlay": "Show / hide overlay",
    "next_pattern": "Next pattern",
    "previous_pattern": "Previous pattern",
    "toggle_labels": "Labels on / off",
    "cycle_label_level": "Label length",
    "toggle_edit": "Edit alignment",
    "retry_detect": "Recognize again",
    "toggle_recognition": "Stop / resume recognizing",
    "toggle_click_mode": "Click mode (hide labels)",
    "hide_label_at_cursor": "Hide label under the mouse",
    "timer_start": "Timer: the day starts now",
    "timer_plus": "Timer: more time left (+1 s)",
    "timer_minus": "Timer: less time left (-1 s)",
    "timer_reset": "Timer: reset",
    "toggle_timer": "Timer: show / hide",
    "toggle_timer_edit": "Timer: move / resize",
    "toggle_map_detection": "Map detection on / off",
    "report_problem": "Mark this as wrong (saves a report)",
    "toggle_armament_detection": "Armament detection on / off",
    "toggle_character_detection": "Character detection on / off",
    "toggle_advanced_mode": "Advanced mode on / off",
    "toggle_detailed_scaling": "Detailed scaling on / off",
}
ACTION_GROUPS = [
    ("General", ["toggle_armament_detection", "toggle_map_detection", "report_problem"]),
    ("Armaments", ["toggle_character_detection", "toggle_advanced_mode", "toggle_detailed_scaling"]),
    ("Map overlay", ["toggle_overlay", "next_pattern", "previous_pattern", "toggle_labels", "cycle_label_level", "toggle_edit", "retry_detect", "toggle_recognition", "toggle_click_mode", "hide_label_at_cursor"]),
    ("Ring timer", ["timer_start", "timer_plus", "timer_minus", "timer_reset", "toggle_timer", "toggle_timer_edit"]),
]


def load_matchups(file_path: str) -> dict:
    """{nightlord: {"weak": [...], "resist": [...], "immune": [...]}}; empty when the file cannot be read."""
    try:
        with open(file_path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def seed_number(seed: dict) -> str:
    """"017", or "1005-DLC" for a pattern that came with The Forsaken Hollows."""
    return f"{seed['id']}-DLC" if seed.get("dlc") else str(seed["id"])


class MapFeature:
    run_over = False  # Day 2 is over: nothing is read or labeled until the next run
    final_lord = ""  # the Nightlord of that run: its weaknesses stay on the map screen for the last fight
    in_lobby = False  # the Expeditions or character screen was seen and no expedition has shown up since
    _buildings_first = False  # "Recognize again" reads the buildings before the spawn point

    def __init__(self, root, maps_path: str, settings_path: str, screen_size: tuple[int, int], data_path: str):
        self.root = root
        self.maps_path = maps_path
        self.settings_path = settings_path
        self.screen_size = screen_size
        self.settings = load_settings(settings_path)
        if not self.settings.get("hotkeys_migrated"):  # older versions came with default keys: clear those, keep the ones the player chose
            for table, legacy in (("hotkeys", LEGACY_HOTKEYS), ("pad_hotkeys", LEGACY_PAD_HOTKEYS)):
                for name, text in list(self.settings[table].items()):
                    if text and text == legacy.get(name):
                        self.settings[table][name] = ""
            self.settings["hotkeys_migrated"] = True
        self.settings.update(auto_show=True, follow_game_map=True, auto_overlay=True)
        # every start is a new session: Nightlord and map type are on Automatic and nothing is remembered from the last expedition
        self.settings.update(nightlord_override="", map_override="", criteria={}, constraints=[], overlay_enabled=False)
        self._timer_failed = False
        self._seen_at, self._verify_left, self._verify_at = 0.0, 0, 0.0
        self.host_actions: dict = {}  # actions of the armament part, added by the control panel  # no longer options: the overlay always follows the game map and turns on by itself
        self.maps, self.seeds = load_map_data(maps_path)
        self.overrides = load_overrides(path.join(data_path, "label_overrides.json"))
        self.index = 0
        self.overlay = None  # created on first use (needs the Qt application)
        self.tracker = MapTracker(maps_path, self.settings["preset"])
        self.edit_mode = False
        self._visual_after = None
        self._save_after = None
        self.click_mode = False
        self.hidden_labels: dict[str, set[str]] = {}  # per pattern: the labels the player took away (the dots stay)
        self.detect_requested = False  # the panel wants to know which map is open even if the overlay is off
        self._lock = Lock()
        self._result: tuple[MapPlacement | None, float] = (None, 0.0)
        self._stop = Event()
        self._thread: Thread | None = None
        self.hotkeys = None
        self.controller = None
        self.listeners: list[Callable[[], None]] = []  # called (on the Tk thread) when something the panel shows has changed
        self.last_error = ""
        self.matcher: NightlordMatcher | None = None
        self.poi_icons = PoiIcons(maps_path)
        self.scorer = IconScorer(self.poi_icons)
        self.data_path = data_path
        from lib.constants import APP_VERSION
        from lib.timer_feature import TimerFeature

        diag.init(data_path, APP_VERSION, root=root, screen=tuple(self.screen_size) if hasattr(self, "screen_size") else "")

        self.timer = TimerFeature(self)
        self.auto_state = "idle"  # idle (map not open), looking, found, unclear
        self.auto_details: list[str] = []  # what each recognition step found, for the panel and the log
        self._auto_blocked = False  # the player turned the overlay off: recognition does not turn it on again until the map is reopened
        self._retry = False
        self._last_frame: tuple | None = None  # (bgr, origin, placement) kept for the debug snapshot
        self.auto_info = ""  # what was recognized, shown in the panel
        self._auto_pending: dict | None = None
        self._auto_key: tuple = ()
        self.locked: tuple | None = None  # (map, nightlord, seed id) found by the recognition: kept while the map is opened and closed again
        self._auto_session_tries = 0
        self._auto_best_fields = 0
        self._was_found = False
        self._shown_state = ""
        self.focus = GameFocus()
        self._away = False
        self.lobby = LobbyDetector(path.dirname(path.abspath(maps_path)), screen_size)
        self._lobby_seen = False  # set by the watching thread, handled on the Tk thread
        self._character_hits, self._character_last = 0, 0.0
        self.cleared = ClearedTracker(path.dirname(path.abspath(maps_path)), screen_size)
        self.matchups = load_matchups(path.join(path.dirname(path.abspath(maps_path)), "matchups.json"))
        self._cleared_at, self._cleared_changed = 0.0, False
        self.on_away: Callable[[bool], None] = lambda _away: None  # the main program hides the armament overlay with it

    @property
    def away(self) -> bool:
        """True while the overlays are to be hidden because another program is in front."""
        settings = self.settings
        return bool(settings.get("hide_when_away", True)) and not settings.get("debug_view") and not self.focus.in_front

    def _check_focus(self) -> None:
        self.focus.update()
        away = self.away
        if away == self._away:
            return
        self._away = away
        diag.log("focus", "game not in front: overlays hidden" if away else "overlays back")
        self.on_away(away)
        for listener in self.listeners:
            listener()

    # ---- patterns ------------------------------------------------------------------------------------------------------------------
    @property
    def criteria(self) -> dict[str, str]:
        return {k: v for k, v in self.settings["criteria"].items() if isinstance(v, str) and k != "seed_id"}

    @property
    def constraints(self) -> list[dict]:
        return self.settings["constraints"]

    def candidates(self) -> list[dict]:
        found = apply_constraints(filter_seeds(self.seeds, self.criteria), self.constraints)
        pinned = self.settings["criteria"].get("seed_id")
        if pinned:
            found = [seed for seed in found if seed["id"] == pinned] or found
        return found

    def unpin(self) -> None:
        self.settings["criteria"].pop("seed_id", None)

    def current_seed(self) -> dict | None:
        found = self.candidates()
        if not found or len(found) > MAX_PATTERNS_FOR_OVERLAY:
            return None
        return found[self.index % len(found)]

    def can_show(self) -> bool:
        return bool(self.display_pois())

    def display_map(self) -> str:
        maps = {s["map"] for s in self.candidates()}
        return next(iter(maps)) if len(maps) == 1 else ""

    def display_pois(self) -> list[dict]:
        return [p for p in self._pattern_pois() if not hidden_label(p)]

    def _pattern_pois(self) -> list[dict]:
        """
        What the overlay draws: all points of the pattern when it is known (or of the selected one when there are up to 3 left); with
        more patterns left, only the points that all of them have, which are correct whatever the pattern turns out to be.
        """
        found = self.candidates()
        if not found:
            return []
        if len(found) <= MAX_PATTERNS_FOR_OVERLAY:
            return found[self.index % len(found)]["pois"]
        first, rest = found[0]["pois"], found[1:]
        return [p for p in first if all(any((q["x"] - p["x"]) ** 2 + (q["y"] - p["y"]) ** 2 < 36 and q.get("label") == p.get("label") for q in s["pois"]) for s in rest)]

    def seed_title(self, seed: dict | None) -> str:
        if not seed:
            return ""
        return f"#{seed_number(seed)}  {nightlord_label(seed.get('nightlord', ''))}  ({seed['map'].replace('_', ' ')})"

    def changed(self) -> None:
        self.index = 0 if self.index >= len(self.candidates()) else self.index
        self._apply()
        for listener in self.listeners:
            listener()
        self.save()

    def set_criterion(self, field: str, value: str) -> None:
        self.unpin()
        self.settings["criteria"][field] = value
        self.index = 0
        self.changed()

    def reset_session(self) -> None:
        """A run is over: forget the pattern and hide the overlay (called by the timer after the final ring of Day 2)."""
        self.cleared.reset()
        self.tracker.forget()
        self._buildings_first = False
        self.unpin()
        self.reset_criteria()
        self.settings["overlay_enabled"] = False
        self.locked = None
        self._auto_key = ()
        self._auto_blocked = False
        self.auto_state = "idle"
        self.auto_info = ""
        self.changed()

    def end_run(self) -> None:
        """The final ring of Day 2 closed: labels off and nothing more is read until a reset (Expeditions, character screen) or a new Day 1."""
        diag.log("timer", "Day 2 over: map labels and armament reading stopped")
        self.final_lord = self.criteria.get("nightlord") or ""
        self.run_over = True
        self.reset_session()

    def lobby_reset(self) -> None:
        """The Expeditions menu is open: everything about the last expedition is forgotten, the timer too."""
        diag.log("lobby", "Expeditions menu: map and timer reset")
        self.settings.update(nightlord_override="", map_override="")
        self._auto_session_tries = self._auto_best_fields = self._verify_left = 0
        self._was_found = False
        if self.timer.state != "waiting":
            self.timer.stop()
        self.run_over = False
        self.reset_session()
        self.in_lobby = True
        self.save()

    def watch_lobby(self, was: int) -> int:
        """One look for the Expeditions menu; returns how many looks in a row have seen it. Two in a row reset, once."""
        if not self.settings.get("lobby_reset", True) or self.away or not self.lobby.visible(self._grab):
            return 0
        if was == 1:
            self._lobby_seen = True
        return min(was + 1, 2)

    def _lobby_loop(self) -> None:
        seen = 0
        while not self._stop.wait(0.8):
            try:
                seen = self.watch_lobby(seen)
            except Exception as e:  # the screen cannot be read right now (locked, display changing)
                diag.log("lobby", f"could not look: {e!r}")
                self._stop.wait(5)

    def reset_criteria(self) -> None:
        self.settings["criteria"] = {k: v for k, v in (("map", self.settings["map_override"]), ("nightlord", self.settings["nightlord_override"])) if v}
        self.settings["constraints"] = []
        self.index = 0
        self.changed()

    def add_constraint(self, x: float, y: float, label: str) -> None:
        self.unpin()
        self.settings["constraints"] = [c for c in self.constraints if (c["x"] - x) ** 2 + (c["y"] - y) ** 2 > 12 ** 2] + [{"x": round(x, 1), "y": round(y, 1), "label": label}]
        self.index = 0
        self.changed()

    def remove_constraint(self, position: int) -> None:
        if 0 <= position < len(self.constraints):
            self.unpin()
            del self.constraints[position]
            self.index = 0
            self.changed()

    def step_pattern(self, delta: int) -> None:
        found = self.candidates()
        if 1 < len(found) <= MAX_PATTERNS_FOR_OVERLAY:
            self.index = (self.index + delta) % len(found)
            self.changed()

    # ---- options -------------------------------------------------------------------------------------------------------------------
    def set_option(self, key: str, value) -> None:
        self.settings[key] = value
        if key in VISUAL_KEYS:  # sliders send many values per second: draw at most every 30 ms and save once the slider rests
            if self._visual_after is None:
                self._visual_after = self.root.after(30, self._flush_visual)
            return
        if key == "preset":
            self.tracker.set_preset(value)
        if key == "nightlord_override":
            self.unpin()
            if value:
                self.settings["criteria"]["nightlord"] = value
            else:
                self.settings["criteria"].pop("nightlord", None)
            self.index = 0
            self._auto_key = ()
        if key == "map_override":
            # A chosen map type is also the map filter of the patterns; "automatic" leaves the filter to the recognition.
            if value:
                self.settings["criteria"]["map"] = value
            else:
                self.settings["criteria"].pop("map", None)
            self.index = 0
            self._auto_key = ()
        self._apply()
        for listener in self.listeners:
            listener()
        self.save()

    def _flush_visual(self) -> None:
        self._visual_after = None
        if self.overlay is not None:
            self.overlay.set_options(self.options())
        if self._save_after is not None:
            self.root.after_cancel(self._save_after)
        self._save_after = self.root.after(600, self._save_later)

    def _save_later(self) -> None:
        self._save_after = None
        self.save()

    def toggle_option(self, key: str) -> None:
        self.set_option(key, not self.settings[key])

    def cycle_label_level(self) -> None:
        self.set_option("label_level", LEVELS[(LEVELS.index(self.settings["label_level"]) + 1) % len(LEVELS)])

    def set_category(self, category: str, shown: bool) -> None:
        self.settings["categories"][category] = shown
        self._apply()
        self.save()

    def set_color(self, category: str, color: str | None) -> None:
        if color:
            self.settings["colors"][category] = color
        else:
            self.settings["colors"].pop(category, None)
        self._apply()
        self.save()

    def options(self):
        from lib.overlay_qt import OverlayOptions

        s = self.settings
        return OverlayOptions(
            label_level=s["label_level"], show_labels=s["show_labels"], dot_size=float(s["dot_size"]), font_size=float(s["font_size"]),
            opacity=max(0.1, min(1.0, s["opacity"] / 100)), categories=s["categories"], colors=s["colors"], overrides=self.overrides,
            font_family=s["font_family"], font_bold=bool(s["font_bold"]),
        )

    # ---- overlay -------------------------------------------------------------------------------------------------------------------
    def ensure_overlay(self):
        if self.overlay is None:
            from lib.overlay_qt import MapOverlay

            self.overlay = MapOverlay(self.screen_size, self.options())
            saved = self.settings["calibration"].get(self._screen_key())
            if isinstance(saved, dict) and {"scale", "x", "y"} <= saved.keys():
                self.overlay.calibration = {k: float(saved[k]) for k in ("scale", "x", "y")}
        return self.overlay

    def _screen_key(self) -> str:
        return f"{self.screen_size[0]}x{self.screen_size[1]}"

    def toggle_overlay(self) -> None:
        self.last_error = ""
        self.run_over = False
        turning_off = self.settings["overlay_enabled"]
        self._auto_blocked = turning_off  # a manual "off" is respected until the map is closed and opened again
        self.set_option("overlay_enabled", not turning_off)

    def current_seed_id(self) -> str:
        found = self.candidates()
        return found[self.index % len(found)]["id"] if found else ""

    def toggle_label(self, key: str) -> None:
        hidden = self.hidden_labels.setdefault(self.current_seed_id(), set())
        hidden.symmetric_difference_update({key})
        self._apply()

    def show_all_labels(self) -> None:
        self.hidden_labels.pop(self.current_seed_id(), None)
        self.cleared.reset()
        self._apply()

    def set_click_mode(self, on: bool) -> None:
        self.click_mode = on
        overlay = self.ensure_overlay()
        overlay.on_label_click = self.toggle_label
        overlay.set_click_mode(on)
        if on and not overlay.isVisible():
            overlay.show()
        for listener in self.listeners:
            listener()

    def hide_label_at_cursor(self) -> None:
        """Hotkey: takes away (or brings back) the label that is under the mouse pointer."""
        if self.overlay is None or not self.overlay.isVisible():
            return
        from PySide6.QtGui import QCursor

        pos = QCursor.pos()
        key = self.overlay.label_at(pos.x() - self.overlay.x(), pos.y() - self.overlay.y())
        if key is not None:
            self.toggle_label(key)

    def set_edit(self, on: bool) -> None:
        self.edit_mode = on
        overlay = self.ensure_overlay()
        overlay.set_locked(not on)
        if not on:
            self.settings["calibration"][self._screen_key()] = {k: round(v, 3) for k, v in overlay.calibration.items()}
            self.save()
        self._apply()
        for listener in self.listeners:
            listener()

    def reset_alignment(self) -> None:
        self.ensure_overlay().reset_calibration()
        self.settings["calibration"].pop(self._screen_key(), None)
        self.save()

    def nudge(self, dx: float = 0, dy: float = 0, zoom: float = 1.0) -> None:
        self.ensure_overlay().nudge(dx, dy, zoom)

    def detected_variant(self) -> str:
        placement, seen = self._result
        return placement.variant if placement and perf_counter() - seen < LOST_AFTER[self.tracker.preset] else ""

    def status(self) -> str:
        """One plain line for the panel: what was found, or what to do next. The technical details are in the log."""
        if self.away:  # seen only when the panel is visible beside the other window
            return "Paused: game not in front"
        lines = []
        if self.last_error:
            lines.append(self.last_error if "hotkeys" in self.last_error else "Something went wrong. Press “Save report for troubleshooting”.")
        lines.append("Day 2 is over: starts again at the next run" if self.run_over else self._next_step())
        return "\n".join(lines)

    def _next_step(self) -> str:
        if self.edit_mode:
            return "Drag the dots onto the game's icons, then turn off Edit alignment."
        settings, found, auto = self.settings, self.candidates(), self.settings["auto_identify"]
        if not found:
            return "No pattern matches. Press Recognize again."
        if auto and self.auto_state == "looking":
            return "Looking at your map…"
        pinned = found[0]["id"] if len(found) == 1 else settings["criteria"].get("seed_id")
        if pinned:
            seed = next((s for s in found if s["id"] == pinned), found[0])
            text = f"Found: {nightlord_label(seed['nightlord'])} · {seed['map'].replace('_', ' ').title()} map · pattern #{seed_number(seed)}"
            variant, expected = self.detected_variant(), self.display_map()
            if settings["follow_game_map"] and settings["overlay_enabled"] and variant and expected and variant != expected:
                text += f"\nThe game shows the {variant.replace('_', ' ')} map, so the overlay is hidden."
            return text
        if self.criteria or self.constraints:
            if not self.criteria.get("nightlord"):
                return "Pick the Nightlord in Find pattern."
            clue = "a building you can see" if self.criteria.get("spawn") else "your spawn point"
            return f"{len(found)} patterns left. Click {clue} in Find pattern."
        if not auto:
            return "Automatic recognition is off. Use Find pattern, or turn it on."
        if self.auto_state in ("found", "unclear"):
            return "Couldn't tell. Press Recognize again, or use Find pattern."
        return "Open your map in the game."

    def detection_text(self) -> str:
        if not self.settings["auto_identify"]:
            return "Automatic recognition is off"
        titles = {"idle": "Recognition: waiting for the in-game map", "looking": "Recognition: looking…", "found": "Recognition: done", "unclear": "Recognition: not sure"}
        text = titles.get(self.auto_state, "")
        if self.auto_details:
            text += "\n" + "\n".join(self.auto_details)
        return text

    def toggle_recognition(self) -> None:
        """Stops the automatic recognition (the tracking of zoom and scrolling goes on), or starts it again with a fresh try."""
        on = not self.settings["auto_identify"]
        self.set_option("auto_identify", on)
        if on:
            self.retry_detect()
        else:
            self.auto_state = "idle"
        for listener in self.listeners:
            listener()

    def night_lines(self) -> list[str]:
        """['Night 1: Boss', 'Night 2: Boss'] when all the remaining patterns agree on them."""
        found = self.candidates()
        lines = []
        for n in (1, 2):
            bosses = {seed_value(s, f"night{n}.boss") for s in found}
            lines.append(f"Night {n}: {next(iter(bosses))}" if len(bosses) == 1 else "")
        return [line for line in lines if line]

    def recognition_status(self) -> tuple[str, str]:
        """(text, color) for under the Nightlord icon: what the recognition knows right now."""
        if self.run_over:
            return "Run finished", "#aaaaaa"
        found = self.candidates()
        if self.auto_state == "looking":
            return "Recognizing…", "#6ec1ff"
        if len(found) == 1:
            return f"Seed locked · #{seed_number(found[0])}", "#5be37d"
        if self.settings["criteria"].get("seed_id") and found:
            chosen = self.settings["criteria"]["seed_id"]
            return f"Seed locked · #{seed_number(next((s for s in found if s['id'] == chosen), {'id': chosen}))}", "#5be37d"
        if len(found) > 1 and (self.criteria or self.constraints):
            return f"Narrowed pick · {len(found)} patterns left", "#ffd54a"
        return f"Not recognized · {len(found)} patterns", "#ff8a65"

    def info_lines(self) -> list[tuple[str, str]]:
        """Lines drawn under the Nightlord icon of the game's map: status, recognized Nightlord and map, then the two Night bosses."""
        text, color = self.recognition_status()
        lines = [(text, color)]
        names = []
        if self.criteria.get("nightlord"):
            names.append(nightlord_label(self.criteria["nightlord"]))
        if self.criteria.get("map"):
            names.append(self.criteria["map"].replace("_", " ").title())
        if names:
            lines.append((" · ".join(names), "#ffffff"))
        lines += [(line, "#ffffff") for line in self.night_lines()]
        return lines

    def matchup_rows(self, lord: str = "") -> list[tuple[str, str, list[str]]]:
        """[(title, color, icon files)] of what the recognized Nightlord is weak to, resists and ignores."""
        entry = self.matchups.get(lord or self.criteria.get("nightlord") or "", {})
        folder = path.join(path.dirname(self.maps_path), "icons", "damage")
        kinds = (("weak", "Weak", "#5be37d"), ("resist", "Resist", "#ffb74d"), ("immune", "Immune", "#ff6e6e"))
        return [(title, color, [path.join(folder, f"{name}.png") for name in entry[kind]]) for kind, title, color in kinds if entry.get(kind)]

    def report_problem(self) -> str:
        """The player says something on screen is wrong: logs the state, saves the picture the recognition saw, and zips a report."""
        status = self.recognition_status()[0]
        diag.log("user", f"MARKED WRONG · {status} · criteria={self.settings['criteria']} · timer={self.timer.status_text()} · overlay={self.settings['overlay_enabled']}")
        return self.make_report("marked wrong")

    def make_report(self, reason: str) -> str:
        """Saves the picture the recognition saw and zips it with the logs and settings. Returns the zip's path."""
        self.save_snapshot(reason.replace(" ", "-"))
        self.save()
        return diag.report([self.settings_path, path.join(self.data_path, "dot_positions.csv")], note=reason)

    def retry_detect(self) -> None:
        """Starts the recognition again from scratch (also bound to a hotkey): forgets the pattern found so far."""
        self.run_over = False
        diag.log("user", f"recognize again (was: {self.recognition_status()[0]}, {self.settings['criteria']})")
        self.unpin()
        self.reset_criteria()
        self.locked = None
        self._auto_key = ()
        self.auto_info = ""
        self._retry = True
        self._buildings_first = True
        self.tracker.forget()
        self._auto_blocked = False
        self.auto_state = "looking"
        self.auto_details = ["Trying again…"]
        for listener in self.listeners:
            listener()

    def _apply(self) -> None:
        """Puts the state on the overlay window (always called on the Tk thread)."""
        pois = self.display_pois()
        if (not self.settings["overlay_enabled"] or not pois) and self.overlay is None and not self.settings.get("debug_view"):
            return
        overlay = self.ensure_overlay()
        overlay.set_in_captures(bool(self.settings.get("show_in_captures", False)))
        overlay.set_options(self.options())
        overlay.set_pois(self.remaining(pois))
        overlay.set_hidden(self.hidden_labels.get(self.current_seed_id(), set()))
        self.tick()

    def remaining(self, pois: list[dict]) -> list[dict]:
        """The points still to do: those the game shows as cleared are left out (when the player wants that)."""
        if not self.settings.get("hide_cleared", True):
            return pois
        return [p for p in pois if cleared_key(p) not in self.cleared.keys]

    def character_screen_seen(self) -> None:
        """A character name was read on the selection screen (detection thread): start fresh, once per visit."""
        now = perf_counter()
        if now - self._character_last > 5:
            self._character_hits = 0
        self._character_last = now
        self._character_hits += 1
        if self._character_hits == 2 and self.settings.get("lobby_reset", True) and not self.away:
            self._lobby_seen = True

    def debug_info(self, placement, fresh: bool) -> dict:
        width, height = self.screen_size
        x0, y0, x1, y1 = self.tracker.panel_rect(width, height)
        k = height / 1080
        ox = (width - 1920 * k) / 2
        px0, py0, px1, py1 = PORTRAIT_REGION
        rects = [("map panel (read for the map)", (x0, y0, x1, y1), "#4fd1c5"),
                 ("Nightlord portrait", (ox + px0 * k, py0 * k, ox + px1 * k, py1 * k), "#ffd166")]
        names = {"message": "timer: ring message", "banner": "timer: DAY banner"}
        rects += [(names[kind], box, "#ff6bd6") for box, kind in self.timer._regions()]
        if self.lobby.template is not None:
            rects.append(("Expeditions menu (reset)", self.lobby.bbox, "#7cff6b"))
        top, bottom, left, right = DETECTION_BOXES[CHARACTER_DETECTION]
        rects.append(("character name (reset)", (int(left * width), int(top * height), int(right * width), int(bottom * height)), "#6ba8ff"))
        frame = None
        if placement is not None and fresh:
            size = 1536 * placement.scale
            frame = (placement.x, placement.y, size, size)
        lines = [self.status(), *self.detection_text().split("\n")[:7]]
        lines.append(f"tracker: {placement.variant} scale {placement.scale:.2f} ({placement.inliers} matches)" if placement is not None and fresh else "tracker: map not found")
        return {"rects": rects, "frame": frame, "text": "\n".join(lines)}

    def tick(self) -> None:
        """Decides every 40 ms whether the overlay is visible and where the map is."""
        self._check_focus()
        if self._lobby_seen:
            self._lobby_seen = False
            self.lobby_reset()
        try:
            self.timer.tick()
        except Exception as error:  # the timer must never take the map overlay down with it
            if not self._timer_failed:
                self._timer_failed = True
                self.log(f"timer error: {error!r}")
        if self._cleared_changed:
            self._cleared_changed = False
            self._apply()
        if self.run_over:
            self._auto_pending = None  # a recognition that finished after the end of the run
        elif self._auto_pending is not None:
            self._apply_auto()
        if self.auto_state != self._shown_state:
            self._shown_state = self.auto_state
            for listener in self.listeners:
                listener()
        if self.run_over and self.final_lord:
            self._show_final()
            return
        if self.overlay is None:
            return
        s = self.settings
        expected = self.display_map()
        placement, seen = self._result
        fresh = placement is not None and perf_counter() - seen < LOST_AFTER[self.tracker.preset]
        use_placement = None
        if not s["map_enabled"] or not s["overlay_enabled"] or not self.overlay.pois:
            visible = False
        elif self.edit_mode:
            visible = True
        elif s["follow_game_map"]:
            if fresh and (not expected or placement.variant == expected):
                visible, use_placement = True, (placement.scale, placement.x, placement.y)
            else:
                visible = not s["auto_show"]
        else:
            visible = True
        self.overlay.set_placement(use_placement)
        self.overlay.set_night_lines(self.info_lines() if visible and s["show_labels"] else [])
        self.overlay.set_matchups(self.matchup_rows() if visible and s["show_labels"] else [])
        self.overlay.set_debug(self.debug_info(placement, fresh) if s.get("debug_view") else None)
        if s.get("debug_view"):
            visible = True
        if self.away:
            visible = False
        if visible != self.overlay.isVisible():
            self.overlay.show() if visible else self.overlay.hide()

    def _show_final(self) -> None:
        """After Day 2: only the Nightlord and what it is weak to, whenever the map is open."""
        s = self.settings
        placement, seen = self._result
        fresh = placement is not None and perf_counter() - seen < LOST_AFTER[self.tracker.preset]
        visible = s["map_enabled"] and s["show_labels"] and not self.away and (fresh or not s["follow_game_map"])
        if not visible:
            if self.overlay is not None and self.overlay.isVisible():
                self.overlay.hide()
            return
        overlay = self.ensure_overlay()
        overlay.set_in_captures(bool(s.get("show_in_captures", False)))
        if overlay.pois:
            overlay.set_pois([])
        overlay.set_night_lines([("Day 2 over", "#aaaaaa"), (nightlord_label(self.final_lord), "#ffffff")])
        overlay.set_matchups(self.matchup_rows(self.final_lord))
        overlay.set_debug(None)
        if not overlay.isVisible():
            overlay.show()

    # ---- tracking thread -----------------------------------------------------------------------------------------------------------
    def start(self, grab: Callable[[tuple[int, int, int, int]], np.ndarray]) -> None:
        """`grab(bbox)` returns a BGR picture of part of the screen."""
        self._grab = grab
        self._thread = Thread(target=self._track_loop, daemon=True)
        self._thread.start()
        self.timer.start_reading()
        Thread(target=self._lobby_loop, daemon=True).start()
        self._tick_loop()

    def _tick_loop(self) -> None:
        if self._stop.is_set():
            return
        try:
            self.tick()
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
        self.root.after(40, self._tick_loop)

    def _wanted(self) -> bool:
        s = self.settings
        if self.run_over:  # only to know whether the map is open, for the Nightlord's weaknesses
            return bool(s["map_enabled"] and self.final_lord and s["follow_game_map"])
        return s["map_enabled"] and not self.edit_mode and (s["follow_game_map"] and s["overlay_enabled"] or self.detect_requested or s["auto_identify"])

    def _track_loop(self) -> None:
        while not self._stop.is_set():
            if not self._wanted() or self.away:
                self._stop.wait(0.3)
                continue
            started = perf_counter()
            try:
                width, height = self.screen_size
                x0, y0, x1, y1 = self.tracker.panel_rect(width, height)
                bgr = self._grab((x0, y0, x1, y1))
                placement = self.tracker.track(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (x0, y0), self.settings["map_override"] or None)
                with self._lock:
                    if placement is not None:
                        self._result = (placement, perf_counter())
                    elif perf_counter() - self._result[1] > LOST_AFTER[self.tracker.preset]:
                        self._result = (None, 0.0)
                if not self.run_over:
                    self._auto_step(placement, bgr, (x0, y0))
                if not self.run_over and placement is not None and self.settings.get("hide_cleared", True) and perf_counter() - self._cleared_at >= 0.4:
                    self._cleared_at = perf_counter()
                    if self.cleared.update(bgr, (x0, y0), placement, self.display_pois()):
                        diag.log("map", f"cleared places: {len(self.cleared.keys)}")
                        self._cleared_changed = True
                    self._save_positions()
                found = placement is not None
            except Exception as e:  # never let tracking kill the program
                self.last_error = f"Tracking problem: {type(e).__name__}"
                found = False
                sleep(1)
            hz = PERFORMANCE_PRESETS[self.tracker.preset]["tracking_hz"]
            period = 1 / hz if found else LOOK_EVERY[self.tracker.preset]
            self._stop.wait(max(0.01, period - (perf_counter() - started)))

    # ---- automatic recognition -----------------------------------------------------------------------------------------------------
    def _save_positions(self) -> None:
        """Adds the dots found away from their icon to dot_positions.csv (sent along with a problem report)."""
        if not self.cleared.positions:
            return
        lines, self.cleared.positions = self.cleared.positions, []
        file_path = path.join(self.data_path, "dot_positions.csv")
        header = "" if path.exists(file_path) else "map,label,x,y,icon_x,icon_y,pixels_off,likeness\n"
        with open(file_path, "a", encoding="utf-8") as file:
            file.write(header + "".join(line + "\n" for line in lines))
        for line in lines:
            diag.log("map", f"dot off its icon: {line}")

    def log(self, text: str) -> None:
        """Keeps a small log of what the recognition saw, for troubleshooting (map_detect.log in the program's data folder)."""
        try:
            diag.log("map", text)
            log_path = path.join(self.data_path, "map_detect.log")
            if path.exists(log_path) and path.getsize(log_path) > 200_000:
                with open(log_path, "r", encoding="utf-8") as old:
                    kept = old.readlines()[-300:]
                with open(log_path, "w", encoding="utf-8") as new:
                    new.writelines(kept)
            with open(log_path, "a", encoding="utf-8") as file:
                file.write(f"{strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
        except OSError:
            pass

    def save_snapshot(self, reason: str = "manual") -> str:
        """Saves the picture the recognition worked on (and what it found) so that a failure can be examined. Returns the folder."""
        folder = path.join(self.data_path, "map_debug")
        try:
            makedirs(folder, exist_ok=True)
            names = sorted(listdir(folder))
            for old in names[:-12]:  # keep the folder small
                remove(path.join(folder, old))
            frame = self._last_frame
            if frame is not None:
                stamp = strftime("%Y%m%d-%H%M%S")
                cv2.imwrite(path.join(folder, f"{stamp}-{reason}-map.png"), frame[0])
                with open(path.join(folder, f"{stamp}-{reason}.txt"), "w", encoding="utf-8") as file:
                    file.write(f"origin={frame[1]} placement={frame[2]}\nscreen={self.screen_size}\n" + "\n".join(self.auto_details) + "\n")
        except OSError:
            pass
        return folder

    def _still_locked(self, placement: MapPlacement) -> bool:
        """The map was opened again: the pattern found earlier can only still count when it is the same map and the same Nightlord."""
        locked_map, locked_lord, seed_id = self.locked
        if placement.variant != locked_map or self.settings["criteria"].get("seed_id") != seed_id:
            return False
        if self.matcher is not None and not self.settings["nightlord_override"]:
            width, height = self.screen_size
            left, top, right, bottom = scaled_region(PORTRAIT_REGION, width, height)
            found = self.matcher.detect(cv2.cvtColor(self._grab((left, top, right, bottom)), cv2.COLOR_BGR2GRAY), height)
            if found and found[0] != locked_lord:  # a different expedition
                return False
        return True

    def verify_lock(self, placement: MapPlacement, bgr: np.ndarray, origin: tuple[int, int]) -> bool | None:
        """
        A new expedition can have the same map and Nightlord, so the buildings on screen are compared with the locked pattern.
        True: they still fit it. False: another pattern clearly fits better. None: cannot tell from this picture.
        """
        locked_map, locked_lord, seed_id = self.locked
        candidates = [s for s in self.seeds if s["map"] == locked_map and s.get("nightlord") == locked_lord]
        ranked = self.scorer.rank(bgr, origin, placement, candidates)  # every building: a few of them do not tell 20 patterns apart
        if not ranked:
            return None
        locked = next((score for score, sid in ranked if sid == seed_id), None)
        if locked is None or ranked[0][0] < ICON_MIN_SCORE:
            return None
        if ranked[0][0] - locked >= LOCK_BROKEN_MARGIN:
            self.log(f"new expedition: #{ranked[0][1]} {ranked[0][0]:.2f} fits better than the locked #{seed_id} {locked:.2f}")
            return False
        return True if ranked[0][0] - locked < ICON_MARGIN else None

    def _unlock(self) -> None:
        self.locked = None
        self._auto_key = ()  # what is recognized next replaces the old pattern, spawn point and clicks

    def _check_lock(self, placement: MapPlacement, bgr: np.ndarray, origin: tuple[int, int], opened: bool, closed_for: float) -> None:
        if self.locked is None:
            return
        if self.settings["criteria"].get("seed_id") != self.locked[2]:
            self.locked = None  # the player changed the pattern by hand
            return
        if opened:
            if not self._still_locked(placement):
                self._unlock()
                self.auto_state = "looking"
                return
            self._verify_left = 3 if closed_for > REVERIFY_AFTER else 0
            self._verify_at = 0.0
        if self._verify_left and perf_counter() - self._verify_at >= 0.5:
            self._verify_at = perf_counter()
            fits = self.verify_lock(placement, bgr, origin)
            self._verify_left = 0 if fits is not None else self._verify_left - 1
            if fits is False:
                self._unlock()
                self._auto_session_tries, self._auto_best_fields = 0, 0
                self.auto_state = "looking"

    def _auto_step(self, placement: MapPlacement | None, bgr: np.ndarray, origin: tuple[int, int]) -> None:
        """Runs on the tracking thread. Once the game map is seen, tries to recognize the pattern (a few times, in case it is not clear)."""
        if placement is None:
            if self._was_found:
                self._auto_blocked = False
                if self.auto_state == "looking":
                    self.auto_state = "unclear"
            self._was_found = False
            if self.auto_state in ("found", "unclear", "looking") and not self._retry:
                self.auto_state = "idle" if self.auto_state != "unclear" else self.auto_state
            return
        self.in_lobby = False
        self._last_frame = (bgr, origin, placement)
        now = perf_counter()
        closed_for, self._seen_at = now - self._seen_at, now
        # A frame or two without a match (zooming) is not the map being opened again.
        opened = self._retry or (not self._was_found and (self.locked is None or closed_for > 1.0))
        self._was_found = True
        if opened:
            self._retry = False
            self._auto_session_tries, self._auto_best_fields = 0, 0
            if self.settings["auto_identify"] and self.locked is None:
                self.auto_state = "looking"
        if self.settings["auto_identify"]:
            self._check_lock(placement, bgr, origin, opened, closed_for)
        if self.locked is not None:
            self._auto_session_tries = AUTO_ATTEMPTS
            self.auto_state = "found"
            return
        if not self.settings["auto_identify"] or self._auto_session_tries >= AUTO_ATTEMPTS or self._auto_pending is not None:
            return
        if self._auto_session_tries and perf_counter() - getattr(self, "_auto_last", 0) < 1.0:
            return
        self._auto_last = perf_counter()
        self._auto_session_tries += 1
        result = self._identify(placement, bgr, origin)
        score = sum(1 for k in ("map", "nightlord", "spawn", "seed_id") if result.get(k))
        if score > self._auto_best_fields:
            self._auto_best_fields = score
            self._auto_pending = result
        done = bool(result.get("seed_id")) or self._auto_session_tries >= AUTO_ATTEMPTS
        if result.get("seed_id"):
            self._auto_session_tries = AUTO_ATTEMPTS
        if done:
            self.auto_state = "found" if self._auto_best_fields >= 3 or result.get("seed_id") else "unclear"
            if self.auto_state == "unclear":
                self.save_snapshot("unclear")

    def _identify(self, placement: MapPlacement, bgr: np.ndarray, origin: tuple[int, int]) -> dict:
        width, height = self.screen_size
        details: list[str] = []
        result: dict = {"map": placement.variant}
        forced_nightlord = self.settings["nightlord_override"]
        found = None
        if forced_nightlord:
            result["nightlord"] = forced_nightlord
            details.append(f"Nightlord: {nightlord_label(forced_nightlord)} (chosen)")
        else:
            if self.matcher is None:
                names = sorted({s.get("nightlord", "") for s in self.seeds if s.get("nightlord")})
                self.matcher = NightlordMatcher(path.join(path.dirname(self.maps_path), "icons", "nightlords"), names)
            left, top, right, bottom = scaled_region(PORTRAIT_REGION, width, height)
            portrait = cv2.cvtColor(self._grab((left, top, right, bottom)), cv2.COLOR_BGR2GRAY)
            found = self.matcher.detect(portrait, height)
            if found:
                result["nightlord"] = found[0]
                details.append(f"Nightlord: {nightlord_label(found[0])} ({found[1]} matches)")
            else:
                details.append("Nightlord: not recognized (choose it in the menu)")
        details.append(f"Map: {placement.variant.replace('_', ' ').title()} ({placement.inliers} matches)")
        nightlord = result.get("nightlord")
        candidates = [s for s in self.seeds if s["map"] == placement.variant and (not nightlord or s.get("nightlord") == nightlord)]
        if self._buildings_first and nightlord and len(candidates) > 1:
            ranked = self.scorer.rank(bgr, origin, placement, candidates)
            winner_id = pick_seed(ranked)
            if winner_id:
                seed = next(s for s in candidates if s["id"] == winner_id)
                result["seed_id"] = winner_id
                if any(p.get("category") == "spawn" for p in seed.get("pois", [])):
                    result["spawn"] = seed_value(seed, "spawn")
                details.append(f"Buildings: #{winner_id} ({ranked[0][0]:.2f})")
                self.auto_details = details
                self.log(" | ".join(details))
                return result
        spawns: dict[tuple[float, float], str] = {}
        for seed in candidates:
            for poi in seed.get("pois", []):
                if poi.get("category") == "spawn":
                    spawns[(poi["x"], poi["y"])] = seed_value(seed, "spawn")
        if nightlord and len(set(spawns.values())) > 1:
            points = list(spawns)
            centers = [(placement.to_screen(x, y)[0] - origin[0], placement.to_screen(x, y)[1] - origin[1]) for x, y in points]
            scores = spawn_evidence(bgr, centers, height / 1080)
            winner = pick_spawn(scores)
            best = max(scores) if scores else 0
            if winner is not None:
                result["spawn"] = spawns[points[winner]]
                candidates = [s for s in candidates if seed_value(s, "spawn") == result["spawn"]]
                details.append(f"Spawn: {result['spawn']} (score {best:.0f})")
            else:
                details.append(f"Spawn: not clear (best score {best:.0f}); click your spawn point in Find pattern")
        elif nightlord and len(set(spawns.values())) == 1:
            result["spawn"] = next(iter(spawns.values()))
        if len(candidates) > 1 or result.get("spawn"):
            winner_id, ranked = None, []
            if self.settings["recognition_mode"] == "fast" and len(candidates) > 1 and (result.get("spawn") or len(candidates) <= 8):
                slots = self.scorer.pick_slots(candidates, 3 if len(candidates) <= 8 else 6)
                if slots:
                    ranked = self.scorer.rank(bgr, origin, placement, candidates, slots, min_icons=max(1, len(slots) - 1))
                    winner_id = pick_seed(ranked, ICON_FAST_MARGIN)
                    details.append(f"Fast check of {len(slots)} buildings")
            if not winner_id:  # reliable mode, or the fast check was not clear
                ranked = self.scorer.rank(bgr, origin, placement, candidates)
                winner_id = pick_seed(ranked)
            if ranked:
                top2 = ", ".join(f"#{sid} {score:.2f}" for score, sid in ranked[:3])
                details.append(f"Icons: {top2}" + (f" -> #{winner_id}" if winner_id else " (not clear)"))
            if winner_id:
                result["seed_id"] = winner_id
        self.auto_details = details
        self.log(" | ".join(details))
        return result

    def _apply_auto(self) -> None:
        """Runs on the Tk thread: puts what was recognized into the filters."""
        result, self._auto_pending = self._auto_pending, None
        if not result:
            return
        key = (result.get("map"), result.get("nightlord"), result.get("spawn"))
        old = self._auto_key
        changed = not old or any(o and n and o != n for o, n in zip(old, key))  # a different map, Nightlord or spawn: a new run
        if changed:
            self.settings["criteria"], self.settings["constraints"] = {}, []
            for field, option in (("map", "map_override"), ("nightlord", "nightlord_override")):
                if self.settings[option]:
                    self.settings["criteria"][field] = self.settings[option]
            self.unpin()
        for field in ("map", "nightlord", "spawn"):
            if result.get(field):
                self.settings["criteria"][field] = result[field]
        if result.get("seed_id"):
            self.settings["criteria"]["seed_id"] = result["seed_id"]
            self.locked = (result.get("map"), result.get("nightlord"), result["seed_id"])
        self._auto_key = tuple(n or o for o, n in zip(old or key, key)) if not changed else key
        self.index = 0
        parts = [result["map"].replace("_", " ").title()] if result.get("map") else []
        if result.get("nightlord"):
            parts.append(nightlord_label(result["nightlord"]))
        if result.get("spawn"):
            parts.append(result["spawn"])
        if result.get("seed_id"):
            parts.append(f"pattern #{seed_number(next((s for s in self.seeds if s['id'] == result['seed_id']), {'id': result['seed_id']}))}")
        self.auto_info = "Recognized: " + " · ".join(parts) if parts else ""
        if self.settings["auto_overlay"] and self.can_show() and not self.settings["overlay_enabled"] and not self._auto_blocked:
            self.settings["overlay_enabled"] = True
        self.changed()

    # ---- hotkeys -------------------------------------------------------------------------------------------------------------------
    def actions(self) -> dict[str, Callable[[], None]]:
        return {name: self._logged(name, call) for name, call in self._raw_actions().items()}

    @staticmethod
    def _logged(name: str, call: Callable[[], None]) -> Callable[[], None]:
        """Every hotkey or controller action is noted in the log, and an error in one never reaches the input thread."""

        def run() -> None:
            diag.log("input", f"action {name}")
            try:
                call()
            except Exception:
                diag.error("input", f"action {name} failed")

        return run

    def _raw_actions(self) -> dict[str, Callable[[], None]]:
        return {
            "toggle_overlay": self.toggle_overlay,
            "next_pattern": lambda: self.step_pattern(1),
            "previous_pattern": lambda: self.step_pattern(-1),
            "toggle_labels": lambda: self.toggle_option("show_labels"),
            "cycle_label_level": self.cycle_label_level,
            "toggle_edit": lambda: self.set_edit(not self.edit_mode),
            "retry_detect": self.retry_detect,
            "toggle_recognition": self.toggle_recognition,
            "toggle_click_mode": lambda: self.set_click_mode(not self.click_mode),
            "hide_label_at_cursor": self.hide_label_at_cursor,
            "report_problem": self.report_problem,
            "toggle_map_detection": lambda: self.set_option("map_enabled", not self.settings["map_enabled"]),
            **self.host_actions,
            **self.timer.actions(),
        }

    def start_inputs(self) -> None:
        from lib.controller import ControllerManager
        if self.controller is None:
            self.controller = ControllerManager(self.root)
            self.controller.start()
        self.rebind()

    def rebind(self) -> None:
        from lib.hotkeys import HotkeyManager

        actions = self.actions()
        if self.hotkeys is not None:
            self.hotkeys.stop()
        keys = {name: text for name, text in self.settings["hotkeys"].items() if text}
        self.hotkeys = HotkeyManager(self.root, keys, actions)
        if not self.hotkeys.start():
            self.last_error = f"Keyboard hotkeys are not available: {self.hotkeys.error}"
        if self.controller is not None:
            self.controller.set_bindings(self.settings["pad_hotkeys"], actions)

    def unbound_actions(self) -> int:
        """How many actions have neither a keyboard hotkey nor a controller binding."""
        return sum(1 for name in ACTIONS if not self.settings["hotkeys"].get(name) and not self.settings["pad_hotkeys"].get(name))

    def set_binding(self, action: str, text: str, pad: bool) -> None:
        table = self.settings["pad_hotkeys" if pad else "hotkeys"]
        if text:
            for other, used in table.items():
                if used == text:
                    table[other] = ""  # the key moves to the new action (two actions on one key would make one of them silently dead)
        table[action] = text
        self.rebind()
        self.save()
        for listener in self.listeners:
            listener()

    # ---- end -----------------------------------------------------------------------------------------------------------------------
    def save(self) -> None:
        save_settings(self.settings_path, self.settings)

    def stop(self) -> None:
        self._stop.set()
        self.timer.stop_reading()
        if self.timer.overlay is not None:
            self.timer.overlay.close()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
        try:
            self.save()
            if self.hotkeys is not None:
                self.hotkeys.stop()
            if self.controller is not None:
                self.controller.stop()
            if self.overlay is not None:
                self.overlay.close()
        except Exception:
            pass
