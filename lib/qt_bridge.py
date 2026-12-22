"""Runs the Qt interface inside the program's Tk main loop (Tk keeps the armament overlay), by handling Qt events from Tk every few ms."""

import sys

PUMP_MS = 10
_app = None


def start_qt(root):
    """Creates the Qt application and keeps it alive from Tk's loop. Returns the application."""
    global _app
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication(sys.argv[:1])
    _app.setQuitOnLastWindowClosed(False)

    def pump() -> None:
        try:
            _app.processEvents()
        finally:
            root.after(PUMP_MS, pump)

    root.after(PUMP_MS, pump)
    return _app
