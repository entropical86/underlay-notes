"""Ctrl+F searches inside a note: highlights, counter, next/previous, Esc, checklists, Dutch."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine.app import Controller
    from keep_engine import note_search
    ctl = Controller(app); assert ctl.start()
    w = next(iter(ctl.windows.values()))
    w.show(); w.activateWindow(); QTest.qWaitForWindowActive(w)

    # a very long chat
    lines = []
    for i in range(3000):
        lines.append(f"[{i:04d}] Nicky: hallo daar" if i % 3 == 0 else f"[{i:04d}] Papa: ok")
    lines[2500] = "[2500] Papa: de MeshCore node werkt"
    w.text_edit.setPlainText("\n".join(lines)); app.processEvents()
    saved_text = w.note.text
    bar = w.find_bar
    assert not bar.isVisible()

    # Ctrl+F opens the bar with the field focused
    w.text_edit.setFocus(); c = w.text_edit.textCursor(); c.setPosition(0); w.text_edit.setTextCursor(c)
    QTest.keyClick(w.text_edit, Qt.Key_F, Qt.ControlModifier); app.processEvents()
    assert bar.isVisible(), "Ctrl+F must open the search bar"
    assert bar.field.hasFocus()

    # typing searches (case doesn't matter), the first match is current, the note scrolls there
    QTest.keyClicks(bar.field, "meshcore"); QTest.qWait(300)
    assert len(bar.hits) == 1 and bar.index == 0, (len(bar.hits), bar.index)
    assert bar.count.text() == "1/1", bar.count.text()
    assert w.text_edit.textCursor().blockNumber() == 2500
    assert w.text_edit.verticalScrollBar().value() > 1000, "must scroll to the match"
    assert len(w.text_edit.extraSelections()) == 1

    # many matches, Enter / Shift+Enter / F3 / arrows walk through them, wrapping around
    bar.field.selectAll(); QTest.keyClicks(bar.field, "HALLO"); QTest.qWait(300)
    assert len(bar.hits) == 1000, len(bar.hits)
    # a new word starts from where you were (line 2500), not from the top
    blk = lambda: w.text_edit.document().findBlock(bar.hits[bar.index].start).blockNumber()
    assert blk() == 2502, blk()
    i0 = bar.index
    assert bar.count.text() == f"{i0 + 1}/1000"
    QTest.keyClick(bar.field, Qt.Key_Return); assert bar.index == i0 + 1
    QTest.keyClick(bar.field, Qt.Key_Down); assert bar.index == i0 + 2
    QTest.keyClick(bar.field, Qt.Key_F3); assert bar.index == i0 + 3
    QTest.keyClick(bar.field, Qt.Key_Return, Qt.ShiftModifier); assert bar.index == i0 + 2
    QTest.keyClick(bar.field, Qt.Key_Up); assert bar.index == i0 + 1
    bar.index = 1
    QTest.keyClick(bar.field, Qt.Key_Up); QTest.keyClick(bar.field, Qt.Key_Up)
    assert bar.index == 999 and bar.count.text() == "1000/1000", "previous from the first wraps to the last"
    QTest.keyClick(bar.field, Qt.Key_Return); assert bar.index == 0, "next from the last wraps to the first"
    assert len(w.text_edit.extraSelections()) == 1000

    # nothing found
    bar.field.selectAll(); QTest.keyClicks(bar.field, "xyzzy"); QTest.qWait(300)
    assert bar.hits == [] and bar.count.text() == "No results"
    assert bar.field.property("miss") is True
    assert not bar.next_btn.isEnabled()

    # Esc closes, removes the marks, the cursor stays on the last match
    bar.field.selectAll(); QTest.keyClicks(bar.field, "meshcore"); QTest.qWait(300)
    QTest.keyClick(bar.field, Qt.Key_Escape); app.processEvents()
    assert not bar.isVisible()
    assert w.text_edit.extraSelections() == []
    assert w.text_edit.hasFocus()
    assert w.text_edit.textCursor().selectedText().lower() == "meshcore"

    # searching never changes the note
    assert w.note.text == saved_text

    # selected text is put in the field when you press Ctrl+F; Esc in the text also closes
    QTest.keyClick(w.text_edit, Qt.Key_F, Qt.ControlModifier); app.processEvents()
    assert bar.field.text().lower() == "meshcore" and len(bar.hits) == 1
    w.text_edit.setFocus(); QTest.keyClick(w.text_edit, Qt.Key_Escape); app.processEvents()
    assert not bar.isVisible(), "Esc in the note text must close the bar too"

    # editing the text while the bar is open: matches are updated
    QTest.keyClick(w.text_edit, Qt.Key_F, Qt.ControlModifier)
    bar.field.selectAll(); QTest.keyClicks(bar.field, "werkt"); QTest.qWait(300)
    assert len(bar.hits) == 1
    w.text_edit.appendPlainText("en de tweede werkt ook"); QTest.qWait(400)
    assert len(bar.hits) == 2, len(bar.hits)
    bar.close_bar()

    # checklists: matching items light up, the current one stronger
    w.to_checklist(); app.processEvents()
    QTest.keyClick(w, Qt.Key_F, Qt.ControlModifier); app.processEvents()
    assert bar.isVisible()
    bar.field.selectAll(); QTest.keyClicks(bar.field, "werkt"); QTest.qWait(300)
    assert len(bar.hits) == 2, len(bar.hits)
    states = [r.edit.property("hit") for r in w._rows() if r.edit.property("hit")]
    assert sorted(states) == ["current", "hit"], states
    QTest.keyClick(bar.field, Qt.Key_Return)
    assert bar.count.text() == "2/2"
    QTest.keyClick(bar.field, Qt.Key_Escape); app.processEvents()
    assert not any(r.edit.property("hit") for r in w._rows())
    assert w.focusWidget() is not None and w.focusWidget().selectedText().lower() == "werkt"

    # the note menu has the search too
    assert note_search.find_all("Aa aA aa", "AA") == [(0, 2), (3, 2), (6, 2)]
    print("OK", flush=True)
    os._exit(0)
""")


def test_search_in_note(tmp_path):
    script = tmp_path / "run_search.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=120)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "OK" in out, out[-3000:]


def test_dutch_search_bar():
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.instance() or QGuiApplication([])
    from keep_engine import i18n
    i18n.set_language("nl")
    try:
        assert i18n._("Search in note") == "Zoeken in notitie"
        assert i18n._("No results") == "Geen resultaten"
    finally:
        i18n.set_language("en")
