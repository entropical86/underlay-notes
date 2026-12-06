"""Two-way sync between note reminders and the calendar of classic Outlook (Office).

Runs entirely on this PC: Underlay Notes talks to the Outlook program through its
automation interface (COM). Underlay Notes itself never goes online; Outlook syncs its
calendar with the Microsoft account the way it always does.

What syncs
- A reminder made in Underlay Notes becomes an appointment in Outlook's main calendar
  (category "Underlay Notes").
- Every Outlook appointment in the coming weeks becomes a note with a reminder
  (label "Outlook"), placed in All notes.
- Changes go both ways: title, text, time, repeat. If both sides changed, the newest wins.
- Deleted in Outlook: the note loses its reminder (Outlook-made notes are removed).
- Deleted in Underlay Notes: the user is asked whether to delete it in Outlook too.
- Meetings someone else organised are never changed from Underlay Notes.

The sync logic (run_sync / apply_result) is plain Python and tested against a fake
Outlook. ComBackend is the thin layer that talks to the real Outlook.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Optional, Protocol

from . import reminders
from .i18n import _
from .model import ChecklistItem, Geometry, Note, Reminder

log = logging.getLogger(__name__)

CATEGORY = "Underlay Notes"
OUTLOOK_LABEL = "Outlook"
MAX_BODY = 20_000
MAX_IGNORED = 2000

DEFAULT_SETTINGS = {
    "enabled": False,
    "days_ahead": 60,
    "on_desktop": False,          # put new Outlook appointments on the desktop
    "alert": True,                # Underlay Notes popup for Outlook appointments (at Outlook's reminder time)
    "outlook_reminds": False,     # also let Outlook remind for reminders made in Underlay Notes
    "calendars": [],              # [{"entry_id", "store_id", "name"}]; empty = every calendar in Outlook
    "last_sync": 0.0,
    "last_error": "",
}


def settings_of(store_settings: dict) -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update({k: v for k, v in (store_settings.get("outlook") or {}).items() if k in DEFAULT_SETTINGS})
    s["days_ahead"] = max(7, min(365, int(s["days_ahead"])))
    if not isinstance(s["calendars"], list):
        s["calendars"] = []
    return s


# ------------------------------------------------------------------ data passed around

@dataclass
class Appt:
    gid: str
    entry_id: str
    subject: str
    body: str
    start: datetime               # local wall-clock time
    duration: int = 30
    all_day: bool = False
    reminder_set: bool = True
    reminder_min: int = 15
    repeat: str = "none"          # mapped from the Outlook recurrence pattern ("none" if it doesn't map)
    recurring: bool = False
    modified: float = 0.0
    is_meeting: bool = False      # organised by someone else / has attendees: read-only for us
    cancelled: bool = False
    store_id: str = ""            # which Outlook data file it lives in


@dataclass
class NoteSnap:
    note_id: str
    title: str
    text: str
    is_checklist: bool
    checklist: list[tuple[str, bool]]
    edited: float
    on_desktop: bool
    reminder: Optional[Reminder]
    fingerprint: str


@dataclass
class Snapshot:
    notes: list[NoteSnap]
    tombstones: list[dict]        # {"gid", "entry_id", "action": "delete"|"ignore"}
    ignored: set[str]
    settings: dict


@dataclass
class SyncResult:
    ops: list[tuple] = field(default_factory=list)
    error: str = ""
    created_in_outlook: int = 0
    updated_in_outlook: int = 0
    deleted_in_outlook: int = 0
    new_notes: int = 0
    updated_notes: int = 0
    calendars: list[dict] = field(default_factory=list)   # filled when nothing was found, to explain why
    skipped: bool = False         # automatic sync left out because Outlook is closed and it synced recently
    started_outlook: bool = False  # Outlook wasn't open, so Underlay Notes started it in the background


class Backend(Protocol):
    def list_window(self, start: datetime, end: datetime) -> list[Appt]: ...
    def lookup(self, entry_id: str, gid: str, store_id: str = "") -> Optional[Appt]: ...
    def create(self, data: dict) -> Appt: ...
    def update(self, entry_id: str, gid: str, data: dict, store_id: str = "") -> Optional[Appt]: ...
    def delete(self, entry_id: str, gid: str, store_id: str = "") -> bool: ...


# ------------------------------------------------------------------ text mapping

def note_body(title: str, text: str, is_checklist: bool, checklist: list[tuple[str, bool]]) -> str:
    if is_checklist:
        return "\n".join(("☑ " if done else "☐ ") + t for t, done in checklist)
    return text


def parse_body(body: str, is_checklist: bool) -> tuple[str, list[ChecklistItem]]:
    body = body.replace("\r\n", "\n").strip()[:MAX_BODY]
    if not is_checklist:
        return body, []
    items = []
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        done = s.startswith(("☑", "[x]", "[X]"))
        for prefix in ("☑", "☐", "[x]", "[X]", "[ ]", "-", "•"):
            if s.startswith(prefix):
                s = s[len(prefix):].strip()
                break
        items.append(ChecklistItem(s, done))
    return "", items


def snap_note(n: Note) -> NoteSnap:
    return NoteSnap(n.id, n.title, n.text, n.is_checklist, [(i.text, i.checked) for i in n.checklist], n.edited,
                    n.on_desktop, replace(n.reminder) if n.reminder else None, reminders.fingerprint(n))


def appt_data(s: NoteSnap, settings: dict) -> dict:
    r = s.reminder
    return {
        "subject": s.title.strip() or (s.text.strip().splitlines() or [_("Reminder")])[0][:120],
        "body": note_body(s.title, s.text, s.is_checklist, s.checklist)[:MAX_BODY],
        "start": reminders.parse(r.at),
        "duration": r.duration_min,
        "repeat": r.repeat,
        "anchor_day": r.anchor_day,
        "reminder_set": bool(settings["outlook_reminds"]),
        "reminder_min": 0,
        "calendar": (settings.get("calendars") or [None])[0],
    }


# ------------------------------------------------------------------ the sync

def run_sync(snap: Snapshot, backend: Backend, now: Optional[datetime] = None) -> SyncResult:
    now = now or datetime.now()
    res = SyncResult()
    st = snap.settings
    # only what's still to come; series show up with their next occurrence
    start, end = now, now + timedelta(days=st["days_ahead"])

    # 1. deletions decided in Underlay Notes
    ignored = set(snap.ignored)
    for t in snap.tombstones:
        if t.get("action") == "delete":
            if backend.delete(t.get("entry_id", ""), t.get("gid", ""), t.get("store_id", "")):
                res.deleted_in_outlook += 1
        if t.get("gid"):
            ignored.add(t["gid"])
        res.ops.append(("clear_tombstone", t.get("gid", ""), t.get("entry_id", "")))

    # 2. what Outlook has in the window; recurring series show up once per occurrence
    window: dict[str, Appt] = {}
    for a in backend.list_window(start, end):
        if not a.gid:
            continue
        cur = window.get(a.gid)
        if cur is None or a.start < cur.start:
            window[a.gid] = a

    linked: set[str] = set()
    for s in snap.notes:
        r = s.reminder
        if r is None:
            continue
        if r.outlook_gid:
            linked.add(r.outlook_gid)
            if r.outlook_gid in ignored:
                continue
            a = window.get(r.outlook_gid) or backend.lookup(r.outlook_id, r.outlook_gid, r.outlook_store)
            if a is None or a.cancelled:
                res.ops.append(("remote_deleted", s.note_id, s.fingerprint))
                continue
            local_changed = s.fingerprint != r.synced_hash
            remote_changed = abs(a.modified - r.outlook_modified) > 1
            if local_changed and (not remote_changed or s.edited > a.modified) and not a.is_meeting:
                upd = backend.update(r.outlook_id, r.outlook_gid, appt_data(s, st), r.outlook_store)
                if upd is None:
                    res.ops.append(("remote_deleted", s.note_id, s.fingerprint))
                    continue
                res.updated_in_outlook += 1
                res.ops.append(("link", s.note_id, upd.entry_id, upd.gid, upd.modified, s.fingerprint, upd.store_id))
            elif remote_changed:
                res.updated_notes += 1
                res.ops.append(("pull", s.note_id, a, s.fingerprint))
            elif a.entry_id != r.outlook_id or a.store_id != r.outlook_store:
                res.ops.append(("link", s.note_id, a.entry_id, a.gid, a.modified, s.fingerprint, a.store_id))
        else:
            # an Underlay Notes reminder that isn't in Outlook yet (skip ones long gone)
            if r.repeat == "none" and (r.done or reminders.parse(r.at) < start):
                continue
            if getattr(backend, "read_only", False):    # a calendar link: nothing can be sent there
                continue
            a = backend.create(appt_data(s, st))
            res.created_in_outlook += 1
            linked.add(a.gid)
            res.ops.append(("link", s.note_id, a.entry_id, a.gid, a.modified, s.fingerprint, a.store_id))

    # 3. Outlook appointments Underlay Notes doesn't know yet become notes
    for gid, a in window.items():
        if gid in linked or gid in ignored or a.cancelled:
            continue
        res.new_notes += 1
        res.ops.append(("new_note", a))

    res.ops.append(("ignored", sorted(ignored)[-MAX_IGNORED:]))
    skipped = getattr(backend, "skipped", None) or {}
    if not window and skipped:
        res.error = _("Outlook has appointments but wouldn't hand {n} of them over ({codes}). Use "
                      "'Copy diagnosis' in Outlook settings and send the text to whoever set this up.").format(
            n=sum(skipped.values()), codes=", ".join(sorted(skipped)))
    if not window and hasattr(backend, "list_calendars"):
        try:
            res.calendars = backend.list_calendars(start, end)
        except Exception as e:  # noqa: BLE001 - only an explanation, never fatal
            log.error("Listing calendars failed: %s", type(e).__name__)
    return res


def linked_elsewhere(r: Optional[Reminder], source: str) -> bool:
    """True if this reminder is linked to the other calendar (Outlook vs Google). Those are left
    alone, so running the other build on the same notes never mixes the two up."""
    if r is None or not r.outlook_gid:
        return False
    return (r.link_source or "outlook") != source


def _reminder_from_appt(a: Appt, settings: dict, base: Optional[Reminder] = None,
                        source: str = "outlook") -> Reminder:
    r = replace(base) if base else Reminder()
    r.link_source = source
    r.at = reminders.fmt(a.start)
    r.repeat = a.repeat if a.repeat in reminders.REPEATS else "none"
    r.anchor_day = a.start.day
    r.duration_min = a.duration
    r.all_day = a.all_day
    r.outlook_id, r.outlook_gid, r.outlook_modified = a.entry_id, a.gid, a.modified
    r.outlook_store = a.store_id
    if base is None or base.from_outlook:
        r.from_outlook = base.from_outlook if base else True
        r.lead_min = a.reminder_min if a.reminder_set else 0
        r.alert = bool(settings["alert"] and a.reminder_set)
    if base is not None and base.at != r.at:
        r.done = False
        r.snoozed_until = 0.0
    return r


def apply_result(store, res: SyncResult, settings: dict, place_note=None,
                 source: str = "outlook", label: str = OUTLOOK_LABEL) -> list[str]:
    """Apply a sync result to the store on the main thread. Returns ids of changed notes.
    Notes the user edited while the sync ran are left alone (the next sync picks them up).
    source/label: "outlook"/"Outlook" or "google"/"Google Calendar"."""
    changed: list[str] = []
    out_settings = store.settings.setdefault(source, {})
    for op in res.ops:
        kind = op[0]
        if kind == "clear_tombstone":
            _, gid, entry = op
            out_settings["tombstones"] = [t for t in out_settings.get("tombstones", [])
                                          if not (t.get("gid") == gid and t.get("entry_id") == entry)]
        elif kind == "ignored":
            out_settings["ignored"] = op[1]
        elif kind == "link":
            _, nid, entry, gid, modified, fp, store_id = op
            n = store.notes.get(nid)
            if n and n.reminder and reminders.fingerprint(n) == fp:
                n.reminder.outlook_id, n.reminder.outlook_gid = entry, gid
                n.reminder.outlook_store = store_id
                n.reminder.outlook_modified, n.reminder.synced_hash = modified, fp
                n.reminder.link_source = source
                changed.append(nid)
        elif kind == "pull":
            _, nid, a, fp = op
            n = store.notes.get(nid)
            if not n or not n.reminder or reminders.fingerprint(n) != fp:
                continue
            n.title = a.subject[:2000]
            n.text, items = parse_body(a.body, n.is_checklist)
            if n.is_checklist:
                n.checklist = items
            n.reminder = _reminder_from_appt(a, settings, n.reminder, source)
            n.reminder.synced_hash = reminders.fingerprint(n)
            n.touch()
            changed.append(nid)
        elif kind == "remote_deleted":
            _, nid, fp = op
            n = store.notes.get(nid)
            if not n or not n.reminder or reminders.fingerprint(n) != fp:
                continue
            if n.reminder.from_outlook and not n.on_desktop:
                store.notes.pop(nid, None)
            else:
                n.reminder = None
            changed.append(nid)
        elif kind == "new_note":
            a: Appt = op[1]
            if any(x.reminder and x.reminder.outlook_gid == a.gid for x in store.notes.values()):
                continue
            n = Note(title=a.subject[:2000], color="BLUE", labels=[label],
                     on_desktop=bool(settings["on_desktop"]), geometry=Geometry())
            n.text, _items = parse_body(a.body, False)
            n.reminder = _reminder_from_appt(a, settings, source=source)
            n.reminder.synced_hash = reminders.fingerprint(n)
            if n.on_desktop and place_note:
                place_note(n)
            store.notes[n.id] = n
            changed.append(n.id)
    return changed


def cleanup_old_outlook_notes(store, now: Optional[datetime] = None) -> list[str]:
    """Outlook-made notes disappear once their appointment is over (only here, never in Outlook).
    Kept: repeating ones (they move on), and ones he kept on purpose: on the desktop, pinned,
    or changed in Underlay Notes."""
    now = now or datetime.now()
    gone = []
    for nid, n in list(store.notes.items()):
        r = n.reminder
        if not r or not r.from_outlook or r.repeat != "none":
            continue
        if n.on_desktop or n.pinned or reminders.fingerprint(n) != r.synced_hash:
            continue
        ends = reminders.parse(r.at) + timedelta(minutes=max(0, r.duration_min))
        if ends < now:
            store.notes.pop(nid)
            gone.append(nid)
    return gone


# ------------------------------------------------------------------ real Outlook (COM)

# Outlook recurrence types
_olDaily, _olWeekly, _olMonthly, _olYearly = 0, 1, 2, 5
_WEEKDAYS_MASK = 2 | 4 | 8 | 16 | 32
_DAY_BIT = {0: 2, 1: 4, 2: 8, 3: 16, 4: 32, 5: 64, 6: 1}   # Python weekday -> Outlook olDaysOfWeek


class OutlookNotFound(Exception):
    pass


def outlook_running() -> Optional[bool]:
    """Is classic Outlook (OUTLOOK.EXE) running? None if Windows wouldn't say."""
    import subprocess
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq OUTLOOK.EXE", "/NH"], capture_output=True, text=True,
                           timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "outlook.exe" in r.stdout.lower()
    except Exception:  # noqa: BLE001
        return None


