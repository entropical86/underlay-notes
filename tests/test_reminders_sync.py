import os
import tempfile
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

os.environ["KEEPENGINE_HOME"] = os.path.join(tempfile.gettempdir(), "keepengine-test-home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from keep_engine import outlook_sync as osync  # noqa: E402
from keep_engine import reminders as R  # noqa: E402
from keep_engine.model import ChecklistItem, Note  # noqa: E402
from keep_engine.storage import Store  # noqa: E402

D = datetime


# ------------------------------------------------------------------ reminder logic

def test_repeats():
    r = R.make(D(2026, 1, 31, 9, 0), "monthly")
    assert R.next_after(r, D(2026, 2, 1)) == D(2026, 2, 28, 9, 0)      # clamps to month end
    assert R.next_after(r, D(2026, 3, 1)) == D(2026, 3, 31, 9, 0)      # but goes back to the 31st
    w = R.make(D(2026, 11, 7, 8, 0), "weekdays")                        # a Saturday
    assert R.parse(w.at) == D(2026, 11, 9, 8, 0)                        # moves to Monday
    assert R.next_after(w, D(2026, 11, 13, 9, 0)) == D(2026, 11, 16, 8, 0)   # Fri after 8:00 -> Mon
    d = R.make(D(2020, 1, 1, 7, 30), "daily")
    assert R.next_after(d, D(2026, 11, 9, 7, 31)) == D(2026, 11, 10, 7, 30)  # jumps years quickly
    y = R.make(D(2024, 2, 29, 12, 0), "yearly")
    assert R.next_after(y, D(2024, 3, 1)) == D(2025, 2, 28, 12, 0)
    once = R.make(D(2026, 1, 1, 10, 0))
    assert R.next_after(once, D(2026, 6, 1)) is None


def test_due_snooze_complete():
    now = D(2026, 11, 9, 10, 0).timestamp()
    r = R.make(D(2026, 11, 9, 9, 59))
    assert R.is_due(r, now)
    R.snooze(r, 10, now)
    assert not R.is_due(r, now) and R.is_due(r, now + 601)
    R.complete(r, now)
    assert r.done and not R.is_due(r, now + 9999)
    rep = R.make(D(2026, 11, 9, 9, 0), "daily")
    R.complete(rep, now)
    assert R.parse(rep.at) == D(2026, 11, 10, 9, 0) and not rep.done


def test_lead_time():
    r = R.make(D(2026, 11, 9, 10, 0), lead_min=15)
    assert R.alert_ts(r) == D(2026, 11, 9, 9, 45).timestamp()


def test_fingerprint_ignores_series_moving_on():
    n = Note(title="Pills", reminder=R.make(D(2026, 11, 9, 8, 0), "daily"))
    fp = R.fingerprint(n)
    R.complete(n.reminder, D(2026, 11, 9, 8, 5).timestamp())
    assert R.fingerprint(n) == fp
    n.reminder.at = "2026-11-10T09:00"
    assert R.fingerprint(n) != fp


# ------------------------------------------------------------------ fake Outlook

class FakeOutlook:
    def __init__(self):
        self.items: dict[str, osync.Appt] = {}
        self.deleted: list[str] = []
        self.clock = 1000.0

    def _tick(self):
        self.clock += 10
        return self.clock

    def add(self, subject, start, **kw) -> osync.Appt:
        gid = uuid.uuid4().hex
        a = osync.Appt(gid=gid, entry_id="E" + gid[:8], subject=subject, body=kw.pop("body", ""), start=start,
                       modified=self._tick(), **kw)
        self.items[gid] = a
        return a

    def list_window(self, start, end):
        return [replace(a) for a in self.items.values() if start <= a.start <= end]

    def lookup(self, entry_id, gid, store_id=""):
        a = self.items.get(gid)
        return replace(a) if a else None

    def create(self, data):
        a = self.add(data["subject"], data["start"], body=data["body"], duration=data["duration"],
                     repeat=data["repeat"], reminder_set=data["reminder_set"])
        return replace(a)

    def update(self, entry_id, gid, data, store_id=""):
        a = self.items.get(gid)
        if a is None:
            return None
        a.subject, a.body, a.start, a.repeat = data["subject"], data["body"], data["start"], data["repeat"]
        a.modified = self._tick()
        return replace(a)

    def delete(self, entry_id, gid, store_id=""):
        if gid in self.items:
            del self.items[gid]
            self.deleted.append(gid)
            return True
        return False


NOW = D(2026, 11, 9, 12, 0)


def sync(store, ol, settings=None, now=NOW):
    st = osync.settings_of({"outlook": settings or {"enabled": True}})
    out = store.settings.get("outlook", {})
    snap = osync.Snapshot([osync.snap_note(n) for n in store.notes.values()], list(out.get("tombstones", [])),
                          set(out.get("ignored", [])), st)
    res = osync.run_sync(snap, ol, now)
    osync.apply_result(store, res, st)
    return res


def new_store(tmp_path):
    return Store(tmp_path / "notes.dat")


def test_keep_reminder_goes_to_outlook_and_back(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    n = Note(title="Dentist", text="Bring card", reminder=R.make(D(2026, 11, 12, 14, 30)))
    store.notes[n.id] = n
    res = sync(store, ol)
    assert res.created_in_outlook == 1 and len(ol.items) == 1
    a = next(iter(ol.items.values()))
    assert a.subject == "Dentist" and a.start == D(2026, 11, 12, 14, 30) and not a.reminder_set
    assert n.reminder.outlook_gid == a.gid
    # nothing changed -> nothing happens
    res = sync(store, ol)
    assert res.created_in_outlook == res.updated_in_outlook == res.updated_notes == 0
    # moved in Outlook -> note follows
    a.start, a.modified = D(2026, 11, 13, 9, 0), ol._tick()
    sync(store, ol)
    assert n.reminder.at == "2026-11-13T09:00"
    # edited in Underlay Notes -> Outlook follows
    n.title = "Dentist (Dr. Peeters)"
    n.touch()
    n.edited = ol.clock + 100
    res = sync(store, ol)
    assert res.updated_in_outlook == 1 and a.subject == "Dentist (Dr. Peeters)"


def test_outlook_appointments_become_notes(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    ol.add("Haircut", D(2026, 11, 10, 10, 0), body="Ask for Jan", reminder_min=30)
    ol.add("Far future", D(2027, 6, 1, 10, 0))            # outside the 60-day window
    ol.add("Cancelled", D(2026, 11, 11, 10, 0), cancelled=True)
    ol.add("No reminder", D(2026, 11, 12, 10, 0), reminder_set=False)
    res = sync(store, ol)
    titles = sorted(n.title for n in store.notes.values())
    assert titles == ["Haircut", "No reminder"]
    hc = next(n for n in store.notes.values() if n.title == "Haircut")
    assert hc.reminder.from_outlook and hc.reminder.lead_min == 30 and hc.reminder.alert
    assert hc.labels == ["Outlook"] and not hc.on_desktop and hc.text == "Ask for Jan"
    nr = next(n for n in store.notes.values() if n.title == "No reminder")
    assert not nr.reminder.alert                         # Outlook had no reminder: no popup either
    # second sync: no duplicates
    sync(store, ol)
    assert len(store.notes) == 2


def test_deleted_in_outlook(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    a = ol.add("From Outlook", D(2026, 11, 10, 10, 0))
    mine = Note(title="Mine", reminder=R.make(D(2026, 11, 11, 10, 0)))
    store.notes[mine.id] = mine
    sync(store, ol)
    assert len(ol.items) == 2
    for gid in list(ol.items):
        del ol.items[gid]
    sync(store, ol)
    assert mine.id in store.notes and mine.reminder is None          # my note stays, reminder gone
    assert not any(n.title == "From Outlook" for n in store.notes.values())


def test_deleted_in_keep_engine_with_tombstones(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    a = ol.add("Keep in Outlook", D(2026, 11, 10, 10, 0))
    b = ol.add("Delete everywhere", D(2026, 11, 10, 11, 0))
    sync(store, ol)
    out = store.settings.setdefault("outlook", {})
    for n in list(store.notes.values()):
        action = "delete" if n.title == "Delete everywhere" else "ignore"
        out.setdefault("tombstones", []).append({"gid": n.reminder.outlook_gid, "entry_id": n.reminder.outlook_id,
                                                 "action": action})
        del store.notes[n.id]
    res = sync(store, ol)
    assert res.deleted_in_outlook == 1 and b.gid in ol.deleted and a.gid in ol.items
    assert not store.notes                                   # the kept appointment isn't re-imported
    assert store.settings["outlook"]["tombstones"] == []
    sync(store, ol)
    assert not store.notes


def test_meetings_are_read_only(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    m = ol.add("Team meeting", D(2026, 11, 10, 10, 0), is_meeting=True)
    sync(store, ol)
    n = next(iter(store.notes.values()))
    n.title = "My own title"
    n.edited = ol.clock + 100
    res = sync(store, ol)
    assert res.updated_in_outlook == 0 and m.subject == "Team meeting"


def test_edit_during_sync_is_not_overwritten(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    a = ol.add("Walk the dog", D(2026, 11, 10, 18, 0))
    sync(store, ol)
    n = next(iter(store.notes.values()))
    a.subject, a.modified = "Walk Jack", ol._tick()
    st = osync.settings_of({"outlook": {"enabled": True}})
    snap = osync.Snapshot([osync.snap_note(x) for x in store.notes.values()], [], set(), st)
    res = osync.run_sync(snap, ol, NOW)
    n.text = "typed while syncing"                           # user edits before the result is applied
    osync.apply_result(store, res, st)
    assert n.title == "Walk the dog" and n.text == "typed while syncing"


def test_checklist_roundtrip():
    body = osync.note_body("", "", True, [("milk", True), ("eggs", False)])
    assert body == "☑ milk\n☐ eggs"
    _, items = osync.parse_body(body + "\n[x] bread\n- jam", True)
    assert [(i.text, i.checked) for i in items] == [("milk", True), ("eggs", False), ("bread", True), ("jam", False)]


def test_past_outlook_notes_cleaned_up_unless_kept(tmp_path):
    store = new_store(tmp_path)

    def outlook_note(title, at, repeat="none", **kw):
        n = Note(title=title, on_desktop=False, reminder=R.make(at, repeat), **kw)
        n.reminder.from_outlook = True
        n.reminder.synced_hash = R.fingerprint(n)
        store.notes[n.id] = n
        return n

    past = outlook_note("this morning", D(2026, 11, 9, 9, 0))             # ended 9:30, now 12:00
    running = outlook_note("still going", D(2026, 11, 9, 11, 45))         # ends 12:15
    future = outlook_note("tomorrow", D(2026, 11, 10, 9, 0))
    series = outlook_note("weekly club", D(2026, 11, 2, 20, 0), "weekly")
    pinned = outlook_note("pinned", D(2026, 11, 1, 9, 0), pinned=True)
    desk = outlook_note("on desktop", D(2026, 11, 1, 9, 0))
    desk.on_desktop = True
    edited = outlook_note("edited", D(2026, 11, 1, 9, 0))
    edited.text = "my own notes about it"
    mine = Note(title="mine", on_desktop=False, reminder=R.make(D(2026, 10, 1, 9, 0)))
    store.notes[mine.id] = mine
    gone = osync.cleanup_old_outlook_notes(store, NOW)
    assert gone == [past.id]
    assert all(n.id in store.notes for n in (running, future, series, pinned, desk, edited, mine))


def test_past_appointments_are_not_imported(tmp_path):
    store, ol = new_store(tmp_path), FakeOutlook()
    ol.add("earlier today", D(2026, 11, 9, 8, 0))
    ol.add("yesterday", D(2026, 11, 8, 15, 0))
    ol.add("this afternoon", D(2026, 11, 9, 15, 0))
    sync(store, ol)
    assert [n.title for n in store.notes.values()] == ["this afternoon"]


def test_note_reminder_survives_save(tmp_path):
    store = new_store(tmp_path)
    n = Note(title="x", reminder=R.make(D(2026, 11, 9, 8, 0), "weekly", sound="builtin:bell", volume=55))
    store.notes[n.id] = n
    store.save()
    s2 = new_store(tmp_path)
    s2.load()
    r = s2.notes[n.id].reminder
    assert r.repeat == "weekly" and r.sound == "builtin:bell" and r.volume == 55


# ------------------------------------------------------------------ error messages and fallback

class FakeComError(Exception):
    pass


def test_explain_error_messages():
    assert "new Outlook" in osync.explain_error(FakeComError(-2147221005, "Invalid class string", None, None))
    assert "administrator" in osync.explain_error(FakeComError(-2146959355, "Server execution failed", None, None))
    inner = FakeComError(-2147352567, "Exception occurred.", (0, "Outlook", "Cannot parse condition.", None, 0,
                                                              -2147352567 + 1), None)
    msg = osync.explain_error(inner)
    assert "0x" in msg and "Cannot parse condition." in msg
    nf = osync.OutlookNotFound("x")
    nf.__cause__ = FakeComError(-2146959355, "", None, None)
    assert "administrator" in osync.explain_error(nf)


class _Pattern:
    def __init__(self, rt, mask=0):
        self.RecurrenceType, self.Interval, self.DayOfWeekMask = rt, 1, mask


class _Item:
    Class = 26
    def __init__(self, subject, start, pattern=None):
        self.Subject, self.Start, self.Body = subject, start, ""
        self.GlobalAppointmentID, self.EntryID = "G" + subject, "E" + subject
        self.Duration, self.AllDayEvent, self.ReminderSet, self.ReminderMinutesBeforeStart = 30, False, True, 15
        self.IsRecurring, self._p, self.MeetingStatus = pattern is not None, pattern, 0
        self.LastModificationTime = start
    def GetRecurrencePattern(self):
        return self._p


class _Items:
    def __init__(self, items):
        self._items, self._i = items, 0
        self.IncludeRecurrences = False
    def Sort(self, *_a):
        pass
    def Restrict(self, _flt):
        raise FakeComError(-2147352567, "Exception occurred.", (0, "Outlook", "Cannot parse condition.", None, 0, 1),
                           None)
    def GetFirst(self):
        self._i = 0
        return self.GetNext()
    def GetNext(self):
        if self._i >= len(self._items):
            return None
        self._i += 1
        return self._items[self._i - 1]


def test_restrict_failure_falls_back_to_scan():
    be = object.__new__(osync.ComBackend)
    be._restrict_date = lambda dt: "x"
    items = [_Item("past", D(2026, 1, 5, 9, 0)), _Item("soon", D(2026, 11, 12, 9, 0)),
             _Item("weekly", D(2025, 3, 2, 18, 0), _Pattern(1, 1)),          # Sundays since 2025
             _Item("far", D(2027, 5, 1, 9, 0))]

    class _Cal:
        StoreID = "S1"
        @property
        def Items(self):
            i = _Items(items)
            i.Count = len(items)
            return i
    be.cal, be.ns = _Cal(), None
    be.folders = [be.cal]
    found = {a.subject: a for a in be.list_window(NOW - timedelta(days=1), NOW + timedelta(days=60))}
    assert set(found) == {"soon", "weekly"}
    assert found["weekly"].start == D(2026, 11, 8, 18, 0) and found["weekly"].repeat == "weekly"
    assert all(a.store_id == "S1" for a in found.values())


class _EmptyRestrictItems(_Items):
    def Restrict(self, _flt):
        return _Items([])          # Outlook "understood" the filter but found nothing


def test_empty_filter_result_is_double_checked_and_calendars_listed():
    be = object.__new__(osync.ComBackend)
    be._restrict_date = lambda dt: "x"
    main_items = []
    other_items = [_Item("Kapper", D(2026, 11, 12, 9, 0))]

    class _Folder:
        def __init__(self, name, eid, items, sid):
            self.Name, self.EntryID, self._items, self.StoreID, self.DefaultItemType = name, eid, items, sid, 1
            self.Folders = []
        @property
        def Items(self):
            i = _EmptyRestrictItems(self._items)
            i.Count = len(self._items)
            return i

    main = _Folder("Agenda", "M", main_items, "S-main")
    other = _Folder("Agenda", "O", other_items, "S-telenet")

    class _Store:
        def __init__(self, name, cal):
            self.DisplayName, self._cal = name, cal
        def GetDefaultFolder(self, n):
            return self._cal

    class _NS:
        Stores = [_Store("Outlook-gegevensbestand", main), _Store("dad@isp.example", other)]
        def GetFolderFromID(self, eid, sid):
            return {"M": main, "O": other}[eid]

    be.ns, be.cal = _NS(), main
    be.folders = [main]
    st = osync.settings_of({"outlook": {"enabled": True}})
    res = osync.run_sync(osync.Snapshot([], [], set(), st), be, NOW)
    assert res.new_notes == 0
    assert [(c["store"], c["upcoming"], c["default"]) for c in res.calendars] == \
        [("Outlook-gegevensbestand", 0, True), ("dad@isp.example", 1, False)]
    # after choosing the other calendar, the appointment comes in (found by the double-check scan)
    be.folders = be._resolve_folders([{"entry_id": "O", "store_id": "S-telenet"}])
    res = osync.run_sync(osync.Snapshot([], [], set(), st), be, NOW)
    assert res.new_notes == 1
    # default (nothing chosen): every calendar, main calendar first
    be.folders = be._resolve_folders([])
    assert [f.EntryID for f in be.folders] == ["M", "O"]
    res = osync.run_sync(osync.Snapshot([], [], set(), st), be, NOW)
    assert res.new_notes == 1


class _BadItem(_Item):
    @property
    def Start(self):
        raise FakeComError(-2147024891, "Access denied", None, None)
    @Start.setter
    def Start(self, v):
        pass


def _fake_backend(items):
    be = object.__new__(osync.ComBackend)
    be._restrict_date = lambda dt: "9/11/2026 0:00"

    class _Folder:
        Name, EntryID, StoreID, DefaultItemType, Folders = "Agenda", "M", "S", 1, []
        @property
        def Items(self):
            i = _EmptyRestrictItems(items)
            i.Count = len(items)
            return i

    class _Store:
        DisplayName = "dad2@outlook.example"
        def GetDefaultFolder(self, n):
            return folder

    folder = _Folder()

    class _NS:
        Stores = [_Store()]
        CurrentProfileName = "Outlook"

    class _App:
        Version = "16.0.19127.20000"

    be.app, be.ns, be.cal, be.folders = _App(), _NS(), folder, [folder]
    return be


def test_withheld_items_are_reported_not_silent():
    be = _fake_backend([_BadItem("x", D(2026, 11, 12, 9, 0)), _BadItem("y", D(2026, 11, 13, 9, 0))])
    st = osync.settings_of({"outlook": {"enabled": True}})
    res = osync.run_sync(osync.Snapshot([], [], set(), st), be, NOW)
    assert res.error and "2" in res.error and "0x80070005" in res.error


def test_diagnosis_report_has_counts_but_no_titles():
    be = _fake_backend([_Item("Secret doctor visit", D(2026, 11, 12, 9, 0)), _BadItem("y", D(2026, 11, 13, 9, 0))])
    text = be.diagnose(NOW - timedelta(days=1), NOW + timedelta(days=60))
    assert "Outlook version: 16.0" in text and "items in total: 2" in text
    assert "in window via full scan: 1" in text and "2026-11-12 09:00" in text
    assert "wouldn't give" in text and "Secret" not in text


def test_icloud_style_calendars_are_found_by_walking_folders():
    """Like Dad's Outlook: an empty outlook.com calendar, plus iCloud for Windows whose calendars
    are plain folders (no 'standard calendar'), and a Gmail IMAP file without calendars."""
    be = object.__new__(osync.ComBackend)
    be._restrict_date = lambda dt: "x"

    class F:
        def __init__(self, name, eid, kind, items=(), subs=()):
            self.Name, self.EntryID, self.DefaultItemType, self.StoreID = name, eid, kind, "S" + eid
            self._items, self.Folders = list(items), list(subs)

        @property
        def Items(self):
            i = _EmptyRestrictItems(self._items)
            i.Count = len(self._items)
            return i

    ol_cal = F("Agenda", "OL-CAL", 1)
    ol_deleted = F("Verwijderde items", "OL-DEL", 0, subs=[F("Oude agenda", "OLD", 1, [_Item("old", NOW)])])
    ol_root = F("root", "OL-ROOT", 0, subs=[ol_cal, F("Postvak IN", "OL-IN", 0), ol_deleted])
    ic_home = F("Thuis", "IC-HOME", 1, [_Item("Tandarts", D(2026, 11, 12, 10, 0))])
    ic_work = F("Club", "IC-CLUB", 1, [_Item("Vergadering", D(2026, 11, 20, 20, 0), _Pattern(1, 4))])
    ic_root = F("root", "IC-ROOT", 0, subs=[F("Contacten", "IC-CON", 2), ic_home, ic_work])
    gm_root = F("root", "GM-ROOT", 0, subs=[F("Postvak IN", "GM-IN", 0)])

    class Store:
        def __init__(self, name, root, cal=None, deleted=None):
            self.DisplayName, self._root, self._cal, self._del = name, root, cal, deleted
        def GetRootFolder(self):
            return self._root
        def GetDefaultFolder(self, n):
            target = {9: self._cal, 3: self._del}.get(n)
            if target is None:
                raise FakeComError(-2147221233, "not found", None, None)
            return target

    class NS:
        Stores = [Store("dad@outlook.example", ol_root, ol_cal, ol_deleted),
                  Store("iCloud", ic_root), Store("on3pvo@gmail.com", gm_root)]

    be.ns, be.cal = NS(), ol_cal
    be.folders = be._resolve_folders([])
    assert [f.EntryID for f in be.folders] == ["OL-CAL", "IC-HOME", "IC-CLUB"]     # not the deleted one
    st = osync.settings_of({"outlook": {"enabled": True}})
    store = Store_ = None
    res = osync.run_sync(osync.Snapshot([], [], set(), st), be, NOW)
    assert res.new_notes == 2 and not res.error
    cals = be.list_calendars(NOW - timedelta(days=1), NOW + timedelta(days=60))
    assert [(c["store"], c["name"], c["upcoming"]) for c in cals] == [
        ("dad@outlook.example", "Agenda", 0), ("iCloud", "Thuis", 1), ("iCloud", "Club", 1)]


# ---------------------------------------------------------------- opening Outlook (1.3.5)

class _FakeNS:
    def __init__(self):
        self.logons = []
    def Logon(self, *a):
        self.logons.append(a)
    def GetDefaultFolder(self, n):
        return f"folder{n}"


class _FakeApp:
    def __init__(self):
        self.ns = _FakeNS()
    def GetNamespace(self, kind):
        return self.ns


def test_connect_retries_while_outlook_starts():
    calls, waits = [], []
    def dispatch(name):
        calls.append(name)
        if len(calls) < 3:
            raise FakeComError(-2146959355, "Server execution failed", None, None)
        return _FakeApp()
    app, ns, cal = osync.connect_with_retry(dispatch, tries=3, wait_s=1.5, sleep=waits.append)
    assert len(calls) == 3 and waits == [1.5, 1.5] and cal == "folder9"
    assert ns.logons == [("", "", False, False)]       # default profile, no dialog


def test_connect_gives_up_at_once_without_classic_outlook():
    calls = []
    def dispatch(name):
        calls.append(name)
        raise FakeComError(-2147221005, "Invalid class string", None, None)
    try:
        osync.connect_with_retry(dispatch, tries=5, wait_s=1, sleep=lambda s: None)
        raise AssertionError("should have failed")
    except FakeComError:
        pass
    assert len(calls) == 1


def test_connect_stops_when_quitting():
    osync.STOP.set()
    try:
        def dispatch(name):
            raise FakeComError(-2147418111, "Call was rejected", None, None)
        try:
            osync.connect_with_retry(dispatch, tries=5, wait_s=30)
            raise AssertionError("should have stopped")
        except osync.OutlookNotFound:
            pass
    finally:
        osync.STOP.clear()


def test_could_not_open_shows_code_or_cause():
    nf = osync.OutlookNotFound("Classic Outlook could not be opened. Is it installed and set up?")
    nf.__cause__ = FakeComError(-2147023170, "The remote procedure call failed.", None, None)
    assert "0x800706BE" in osync.explain_error(nf)
    busy = osync.OutlookNotFound("x")
    busy.__cause__ = FakeComError(-2147418111, "Call was rejected by callee.", None, None)
    assert "busy" in osync.explain_error(busy)
    plain = osync.OutlookNotFound("just this")
    assert osync.explain_error(plain) == "just this"


def test_automatic_failures_stay_quiet_at_first():
    from keep_engine.app import should_warn, QUIET_FAILS
    assert QUIET_FAILS == 3
    assert not should_warn(1, "", "A") and not should_warn(2, "A", "A")
    assert should_warn(3, "A", "A")                  # third in a row: tell him once
    assert not should_warn(4, "A", "A")              # same reason: don't repeat
    assert should_warn(5, "A", "B")                  # reason changed: tell him


def test_closed_outlook_is_started_at_most_every_half_hour():
    from keep_engine.app import skip_closed_sync, CLOSED_SYNC_EVERY_S
    now = 100000.0
    assert skip_closed_sync(True, False, now - 60, now)                     # auto, closed, recent
    assert not skip_closed_sync(True, False, now - CLOSED_SYNC_EVERY_S, now)  # long enough ago
    assert not skip_closed_sync(False, False, now - 60, now)               # he asked / changed something
    assert not skip_closed_sync(True, True, now - 60, now)                 # Outlook is open: every 5 min
    assert not skip_closed_sync(True, None, now - 60, now)                 # unknown: just try
