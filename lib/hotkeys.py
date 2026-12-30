"""Global hotkeys for the map overlay (they work while the game has the focus). Uses `pynput`; if it is not available nothing happens."""

from queue import Empty, Queue
from typing import Callable

POLL_MS = 40


class HotkeyManager:
    def __init__(self, root, bindings: dict[str, str], actions: dict[str, Callable[[], None]]):
        """
        bindings: action name -> hotkey in pynput format, e.g. "<ctrl>+<alt>+m".
        actions: action name -> function. The functions are always run on the Tk thread (the hotkeys arrive on another thread).
        """
        self.root = root
        self.listener = None
        self.error: str | None = None
        self.queue: Queue = Queue()
        self.running = False
        self.hotkeys = {combo: self._wrap(actions[name]) for name, combo in bindings.items() if combo and name in actions}

    def _wrap(self, action: Callable[[], None]) -> Callable[[], None]:
        # The listener thread must not touch Tk, so it only puts the action in a queue, which the Tk thread empties regularly.
        return lambda: self.queue.put(action)

    def _poll(self) -> None:
        while True:
            try:
                action = self.queue.get_nowait()
            except Empty:
                break
            try:
                action()
            except Exception as e:
                print(f"Hotkey action failed: {e}")
        if self.running:
            self.root.after(POLL_MS, self._poll)

    def start(self) -> bool:
        if self.listener is not None:
            return True
        try:
            from pynput.keyboard import GlobalHotKeys

            self.listener = GlobalHotKeys(self.hotkeys)
            self.listener.daemon = True
            self.listener.start()
            self.running = True
            self.root.after(POLL_MS, self._poll)
            return True
        except Exception as e:  # pynput missing, an invalid hotkey text, or no permission to listen to the keyboard
            self.error = f"{type(e).__name__}: {e}"
            self.listener = None
            return False

    def stop(self) -> None:
        self.running = False
        if self.listener is not None:
            self.listener.stop()
            self.listener = None
