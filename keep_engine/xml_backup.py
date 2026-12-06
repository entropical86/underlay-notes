"""Readable XML backups of all notes, written to a folder you choose (e.g. one synced with Google Drive).

One file per day, UnderlayNotes-backup-YYYY-MM-DD.xml (Keep Engine 1.x: KeepEngine-backup-...), holding every note (text, checklist, colour,
labels, position, reminder), its images, and the settings minus anything secret (sign-in tokens).

Written safely, so a synced folder never sees a half or broken file:
1. the XML is built in memory and read back to check every note comes out the same;
2. it is written to a temporary file, flushed to disk, read back and compared byte for byte;
3. only then is it renamed to its real name (one atomic step).
Old Underlay Notes backups beyond the newest 30 are removed. Other files in the folder are never touched.
"""
from __future__ import annotations

import base64
import logging
import copy
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Callable, Optional

from .i18n import _
from .model import ChecklistItem, Geometry, Note, Reminder

log = logging.getLogger(__name__)

FORMAT = "1"
ROOT = "keepengine-backup"        # unchanged since Keep Engine, so old and new backups restore both ways
PREFIX = "UnderlayNotes-backup-"
# daily backups of this app, including the ones Keep Engine 1.x made (they count towards the 30 kept)
NAME_RE = re.compile(r"^(?:UnderlayNotes|KeepEngine)-backup-(\d{4}-\d{2}-\d{2})\.xml$")
KEEP = 30

# Settings worth restoring on a new PC. Calendar sections are left alone (they hold sign-ins
# and sync bookkeeping for that PC).
RESTORABLE_SETTINGS = ("look", "snap", "lock_positions", "reminder_defaults")
_SECRET_WORDS = ("token", "secret", "password", "client_id")

# characters XML 1.0 can't hold; strings with these (or \r, which parsers turn into \n) go in base64
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿\r]")


class BackupError(Exception):
    pass


@dataclass
class Loaded:
    notes: dict[str, Note]
    images: dict[str, bytes]
    settings: dict
    created: str
    app_version: str


# ---------------------------------------------------------------- helpers
def file_name(day: str) -> str:
    return f"{PREFIX}{day}.xml"


def today() -> str:
    return time.strftime("%Y-%m-%d")


def backups_in(folder: Path) -> list[Path]:
    """Underlay Notes' daily backups in folder, oldest first."""
    try:
        found = [(m.group(1), not p.name.startswith("KeepEngine"), p) for p in folder.iterdir()
                 if p.is_file() and (m := NAME_RE.match(p.name))]
    except OSError:
        return []
    return [p for _day, _new, p in sorted(found)]     # by date; on the moving day Keep Engine's first


def strip_secrets(settings: dict) -> dict:
    def clean(v):
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items()
                    if not any(w in str(k).lower() for w in _SECRET_WORDS)}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v
    return clean(copy.deepcopy(settings))


def _put_text(el: ET.Element, s: str) -> None:
    if _BAD_XML.search(s):
        el.set("enc", "base64")
        el.text = base64.b64encode(s.encode("utf-8", "surrogatepass")).decode("ascii")
    else:
        el.text = s


def _get_text(el: Optional[ET.Element]) -> str:
    if el is None:
        return ""
    if el.get("enc") == "base64":
        return base64.b64decode(el.text or "").decode("utf-8", "surrogatepass")
    return el.text or ""


_TYPES = {bool: "bool", int: "int", float: "float", str: "str", type(None): "none"}


def _put_value(el: ET.Element, v, like) -> None:
    """Write a field value. Its type is noted only when it differs from the field's usual type."""
    if type(v) is not type(like) and type(v) in _TYPES:
        el.set("t", _TYPES[type(v)])
    if v is None:
        return
    if isinstance(v, bool):
        el.text = "true" if v else "false"
    elif isinstance(v, float):
        el.text = repr(v)
    elif isinstance(v, str):
        _put_text(el, v)
    else:
        el.text = str(v)


def _get_value(el: ET.Element, like):
    t = el.get("t") or _TYPES.get(type(like), "str")
    s = _get_text(el)
    if t == "none":
        return None
    if t == "bool":
        return s == "true"
    if t == "int":
        return int(s)
    if t == "float":
        return float(s)
    return s


def _flat(parent: ET.Element, tag: str, obj) -> ET.Element:
    """A small dataclass (Geometry, Reminder) as one element with a child per field."""
    el = ET.SubElement(parent, tag)
    proto = type(obj)()
    for f in fields(obj):
        _put_value(ET.SubElement(el, f.name), getattr(obj, f.name), getattr(proto, f.name))
    return el


def _unflat(el: ET.Element, cls):
    proto = cls()
    kw = {}
    for f in fields(cls):
        c = el.find(f.name)
        if c is not None:
            kw[f.name] = _get_value(c, getattr(proto, f.name))
    return cls(**kw)


# ---------------------------------------------------------------- build / parse
_SIMPLE = ("title", "text", "is_checklist", "color", "pinned", "archived", "created", "edited",
           "on_desktop", "source_key", "view_top", "view_bottom", "caret")   # (older backups: no view_*)


