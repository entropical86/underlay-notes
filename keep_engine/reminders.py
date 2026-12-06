"""Reminder scheduling: when is a reminder due, what comes next, how to describe it.

Times are stored as local wall-clock strings ("2026-11-10T14:30") so "every day at
8:00" stays at 8:00 across daylight-saving changes. Snoozes are absolute timestamps.
"""
from __future__ import annotations

import calendar
import hashlib
import time
from datetime import datetime, timedelta
from typing import Optional

from .i18n import _, locale
from .model import Note, Reminder

REPEATS = ("none", "daily", "weekdays", "weekly", "monthly", "yearly")
FMT = "%Y-%m-%dT%H:%M"


def repeat_label(key: str) -> str:
    return {
        "none": _("Does not repeat"), "daily": _("Every day"), "weekdays": _("Every weekday (Mon to Fri)"),
        "weekly": _("Every week"), "monthly": _("Every month"), "yearly": _("Every year"),
    }[key]


def parse(at: str) -> datetime:
    return datetime.strptime(at[:16], FMT)


def fmt(dt: datetime) -> str:
    return dt.strftime(FMT)


def make(dt: datetime, repeat: str = "none", **kw) -> Reminder:
    r = Reminder(at=fmt(dt.replace(second=0, microsecond=0)), repeat=repeat, anchor_day=dt.day, **kw)
    if r.repeat == "weekdays":
        r.at = fmt(_first_weekday(parse(r.at)))
    return r


def _first_weekday(dt: datetime) -> datetime:
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt


def _add_months(dt: datetime, months: int, anchor: int) -> datetime:
    m = dt.month - 1 + months
    y, m = dt.year + m // 12, m % 12 + 1
    day = min(anchor or dt.day, calendar.monthrange(y, m)[1])
    return dt.replace(year=y, month=m, day=day)


def step(dt: datetime, repeat: str, anchor: int) -> datetime:
    if repeat == "daily":
        return dt + timedelta(days=1)
    if repeat == "weekdays":
        return _first_weekday(dt + timedelta(days=1))
    if repeat == "weekly":
        return dt + timedelta(days=7)
    if repeat == "monthly":
        return _add_months(dt, 1, anchor)
    if repeat == "yearly":
        return _add_months(dt, 12, anchor)
    raise ValueError(repeat)


def next_after(r: Reminder, after: datetime) -> Optional[datetime]:
    """First occurrence strictly after `after` (None if it doesn't repeat and is past)."""
    dt = parse(r.at)
    if dt > after:
        return dt
    if r.repeat == "none":
        return None
    if r.repeat in ("daily", "weekly", "weekdays"):
        jump = (after - dt).days
        if r.repeat == "weekly":
            jump -= jump % 7
        elif r.repeat == "weekdays":
            jump = max(0, jump - 3)
        dt += timedelta(days=jump)
        if r.repeat == "weekdays":
            dt = _first_weekday(dt)
    for _i in range(2000):
        if dt > after:
            return dt
        dt = step(dt, r.repeat, r.anchor_day)
    return None


def alert_ts(r: Reminder) -> float:
    """When the popup should appear (snooze wins; otherwise `at` minus the lead time)."""
    if r.snoozed_until:
        return r.snoozed_until
    return parse(r.at).timestamp() - r.lead_min * 60


def is_due(r: Reminder, now: Optional[float] = None) -> bool:
    return not r.done and r.alert and alert_ts(r) <= (now or time.time())


def complete(r: Reminder, now: Optional[float] = None) -> None:
    """'Done' on the popup: repeating reminders move to the next time, others are marked done."""
    r.snoozed_until = 0.0
    if r.repeat == "none":
        r.done = True
        return
    nxt = next_after(r, datetime.fromtimestamp(now or time.time()))
    if nxt is None:
        r.done = True
    else:
        r.at = fmt(nxt)


def snooze(r: Reminder, minutes: int, now: Optional[float] = None) -> None:
    r.snoozed_until = (now or time.time()) + minutes * 60


def describe(r: Reminder, with_repeat: bool = True) -> str:
    dt = parse(r.at)
    loc = locale()
    today = datetime.now().date()
    if dt.date() == today:
        day = _("Today")
    elif dt.date() == today + timedelta(days=1):
        day = _("Tomorrow")
    else:
        day = loc.toString(dt.date(), "ddd d MMM" if dt.year == today.year else "ddd d MMM yyyy")
    text = f"{day}, " + (_("all day") if r.all_day else dt.strftime("%H:%M"))
    if r.snoozed_until and not r.done:
        text += " · " + _("snoozed until {t}").format(t=time.strftime("%H:%M", time.localtime(r.snoozed_until)))
    if with_repeat and r.repeat != "none":
        text += " · " + repeat_label(r.repeat).lower()
    return text


def title_stamp(r: Reminder) -> str:
    """The date shown in the title bar of a note with a reminder: 16/11/2026 09:00 (all day: just the date)."""
    dt = parse(r.at)
    return dt.strftime("%d/%m/%Y") if r.all_day else dt.strftime("%d/%m/%Y %H:%M")


def fingerprint(note: Note) -> str:
    """What the Outlook sync compares to see whether a note changed since the last sync."""
    r = note.reminder
    parts = [note.title, note.text, "\n".join(i.text for i in note.checklist)]
    if r:
        # for a series only the time of day matters: moving to the next occurrence isn't an edit
        when = r.at[11:16] if r.repeat != "none" else r.at
        parts += [when, r.repeat, str(r.duration_min)]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:24]
