"""Notes remember where the user put them. Moves Windows makes by itself (a monitor going
to sleep) are not saved, and the notes go back once their spot is on a screen again."""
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
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import winlayer
    winlayer.REPORTS_MOVES = True          # behave like Windows: only reported user moves count
    from keep_engine.app import Controller
    ctl = Controller(app); assert ctl.start()
    w = next(iter(ctl.windows.values()))
    app.processEvents()
    home = w.saved_rect()
    assert w.card_rect() == home, (w.card_rect(), home)

    # Windows shoves the note somewhere else (monitor asleep): not saved, and put back
    w.move(w.x() + 300, w.y() + 120); app.processEvents(); QTest.qWait(500)
    assert w.saved_rect() == home, "a move by Windows must not be saved"
    assert ctl._restore_positions() == 1 and w.card_rect() == home

    # its spot is on a monitor that's gone: waits on the main screen, home is kept
    far = QRect(9000, 9000, home.width(), home.height())
    g = w.note.geometry; g.x, g.y = far.x(), far.y()
    w.place_card(far)
    ctl._restore_positions()
    assert ctl._visible(w.card_rect()), "note must be visible while its monitor is away"
    assert w.saved_rect() == far, "home spot must survive"
    g.x, g.y = home.x(), home.y()           # monitor back
    ctl._restore_positions()
    assert w.card_rect() == home

    # the user drags it: the new spot is saved when Windows reports the end of the drag
    w.move(w.x() + 50, w.y() + 40); w.position_set_by_user()
    assert w.saved_rect() == w.card_rect() != home
    home = w.saved_rect()

    # click on the title (not editing yet): starts typing, doesn't drag
    w.text_edit.setFocus(); app.processEvents()
    QTest.mouseClick(w.title_edit, Qt.LeftButton, pos=QPoint(10, 8)); app.processEvents()
    assert w.title_edit.hasFocus(), "a plain click on the title must start editing"

    # press on the title and move: the note follows the mouse and the spot is saved on release
    ctl.set_snap(enabled=False)           # exact mouse maths here; snapping has its own test
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    w.activateWindow(); QTest.qWaitForWindowActive(w); w.text_edit.setFocus(); app.processEvents()
    t = w.title_edit
    g0 = t.mapToGlobal(QPoint(12, 8)); before = w.pos()
    def mouse(tp, dx, btn, btns):
        g = g0 + QPoint(dx, dx // 2)
        QApplication.sendEvent(t, QMouseEvent(tp, QPointF(t.mapFromGlobal(g)), QPointF(g), btn, btns, Qt.NoModifier))
    mouse(QEvent.MouseButtonPress, 0, Qt.LeftButton, Qt.LeftButton)
    for dx in range(4, 84, 8):
        mouse(QEvent.MouseMove, dx, Qt.NoButton, Qt.LeftButton)
    assert w.user_moving
    mouse(QEvent.MouseButtonRelease, 76, Qt.LeftButton, Qt.NoButton)
    assert w.pos() - before == QPoint(76, 38), w.pos() - before
    assert not w.user_moving and w.saved_rect() == w.card_rect() and not t.hasFocus()
    ctl.set_snap(enabled=True)

    # a note with a reminder: the date in the title bar, its title above the text
    from datetime import datetime
    from keep_engine import reminders as R
    w.note.title = "Johan bellen"
    w.note.reminder = R.make(datetime(2026, 11, 16, 9, 5))
    w.refresh_reminder_chip()
    assert t.text() == "16/11/2026 09:05" and t.isReadOnly() and w.subject_edit.text() == "Johan bellen"
    QTest.mouseClick(t, Qt.LeftButton, pos=QPoint(10, 8))
    assert not t.hasFocus() and w.note.title == "Johan bellen"      # the date can't be typed over
    w.note.reminder = None; w.refresh_reminder_chip()
    assert t.text() == "Johan bellen" and not t.isReadOnly() and not w.subject_edit.isVisible()

    # the "add text" hint only shows while the mouse is over the note
    assert w.text_edit.placeholderText() == ""
    w._hover = True; w._update_header_visibility()
    assert w.text_edit.placeholderText() == "Click here to add text"
    w._hover = False; w._update_header_visibility()
    assert w.text_edit.placeholderText() == ""

    # lock: no dragging, no resize grip, setting saved
    ctl.set_locked(True)
    assert ctl.locked and not w.grip.isVisible() and not w.start_move()
    assert ctl.store.settings["lock_positions"] is True
    lock = next(a for a in ctl.tray.contextMenu().actions() if a.text() == "Lock note positions")
    ctl._sync_tray_menu(); assert lock.isChecked()
    ctl.set_locked(False)
    w.apply_style(); app.processEvents()
    w._hover = True; w._update_header_visibility()      # the grip only shows under the mouse
    assert w.grip.isVisible()

    # Underlay Notes' own tidy-up ("Bring notes back on screen") is saved
    ctl._gather_notes()
    assert w.saved_rect() == w.card_rect()
    ctl.quit_app()
    print("ok", flush=True)
""")


def test_positions(tmp_path):
    script = tmp_path / "run_positions.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=60)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-1500:]
