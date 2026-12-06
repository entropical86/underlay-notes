"""Outlook.com / Microsoft 365 sync against a fake Microsoft Graph (no network)."""
import io
import json
import sys
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

os.environ.setdefault("KEEPENGINE_HOME", os.path.join(tempfile.gettempdir(), "keepengine-test-home"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from keep_engine import graph_sync as M  # noqa: E402
from keep_engine import outlook_sync as osync  # noqa: E402
from keep_engine import reminders as R  # noqa: E402
from keep_engine.model import Note  # noqa: E402
from keep_engine.storage import Store  # noqa: E402

NOW = (datetime.now() + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
CLIENT = "11111111-2222-3333-4444-555555555555"


def utc(dt: datetime) -> str:
    """This PC's wall clock -> Graph's UTC form (7 decimals, like the real thing)."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ".0000000"


def from_graph(t: dict) -> datetime:
    v = datetime.fromisoformat(t["dateTime"].split(".")[0])
    if t.get("timeZone", "UTC") == "UTC":
        return v.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return v       # a Windows zone name: the fake assumes it is this PC's zone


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


class FakeGraph:
    def __init__(self):
        self.cals = {"cal-main": {"id": "cal-main", "name": "Calendar", "canEdit": True, "isDefaultCalendar": True},
                     "cal-fam": {"id": "cal-fam", "name": "Family", "canEdit": True, "isDefaultCalendar": False},
                     "cal-hol": {"id": "cal-hol", "name": "Belgium holidays", "canEdit": False,
                                 "isDefaultCalendar": False}}
        self.events: dict[str, dict] = {}      # id -> event (masters and singles), each with "_cal"
        self.n = 0
        self.clock = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.log = []
        self.token_ok = True
        self.rotate = False
        self.refresh_seen = []

    def _modified(self):
        self.clock += timedelta(seconds=10)
        return self.clock.strftime("%Y-%m-%dT%H:%M:%S") + ".1234567Z"

    def add(self, cal, subject, start: datetime, minutes=60, **kw):
        self.n += 1
        eid = f"ev{self.n}"
        ev = {"id": eid, "_cal": cal, "subject": subject, "body": {"contentType": "text", "content": kw.pop("body", "")},
              "start": {"dateTime": utc(start), "timeZone": "UTC"},
              "end": {"dateTime": utc(start + timedelta(minutes=minutes)), "timeZone": "UTC"},
              "isAllDay": False, "isReminderOn": True, "reminderMinutesBeforeStart": 15, "isCancelled": False,
              "isOrganizer": True, "attendees": [], "lastModifiedDateTime": self._modified(),
              "type": "singleInstance", "recurrence": None}
        ev.update(kw)
        if ev.get("recurrence"):
            ev["type"] = "seriesMaster"
        self.events[eid] = ev
        return ev

    def _public(self, ev):
        return {k: v for k, v in ev.items() if not k.startswith("_")}

    def _instances(self, ev, t0, t1):
        start = from_graph(ev["start"])
        length = from_graph(ev["end"]) - start
        if not ev.get("recurrence"):
            if t0 <= start < t1:
                yield self._public(ev)
            return
        rep = M.repeat_of(ev["recurrence"])
        r = R.make(start, rep)
        cur = R.parse(r.at)
        for _ in range(400):
            if cur >= t1:
                break
            if cur >= t0:
                inst = self._public(ev)
                inst.update({"id": f"{ev['id']}-{cur:%Y%m%d}", "type": "occurrence", "seriesMasterId": ev["id"],
                             "recurrence": None, "start": {"dateTime": utc(cur), "timeZone": "UTC"},
                             "end": {"dateTime": utc(cur + length), "timeZone": "UTC"}})
                yield inst
            nxt = R.next_after(r, cur)
            if nxt is None:
                break
            cur = nxt

    @staticmethod
    def _err(code, doc):
        return urllib.error.HTTPError("x", code, "x", {}, io.BytesIO(json.dumps(doc).encode()))

    def __call__(self, req: urllib.request.Request, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        method = req.get_method()
        is_json = req.headers.get("Content-type", "").startswith("application/json")
        body = json.loads(req.data) if req.data and is_json else (
            dict(urllib.parse.parse_qsl(req.data.decode())) if req.data else {})
        self.log.append((method, url.path))
        if url.netloc == "login.microsoftonline.com":
            assert url.path == "/common/oauth2/v2.0/token" and body["client_id"] == CLIENT
            assert "client_secret" not in body                       # a public client
            if not self.token_ok:
                raise self._err(400, {"error": "invalid_grant"})
            if body["grant_type"] == "authorization_code":
                assert body["code"] == "the-code" and body.get("code_verifier")
                return _Resp(200, {"access_token": "AT", "refresh_token": "RT", "scope": "User.Read Calendars.ReadWrite"})
            self.refresh_seen.append(body["refresh_token"])
            out = {"access_token": "AT"}
            if self.rotate:
                out["refresh_token"] = "RT2"
            return _Resp(200, out)
        assert url.netloc == "graph.microsoft.com" and req.headers.get("Authorization") == "Bearer AT"
        assert 'outlook.timezone="UTC"' in req.headers.get("Prefer", "")
        parts = [urllib.parse.unquote(p) for p in url.path.split("/")[2:]]    # after /v1.0
        q = dict(urllib.parse.parse_qsl(url.query))
        if parts == ["me"]:
            return _Resp(200, {"userPrincipalName": "me@outlook.example", "mail": None})
        if parts == ["me", "calendars"]:
            return _Resp(200, {"value": list(self.cals.values())})
        if parts[:2] == ["me", "calendars"] and parts[3:] == ["calendarView"]:
            cal = parts[2]
            if cal not in self.cals:
                raise self._err(404, {"error": {"code": "ErrorItemNotFound"}})
            t0 = datetime.fromisoformat(q["startDateTime"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
            t1 = datetime.fromisoformat(q["endDateTime"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
            out = [i for e in self.events.values() if e["_cal"] == cal for i in self._instances(e, t0, t1)]
            return _Resp(200, {"value": out})
        if parts[:2] == ["me", "calendars"] and parts[3:] == ["events"] and method == "POST":
            cal = parts[2]
            assert self.cals[cal]["canEdit"]
            self.n += 1
            ev = dict(body, id=f"new{self.n}", _cal=cal, isCancelled=False, isOrganizer=True, attendees=[],
                      isAllDay=False, lastModifiedDateTime=self._modified(),
                      type="seriesMaster" if body.get("recurrence") else "singleInstance")
            ev.setdefault("recurrence", None)
            self.events[ev["id"]] = ev
            return _Resp(201, self._public(ev))
        if parts[:2] == ["me", "events"] and len(parts) == 3:
            ev = self.events.get(parts[2])
            if ev is None:
                raise self._err(404, {"error": {"code": "ErrorItemNotFound"}})
            if method == "GET":
                return _Resp(200, self._public(ev))
            if method == "PATCH":
                ev.update(body)
                ev["lastModifiedDateTime"] = self._modified()
                ev["type"] = "seriesMaster" if ev.get("recurrence") else "singleInstance"
                return _Resp(200, self._public(ev))
            if method == "DELETE":
                del self.events[parts[2]]
                return _Resp(204, None)
        raise AssertionError(f"unexpected {method} {url.path}")


def settings(**kw):
    st = M.settings_of({"microsoft": dict({"enabled": True, "client_id": CLIENT, "refresh_token": "RT"}, **kw)})
    return st


def sync(store, g, st=None, now=NOW):
    st = st or settings()
    out = store.settings.get("microsoft", {})
    snap = osync.Snapshot([osync.snap_note(n) for n in store.notes.values()
                           if not osync.linked_elsewhere(n.reminder, "microsoft")],
                          list(out.get("tombstones", [])), set(out.get("ignored", [])), st)
    be = M.GraphBackend(st, opener=g)
    res = osync.run_sync(snap, be, now)
    osync.apply_result(store, res, st, source="microsoft", label=M.LABEL)
    return res, be


def test_reminder_goes_to_outlook_com_and_back(tmp_path):
    store, g = Store(tmp_path / "notes.dat"), FakeGraph()
    at = NOW + timedelta(days=2, hours=2)
    n = Note(title="Tandarts", text="Kaart mee", reminder=R.make(at))
    store.notes[n.id] = n
    res, _be = sync(store, g)
    assert res.created_in_outlook == 1
    ev = next(e for e in g.events.values() if e["subject"] == "Tandarts")
    assert ev["_cal"] == "cal-main" and ev["categories"] == ["Underlay Notes"] and ev["body"]["content"] == "Kaart mee"
    assert from_graph(ev["start"]) == at and ev["isReminderOn"] is False and "recurrence" not in ev or not ev["recurrence"]
    assert n.reminder.outlook_gid == ev["id"] and n.reminder.link_source == "microsoft"
    # nothing changed: nothing happens
    res, _be = sync(store, g)
    assert res.created_in_outlook == res.updated_in_outlook == res.updated_notes == 0
    # moved in Outlook.com: the note follows
    ev["start"] = {"dateTime": utc(at + timedelta(days=1)), "timeZone": "UTC"}
    ev["end"] = {"dateTime": utc(at + timedelta(days=1, minutes=30)), "timeZone": "UTC"}
    ev["lastModifiedDateTime"] = g._modified()
    res, _be = sync(store, g)
    assert res.updated_notes == 1 and R.parse(n.reminder.at) == at + timedelta(days=1)
    # edited here: Outlook.com follows
    n.title = "Tandarts (dr. Peeters)"
    n.touch()
    n.edited = g.clock.timestamp() + 100
    res, _be = sync(store, g)
    assert res.updated_in_outlook == 1 and ev["subject"] == "Tandarts (dr. Peeters)"


def test_appointments_become_notes(tmp_path):
    store, g = Store(tmp_path / "notes.dat"), FakeGraph()
    g.add("cal-main", "Kapper", NOW + timedelta(days=1), body="Vraag naar Jan", reminderMinutesBeforeStart=30)
    g.add("cal-main", "Afgelast", NOW + timedelta(days=2), isCancelled=True)
    g.add("cal-main", "Vergadering", NOW + timedelta(days=3), attendees=[{"emailAddress": {"address": "x@y"}}])
    g.add("cal-main", "Yoga", NOW + timedelta(days=1, hours=7), recurrence={
        "pattern": {"type": "weekly", "interval": 1, "daysOfWeek": [M._DAYS[(NOW + timedelta(days=1)).weekday()]]},
        "range": {"type": "noEnd", "startDate": (NOW + timedelta(days=1)).date().isoformat()}})
    g.add("cal-main", "Ver weg", NOW + timedelta(days=200))
    g.add("cal-fam", "Familie", NOW + timedelta(days=4))          # not chosen: main calendar only
    res, _be = sync(store, g)
    titles = sorted(n.title for n in store.notes.values())
    assert titles == ["Kapper", "Vergadering", "Yoga"], titles
    k = next(n for n in store.notes.values() if n.title == "Kapper")
    assert k.text == "Vraag naar Jan" and k.reminder.lead_min == 30 and k.labels == [M.LABEL]
    y = next(n for n in store.notes.values() if n.title == "Yoga")
    assert y.reminder.repeat == "weekly"
    # a meeting with guests is read-only: an edit here isn't sent
    v = next(n for n in store.notes.values() if n.title == "Vergadering")
    v.title = "Vergadering (mijn notitie)"
    v.touch()
    v.edited = g.clock.timestamp() + 100
    res, _be = sync(store, g)
    assert res.updated_in_outlook == 0 and len(store.notes) == 3
    # chosen calendars
    res, _be = sync(store, g, settings(calendars=[{"entry_id": "cal-fam", "name": "Family"}]))
    assert "Familie" in {n.title for n in store.notes.values()}


def test_deleted_both_ways(tmp_path):
    store, g = Store(tmp_path / "notes.dat"), FakeGraph()
    a = g.add("cal-main", "Weg in Outlook", NOW + timedelta(days=1))
    b = g.add("cal-main", "Weg hier", NOW + timedelta(days=2))
    sync(store, g)
    assert len(store.notes) == 2
    del g.events[a["id"]]
    sync(store, g)
    assert {n.title for n in store.notes.values()} == {"Weg hier"}
    nb = next(iter(store.notes.values()))
    store.settings.setdefault("microsoft", {})["tombstones"] = [
        {"gid": nb.reminder.outlook_gid, "entry_id": nb.reminder.outlook_id, "store_id": "", "action": "delete"}]
    store.notes.pop(nb.id)
    res, _be = sync(store, g)
    assert res.deleted_in_outlook == 1 and b["id"] not in g.events and ("DELETE", f"/v1.0/me/events/{b['id']}") in g.log


@pytest.mark.parametrize("zone", ["UTC", "Romance Standard Time"])
def test_repeating_reminder_and_time_zone(tmp_path, monkeypatch, zone):
    # "UTC" is what a PC without a Windows zone name sends; on Windows the PC's own zone is used
    monkeypatch.setattr(M, "windows_time_zone", lambda: zone)
    store, g = Store(tmp_path / "notes.dat"), FakeGraph()
    at = (NOW + timedelta(days=3)).replace(hour=8, minute=0)
    n = Note(title="Pillen", reminder=R.make(at, "weekdays"))
    store.notes[n.id] = n
    sync(store, g)
    ev = next(e for e in g.events.values() if e["subject"] == "Pillen")
    rec = ev["recurrence"]
    assert rec["pattern"]["daysOfWeek"] == ["monday", "tuesday", "wednesday", "thursday", "friday"]
    assert rec["range"]["type"] == "noEnd" and M.repeat_of(rec) == "weekdays"
    assert ev["start"]["timeZone"] == zone and from_graph(ev["start"]) == R.parse(n.reminder.at)
    if zone != "UTC":       # a named zone gets the wall clock time, so 08:00 stays 08:00
        assert ev["start"]["dateTime"].endswith("T08:00:00")


def test_this_pcs_time_zone_name():
    tz = M.windows_time_zone()
    assert tz and (sys.platform == "win32" or tz == "UTC")


def test_refresh_token_is_renewed_and_expiry_is_explained():
    g = FakeGraph()
    g.rotate = True
    be = M.GraphBackend(settings(), opener=g)
    assert be.new_refresh_token == "RT2" and g.refresh_seen == ["RT"]
    g.rotate = False
    assert M.GraphBackend(settings(), opener=g).new_refresh_token == "RT"     # nothing new: keep the old one
    g.token_ok = False
    with pytest.raises(M.SignInExpired):
        M.GraphBackend(settings(), opener=g)
    with pytest.raises(M.GraphError, match="isn't set up"):
        M.GraphBackend(dict(settings(), client_id=""), opener=g)


def test_sign_in_flow_over_loopback():
    g = FakeGraph()
    seen = {}

    def browser(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        seen.update(q)
        assert url.startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?")
        assert q["code_challenge_method"] == "S256" and q["redirect_uri"].startswith("http://localhost:")
        port = q["redirect_uri"].rsplit(":", 1)[1]

        def go():
            base = f"http://127.0.0.1:{port}"
            urllib.request.urlopen(base + "/?state=wrong&code=evil", timeout=5).read()   # refused, keeps waiting
            urllib.request.urlopen(base + "/?" + urllib.parse.urlencode({"state": q["state"], "code": "the-code"}),
                                   timeout=5).read()
        threading.Thread(target=go, daemon=True).start()

    got = M.sign_in(CLIENT, browser, opener=g)
    assert got == {"refresh_token": "RT", "account": "me@outlook.example"}
    assert set(seen["scope"].split()) == set(M.SCOPES.split())


def test_sign_in_denied_cancelled_and_not_set_up():
    g = FakeGraph()

    def deny(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        port = q["redirect_uri"].rsplit(":", 1)[1]
        threading.Thread(target=lambda: urllib.request.urlopen(f"http://127.0.0.1:{port}/?" + urllib.parse.urlencode(
            {"state": q["state"], "error": "access_denied"}), timeout=5).read(), daemon=True).start()

    with pytest.raises(M.GraphError, match="didn't allow"):
        M.sign_in(CLIENT, deny, opener=g)
    stop = threading.Event()
    stop.set()
    with pytest.raises(M.GraphError, match="cancelled"):
        M.sign_in(CLIENT, lambda u: None, stop=stop, opener=g)
    with pytest.raises(M.GraphError, match="isn't set up"):
        M.sign_in("", lambda u: None, opener=g)


def test_only_https_and_only_graph():
    with pytest.raises(M.GraphError):
        M._http("GET", "http://graph.microsoft.com/v1.0/me")
    be = M.GraphBackend(settings(), opener=FakeGraph())
    with pytest.raises(M.GraphError):
        be._call("GET", "https://evil.example/v1.0/me")


def test_recurrence_mapping():
    d = datetime(2026, 12, 31, 9, 0)
    for rep in ("daily", "weekdays", "weekly", "monthly", "yearly"):
        assert M.repeat_of(M.recurrence_for(rep, d, "Romance Standard Time", 31)) == rep
    assert M.recurrence_for("none", d, "UTC") is None
    assert M.repeat_of({"pattern": {"type": "weekly", "interval": 2, "daysOfWeek": ["monday"]},
                        "range": {"type": "noEnd"}}) == "none"
    assert M.repeat_of({"pattern": {"type": "relativeMonthly", "interval": 1}, "range": {"type": "noEnd"}}) == "none"
    assert M.repeat_of({"pattern": {"type": "daily", "interval": 1}, "range": {"type": "endDate"}}) == "none"
    assert M.recurrence_for("monthly", d, "UTC", 31)["pattern"]["dayOfMonth"] == 31
