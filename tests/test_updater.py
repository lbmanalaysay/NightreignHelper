import hashlib

from lib import updater as up

EXE = b"MZ" + b"new program" * 100


def release(tag="v3.2.0", name=up.ASSET, data=EXE):
    return {"tag_name": tag, "assets": [{"name": name, "browser_download_url": "u", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]}


def test_only_newer_releases_with_the_exe():
    assert up.pick_release(release(), "3.1.0")["version"] == "3.2.0"
    assert up.pick_release(release("v3.10.0"), "3.9.0")
    assert up.pick_release(release("v3.1.0"), "3.1.0") is None
    assert up.pick_release(release("v3.0.0"), "3.1.0") is None
    assert up.pick_release(release(name="other.zip"), "3.1.0") is None
    assert up.pick_release(release("nightly"), "3.1.0") is None


class Answer:
    ok, status_code, headers = True, 200, {}

    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, _size):
        yield self.data


def run(tmp_path, monkeypatch, downloaded):
    import requests

    exe = tmp_path / up.ASSET
    exe.write_bytes(b"MZ old")
    monkeypatch.setattr(requests, "get", lambda *a, **k: Answer(downloaded))
    u = up.Updater("3.1.0", exe=str(exe))
    u.release, u.state = up.pick_release(release(), "3.1.0"), "downloading"
    u._download()
    return u, exe


def test_download_replaces_the_exe(tmp_path, monkeypatch):
    u, exe = run(tmp_path, monkeypatch, EXE)
    assert u.state == "ready" and exe.read_bytes() == EXE and (tmp_path / (up.ASSET + ".old")).read_bytes() == b"MZ old"
    u._remove_old()
    assert [p.name for p in tmp_path.iterdir()] == [up.ASSET]


def test_broken_download_changes_nothing(tmp_path, monkeypatch):
    u, exe = run(tmp_path, monkeypatch, EXE[:-5])
    assert u.state == "failed" and exe.read_bytes() == b"MZ old" and [p.name for p in tmp_path.iterdir()] == [up.ASSET]


def test_nothing_happens_from_source():
    u = up.Updater("3.1.0")
    u.check()
    assert u.state == "idle"


def test_versioned_name_follows_the_version_and_own_name_is_kept(tmp_path):
    assert up.pick_release(release(name="NightreignHelper-v3.2.0.exe"), "3.1.0")
    old, new = tmp_path / "NightreignHelper-v3.1.0.exe", tmp_path / "download"
    old.write_bytes(b"MZ old")
    new.write_bytes(EXE)
    target = up.target_name(str(old), "3.2.0")
    up.swap(str(old), str(new), target)
    up.Updater("3.2.0", exe=target)._remove_old()
    assert [p.name for p in tmp_path.iterdir()] == ["NightreignHelper-v3.2.0.exe"]
    assert up.target_name("C:/games/My Helper.exe", "3.2.0") == "C:/games/My Helper.exe"
