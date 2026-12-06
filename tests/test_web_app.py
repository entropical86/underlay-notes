"""Microsoft and calendar-link sync in the running app: tray menu, settings windows, a sync
through the real worker thread against the fakes from test_graph_sync / test_ics_sync."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.pop("KEEPENGINE_CALENDAR", None); os.environ.pop("UNDERLAY_CALENDAR", None)
    root = sys.argv[1]; case = sys.argv[2]
    sys.path.insert(0, root); sys.path.insert(0, os.path.join(root, "tests"))
    from datetime import timedelta
    import urllib.request
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    home = os.environ["KEEPENGINE_HOME"]
    import test_graph_sync as TG, test_ics_sync as TI
    os.environ["KEEPENGINE_HOME"] = home
    from keep_engine.storage import Store
    warnings = []
    QMessageBox.warning = staticmethod(lambda *a, **k: warnings.append(a[2] if len(a) > 2 else a))
    QMessageBox.information = staticmethod(lambda *a, **k: None)

    st = Store()
    if case == "microsoft":
        fake = TG.FakeGraph(); fake.rotate = True
        fake.add("cal-main", "Kapper", TG.NOW + timedelta(days=1))
        st.settings["calendar_source"] = "microsoft"
        st.settings["microsoft"] = {"client_id": TG.CLIENT, "refresh_token": "RT", "account": "me@outlook.example"}
    else:
        fake = TI.FakeWeb(TI.ics(TI.EVENTS.replace("2026-12", "x")))
        st.settings["calendar_source"] = "ics"
    st.save()
    urllib.request.urlopen = fake

    from keep_engine.app import Controller
    ctl = Controller(app); assert ctl.start()
    cal = next(a.menu() for a in ctl.tray.contextMenu().actions() if a.text() == "Calendar sync")
    ctl._sync_tray_menu()
    texts = [a.text() for a in cal.actions()]
    ticks = {a.text(): a.isChecked() for a in cal.actions() if a.isCheckable()}

    def wait_sync():
        import time
        for _ in range(600):           # (time.sleep lets the worker thread run; QTest.qWait may not)
            app.processEvents()
            time.sleep(0.025)
            if ctl.sync_worker is None:
                return
        raise AssertionError("sync didn't finish")

    if case == "microsoft":
        assert ticks["Outlook.com / Microsoft 365"] and "Sync with Outlook.com / Microsoft 365" in ticks, ticks
        assert "Calendar settings…" in texts
        ctl.show_calendar_dialog(); d = ctl.web_dialog
        assert d.account_lbl.text() == "me@outlook.example" and d.sign_btn.text() == "Sign out"
        d.enabled.setChecked(True); d.accept()                    # turning it on syncs right away
        wait_sync()
        s = ctl.web_settings("microsoft")
        assert s["enabled"] and s["last_error"] == "" and s["last_sync"] > 0, s
        assert s["refresh_token"] == "RT2"                         # Microsoft's new token was kept
        assert any(n.title == "Kapper" for n in ctl.store.notes.values())
        ctl._sync_tray_menu()
        assert ctl.outlook_status_action.text().startswith("Last synced at")
        # deleting a linked note asks whether to delete it in the calendar too
        n = next(n for n in ctl.store.notes.values() if n.title == "Kapper")
        ctl._ask_delete_in_web = lambda count: True
        ctl.delete_note(n.id, ask=False)
        assert ctl.store.settings["microsoft"]["tombstones"][0]["action"] == "delete"
        ctl.sync_calendar(manual=True); wait_sync()
        assert not any(e["subject"] == "Kapper" for e in fake.events.values())
    else:
        assert ticks["Proton or another calendar link (view only)"], ticks
        ctl._sync_tray_menu()
        assert ctl.outlook_status_action.text() == "No calendar link yet"
        ctl.show_calendar_dialog(); d = ctl.web_dialog
        d.url.setText("calendar.proton.me/not-a-link"); d.enabled.setChecked(True)
        d.accept()
        assert d.isVisible() and warnings, "a bad link must not be accepted"
        d.url.setText("webcal://calendar.proton.me/api/calendar/v1/url/abc/calendar.ics?CacheKey=x")
        d.accept()
        assert not d.isVisible()
        wait_sync()
        s = ctl.web_settings("ics")
        assert s["url"].startswith("https://calendar.proton.me/") and s["enabled"] and s["last_error"] == "", s
        assert fake.calls and fake.calls[-1] == s["url"]
        assert ctl.calendar_settings() == s
        calls = len(fake.calls)
        ctl.sync_calendar(auto=True)                      # fetched just now: not again for half an hour
        assert ctl.sync_worker is None and len(fake.calls) == calls
        ctl.sync_calendar(manual=True); wait_sync()       # but Sync now always fetches
        assert len(fake.calls) == calls + 1
        # deleting a note that came from a link never asks and never touches the calendar
        n = next(iter(ctl.store.notes.values()), None)
        if n is not None:
            assert ctl._ask_delete_in_calendar(1) is False
    ctl.quit_app()
    print("ok", flush=True)
""")


def run_case(tmp_path, case):
    script = tmp_path / "run_web.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root, case], env=env, capture_output=True, timeout=90)
    out = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-3000:]


def test_microsoft_in_the_app(tmp_path):
    run_case(tmp_path, "microsoft")


def test_calendar_link_in_the_app(tmp_path):
    run_case(tmp_path, "ics")