# Outlook that has to start first (with add-ins such as iCloud) can take a while before it answers
COLD_START_TRIES = 6
COLD_START_WAIT_S = 6.0


def _running_outlooks() -> list[str]:
    """Which Outlook programs are running: classic (OUTLOOK.EXE) and/or the new app (olk.exe)."""
    import subprocess
    out = []
    for exe in ("OUTLOOK.EXE", "olk.exe"):
        try:
            r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"], capture_output=True, text=True,
                               timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            running = exe.lower() in r.stdout.lower()
        except Exception:  # noqa: BLE001
            running = None
        out.append(f"{exe} running: {running}")
    return out


def _safe(obj, name: str, default):
    try:
        return getattr(obj, name)
    except Exception:  # noqa: BLE001 - Outlook can refuse single properties (security, corrupt items)
        return default


# COM error codes seen with Outlook automation, with a plain explanation
_HR_CLASS_MISSING = (-2147221005, -2147221164)        # CO_E_CLASSSTRING, REGDB_E_CLASSNOTREG
_HR_RIGHTS = (-2146959355,)                             # CO_E_SERVER_EXEC_FAILURE
_HR_BUSY = (-2147418111, -2147023174, -2147417846)      # RPC_E_CALL_REJECTED, RPC server gone, RPC_E_SERVERCALL_RETRYLATER
_HR_DENIED = (-2147024891,)                             # E_ACCESSDENIED


