"""Two-way sync between note reminders and Google Calendar (the KeepEngine-Google build).

The sync rules are the same as for Outlook (outlook_sync.run_sync / apply_result); this
module adds the parts that talk to Google:

- Sign-in: the standard Google sign-in for desktop apps. Underlay Notes opens Google's sign-in
  page in the browser; Google sends the browser back to a tiny one-time web server on this
  PC (127.0.0.1 only), which hands Underlay Notes a code it swaps for a "refresh token". That
  token lives in notes.dat, which is encrypted with Windows DPAPI like everything else.
- GoogleBackend: the Calendar API over HTTPS, with Python's own urllib (no extra packages).

Underlay Notes only ever connects to accounts.google.com, oauth2.googleapis.com and
www.googleapis.com, and only while Google sync is on.

The OAuth client (client ID + secret) is the user's own, made once in Google Cloud Console.
For desktop apps Google doesn't treat that secret as secret; it identifies the app, nothing more.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import secrets
import socket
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

SOURCE = "google"
LABEL = "Google Calendar"
SCOPES = ("https://www.googleapis.com/auth/calendar.events "
          "https://www.googleapis.com/auth/calendar.calendarlist.readonly")
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
TIMEOUT_S = 25
SIGN_IN_TIMEOUT_S = 5 * 60
MARK = "keepEngine"              # private extended property on events Underlay Notes made

DEFAULT_SETTINGS = {
    "enabled": False,
    "days_ahead": 60,
    "on_desktop": False,          # put new Google appointments on the desktop
    "alert": True,                # Underlay Notes popup for Google appointments (at their reminder time)
    "outlook_reminds": False,     # (shared key with the Outlook sync) Google reminds too for Underlay Notes reminders
    "calendars": [],              # [{"entry_id": calendar id, "store_id": "", "name"}]; empty = main calendar
    "target": "",                 # calendar id for reminders made in Underlay Notes; "" = main calendar
    "target_name": "",
    "client_id": "",
    "client_secret": "",
    "refresh_token": "",
    "account": "",                # the main calendar's id, which is the Google account's address
    "last_sync": 0.0,
    "last_error": "",
}


def settings_of(store_settings: dict) -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update({k: v for k, v in (store_settings.get("google") or {}).items() if k in DEFAULT_SETTINGS})
    if not s["client_id"]:              # no client file of his own: the one built into the app, if any
        from . import oauth_clients
        built_in = oauth_clients.google()
        if built_in:
            s["client_id"], s["client_secret"] = built_in
            s["built_in_client"] = True
    s["days_ahead"] = max(7, min(365, int(s["days_ahead"])))
    if not isinstance(s["calendars"], list):
        s["calendars"] = []
    return s


def is_signed_in(st: dict) -> bool:
    return bool(st.get("client_id") and st.get("refresh_token"))


class GoogleError(Exception):
    """Something went wrong talking to Google. str() is a plain explanation for the status line."""

    def __init__(self, text: str, status: int = 0, reason: str = ""):
        super().__init__(text)
        self.status = status
        self.reason = reason


class SignInExpired(GoogleError):
    pass


def explain_error(e: Exception) -> str:
    if isinstance(e, GoogleError):
        return str(e)
    if isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError)):
        return _("Google couldn't be reached. Is the internet connection working? It will try again in a few minutes.")
    return _("Google sync failed ({name}).").format(name=type(e).__name__)


# ------------------------------------------------------------------ client file

def read_client_file(raw: bytes) -> tuple[str, str]:
    """The JSON file Google Cloud Console offers for a desktop OAuth client -> (client id, secret)."""
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise GoogleError(_("That file isn't the client file from Google Cloud Console.")) from e
    if not isinstance(doc, dict):
        raise GoogleError(_("That file isn't the client file from Google Cloud Console."))
    if "web" in doc and "installed" not in doc:
        raise GoogleError(_("That client is of the type 'Web application'. Make one of the type 'Desktop app' "
                            "instead (see the steps in the README)."))
    sect = doc.get("installed")
    if not isinstance(sect, dict) or not sect.get("client_id") or not sect.get("client_secret"):
        raise GoogleError(_("That file isn't the client file from Google Cloud Console."))
    cid, sec = str(sect["client_id"]).strip(), str(sect["client_secret"]).strip()
    if not cid.endswith(".apps.googleusercontent.com") or len(cid) > 200 or len(sec) > 200:
        raise GoogleError(_("That file isn't the client file from Google Cloud Console."))
    return cid, sec


# ------------------------------------------------------------------ HTTP

def _http(method: str, url: str, *, token: str = "", body: Optional[dict] = None, form: Optional[dict] = None,
          opener: Optional[Callable] = None) -> tuple[int, dict]:
    """One HTTPS request. Returns (status, json). Retries briefly on rate limits and server hiccups."""
    if not url.startswith("https://"):
        raise GoogleError("refusing a non-HTTPS address")
    opener = opener or urllib.request.urlopen
    headers = {"Accept": "application/json"}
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
                time.sleep(1.5 * (attempt + 1))
                continue
            if e.code == 403 and _reason(doc) in ("rateLimitExceeded", "userRateLimitExceeded") and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            return e.code, doc if isinstance(doc, dict) else {}
    return 0, {}


def _reason(doc: dict) -> str:
    err = doc.get("error")
    if isinstance(err, dict):
        errs = err.get("errors") or []
        if errs and isinstance(errs[0], dict):
            return str(errs[0].get("reason", ""))
        return str(err.get("status", ""))
    return str(err or "")


def _api_error(status: int, doc: dict) -> GoogleError:
    reason = _reason(doc)
    if status == 401:
        return SignInExpired(_("Google sign-in expired. Sign in again in Google Calendar settings."), status, reason)
    if status == 403 and reason in ("accessNotConfigured", "SERVICE_DISABLED"):
        return GoogleError(_("The Google Calendar API isn't switched on in your Google Cloud project. "
                             "Enable it there (see the README) and sync again."), status, reason)
    if status == 403 and reason in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"):
        return SignInExpired(_("Underlay Notes doesn't have permission for your calendar. Sign in again and "
                               "tick every box on Google's page."), status, reason)
    if status == 403:
        return GoogleError(_("Google refused this calendar change ({reason}).").format(reason=reason or status),
                           status, reason)
    if status == 0:
        return GoogleError(_("Google didn't answer. It will try again in a few minutes."))
    return GoogleError(_("Google reported an error ({code}).").format(code=f"{status} {reason}".strip()),
                       status, reason)


# ------------------------------------------------------------------ sign-in

def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return verifier, challenge


class _OneShot(http.server.BaseHTTPRequestHandler):
    """Receives Google's single redirect on 127.0.0.1 and nothing else."""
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
    return (f"<!DOCTYPE html><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<body style='font-family:Segoe UI,sans-serif;padding:3em;max-width:36em'>"
            f"<h2>{html.escape(title)}</h2><p>{html.escape(text)}</p></body>").encode("utf-8")


