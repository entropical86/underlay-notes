"""Google Calendar sync against a fake Google (no network)."""
import io
import json
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

os.environ["KEEPENGINE_HOME"] = os.path.join(tempfile.gettempdir(), "keepengine-test-home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

import pytest  # noqa: E402

from keep_engine import google_sync as G  # noqa: E402
from keep_engine import outlook_sync as osync  # noqa: E402
from keep_engine import reminders as R  # noqa: E402
from keep_engine.model import Note  # noqa: E402
from keep_engine.storage import Store  # noqa: E402

NOW = (datetime.now() + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
FMT = "%Y-%m-%dT%H:%M:%S"


def iso(dt: datetime) -> str:
    return dt.astimezone().isoformat(timespec="seconds")


class _Resp:
    def __init__(self, status, doc):
        self.status = status
        self._raw = json.dumps(doc).encode() if doc is not None else b""

    def read(self, _n=-1):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeGoogle:
    """Just enough of the token endpoint and Calendar API v3."""

    def __init__(self):
        self.cals = {
            "me@gmail.com": {"id": "me@gmail.com", "summary": "me@gmail.com", "primary": True, "accessRole": "owner",
                             "timeZone": "Europe/Brussels",
                             "defaultReminders": [{"method": "popup", "minutes": 30}]},
            "family#x": {"id": "family#x", "summary": "Family", "accessRole": "writer", "timeZone": "Europe/Brussels",
                         "defaultReminders": []},
            "holidays": {"id": "holidays", "summary": "Holidays in Belgium", "accessRole": "reader",
                         "timeZone": "Europe/Brussels", "defaultReminders": []},
        }
        self.events = {c: {} for c in self.cals}
        self.n = 0
        self.clock = datetime(2026, 1, 1, 0, 0, 0)
        self.log = []
        self.token_ok = True
        self.api_status = None        # force an error status on the next API calls

    def _updated(self):
        self.clock += timedelta(seconds=10)
        return self.clock.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def add(self, cal, summary, start: datetime, minutes=60, **kw):
        self.n += 1
        eid = f"ev{self.n}"
        ev = {"id": eid, "status": "confirmed", "summary": summary, "description": kw.pop("description", ""),
              "start": {"dateTime": iso(start)}, "end": {"dateTime": iso(start + timedelta(minutes=minutes))},
              "updated": self._updated(), "organizer": {"self": True}, "reminders": {"useDefault": True}}
        ev.update(kw)
        self.events[cal][eid] = ev
        return ev

    # --- helpers
    @staticmethod
    def _start(ev):
        s = ev["start"]
        if "date" in s:
            return datetime.fromisoformat(s["date"])
        v = s["dateTime"]
        if "+" in v[10:] or v.endswith("Z"):
            return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        return datetime.fromisoformat(v)         # wall clock + timeZone: the fake assumes the PC's zone

    def _instances(self, ev, t0, t1):
        start = self._start(ev)
        length = self._start({"start": ev["end"]}) - start
        if not ev.get("recurrence"):
            if t0 <= start < t1:
                yield ev
            return
        rep = G.repeat_of(ev["recurrence"])
        r = R.make(start, rep)
        cur = R.parse(r.at)
        for _ in range(400):
            if cur >= t1:
                break
            if cur >= t0:
                inst = dict(ev)
                inst.pop("recurrence")
                inst["id"] = f"{ev['id']}_{cur:%Y%m%dT%H%M}"
                inst["recurringEventId"] = ev["id"]
                inst["start"] = {"dateTime": iso(cur)}
                inst["end"] = {"dateTime": iso(cur + length)}
                yield inst
            nxt = R.next_after(r, cur)
            if nxt is None:
                break
            cur = nxt

    # --- the "network"
    def __call__(self, req: urllib.request.Request, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        method = req.get_method()
        body = json.loads(req.data) if req.data and req.headers.get("Content-type", "").startswith("application/json") \
            else (dict(urllib.parse.parse_qsl(req.data.decode())) if req.data else {})
        self.log.append((method, url.path))
        if url.netloc == "oauth2.googleapis.com" and url.path == "/token":
            if not self.token_ok:
                return self._err(400, {"error": "invalid_grant"})
            if body.get("grant_type") == "authorization_code":
                assert body.get("code_verifier") and body["code"] == "the-code"
                return _Resp(200, {"access_token": "AT", "refresh_token": "RT", "scope": G.SCOPES})
            assert body["refresh_token"] == "RT"
            return _Resp(200, {"access_token": "AT", "expires_in": 3600})
        assert req.headers.get("Authorization") == "Bearer AT"
        if self.api_status:
            return self._err(self.api_status, {"error": {"errors": [{"reason": "accessNotConfigured"}]}})
        parts = [urllib.parse.unquote(p) for p in url.path.split("/")[3:]]
        q = dict(urllib.parse.parse_qsl(url.query))
        if parts[:3] == ["users", "me", "calendarList"]:
            if len(parts) == 4:
                return _Resp(200, self.cals["me@gmail.com"])
            return _Resp(200, {"items": list(self.cals.values())})
        cal = parts[1]
        evs = self.events.get(cal)
        if evs is None:
            return self._err(404, {})
        if len(parts) == 3 and method == "GET":
            t0 = datetime.fromisoformat(q["timeMin"]).astimezone().replace(tzinfo=None)
            t1 = datetime.fromisoformat(q["timeMax"]).astimezone().replace(tzinfo=None)
            items = [i for e in evs.values() if e["status"] != "cancelled" for i in self._instances(e, t0, t1)]
            items.sort(key=self._start)
            return _Resp(200, {"items": items})
        if len(parts) == 3 and method == "POST":
            self.n += 1
            ev = dict(body, id=f"new{self.n}", status="confirmed", updated=self._updated(), organizer={"self": True})
            evs[ev["id"]] = ev
            return _Resp(200, ev)
        eid = parts[3]
        ev = evs.get(eid)
        if ev is None:
            return self._err(404, {})
        if method == "GET":
            return _Resp(200, ev) if ev["status"] != "cancelled" else _Resp(200, ev)
        if method == "PATCH":
            ev.update(body)
            ev["updated"] = self._updated()
            return _Resp(200, ev)
        if method == "DELETE":
            if ev["status"] == "cancelled":
                return self._err(410, {})
            ev["status"] = "cancelled"
            return _Resp(204, None)
        raise AssertionError(method)

    @staticmethod
    def _err(code, doc):
        raise urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(json.dumps(doc).encode()))


SIGNED = {"enabled": True, "client_id": "1-x.apps.googleusercontent.com", "client_secret": "s",
          "refresh_token": "RT", "account": "me@gmail.com"}


def sync(store, g, extra=None):
    st = G.settings_of({"google": dict(SIGNED, **(extra or {}))})
    gs = store.settings.get("google", {})
    snap = osync.Snapshot([osync.snap_note(n) for n in store.notes.values()
                           if not osync.linked_elsewhere(n.reminder, "google")],
                          list(gs.get("tombstones", [])), set(gs.get("ignored", [])), st)
    be = G.GoogleBackend(st, opener=g)
    res = osync.run_sync(snap, be, NOW)
    assert not res.error, res.error
    osync.apply_result(store, res, st, source="google", label=G.LABEL)
    return res


def new_store(tmp_path):
    return Store(tmp_path / "notes.dat")


# ------------------------------------------------------------------ tests

def test_reminder_goes_to_google_and_back(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    when = NOW + timedelta(days=3, hours=2, minutes=30)
    n = Note(title="Dentist", text="Bring card", reminder=R.make(when))
    store.notes[n.id] = n
    res = sync(store, g)
    assert res.created_in_outlook == 1
    ev = next(iter(g.events["me@gmail.com"].values()))
    assert ev["summary"] == "Dentist" and ev["description"] == "Bring card"
    assert ev["start"] == {"dateTime": when.strftime(FMT), "timeZone": "Europe/Brussels"}
    assert ev["reminders"] == {"useDefault": False, "overrides": []}       # Google doesn't remind by default
    assert ev["extendedProperties"]["private"][G.MARK] == "1"
    assert n.reminder.outlook_gid == ev["id"] and n.reminder.link_source == "google"
    assert n.reminder.outlook_store == "me@gmail.com"
    # nothing changed: nothing happens
    res = sync(store, g)
    assert res.created_in_outlook == res.updated_in_outlook == res.updated_notes == res.new_notes == 0
    # moved in Google: the note follows
    later = when + timedelta(days=1)
    ev["start"], ev["end"] = {"dateTime": iso(later)}, {"dateTime": iso(later + timedelta(minutes=30))}
    ev["updated"] = g._updated()
    sync(store, g)
    assert n.reminder.at == R.fmt(later)
    # edited in Underlay Notes: Google follows
    n.title = "Dentist (Dr. Peeters)"
    n.touch()
    res = sync(store, g)
    assert res.updated_in_outlook == 1 and ev["summary"] == "Dentist (Dr. Peeters)"


def test_google_appointments_become_notes(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    g.add("me@gmail.com", "Haircut", NOW + timedelta(days=1), description="Ask for Jan")
    g.add("me@gmail.com", "Far future", NOW + timedelta(days=200))
    g.add("me@gmail.com", "No reminder", NOW + timedelta(days=2), reminders={"useDefault": False, "overrides": []})
    g.add("me@gmail.com", "Cancelled", NOW + timedelta(days=3), status="cancelled")
    g.add("family#x", "Not chosen", NOW + timedelta(days=1))
    sync(store, g, {"on_desktop": False})
    titles = sorted(n.title for n in store.notes.values())
    assert titles == ["Haircut", "No reminder"]
    hc = next(n for n in store.notes.values() if n.title == "Haircut")
    assert hc.reminder.from_outlook and hc.reminder.lead_min == 30 and hc.reminder.alert   # calendar default 30
    assert hc.labels == ["Google Calendar"] and not hc.on_desktop and hc.text == "Ask for Jan"
    nr = next(n for n in store.notes.values() if n.title == "No reminder")
    assert not nr.reminder.alert
    sync(store, g)
    assert len(store.notes) == 2                          # no duplicates


def test_chosen_calendars_and_target(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    g.add("family#x", "Birthday Mum", NOW + timedelta(days=5))
    g.add("holidays", "Armistice", NOW + timedelta(days=2), organizer={"self": False})
    cals = [{"entry_id": "family#x", "store_id": "", "name": "Family"},
            {"entry_id": "holidays", "store_id": "", "name": "Holidays"}]
    n = Note(title="Buy cake", reminder=R.make(NOW + timedelta(days=4)))
    store.notes[n.id] = n
    sync(store, g, {"calendars": cals, "target": "family#x"})
    assert {x.title for x in store.notes.values()} == {"Buy cake", "Birthday Mum", "Armistice"}
    assert any(e["summary"] == "Buy cake" for e in g.events["family#x"].values())
    assert not g.events["me@gmail.com"]
    # a read-only calendar can't be the target: falls back to the main calendar
    m = Note(title="Call bank", reminder=R.make(NOW + timedelta(days=6)))
    store.notes[m.id] = m
    sync(store, g, {"calendars": cals, "target": "holidays"})
    assert any(e["summary"] == "Call bank" for e in g.events["me@gmail.com"].values())


def test_read_only_and_meetings_are_never_changed(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    ev = g.add("me@gmail.com", "Team meeting", NOW + timedelta(days=1),
               attendees=[{"email": "boss@x.com"}, {"email": "me@gmail.com", "self": True}])
    sync(store, g)
    n = next(iter(store.notes.values()))
    n.title = "Team meeting (bring laptop)"
    n.touch()
    res = sync(store, g)
    assert res.updated_in_outlook == 0 and ev["summary"] == "Team meeting"
    assert ("PATCH", f"/calendar/v3/calendars/me%40gmail.com/events/{ev['id']}") not in g.log


def test_repeating_events(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    first = (NOW - timedelta(days=30)).replace(hour=8, minute=0)
    ev = g.add("me@gmail.com", "Pills", first, minutes=5, recurrence=["RRULE:FREQ=DAILY"])
    sync(store, g)
    assert len(store.notes) == 1                           # one note for the series, not one per day
    n = next(iter(store.notes.values()))
    assert n.reminder.repeat == "daily" and R.parse(n.reminder.at) >= NOW and n.reminder.outlook_gid == ev["id"]
    # changing the time in Underlay Notes moves the series, keeping its first day
    n.reminder.at = R.fmt(R.parse(n.reminder.at).replace(hour=9, minute=30))
    n.touch()
    res = sync(store, g)
    assert res.updated_in_outlook == 1
    assert ev["start"]["dateTime"] == first.replace(hour=9, minute=30).strftime(FMT)
    assert ev["recurrence"] == ["RRULE:FREQ=DAILY"]
    # an Underlay Notes weekly reminder becomes a weekly series
    w = Note(title="Bins", reminder=R.make(NOW + timedelta(days=2), "weekly"))
    store.notes[w.id] = w
    sync(store, g)
    made = next(e for e in g.events["me@gmail.com"].values() if e["summary"] == "Bins")
    assert made["recurrence"] == G.rrule_for("weekly", NOW + timedelta(days=2))


def test_rrule_mapping():
    d = datetime(2026, 11, 16, 9, 0)           # a Monday
    for rep in ("daily", "weekdays", "weekly", "monthly", "yearly"):
        assert G.repeat_of(G.rrule_for(rep, d)) == rep
    assert G.rrule_for("monthly", datetime(2026, 1, 31), 31) == ["RRULE:FREQ=MONTHLY;BYMONTHDAY=-1"]
    assert G.repeat_of(["RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO"]) == "none"
    assert G.repeat_of(["RRULE:FREQ=DAILY;COUNT=5"]) == "none"
    assert G.repeat_of(["RRULE:FREQ=WEEKLY;BYDAY=MO,WE"]) == "none"
    assert G.repeat_of([]) == "none"


def test_deleted_both_ways(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    ev = g.add("me@gmail.com", "From Google", NOW + timedelta(days=1))
    mine = Note(title="Mine", on_desktop=True, reminder=R.make(NOW + timedelta(days=2)))
    store.notes[mine.id] = mine
    sync(store, g)
    from_g = next(n for n in store.notes.values() if n.title == "From Google")
    # deleted in Google: the Google-made note goes; my own note stays but loses its reminder
    ev["status"] = "cancelled"
    mine_ev = g.events["me@gmail.com"][mine.reminder.outlook_gid]
    mine_ev["status"] = "cancelled"
    sync(store, g)
    assert from_g.id not in store.notes and mine.id in store.notes and mine.reminder is None
    # deleted in Underlay Notes with "delete in Google too": goes to Google's bin
    n = Note(title="Temp", reminder=R.make(NOW + timedelta(days=3)))
    store.notes[n.id] = n
    sync(store, g)
    gid = n.reminder.outlook_gid
    store.settings.setdefault("google", {}).setdefault("tombstones", []).append(
        {"gid": gid, "entry_id": n.reminder.outlook_id, "store_id": n.reminder.outlook_store, "action": "delete"})
    store.notes.pop(n.id)
    res = sync(store, g)
    assert res.deleted_in_outlook == 1 and g.events["me@gmail.com"][gid]["status"] == "cancelled"
    assert not store.settings["google"]["tombstones"]


def test_outlook_links_are_left_alone(tmp_path):
    """Running the Google build on notes that are linked to Outlook must not touch them."""
    store, g = new_store(tmp_path), FakeGoogle()
    n = Note(title="Outlook one", reminder=R.make(NOW + timedelta(days=1)))
    n.reminder.outlook_gid, n.reminder.outlook_id = "040000008200E00074C5B7101A82E008", "EID"
    store.notes[n.id] = n
    res = sync(store, g)
    assert res.created_in_outlook == 0 and not g.events["me@gmail.com"]
    assert n.reminder.outlook_gid == "040000008200E00074C5B7101A82E008"
    assert osync.linked_elsewhere(n.reminder, "google") and not osync.linked_elsewhere(n.reminder, "outlook")


def test_all_day_events(tmp_path):
    store, g = new_store(tmp_path), FakeGoogle()
    day = (NOW + timedelta(days=4)).date()
    ev = g.add("me@gmail.com", "Holiday", NOW)
    ev["start"], ev["end"] = {"date": day.isoformat()}, {"date": (day + timedelta(days=2)).isoformat()}
    sync(store, g)
    n = next(iter(store.notes.values()))
    assert n.reminder.all_day and n.reminder.duration_min == 2 * 1440 and n.reminder.at.endswith("T00:00")


def test_errors_are_explained():
    g = FakeGoogle()
    g.token_ok = False
    with pytest.raises(G.SignInExpired) as e:
        G.GoogleBackend(G.settings_of({"google": SIGNED}), opener=g)
    assert "In production" in str(e.value)
    g = FakeGoogle()
    g.api_status = 403
    with pytest.raises(G.GoogleError) as e:
        G.GoogleBackend(G.settings_of({"google": SIGNED}), opener=g)
    assert "Calendar API" in str(e.value)
    assert "internet" in G.explain_error(urllib.error.URLError("no route"))


def test_client_file():
    good = json.dumps({"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-x",
                                     "redirect_uris": ["http://localhost"]}}).encode()
    assert G.read_client_file(good) == ("123-abc.apps.googleusercontent.com", "GOCSPX-x")
    with pytest.raises(G.GoogleError, match="Desktop app"):
        G.read_client_file(json.dumps({"web": {"client_id": "x", "client_secret": "y"}}).encode())
    for bad in (b"not json", b"[]", json.dumps({"installed": {"client_id": "evil", "client_secret": "y"}}).encode()):
        with pytest.raises(G.GoogleError):
            G.read_client_file(bad)


def test_sign_in_flow_over_loopback():
    """The browser is simulated: it follows Google's redirect to the local one-time server."""
    g = FakeGoogle()
    seen = {}

    def browser(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        seen.update(q)
        assert q["code_challenge_method"] == "S256" and q["access_type"] == "offline"
        assert q["redirect_uri"].startswith("http://127.0.0.1:")

        def go():
            # a stray request with the wrong state is refused and doesn't end the wait
            urllib.request.urlopen(q["redirect_uri"] + "/?state=wrong&code=evil", timeout=5).read()
            urllib.request.urlopen(q["redirect_uri"] + "/?" + urllib.parse.urlencode(
                {"state": q["state"], "code": "the-code"}), timeout=5).read()
        threading.Thread(target=go, daemon=True).start()

    got = G.sign_in("1-x.apps.googleusercontent.com", "s", browser, opener=g)
    assert got == {"refresh_token": "RT", "account": "me@gmail.com"}
    assert set(seen["scope"].split()) == set(G.SCOPES.split())


def test_sign_in_denied_and_cancelled():
    g = FakeGoogle()

    def deny(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        threading.Thread(target=lambda: urllib.request.urlopen(q["redirect_uri"] + "/?" + urllib.parse.urlencode(
            {"state": q["state"], "error": "access_denied"}), timeout=5).read(), daemon=True).start()

    with pytest.raises(G.GoogleError, match="didn't allow"):
        G.sign_in("1-x.apps.googleusercontent.com", "s", deny, opener=g)
    stop = threading.Event()
    stop.set()
    with pytest.raises(G.GoogleError, match="cancelled"):
        G.sign_in("1-x.apps.googleusercontent.com", "s", lambda u: None, stop=stop, opener=g)


def test_only_https_to_google():
    with pytest.raises(G.GoogleError):
        G._http("GET", "http://www.googleapis.com/calendar/v3/x")
