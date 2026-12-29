"""Daily Bible story: which story when, settings, and the note in the running app."""
import os
import re
import subprocess
import sys
import textwrap
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from keep_engine import bible  # noqa: E402

T = dict(bible.DEFAULT_TIMES)


def test_120_stories_per_part_of_the_day():
    for slot in bible.SLOTS:
        stories = bible.STORIES[slot]
        assert len(stories) == 120, slot
        assert len({s.title for s in stories}) == 120
        for s in stories:
            assert s.title and s.text and s.thought, s
            assert re.search(r"\d", s.ref), s.ref
            assert len(s.text.split()) < 120, s.title


def test_no_long_dashes():
    for slot in bible.SLOTS:
        for s in bible.STORIES[slot]:
            for part in (s.title, s.ref, s.text, s.thought):
                assert "—" not in part and "–" not in part, s.title


def test_current_slot():
    d = date(2026, 12, 4)
    assert bible.current_slot(datetime(2026, 12, 4, 7, 59), T) == (date(2026, 12, 3), "evening")
    assert bible.current_slot(datetime(2026, 12, 4, 8, 0), T) == (d, "morning")
    assert bible.current_slot(datetime(2026, 12, 4, 12, 59), T) == (d, "morning")
    assert bible.current_slot(datetime(2026, 12, 4, 13, 0), T) == (d, "afternoon")
    assert bible.current_slot(datetime(2026, 12, 4, 19, 0), T) == (d, "evening")
    assert bible.current_slot(datetime(2026, 12, 4, 23, 59), T) == (d, "evening")


def test_next_change():
    assert bible.next_change(datetime(2026, 12, 4, 9, 0), T) == datetime(2026, 12, 4, 13, 0)
    assert bible.next_change(datetime(2026, 12, 4, 13, 0), T) == datetime(2026, 12, 4, 19, 0)
    assert bible.next_change(datetime(2026, 12, 4, 20, 0), T) == datetime(2026, 12, 5, 8, 0)
    assert bible.next_change(datetime(2026, 12, 4, 6, 0), T) == datetime(2026, 12, 4, 8, 0)


def test_a_new_story_every_day_for_120_days():
    start = date(2026, 12, 4)
    for slot in bible.SLOTS:
        seen = {bible.pick(date.fromordinal(start.toordinal() + i), slot).title for i in range(120)}
        assert len(seen) == 120
        assert bible.pick(start, slot, 1) == bible.pick(date(2026, 12, 5), slot)


def test_adding_stories_did_not_move_the_ones_already_shown():
    """2.1.2 had reached place 67 on 29 Dec 2026; the stories of 2.1.3 start the day after."""
    last_old = {"morning": "De vijf zussen", "afternoon": "De ezelin", "evening": "Tot hier"}
    first_new = {"morning": "Heel goed", "afternoon": "Jozef vult de schuren", "evening": "Opa Jakob zegent"}
    for slot in bible.SLOTS:
        assert bible.pick(bible.NEW_FROM, slot) == bible.STORIES[slot][60]
        assert bible.pick(date(2026, 12, 29), slot).title.startswith(last_old[slot])
        assert bible.pick(date(2026, 12, 30), slot).title == first_new[slot]


def test_no_story_twice():
    every = [s for slot in bible.SLOTS for s in bible.STORIES[slot]]
    assert len({s.title for s in every}) == len({s.ref for s in every}) == len(every) == 360