def sign_in(client_id: str, client_secret: str, open_browser: Callable[[str], object],
            stop: Optional[threading.Event] = None, opener: Optional[Callable] = None) -> dict:
    """Run the browser sign-in. Returns {"refresh_token", "account"}. Blocks until done (run it on a thread)."""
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
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
        "access_type": "offline", "prompt": "consent",
    })
    try:
        open_browser(url)
        deadline = time.monotonic() + SIGN_IN_TIMEOUT_S
        while not Handler.result and not stop.is_set() and time.monotonic() < deadline:
            srv.handle_request()
    finally:
        srv.server_close()
    if stop.is_set():
        raise GoogleError(_("Sign-in cancelled."))
    if not Handler.result:
        raise GoogleError(_("Sign-in took too long. Try again."))
    if "code" not in Handler.result:
        err = Handler.result.get("error", "")
        if err == "access_denied":
            raise GoogleError(_("You didn't allow access on Google's page, so nothing was connected."))
        raise GoogleError(_("Google sign-in failed ({error}).").format(error=err[:60] or "?"))

    status, doc = _http("POST", TOKEN_URL, opener=opener, form={
        "code": Handler.result["code"], "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier})
    if status != 200 or not doc.get("refresh_token"):
        raise GoogleError(_("Google sign-in failed ({error}).").format(error=str(doc.get("error", status))[:60]))
    granted = set(str(doc.get("scope", SCOPES)).split())
    if not set(SCOPES.split()) <= granted:
        raise GoogleError(_("Underlay Notes doesn't have permission for your calendar. Sign in again and "
                            "tick every box on Google's page."))
    access = doc.get("access_token", "")
    account = ""
    st, cal = _http("GET", f"{API}/users/me/calendarList/primary", token=access, opener=opener)
    if st == 200:
        account = str(cal.get("id", ""))[:200]
    return {"refresh_token": doc["refresh_token"], "account": account}


def access_token(client_id: str, client_secret: str, refresh_token: str,
                 opener: Optional[Callable] = None) -> str:
    status, doc = _http("POST", TOKEN_URL, opener=opener, form={
        "client_id": client_id, "client_secret": client_secret, "refresh_token": refresh_token,
        "grant_type": "refresh_token"})
    if status == 200 and doc.get("access_token"):
        return doc["access_token"]
    if status in (400, 401) and doc.get("error") in ("invalid_grant", "unauthorized_client", "invalid_client"):
        if doc.get("error") == "invalid_client":
            raise SignInExpired(_("Google doesn't recognise the client from Google Cloud Console any more. "
                                  "Choose the client file again and sign in."), status, "invalid_client")
        raise SignInExpired(_("Google sign-in expired. Sign in again in Google Calendar settings. If this "
                              "happens every week, set your Google Cloud app to 'In production' (see the README)."),
                            status, "invalid_grant")
    if status == 0:
        raise GoogleError(_("Google didn't answer. It will try again in a few minutes."))
    raise GoogleError(_("Google sign-in failed ({error}).").format(error=str(doc.get("error", status))[:60]))


def revoke(refresh_token: str, opener: Optional[Callable] = None) -> None:
    try:
        _http("POST", REVOKE_URL, form={"token": refresh_token}, opener=opener)
    except Exception as e:  # noqa: BLE001 - signing out locally works regardless
        log.warning("Revoking the Google token failed: %s", type(e).__name__)


# ------------------------------------------------------------------ time helpers

def _local(dt: datetime) -> datetime:
    """An aware time -> this PC's wall-clock time, without timezone."""
    return dt.astimezone().replace(tzinfo=None, second=0, microsecond=0)


def _rfc3339(dt: datetime) -> str:
    """This PC's wall-clock time -> RFC 3339 with offset (for time windows)."""
    return dt.astimezone().isoformat(timespec="seconds")


def _ts(s: str) -> float:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


def _start_of(ev: dict) -> tuple[Optional[datetime], bool, int]:
    """(local start, all day, duration in minutes)"""
    s, e = ev.get("start") or {}, ev.get("end") or {}
    try:
        if s.get("dateTime"):
            start = _local(datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00")))
            end = _local(datetime.fromisoformat(e["dateTime"].replace("Z", "+00:00"))) if e.get("dateTime") else start
            return start, False, max(0, int((end - start).total_seconds() // 60)) or 30
        if s.get("date"):
            d0 = date.fromisoformat(s["date"])
            d1 = date.fromisoformat(e["date"]) if e.get("date") else d0 + timedelta(days=1)
            return datetime(d0.year, d0.month, d0.day), True, max(1, (d1 - d0).days) * 1440
    except (ValueError, KeyError, TypeError):
        pass
    return None, False, 30


# ------------------------------------------------------------------ repeats <-> RRULE

_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def rrule_for(repeat: str, start: datetime, anchor_day: int = 0) -> list[str]:
    if repeat == "daily":
        return ["RRULE:FREQ=DAILY"]
    if repeat == "weekdays":
        return ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"]
    if repeat == "weekly":
        return [f"RRULE:FREQ=WEEKLY;BYDAY={_DAYS[start.weekday()]}"]
    if repeat == "monthly":
        day = anchor_day or start.day
        return ["RRULE:FREQ=MONTHLY;BYMONTHDAY=-1"] if day >= 31 else [f"RRULE:FREQ=MONTHLY;BYMONTHDAY={day}"]
    if repeat == "yearly":
        return ["RRULE:FREQ=YEARLY"]
    return []


def repeat_of(recurrence: list) -> str:
    """Google recurrence lines -> one of Underlay Notes' repeats, or "none" if it doesn't map
    (every 2 weeks, an end date, exceptions all still show; Underlay Notes just won't repeat it itself)."""
    rules = [r for r in (recurrence or []) if isinstance(r, str) and r.startswith("RRULE:")]
    if len(rules) != 1:
        return "none"
    parts = dict(p.split("=", 1) for p in rules[0][6:].split(";") if "=" in p)
    if parts.get("INTERVAL", "1") != "1" or "COUNT" in parts or "UNTIL" in parts or "BYSETPOS" in parts:
        return "none"
    freq, byday = parts.get("FREQ"), parts.get("BYDAY", "")
    if freq == "DAILY" and not byday:
        return "daily"
    if freq == "WEEKLY":
        days = [d for d in byday.split(",") if d]
        if sorted(days) == sorted(["MO", "TU", "WE", "TH", "FR"]):
            return "weekdays"
        if len(days) <= 1:
            return "weekly"
        return "none"
    if freq == "MONTHLY" and not byday:
        return "monthly"
    if freq == "YEARLY" and not byday:
        return "yearly"
    return "none"


# ------------------------------------------------------------------ the backend

class GoogleBackend:
    """Talks to the Calendar API for one sync. Same interface as outlook_sync.ComBackend:
    gid = the event id (the series id for repeating events), entry_id = the same id,
    store_id = the calendar it lives in."""

    def __init__(self, st: dict, opener: Optional[Callable] = None):
        self.opener = opener
        self.st = st
        self.token = access_token(st["client_id"], st["client_secret"], st["refresh_token"], opener=opener)
        self._cal_info: dict[str, dict] = {}
        self._masters: dict[tuple[str, str], Optional[dict]] = {}
        self._load_calendar_list()
        chosen = [c.get("entry_id") for c in (st.get("calendars") or []) if c.get("entry_id")]
        self.calendars = [c for c in chosen if c in self._cal_info] or [self.primary]
        target = st.get("target") or self.primary
        if target not in self._cal_info or not self._writable(target):
            target = self.primary
        self.target = target

    def close(self):
        self.token = ""

    # -- plumbing
    def _call(self, method: str, path: str, body: Optional[dict] = None, ok=(200,)) -> tuple[int, dict]:
        status, doc = _http(method, API + path, token=self.token, body=body, opener=self.opener)
        if status in ok or status in (404, 410):
            return status, doc
        raise _api_error(status, doc)

    @staticmethod
    def _q(s: str) -> str:
        return urllib.parse.quote(s, safe="")

    def _load_calendar_list(self):
        token, self.primary = "", ""
        for _page_no in range(20):
            path = "/users/me/calendarList?maxResults=250" + (f"&pageToken={self._q(token)}" if token else "")
            status, doc = self._call("GET", path)
            if status != 200:
                raise _api_error(status, doc)
            for c in doc.get("items", []):
                if not isinstance(c, dict) or not c.get("id"):
                    continue
                self._cal_info[c["id"]] = c
                if c.get("primary"):
                    self.primary = c["id"]
            token = doc.get("nextPageToken", "")
            if not token:
                break
        if not self.primary:
            self.primary = next(iter(self._cal_info), "primary")

    def _writable(self, cal_id: str) -> bool:
        return (self._cal_info.get(cal_id) or {}).get("accessRole") in ("owner", "writer")

    def _tz(self, cal_id: str) -> str:
        return str((self._cal_info.get(cal_id) or {}).get("timeZone") or
                   (self._cal_info.get(self.primary) or {}).get("timeZone") or "UTC")

    def _master(self, cal_id: str, event_id: str) -> Optional[dict]:
        key = (cal_id, event_id)
        if key not in self._masters:
            status, doc = self._call("GET", f"/calendars/{self._q(cal_id)}/events/{self._q(event_id)}")
            self._masters[key] = doc if status == 200 else None
        return self._masters[key]

    def _reminder(self, ev: dict, cal_id: str) -> tuple[bool, int]:
        rem = ev.get("reminders") or {}
        if rem.get("useDefault", True):
            overrides = (self._cal_info.get(cal_id) or {}).get("defaultReminders") or []
        else:
            overrides = rem.get("overrides") or []
        mins = [int(o.get("minutes", 0)) for o in overrides if isinstance(o, dict) and o.get("method") == "popup"]
        return (True, min(mins)) if mins else (False, 0)

    def _to_appt(self, ev: dict, cal_id: str, master: Optional[dict] = None) -> Optional[Appt]:
        base = master or ev
        start, all_day, duration = _start_of(ev)
        if start is None:
            return None
        recurring = bool(base.get("recurrence"))
        organizer_self = bool((base.get("organizer") or {}).get("self", True))
        others = [a for a in (base.get("attendees") or []) if isinstance(a, dict) and not a.get("self")]
        rem_set, rem_min = self._reminder(base, cal_id)
        return Appt(
            gid=str(base.get("id", "")), entry_id=str(base.get("id", "")),
            subject=str(base.get("summary", "") or "")[:2000],
            body=str(base.get("description", "") or "")[:MAX_BODY],
            start=start, duration=duration, all_day=all_day,
            reminder_set=rem_set, reminder_min=rem_min,
            repeat=repeat_of(base.get("recurrence")) if recurring else "none", recurring=recurring,
            modified=_ts(str(base.get("updated", ""))) or start.timestamp(),
            # someone else's meeting, a meeting with guests, or a calendar we may only read: hands off
            is_meeting=not organizer_self or bool(others) or not self._writable(cal_id),
            cancelled=ev.get("status") == "cancelled" or base.get("status") == "cancelled",
            store_id=cal_id,
        )

    # -- reading
    def _events(self, cal_id: str, start: datetime, end: datetime) -> list[dict]:
        out, token = [], ""
        for _page_no in range(20):
            q = {"timeMin": _rfc3339(start), "timeMax": _rfc3339(end), "singleEvents": "true",
                 "orderBy": "startTime", "maxResults": "2500", "showDeleted": "false"}
            if token:
                q["pageToken"] = token
            status, doc = self._call("GET", f"/calendars/{self._q(cal_id)}/events?" + urllib.parse.urlencode(q))
            if status != 200:
                log.warning("A Google calendar wasn't found (HTTP %s)", status)
                return out
            out += [e for e in doc.get("items", []) if isinstance(e, dict)]
            token = doc.get("nextPageToken", "")
            if not token:
                break
        return out

    def _window_for(self, cal_id: str, start: datetime, end: datetime) -> list[Appt]:
        out = []
        for ev in self._events(cal_id, start, end):
            if ev.get("status") == "cancelled":
                continue
            master = None
            if ev.get("recurringEventId"):
                master = self._master(cal_id, ev["recurringEventId"])
                if master is None:
                    continue
                if master.get("status") == "cancelled":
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

    def lookup(self, entry_id: str, gid: str, store_id: str = "") -> Optional[Appt]:
        cal_id = store_id or self.primary
        ev = self._master(cal_id, entry_id or gid)
        if ev is None:
            return None
        a = self._to_appt(ev, cal_id)
        if a is not None and a.recurring and a.repeat != "none":
            nxt = reminders.next_after(reminders.make(a.start, a.repeat), datetime.now())
            if nxt is not None:
                a.start = nxt
        return a

    def list_calendars(self, start: datetime, end: datetime) -> list[dict]:
        out = []
        for cal_id, c in self._cal_info.items():
            if c.get("deleted") or c.get("hidden"):
                continue
            out.append({"entry_id": cal_id, "store_id": "", "name": str(c.get("summaryOverride") or
                                                                        c.get("summary") or cal_id)[:120],
                        "store": LABEL, "total": -1, "upcoming": len(self._events(cal_id, start, end)),
                        "default": cal_id == self.primary, "writable": self._writable(cal_id)})
        out.sort(key=lambda c: (not c["default"], c["name"].lower()))
        return out

    # -- writing
    def _body(self, d: dict, cal_id: str, master: Optional[dict]) -> dict:
        start: datetime = d["start"]
        rep = d["repeat"]
        if master and master.get("recurrence") and repeat_of(master.get("recurrence")) == rep and rep != "none":
            # same kind of series: only move the time of day, never the series' first date
            ms, _ad, _du = _start_of(master)
            if ms is not None:
                start = datetime.combine(ms.date(), start.time())
        end = start + timedelta(minutes=max(5, int(d["duration"] or 30)))
        tz = self._tz(cal_id)
        fmt = "%Y-%m-%dT%H:%M:%S"
        body = {
            "summary": d["subject"],
            "description": d["body"],
            "start": {"dateTime": start.strftime(fmt), "timeZone": tz},
            "end": {"dateTime": end.strftime(fmt), "timeZone": tz},
            "recurrence": rrule_for(rep, start, d.get("anchor_day") or 0),
            "reminders": {"useDefault": False,
                          "overrides": [{"method": "popup", "minutes": int(d["reminder_min"])}]
                          if d["reminder_set"] else []},
        }
        return body

    def create(self, data: dict) -> Appt:
        cal_id = self.target
        body = self._body(data, cal_id, None)
        body["extendedProperties"] = {"private": {MARK: "1"}}
        status, doc = self._call("POST", f"/calendars/{self._q(cal_id)}/events", body)
        if status != 200:
            raise _api_error(status, doc)
        self._masters[(cal_id, doc["id"])] = doc
        return self._result(doc, cal_id)

    def _result(self, doc: dict, cal_id: str) -> Appt:
        a = self._to_appt(doc, cal_id)
        if a is None:
            raise GoogleError(_("Google sent back an event Underlay Notes couldn't read."))
        if a.recurring and a.repeat != "none":
            nxt = reminders.next_after(reminders.make(a.start, a.repeat), datetime.now() - timedelta(minutes=1))
            if nxt is not None:
                a.start = nxt
        return a

    def update(self, entry_id: str, gid: str, data: dict, store_id: str = "") -> Optional[Appt]:
        cal_id = store_id or self.primary
        master = self._master(cal_id, entry_id or gid)
        if master is None or master.get("status") == "cancelled":
            return None
        body = self._body(data, cal_id, master)
        status, doc = self._call("PATCH", f"/calendars/{self._q(cal_id)}/events/{self._q(entry_id or gid)}", body)
        if status != 200:
            return None
        self._masters[(cal_id, doc["id"])] = doc
        return self._result(doc, cal_id)

    def delete(self, entry_id: str, gid: str, store_id: str = "") -> bool:
        cal_id = store_id or self.primary
        status, _doc = self._call("DELETE", f"/calendars/{self._q(cal_id)}/events/{self._q(entry_id or gid)}",
                                  ok=(200, 204))
        return status in (200, 204)       # it goes to Google Calendar's bin for 30 days