def com_error_code(e: Exception) -> Optional[int]:
    """The HRESULT of a pywintypes.com_error (or the inner one Outlook reports), if any."""
    args = getattr(e, "args", ())
    if len(args) >= 1 and isinstance(args[0], int):
        hr = args[0]
        if hr == -2147352567 and len(args) >= 3 and isinstance(args[2], tuple) and len(args[2]) >= 6 \
                and isinstance(args[2][5], int) and args[2][5]:
            return args[2][5]      # DISP_E_EXCEPTION: the real code is inside
        return hr
    return None


def explain_error(e: Exception) -> str:
    """A short, plain explanation for the status line. Never contains note contents."""
    if isinstance(e, OutlookNotFound):
        cause = e.__cause__
        hr = com_error_code(cause) if cause is not None else None
        if hr is None:
            return str(e)
        if hr in _HR_CLASS_MISSING + _HR_RIGHTS + _HR_BUSY + _HR_DENIED:
            return explain_error(cause)
        return str(e) + " " + _("(error code {code})").format(code=f"0x{hr & 0xFFFFFFFF:08X}")
    hr = com_error_code(e)
    if hr in _HR_CLASS_MISSING:
        return _("Classic Outlook wasn't found on this PC. The new Outlook app doesn't work with this sync.")
    if hr in _HR_RIGHTS:
        return _("Outlook and Underlay Notes run with different rights. Start both normally "
                 "(not 'Run as administrator').")
    if hr in _HR_BUSY:
        return _("Outlook was busy or didn't answer. It will try again in a few minutes.")
    if hr in _HR_DENIED:
        return _("Outlook refused access. If Outlook shows a question about a program wanting access, choose Allow.")
    if hr is not None:
        desc = ""
        args = getattr(e, "args", ())
        if len(args) >= 3 and isinstance(args[2], tuple) and len(args[2]) >= 3 and isinstance(args[2][2], str):
            desc = args[2][2].strip()[:160]      # Outlook's own error text
        code = f"0x{hr & 0xFFFFFFFF:08X}"
        return _("Outlook reported an error ({code}).").format(code=code) + (f" {desc}" if desc else "")
    return _("Outlook sync failed ({name}).").format(name=type(e).__name__)


