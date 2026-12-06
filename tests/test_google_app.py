"""The Google build end to end in the app: tray menu, settings window, a sync through the
real worker thread against the fake Google from test_google_sync."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["KEEPENGINE_CALENDAR"] = "google"
    sys.path.insert(0, sys.argv[1]); sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
    from datetime import timedelta
    import urllib.request
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    home = os.environ["KEEPENGINE_HOME"]
    from test_google_sync import FakeGoogle, NOW, SIGNED
    os.environ["KEEPENGINE_HOME"] = home     # that module points it at a shared test folder
    fake = FakeGoogle()
    urllib.request.urlopen = fake            # the app's only way out goes to the fake
    from keep_engine.app import Controller
    from keep_engine import reminders as R
    from keep_engine.model import Note
    ctl = Controller(app); assert ctl.start()
    assert ctl.cal_source == "google"
    cal = next(a.menu() for a in ctl.tray.contextMenu().actions() if a.text() == "Calendar sync")
    ctl._sync_tray_menu()
    ticks = {a.text(): a.isChecked() for a in cal.actions() if a.isCheckable()}
    assert ticks == {"Outlook (the Office program)": False, "Google Calendar": True,
                     "Outlook.com / Microsoft 365": False, "Proton or another calendar link (view only)": False,
                     "Sync with Google Calendar": False}, ticks
    assert "Google Calendar settings…" in [a.text() for a in cal.actions()]
    ctl._sync_tray_menu()
    assert ctl.outlook_status_action.text() == "Not signed in to Google", ctl.outlook_status_action.text()

    # settings window before signing in: sign-in needs the client file first
    ctl.show_calendar_dialog(); d = ctl.google_dialog
    assert not d.sign_btn.isEnabled() and not d.enabled.isEnabled()
    d.accept()

    # pretend he chose the client file and signed in
    ctl.store.settings["google"] = {k: v for k, v in SIGNED.items() if k != "enabled"}
    fake.add("me@gmail.com", "Haircut", NOW + timedelta(days=1))
    n = Note(title="Dentist", on_desktop=False, reminder=R.make(NOW + timedelta(days=2)))
    ctl.store.notes[n.id] = n
    ctl.set_google_settings(enabled=True)      # turning it on syncs at once
    for _ in range(100):
        QTest.qWait(50)
        if ctl.sync_worker is None and ctl.google_settings()["last_sync"]:
            break
    st = ctl.google_settings()
    assert st["last_sync"] and not st["last_error"], st["last_error"]
    titles = sorted(x.title for x in ctl.store.notes.values())
    assert "Haircut" in titles, titles
    assert n.reminder.link_source == "google" and n.reminder.outlook_gid
    assert any(e["summary"] == "Dentist" for e in fake.events["me@gmail.com"].values())

    # library filter and reminder window speak Google
    ctl.show_library()
    assert ctl.library.filter.itemText(6) == "Google Calendar appointments"
    from keep_engine.reminder_ui import ReminderDialog
    dlg = ReminderDialog(n, ctl)
    assert "Google" in dlg.outlook_lbl.text()

    # settings window when signed in shows the account
    ctl.show_calendar_dialog(); d = ctl.google_dialog
    assert d.account_lbl.text() == "me@gmail.com" and d.sign_btn.text() == "Sign out"
    d.accept()
    ctl.quit_app()
    print("ok", flush=True)
""")


def test_google_build(tmp_path):
    script = tmp_path / "run_google_app.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=90)
    out = r.stdout.decode() + r.stderr.decode()
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-2500:]
