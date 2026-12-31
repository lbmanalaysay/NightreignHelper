"""Is the game in front? Used to hide the overlays and pause the screen reading while the player is in another program."""

import os

GAME_EXE = "nightreign.exe"
_last: list = [0, ""]  # process id and exe name of the last window looked up


def foreground() -> tuple[int, str] | None:
    """(process id, exe name in lower case) of the window in front; None if it cannot be known (or not on Windows)."""
    try:
        import ctypes
        from ctypes import wintypes

        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    except (ImportError, AttributeError, OSError):
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value != _last[0] or not _last[1]:
        name = ""
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            buffer, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buffer, ctypes.byref(size)):
                name = os.path.basename(buffer.value).lower()
            kernel32.CloseHandle(wintypes.HANDLE(handle))
        _last[0], _last[1] = pid.value, name
    return pid.value, _last[1]


class GameFocus:
    """
    "In front" means the game or this program has the focus. Safety net: nothing is ever hidden before the game has been
    seen in front at least once, so a game that cannot be recognized (other exe name, streaming) keeps its overlays.
    """

    def __init__(self, probe=foreground, own_pid: int | None = None):
        self.probe = probe
        self.own_pid = os.getpid() if own_pid is None else own_pid
        self.seen_game = False
        self.probed = False  # whether the window in front can be known at all (Windows)
        self.in_front = True

    def update(self) -> bool:
        info = self.probe()
        if info is None:  # between two windows: keep what was known
            return self.in_front
        pid, exe = info
        self.probed = True
        if exe == GAME_EXE:
            self.seen_game = True
        self.in_front = exe in (GAME_EXE, "") or pid == self.own_pid or not self.seen_game
        return self.in_front
