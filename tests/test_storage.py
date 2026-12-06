import os

import tempfile
os.environ["KEEPENGINE_HOME"] = os.path.join(tempfile.gettempdir(), "keepengine-test-home")

from keep_engine import paths  # noqa: E402
from keep_engine.model import ChecklistItem, Note  # noqa: E402
from keep_engine.storage import Store  # noqa: E402


def test_roundtrip(tmp_path):
    s = Store(tmp_path / "notes.dat")
    n = Note(title="T", text="body", checklist=[ChecklistItem("a", True)], is_checklist=True, color="BLUE")
    s.notes[n.id] = n
    s.settings["opacity"] = 0.8
    s.save()
    s2 = Store(tmp_path / "notes.dat")
    s2.load()
    m = s2.notes[n.id]
    assert m.title == "T" and m.checklist[0].checked and m.color == "BLUE"
    assert s2.settings["opacity"] == 0.8
    assert not (tmp_path / "notes.dat.tmp").exists()


def test_damaged_file_falls_back_to_backup(tmp_path):
    for b in paths.backups_dir().glob("notes-*.dat"):
        b.unlink()
    s = Store(tmp_path / "notes.dat")
    n = Note(title="keep me")
    s.notes[n.id] = n
    s.save()                      # first save makes a backup
    (tmp_path / "notes.dat").write_bytes(b"garbage")
    s2 = Store(tmp_path / "notes.dat")
    s2.load()
    assert s2.notes[n.id].title == "keep me"
    assert (tmp_path / "notes.damaged").exists()


def test_unknown_fields_ignored():
    n = Note.from_dict({"id": "x", "title": "a", "future_field": 1, "color": "nonsense"})
    assert n.title == "a" and n.color == "DEFAULT"
