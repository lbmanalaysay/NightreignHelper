"""
Timer overlay: when the ring (the Night's Tide) closes on each day, warnings before it, and the window in which map events can start.

A day lasts 14 minutes (the game does not show a timer):
  4:30  "The Night's tide grows stronger."          the first ring starts to close
  7:30  the first ring is closed (it closes for 3 minutes)
  11:00 "Rains gather, portending the tide of Night." the second ring starts to close
  14:00 the final ring is closed and the Night boss arrives; the timer stops (the boss fight can take any time) and waits for the next day.
Map events start at a random time: 6-8 minutes into Day 1 and 2-8 minutes into Day 2 (so the window is only a reminder).

Starting the timer: automatically (the two messages above and the DAY banner are read from the screen), or by hotkey; the offset can be
corrected by hand (+/- 1 s) and is corrected again whenever one of the messages is read.
"""

from math import sin, pi
from os import makedirs, path
from re import search
from struct import pack
from time import monotonic
from threading import Thread, Event
from wave import open as wave_open

from lib import diag
from lib.ocr import read_text

DAY_LENGTH = 840
# (key, seconds into the day, name shown, short name)
MARKS = [
    ("tide1", 270, "Ring 1 starts closing", "Ring 1 starts"),
    ("closed1", 450, "Ring 1 fully closed", "Ring 1 closed"),
    ("tide2", 660, "Ring 2 starts closing", "Ring 2 starts"),
    ("closed2", 840, "Final ring closed: Night boss", "Final ring closed"),
]
MARK_TIME = {key: seconds for key, seconds, _n, _s in MARKS}
EVENT_WINDOW = {1: (360, 480), 2: (120, 480)}  # when a map event may start, in seconds into the day
LEVEL_COLORS = ["#ffd54a", "#ff9f43", "#ff5252"]  # warning 1, 2, 3
NORMAL_COLOR = "#ffffff"

DEFAULT_TIMER = {
    "show": True,
    "auto": True,  # read the messages and banners from the screen
    "x": None, "y": None,  # None = the bottom right corner of the screen
    "scale": 0.5, "opacity": 20,
    "show_event_window": True,
    "reset_map_after_day_2": True,  # the pattern and the overlay are cleared when the final ring of Day 2 is closed
    "targets": ["closed1", "closed2"],  # warn before these (also available: tide1, tide2)
    "levels": [  # warning 1, 2 and 3: seconds before, number of beeps (1, 2, 3), on or off
        {"on": True, "seconds": 60, "beeps": 1},
        {"on": True, "seconds": 30, "beeps": 2},
        {"on": True, "seconds": 10, "beeps": 3},
    ],
    "volume": 10,
    "sound": "",  # a .wav file chosen by the player; empty = the default beep
}


def timer_settings(settings: dict) -> dict:
    """The saved timer settings with every missing value filled in."""
    saved = settings.get("timer") if isinstance(settings.get("timer"), dict) else {}
    merged = {**DEFAULT_TIMER, **saved}
    levels = saved.get("levels")
    merged["levels"] = [{**DEFAULT_TIMER["levels"][i], **(levels[i] if isinstance(levels, list) and i < len(levels) and isinstance(levels[i], dict) else {})} for i in range(3)]
    settings["timer"] = merged
    return merged


def clock(seconds: float) -> str:
    seconds = max(0, int(seconds + 0.999))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


# ---- reading the screen ----------------------------------------------------------------------------------------------------------
def match_text(text: str) -> str | None:
    """Which message is in the text read from the screen: 'tide1', 'tide2', 'day1', 'day2' or None (spaces and case do not matter)."""
    flat = "".join(ch for ch in text.lower() if ch.isalpha() or ch.isdigit())
    if "tidegrowsstronger" in flat or "nightstidegrows" in flat or "growsstronger" in flat:
        return "tide1"
    if "rainsgather" in flat or "portendingthetide" in flat or "portending" in flat:
        return "tide2"
    found = search(r"\bday\s*(1|i|l|2|ii|11)\b", text.lower().replace("|", "i"))
    if found and len(text.strip()) <= 12:  # a banner that says only DAY 1 / DAY II
        return "day2" if found.group(1) in ("2", "ii", "11") else "day1"
    return None