CONNECT_TRIES = 3
CONNECT_WAIT_S = 4.0
STOP = threading.Event()        # set when Underlay Notes quits, so waiting for Outlook stops at once


def _wait_or_stop(seconds: float):
    if STOP.wait(seconds):
        raise OutlookNotFound("Underlay Notes is quitting")


def connect_with_retry(dispatch, tries: int = CONNECT_TRIES, wait_s: float = CONNECT_WAIT_S, sleep=_wait_or_stop):
    """Open Outlook and its main calendar. Outlook that is still starting, closing or showing a
    dialog often refuses the first try, so try a few times before giving up. A missing Outlook
    (wrong class) won't fix itself, so that gives up straight away."""
    for attempt in range(1, tries + 1):
        try:
            app = dispatch("Outlook.Application")
            ns = app.GetNamespace("MAPI")
            try:
                # Log on to the default profile without a dialog. Needed when Outlook was closed and is now
                # starting in the background, where a profile question would never be seen; no effect otherwise.
                ns.Logon("", "", False, False)
            except Exception:  # noqa: BLE001 - already logged on, or nothing to do
                pass
            return app, ns, ns.GetDefaultFolder(9)   # olFolderCalendar
        except Exception as e:  # noqa: BLE001
            code = com_error_code(e)
            log.warning("Opening Outlook failed (try %d of %d): %s", attempt, tries,
                        f"0x{code & 0xFFFFFFFF:08X}" if code is not None else type(e).__name__)
            if attempt == tries or code in _HR_CLASS_MISSING:
                raise
            sleep(wait_s)


