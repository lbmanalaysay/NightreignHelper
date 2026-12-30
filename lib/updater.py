"""
Built-in updater for the exe: asks GitHub for the newest release, downloads it, swaps it in for the running file and
starts it. Settings live in %LOCALAPPDATA%, so they are not touched. Does nothing when run from the source code.
"""

import glob
import hashlib
import os
import re
import subprocess
import sys
from threading import Thread
from time import sleep

from lib import diag

try:
    from lib.build_info import REPO  # written by the GitHub build, so the exe asks the repository it was built from
except ImportError:
    REPO = "nextfinish/NightreignArmamentHelper"

ASSET = "NightreignHelper.exe"
VERSIONED = re.compile(r"NightreignHelper-v[\d.]+\.exe", re.IGNORECASE)  # the name releases are published under


def version_tuple(text: str) -> tuple[int, ...]:
    """'v3.10.2' -> (3, 10, 2); () for anything that is not a plain version."""
    try:
        return tuple(int(part) for part in text.strip().lstrip("vV").split("."))
    except ValueError:
        return ()


def pick_release(release: dict, current: str) -> dict | None:
    """The download of `release` (GitHub's answer) if it is newer than `current` and has the exe."""
    version = version_tuple(release.get("tag_name", ""))
    if not version or version <= version_tuple(current):
        return None
    number = ".".join(map(str, version))
    for asset in release.get("assets", []):
        if asset.get("name") in (f"NightreignHelper-v{number}.exe", ASSET):
            return {"version": number, "url": asset["browser_download_url"], "size": asset.get("size", 0), "digest": asset.get("digest") or ""}
    return None


def is_complete(file_path: str, size: int, digest: str) -> bool:
    """A whole Windows program with the expected size and, when GitHub gives one, the same checksum."""
    with open(file_path, "rb") as file:
        data = file.read()
    if not data.startswith(b"MZ") or (size and len(data) != size):
        return False
    return not digest.startswith("sha256:") or hashlib.sha256(data).hexdigest() == digest[7:]


def target_name(exe: str, version: str) -> str:
    """A file named after its version gets the new version's name; a name the player chose (shortcuts!) is kept."""
    if VERSIONED.fullmatch(os.path.basename(exe)):
        return os.path.join(os.path.dirname(exe), f"NightreignHelper-v{version}.exe")
    return exe


def swap(exe: str, new: str, target: str) -> None:
    """Moves the running `exe` aside (Windows allows renaming it, not deleting it) and puts `new` at `target`."""
    old = exe + ".old"
    if os.path.exists(old):
        os.remove(old)
    os.rename(exe, old)
    try:
        os.replace(new, target)
    except OSError:
        os.rename(old, exe)  # never leave the player without a program
        raise


def restart(exe: str) -> None:
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}  # a new program, not a child of this one's unpacked files
    try:
        import ctypes

        ctypes.windll.kernel32.SetDllDirectoryW(None)
    except (ImportError, AttributeError):
        pass
    subprocess.Popen([exe], env=env, cwd=os.path.dirname(exe), close_fds=True)


class Updater:
    """The work runs in threads; the panel reads `state`, `release`, `percent` and `message`."""

    def __init__(self, current: str, exe: str | None = None, repo: str = REPO):
        self.current, self.repo = current, repo
        self.exe = exe if exe is not None else (sys.executable if getattr(sys, "frozen", False) else "")
        self.state = "idle"  # idle, checking, latest, available, downloading, ready (swapped: restart now), failed
        self.release: dict | None = None
        self.percent = 0
        self.message = ""

    def start(self) -> None:
        """At program start: removes the previous version's file, then looks for a newer one."""
        if self.exe:
            Thread(target=self._remove_old, daemon=True).start()
            self.check()

    def check(self) -> None:
        if self.exe and self.state not in ("checking", "downloading", "ready"):
            self.state, self.message = "checking", ""
            Thread(target=self._check, daemon=True).start()

    def install(self) -> None:
        if self.release and self.state in ("available", "failed"):
            self.state, self.percent, self.message = "downloading", 0, ""
            Thread(target=self._download, daemon=True).start()

    def _remove_old(self) -> None:
        for _ in range(20):  # the old program may still be closing
            try:
                for old in glob.glob(os.path.join(glob.escape(os.path.dirname(self.exe)), "NightreignHelper*.exe.old")) + [self.exe + ".old"]:
                    if os.path.exists(old):
                        os.remove(old)
                return
            except OSError:
                sleep(1)

    def _check(self) -> None:
        try:
            import requests

            answer = requests.get(f"https://api.github.com/repos/{self.repo}/releases/latest", headers={"Accept": "application/vnd.github+json"}, timeout=10)
            if answer.status_code != 404:  # 404: no release yet
                answer.raise_for_status()
            self.release = pick_release(answer.json(), self.current) if answer.ok else None
            self.state = "available" if self.release else "latest"
        except Exception as error:
            diag.log("update", f"check failed: {error!r}")
            self.state, self.message = "failed", "Could not check for updates. Is the internet on?"

    def _download(self) -> None:
        new = self.exe + ".new"
        try:
            import requests

            with requests.get(self.release["url"], stream=True, timeout=(10, 60)) as answer:
                answer.raise_for_status()
                total, done = self.release["size"] or int(answer.headers.get("content-length", 0)), 0
                with open(new, "wb") as file:
                    for chunk in answer.iter_content(1 << 20):
                        file.write(chunk)
                        done += len(chunk)
                        self.percent = min(99, done * 100 // total) if total else 0
            if not is_complete(new, self.release["size"], self.release["digest"]):
                raise ValueError("the download is incomplete")
            target = target_name(self.exe, self.release["version"])
            swap(self.exe, new, target)
            self.exe = target  # what restart() has to start
            diag.log("update", f"{self.current} -> {self.release['version']}")
            self.state = "ready"
        except Exception as error:
            diag.log("update", f"install failed: {error!r}")
            if isinstance(error, PermissionError):
                self.message = "Windows blocked the change. Move the helper to a folder like Desktop and try again."
            else:
                self.message = "The update did not finish. Nothing was changed."
            self.state = "failed"
            if os.path.exists(new):
                try:
                    os.remove(new)
                except OSError:
                    pass
