"""Notes snap into line with other notes and the screen edges while dragged or resized."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from keep_engine import snapping as S

SCREEN = (0, 0, 1920, 1040)        # work area: a 1080p screen without its taskbar
GAP, DIST = 10, 12


def test_defaults_and_limits():
    assert S.normalize(None) == {"enabled": True, "gap": 10, "distance": 12}
    s = S.normalize({"enabled": False, "gap": 999, "distance": 1, "junk": 3})
    assert s == {"enabled": False, "gap": S.GAP_MAX, "distance": S.DIST_MIN}
    assert S.normalize({"gap": "wide"})["gap"] == 10      # wrong type: default


def test_free_space_does_not_snap():
    assert S.snap_move((500, 400, 200, 150), [], [SCREEN], GAP, DIST) == (500, 400)


def test_screen_edges_keep_the_gap():
    assert S.snap_move((4, 3, 200, 150), [], [SCREEN], GAP, DIST) == (10, 10)
    assert S.snap_move((1715, 885, 200, 150), [], [SCREEN], GAP, DIST) == (1920 - 10 - 200, 1040 - 10 - 150)


def test_next_to_a_note_with_gap_and_tops_lined_up():
    other = (500, 300, 200, 150)
    # dragged close to its right side, a little lower: lands a gap away, tops level
    assert S.snap_move((715, 306, 180, 120), [other], [SCREEN], GAP, DIST) == (710, 300)
    # close to its left side, bottoms nearly level: bottoms line up
    assert S.snap_move((115, 335, 380, 120), [other], [SCREEN], GAP, DIST) == (110, 330)


def test_below_a_note_with_sides_lined_up():
    other = (500, 300, 200, 150)
    assert S.snap_move((506, 455, 200, 100), [other], [SCREEN], GAP, DIST) == (500, 460)
    # right sides line up when the widths differ
    assert S.snap_move((592, 466, 100, 100), [other], [SCREEN], GAP, DIST) == (600, 460)


def test_far_away_notes_are_ignored():
    other = (500, 300, 200, 150)
    # level with it but 300 px to the right: no pull towards it
    assert S.snap_move((1000, 306, 180, 120), [other], [SCREEN], GAP, DIST) == (1000, 306)
    # in a different column far below: its left side doesn't pull
    assert S.snap_move((505, 900, 100, 50), [other], [SCREEN], GAP, DIST) == (505, 900)


def test_nearest_target_wins():
    a, b = (500, 300, 200, 150), (500, 600, 200, 150)
    # exactly between the two notes vertically, nearer the top one's gap line
    x, y = S.snap_move((500, 462, 200, 125), [a, b], [SCREEN], GAP, DIST)
    assert (x, y) == (500, 460)


def test_two_monitors_each_have_edges():
    left, right = (0, 0, 1920, 1040), (1920, 0, 2560, 1400)
    assert S.snap_move((1925, 50, 200, 150), [], [left, right], GAP, DIST) == (1930, 50)
    assert S.snap_move((3000, 1235, 200, 150), [], [left, right], GAP, DIST) == (3000, 1400 - 10 - 150)


def test_resize_stops_a_gap_short_and_lines_up():
    other = (800, 300, 200, 300)
    # right edge dragged near the neighbour: stops a gap short; bottom lines up with its bottom
    assert S.snap_resize((500, 300, 293, 296), [other], [SCREEN], GAP, DIST, 170, 120) == (290, 300)
    # bottom edge near the screen bottom
    assert S.snap_resize((100, 700, 300, 325), [], [SCREEN], GAP, DIST, 170, 120) == (300, 330)
    # never below the minimum size
    w, h = S.snap_resize((500, 300, 172, 121), [(675, 300, 100, 100)], [SCREEN], GAP, DIST, 170, 120)
    assert w >= 170 and h >= 120


SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
    from PySide6.QtGui import QGuiApplication, QMouseEvent
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import winlayer
    winlayer.REPORTS_MOVES = True
    from keep_engine.app import Controller
    from keep_engine.model import Geometry, Note
    ctl = Controller(app); assert ctl.start()
    assert ctl.snap["enabled"]
    area = QGuiApplication.primaryScreen().availableGeometry()

    a = next(iter(ctl.windows.values()))
    a.place_card(QRect(area.x() + 100, area.y() + 100, 200, 160), save=True)
    n = Note(geometry=Geometry(area.x() + 500, area.y() + 400, 180, 140))
    ctl.store.notes[n.id] = n
    b = ctl._open_window(n)
    app.processEvents()

    def drag(widget, local, dx, dy, mods=Qt.NoModifier):
        g0 = widget.mapToGlobal(local)
        def send(tp, g, btn, btns):
            QApplication.sendEvent(widget, QMouseEvent(tp, QPointF(widget.mapFromGlobal(g)), QPointF(g), btn, btns, mods))
        send(QEvent.MouseButtonPress, g0, Qt.LeftButton, Qt.LeftButton)
        steps = 8
        for i in range(1, steps + 1):
            send(QEvent.MouseMove, g0 + QPoint(dx * i // steps, dy * i // steps), Qt.NoButton, Qt.LeftButton)
        send(QEvent.MouseButtonRelease, g0 + QPoint(dx, dy), Qt.LeftButton, Qt.NoButton)
        app.processEvents()

    # drag B by the empty footer strip until it is almost beside A: it lands a gap away, tops level
    ra = a.card_rect()
    rb = b.card_rect()
    want_x, want_y = ra.x() + ra.width() + 10, ra.y()
    drag(b.foot, QPoint(40, b.foot.height() // 2), want_x + 5 - rb.x(), want_y + 4 - rb.y())
    assert b.card_rect().topLeft() == QPoint(want_x, want_y), (b.card_rect(), want_x, want_y)
    assert b.saved_rect() == b.card_rect() and not b.user_moving

    # the same with Alt held: no snapping, the note goes exactly where the mouse put it
    before = b.card_rect().topLeft()
    drag(b.header, QPoint(b.header.width() - 40, 6), 7, 5, Qt.AltModifier)
    assert b.card_rect().topLeft() == before + QPoint(7, 5), b.card_rect()

    # snapping switched off: no pull either
    ctl.set_snap(enabled=False)
    before = b.card_rect().topLeft()
    drag(b.header, QPoint(b.header.width() - 40, 6), -9, -6)
    assert b.card_rect().topLeft() == before + QPoint(-9, -6)
    ctl.set_snap(enabled=True)
    assert ctl.store.settings["snap"]["enabled"] is True

    # resizing with the corner grip: the bottom lines up with A's bottom
    b.place_card(QRect(ra.x() + ra.width() + 10, ra.y(), 180, 140), save=True)
    g = b.grip
    drag(g, QPoint(8, 8), 6, ra.height() - 140 - 4)
    assert b.card_rect().height() == ra.height(), b.card_rect()
    assert b.saved_rect() == b.card_rect() and not b.user_moving

    # locked: nothing moves
    ctl.set_locked(True)
    before = b.card_rect()
    drag(b.foot, QPoint(40, b.foot.height() // 2), 60, 60)
    drag(g, QPoint(8, 8), 60, 60)
    assert b.card_rect() == before
    ctl.set_locked(False)

    # tray toggle follows the setting
    act = next(x for x in ctl.tray.contextMenu().actions() if x.text() == "Snap to other notes and screen edges")
    ctl._sync_tray_menu(); assert act.isChecked()
    act.trigger(); assert not ctl.snap["enabled"]
    ctl.quit_app()
    print("ok", flush=True)
""")


def test_snapping_in_the_app(tmp_path):
    script = tmp_path / "run_snap.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=60)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-2000:]
