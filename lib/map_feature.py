"""
The map feature: patterns, settings, overlay window, tracking of the game's map, keyboard and controller hotkeys.
The control panel and the pattern window only call this class, so all the rules live here (and can be tested without a window).
"""

from os import path
from threading import Lock, Thread, Event
from time import perf_counter, sleep
from typing import Callable

import cv2
import numpy as np

from lib.auto_detect import PORTRAIT_REGION, NightlordMatcher, pick_spawn, scaled_region, spawn_evidence
from lib.labels import CATEGORY_COLORS, CATEGORY_NAMES, LEVELS, load_overrides, nightlord_label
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
LOST_AFTER_SECONDS = 1.2  # the game map counts as closed when it was not seen for this long
ACTIONS = {
    "toggle_overlay": "Show / hide overlay",
    "next_pattern": "Next pattern",
    "previous_pattern": "Previous pattern",
    "toggle_labels": "Labels on / off",
    "cycle_label_level": "Label length",
    "toggle_edit": "Edit alignment",
}


class MapFeature:
    def __init__(self, root, maps_path: str, settings_path: str, screen_size: tuple[int, int], data_path: str):
        self.root = root
        self.maps_path = maps_path
        self.settings_path = settings_path
        self.screen_size = screen_size
        self.settings = load_settings(settings_path)
        self.maps, self.seeds = load_map_data(maps_path)
        self.overrides = load_overrides(path.join(data_path, "label_overrides.json"))
        self.index = 0
        self.overlay = None  # created on first use (needs the Qt application)
        self.tracker = MapTracker(maps_path, self.settings["preset"])
        self.edit_mode = False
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
        self.auto_info = ""  # what was recognized, shown in the panel
        self._auto_pending: dict | None = None
        self._auto_key: tuple = ()
        self._auto_session_tries = 0
        self._auto_best_fields = 0
        self._was_found = False

    # ---- patterns ------------------------------------------------------------------------------------------------------------------
    @property
    def criteria(self) -> dict[str, str]:
        return {k: v for k, v in self.settings["criteria"].items() if isinstance(v, str)}

    @property
    def constraints(self) -> list[dict]:
        return self.settings["constraints"]

    def candidates(self) -> list[dict]:
        found = apply_constraints(filter_seeds(self.seeds, self.criteria), self.constraints)
        return found

    def current_seed(self) -> dict | None:
        found = self.candidates()
        if not found or len(found) > MAX_PATTERNS_FOR_OVERLAY:
            return None
        return found[self.index % len(found)]

    def can_show(self) -> bool:
        return 0 < len(self.candidates()) <= MAX_PATTERNS_FOR_OVERLAY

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
        self.settings["criteria"][field] = value
        self.index = 0
        self.changed()

    def reset_criteria(self) -> None:
        self.settings["criteria"] = {}
        self.settings["constraints"] = []
        self.index = 0
        self.changed()

    def add_constraint(self, x: float, y: float, label: str) -> None:
        self.settings["constraints"] = [c for c in self.constraints if (c["x"] - x) ** 2 + (c["y"] - y) ** 2 > 12 ** 2] + [{"x": round(x, 1), "y": round(y, 1), "label": label}]
        self.index = 0
        self.changed()

    def remove_constraint(self, position: int) -> None:
        if 0 <= position < len(self.constraints):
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
        if key == "preset":
            self.tracker.set_preset(value)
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
        if not self.settings["overlay_enabled"] and not self.can_show():
            self.last_error = "Narrow the patterns down to 3 or fewer first."
            for listener in self.listeners:
                listener()
            return
        self.last_error = ""
        self.set_option("overlay_enabled", not self.settings["overlay_enabled"])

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
        if self.last_error:
            return self.last_error
        seed = self.current_seed()
        if not self.settings["overlay_enabled"]:
            return (self.auto_info + "\n" if self.auto_info else "") + f"{len(self.candidates())} possible patterns"
        if self.edit_mode:
            return "Editing alignment: drag the dots onto the game's icons"
        if seed and self.settings["follow_game_map"]:
            variant = self.detected_variant()
            if variant and variant != seed["map"]:
                return f"The game shows the {variant.replace('_', ' ')} map, but this pattern is on {seed['map'].replace('_', ' ')}"
            if not variant:
                return "Waiting for the in-game map to be opened" if self.settings["auto_show"] else "Map not seen: using the saved alignment"
        return "Overlay on"

    def _apply(self) -> None:
        """Puts the state on the overlay window (always called on the Tk thread)."""
        enabled = self.settings["overlay_enabled"]
        seed = self.current_seed()
        if (not enabled or seed is None) and self.overlay is None:
            return
        overlay = self.ensure_overlay()
        overlay.set_options(self.options())
        overlay.set_pois(seed["pois"] if seed else [])
        self.tick()

    def tick(self) -> None:
        """Decides every 40 ms whether the overlay is visible and where the map is."""
        if self._auto_pending is not None:
            self._apply_auto()
        if self.overlay is None:
            return
        seed = self.current_seed()
        s = self.settings
        placement, seen = self._result
        fresh = placement is not None and perf_counter() - seen < LOST_AFTER_SECONDS
        use_placement = None
        if not s["overlay_enabled"] or seed is None:
            visible = False
        elif self.edit_mode:
            visible = True
        elif s["follow_game_map"]:
            if fresh and placement.variant == seed["map"]:
                visible, use_placement = True, (placement.scale, placement.x, placement.y)
            else:
                visible = not s["auto_show"]
        else:
            visible = True
        self.overlay.set_placement(use_placement)
        if visible != self.overlay.isVisible():
            self.overlay.show() if visible else self.overlay.hide()

    # ---- tracking thread -----------------------------------------------------------------------------------------------------------
    def start(self, grab: Callable[[tuple[int, int, int, int]], np.ndarray]) -> None:
        """`grab(bbox)` returns a BGR picture of part of the screen."""
        self._grab = grab
        self._thread = Thread(target=self._track_loop, daemon=True)
        self._thread.start()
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
        return not self.edit_mode and (s["follow_game_map"] and s["overlay_enabled"] or self.detect_requested or s["auto_identify"])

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
    def _auto_step(self, placement: MapPlacement | None, bgr: np.ndarray, origin: tuple[int, int]) -> None:
        """Runs on the tracking thread. Once the game map is seen, tries to recognize the pattern (a few times, in case it is not clear)."""
        found = placement is not None
        if not found:
            self._was_found = False
            return
        if not self._was_found:  # the map was just opened
            self._was_found, self._auto_session_tries, self._auto_best_fields = True, 0, 0
        if not self.settings["auto_identify"] or self._auto_session_tries >= AUTO_ATTEMPTS or self._auto_pending is not None:
            return
        if self._auto_session_tries and perf_counter() - getattr(self, "_auto_last", 0) < 1.0:
            return
        self._auto_last = perf_counter()
        self._auto_session_tries += 1
        result = self._identify(placement, bgr, origin)
        fields = sum(1 for k in ("map", "nightlord", "spawn") if result.get(k))
        if fields > self._auto_best_fields:
            self._auto_best_fields = fields
            self._auto_pending = result
        if fields == 3:
            self._auto_session_tries = AUTO_ATTEMPTS

    def _identify(self, placement: MapPlacement, bgr: np.ndarray, origin: tuple[int, int]) -> dict:
        width, height = self.screen_size
        result: dict = {"map": placement.variant}
        if self.matcher is None:
            names = sorted({s.get("nightlord", "") for s in self.seeds if s.get("nightlord")})
            self.matcher = NightlordMatcher(path.join(path.dirname(self.maps_path), "icons", "nightlords"), names)
        left, top, right, bottom = scaled_region(PORTRAIT_REGION, width, height)
        portrait = cv2.cvtColor(self._grab((left, top, right, bottom)), cv2.COLOR_BGR2GRAY)
        found = self.matcher.detect(portrait, height)
        if found:
            result["nightlord"] = found[0]
        candidates = [s for s in self.seeds if s["map"] == placement.variant and (not found or s.get("nightlord") == found[0])]
        spawns: dict[tuple[float, float], str] = {}
        for seed in candidates:
            for poi in seed.get("pois", []):
                if poi.get("category") == "spawn":
                    spawns[(poi["x"], poi["y"])] = seed_value(seed, "spawn")
        if found and len(set(spawns.values())) > 1:
            points = list(spawns)
            centers = [(placement.to_screen(x, y)[0] - origin[0], placement.to_screen(x, y)[1] - origin[1]) for x, y in points]
            winner = pick_spawn(spawn_evidence(bgr, centers, height / 1080))
            if winner is not None:
                result["spawn"] = spawns[points[winner]]
        elif found and len(set(spawns.values())) == 1:
            result["spawn"] = next(iter(spawns.values()))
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
        for field in ("map", "nightlord", "spawn"):
            if result.get(field):
                self.settings["criteria"][field] = result[field]
        self._auto_key = key
        self.index = 0
        parts = [result["map"].replace("_", " ").title()] if result.get("map") else []
        if result.get("nightlord"):
            parts.append(nightlord_label(result["nightlord"]))
        if result.get("spawn"):
            parts.append(result["spawn"])
        self.auto_info = "Recognized: " + " · ".join(parts) if parts else ""
        if self.settings["auto_overlay"] and self.can_show() and not self.settings["overlay_enabled"]:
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
