"""The first-start setup on a new PC: pages in the chosen language, what it saves, the example
notes, and the calendar window that opens right after. Also: people coming from Keep Engine and
test/dev folders never see it."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.pop("KEEPENGINE_CALENDAR", None)
    sys.path.insert(0, sys.argv[1])
    case = sys.argv[2]
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import setup_ui, i18n
    from keep_engine import app as A

    seen = {}
    def click_through(dlg):
        seen["first"] = dlg.next_btn.text()
        if case == "dutch_google":
            dlg.lang_box.setCurrentIndex(dlg.lang_box.findData("nl"))
            dlg.forward()                                   # -> calendar page, now in Dutch
            seen["cal_title"] = dlg.stack.currentWidget().findChildren(setup_ui.QLabel)[0].text()
            dlg.cal_group.button(setup_ui.CALENDARS.index("google")).setChecked(True)
            dlg.forward()                                   # -> choices
            dlg.bible_box.setChecked(True)
            dlg.back(); dlg.forward()                       # going back keeps the choices
            assert dlg.bible_box.isChecked()
            dlg.forward()                                   # -> tips
            seen["last"] = dlg.next_btn.text()
            dlg.forward()                                   # Start
        else:                                               # closes the window straight away
            dlg.reject()
        return 0
    setup_ui.SetupDialog.exec = click_through

    ctl = A.Controller(app); assert ctl.start()
    s = ctl.store.settings
    assert s["setup_done"]
    if case == "dutch_google":
        assert seen["first"] == "Next" and seen["cal_title"] == "Een agenda koppelen?", seen
        assert seen["last"] == "Starten", seen
        assert s["language"] == "nl" and s["calendar_source"] == "google" and ctl.cal_source == "google"
        assert s["bible"]["enabled"] is True
        titles = sorted(n.title for n in ctl.store.notes.values() if not n.source_key)
        assert titles == ["Dingen om te proberen", "Welkom bij Underlay Notes"], titles
        todo = next(n for n in ctl.store.notes.values() if n.is_checklist)
        assert len(todo.checklist) == 5 and all(n.on_desktop for n in ctl.store.notes.values())
        QTest.qWait(1600)
        assert ctl.google_dialog is not None and ctl.google_dialog.isVisible()   # sign in now
    else:
        assert s["language"] == i18n.default_setting() and s["calendar_source"] == "outlook"
        assert "enabled" not in s.get("outlook", {})
        assert len([n for n in ctl.store.notes.values() if not n.source_key]) == 2      # the defaults: examples on
    ctl.show_tips(); assert ctl._tips.isVisible()
    ctl.quit_app()
    print("ok", flush=True)
""")


def run_case(tmp_path, case, setup="1"):
    script = tmp_path / "run_setup.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"), UNDERLAY_SETUP=setup)
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root, case], env=env, capture_output=True, timeout=90)
    out = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-3000:]


def test_setup_in_dutch_with_google(tmp_path):
    run_case(tmp_path, "dutch_google")


def test_setup_closed_early_uses_the_defaults(tmp_path):
    run_case(tmp_path, "closed")


def test_who_gets_the_setup():
    from keep_engine.app import Controller
    os.environ.pop("UNDERLAY_SETUP", None)
    # tests and dev runs have their own folder: no setup, even when fresh
    assert not Controller._setup_wanted(fresh=True, moved=False)
    from keep_engine import paths
    old = paths.home_override
    paths.home_override = lambda: None
    try:
        assert Controller._setup_wanted(fresh=True, moved=False)
        assert not Controller._setup_wanted(fresh=True, moved=True)       # came from Keep Engine
        assert not Controller._setup_wanted(fresh=False, moved=False)     # notes already there
    finally:
        paths.home_override = old
