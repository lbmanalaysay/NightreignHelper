"""
Xbox controller support through XInput (Windows only; on other systems no button is ever reported).

Controller hotkeys are written "pad:" + buttons joined by "+", for example "pad:back+dpad_up" (hold View, press D-pad up).
A hotkey fires once when exactly its buttons are held down together, and again only after the buttons were released.
"""

import ctypes
import sys
from queue import Empty, Queue
from threading import Event, Thread
from typing import Callable

BUTTONS: dict[str, int] = {
    "dpad_up": 0x0001,
    "dpad_down": 0x0002,
    "dpad_left": 0x0004,
    "dpad_right": 0x0008,
    "start": 0x0010,
    "back": 0x0020,
    "left_stick": 0x0040,
    "right_stick": 0x0080,
    "lb": 0x0100,
    "rb": 0x0200,
    "a": 0x1000,
    "b": 0x2000,
    "x": 0x4000,
    "y": 0x8000,
}
BUTTON_TEXT = {"back": "View", "start": "Menu", "lb": "LB", "rb": "RB", "left_stick": "L3", "right_stick": "R3", "dpad_up": "D-pad Up",
               "dpad_down": "D-pad Down", "dpad_left": "D-pad Left", "dpad_right": "D-pad Right", "lt": "LT", "rt": "RT", "a": "A", "b": "B", "x": "X", "y": "Y"}
TRIGGER_THRESHOLD = 170  # of 255
POLL_SECONDS = 0.02
PAD_PREFIX = "pad:"


class _State(ctypes.Structure):
    _fields_ = [
        ("packet", ctypes.c_uint32),
        ("buttons", ctypes.c_uint16),
        ("left_trigger", ctypes.c_uint8),
        ("right_trigger", ctypes.c_uint8),
        ("lx", ctypes.c_int16),
        ("ly", ctypes.c_int16),
        ("rx", ctypes.c_int16),
        ("ry", ctypes.c_int16),
    ]


def is_pad_hotkey(text: str) -> bool:
    return text.startswith(PAD_PREFIX)


def parse_pad_hotkey(text: str) -> frozenset[str]:
    """"pad:back+dpad_up" -> {"back", "dpad_up"}. Unknown button names give an empty set (the hotkey is then ignored)."""
    names = [n.strip().lower() for n in text[len(PAD_PREFIX) :].split("+") if n.strip()]
    return frozenset(names) if names and all(n in BUTTONS or n in ("lt", "rt") for n in names) else frozenset()


def pad_hotkey_text(buttons: frozenset[str] | set[str]) -> str:
    order = list(BUTTONS) + ["lt", "rt"]
    return PAD_PREFIX + "+".join(sorted(buttons, key=order.index))


SHORT_TEXT = {"dpad_up": "\u2191", "dpad_down": "\u2193", "dpad_left": "\u2190", "dpad_right": "\u2192"}
KEY_TEXT = {"page_down": "PgDn", "page_up": "PgUp", "delete": "Del", "insert": "Ins", "backspace": "Bksp"}


def describe_hotkey(text: str) -> str:
    """Short text for the interface: "Ctrl+Alt+M" or "View+\u2191"."""
    if is_pad_hotkey(text):
        order = list(BUTTONS) + ["lt", "rt"]
        names = sorted(parse_pad_hotkey(text), key=lambda n: (n.startswith("dpad"), order.index(n)))
        return "+".join(SHORT_TEXT.get(n) or BUTTON_TEXT.get(n, n.upper()) for n in names) if names else "(none)"
    if not text:
        return "(none)"
    parts = []
    for part in text.split("+"):
        name = part.strip("<>")
        parts.append(KEY_TEXT.get(name) or (name.replace("_", " ").title() if part.startswith("<") else part.upper()))
    return "+".join(parts)


def read_pressed(user_index: int = 0, xinput=None) -> set[str] | None:
    """Buttons held down on the controller, or None when no controller is connected (or this is not Windows)."""
    xinput = xinput or _load_xinput()
    if xinput is None:
        return None
    state = _State()
    if xinput.XInputGetState(user_index, ctypes.byref(state)) != 0:
        return None
    pressed = {name for name, bit in BUTTONS.items() if state.buttons & bit}
    if state.left_trigger >= TRIGGER_THRESHOLD:
        pressed.add("lt")
    if state.right_trigger >= TRIGGER_THRESHOLD:
        pressed.add("rt")
    return pressed


_xinput = None
_xinput_tried = False


def _load_xinput():
    global _xinput, _xinput_tried
    if not _xinput_tried:
        _xinput_tried = True
        if sys.platform == "win32":
            for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
                try:
                    _xinput = ctypes.WinDLL(name)
                    break
                except OSError:
                    continue
    return _xinput


class ControllerManager:
    """Polls the controller on a thread and runs the actions of the bound combos on the Tk thread (through a queue, like HotkeyManager)."""

    def __init__(self, root, poll_ms: int = 30):
        self.root = root
        self.poll_ms = poll_ms
        self.bindings: dict[frozenset[str], Callable[[], None]] = {}
        self.queue: Queue = Queue()
        self.stop_event = Event()
        self.thread: Thread | None = None
        self.pressed: set[str] = set()  # the last state seen, for the "press a button to bind" feature
        self.connected = False
        self.running = False
        self.reader: Callable[[], set[str] | None] = read_pressed  # replaced in tests

    def set_bindings(self, hotkeys: dict[str, str], actions: dict[str, Callable[[], None]]) -> None:
        self.bindings = {}
        for name, text in hotkeys.items():
            if name in actions and is_pad_hotkey(text):
                buttons = parse_pad_hotkey(text)
                if buttons:
                    self.bindings[buttons] = actions[name]

    def start(self) -> None:
        if self.thread is not None:
            return
        self.running = True
        self.thread = Thread(target=self._loop, daemon=True)
        self.thread.start()
        self.root.after(self.poll_ms, self._drain)

    def stop(self) -> None:
        self.running = False
        self.stop_event.set()

    def _loop(self) -> None:
        armed = True  # a combo fires once, then only after everything was released
        while not self.stop_event.wait(POLL_SECONDS):
            try:
                state = self.reader()
            except Exception:
                state = None
            self.connected = state is not None
            self.pressed = state or set()
            if not self.pressed:
                armed = True
                continue
            action = self.bindings.get(frozenset(self.pressed))
            if action is not None and armed:
                armed = False
                self.queue.put(action)

    def _drain(self) -> None:
        while True:
            try:
                action = self.queue.get_nowait()
            except Empty:
                break
            try:
                action()
            except Exception as e:
                print(f"Controller action failed: {e}")
        if self.running:
            self.root.after(self.poll_ms, self._drain)
