"""Regression test: tray 'Quit' must really exit (Qt 6 cancels quit if a window refuses to close)."""
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine.app import Controller
    ctl = Controller(app); assert ctl.start()
    note = next(iter(ctl.windows.values()))

    def alt_f4_then_quit():
        note.close()                       # like Alt+F4 on a focused note
        assert note.isVisible(), "Alt+F4 must not close a note"
        note.note.text = "saved on quit"
        ctl.schedule_save()                # pending save, Quit must flush it
        next(a for a in ctl.tray.contextMenu().actions() if a.text() == "Quit").trigger()

    QTimer.singleShot(300, alt_f4_then_quit)
    QTimer.singleShot(5000, lambda: os._exit(3))
    sys.exit(app.exec())
""")


def test_tray_quit_exits_and_saves(tmp_path):
    script = tmp_path / "run_quit.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=30)
    assert r.returncode == 0, f"app did not exit after Quit (rc={r.returncode}): {r.stderr.decode()[-500:]}"
    sys.path.insert(0, root)
    os.environ["KEEPENGINE_HOME"] = str(tmp_path / "home")
    from keep_engine.storage import Store
    s = Store(tmp_path / "home" / "notes.dat")
    s.load()
    assert any(n.text == "saved on quit" for n in s.notes.values())
