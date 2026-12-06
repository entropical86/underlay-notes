"""Long notes reopen where they were scrolled to; scrolled to the end, they stay at the end when
text is added; the jump buttons show on hover only when there is somewhere to jump to."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine.app import Controller
    from keep_engine.model import Note, ChecklistItem, Geometry
    from keep_engine.storage import Store

    LONG = "\n".join(f"line {i:04d} " + "word " * (i % 7) for i in range(600))
    st = Store()
    st.notes["log"] = Note(id="log", title="Chat log", text=LONG, geometry=Geometry(100, 100, 300, 260))
    st.notes["short"] = Note(id="short", title="Short", text="hi", geometry=Geometry(500, 100, 300, 260))
    st.notes["list"] = Note(id="list", title="List", is_checklist=True,
                            checklist=[ChecklistItem(f"item {i}") for i in range(80)],
                            geometry=Geometry(100, 450, 300, 260))
    st.settings["calendar_source"] = "outlook"
    st.save()

    def settle(ms=100):
        QTest.qWait(ms)

    def top_line(w):
        c = w.text_edit.cursorForPosition(w.text_edit.viewport().rect().topLeft() + __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(4, 4))
        return c.block().text().split()[1]

    ctl = Controller(app); assert ctl.start()
    settle()
    w = ctl.windows["log"]
    assert w._view_ready
    sb = w.text_edit.verticalScrollBar()
    assert sb.value() == 0 and sb.maximum() > 0                 # never scrolled: opens at the top

    # jump buttons: only on hover, only where there's somewhere to go
    assert not w.jump_top.isVisible() and not w.jump_end.isVisible()
    w._hover = True; w._update_jump()
    assert not w.jump_top.isVisible() and w.jump_end.isVisible()
    s = ctl.windows["short"]; s._hover = True; s._update_jump()
    assert not s.jump_top.isVisible() and not s.jump_end.isVisible()   # nothing to scroll

    # scroll to the middle: remembered a moment later, without counting as an edit
    edited = w.note.edited
    sb.setValue(sb.maximum() // 2)
    settle(1000)
    assert w.note.view_top > 0 and not w.note.view_bottom
    assert w.note.edited == edited
    mid = top_line(w)
    assert w.jump_top.isVisible() and w.jump_end.isVisible()

    # the list remembers its first visible item
    l = ctl.windows["list"]; lsb = l.list_area.verticalScrollBar()
    assert lsb.maximum() > 0
    lsb.setValue(lsb.maximum() // 2); settle(1000)
    list_top = l.note.view_top
    assert list_top > 0

    ctl.quit_app()
    QTest.qWait(50)

    # start again: same spots
    st2 = Store(); st2.load()
    assert st2.notes["log"].view_top == w.note.view_top
    ctl = Controller(app); assert ctl.start()
    settle()
    w = ctl.windows["log"]
    assert top_line(w) == mid, (top_line(w), mid)
    l = ctl.windows["list"]
    rows = l._rows()
    assert abs(l.list_area.verticalScrollBar().value() - rows[list_top].y()) <= 1

    # to the end with the jump button: reopens at the end, and stays there when text is added
    w.jump_end.click(); settle(1000)
    assert w.note.view_bottom
    assert w.text_edit.textCursor().atEnd()
    w.note.text += "\n" + "\n".join(f"new {i}" for i in range(50))      # like a sync bringing more text
    w.load_from_note(); settle()
    sb = w.text_edit.verticalScrollBar()
    assert sb.value() == sb.maximum(), (sb.value(), sb.maximum())
    # typing at the end keeps it at the end
    w.text_edit.setFocus(); w.text_edit.moveCursor(w.text_edit.textCursor().MoveOperation.End)
    from PySide6.QtCore import Qt
    QTest.keyClick(w.text_edit, Qt.Key_Return); QTest.keyClicks(w.text_edit, "hello there")
    settle()
    assert sb.value() == sb.maximum()
    ctl.quit_app(); QTest.qWait(50)

    ctl = Controller(app); assert ctl.start()
    settle()
    w = ctl.windows["log"]; sb = w.text_edit.verticalScrollBar()
    assert w.note.view_bottom and sb.value() == sb.maximum() and sb.maximum() > 0
    assert w.text_edit.toPlainText().endswith("hello there")

    # scrolling up a bit lets go of the end
    sb.setValue(sb.maximum() - 20); settle(1000)
    assert not w.note.view_bottom
    # something new in the note (like the next Bible story): back to the top
    mid_value = sb.value()
    w.load_from_note(keep_view=False); settle()
    assert sb.value() == 0 and w.note.view_top == -1 and not w.note.view_bottom
    sb.setValue(mid_value); settle(1000)
    # and the backup check still passes with the view saved in it
    from keep_engine import xml_backup as X
    from pathlib import Path
    folder = Path(os.environ["KEEPENGINE_HOME"]) / "Archief"; folder.mkdir()
    p = X.write(folder, list(ctl.store.notes.values()), ctl.store.settings, ctl.store.get_image, "2.0.0")
    assert X.read(p).notes["log"].view_top == w.note.view_top
    ctl.quit_app()
    print("ok", flush=True)
""")


def test_scroll_memory(tmp_path):
    script = tmp_path / "run_scroll.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    env.pop("KEEPENGINE_CALENDAR", None)
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=90)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-2500:]