def read_area(gray, kind: str, screen_height: int, ocr) -> tuple[str, str | None]:
    """(text, what it says) for one part of the screen: kind 'message' (top right) or 'banner' (DAY I / DAY II)."""
    import cv2

    scale = 1620 / screen_height  # the same text size for tesseract on every screen
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    text = ""
    for level in (225,) if kind == "banner" else (140, 190):  # 190: the message over a bright sky
        _t, binary = cv2.threshold(gray, level, 255, cv2.THRESH_BINARY_INV)  # light text -> black text on white
        if not 0.002 < 1 - cv2.countNonZero(binary) / binary.size < 0.25:  # no light text, or a bright screen
            continue
        text = ocr(binary, 7 if kind == "banner" else 11)
        if kind == "message":
            found = match_text(text)
            if found:
                return text, found
            continue
        letters = "".join(ch for ch in text.lower() if ch.isalpha())
        if letters.startswith("day") and len(letters) <= 7:
            # "I" and "II" are easy to misread, so the day is told by the number of letters: D A Y I = 4, D A Y I I = 5
            _n, _labels, stats, _c = cv2.connectedComponentsWithStats(255 - binary)
            tall = sum(1 for row in stats[1:] if row[cv2.CC_STAT_HEIGHT] > binary.shape[0] * 0.3)
            return text, {4: "day1", 5: "day2"}.get(tall)
    return text, None


# ---- sounds ------------------------------------------------------------------------------------------------------------------------
def make_beep(file_path: str, volume: int, frequency: float = 880.0, seconds: float = 0.16) -> None:
    rate = 22050
    amplitude = 32767 * max(0, min(100, volume)) / 100 * 0.8
    frames = bytearray()
    count = int(rate * seconds)
    for i in range(count):
        envelope = min(1.0, i / 200, (count - i) / 400)  # no clicks at the start and the end
        frames += pack("<h", int(amplitude * envelope * sin(2 * pi * frequency * i / rate)))
    with wave_open(file_path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(frames))


