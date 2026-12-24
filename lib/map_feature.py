"""
The map feature: patterns, settings, overlay window, tracking of the game's map, keyboard and controller hotkeys.
The control panel and the pattern window only call this class, so all the rules live here (and can be tested without a window).
"""

from os import listdir, makedirs, path, remove
from time import strftime
from threading import Lock, Thread, Event
from time import perf_counter, sleep
from typing import Callable

import cv2
import numpy as np

from lib.auto_detect import ICON_FAST_MARGIN, PORTRAIT_REGION, IconScorer, NightlordMatcher, pick_seed, pick_spawn, scaled_region, spawn_evidence
from lib.poi_icons import PoiIcons
from lib.labels import CATEGORY_COLORS, CATEGORY_NAMES, LEVELS, load_overrides, nightlord_label, hidden_label
from lib.map_tracker import PERFORMANCE_PRESETS, MapPlacement, MapTracker
from lib.map_view import (
    DEFAULT_HOTKEYS,
    DEFAULT_PAD_HOTKEYS,
    NOTHING,
    apply_constraints,
    filter_seeds,
    load_map_data,
    load_settings,
    save_settings,
    seed_value,
)

AUTO_ATTEMPTS = 4  # tries to recognize the pattern each time the game map is opened
MAX_PATTERNS_FOR_OVERLAY = 3  # the overlay is offered when the plotted facts leave this many patterns or fewer
LOST_AFTER_SECONDS = 2.5  # the game map counts as closed when it was not seen for this long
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
    "timer_plus": "Timer: +1 second",
    "timer_minus": "Timer: -1 second",
    "timer_reset": "Timer: reset",
    "toggle_timer": "Timer: show / hide",
}


