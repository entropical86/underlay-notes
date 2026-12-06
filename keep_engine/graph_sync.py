"""Two-way sync between note reminders and an Outlook.com or Microsoft 365 calendar (Microsoft
Graph). This also covers "new Outlook", which keeps its calendar online instead of on the PC.

The sync rules are the shared ones (outlook_sync.run_sync / apply_result); this module adds the
parts that talk to Microsoft:

- Sign-in: Microsoft's standard sign-in for desktop apps (OAuth 2 with PKCE, a public client:
  no secret). The browser opens Microsoft's page; Microsoft sends it back to a one-time web
  server on this PC (127.0.0.1 only), which hands over a code that becomes a refresh token. That
  token lives in notes.dat, encrypted with Windows DPAPI. Microsoft hands out a new refresh token
  now and then; the sync passes it back so it is saved.
- GraphBackend: the Graph calendar API over HTTPS, with Python's own urllib.

Underlay Notes only connects to login.microsoftonline.com and graph.microsoft.com, and only while
this sync is on. The app's client id comes from oauth_clients (bundled by build.bat).
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from . import reminders
from .i18n import _
from .outlook_sync import MAX_BODY, Appt

log = logging.getLogger(__name__)

SOURCE = "microsoft"
LABEL = "Outlook.com / Microsoft 365"
SCOPES = "offline_access User.Read Calendars.ReadWrite"
AUTHORITY = "https://login.microsoftonline.com/common/oauth2/v2.0"
AUTH_URL = AUTHORITY + "/authorize"
TOKEN_URL = AUTHORITY + "/token"
API = "https://graph.microsoft.com/v1.0"
TIMEOUT_S = 25
SIGN_IN_TIMEOUT_S = 5 * 60
CATEGORY = "Underlay Notes"
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

DEFAULT_SETTINGS = {
    "enabled": False,
    "days_ahead": 60,
    "on_desktop": False,          # put new appointments on the desktop
    "alert": True,                # Underlay Notes popup at the appointment's reminder time
    "outlook_reminds": False,     # (shared key) Outlook reminds too for reminders made in Underlay Notes
    "calendars": [],              # [{"entry_id": calendar id, "store_id": "", "name"}]; empty = main calendar
    "target": "",                 # calendar id for reminders made in Underlay Notes; "" = main calendar
    "target_name": "",
    "client_id": "",              # empty: the one built into the app (oauth_clients)
    "refresh_token": "",
    "account": "",
    "last_sync": 0.0,
    "last_error": "",
}


def settings_of(store_settings: dict) -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update({k: v for k, v in (store_settings.get(SOURCE) or {}).items() if k in DEFAULT_SETTINGS})
    s["days_ahead"] = max(7, min(365, int(s["days_ahead"])))
    if not isinstance(s["calendars"], list):
        s["calendars"] = []
    if not s["client_id"]:
        from . import oauth_clients
        s["client_id"] = oauth_clients.microsoft()
    return s


def is_signed_in(st: dict) -> bool:
    return bool(st.get("client_id") and st.get("refresh_token"))


class GraphError(Exception):
    """Something went wrong talking to Microsoft. str() is a plain explanation."""

    def __init__(self, text: str, status: int = 0, code: str = ""):
        super().__init__(text)
        self.status = status
        self.code = code


class SignInExpired(GraphError):
    pass


def explain_error(e: Exception) -> str:
    if isinstance(e, GraphError):
        return str(e)
    if isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError)):
        return _("Microsoft couldn't be reached. Is the internet connection working? It will try again in a "
                 "few minutes.")
    return _("Microsoft sync failed ({name}).").format(name=type(e).__name__)


# ------------------------------------------------------------------ HTTP

def _http(method: str, url: str, *, token: str = "", body: Optional[dict] = None, form: Optional[dict] = None,
          opener: Optional[Callable] = None) -> tuple[int, dict]:
    """One HTTPS request. Returns (status, json). Retries briefly on throttling and server hiccups."""
    if not url.startswith("https://"):
        raise GraphError("refusing a non-HTTPS address")
    opener = opener or urllib.request.urlopen
    headers = {"Accept": "application/json",
               # times in UTC (turned into this PC's time here), bodies as plain text
               "Prefer": 'outlook.timezone="UTC", outlook.body-content-type="text"'}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with opener(req, timeout=TIMEOUT_S) as resp:
                raw = resp.read(8_000_000)
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read(200_000) if e.fp else b""
            try:
                doc = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                doc = {}
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                try:
                    wait = min(10.0, float((e.headers or {}).get("Retry-After", 0) or 0))
                except (TypeError, ValueError):
                    wait = 0.0
                time.sleep(wait or 1.5 * (attempt + 1))
                continue
            return e.code, doc if isinstance(doc, dict) else {}
    return 0, {}


def _code(doc: dict) -> str:
    err = doc.get("error")
    if isinstance(err, dict):
        return str(err.get("code", ""))
    return str(err or "")


def _api_error(status: int, doc: dict) -> GraphError:
    code = _code(doc)
    if status == 401:
        return SignInExpired(_("Microsoft sign-in expired. Sign in again in the calendar settings."), status, code)
    if status == 403:
        return GraphError(_("Microsoft refused this calendar change ({reason}).").format(reason=code or status),
                          status, code)
    if status == 0:
        return GraphError(_("Microsoft didn't answer. It will try again in a few minutes."))
    return GraphError(_("Microsoft reported an error ({code}).").format(code=f"{status} {code}".strip()),
                      status, code)


# ------------------------------------------------------------------ sign-in

def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return verifier, challenge


class _OneShot(http.server.BaseHTTPRequestHandler):
    """Receives Microsoft's single redirect on 127.0.0.1 and nothing else. A request without the
    right state (a stray one, or someone else's) is refused and doesn't end the wait."""
    result: dict = {}
    expected_state = ""
    page_ok = b""
    page_bad = b""

    def do_GET(self):  # noqa: N802 - http.server API
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        ok = q.get("state", [""])[0] == self.expected_state and bool(q.get("code"))
        if q.get("state", [""])[0] == self.expected_state:
            type(self).result.update({k: v[0] for k, v in q.items() if k in ("code", "error")})
        page = self.page_ok if ok else self.page_bad
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *_a):     # never log the request (it contains the code)
        pass


def _page(title: str, text: str) -> bytes:
    import html
    return (f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
            f"<body style='font-family:Segoe UI,sans-serif;max-width:32em;margin:4em auto'>"
            f"<h2>{html.escape(title)}</h2><p>{html.escape(text)}</p>").encode("utf-8")


def _account(access: str, opener: Optional[Callable]) -> str:
    st, me = _http("GET", f"{API}/me?$select=userPrincipalName,mail", token=access, opener=opener)
    if st == 200:
        return str(me.get("mail") or me.get("userPrincipalName") or "")[:200]
    return ""


def sign_in(client_id: str, open_browser: Callable[[str], object],
            stop: Optional[threading.Event] = None, opener: Optional[Callable] = None) -> dict:
    """Run the browser sign-in. Returns {"refresh_token", "account"}. Blocks (run it on a thread)."""
    if not client_id:
        raise GraphError(_("Microsoft sign-in isn't set up in this copy of Underlay Notes."))
    stop = stop or threading.Event()
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)

    class Handler(_OneShot):
        result: dict = {}
        expected_state = state
        page_ok = _page(_("Underlay Notes is signed in"), _("You can close this tab and go back to Underlay Notes."))
        page_bad = _page(_("Sign-in didn't work"), _("Go back to Underlay Notes and try again."))

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    srv.timeout = 0.5
    # Microsoft allows any port on localhost for desktop apps (registered as http://localhost)
    redirect = f"http://localhost:{srv.server_address[1]}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
        "response_mode": "query", "prompt": "select_account",
    })
    try:
        open_browser(url)
        deadline = time.monotonic() + SIGN_IN_TIMEOUT_S
        while not Handler.result and not stop.is_set() and time.monotonic() < deadline:
            srv.handle_request()
    finally:
        srv.server_close()
    if stop.is_set():
        raise GraphError(_("Sign-in cancelled."))
    if not Handler.result:
        raise GraphError(_("Sign-in took too long. Try again."))
    if "code" not in Handler.result:
        err = Handler.result.get("error", "")
        if err in ("access_denied", "consent_required"):
            raise GraphError(_("You didn't allow access on Microsoft's page, so nothing was connected."))
        raise GraphError(_("Microsoft sign-in failed ({error}).").format(error=err[:60] or "?"))
    status, doc = _http("POST", TOKEN_URL, opener=opener, form={
        "client_id": client_id, "grant_type": "authorization_code", "code": Handler.result["code"],
        "redirect_uri": redirect, "code_verifier": verifier, "scope": SCOPES})
    if status != 200 or not doc.get("refresh_token"):
        raise GraphError(_("Microsoft sign-in failed ({error}).").format(error=str(doc.get("error", status))[:60]))
    granted = {s.lower() for s in str(doc.get("scope", "")).split()}
    if "calendars.readwrite" not in granted and not any(g.endswith("/calendars.readwrite") for g in granted):
        raise GraphError(_("Underlay Notes doesn't have permission for your calendar. Sign in again and allow "
                           "access on Microsoft's page."))
    return {"refresh_token": doc["refresh_token"], "account": _account(doc.get("access_token", ""), opener)}


def access_token(client_id: str, refresh_token: str, opener: Optional[Callable] = None) -> tuple[str, str]:
    """(access token, refresh token to keep: Microsoft may hand out a new one)"""
    status, doc = _http("POST", TOKEN_URL, opener=opener, form={
        "client_id": client_id, "grant_type": "refresh_token", "refresh_token": refresh_token, "scope": SCOPES})
    if status == 200 and doc.get("access_token"):
        return doc["access_token"], str(doc.get("refresh_token") or refresh_token)
    if status in (400, 401) and doc.get("error") in ("invalid_grant", "interaction_required", "invalid_client",
                                                     "unauthorized_client"):
        raise SignInExpired(_("Microsoft sign-in expired. Sign in again in the calendar settings."),
                            status, str(doc.get("error")))
    if status == 0:
        raise GraphError(_("Microsoft didn't answer. It will try again in a few minutes."))
    raise GraphError(_("Microsoft sign-in failed ({error}).").format(error=str(doc.get("error", status))[:60]))


# ------------------------------------------------------------------ time zone and times

def windows_time_zone() -> str:
    """This PC's time zone as Windows names it ("Romance Standard Time"), which is what Microsoft
    calendars use. "UTC" when it can't be found (times are then sent in UTC)."""
    if sys.platform != "win32":
        return "UTC"
    import ctypes
    from ctypes import wintypes

    class SYSTEMTIME(ctypes.Structure):
        _fields_ = [(n, wintypes.WORD) for n in ("wYear", "wMonth", "wDayOfWeek", "wDay", "wHour", "wMinute",
                                                 "wSecond", "wMilliseconds")]

    class DTZI(ctypes.Structure):
        _fields_ = [("Bias", wintypes.LONG), ("StandardName", wintypes.WCHAR * 32), ("StandardDate", SYSTEMTIME),
                    ("StandardBias", wintypes.LONG), ("DaylightName", wintypes.WCHAR * 32),
                    ("DaylightDate", SYSTEMTIME), ("DaylightBias", wintypes.LONG),
                    ("TimeZoneKeyName", wintypes.WCHAR * 128), ("DynamicDaylightTimeDisabled", wintypes.BOOLEAN)]

    info = DTZI()
    try:
        if ctypes.windll.kernel32.GetDynamicTimeZoneInformation(ctypes.byref(info)) == 0xFFFFFFFF:
            return "UTC"
    except OSError:
        return "UTC"
    return info.TimeZoneKeyName or "UTC"


def _parse_utc(s: str) -> Optional[datetime]:
    """Graph's "2026-12-10T13:30:00.0000000" (UTC, see the Prefer header) -> aware datetime."""
    try:
        return datetime.fromisoformat(str(s).split(".")[0].replace("Z", "")).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _local(dt: datetime) -> datetime:
    return dt.astimezone().replace(tzinfo=None, second=0, microsecond=0)


def _ts(s: str) -> float:
    d = _parse_utc(s)
    return d.timestamp() if d else 0.0


def _start_of(ev: dict) -> tuple[Optional[datetime], bool, int]:
    """(local start, all day, duration in minutes)"""
    s = _parse_utc((ev.get("start") or {}).get("dateTime", ""))
    e = _parse_utc((ev.get("end") or {}).get("dateTime", ""))
    if s is None:
        return None, False, 30
    if ev.get("isAllDay"):
        # all-day appointments are whole days wherever you are: take the dates as they are
        d0 = s.date()
        d1 = e.date() if e else d0 + timedelta(days=1)
        return datetime(d0.year, d0.month, d0.day), True, max(1, (d1 - d0).days) * 1440
    start = _local(s)
    end = _local(e) if e else start
    return start, False, max(0, int((end - start).total_seconds() // 60)) or 30


# ------------------------------------------------------------------ repeats <-> Graph recurrence

def recurrence_for(repeat: str, start: datetime, tz: str, anchor_day: int = 0) -> Optional[dict]:
    if repeat not in ("daily", "weekdays", "weekly", "monthly", "yearly"):
        return None
    if repeat == "daily":
        pattern = {"type": "daily", "interval": 1}
    elif repeat == "weekdays":
        pattern = {"type": "weekly", "interval": 1, "daysOfWeek": list(_DAYS[:5]), "firstDayOfWeek": "monday"}
    elif repeat == "weekly":
        pattern = {"type": "weekly", "interval": 1, "daysOfWeek": [_DAYS[start.weekday()]],
                   "firstDayOfWeek": "monday"}
    elif repeat == "monthly":
        pattern = {"type": "absoluteMonthly", "interval": 1, "dayOfMonth": min(31, anchor_day or start.day)}
    else:
        pattern = {"type": "absoluteYearly", "interval": 1, "dayOfMonth": start.day, "month": start.month}
    return {"pattern": pattern,
            "range": {"type": "noEnd", "startDate": start.date().isoformat(), "recurrenceTimeZone": tz}}


def repeat_of(rec: Optional[dict]) -> str:
    """A Graph recurrence -> one of Underlay Notes' repeats, or "none" when it doesn't map (it still
    shows; Underlay Notes just won't repeat it itself)."""
    if not isinstance(rec, dict):
        return "none"
    p, r = rec.get("pattern") or {}, rec.get("range") or {}
    if int(p.get("interval") or 1) != 1 or r.get("type") not in ("noEnd", None):
        return "none"
    kind = p.get("type")
    days = sorted(str(d).lower() for d in (p.get("daysOfWeek") or []))
    if kind == "daily":
        return "daily"
    if kind == "weekly":
        if days == sorted(_DAYS[:5]):
            return "weekdays"
        return "weekly" if len(days) <= 1 else "none"
    if kind == "absoluteMonthly":
        return "monthly"
    if kind == "absoluteYearly":
        return "yearly"
    return "none"


# ------------------------------------------------------------------ the backend

class GraphBackend:
    """Talks to Microsoft Graph for one sync. Same interface as the other backends:
    gid = the event id (the series id for repeating events), entry_id = the same id,
    store_id = the calendar it lives in. new_refresh_token: keep this one after the sync."""

    def __init__(self, st: dict, opener: Optional[Callable] = None):
        self.opener = opener
        self.st = st
        if not st.get("client_id"):
            raise GraphError(_("Microsoft sign-in isn't set up in this copy of Underlay Notes."))
        self.token, self.new_refresh_token = access_token(st["client_id"], st["refresh_token"], opener=opener)
        self.tz = windows_time_zone()
        self._cals: dict[str, dict] = {}
        self._masters: dict[str, Optional[dict]] = {}
        self._load_calendars()
        chosen = [c.get("entry_id") for c in (st.get("calendars") or []) if c.get("entry_id")]
        self.calendars = [c for c in chosen if c in self._cals] or [self.primary]
        target = st.get("target") or self.primary
        if target not in self._cals or not self._writable(target):
            target = self.primary
        self.target = target

    def close(self):
        self.token = ""

    # -- plumbing
    def _call(self, method: str, path_or_url: str, body: Optional[dict] = None, ok=(200,)) -> tuple[int, dict]:
        url = path_or_url if path_or_url.startswith("https://") else API + path_or_url
        if not url.startswith(API + "/"):
            raise GraphError("refusing an address outside Microsoft Graph")
        status, doc = _http(method, url, token=self.token, body=body, opener=self.opener)
        if status in ok or status in (404, 410):
            return status, doc
        raise _api_error(status, doc)

    @staticmethod
    def _q(s: str) -> str:
        return urllib.parse.quote(s, safe="")

    def _load_calendars(self):
        self.primary = ""
        url = "/me/calendars?$top=100&$select=id,name,canEdit,isDefaultCalendar"
        for _page_no in range(10):
            status, doc = self._call("GET", url)
            if status != 200:
                raise _api_error(status, doc)
            for c in doc.get("value", []):
                if isinstance(c, dict) and c.get("id"):
                    self._cals[c["id"]] = c
                    if c.get("isDefaultCalendar"):
                        self.primary = c["id"]
            url = doc.get("@odata.nextLink", "")
            if not url:
                break
        if not self.primary:
            status, doc = self._call("GET", "/me/calendar?$select=id,name,canEdit")
            if status == 200 and doc.get("id"):
                self.primary = doc["id"]
                self._cals.setdefault(doc["id"], doc)
        if not self.primary:
            raise GraphError(_("No calendar was found in this Microsoft account."))

    def _writable(self, cal_id: str) -> bool:
        return bool((self._cals.get(cal_id) or {}).get("canEdit", cal_id == self.primary))

    def _master(self, event_id: str) -> Optional[dict]:
        if event_id not in self._masters:
            status, doc = self._call("GET", f"/me/events/{self._q(event_id)}")
            self._masters[event_id] = doc if status == 200 else None
        return self._masters[event_id]

    def _to_appt(self, ev: dict, cal_id: str, master: Optional[dict] = None) -> Optional[Appt]:
        base = master or ev
        start, all_day, duration = _start_of(ev)
        if start is None:
            return None
        recurring = bool(base.get("recurrence")) or base.get("type") == "seriesMaster"
        others = [a for a in (base.get("attendees") or []) if isinstance(a, dict)]
        return Appt(
            gid=str(base.get("id", "")), entry_id=str(base.get("id", "")),
            subject=str(base.get("subject", "") or "")[:2000],
            body=str((base.get("body") or {}).get("content", "") or "").replace("\r\n", "\n").strip()[:MAX_BODY],
            start=start, duration=duration, all_day=all_day,
            reminder_set=bool(base.get("isReminderOn")), reminder_min=int(base.get("reminderMinutesBeforeStart") or 0),
            repeat=repeat_of(base.get("recurrence")) if recurring else "none", recurring=recurring,
            modified=_ts(str(base.get("lastModifiedDateTime", ""))) or start.timestamp(),
            # someone else's meeting, a meeting with guests, or a calendar we may only read: hands off
            is_meeting=base.get("isOrganizer") is False or bool(others) or not self._writable(cal_id),
            cancelled=bool(ev.get("isCancelled") or base.get("isCancelled")),
            store_id=cal_id,
        )

    # -- reading
    def _events(self, cal_id: str, start: datetime, end: datetime) -> list[dict]:
        q = urllib.parse.urlencode({
            "startDateTime": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "endDateTime": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "$top": "500", "$orderby": "start/dateTime"})
        url = f"/me/calendars/{self._q(cal_id)}/calendarView?{q}"
        out = []
        for _page_no in range(20):
            status, doc = self._call("GET", url)
            if status != 200:
                log.warning("A Microsoft calendar wasn't found (HTTP %s)", status)
                return out
            out += [e for e in doc.get("value", []) if isinstance(e, dict)]
            url = doc.get("@odata.nextLink", "")
            if not url:
                break
        return out

    def _window_for(self, cal_id: str, start: datetime, end: datetime) -> list[Appt]:
        out = []
        for ev in self._events(cal_id, start, end):
            if ev.get("isCancelled"):
                continue
            master = None
            if ev.get("seriesMasterId"):
                master = self._master(ev["seriesMasterId"])
                if master is None or master.get("isCancelled"):
                    continue
            a = self._to_appt(ev, cal_id, master)
            if a is not None:
                out.append(a)
        return out

    def list_window(self, start: datetime, end: datetime) -> list[Appt]:
        out = []
        for cal_id in self.calendars:
            out += self._window_for(cal_id, start, end)
        return out

    def _next_occurrence(self, a: Appt) -> Appt:
        if a.recurring and a.repeat != "none":
            nxt = reminders.next_after(reminders.make(a.start, a.repeat), datetime.now() - timedelta(minutes=1))
            if nxt is not None:
                a.start = nxt
        return a

    def lookup(self, entry_id: str, gid: str, store_id: str = "") -> Optional[Appt]:
        ev = self._master(entry_id or gid)
        if ev is None:
            return None
        a = self._to_appt(ev, store_id or self.primary)
        return self._next_occurrence(a) if a is not None else None

    def list_calendars(self, start: datetime, end: datetime) -> list[dict]:
        out = []
        for cal_id, c in self._cals.items():
            out.append({"entry_id": cal_id, "store_id": "", "name": str(c.get("name") or cal_id)[:120],
                        "store": LABEL, "total": -1, "upcoming": len(self._events(cal_id, start, end)),
                        "default": cal_id == self.primary, "writable": self._writable(cal_id)})
        out.sort(key=lambda c: (not c["default"], c["name"].lower()))
        return out

    # -- writing
    def _body(self, d: dict, master: Optional[dict]) -> dict:
        start: datetime = d["start"]
        rep = d["repeat"]
        if master and repeat_of(master.get("recurrence")) == rep and rep != "none":
            # same kind of series: only move the time of day, never the series' first date
            ms, _ad, _du = _start_of(master)
            first = (master.get("recurrence") or {}).get("range", {}).get("startDate")
            try:
                day = date.fromisoformat(first) if first else (ms.date() if ms else start.date())
            except ValueError:
                day = start.date()
            start = datetime.combine(day, start.time())
        end = start + timedelta(minutes=max(5, int(d["duration"] or 30)))
        tz = self.tz
        if tz == "UTC":     # no Windows time zone name: send the moment in UTC
            s_out = start.astimezone(timezone.utc).replace(tzinfo=None)
            e_out = end.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            s_out, e_out = start, end
        fmt = "%Y-%m-%dT%H:%M:%S"
        return {
            "subject": d["subject"],
            "body": {"contentType": "text", "content": d["body"]},
            "start": {"dateTime": s_out.strftime(fmt), "timeZone": tz},
            "end": {"dateTime": e_out.strftime(fmt), "timeZone": tz},
            "isReminderOn": bool(d["reminder_set"]),
            "reminderMinutesBeforeStart": int(d["reminder_min"]) if d["reminder_set"] else 0,
            "recurrence": recurrence_for(rep, start, tz, d.get("anchor_day") or 0),
        }

    def create(self, data: dict) -> Appt:
        body = self._body(data, None)
        body["categories"] = [CATEGORY]
        if body["recurrence"] is None:
            body.pop("recurrence")
        status, doc = self._call("POST", f"/me/calendars/{self._q(self.target)}/events", body, ok=(200, 201))
        if status not in (200, 201) or not doc.get("id"):
            raise _api_error(status, doc)
        self._masters[doc["id"]] = doc
        return self._result(doc, self.target)

    def _result(self, doc: dict, cal_id: str) -> Appt:
        a = self._to_appt(doc, cal_id)
        if a is None:
            raise GraphError(_("Microsoft sent back an appointment Underlay Notes couldn't read."))
        return self._next_occurrence(a)

    def update(self, entry_id: str, gid: str, data: dict, store_id: str = "") -> Optional[Appt]:
        master = self._master(entry_id or gid)
        if master is None or master.get("isCancelled"):
            return None
        body = self._body(data, master)
        status, doc = self._call("PATCH", f"/me/events/{self._q(entry_id or gid)}", body)
        if status != 200 or not doc.get("id"):
            return None
        self._masters[doc["id"]] = doc
        return self._result(doc, store_id or self.primary)

    def delete(self, entry_id: str, gid: str, store_id: str = "") -> bool:
        status, _doc = self._call("DELETE", f"/me/events/{self._q(entry_id or gid)}", ok=(200, 204))
        return status in (200, 204)       # it goes to Deleted Items in Outlook