class Sound:
    """Plays the beep n times. Uses Qt's sound (with volume) when it is there, otherwise the Windows sound."""

    def __init__(self, data_path: str):
        self.data_path = data_path
        self.effect = None
        self.loaded = ""

    def _default_file(self, volume: int) -> str:
        makedirs(self.data_path, exist_ok=True)
        file_path = path.join(self.data_path, f"timer_beep_{volume // 10 * 10}.wav")
        if not path.exists(file_path):
            make_beep(file_path, volume // 10 * 10)
        return file_path

    def play(self, root, beeps: int, volume: int, custom: str) -> None:
        file_path = custom if custom and path.exists(custom) else self._default_file(volume)
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect

            if self.effect is None:
                self.effect = QSoundEffect()
            if self.loaded != file_path:
                self.effect.setSource(QUrl.fromLocalFile(file_path))
                self.loaded = file_path
            self.effect.setVolume(1.0 if file_path != custom else max(0, min(100, volume)) / 100)
            player = self.effect.play
        except Exception as error_:
            diag.log("timer", f"Qt sound not used ({error_!r}), trying the Windows sound")
            try:
                from winsound import SND_ASYNC, SND_FILENAME, PlaySound

                player = lambda: PlaySound(file_path, SND_FILENAME | SND_ASYNC)
            except Exception:
                diag.error("timer", "no way to play a sound")
                return
        for i in range(max(1, min(3, beeps))):
            root.after(i * 280, player)


# ---- the timer -----------------------------------------------------------------------------------------------------------------------
class TimerFeature:
    def __init__(self, feature):
        self.feature = feature
        self.root = feature.root
        self.settings = timer_settings(feature.settings)
        self.state = "waiting"  # waiting, running, boss (the day is over, waiting for the next), done (after Day 2)
        self.day = 1  # the day that is running, or the next one when waiting
        self.t0 = 0.0
        self._frozen: float | None = None  # while an adjust key is held the countdown stands still
        self.fired: set = set()
        self.color = NORMAL_COLOR
        self.sound = Sound(feature.data_path)
        self.overlay = None
        self.edit_mode = False
        self._last_text = ""
        self._read_failed = False
        self.detected = ""  # what the screen reading saw last, for the status line
        self._last_seen: dict[str, float] = {}
        self._stop = Event()
        self._thread: Thread | None = None
        self.listeners: list = []

    # -- state ---------------------------------------------------------------------------------------------------------------------
    def elapsed(self) -> float:
        return (self._frozen or monotonic()) - self.t0 if self.state == "running" else 0.0

    def start(self, day: int | None = None, at: float = 0.0, how: str = "manual") -> None:
        """Day `day` (default: the next one) started `at` seconds ago."""
        self.feature.in_lobby = self.feature.run_over = False
        if day is None:
            day = self.day if self.state in ("waiting", "running") else (2 if self.day == 1 else 1)
        self.day, self.state, self.t0 = day, "running", monotonic() - at
        diag.log("timer", f"start day {day} at {at:.0f}s ({how})")
        self.fired, self._frozen = set(), None
        self.detected = how
        self._changed()

    def stop(self) -> None:
        self.state, self.day, self.fired, self._frozen = "waiting", 1, set(), None
        self.detected = ""
        self.feature.run_over = False
        self._changed()

    def adjust(self, seconds: float) -> None:
        if self.state == "running":
            self.t0 -= seconds  # +1 s: the day is one second further along
            self.t0 = min(self.t0, self._frozen or monotonic())  # never before the start of the day
            self.update_overlay()  # (not saved: this is called many times a second while a key is held)

    def sync(self, mark: str) -> None:
        """A message of the game was read: the day is exactly that far along."""
        self.detected = "detected"
        day = self.day if self.state in ("waiting", "running") else (2 if self.day == 1 else 1)
        self.start(day, MARK_TIME[mark], "detected")
        # marks that are already past count as warned
        self.fired |= {(self.day, k, i) for k, t, _n, _s in MARKS if t < MARK_TIME[mark] + 1 for i in range(3)}

    def _changed(self) -> None:
        self.feature.save()
        for listener in self.listeners:
            listener()
        self.update_overlay()

    # -- what is shown ---------------------------------------------------------------------------------------------------------------
    def next_mark(self, elapsed: float):
        for key, seconds, name, short in MARKS:
            if elapsed < seconds:
                return key, seconds, name, short
        return None

    def status_text(self) -> str:
        if self.state == "waiting":
            return f"Waiting for Day {self.day}" + (f" (or press {self.start_key()})" if self.day == 1 else "")
        if self.state == "boss":
            return f"Night {self.day} boss: waiting for Day {self.day + 1}" if self.day < 2 else "Run finished: waiting for the next Day 1"
        if self.state == "done":
            return "Run finished: waiting for the next Day 1"
        return f"Day {self.day} · {self.detected or 'running'}"

    def start_key(self) -> str:
        """What the player presses to start by hand: their key or controller buttons, else the Start button of the panel."""
        for table in ("hotkeys", "pad_hotkeys"):
            text = self.feature.settings.get(table, {}).get("timer_start", "")
            if text:
                from lib.controller import describe_hotkey

                return describe_hotkey(text)
        return "Start"

    def view(self) -> dict:
        """Everything the overlay draws (also used by the tests)."""
        elapsed = self.elapsed()
        out = {"status": self.status_text(), "main": "--:--", "label": "", "color": NORMAL_COLOR, "event": "", "clock": "", "compact": self.state != "running"}
        if self.state != "running":
            return out
        nxt = self.next_mark(elapsed)
        if nxt:
            key, seconds, name, _short = nxt
            # counting down to a ring that starts to close: still open; to a ring that has closed: closing
            ring, state = (key[-1], "Open") if key.startswith("tide") else (key[-1], "Closing")
            out["main"], out["label"] = clock(seconds - elapsed), f"Day {self.day} - Ring {ring}\n{state}"
        out["clock"] = f"Day time {clock(elapsed)}"
        out["color"] = self.color
        start, end = EVENT_WINDOW.get(self.day, (0, 0))
        if self.settings["show_event_window"]:
            if elapsed < start:
                out["event"] = f"Event window opens in {clock(start - elapsed)}"
            elif elapsed < end:
                out["event"] = f"Event may start now, window ends in {clock(end - elapsed)}"
            else:
                out["event"] = "Event window is over"
        return out

    # -- clock -----------------------------------------------------------------------------------------------------------------------
    def tick(self) -> None:
        """Every 40 ms (on the Tk thread): warnings, colors, the end of the day."""
        if self.state == "running":
            elapsed = self.elapsed()
            self._warn(elapsed)
            if elapsed >= DAY_LENGTH:
                self._day_over()
        else:
            self.color = NORMAL_COLOR
        self.update_overlay()

    def _warn(self, elapsed: float) -> None:
        levels = [lv for lv in self.settings["levels"] if lv["on"]]
        ordered = sorted(levels, key=lambda lv: -lv["seconds"])
        self.color = NORMAL_COLOR
        for key, seconds, _name, _short in MARKS:
            if key not in self.settings["targets"] or elapsed >= seconds:
                continue
            remaining = seconds - elapsed
            for i, level in enumerate(self.settings["levels"]):
                if not level["on"] or remaining > level["seconds"]:
                    continue
                rank = ordered.index(level)
                self.color = LEVEL_COLORS[min(2, rank + (3 - len(ordered)))]  # the last warning is always red
                token = (self.day, key, i)
                if token not in self.fired:
                    self.fired.add(token)
                    diag.log("timer", f"warning {i + 1} for {key} ({remaining:.0f}s left)")
                    if self.settings["show"] and remaining >= level["seconds"] - 3:  # a warning that was passed while the timer was not running is not played late
                        self.sound.play(self.root, level["beeps"], self.settings["volume"], self.settings["sound"])
            break  # only the next target matters

    def _day_over(self) -> None:
        diag.log("timer", f"day {self.day} over")
        self.t0 = 0.0
        if self.day >= 2:
            self.state = "done"
            if self.settings["reset_map_after_day_2"]:
                self.feature.end_run()
        else:
            self.state = "boss"
        self.detected = ""
        self._changed()

    # -- reading the screen ---------------------------------------------------------------------------------------------------------
    def start_reading(self) -> None:
        if self._thread is None:
            self._thread = Thread(target=self._read_loop, daemon=True)
            self._thread.start()

    def stop_reading(self) -> None:
        self._stop.set()

    def _regions(self):
        """(box, kind) for each place the game writes: fractions of the 16:9 picture, centered on the screen."""
        width, height = self.feature.screen_size
        w = min(width, height * 16 // 9)
        h = w * 9 // 16
        x, y = (width - w) // 2, (height - h) // 2

        def box(left, top, right, bottom):
            return (x + int(w * left), y + int(h * top), x + int(w * right), y + int(h * bottom))

        # the tide messages at the top right; the DAY banner in the middle, often over a bright sky
        return [(box(0.68, 0.13, 1.0, 0.22), "message"), (box(0.38, 0.50, 0.62, 0.62), "banner")]

    def _read_every(self) -> float:
        """Seconds between two readings: quickly while waiting for a DAY banner, less often in the middle of a day."""
        if self.state != "running":
            return 0.3
        if min(abs(self.elapsed() - MARK_TIME[m]) for m in ("tide1", "tide2")) > 90:
            return 2.4
        return 1.2

    def _read_loop(self) -> None:
        import cv2

        while not self._stop.wait(self._read_every()):
            grab = getattr(self.feature, "_grab", None)
            if not self.settings["show"] or not self.settings["auto"] or grab is None or getattr(self.feature, "away", False):
                continue
            # while no day is running, the DAY banner is what is waited for: read it first
            for box, kind in sorted(self._regions(), key=lambda region: self.state != "running" and region[1] != "banner"):
                try:
                    seen_at = monotonic()
                    gray = cv2.cvtColor(grab(box), cv2.COLOR_BGR2GRAY)
                    text, found = read_area(gray, kind, self.feature.screen_size[1], lambda image, psm: read_text(image, "eng", psm))
                except Exception as error_:
                    if not self._read_failed:
                        self._read_failed = True
                        diag.error("timer", f"reading the screen failed: {error_!r}")
                    continue
                flat = text.lower()
                if any(word in flat for word in ("tide", "rain", "gather", "strong", "day", "night")) and flat.strip() != self._last_text:
                    self._last_text = flat.strip()
                    diag.log("timer", f"screen text {text.strip()[:90]!r} -> {found}")
                if found and monotonic() - self._last_seen.get(found, -99) > 60:
                    self._last_seen[found] = monotonic()
                    self.root.after(0, lambda f=found, t=seen_at: self._seen(f, t))
                    break

    def _seen(self, found: str, seen_at: float | None = None) -> None:
        """`seen_at`: when the picture was taken; the reading took a moment, which the day has already run."""
        if found in ("tide1", "tide2"):
            self.sync(found)
        elif found in ("day1", "day2"):
            if self.state == "done" and found == "day2":
                return  # the run is over; only a DAY I can start another
            if self.state == "boss":
                found = "day2"  # Day 1 is over, so this banner is Day 2, even when its two strokes were read as one
            if self.state != "running" or self.elapsed() > 60:
                self.start(1 if found == "day1" else 2, monotonic() - seen_at if seen_at else 0.0, "detected")

    # -- overlay -----------------------------------------------------------------------------------------------------------------------
    def ensure_overlay(self):
        if self.overlay is None:
            from lib.timer_overlay import TimerOverlay

            self.overlay = TimerOverlay(self)
        return self.overlay

    def overlay_hidden(self) -> bool:
        """Off screen when switched off, while the game is not in front (or was not started yet) and in the lobby."""
        if not self.settings["show"]:
            return True
        if self.edit_mode:
            return False
        if getattr(self.feature, "away", False):
            return True
        focus = getattr(self.feature, "focus", None)
        if focus is not None and focus.probed and not focus.seen_game and self.feature.settings.get("hide_when_away", True):
            return True
        return self.state == "done" or (self.state == "waiting" and getattr(self.feature, "in_lobby", False))

    def update_overlay(self) -> None:
        if self.overlay_hidden():
            if self.overlay is not None and self.overlay.isVisible():
                self.overlay.hide()
            return
        overlay = self.ensure_overlay()
        overlay.set_in_captures(bool(self.feature.settings.get("show_in_captures", False)))
        overlay.set_view(self.view())
        if not overlay.isVisible():
            overlay.show()

    def set_edit(self, on: bool) -> None:
        self.edit_mode = on
        self.ensure_overlay().set_editing(on)
        if not on:
            self.feature.save()
        for listener in self.listeners:
            listener()

    def set_option(self, key: str, value) -> None:
        self.settings[key] = value
        self.feature.save()
        self.update_overlay()
        if self.overlay is not None:
            self.overlay.update()
        for listener in self.listeners:
            listener()

    def test_sound(self) -> None:
        self.sound.play(self.root, 3, self.settings["volume"], self.settings["sound"])

    # -- hotkeys -----------------------------------------------------------------------------------------------------------------------
    def hold_adjust(self, action: str, seconds: float, held=None) -> None:
        """
        A key, controller button or panel button was pressed: adjust once, and keep adjusting, faster and faster, while it is held.
        The countdown stands still meanwhile; on release the time spent holding is taken off, so the clock stays true.
        """
        held = held or (lambda: self.is_held(action))
        if self.state == "running" and self._frozen is None:
            self._frozen = monotonic()
        self.adjust(seconds)
        self._hold_token = token = object()
        started = monotonic()

        def step():
            if self._hold_token is not token:
                return
            if not held():
                self._frozen = None
                self.update_overlay()
                self.feature.save()
                return
            duration = monotonic() - started
            for _ in range(1 if duration < 1.5 else 2 if duration < 3 else 4):
                self.adjust(seconds)
            self.root.after(60, step)

        self.root.after(350, step)

    def is_held(self, action: str) -> bool:
        """Is the keyboard hotkey or the controller binding of `action` still held down?"""
        try:
            from lib.keys import keys_down

            if keys_down(self.feature.settings["hotkeys"].get(action, "")):
                return True
        except Exception:
            pass
        try:
            from lib.controller import parse_pad_hotkey, read_pressed

            text = self.feature.settings["pad_hotkeys"].get(action, "")
            wanted = parse_pad_hotkey(text) if text else frozenset()
            return bool(wanted) and wanted <= (read_pressed() or set())
        except Exception:
            return False

    def actions(self) -> dict:
        return {
            "timer_start": lambda: self.start(how="manual"),
            "timer_plus": lambda: self.hold_adjust("timer_plus", -1),
            "timer_minus": lambda: self.hold_adjust("timer_minus", 1),
            "toggle_timer_edit": lambda: self.set_edit(not self.edit_mode),
            "timer_reset": self.stop,
            "toggle_timer": lambda: self.set_option("show", not self.settings["show"]),
        }