def build(notes: list[Note], settings: dict, get_image: Callable[[str], Optional[bytes]],
          app_version: str, created: Optional[str] = None) -> bytes:
    root = ET.Element(ROOT, {"format": FORMAT, "app-version": app_version,
                             "created": created or time.strftime("%Y-%m-%dT%H:%M:%S"),
                             "notes": str(len(notes))})
    ET.SubElement(root, "readme").text = (
        "Underlay Notes backup. Restore it with the tray menu: Backup > Restore backup...")
    proto = Note(id="")
    nl = ET.SubElement(root, "notes")
    image_ids: list[str] = []
    for n in notes:
        ne = ET.SubElement(nl, "note", {"id": n.id})
        for name in _SIMPLE:
            _put_value(ET.SubElement(ne, name), getattr(n, name), getattr(proto, name))
        le = ET.SubElement(ne, "labels")
        for lab in n.labels:
            _put_text(ET.SubElement(le, "label"), lab)
        ce = ET.SubElement(ne, "checklist")
        for it in n.checklist:
            ie = ET.SubElement(ce, "item", {"checked": "true" if it.checked else "false"})
            _put_text(ie, it.text)
        me = ET.SubElement(ne, "images")
        for img in n.images:
            ET.SubElement(me, "image", {"ref": img})
            if img not in image_ids:
                image_ids.append(img)
        _flat(ne, "geometry", n.geometry)
        if n.reminder is not None:
            _flat(ne, "reminder", n.reminder)
    ie = ET.SubElement(root, "images")
    for img in image_ids:
        data = get_image(img)
        if data is None:
            continue            # image file already gone: the note keeps its reference
        e = ET.SubElement(ie, "image", {"id": img, "enc": "base64"})
        e.text = base64.b64encode(data).decode("ascii")
    se = ET.SubElement(root, "settings", {"encoding": "json"})
    _put_text(se, json.dumps(strip_secrets(settings), ensure_ascii=False, sort_keys=True))
    ET.indent(root, space=" ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def parse(data: bytes) -> Loaded:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise BackupError(_("This is not a readable XML file.")) from None
    if root.tag != ROOT:
        raise BackupError(_("This is not an Underlay Notes backup."))
    if root.get("format") != FORMAT:
        raise BackupError(_("This backup was made by a newer Underlay Notes. Update Underlay Notes first."))
    notes: dict[str, Note] = {}
    proto = Note()
    try:
        for ne in root.iterfind("notes/note"):
            kw = {"id": ne.get("id") or proto.id}
            for name in _SIMPLE:
                c = ne.find(name)
                if c is not None:
                    kw[name] = _get_value(c, getattr(proto, name))
            kw["labels"] = [_get_text(e) for e in ne.iterfind("labels/label")]
            kw["checklist"] = [ChecklistItem(_get_text(e), e.get("checked") == "true")
                               for e in ne.iterfind("checklist/item")]
            kw["images"] = [e.get("ref", "") for e in ne.iterfind("images/image") if e.get("ref")]
            g = ne.find("geometry")
            kw["geometry"] = _unflat(g, Geometry) if g is not None else Geometry()
            r = ne.find("reminder")
            kw["reminder"] = _unflat(r, Reminder) if r is not None else None
            n = Note(**kw)
            notes[n.id] = n
        images = {e.get("id", ""): base64.b64decode(e.text or "") for e in root.iterfind("images/image")}
        se = root.find("settings")
        settings = json.loads(_get_text(se)) if se is not None and _get_text(se) else {}
    except (ValueError, TypeError) as e:
        raise BackupError(_("The backup is damaged.")) from None
    if root.get("notes") is not None and str(len(notes)) != root.get("notes"):
        raise BackupError(_("The backup is incomplete."))
    return Loaded(notes, images, settings if isinstance(settings, dict) else {},
                  root.get("created", ""), root.get("app-version", ""))


def read(path: Path) -> Loaded:
    try:
        return parse(Path(path).read_bytes())
    except OSError as e:
        raise BackupError(_("The file could not be read.")) from None


# ---------------------------------------------------------------- write
def write(folder: Path, notes: list[Note], settings: dict, get_image: Callable[[str], Optional[bytes]],
          app_version: str, name: Optional[str] = None, keep: int = KEEP) -> Path:
    """Write a verified backup into folder and remove old ones. Returns the file's path.
    Raises BackupError (nothing in the folder changed) if anything goes wrong."""
    folder = Path(folder)
    if not folder.is_dir():
        raise BackupError(_("The folder {folder} does not exist.").format(folder=folder))
    data = build(notes, settings, get_image, app_version)
    back = parse(data)                                      # 1. same notes come back out?
    want = {n.id: n.to_dict() for n in notes}
    if {i: n.to_dict() for i, n in back.notes.items()} != want:
        raise BackupError(_("The backup did not check out, so nothing was written."))
    final = folder / (name or file_name(today()))
    tmp = folder / ("~" + final.name + ".tmp")
    try:
        with open(tmp, "wb") as f:                          # 2. temp file, flushed to disk
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if tmp.read_bytes() != data:
            raise BackupError(_("The file on disk did not match what was written."))
        for attempt in range(4):                            # 3. one atomic rename
            try:
                os.replace(tmp, final)
                break
            except PermissionError:
                if attempt == 3:                            # Drive or a virus scanner holds the old file
                    raise
                time.sleep(0.4)
    except OSError as e:
        log.error("XML backup write failed: %s", type(e).__name__)
        raise BackupError(_("Could not write in {folder}.").format(folder=folder)) from None
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    prune(folder, keep)
    return final


def prune(folder: Path, keep: int = KEEP) -> None:
    for p in backups_in(folder)[:-keep] if keep > 0 else []:
        try:
            p.unlink()
        except OSError:
            pass
