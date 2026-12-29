"""Daily Bible story: one note on the desktop that gets a new uplifting story three times a day
(morning, afternoon, evening). The stories are retold in plain Dutch and live in
bible_morning.py, bible_afternoon.py and bible_evening.py, so nothing needs the internet.

Story format in those files:
    # Title | Book chapter:verses
    Story text (blank lines make new paragraphs).
    > A short closing thought.

Which story you get is worked out from the date, so there's nothing to keep track of: each day
moves one story further in each list. "Another story" shifts that list by one, for good.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta
from typing import Optional

from . import bible_afternoon, bible_evening, bible_morning

SLOTS = ("morning", "afternoon", "evening")
DEFAULT_TIMES = {"morning": "08:00", "afternoon": "13:00", "evening": "19:00"}
NOTE_COLOR = "BLUE"
# Lamplight: warm in the morning, fresh in the afternoon, amber in the evening
LIGHT = {"morning": "YELLOW", "afternoon": "TEAL", "evening": "ORANGE"}
SOURCE_KEY = "bible:daily"

ICON = {"morning": "☀️", "afternoon": "🌤️", "evening": "🌙"}
GREETING = {"morning": "Goedemorgen", "afternoon": "Goedemiddag", "evening": "Goedenavond"}
SLOT_NL = {"morning": "ochtendverhaal", "afternoon": "middagverhaal", "evening": "avondverhaal"}
DAYS_NL = ("maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag")
MONTHS_NL = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
             "oktober", "november", "december")


@dataclass(frozen=True)
class Story:
    title: str
    ref: str
    text: str
    thought: str


def parse(raw: str) -> list[Story]:
    stories: list[Story] = []
    head: Optional[tuple[str, str]] = None
    body: list[str] = []
    thought = ""

    def flush():
        if head is None:
            return
        paras = "\n".join(body).strip()
        paras = re.sub(r"\n{3,}", "\n\n", paras)
        stories.append(Story(head[0], head[1], paras, thought))

    for line in raw.splitlines():
        if line.startswith("# "):
            flush()
            title, _sep, ref = line[2:].partition("|")
            head, body, thought = (title.strip(), ref.strip()), [], ""
        elif line.startswith("> "):
            thought = line[2:].strip()
        elif head is not None:
            body.append(line.rstrip())
    flush()
    return stories


STORIES: dict[str, list[Story]] = {
    "morning": parse(bible_morning.RAW),
    "afternoon": parse(bible_afternoon.RAW),
    "evening": parse(bible_evening.RAW),
}


# ------------------------------------------------------------------ settings

def _hhmm(v, fallback: str) -> str:
    if isinstance(v, str) and re.fullmatch(r"\d{1,2}:\d{2}", v):
        h, m = (int(x) for x in v.split(":"))
        if 0 <= h < 24 and 0 <= m < 60:
            return f"{h:02d}:{m:02d}"
    return fallback


def normalize(raw, default_enabled: bool) -> dict:
    """Clean settings, whatever is (or isn't) stored."""
    raw = raw if isinstance(raw, dict) else {}
    times_raw = raw.get("times") if isinstance(raw.get("times"), dict) else {}
    times = {s: _hhmm(times_raw.get(s), DEFAULT_TIMES[s]) for s in SLOTS}
    if not (times["morning"] < times["afternoon"] < times["evening"]):
        times = dict(DEFAULT_TIMES)
    off_raw = raw.get("offset") if isinstance(raw.get("offset"), dict) else {}
    offset = {s: off_raw.get(s) if isinstance(off_raw.get(s), int) else 0 for s in SLOTS}
    enabled = raw.get("enabled")
    return {
        "enabled": enabled if isinstance(enabled, bool) else default_enabled,
        "times": times,
        "notify": raw.get("notify") if isinstance(raw.get("notify"), bool) else True,
        "note_id": raw.get("note_id") if isinstance(raw.get("note_id"), str) else "",
        "shown": raw.get("shown") if isinstance(raw.get("shown"), str) else "",
        "offset": offset,
    }


def valid_times(times: dict) -> bool:
    return all(_hhmm(times.get(s), "") for s in SLOTS) and \
        _hhmm(times["morning"], "") < _hhmm(times["afternoon"], "") < _hhmm(times["evening"], "")


# ------------------------------------------------------------------ which story, when

def current_slot(now: datetime, times: dict) -> tuple[date, str]:
    """The part of the day we're in. Before the morning time it's still last night's evening."""
    hhmm = now.strftime("%H:%M")
    for slot in reversed(SLOTS):
        if hhmm >= times[slot]:
            return now.date(), slot
    return now.date() - timedelta(days=1), "evening"


def next_change(now: datetime, times: dict) -> datetime:
    """When the next story arrives."""
    for slot in SLOTS:
        h, m = (int(x) for x in times[slot].split(":"))
        at = datetime.combine(now.date(), dtime(h, m))
        if at > now:
            return at
    h, m = (int(x) for x in times["morning"].split(":"))
    return datetime.combine(now.date() + timedelta(days=1), dtime(h, m))


def slot_key(day: date, slot: str) -> str:
    return f"{day.isoformat()}:{slot}"


# A fixed day and the place in each list that belongs to it. Leave these alone when adding stories:
# put new ones after the place the list has reached by then, so nobody's story jumps or comes back
# early. (2.1.3 did that from place 68, 30 Dec 2026: new and not yet shown stories take turns.)
NEW_FROM = date(2026, 12, 22)
NEW_INDEX = 60


def pick(day: date, slot: str, offset: int = 0) -> Story:
    lst = STORIES[slot]
    return lst[(NEW_INDEX + (day - NEW_FROM).days + offset) % len(lst)]


def dutch_date(day: date) -> str:
    return f"{DAYS_NL[day.weekday()]} {day.day} {MONTHS_NL[day.month - 1]}"


# In Lamplight the story note has no emoji: the note itself shows what is what (see is_calm).
def _caption(slot: str, day: date) -> str:
    return f"{SLOT_NL[slot].capitalize()}, {day.day} {MONTHS_NL[day.month - 1]}"


def is_calm(text: str) -> bool:
    """Is this a story written for Lamplight?"""
    return re.match(r"(Ochtend|Middag|Avond)verhaal, \d+ \w+\n\n", text) is not None


def note_title(story: Story, slot: str, calm: bool = False) -> str:
    if calm:
        return story.title
    return f"{ICON[slot]} {story.title}"


def note_text(story: Story, slot: str, day: date, calm: bool = False) -> str:
    if calm:
        return "\n\n".join(x for x in (_caption(slot, day), story.text, story.thought, story.ref) if x)
    parts = [f"{GREETING[slot]}! Je {SLOT_NL[slot]} voor {dutch_date(day)}.", story.text]
    if story.thought:
        parts.append(f"✨ {story.thought}")
    parts.append(f"📖 {story.ref}")
    return "\n\n".join(parts)