class ComBackend:
    """Talks to classic Outlook. Create it on the sync thread (COM is per-thread)."""

    def __init__(self, calendars: Optional[list] = None, was_running: Optional[bool] = None):
        try:
            import pythoncom
            import win32com.client
            # pywin32 loads this behind the scenes to turn Outlook's dates into Python dates.
            # Importing it here makes sure the packaged exe includes it.
            import win32timezone  # noqa: F401
        except ImportError as e:
            raise OutlookNotFound(_("Outlook sync needs Windows with classic Outlook installed.")) from e
        self._pythoncom = pythoncom
        pythoncom.CoInitialize()
        try:
            if was_running is False:    # Outlook is closed: it starts in the background, give it time
                self.app, self.ns, self.cal = connect_with_retry(win32com.client.Dispatch, COLD_START_TRIES,
                                                                 COLD_START_WAIT_S)
            else:
                self.app, self.ns, self.cal = connect_with_retry(win32com.client.Dispatch)
        except Exception as e:  # noqa: BLE001 - pywintypes.com_error and friends
            pythoncom.CoUninitialize()
            raise OutlookNotFound(_("Classic Outlook could not be opened. Is it installed and set up?")) from e
        self.folders = self._resolve_folders(calendars or [])

    def _resolve_folders(self, calendars: list) -> list:
        """The chosen calendars, or every calendar Outlook has (main calendar first)."""
        found = []
        for c in calendars:
            try:
                found.append(self.ns.GetFolderFromID(c.get("entry_id", ""), c.get("store_id", "")))
            except Exception:  # noqa: BLE001 - calendar removed or data file not loaded
                log.warning("A chosen Outlook calendar wasn't found")
        if found:
            return found
        try:
            every = [f for f, _store in self._all_calendar_folders()]
        except Exception as e:  # noqa: BLE001
            log.warning("Listing Outlook calendars failed: %s", type(e).__name__)
            every = []
        return every or [self.cal]

    def _all_calendar_folders(self) -> list:
        """(folder, data file name) for every calendar in every Outlook data file, main calendar first.

        Walks each data file's folders instead of only asking for its standard calendar: add-ins
        like iCloud for Windows keep their calendars as ordinary folders that Outlook doesn't
        register as "the" calendar of that data file."""
        out, seen = [], set()
        default_id = str(_safe(self.cal, "EntryID", ""))

        def add(folder, store_name):
            try:
                eid = str(folder.EntryID)
                if eid in seen or int(folder.DefaultItemType) != 1:     # olAppointmentItem
                    return
                seen.add(eid)
                out.append((folder, store_name))
            except Exception as e:  # noqa: BLE001
                log.warning("Calendar skipped: %s", type(e).__name__)

        def walk(folder, store_name, skip_ids, depth, budget):
            if depth > 5 or budget[0] <= 0:
                return
            try:
                subs = list(folder.Folders)
            except Exception:  # noqa: BLE001
                return
            for sub in subs:
                budget[0] -= 1
                if budget[0] <= 0:
                    return
                try:
                    if str(sub.EntryID) in skip_ids:         # Deleted Items: old calendars don't count
                        continue
                except Exception:  # noqa: BLE001
                    continue
                add(sub, store_name)
                walk(sub, store_name, skip_ids, depth + 1, budget)

        for store in self.ns.Stores:
            name = str(_safe(store, "DisplayName", "?"))
            skip = set()
            try:
                skip.add(str(store.GetDefaultFolder(3).EntryID))     # olFolderDeletedItems
            except Exception:  # noqa: BLE001
                pass
            try:
                add(store.GetDefaultFolder(9), name)                  # the standard calendar, if any
            except Exception:  # noqa: BLE001
                pass
            try:
                walk(store.GetRootFolder(), name, skip, 0, [800])
            except Exception:  # noqa: BLE001 - stores without folders we can read
                pass
        out.sort(key=lambda fs: str(fs[0].EntryID) != default_id)
        return out

    def close(self):
        self.cal = self.ns = self.app = None
        self.folders = []
        self._pythoncom.CoUninitialize()

    # Restrict() wants dates in the user's own Windows date format
    @staticmethod
    def _restrict_date(dt: datetime) -> str:
        import ctypes
        from ctypes import wintypes

        class SYSTEMTIME(ctypes.Structure):
            _fields_ = [(n, wintypes.WORD) for n in ("wYear", "wMonth", "wDayOfWeek", "wDay", "wHour",
                                                     "wMinute", "wSecond", "wMilliseconds")]
        st = SYSTEMTIME(dt.year, dt.month, 0, dt.day, dt.hour, dt.minute, 0, 0)
        k32 = ctypes.windll.kernel32
        dbuf, tbuf = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80)
        k32.GetDateFormatEx(None, 0x1, ctypes.byref(st), None, dbuf, 80, None)    # DATE_SHORTDATE
        k32.GetTimeFormatEx(None, 0x2, ctypes.byref(st), None, tbuf, 80)          # TIME_NOSECONDS
        return f"{dbuf.value} {tbuf.value}"

    @staticmethod
    def _local(dt) -> datetime:
        # Outlook hands out local times; pywin32 labels them UTC. Keep the wall-clock values.
        return datetime(dt.year, dt.month, dt.day, dt.hour, dt.minute)

    def _to_appt(self, it) -> Optional[Appt]:
        try:
            if int(it.Class) != 26:      # olAppointment
                return None
            repeat, recurring = "none", bool(it.IsRecurring)
            if recurring:
                try:
                    p = it.GetRecurrencePattern()
                    rt, iv = int(p.RecurrenceType), int(p.Interval or 1)
                    if iv == 1:
                        if rt == _olDaily:
                            repeat = "daily"
                        elif rt == _olWeekly:
                            mask = int(p.DayOfWeekMask)
                            repeat = "weekdays" if mask == _WEEKDAYS_MASK else ("weekly" if mask & (mask - 1) == 0
                                                                                else "none")
                        elif rt == _olMonthly:
                            repeat = "monthly"
                        elif rt == _olYearly:
                            repeat = "yearly"
                except Exception:  # noqa: BLE001
                    repeat = "none"
            start = self._local(it.Start)
            # everything below is optional: one field Outlook won't give must not lose the appointment
            status = int(_safe(it, "MeetingStatus", 0) or 0)
            modified = _safe(it, "LastModificationTime", None)
            return Appt(
                gid=str(_safe(it, "GlobalAppointmentID", "") or ""), entry_id=str(_safe(it, "EntryID", "") or ""),
                subject=str(_safe(it, "Subject", "") or ""), body=str(_safe(it, "Body", "") or "")[:MAX_BODY],
                start=start, duration=int(_safe(it, "Duration", 30) or 30),
                all_day=bool(_safe(it, "AllDayEvent", False)),
                reminder_set=bool(_safe(it, "ReminderSet", False)),
                reminder_min=int(_safe(it, "ReminderMinutesBeforeStart", 0) or 0),
                repeat=repeat, recurring=recurring,
                modified=self._local(modified).timestamp() if modified is not None else start.timestamp(),
                is_meeting=status != 0,      # anything involving other people stays read-only
                cancelled=status in (5, 7),
            )
        except Exception as e:  # noqa: BLE001
            code = com_error_code(e)
            key = f"0x{code & 0xFFFFFFFF:08X}" if code is not None else type(e).__name__
            skipped = self.__dict__.setdefault("skipped", {})
            skipped[key] = skipped.get(key, 0) + 1
            log.error("Outlook item skipped: %s", key)
            return None

    def list_window(self, start: datetime, end: datetime) -> list[Appt]:
        out = []
        for folder in self.folders:
            out += self._list_folder(folder, start, end)
        return out

    def _list_folder(self, folder, start: datetime, end: datetime) -> list[Appt]:
        try:
            found = self._list_restricted(folder, start, end)
            if found or int(folder.Items.Count) == 0:
                return self._tag(found, folder)
            # the filter found nothing in a calendar that isn't empty: make sure by looking ourselves
        except Exception as e:  # noqa: BLE001
            # Some Windows date formats trip Outlook's filter; walk the calendar instead
            code = com_error_code(e)
            log.warning("Outlook date filter failed (%s); using the slower full scan",
                        f"0x{code & 0xFFFFFFFF:08X}" if code is not None else type(e).__name__)
        return self._tag(self._list_scan(folder, start, end), folder)

    @staticmethod
    def _tag(appts: list[Appt], folder) -> list[Appt]:
        try:
            sid = str(folder.StoreID or "")
        except Exception:  # noqa: BLE001
            sid = ""
        for a in appts:
            a.store_id = sid
        return appts

    def list_calendars(self, start: datetime, end: datetime) -> list[dict]:
        """Every calendar in every Outlook data file, with how many appointments it has in the window."""
        default_id = str(self.cal.EntryID)
        out = []
        for folder, store_name in self._all_calendar_folders():
            try:
                eid = str(folder.EntryID)
                out.append({"entry_id": eid, "store_id": str(folder.StoreID), "name": str(folder.Name),
                            "store": store_name, "total": int(folder.Items.Count),
                            "upcoming": len(self._list_folder(folder, start, end)), "default": eid == default_id})
            except Exception as e:  # noqa: BLE001
                log.warning("Calendar skipped: %s", type(e).__name__)
        return out

    def diagnose(self, start: datetime, end: datetime) -> str:
        """A plain-text report for remote help. Contains no appointment titles or texts."""
        import platform
        lines = [f"Window: {start:%Y-%m-%d %H:%M} .. {end:%Y-%m-%d %H:%M}",
                 f"Windows: {platform.platform()}",
                 f"Outlook version: {_safe(self.app, 'Version', '?')}",
                 f"Profile: {_safe(self.ns, 'CurrentProfileName', '?')}",
                 f"Date filter sample: {self._restrict_date(start)!r}"]
        lines += _running_outlooks()
        try:
            lines.append("Data files: " + ", ".join(str(_safe(st, "DisplayName", "?")) for st in self.ns.Stores))
        except Exception as e:  # noqa: BLE001
            lines.append(f"Data files: error {explain_error(e)}")
        try:
            cals = self._all_calendar_folders()
        except Exception as e:  # noqa: BLE001
            return "\n".join(lines + [f"Listing calendars failed: {explain_error(e)}"])
        lines.append(f"Calendars: {len(cals)}")
        default_id = str(_safe(self.cal, "EntryID", ""))
        for folder, store in cals:
            name = f"{_safe(folder, 'Name', '?')} [{store}]" + ("  (main)" if str(folder.EntryID) == default_id else "")
            lines.append("")
            lines.append(f"* {name}")
            try:
                lines.append(f"  items in total: {int(folder.Items.Count)}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"  items in total: error {explain_error(e)}")
            self.skipped = {}
            try:
                r = self._list_restricted(folder, start, end)
                lines.append(f"  in window via filter: {len(r)}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"  in window via filter: error {explain_error(e)}")
            try:
                sc = self._list_scan(folder, start, end)
                lines.append(f"  in window via full scan: {len(sc)}")
                for a in sorted(sc, key=lambda x: x.start)[:5]:
                    lines.append(f"    {a.start:%Y-%m-%d %H:%M}  {'recurring ' + a.repeat if a.recurring else ''}"
                                 f"{'  meeting' if a.is_meeting else ''}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"  in window via full scan: error {explain_error(e)}")
            if self.skipped:
                lines.append(f"  items Outlook wouldn't give: {self.skipped}")
        return "\n".join(lines)

    def _list_restricted(self, folder, start: datetime, end: datetime) -> list[Appt]:
        items = folder.Items
        items.Sort("[Start]")
        items.IncludeRecurrences = True
        flt = f"[Start] >= '{self._restrict_date(start)}' AND [Start] <= '{self._restrict_date(end)}'"
        found = items.Restrict(flt)
        out, it, n = [], found.GetFirst(), 0
        while it is not None and n < 5000:
            a = self._to_appt(it)
            if a is not None:
                out.append(a)
            it = found.GetNext()
            n += 1
        return out

    def _list_scan(self, folder, start: datetime, end: datetime) -> list[Appt]:
        """Every item once (series as one master), filtered here; series get their next occurrence."""
        items = folder.Items
        items.IncludeRecurrences = False
        out, it, n = [], items.GetFirst(), 0
        while it is not None and n < 20000:
            a = self._to_appt(it)
            if a is not None:
                if not a.recurring:
                    if start <= a.start <= end:
                        out.append(a)
                elif a.repeat != "none":
                    nxt = reminders.next_after(reminders.make(a.start, a.repeat), start)
                    if nxt is not None and nxt <= end:
                        a.start = nxt
                        out.append(a)
            it = items.GetNext()
            n += 1
        return out

    def _get(self, entry_id: str, gid: str, store_id: str = ""):
        if entry_id:
            try:
                return self.ns.GetItemFromID(entry_id, store_id) if store_id else self.ns.GetItemFromID(entry_id)
            except Exception:  # noqa: BLE001
                pass
        if gid and "'" not in gid:
            for folder in self.folders:
                try:
                    it = folder.Items.Restrict(f"[GlobalAppointmentID] = '{gid}'").GetFirst()
                    if it is not None:
                        return it
                except Exception:  # noqa: BLE001
                    continue
        return None

    def lookup(self, entry_id: str, gid: str, store_id: str = "") -> Optional[Appt]:
        it = self._get(entry_id, gid, store_id)
        if it is None:
            return None
        try:
            # deleted appointments still resolve by EntryID; treat them as deleted
            if it.Parent.EntryID == self.ns.GetDefaultFolder(3).EntryID:    # olFolderDeletedItems
                return None
        except Exception:  # noqa: BLE001
            pass
        a = self._to_appt(it)
        if a is not None:
            a.store_id = store_id or self._store_of(it)
        return a

    @staticmethod
    def _store_of(it) -> str:
        try:
            return str(it.Parent.StoreID or "")
        except Exception:  # noqa: BLE001
            return ""

    def _fill(self, it, d: dict, new: bool) -> None:
        it.Subject = d["subject"]
        it.Body = d["body"]
        it.ReminderSet = d["reminder_set"]
        it.ReminderMinutesBeforeStart = d["reminder_min"]
        if new:
            cats = str(it.Categories or "")
            it.Categories = (cats + ", " if cats else "") + CATEGORY
        rep = d["repeat"]
        start: datetime = d["start"]
        if not new and it.IsRecurring:
            current = self._to_appt(it)
            if current is not None and current.repeat == rep and rep != "none":
                # same kind of series: only move the time of day, never the series' start date
                p = it.GetRecurrencePattern()
                p.StartTime = start
                p.Duration = d["duration"]
                return
            it.ClearRecurrencePattern()
        it.Start = start
        it.Duration = d["duration"]
        if rep == "none":
            return
        p = it.GetRecurrencePattern()
        if rep == "daily":
            p.RecurrenceType = _olDaily
        elif rep == "weekdays":
            p.RecurrenceType = _olWeekly
            p.DayOfWeekMask = _WEEKDAYS_MASK
        elif rep == "weekly":
            p.RecurrenceType = _olWeekly
            p.DayOfWeekMask = _DAY_BIT[start.weekday()]
        elif rep == "monthly":
            p.RecurrenceType = _olMonthly
            p.DayOfMonth = d.get("anchor_day") or start.day     # Outlook uses the last day in short months
        elif rep == "yearly":
            p.RecurrenceType = _olYearly
            p.MonthOfYear = start.month
            p.DayOfMonth = start.day
        p.NoEndDate = True

    def create(self, data: dict) -> Appt:
        folder = self.folders[0]       # the first chosen calendar (or Outlook's default)
        it = folder.Items.Add(1)       # olAppointmentItem
        self._fill(it, data, new=True)
        it.Save()
        a = self._to_appt(it)
        a.store_id = self._store_of(it)
        return a

    def update(self, entry_id: str, gid: str, data: dict, store_id: str = "") -> Optional[Appt]:
        it = self._get(entry_id, gid, store_id)
        if it is None:
            return None
        self._fill(it, data, new=False)
        it.Save()
        a = self._to_appt(it)
        if a is not None:
            a.store_id = store_id or self._store_of(it)
        return a

    def delete(self, entry_id: str, gid: str, store_id: str = "") -> bool:
        it = self._get(entry_id, gid, store_id)
        if it is None:
            return False
        it.Delete()            # goes to Deleted Items, so it can be recovered
        return True
