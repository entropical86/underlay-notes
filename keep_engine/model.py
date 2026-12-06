"""Note data model and colours."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Optional

# Keep colour names -> (background, header) hex. Keep's own palette, slightly
# softened so the notes sit nicely on top of a wallpaper.
COLORS: dict[str, tuple[str, str]] = {
    "DEFAULT":   ("#f8f8f6", "#ebebe8"),
    "RED":       ("#f6aea9", "#ee9a94"),
    "ORANGE":    ("#f8c88a", "#f2b56c"),
    "YELLOW":    ("#fff4a8", "#f7e98a"),
    "GREEN":     ("#d4f2b0", "#c1e898"),
    "TEAL":      ("#b4eedd", "#9de3cd"),
    "BLUE":      ("#cfe9f3", "#b8dcea"),
    "CERULEAN":  ("#aeccdc", "#98bdd0"),
    "PURPLE":    ("#d6c6f0", "#c5b0e8"),
    "PINK":      ("#f8d4e6", "#f1bfd8"),
    "BROWN":     ("#e5d6c5", "#d8c4ae"),
    "GRAY":      ("#e2e2e0", "#d2d2cf"),
}
COLOR_LABELS = {
    "DEFAULT": "White", "RED": "Red", "ORANGE": "Orange", "YELLOW": "Yellow",
    "GREEN": "Green", "TEAL": "Teal", "BLUE": "Blue", "CERULEAN": "Dark blue",
    "PURPLE": "Purple", "PINK": "Pink", "BROWN": "Brown", "GRAY": "Grey",
}
# Older/newer Keep exports use a few alternative names.
KEEP_COLOR_ALIASES = {"DARK_BLUE": "CERULEAN", "GREY": "GRAY", "WHITE": "DEFAULT"}

DEFAULT_NEW_COLOR = "YELLOW"


def normalize_color(name: Optional[str]) -> str:
    n = (name or "DEFAULT").upper()
    n = KEEP_COLOR_ALIASES.get(n, n)
    return n if n in COLORS else "DEFAULT"


def now_ts() -> float:
    return time.time()


@dataclass
class ChecklistItem:
    text: str = ""
    checked: bool = False


@dataclass
class Geometry:
    x: int = 100
    y: int = 100
    w: int = 260
    h: int = 240


@dataclass
class Reminder:
    at: str = ""                  # local wall-clock time "YYYY-MM-DDTHH:MM" (stays put across DST)
    repeat: str = "none"          # none | daily | weekdays | weekly | monthly | yearly
    anchor_day: int = 0           # day of the month for monthly/yearly repeats
    lead_min: int = 0             # alert this many minutes before `at` (Outlook-style)
    sound: str = "builtin:chime"
    volume: int = 80
    loop_sound: bool = False      # keep ringing until he responds (max 2 minutes)
    alert: bool = True            # show the Underlay Notes popup
    snoozed_until: float = 0.0
    done: bool = False
    duration_min: int = 30        # length of the Outlook appointment
    all_day: bool = False
    # Calendar link. The names say outlook for history; in the Google build they hold the
    # Google event id (outlook_id, outlook_gid) and calendar id (outlook_store).
    outlook_id: str = ""          # EntryID
    outlook_gid: str = ""         # GlobalAppointmentID (stable across moves)
    outlook_store: str = ""       # StoreID of the Outlook data file it lives in
    outlook_modified: float = 0.0 # Outlook's LastModificationTime at the last sync
    synced_hash: str = ""         # fingerprint of what was synced, to spot local edits
    from_outlook: bool = False    # made from a calendar appointment (Outlook or Google)
    link_source: str = ""         # which calendar the link above points to: "" / "outlook" or "google"


@dataclass
class Note:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    title: str = ""
    text: str = ""
    checklist: list[ChecklistItem] = field(default_factory=list)
    is_checklist: bool = False
    color: str = DEFAULT_NEW_COLOR
    pinned: bool = False
    archived: bool = False
    labels: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)   # image ids in the encrypted image store
    created: float = field(default_factory=now_ts)
    edited: float = field(default_factory=now_ts)
    on_desktop: bool = True
    geometry: Geometry = field(default_factory=Geometry)
    source_key: str = ""   # e.g. "keep:c:1612345678901234" for imported notes (dedupe)
    reminder: Optional[Reminder] = None
    # Where the note was scrolled to, so it reopens there. View state only: not part of the
    # content, never synced, and changing it doesn't count as editing the note.
    view_top: int = -1          # text: character at the top of the view; checklist: first visible item; -1 = top
    view_bottom: bool = False   # was scrolled all the way down: reopens at the end and follows new text
    caret: int = -1             # where the text cursor was (text notes)

    def touch(self) -> None:
        self.edited = now_ts()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Note":
        d = dict(d)
        d["checklist"] = [ChecklistItem(**_pick(i, ChecklistItem)) for i in d.get("checklist", [])]
        d["geometry"] = Geometry(**_pick(d.get("geometry") or {}, Geometry))
        d["color"] = normalize_color(d.get("color"))
        r = d.get("reminder")
        d["reminder"] = Reminder(**_pick(r, Reminder)) if isinstance(r, dict) and r.get("at") else None
        return cls(**_pick(d, cls))

    def display_title(self) -> str:
        if self.title.strip():
            return self.title.strip()
        body = self.text.strip() or next((i.text for i in self.checklist if i.text.strip()), "")
        first = body.splitlines()[0] if body else ""
        return (first[:40] + "…") if len(first) > 40 else (first or "(empty note)")


def _pick(d: dict, cls) -> dict:
    names = cls.__dataclass_fields__.keys()
    return {k: v for k, v in d.items() if k in names}