def test_settings_survive_junk():
    s = bible.normalize({"enabled": "yes", "times": {"morning": "25:00", "evening": "7"}, "offset": {"morning": "x"}},
                        default_enabled=True)
    assert s["enabled"] is True and s["times"] == bible.DEFAULT_TIMES and s["offset"]["morning"] == 0
    assert bible.normalize(None, default_enabled=False)["enabled"] is False
    s = bible.normalize({"times": {"morning": "7:30", "afternoon": "12:15", "evening": "21:00"}}, default_enabled=False)
    assert s["times"] == {"morning": "07:30", "afternoon": "12:15", "evening": "21:00"}
    # out of order falls back to the defaults
    assert bible.normalize({"times": {"morning": "20:00", "afternoon": "12:00", "evening": "21:00"}},
                           default_enabled=False)["times"] == bible.DEFAULT_TIMES
    assert bible.valid_times({"morning": "07:00", "afternoon": "12:00", "evening": "18:00"})
    assert not bible.valid_times({"morning": "12:00", "afternoon": "12:00", "evening": "18:00"})


def test_note_text():
    s = bible.pick(date(2026, 12, 4), "evening")
    text = bible.note_text(s, "evening", date(2026, 12, 4))
    assert text.startswith("Goedenavond! Je avondverhaal voor vrijdag 4 december.")
    assert s.text in text and ("✨ " + s.thought) in text and text.endswith("📖 " + s.ref)
    assert bible.note_title(s, "evening") == "🌙 " + s.title


SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    from datetime import date
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTime
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import bible
    from keep_engine.app import Controller

    now = [(date(2026, 12, 4), "morning")]
    bible.current_slot = lambda _now, _times: now[0]      # we decide what time it is
    toasts = []

    ctl = Controller(app); assert ctl.start()
    ctl.notify = lambda text, error=False: toasts.append(text)
    QTest.qWait(3000)                      # past the startup check

    ctl.set_look({**ctl.look, "theme": "menu_dark"})      # Lamplight has its own story layout: test_lamplight

    # the Outlook builds (dad's too) start with it off, but it's in the tray menu
    s = ctl.bible_settings()
    assert s["enabled"] is False and s["note_id"] == ""
    labels = [a.text() for a in ctl.tray.contextMenu().actions()]
    assert "Bible story" in labels, labels
    ctl._sync_tray_menu()
    assert ctl.bible_status_action.text() == "Off"

    # turning it on puts the morning story on the desktop straight away
    ctl.set_bible_enabled(True)
    nid = ctl.bible_settings()["note_id"]
    n = ctl.store.notes[nid]
    w = ctl.windows[nid]
    assert n.on_desktop and w.isVisible() and n.color == "BLUE"
    first = bible.pick(date(2026, 12, 4), "morning")
    assert n.title == "☀️ " + first.title and n.text.startswith("Goedemorgen!")
    assert w.text_edit.toPlainText() == n.text
    assert ctl.check_bible() is None, "same part of the day: nothing to do"
    assert ctl.is_bible_note(nid)
    ctl._sync_tray_menu()
    assert ctl.bible_status_action.text().startswith("Next story at ")

    # afternoon: same note, new story, a notification
    now[0] = (date(2026, 12, 4), "afternoon")
    w.isActiveWindow = lambda: False
    assert ctl.check_bible() == nid
    assert n.text.startswith("Goedemiddag!") and w.text_edit.toPlainText() == n.text
    assert toasts and toasts[-1].startswith("New afternoon story: "), toasts
    assert len([x for x in ctl.store.notes.values() if ctl.is_bible_note(x.id)]) == 1

    # another story: a different one, and it stays shifted
    before = n.title
    ctl.another_bible_story()
    assert n.title != before and ctl.bible_settings()["offset"]["afternoon"] == 1
    assert n.title == "🌤️ " + bible.pick(date(2026, 12, 4), "afternoon", 1).title

    # while he's typing in the note it waits
    now[0] = (date(2026, 12, 4), "evening")
    w.isActiveWindow = lambda: True
    assert ctl.check_bible() is None and n.text.startswith("Goedemiddag!")
    w.isActiveWindow = lambda: False
    assert ctl.check_bible() == nid and n.text.startswith("Goedenavond!")

    # no notification if he turned that off
    ctl.apply_bible_dialog(ctl.bible_settings()["times"], notify=False)
    n_toasts = len(toasts)
    now[0] = (date(2026, 12, 5), "morning")
    assert ctl.check_bible() == nid and len(toasts) == n_toasts

    # deleted: stays gone for now, comes back with the next story
    ctl.delete_note(nid, ask=False)
    assert ctl.check_bible() is None and nid not in ctl.store.notes
    now[0] = (date(2026, 12, 5), "afternoon")
    nid2 = ctl.check_bible()
    assert nid2 and nid2 != nid and ctl.store.notes[nid2].on_desktop and nid2 in ctl.windows

    # hidden: the story changes, but it stays hidden until he asks for it
    ctl.hide_note(nid2)
    now[0] = (date(2026, 12, 5), "evening")
    assert ctl.check_bible() == nid2
    assert not ctl.store.notes[nid2].on_desktop and nid2 not in ctl.windows
    ctl.show_bible()
    assert ctl.store.notes[nid2].on_desktop and ctl.windows[nid2].isVisible()

    # the times window (the warning box is replaced, it would wait for a click)
    import keep_engine.app as A
    warned = []
    A.QMessageBox = type("MB", (), {"warning": staticmethod(lambda *a, **k: warned.append(a))})
    ctl.show_bible_dialog(); d = ctl.bible_dialog
    d.edits["morning"].setTime(QTime(14, 0))
    d.save()
    assert d.isVisible() and warned, "wrong order must not be accepted"
    assert ctl.bible_settings()["times"]["morning"] == "08:00"
    d.edits["morning"].setTime(QTime(7, 30)); d.edits["evening"].setTime(QTime(21, 0))
    d.save()
    assert not d.isVisible()
    assert ctl.bible_settings()["times"] == {"morning": "07:30", "afternoon": "13:00", "evening": "21:00"}

    # off: the note stays, but nothing changes any more
    ctl.set_bible_enabled(False)
    text = ctl.store.notes[nid2].text
    now[0] = (date(2026, 12, 6), "morning")
    assert ctl.check_bible() is None and ctl.store.notes[nid2].text == text

    ctl.quit_app()
    from keep_engine.storage import Store
    st = Store(); st.load()
    saved = bible.normalize(st.settings.get("bible"), default_enabled=True)
    assert saved["enabled"] is False and saved["note_id"] == nid2 and saved["offset"]["afternoon"] == 1
    assert saved["times"]["evening"] == "21:00"
    print("OK", flush=True)
    os._exit(0)
