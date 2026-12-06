"""Readable XML backups: complete, verified, written safely, old ones cleaned up, restorable."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from keep_engine import xml_backup as X
from keep_engine.model import ChecklistItem, Geometry, Note, Reminder

IMG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))


def sample_notes():
    a = Note(title="Boodschappen", color="GREEN", is_checklist=True, labels=["thuis", "<winkel> & co"],
             checklist=[ChecklistItem("Melk", True), ChecklistItem("Brood  ", False)],
             geometry=Geometry(-1200, 40, 300, 260), images=["abc123.png"], pinned=True)
    b = Note(title="Tandarts", text="Regel 1\nRegel 2\r\nmet \x07 bel en émoji 🦜",
             reminder=Reminder(at="2026-12-03T14:30", repeat="weekly", lead_min=15, outlook_id="evt42",
                               link_source="google", from_outlook=True, outlook_modified=1795811150.25),
             on_desktop=False, archived=True, source_key="keep:c:1")
    c = Note(title="", text="")
    c.geometry.x = 10.5            # odd type from an old file: kept as it is
    return [a, b, c]


def get_image(i):
    return IMG if i == "abc123.png" else None


SETTINGS = {"look": {"style": "keep"}, "snap": {"enabled": True, "gap": 10, "distance": 12},
            "google": {"enabled": True, "refresh_token": "SECRET-1", "client_secret": "SECRET-2",
                       "client_id": "x.apps", "calendars": ["primary"]}}


def test_round_trip_keeps_everything():
    notes = sample_notes()
    data = X.build(notes, SETTINGS, get_image, "1.7.0")
    back = X.parse(data)
    assert {i: n.to_dict() for i, n in back.notes.items()} == {n.id: n.to_dict() for n in notes}
    assert back.images == {"abc123.png": IMG}
    assert back.app_version == "1.7.0" and back.created


def test_readable_and_without_secrets():
    data = X.build(sample_notes(), SETTINGS, get_image, "1.7.0")
    text = data.decode("utf-8")
    assert "<title>Boodschappen</title>" in text and "<label>thuis</label>" in text
    assert "SECRET" not in text and "x.apps" not in text
    assert X.parse(data).settings["google"] == {"enabled": True, "calendars": ["primary"]}
    assert SETTINGS["google"]["refresh_token"] == "SECRET-1"     # the live settings are untouched


def test_write_is_verified_and_leaves_no_temp_file(tmp_path):
    p = X.write(tmp_path, sample_notes(), SETTINGS, get_image, "1.7.0")
    assert p.name == f"UnderlayNotes-backup-{X.today()}.xml"
    assert [f.name for f in tmp_path.iterdir()] == [p.name]
    assert len(X.read(p).notes) == 3
    # same day again: the day's file is replaced by the newer state
    X.write(tmp_path, sample_notes()[:1], SETTINGS, get_image, "1.7.0")
    assert len(X.read(p).notes) == 1 and len(list(tmp_path.iterdir())) == 1


def test_missing_folder(tmp_path):
    with pytest.raises(X.BackupError):
        X.write(tmp_path / "Archief", sample_notes(), {}, get_image, "1.7.0")
    assert not (tmp_path / "Archief").exists()


def test_nothing_written_when_check_fails(tmp_path, monkeypatch):
    old = tmp_path / f"UnderlayNotes-backup-{X.today()}.xml"
    old.write_bytes(b"yesterday's good one")
    real_parse = X.parse

    def bad_parse(data):
        r = real_parse(data)
        r.notes.popitem()
        return r
    monkeypatch.setattr(X, "parse", bad_parse)
    with pytest.raises(X.BackupError):
        X.write(tmp_path, sample_notes(), {}, get_image, "1.7.0")
    assert old.read_bytes() == b"yesterday's good one" and len(list(tmp_path.iterdir())) == 1


def test_write_error_keeps_old_file(tmp_path, monkeypatch):
    old = tmp_path / f"UnderlayNotes-backup-{X.today()}.xml"
    old.write_bytes(b"good")

    def boom(a, b):
        raise PermissionError(13, "denied")
    monkeypatch.setattr(X.os, "replace", boom)
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    with pytest.raises(X.BackupError):
        X.write(tmp_path, sample_notes(), {}, get_image, "1.7.0")
    assert old.read_bytes() == b"good" and [f.name for f in tmp_path.iterdir()] == [old.name]


def test_rename_retries_when_file_is_briefly_locked(tmp_path, monkeypatch):
    real, calls = X.os.replace, []

    def flaky(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(13, "in use")
        real(a, b)
    monkeypatch.setattr(X.os, "replace", flaky)
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    p = X.write(tmp_path, sample_notes(), {}, get_image, "1.7.0")
    assert len(calls) == 3 and len(X.read(p).notes) == 3


def test_keeps_newest_30_and_never_touches_other_files(tmp_path):
    for d in range(1, 41):
        (tmp_path / f"KeepEngine-backup-2026-10-{d:02d}.xml" if d <= 31 else
         tmp_path / f"KeepEngine-backup-2026-09-{d - 31:02d}.xml").write_text("x")
    others = ["foto.jpg", "KeepEngine-before-restore-2026-01-01-101010.xml", "KeepEngine-backup-notes.xml",
              "keep-engine18.zip"]
    for o in others:
        (tmp_path / o).write_text("mine")
    X.write(tmp_path, sample_notes(), {}, get_image, "1.7.0")
    kept = X.backups_in(tmp_path)
    assert len(kept) == 30 and kept[-1].name == f"UnderlayNotes-backup-{X.today()}.xml"
    assert kept[0].name == "KeepEngine-backup-2026-10-03.xml"        # the oldest went first
    for o in others:
        assert (tmp_path / o).read_text() == "mine"


def test_old_keep_engine_backups_count_and_sort_by_date(tmp_path):
    for d in range(1, 30):
        (tmp_path / f"KeepEngine-backup-2026-11-{d:02d}.xml").write_text("x")
    (tmp_path / "KeepEngine-backup-2026-11-30.xml").write_text("x")          # the moving day: both
    (tmp_path / "UnderlayNotes-backup-2026-11-30.xml").write_text("x")
    (tmp_path / "UnderlayNotes-backup-2026-11-29.xml").write_text("x")
    names = [p.name for p in X.backups_in(tmp_path)]
    assert names[-3:] == ["UnderlayNotes-backup-2026-11-29.xml", "KeepEngine-backup-2026-11-30.xml",
                          "UnderlayNotes-backup-2026-11-30.xml"]
    assert names.index("KeepEngine-backup-2026-11-29.xml") < names.index("UnderlayNotes-backup-2026-11-29.xml")
    X.write(tmp_path, sample_notes(), {}, get_image, "2.0.0")
    kept = X.backups_in(tmp_path)
    assert len(kept) == 30 and kept[-1].name == f"UnderlayNotes-backup-{X.today()}.xml"
    assert not (tmp_path / "KeepEngine-backup-2026-11-01.xml").exists()      # oldest went first


@pytest.mark.parametrize("data", [b"", b"<html/>", b"<?xml version='1.0'?><keepengine-backup format='9'/>",
                                  b"not xml at all"])
def test_rejects_wrong_files(data):
    with pytest.raises(X.BackupError):
        X.parse(data)


def test_rejects_cut_off_file():
    data = X.build(sample_notes(), {}, get_image, "1.7.0")
    with pytest.raises(X.BackupError):
        X.parse(data[: len(data) // 2])


SCRIPT = textwrap.dedent(r"""
    import os, sys, time
    from pathlib import Path
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    archief = Path(sys.argv[2])
    from PySide6.QtWidgets import QApplication
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import xml_backup as X
    from keep_engine.app import Controller
    from keep_engine.model import Note
    messages = []
    ctl = Controller(app); assert ctl.start()
    ctl.notify = lambda text, error=False: messages.append((text, error))

    # a test run never points at the real desktop
    assert Path(ctl.backup_settings()["folder"]) == Path(os.environ["KEEPENGINE_HOME"]) / "Archief"
    # no Archief folder on this PC: off by itself (that's your dad's case)
    assert not Path(ctl.backup_settings()["folder"]).exists()
    assert ctl.backup_settings()["enabled"] is False
    ctl.auto_backup(); assert not list(archief.iterdir())

    # pointed at the Archief folder: backs up straight away
    ctl.store.settings["xml_backup"] = {"folder": str(archief)}
    assert ctl.backup_settings()["enabled"] is True          # folder exists -> on
    for t in ("Een", "Twee"):
        n = Note(title=t, on_desktop=(t == "Een")); ctl.store.notes[n.id] = n
    ctl.auto_backup()
    files = X.backups_in(archief)
    assert len(files) == 1 and ctl.backup_settings()["last"].startswith(X.today())
    before = files[0].read_bytes()
    ctl.auto_backup()                                        # already done today: nothing new
    assert files[0].read_bytes() == before
    n_before = len(ctl.store.notes)

    # the folder disappears (Drive gone): one warning, then quiet retries, then it recovers
    archief.rename(archief.with_name("weg"))
    ctl.store.settings["xml_backup"]["last"] = ""
    ctl.auto_backup(); ctl.auto_backup()
    assert ctl._backup_failed and len([m for m in messages if m[1]]) == 1, messages
    archief.with_name("weg").rename(archief)
    ctl.auto_backup()
    assert not ctl._backup_failed and messages[-1] == ("Backups work again.", False)

    # change things, then restore the morning's backup
    for n in list(ctl.store.notes.values()):
        n.title = "CHANGED"
    extra = Note(title="Nieuw"); ctl.store.notes[extra.id] = extra
    ctl._open_window(extra)
    files = X.backups_in(archief)
    assert ctl.restore_backup(str(files[-1]), ask=False)
    assert len(ctl.store.notes) == n_before and extra.id not in ctl.store.notes
    assert sorted(n.title for n in ctl.store.notes.values() if n.title in ("Een", "Twee")) == ["Een", "Twee"]
    assert extra.id not in ctl.windows
    assert set(ctl.windows) == {n.id for n in ctl.store.notes.values() if n.on_desktop}
    safety = [p for p in archief.iterdir() if p.name.startswith("UnderlayNotes-before-restore-")]
    assert len(safety) == 1 and extra.id in X.read(safety[0]).notes     # the way back is there
    # and the restore is saved for real
    from keep_engine.storage import Store
    s2 = Store(ctl.store.path); s2.load()
    assert set(s2.notes) == set(ctl.store.notes)

    # a broken file can't be restored, and nothing changes
    bad = archief / "kapot.xml"; bad.write_text("<keepengine-backup format='1' notes='5'>")
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.exec = lambda self: 0
    ids = set(ctl.store.notes)
    assert not ctl.restore_backup(str(bad), ask=False) and set(ctl.store.notes) == ids

    # tray menu
    names = [a.text() for a in ctl.tray.contextMenu().actions()]
    assert "Backup" in names
    ctl._sync_tray_menu()
    assert ctl.backup_toggle.isChecked() and ctl.backup_status_action.text().startswith("Last backup: ")

    # quitting writes today's file with the state you quit with
    q = Note(title="Bij afsluiten"); ctl.store.notes[q.id] = q
    ctl.quit_app()
    assert q.id in X.read(archief / X.file_name(X.today())).notes
    print("ok", flush=True)
""")


def test_backups_in_the_app(tmp_path):
    archief = tmp_path / "Desktop-elders" / "Archief"
    archief.mkdir(parents=True)
    script = tmp_path / "run_backup.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root, str(archief)], env=env, capture_output=True, timeout=90)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-3000:]
