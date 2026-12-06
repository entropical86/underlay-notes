"""View-only calendar link (Proton and others): reading the file, the shared sync rules with a
backend that can't be written to, and refusing links that aren't calendar links."""
import io
import os
import tempfile
import urllib.error
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

os.environ.setdefault("KEEPENGINE_HOME", os.path.join(tempfile.gettempdir(), "keepengine-test-home"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from keep_engine import ics_sync as I  # noqa: E402
from keep_engine import outlook_sync as osync  # noqa: E402
from keep_engine import reminders as R  # noqa: E402
from keep_engine.model import Note  # noqa: E402
from keep_engine.storage import Store  # noqa: E402

BXL = ZoneInfo("Europe/Brussels")
NOW = datetime(2026, 12, 5, 12, 0)


def local(y, m, d, h, mi, tz=BXL):
    """What a zoned time is on this PC's clock (the tests run in any time zone)."""
    return datetime(y, m, d, h, mi, tzinfo=tz).astimezone().replace(tzinfo=None)


def ics(events: str, name="Proton work") -> bytes:
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Proton AG//WebCalendar//EN\r\n"
            f"X-WR-CALNAME:{name}\r\n"
            "BEGIN:VTIMEZONE\r\nTZID:Europe/Brussels\r\n"
            "BEGIN:STANDARD\r\nDTSTART:19701025T030000\r\nRRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU\r\n"
            "TZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nEND:STANDARD\r\n"
            "BEGIN:DAYLIGHT\r\nDTSTART:19700329T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU\r\n"
            "TZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nEND:DAYLIGHT\r\nEND:VTIMEZONE\r\n"
            + events + "END:VCALENDAR\r\n").encode()


EVENTS = (
    "BEGIN:VEVENT\r\nUID:dentist@proton\r\nDTSTAMP:20261205T080000Z\r\nLAST-MODIFIED:20261201T100000Z\r\n"
    "SUMMARY:Tandarts\r\nDESCRIPTION:Kaart meenemen\r\n"
    "DTSTART;TZID=Europe/Brussels:20261210T143000\r\nDTEND;TZID=Europe/Brussels:20261210T151500\r\n"
    "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT30M\r\nEND:VALARM\r\nEND:VEVENT\r\n"
    # weekly series, one week moved
    "BEGIN:VEVENT\r\nUID:yoga@proton\r\nDTSTAMP:20261205T080000Z\r\nSUMMARY:Yoga\r\n"
    "DTSTART;TZID=Europe/Brussels:20261201T190000\r\nDTEND;TZID=Europe/Brussels:20261201T200000\r\n"
    "RRULE:FREQ=WEEKLY;BYDAY=TU\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:yoga@proton\r\nRECURRENCE-ID;TZID=Europe/Brussels:20261208T190000\r\n"
    "DTSTAMP:20261205T080000Z\r\nSUMMARY:Yoga (later)\r\n"
    "DTSTART;TZID=Europe/Brussels:20261208T203000\r\nDTEND;TZID=Europe/Brussels:20261208T213000\r\nEND:VEVENT\r\n"
    # all day
    "BEGIN:VEVENT\r\nUID:bday@proton\r\nDTSTAMP:20261205T080000Z\r\nSUMMARY:Verjaardag mama\r\n"
    "DTSTART;VALUE=DATE:20261220\r\nDTEND;VALUE=DATE:20261221\r\nEND:VEVENT\r\n"
    # UTC, cancelled, past, far future
    "BEGIN:VEVENT\r\nUID:cancel@proton\r\nDTSTAMP:20261205T080000Z\r\nSUMMARY:Afgelast\r\nSTATUS:CANCELLED\r\n"
    "DTSTART:20261211T090000Z\r\nDTEND:20261211T100000Z\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:past@proton\r\nDTSTAMP:20261205T080000Z\r\nSUMMARY:Voorbij\r\n"
    "DTSTART:20261101T090000Z\r\nDTEND:20261101T100000Z\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:far@proton\r\nDTSTAMP:20261205T080000Z\r\nSUMMARY:Ver weg\r\n"
    "DTSTART:20270801T090000Z\r\nDTEND:20270801T100000Z\r\nEND:VEVENT\r\n"
)


class FakeWeb:
    def __init__(self, body: bytes, code: int = 200):
        self.body, self.code, self.calls = body, code, []

    def __call__(self, req, timeout=None):
        self.calls.append(req.full_url)
        if self.code != 200:
            raise urllib.error.HTTPError(req.full_url, self.code, "x", {}, None)
        return io.BytesIO(self.body)


def sync(store, web, now=NOW, extra=None):
    st = I.settings_of({"ics": dict({"enabled": True, "url": "webcal://calendar.proton.me/api/x/feed.ics"},
                                    **(extra or {}))})
    out = store.settings.get("ics", {})
    snap = osync.Snapshot([osync.snap_note(n) for n in store.notes.values()
                           if not osync.linked_elsewhere(n.reminder, "ics")],
                          list(out.get("tombstones", [])), set(out.get("ignored", [])), st)
    res = osync.run_sync(snap, I.IcsBackend(st, opener=web), now)
    osync.apply_result(store, res, st, source="ics", label=I.LABEL)
    return res


def test_reading_the_file():
    cal = I.parse_calendar(ics(EVENTS))
    assert I.calendar_name(cal) == "Proton work"
    got = {(a.subject, a.start) for a in I.occurrences(cal, NOW, datetime(2027, 2, 3))}
    assert ("Tandarts", local(2026, 12, 10, 14, 30)) in got
    assert ("Yoga (later)", local(2026, 12, 8, 20, 30)) in got
    assert ("Yoga", local(2026, 12, 15, 19, 0)) in got
    assert ("Yoga", local(2026, 12, 8, 19, 0)) not in got            # replaced by the moved one
    assert ("Verjaardag mama", datetime(2026, 12, 20)) in got
    assert not any(s in ("Voorbij", "Ver weg") for s, _ in got)
    d = next(a for a in I.occurrences(cal, NOW, datetime(2027, 1, 1)) if a.subject == "Tandarts")
    assert d.duration == 45 and d.reminder_set and d.reminder_min == 30 and d.is_meeting
    assert d.body == "Kaart meenemen" and d.modified == datetime(2026, 12, 1, 10, tzinfo=timezone.utc).timestamp()
    y = next(a for a in I.occurrences(cal, NOW, datetime(2027, 1, 1)) if a.subject == "Yoga")
    assert y.repeat == "weekly" and y.recurring
    b = next(a for a in I.occurrences(cal, NOW, datetime(2027, 1, 1)) if a.gid == "bday@proton")
    assert b.all_day and b.duration == 24 * 60


def test_appointments_come_in_and_follow_changes(tmp_path):
    store = Store(tmp_path / "notes.dat")
    web = FakeWeb(ics(EVENTS))
    res = sync(store, web)
    assert web.calls == ["https://calendar.proton.me/api/x/feed.ics"]      # webcal:// means https://
    titles = sorted(n.title for n in store.notes.values())
    assert titles == ["Tandarts", "Verjaardag mama", "Yoga (later)"], titles   # series: next one only
    t = next(n for n in store.notes.values() if n.title == "Tandarts")
    assert t.labels == ["Calendar link"] and t.reminder.link_source == "ics" and t.reminder.lead_min == 30
    assert res.created_in_outlook == 0
    # nothing new: nothing happens, no duplicates
    res = sync(store, web)
    assert len(store.notes) == 3 and res.updated_notes == 0 and res.new_notes == 0
    # moved in Proton: the note follows
    web.body = ics(EVENTS.replace("20261210T143000", "20261211T090000").replace("20261210T151500", "20261211T094500").replace(
        "LAST-MODIFIED:20261201T100000Z", "LAST-MODIFIED:20261205T110000Z"))
    res = sync(store, web)
    assert res.updated_notes == 1 and R.parse(t.reminder.at) == local(2026, 12, 11, 9, 0)
    # deleted in Proton: the note goes (it wasn't kept on the desktop)
    web.body = ics(EVENTS.split("BEGIN:VEVENT\r\nUID:yoga@proton")[0].replace("20261210T151500", "20261211T094500").replace(
        "20261210T143000", "20261211T090000").replace("LAST-MODIFIED:20261201T100000Z",
                                                      "LAST-MODIFIED:20261205T110000Z"))
    sync(store, web)
    assert sorted(n.title for n in store.notes.values()) == ["Tandarts"]


def test_without_last_modified_a_change_is_still_noticed(tmp_path):
    store = Store(tmp_path / "notes.dat")
    ev = ("BEGIN:VEVENT\r\nUID:a@x\r\nDTSTAMP:20261205T080000Z\r\nSUMMARY:Kapper\r\n"
          "DTSTART:20261210T090000Z\r\nDTEND:20261210T100000Z\r\nEND:VEVENT\r\n")
    web = FakeWeb(ics(ev))
    sync(store, web)
    web.body = ics(ev.replace("DTSTAMP:20261205T080000Z", "DTSTAMP:20261205T090000Z"))   # only the stamp
    assert sync(store, web).updated_notes == 0
    web.body = ics(ev.replace("Kapper", "Kapper Jan"))
    assert sync(store, web).updated_notes == 1
    assert next(iter(store.notes.values())).title == "Kapper Jan"


def test_nothing_is_ever_sent_to_a_link(tmp_path):
    store = Store(tmp_path / "notes.dat")
    mine = Note(title="Pillen", reminder=R.make(datetime(2026, 12, 6, 8, 0), "daily"))
    store.notes[mine.id] = mine
    web = FakeWeb(ics(EVENTS))
    res = sync(store, web)
    assert res.created_in_outlook == 0 and mine.reminder.outlook_gid == ""
    # editing a note that came from the link changes it here only; the next sync keeps the edit
    t = next(n for n in store.notes.values() if n.title == "Tandarts")
    t.title = "Tandarts (mijn notitie)"
    t.touch()
    res = sync(store, web)
    assert res.updated_in_outlook == 0 and t.title == "Tandarts (mijn notitie)"


def test_links_that_are_not_calendar_links():
    assert I.normalize_url(" webcal://x.example/cal.ics ") == "https://x.example/cal.ics"
    for bad in ("http://x.example/cal.ics", "ftp://x/y", "calendar.proton.me/feed", "https://", "https://a b/c",
                "https://x/" + "a" * 3000):
        with pytest.raises(I.IcsError):
            I.normalize_url(bad)
    with pytest.raises(I.IcsError, match="doesn't work any more"):
        I.fetch("https://x.example/cal.ics", FakeWeb(b"", code=404))
    with pytest.raises(I.IcsError, match="doesn't lead to a calendar"):
        I.fetch("https://x.example/cal.ics", FakeWeb(b"<html>login</html>"))
    st = I.settings_of({"ics": {"url": 5, "days_ahead": 9999}})
    assert st["url"] == "" and st["days_ahead"] == 365 and not I.is_signed_in(st)


def test_explanations():
    assert "internet" in I.explain_error(urllib.error.URLError("down"))
    assert "ValueError" in I.explain_error(ValueError())
