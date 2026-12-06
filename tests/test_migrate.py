"""Moving over from Keep Engine 1.x: copying the data folder, reading which exe was used,
and turning that into settings."""
import os
import tempfile

os.environ.setdefault("KEEPENGINE_HOME", os.path.join(tempfile.gettempdir(), "keepengine-test-home"))

from keep_engine import migrate as M  # noqa: E402
from keep_engine.app import calendar_source, settings_after_migration  # noqa: E402


def make_old(root):
    old = root / "KeepEngine"
    (old / "images").mkdir(parents=True)
    (old / "backups").mkdir()
    (old / "notes.dat").write_bytes(b"encrypted notes")
    (old / "images" / "a.png.enc").write_bytes(b"img")
    (old / "backups" / "notes-2026-12-01.dat").write_bytes(b"older")
    return old


def test_copies_everything_and_leaves_the_old_folder(tmp_path):
    old, new = make_old(tmp_path), tmp_path / "UnderlayNotes"
    assert M.copy_data(old, new)
    assert (new / "notes.dat").read_bytes() == b"encrypted notes"
    assert (new / "images" / "a.png.enc").read_bytes() == b"img"
    assert (new / "backups" / "notes-2026-12-01.dat").read_bytes() == b"older"
    assert not (new / "notes.dat.moving").exists()
    assert (old / "notes.dat").read_bytes() == b"encrypted notes"           # untouched
    assert "UnderlayNotes" in (old / M.README_NAME).read_text(encoding="utf-8")
    assert not (new / M.README_NAME).exists()


def test_never_overwrites_notes_already_there(tmp_path):
    old, new = make_old(tmp_path), tmp_path / "UnderlayNotes"
    new.mkdir()
    (new / "notes.dat").write_bytes(b"newer notes")
    assert not M.copy_data(old, new)
    assert (new / "notes.dat").read_bytes() == b"newer notes"


def test_nothing_to_move(tmp_path):
    assert not M.copy_data(tmp_path / "KeepEngine", tmp_path / "UnderlayNotes")
    assert not (tmp_path / "UnderlayNotes" / "notes.dat").exists()


def test_interrupted_copy_is_finished_next_time(tmp_path):
    old, new = make_old(tmp_path), tmp_path / "UnderlayNotes"
    (new / "images").mkdir(parents=True)              # images got over, notes.dat didn't
    (new / "images" / "a.png.enc").write_bytes(b"img")
    (new / "notes.dat.moving").write_bytes(b"half")
    assert M.copy_data(old, new)
    assert (new / "notes.dat").read_bytes() == b"encrypted notes"
    assert not (new / "notes.dat.moving").exists()


def test_flavor_from_start_with_windows():
    assert M.flavor(r'"C:\Users\Nicky\Downloads\keep-engine21\keep-engine\dist\KeepEngine-NL.exe"') == ("nl", "outlook")
    assert M.flavor(r'"C:\x\dist\KeepEngine-Google.exe"') == (None, "google")
    assert M.flavor(r'"C:\x\dist\KeepEngine.exe"') == (None, "outlook")
    assert M.flavor(r'"C:\Python\pythonw.exe" "C:\src\keep-engine\run.py"') == (None, None)


def test_settings_after_migration():
    # Dutch exe with Outlook
    s = {"outlook": {"enabled": True}}
    assert settings_after_migration(s, M.Migration(copied=True, lang="nl", calendar="outlook")) == \
        ["calendar_source", "language"]
    assert s["calendar_source"] == "outlook" and s["language"] == "nl"
    # a language picked by hand is never changed
    s = {"language": "en"}
    settings_after_migration(s, M.Migration(copied=True, lang="nl", calendar="outlook"))
    assert s["language"] == "en"
    # Google build: from the exe, or from a working Google sign-in when the exe isn't known
    s = {}
    settings_after_migration(s, M.Migration(copied=True, calendar="google"))
    assert s["calendar_source"] == "google"
    s = {"google": {"enabled": True, "refresh_token": "r", "client_id": "c", "client_secret": "x"}}
    settings_after_migration(s, M.Migration(copied=True, calendar="outlook"))
    assert s["calendar_source"] == "google"
    # a fresh install: Outlook, language follows Windows
    s = {}
    settings_after_migration(s, None)
    assert s == {"calendar_source": "outlook"}
    # already decided: left alone
    s = {"calendar_source": "google"}
    assert settings_after_migration(s, M.Migration(calendar="outlook")) == []


def test_calendar_source_setting(monkeypatch):
    monkeypatch.delenv("KEEPENGINE_CALENDAR", raising=False)
    monkeypatch.delenv("UNDERLAY_CALENDAR", raising=False)
    assert calendar_source({"calendar_source": "google"}) == "google"
    assert calendar_source({"calendar_source": "nonsense"}) == "outlook"
    assert calendar_source(None) == "outlook"
    monkeypatch.setenv("UNDERLAY_CALENDAR", "google")
    assert calendar_source({"calendar_source": "outlook"}) == "google"


def test_no_old_folder_outside_windows():
    assert M.paths.old_data_dir() is None          # tests always run with a home override
    assert not M.old_instance_running()


def test_run_moves_notes_and_start_with_windows(tmp_path, monkeypatch):
    old, new = make_old(tmp_path), tmp_path / "UnderlayNotes"
    monkeypatch.setattr(M.paths, "old_data_dir", lambda: old)
    monkeypatch.setattr(M.paths, "data_dir", lambda: new)
    run_key = {"KeepEngine": r'"C:\Users\Nicky\Apps\KeepEngine-NL.exe"'}
    monkeypatch.setattr(M.autostart, "read_value", lambda name: run_key.get(name))
    monkeypatch.setattr(M.autostart, "delete_value", lambda name: run_key.pop(name, None))
    monkeypatch.setattr(M.autostart, "is_enabled", lambda: "UnderlayNotes" in run_key)
    monkeypatch.setattr(M.autostart, "set_enabled", lambda on: run_key.__setitem__("UnderlayNotes", "new.exe"))
    m = M.run()
    assert m.copied and m.lang == "nl" and m.calendar == "outlook" and m.autostart_moved
    assert run_key == {"UnderlayNotes": "new.exe"}
    assert (new / "notes.dat").read_bytes() == b"encrypted notes"
    # second start: nothing more to do
    m = M.run()
    assert not m.copied and not m.autostart_moved and m.lang is None
