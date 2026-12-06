"""The first start after moving over from Keep Engine, in the real app: settings filled in from
the old exe, the calendar chosen from settings (no separate Google exe any more), the one-time
language question, and switching calendars from the tray."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.pop("KEEPENGINE_CALENDAR", None); os.environ.pop("UNDERLAY_CALENDAR", None)
    sys.path.insert(0, sys.argv[1])
    case = sys.argv[2]
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import i18n
    from keep_engine import app as A
    from keep_engine.migrate import Migration
    from keep_engine.model import Note
    from keep_engine.storage import Store

    # what Keep Engine left behind
    st = Store()
    st.notes["n1"] = Note(id="n1", title="Boodschappen", on_desktop=False)
    if case == "google":
        st.settings["google"] = {"enabled": True, "client_id": "c", "client_secret": "s", "refresh_token": "r"}
    else:
        st.settings["outlook"] = {"enabled": False}
    st.save()

    asked = []
    def fake_exec(box):
        asked.append(box.text())
        for b in box.buttons():
            if b.text() == "Nederlands":
                box._clicked = b
        return 0
    QMessageBox.exec = fake_exec
    QMessageBox.clickedButton = lambda box: getattr(box, "_clicked", None)
    i18n.resolve = (lambda real: (lambda s: "en" if s == "auto" else real(s)))(i18n.resolve)   # Windows in English

    mig = {"nl": Migration(copied=True, lang="nl", calendar="outlook"),
           "google": Migration(copied=True, calendar="google"),
           "unknown": Migration(copied=True)}[case]
    ctl = A.Controller(app, migration=mig); assert ctl.start()
    s = ctl.store.settings
    if case == "nl":
        assert not asked, asked                         # known from the exe: no question
        assert s["language"] == "nl" and s["calendar_source"] == "outlook" and ctl.cal_source == "outlook"
        labels = [a.text() for a in ctl.tray.contextMenu().actions()]
        assert "Agenda synchroniseren" in labels, labels
    elif case == "google":
        assert ctl.cal_source == "google" and s["calendar_source"] == "google"
        assert asked == ["Choose your language\nKies uw taal"], asked
        assert s["language"] == "nl"
    else:
        assert ctl.cal_source == "outlook" and asked and s["language"] == "nl"
        # switching to Google from the tray: asks, saves, restarts
        restarted = []
        ctl.restart = lambda: restarted.append(1)
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        ctl.set_calendar_source("google")
        assert restarted and ctl.store.settings["calendar_source"] == "google"
        st2 = Store(); st2.load()
        assert st2.settings["calendar_source"] == "google"           # saved before restarting
        # saying no changes nothing
        restarted.clear(); ctl.store.settings["calendar_source"] = "outlook"
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Cancel)
        ctl.set_calendar_source("google")
        assert not restarted and ctl.store.settings["calendar_source"] == "outlook"
    assert "n1" in ctl.store.notes
    ctl.quit_app()
    print("ok", flush=True)
""")


def run_case(tmp_path, case):
    script = tmp_path / "run_migrate.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root, case], env=env, capture_output=True, timeout=60)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-2000:]


def test_dutch_exe(tmp_path):
    run_case(tmp_path, "nl")


def test_google_exe(tmp_path):
    run_case(tmp_path, "google")


def test_unknown_exe_asks_language_and_switch_calendar(tmp_path):
    run_case(tmp_path, "unknown")
