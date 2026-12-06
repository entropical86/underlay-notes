import io
import json
import os
import struct
import zipfile
import zlib
from pathlib import Path

import pytest

import tempfile
os.environ["KEEPENGINE_HOME"] = os.path.join(tempfile.gettempdir(), "keepengine-test-home")

from keep_engine import keep_import as ki  # noqa: E402
from keep_engine.storage import Store  # noqa: E402


def _png() -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def note(title, created, **kw):
    d = {"title": title, "textContent": kw.pop("text", "hello"), "color": kw.pop("color", "DEFAULT"),
         "isTrashed": False, "isPinned": False, "isArchived": False,
         "createdTimestampUsec": created, "userEditedTimestampUsec": created + 5}
    d.update(kw)
    return json.dumps(d).encode()


def make_zip(tmp_path, extra=None) -> Path:
    p = tmp_path / "takeout.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Takeout/Keep/Shopping.json", note(
            "Shopping", 1_600_000_000_000_000, text="", isPinned=True, color="GREEN",
            listContent=[{"text": "milk", "isChecked": True}, {"text": "eggs", "isChecked": False}],
            labels=[{"name": "home"}], attachments=[{"filePath": "pic.jpeg", "mimetype": "image/jpeg"}]))
        z.writestr("Takeout/Keep/Shopping.html", "<html>should be ignored, json wins</html>")
        z.writestr("Takeout/Keep/pic.jpg", _png())                 # wrong ext on purpose, real PNG
        z.writestr("Takeout/Keep/Old idea.json", note("Old idea", 1_500_000_000_000_000, isArchived=True))
        z.writestr("Takeout/Keep/Gone.json", note("Gone", 1_400_000_000_000_000, isTrashed=True))
        z.writestr("Takeout/Keep/Fake image.json", note(
            "Fake image", 1_300_000_000_000_000, color="DARK_BLUE",
            attachments=[{"filePath": "evil.png"}, {"filePath": "../../outside.png"}]))
        z.writestr("Takeout/Keep/evil.png", b"MZ\x90\x00 this is an exe")
        z.writestr("Takeout/Keep/Html only.html",
                   '<html><body><div class="note PURPLE"><div class="title">Html &amp; only</div>'
                   '<div class="content">line one<br>line <b>two</b><script>alert(1)</script></div>'
                   '<ul class="list"><li class="listitem checked"><span class="bullet">&#9745;</span>'
                   '<span class="text">done thing</span></li></ul>'
                   '<div class="labels"><span class="label"><span class="label-name">work</span></span></div>'
                   '</div></body></html>')
        z.writestr("Takeout/Keep/broken.json", b"{not json")
        z.writestr("Takeout/Keep/Labels.txt", "home\nwork\n")
        z.writestr("../escape.json", note("Escape", 1))
        z.writestr("C:/Windows/evil.json", note("Drive", 2))
        if extra:
            for k, v in extra.items():
                z.writestr(k, v)
    return p


def run_import(path, store, include_archived=False):
    src = ki.open_source(path)
    res = ki.scan(src)
    summary = ki.apply(res, src, store.source_keys(), Store.put_image,
                       lambda n: store.notes.__setitem__(n.id, n), include_archived)
    src.close()
    return res, summary


def test_full_import(tmp_path):
    store = Store(tmp_path / "notes.dat")
    res, s = run_import(make_zip(tmp_path), store)
    titles = sorted(n.title for n in store.notes.values())
    assert titles == ["Fake image", "Html & only", "Shopping"]
    assert res.archived_count == 1
    assert s.trashed == 1 and s.archived_skipped == 1
    assert s.rejected_names == 2
    assert len(s.failed) == 1 and s.failed[0][0].endswith("broken.json")
    shop = next(n for n in store.notes.values() if n.title == "Shopping")
    assert shop.is_checklist and [(i.text, i.checked) for i in shop.checklist] == [("milk", True), ("eggs", False)]
    assert shop.color == "GREEN" and shop.pinned and shop.on_desktop and shop.labels == ["home"]
    assert len(shop.images) == 1 and shop.images[0].endswith(".png")
    assert Store.get_image(shop.images[0]) == _png()
    fake = next(n for n in store.notes.values() if n.title == "Fake image")
    assert fake.images == [] and fake.color == "CERULEAN"
    assert s.images == 1 and s.images_skipped >= 2
    h = next(n for n in store.notes.values() if n.title == "Html & only")
    assert h.text == "line one\nline twoalert(1)" or "line one" in h.text
    assert "<" not in h.text
    assert h.color == "PURPLE" and h.labels == ["work"]
    assert [(i.text, i.checked) for i in h.checklist] == [("done thing", True)]
    assert abs(shop.created - 1_600_000_000) < 1


def test_no_duplicates_on_second_run(tmp_path):
    store = Store(tmp_path / "notes.dat")
    z = make_zip(tmp_path)
    run_import(z, store)
    n1 = len(store.notes)
    _, s2 = run_import(z, store)
    assert len(store.notes) == n1
    assert s2.imported == 0 and s2.already_imported == n1


def test_archived_opt_in(tmp_path):
    store = Store(tmp_path / "notes.dat")
    _, s = run_import(make_zip(tmp_path), store, include_archived=True)
    old = next(n for n in store.notes.values() if n.title == "Old idea")
    assert old.archived and not old.on_desktop


def test_folder_import_and_symlink_skip(tmp_path):
    zp = make_zip(tmp_path)
    out = tmp_path / "unzipped"
    with zipfile.ZipFile(zp) as z:
        for info in z.infolist():
            safe = ki._safe_name(info.filename)
            if safe:
                dest = out / safe
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(info))
    secret = tmp_path / "secret.json"
    secret.write_bytes(note("Secret outside", 99))
    try:
        (out / "Takeout" / "Keep" / "link.json").symlink_to(secret)
    except OSError:
        pass  # Windows without Developer Mode can't make symlinks; the rest still runs
    store = Store(tmp_path / "notes.dat")
    _, s = run_import(out / "Takeout" / "Keep", store)
    titles = {n.title for n in store.notes.values()}
    assert "Secret outside" not in titles
    assert {"Shopping", "Fake image", "Html & only"} <= titles
    # zip and folder produce the same keys -> importing the other one adds nothing
    _, s2 = run_import(zp, store)
    assert s2.imported == 0


def test_zip_bomb_member_is_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(ki, "MAX_NOTE_FILE", 1000)
    zp = make_zip(tmp_path, extra={"Takeout/Keep/huge.json": b"{" + b" " * 50_000 + b"}"})
    store = Store(tmp_path / "notes.dat")
    res, s = run_import(zp, store)
    assert any(r == "file too large" for _, r in res.failed)


def test_not_a_zip(tmp_path):
    p = tmp_path / "x.zip"
    p.write_bytes(b"nope")
    with pytest.raises(ki.ImportError_):
        ki.open_source(p)


def test_empty_zip(tmp_path):
    p = tmp_path / "e.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("readme.txt", "hi")
    with pytest.raises(ki.ImportError_):
        ki.scan(ki.open_source(p))


def test_summary_lines(tmp_path):
    store = Store(tmp_path / "notes.dat")
    _, s = run_import(make_zip(tmp_path), store)
    text = "\n".join(s.lines())
    assert "Imported 3 note" in text and "Keep trash" in text and "archived" in text
