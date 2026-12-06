"""View-only sync with a calendar link (.ics): Proton Calendar, and any other calendar that can
share a secret link (iCloud, Outlook.com, Google, Nextcloud, …).

Proton Calendar has no way for other apps to write to it, so this works in one direction:
appointments in the linked calendar come in as notes and follow changes there. Reminders made
in Underlay Notes stay in Underlay Notes. (The sync rules are the shared ones in outlook_sync;
every appointment from a link counts as read-only, and IcsBackend.read_only makes the sync skip
sending new reminders.)

The link is a secret address, so it is stored in notes.dat (encrypted with DPAPI) and never logged.
Only https links are accepted (webcal:// is turned into https://, which is what it means).
"""
from __future__ import annotations

import hashlib
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from typing import Callable, Optional

from .i18n import _
from .outlook_sync import MAX_BODY, Appt

log = logging.getLogger(__name__)

SOURCE = "ics"
LABEL = "Calendar link"
TIMEOUT_S = 25
MAX_BYTES = 15 * 1024 * 1024       # a calendar file bigger than this is refused
MAX_URL = 2000

DEFAULT_SETTINGS = {
    "enabled": False,
    "url": "",
    "name": "",                   # the calendar's own name, from the file (X-WR-CALNAME)
    "days_ahead": 60,
    "on_desktop": False,          # put new appointments on the desktop
    "alert": True,                # Underlay Notes popup at the appointment's reminder time
    "outlook_reminds": False,     # (shared key; unused here: nothing is ever sent to the link)
    "calendars": [],
    "last_sync": 0.0,
    "last_error": "",
}


def settings_of(store_settings: dict) -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update({k: v for k, v in (store_settings.get(SOURCE) or {}).items() if k in DEFAULT_SETTINGS})
    s["days_ahead"] = max(7, min(365, int(s["days_ahead"])))
    s["calendars"] = []
    if not isinstance(s["url"], str):
        s["url"] = ""
    return s


def is_signed_in(st: dict) -> bool:
    """'Signed in' for a link: there is one."""
    return bool(st.get("url"))


class IcsError(Exception):
    """str() is a plain explanation for the status line."""


def explain_error(e: Exception) -> str:
    if isinstance(e, IcsError):
        return str(e)
    if isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError)):
        return _("The calendar link didn't answer. Check the internet connection; it tries again in a few minutes.")
    return _("The calendar couldn't be read ({error}).").format(error=type(e).__name__)


def normalize_url(raw: str) -> str:
    """The link as it will be used, or IcsError with a plain explanation."""
    url = (raw or "").strip().strip('"').strip("'")
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    if len(url) > MAX_URL:
        raise IcsError(_("That link is too long to be a calendar link."))
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() != "https" or not parts.hostname:
        raise IcsError(_("That isn't a calendar link. It should start with https:// or webcal://."))
    if any(c.isspace() for c in url):
        raise IcsError(_("That isn't a calendar link: it contains spaces."))
    return url


def fetch(url: str, opener: Optional[Callable] = None) -> bytes:
    url = normalize_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "UnderlayNotes", "Accept": "text/calendar, */*"})
    open_ = opener or urllib.request.urlopen
    try:
        with open_(req, timeout=TIMEOUT_S) as resp:
            data = resp.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404, 410):
            raise IcsError(_("The calendar link doesn't work any more (it may have been switched off or "
                             "replaced). Copy the link again and paste it in the settings.")) from None
        raise IcsError(_("The calendar link answered with an error ({code}). It tries again later.").format(
            code=e.code)) from None
    if len(data) > MAX_BYTES:
        raise IcsError(_("That calendar is too big to read."))
    if b"BEGIN:VCALENDAR" not in data[:4096].upper():
        raise IcsError(_("That link doesn't lead to a calendar file. Use the link meant for other "
                         "calendar apps (iCal / .ics)."))
    return data


# ------------------------------------------------------------------ reading the file

def _to_local(v) -> tuple[datetime, bool]:
    """(local wall-clock time, all_day)"""
    if isinstance(v, datetime):
        if v.tzinfo is not None:
            v = v.astimezone().replace(tzinfo=None)
        return v, False
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day), True
    raise ValueError("no start")


def _text(comp, key: str) -> str:
    v = comp.get(key)
    return str(v) if v is not None else ""


def _repeat(comp) -> tuple[str, bool]:
    rr = comp.get("RRULE")
    if rr is None:
        return "none", bool(comp.get("RECURRENCE-ID"))
    freq = [str(x).upper() for x in rr.get("FREQ", [])]
    interval = [int(x) for x in rr.get("INTERVAL", [1])]
    if interval != [1] or not freq:
        return "none", True
    by = {k for k in rr.keys() if k.startswith("BY")}
    f = freq[0]
    days = sorted(str(d).upper() for d in rr.get("BYDAY", []))
    if f == "DAILY" and not by:
        return "daily", True
    if f == "WEEKLY" and days == sorted(["MO", "TU", "WE", "TH", "FR"]) and by == {"BYDAY"}:
        return "weekdays", True
    if f == "WEEKLY" and (not by or (by == {"BYDAY"} and len(days) == 1)):
        return "weekly", True
    if f == "MONTHLY" and (not by or by == {"BYMONTHDAY"}):
        return "monthly", True
    if f == "YEARLY" and (not by or by <= {"BYMONTH", "BYMONTHDAY"}):
        return "yearly", True
    return "none", True