class MapFeature:
    def __init__(self, root, maps_path: str, settings_path: str, screen_size: tuple[int, int], data_path: str):
        self.root = root
        self.maps_path = maps_path
        self.settings_path = settings_path
        self.screen_size = screen_size
        self.settings = load_settings(settings_path)
        self.settings.update(auto_show=True, follow_game_map=True, auto_overlay=True)  # no longer options: the overlay always follows the game map and turns on by itself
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
        from lib.timer_feature import TimerFeature

        self.timer = TimerFeature(self)
        self.auto_state = "idle"  # idle (map not open), looking, found, unclear
        self.auto_details: list[str] = []  # what each recognition step found, for the panel and the log
        self._auto_blocked = False  # the player turned the overlay off: recognition does not turn it on again until the map is reopened
        self._retry = False
        self._last_frame: tuple | None = None  # (bgr, origin, placement) kept for the debug snapshot
        self.auto_info = ""  # what was recognized, shown in the panel
        self._auto_pending: dict | None = None
        self._auto_key: tuple = ()
        self._auto_session_tries = 0
        self._auto_best_fields = 0
        self._was_found = False
        self._shown_state = ""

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
        return f"#{seed['id']}  {nightlord_label(seed.get('nightlord', ''))}  ({seed['map'].replace('_', ' ')})"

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
        self.unpin()
        self.reset_criteria()
        self.settings["overlay_enabled"] = False
        self._auto_blocked = False
        self.auto_state = "idle"
        self.auto_info = ""
        self.changed()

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
        return placement.variant if placement and perf_counter() - seen < LOST_AFTER_SECONDS else ""

    def status(self) -> str:
        """One or two lines for the panel: what the program is doing and what it knows."""
        lines = []
        if self.last_error:
            lines.append(self.last_error)
        lines.append(self.detection_text())
        found = self.candidates()
        if not self.settings["overlay_enabled"]:
            lines.append(f"{len(found)} possible pattern{'s' if len(found) != 1 else ''}")
        elif self.edit_mode:
            lines.append("Editing alignment: drag the dots onto the game's icons")
        else:
            expected = self.display_map()
            variant = self.detected_variant()
            if expected and self.settings["follow_game_map"] and variant and variant != expected:
                lines.append(f"The game shows the {variant.replace('_', ' ')} map, but the pattern is on {expected.replace('_', ' ')}")
            elif self.settings["follow_game_map"] and not variant:
                lines.append("Waiting for the in-game map to be opened" if self.settings["auto_show"] else "Map not seen: using the saved alignment")
            else:
                lines.append("Overlay on" + ("" if len(found) <= MAX_PATTERNS_FOR_OVERLAY else f" (only what all {len(found)} patterns share)"))
        return "\n".join(lines)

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

    def retry_detect(self) -> None:
        """Starts the recognition again (also bound to a hotkey)."""
        self._retry = True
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
        overlay.set_options(self.options())
        overlay.set_pois(pois)
        overlay.set_hidden(self.hidden_labels.get(self.current_seed_id(), set()))
        self.tick()

    def debug_info(self, placement, fresh: bool) -> dict:
        width, height = self.screen_size
        x0, y0, x1, y1 = self.tracker.panel_rect(width, height)
        k = height / 1080
        ox = (width - 1920 * k) / 2
        px0, py0, px1, py1 = PORTRAIT_REGION
        rects = [("map panel (read for the map)", (x0, y0, x1, y1), "#4fd1c5"),
                 ("Nightlord portrait", (ox + px0 * k, py0 * k, ox + px1 * k, py1 * k), "#ffd166")]
        frame = None
        if placement is not None and fresh:
            size = 1536 * placement.scale
            frame = (placement.x, placement.y, size, size)
        lines = [self.status()] + list(self.auto_details[:6])
        lines.append(f"tracker: {placement.variant} scale {placement.scale:.2f} ({placement.inliers} matches)" if placement is not None and fresh else "tracker: map not found")
        return {"rects": rects, "frame": frame, "text": "\n".join(lines)}

    def tick(self) -> None:
        """Decides every 40 ms whether the overlay is visible and where the map is."""
        self.timer.tick()
        if self._auto_pending is not None:
            self._apply_auto()
        for listener in self.listeners:
            if self.auto_state != self._shown_state:
                self._shown_state = self.auto_state
                listener()
        if self.overlay is None:
            return
        s = self.settings
        expected = self.display_map()
        placement, seen = self._result
        fresh = placement is not None and perf_counter() - seen < LOST_AFTER_SECONDS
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
        self.overlay.set_night_lines(self.night_lines() if visible and s["show_labels"] else [])
        self.overlay.set_debug(self.debug_info(placement, fresh) if s.get("debug_view") else None)
        if s.get("debug_view"):
            visible = True
        if visible != self.overlay.isVisible():
            self.overlay.show() if visible else self.overlay.hide()

    # ---- tracking thread -----------------------------------------------------------------------------------------------------------
    def start(self, grab: Callable[[tuple[int, int, int, int]], np.ndarray]) -> None:
        """`grab(bbox)` returns a BGR picture of part of the screen."""
        self._grab = grab
        self._thread = Thread(target=self._track_loop, daemon=True)
        self._thread.start()
        self.timer.start_reading()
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
        return s["map_enabled"] and not self.edit_mode and (s["follow_game_map"] and s["overlay_enabled"] or self.detect_requested or s["auto_identify"])

    def _track_loop(self) -> None:
        notice_time = 0.0
        while not self._stop.is_set():
            if not self._wanted():
                self._stop.wait(0.3)
                continue
            started = perf_counter()
            try:
                width, height = self.screen_size
                x0, y0, x1, y1 = self.tracker.panel_rect(width, height)
                bgr = self._grab((x0, y0, x1, y1))
                placement = self.tracker.track(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (x0, y0), self.settings["map_override"] or None)
                self._auto_step(placement, bgr, (x0, y0))
                with self._lock:
                    if placement is not None:
                        self._result = (placement, perf_counter())
                    elif perf_counter() - self._result[1] > LOST_AFTER_SECONDS:
                        self._result = (None, 0.0)
                found = placement is not None
            except Exception as e:  # never let tracking kill the program
                self.last_error = f"Tracking problem: {type(e).__name__}"
                found = False
                sleep(1)
            hz = PERFORMANCE_PRESETS[self.tracker.preset]["tracking_hz"]
            period = 1 / hz if found else 0.5  # looking for a map that is not open is rare work
            self._stop.wait(max(0.01, period - (perf_counter() - started)))

    # ---- automatic recognition -----------------------------------------------------------------------------------------------------
    def log(self, text: str) -> None:
        """Keeps a small log of what the recognition saw, for troubleshooting (map_detect.log in the program's data folder)."""
        try:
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
        self._last_frame = (bgr, origin, placement)
        if not self._was_found or self._retry:  # the map was just opened, or the player asked again
            self._was_found, self._retry = True, False
            self._auto_session_tries, self._auto_best_fields = 0, 0
            if self.settings["auto_identify"]:
                self.auto_state = "looking"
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
        details.append(f"Map: {placement.variant.replace('_', ' ').title()} ({placement.inliers} matches)")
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
        nightlord = result.get("nightlord")
        candidates = [s for s in self.seeds if s["map"] == placement.variant and (not nightlord or s.get("nightlord") == nightlord)]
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
            if self.settings["recognition_mode"] == "fast" and len(candidates) > 1:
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
        changed = any(o and o != n for o, n in zip(old, key)) if old else True
        if changed:
            self.settings["criteria"], self.settings["constraints"] = {}, []
            for field, option in (("map", "map_override"), ("nightlord", "nightlord_override")):
                if self.settings[option]:
                    self.settings["criteria"][field] = self.settings[option]
        for field in ("map", "nightlord", "spawn"):
            if result.get(field):
                self.settings["criteria"][field] = result[field]
        self.settings["criteria"].pop("seed_id", None)
        if result.get("seed_id"):
            self.settings["criteria"]["seed_id"] = result["seed_id"]
        self._auto_key = key
        self.index = 0
        parts = [result["map"].replace("_", " ").title()] if result.get("map") else []
        if result.get("nightlord"):
            parts.append(nightlord_label(result["nightlord"]))
        if result.get("spawn"):
            parts.append(result["spawn"])
        if result.get("seed_id"):
            parts.append(f"pattern #{result['seed_id']}")
        self.auto_info = "Recognized: " + " · ".join(parts) if parts else ""
        if self.settings["auto_overlay"] and self.can_show() and not self.settings["overlay_enabled"] and not self._auto_blocked:
            self.settings["overlay_enabled"] = True
        self.changed()

    # ---- hotkeys -------------------------------------------------------------------------------------------------------------------
    def actions(self) -> dict[str, Callable[[], None]]:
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
            **self.timer.actions(),
        }

    def start_inputs(self) -> None:
        from lib.controller import ControllerManager
        from lib.hotkeys import HotkeyManager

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

    def set_binding(self, action: str, text: str, pad: bool) -> None:
        self.settings["pad_hotkeys" if pad else "hotkeys"][action] = text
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