""")


def test_bible_note_in_the_app(tmp_path):
    script = tmp_path / "run_bible.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    env.pop("KEEPENGINE_CALENDAR", None)
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=120)
    out = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
    assert r.returncode == 0 and "OK" in out, out[-3000:]


def test_off_by_default_but_stays_on_after_keep_engine_19():
    """Underlay Notes: off until switched on. Keep Engine 1.9's Google exe had it on by itself and
    saved that with the note it uses, so after moving over it carries on with the same note."""
    assert bible.normalize(None, default_enabled=False)["enabled"] is False
    saved_by_19 = {"enabled": True, "times": dict(bible.DEFAULT_TIMES), "notify": True, "note_id": "n-bible",
                   "shown": "2026-12-04:evening", "offset": {"morning": 2, "afternoon": 0, "evening": 1}}
    s = bible.normalize(saved_by_19, default_enabled=False)
    assert s["enabled"] is True and s["note_id"] == "n-bible" and s["offset"]["morning"] == 2
    assert s["shown"] == "2026-12-04:evening"


def test_dutch_menu():
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.instance() or QGuiApplication([])
    from keep_engine import i18n
    i18n.set_language("nl")
    try:
        assert i18n._("Bible story") == "Bijbelverhaal"
        assert i18n._("Bible story 3 times a day") == "Bijbelverhaal 3 keer per dag"
        assert i18n._("New morning story: {title}").format(title="Ruth") == "Nieuw ochtendverhaal: Ruth"
    finally:
        i18n.set_language("en")