def _reminder(comp) -> tuple[bool, int]:
    for alarm in getattr(comp, "subcomponents", []):
        if getattr(alarm, "name", "") != "VALARM":
            continue
        trig = alarm.get("TRIGGER")
        td = getattr(trig, "dt", None)
        if isinstance(td, timedelta):
            mins = int(-td.total_seconds() // 60)
            return True, max(0, mins)
    return False, 0


def _modified(comp, start: datetime) -> float:
    lm = comp.get("LAST-MODIFIED")
    dt = getattr(lm, "dt", None)
    if isinstance(dt, datetime):
        return dt.timestamp()
    # no LAST-MODIFIED (DTSTAMP is often just "when the file was made", so it can't be used):
    # a number that changes when what we show changes, so a change in the calendar is noticed
    key = "\x1f".join([_text(comp, "SUMMARY"), _text(comp, "DESCRIPTION"), start.isoformat(),
                       _text(comp, "DTEND"), _text(comp, "RRULE"), _text(comp, "STATUS")])
    return 1_000_000_000.0 + int(hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:7], 16)


def _appt(comp, start_value=None, end_value=None, master=None) -> Optional[Appt]:
    """master: the series it belongs to (an occurrence handed out by recurring_ical_events no
    longer carries the RRULE)."""
    uid = _text(comp, "UID").strip()
    if not uid:
        return None
    try:
        start, all_day = _to_local(start_value if start_value is not None else comp.decoded("DTSTART"))
    except (KeyError, ValueError):
        return None
    end = None
    try:
        ev = end_value if end_value is not None else comp.decoded("DTEND")
        end, _ad = _to_local(ev)
    except (KeyError, ValueError):
        dur = comp.get("DURATION")
        if dur is not None and isinstance(getattr(dur, "dt", None), timedelta):
            end = start + dur.dt
    duration = 24 * 60 if all_day else 30
    if end is not None and end > start:
        duration = int((end - start).total_seconds() // 60)
    repeat, recurring = _repeat(master if master is not None else comp)
    if master is not None:
        recurring = True
    rem_set, rem_min = _reminder(comp)
    return Appt(gid=uid[:500], entry_id=uid[:500], subject=_text(comp, "SUMMARY").strip()[:2000],
                body=_text(comp, "DESCRIPTION").replace("\r\n", "\n")[:MAX_BODY], start=start,
                duration=max(1, min(duration, 366 * 24 * 60)), all_day=all_day,
                reminder_set=rem_set, reminder_min=rem_min, repeat=repeat, recurring=recurring,
                modified=_modified(comp, start), is_meeting=True,
                cancelled=_text(comp, "STATUS").upper() == "CANCELLED")


def parse_calendar(data: bytes):
    import icalendar
    cal = icalendar.Calendar.from_ical(data)
    try:
        import x_wr_timezone
        cal = x_wr_timezone.to_standard(cal)
    except Exception:  # noqa: BLE001 - only a refinement for files that use X-WR-TIMEZONE
        pass
    return cal


def calendar_name(cal) -> str:
    return _text(cal, "X-WR-CALNAME").strip()[:200]


def occurrences(cal, start: datetime, end: datetime) -> list[Appt]:
    """Every occurrence starting in [start, end), local time."""
    import recurring_ical_events
    masters = {}
    for comp in cal.walk("VEVENT"):
        if comp.get("RRULE") is not None and comp.get("RECURRENCE-ID") is None:
            masters[_text(comp, "UID").strip()] = comp
    out = []
    # a day extra on both sides: floating vs. zoned times; filtered precisely below
    for comp in recurring_ical_events.of(cal).between(start - timedelta(days=1), end + timedelta(days=1)):
        if getattr(comp, "name", "") != "VEVENT":
            continue
        a = _appt(comp, master=masters.get(_text(comp, "UID").strip()))
        if a is not None and start <= a.start < end:
            out.append(a)
    return out


class IcsBackend:
    """The shared sync's Backend for a calendar link. Reads only."""
    read_only = True

    def __init__(self, st: dict, opener: Optional[Callable] = None):
        self.st = st
        self.opener = opener
        self._cal = None

    def close(self):
        self._cal = None

    def calendar(self):
        if self._cal is None:
            self._cal = parse_calendar(fetch(self.st["url"], self.opener))
        return self._cal

    def list_window(self, start: datetime, end: datetime) -> list[Appt]:
        return occurrences(self.calendar(), start, end)

    def lookup(self, entry_id: str, gid: str, store_id: str = "") -> Optional[Appt]:
        """An appointment that isn't coming up in the window: still in the calendar? (Then its note
        stays; gone from the calendar means deleted there.)"""
        want = gid or entry_id
        found = None
        for comp in self.calendar().walk("VEVENT"):
            if _text(comp, "UID").strip()[:500] != want or comp.get("RECURRENCE-ID") is not None:
                continue
            found = _appt(comp)
            break
        return found

    def list_calendars(self, start: datetime, end: datetime) -> list[dict]:
        cal = self.calendar()
        return [{"entry_id": "", "store_id": "", "name": calendar_name(cal) or _("Calendar link"), "store": "",
                 "upcoming": len(occurrences(cal, start, end)), "default": True, "writable": False}]

    # never called: everything from a link is read-only and read_only skips sending reminders
    def create(self, data: dict) -> Appt:
        raise IcsError(_("A calendar link can't be written to."))

    def update(self, entry_id: str, gid: str, data: dict, store_id: str = "") -> Optional[Appt]:
        return self.lookup(entry_id, gid)

    def delete(self, entry_id: str, gid: str, store_id: str = "") -> bool:
        return False
