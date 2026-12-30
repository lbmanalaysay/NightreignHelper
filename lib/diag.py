"""One diagnostics log for every feature (armaments, map, timer, controls), and a one-click report to send for troubleshooting.

helper.log in the program's data folder: one line per event, "time  [feature] text". Errors from any thread are caught with their full
traceback. The log keeps about the last 1 MB (the older half is kept in helper.old.log). Nothing leaves the computer: the report is a
zip file the player chooses to send.
"""

import json
import platform
import sys
import threading
import traceback
import zipfile
from os import listdir, makedirs, path, remove
from time import strftime

MAX_BYTES = 600_000
_state = {"folder": "", "ready": False, "lock": threading.Lock(), "info": {}}


def init(data_path: str, version: str = "", root=None, **info) -> None:
    """Starts the log (once): a header with the program, system and screen, and hooks that catch errors nobody handled."""
    if _state["ready"]:
        _state["info"].update(info)
        return
    _state.update(folder=data_path, ready=True)
    _state["info"] = {"version": version, **info}
    try:
        makedirs(data_path, exist_ok=True)
    except OSError:
        return
    log("app", f"=== start · v{version} · {platform.platform()} · Python {platform.python_version()} · {info}")
    previous_hook = sys.excepthook

    def hook(kind, value, trace):
        error("app", "unhandled error", (kind, value, trace))
        previous_hook(kind, value, trace)

    sys.excepthook = hook
    threading.excepthook = lambda args: error(f"thread {args.thread.name if args.thread else '?'}", "unhandled error", (args.exc_type, args.exc_value, args.exc_traceback))
    if root is not None:
        try:
            root.report_callback_exception = lambda kind, value, trace: error("ui", "unhandled error", (kind, value, trace))
        except Exception:
            pass


def log(feature: str, text: str) -> None:
    """Adds a line. Never raises: a logging problem must not break the program."""
    if not _state["ready"]:
        return
    try:
        with _state["lock"]:
            file_path = path.join(_state["folder"], "helper.log")
            if path.exists(file_path) and path.getsize(file_path) > MAX_BYTES:
                old = path.join(_state["folder"], "helper.old.log")
                if path.exists(old):
                    remove(old)
                from os import replace

                replace(file_path, old)
            with open(file_path, "a", encoding="utf-8") as handle:
                handle.write(f"{strftime('%Y-%m-%d %H:%M:%S')}  [{feature}] {text}\n")
    except Exception:
        pass


def error(feature: str, text: str, exc_info=None) -> None:
    """An error with its traceback (the caught one when called from `except`)."""
    info = exc_info or sys.exc_info()
    trace = "".join(traceback.format_exception(*info)) if info and info[0] else ""
    log(feature, f"ERROR {text}\n{trace}".rstrip())


def report(extra_files: list[str] | None = None, note: str = "") -> str:
    """Zips the logs, the saved recognition snapshots and the settings into reports/, and returns the zip's path ("" when it failed)."""
    folder = _state["folder"]
    if not folder:
        return ""
    try:
        out_dir = path.join(folder, "reports")
        makedirs(out_dir, exist_ok=True)
        out = path.join(out_dir, f"report_{strftime('%Y%m%d_%H%M%S')}.zip")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name in ("helper.log", "helper.old.log", "map_detect.log"):
                if path.exists(path.join(folder, name)):
                    bundle.write(path.join(folder, name), name)
            for name in sorted(n for n in listdir(folder) if n.startswith("error_log_"))[-3:]:
                bundle.write(path.join(folder, name), name)
            snaps = path.join(folder, "map_debug")
            if path.isdir(snaps):
                for name in sorted(listdir(snaps))[-24:]:
                    bundle.write(path.join(snaps, name), f"map_debug/{name}")
            for name in extra_files or []:
                if path.exists(name):
                    bundle.write(name, path.basename(name))
            bundle.writestr("about.json", json.dumps({**_state["info"], "system": platform.platform(), "python": platform.python_version(), "note": note}, indent=2, default=str))
        log("app", f"report saved: {out}")
        return out
    except Exception:
        error("app", "could not save the report")
        return ""
