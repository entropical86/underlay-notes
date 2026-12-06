"""One-time import of a Google Keep export from Google Takeout.

Never touches the network or a Google account: it only reads the zip file or
unzipped folder that the user picks.

The import file is treated as untrusted:
- the zip is never extracted to disk; members are read in memory with a
  hard size cap, so zip bombs and path tricks (../, C:\\, symlinks) can't
  write anywhere
- names that look like path tricks are rejected outright
- only real image files (checked by their first bytes, not the extension)
  are kept, and they are stored encrypted in the app's own folder
- note text is kept as plain text, HTML is stripped, never rendered
"""
from __future__ import annotations

import html
import json
import os
import posixpath
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable, Optional

from .i18n import _
from .model import ChecklistItem, Note, normalize_color

MAX_NOTE_FILE = 5 * 1024 * 1024        # a single note JSON/HTML file
MAX_IMAGE_FILE = 25 * 1024 * 1024      # a single attachment
MAX_TOTAL_READ = 3 * 1024 * 1024 * 1024
MAX_ENTRIES = 100_000

IMAGE_TYPES = {  # extension -> canonical extension
    "png": "png", "jpg": "jpg", "jpeg": "jpg", "gif": "gif", "webp": "webp", "bmp": "bmp",
}


class ImportError_(Exception):
    """Raised for problems that stop the whole import (bad zip, empty folder...)."""


class TooLarge(Exception):
    pass


# --------------------------------------------------------------------- sources

def _safe_name(name: str) -> Optional[str]:
    """Return a normalized posix path, or None if the name looks like a path trick."""
    n = name.replace("\\", "/")
    if not n or n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        return None
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts) or not parts:
        return None
    if any("\x00" in p for p in parts):
        return None
    return "/".join(parts)


class Source:
    """A Keep export: either a .zip file or an unzipped folder."""

    def __init__(self) -> None:
        self.total_read = 0
        self.rejected_names = 0

    def names(self) -> list[str]:
        raise NotImplementedError

    def _read_raw(self, name: str, limit: int) -> bytes:
        raise NotImplementedError

    def read(self, name: str, limit: int) -> bytes:
        data = self._read_raw(name, limit)
        self.total_read += len(data)
        if self.total_read > MAX_TOTAL_READ:
            raise ImportError_(_("The export is larger than this app accepts (3 GB)."))
        return data

    def close(self) -> None:
        pass


class ZipSource(Source):
    def __init__(self, path: Path):
        super().__init__()
        try:
            self.zf = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as e:
            raise ImportError_(_("This file is not a readable zip file.")) from e
        self._map: dict[str, zipfile.ZipInfo] = {}
        infos = self.zf.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ImportError_(_("The zip contains too many files."))
        for info in infos:
            if info.is_dir():
                continue
            safe = _safe_name(info.filename)
            if safe is None:
                self.rejected_names += 1
                continue
            # symlinks stored in zips (unix mode S_IFLNK) are skipped
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                self.rejected_names += 1
                continue
            self._map[safe] = info

    def names(self) -> list[str]:
        return list(self._map)

    def _read_raw(self, name: str, limit: int) -> bytes:
        info = self._map[name]
        if info.file_size > limit:
            raise TooLarge(name)
        with self.zf.open(info) as f:
            data = f.read(limit + 1)   # never trust the size in the header
        if len(data) > limit:
            raise TooLarge(name)
        return data

    def close(self) -> None:
        self.zf.close()


class FolderSource(Source):
    def __init__(self, path: Path):
        super().__init__()
        self.base = path.resolve()
        if not self.base.is_dir():
            raise ImportError_(_("This folder can't be opened."))
        self._map: dict[str, Path] = {}
        count = 0
        for root, dirs, files in os.walk(self.base, followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
            for fn in files:
                p = Path(root) / fn
                count += 1
                if count > MAX_ENTRIES:
                    raise ImportError_(_("The folder contains too many files."))
                if p.is_symlink():
                    self.rejected_names += 1
                    continue
                try:
                    rel = p.resolve().relative_to(self.base)
                except (ValueError, OSError):
                    self.rejected_names += 1
                    continue
                safe = _safe_name(rel.as_posix())
                if safe is None:
                    self.rejected_names += 1
                    continue
                self._map[safe] = p

    def names(self) -> list[str]:
        return list(self._map)

    def _read_raw(self, name: str, limit: int) -> bytes:
        p = self._map[name]
        if p.stat().st_size > limit:
            raise TooLarge(name)
        with open(p, "rb") as f:
            data = f.read(limit + 1)
        if len(data) > limit:
            raise TooLarge(name)
        return data


def open_source(path: Path) -> Source:
    path = Path(path)
    if path.is_dir():
        return FolderSource(path)
    if path.is_file():
        return ZipSource(path)
    raise ImportError_(_("The chosen file or folder does not exist."))


# --------------------------------------------------------------------- parsing

@dataclass
class ParsedNote:
    key: str
    origin: str                        # file name inside the export (for the summary)
    title: str = ""
    text: str = ""
    checklist: list[ChecklistItem] = field(default_factory=list)
    is_checklist: bool = False
    color: str = "DEFAULT"
    pinned: bool = False
    archived: bool = False
    trashed: bool = False
    labels: list[str] = field(default_factory=list)
    created: Optional[float] = None
    edited: Optional[float] = None
    attachments: list[str] = field(default_factory=list)   # names inside the export
    unsafe_attachments: int = 0


@dataclass
class ScanResult:
    notes: list[ParsedNote] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)   # (file, reason)
    rejected_names: int = 0

    @property
    def archived_count(self) -> int:
        return sum(1 for n in self.notes if n.archived and not n.trashed)


def _usec(v) -> Optional[float]:
    try:
        return int(v) / 1_000_000 if v is not None else None
    except (TypeError, ValueError):
        return None


def _as_str(v, limit: int = 1_000_000) -> str:
    return v[:limit] if isinstance(v, str) else ""


def _looks_like_keep_json(d) -> bool:
    if not isinstance(d, dict):
        return False
    keys = {"textContent", "listContent", "isTrashed", "isArchived", "userEditedTimestampUsec"}
    return bool(keys & d.keys())


def parse_json_note(name: str, data: bytes) -> Optional[ParsedNote]:
    try:
        d = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(_("not valid JSON"))
    if not _looks_like_keep_json(d):
        return None
    created = _usec(d.get("createdTimestampUsec"))
    stem = posixpath.splitext(posixpath.basename(name))[0]
    key = f"keep:c:{d['createdTimestampUsec']}" if created else f"keep:f:{stem}"
    pn = ParsedNote(key=key, origin=name)
    pn.title = _as_str(d.get("title"), 2000)
    pn.text = _as_str(d.get("textContent"))
    lst = d.get("listContent")
    if isinstance(lst, list) and lst:
        pn.is_checklist = True
        for item in lst[:5000]:
            if isinstance(item, dict):
                pn.checklist.append(ChecklistItem(_as_str(item.get("text"), 20000),
                                                  bool(item.get("isChecked"))))
    pn.color = normalize_color(_as_str(d.get("color")))
    pn.pinned = bool(d.get("isPinned"))
    pn.archived = bool(d.get("isArchived"))
    pn.trashed = bool(d.get("isTrashed"))
    labels = d.get("labels")
    if isinstance(labels, list):
        pn.labels = [_as_str(l.get("name"), 200) for l in labels[:100]
                     if isinstance(l, dict) and _as_str(l.get("name"))]
    pn.created = created
    pn.edited = _usec(d.get("userEditedTimestampUsec")) or created
    folder = posixpath.dirname(name)
    for att in (d.get("attachments") or [])[:200]:
        if isinstance(att, dict) and isinstance(att.get("filePath"), str):
            safe = _safe_name(posixpath.join(folder, att["filePath"]))
            if safe:
                pn.attachments.append(safe)
            else:
                pn.unsafe_attachments += 1
    return pn


class _KeepHTML(HTMLParser):
    """Pulls plain text out of a Keep HTML note. Nothing is ever rendered."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[set[str]] = []
        self.title = ""
        self.text_parts: list[str] = []
        self.labels: list[str] = []
        self.items: list[ChecklistItem] = []
        self.color = "DEFAULT"
        self.archived = False
        self.images: list[str] = []
        self._item_checked = False
        self._item_text: list[str] = []
        self._in_item = False

    def _in(self, cls: str) -> bool:
        return any(cls in s for s in self.stack)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        if tag in ("br",):
            if self._in("content") and not self._in_item:
                self.text_parts.append("\n")
            return
        if tag == "img" and a.get("src") and not a["src"].startswith(("http:", "https:", "data:")):
            self.images.append(a["src"])
            return
        if "note" in classes:
            for c in classes:
                if c != "note":
                    self.color = normalize_color(c)
        if "archived" in classes:
            self.archived = True
        if "listitem" in classes:
            self._in_item = True
            self._item_checked = "checked" in classes
            self._item_text = []
        if tag in ("meta", "link", "input", "hr"):
            return
        self.stack.append(classes)

    def handle_endtag(self, tag):
        if tag in ("br", "img", "meta", "link", "input", "hr"):
            return
        if self.stack:
            classes = self.stack.pop()
            if "listitem" in classes and self._in_item:
                self.items.append(ChecklistItem("".join(self._item_text).strip(), self._item_checked))
                self._in_item = False

    def handle_data(self, data):
        if self._in_item:
            if self._in("text"):
                self._item_text.append(data)
            return
        if self._in("label-name"):
            if data.strip():
                self.labels.append(data.strip())
        elif self._in("title") and not self._in("content"):
            self.title += data
        elif self._in("content"):
            self.text_parts.append(data)


def parse_html_note(name: str, data: bytes) -> Optional[ParsedNote]:
    text = data.decode("utf-8", errors="replace")
    if 'class="note' not in text and "class='note" not in text:
        return None
    p = _KeepHTML()
    try:
        p.feed(text)
        p.close()
    except Exception:  # noqa: BLE001 - malformed HTML
        raise ValueError(_("unreadable HTML"))
    stem = posixpath.splitext(posixpath.basename(name))[0]
    pn = ParsedNote(key=f"keep:f:{stem}", origin=name)
    pn.title = html.unescape(p.title).strip()[:2000]
    pn.text = "".join(p.text_parts).strip()
    if p.items:
        pn.is_checklist = True
        pn.checklist = p.items
    pn.color = p.color
    pn.archived = p.archived
    pn.labels = p.labels
    folder = posixpath.dirname(name)
    for src in p.images[:200]:
        safe = _safe_name(posixpath.join(folder, src))
        if safe:
            pn.attachments.append(safe)
        else:
            pn.unsafe_attachments += 1
    return pn


def scan(source: Source, progress: Optional[Callable[[int, int], None]] = None) -> ScanResult:
    names = source.names()
    res = ScanResult(rejected_names=source.rejected_names)
    json_stems = set()
    jsons = sorted(n for n in names if n.lower().endswith(".json"))
    htmls = sorted(n for n in names if n.lower().endswith(".html"))
    total = len(jsons) + len(htmls)
    done = 0
    for n in jsons:
        done += 1
        if progress:
            progress(done, total)
        try:
            pn = parse_json_note(n, source.read(n, MAX_NOTE_FILE))
        except TooLarge:
            res.failed.append((n, _("file too large")))
            continue
        except ValueError as e:
            res.failed.append((n, str(e)))
            continue
        if pn is not None:
            res.notes.append(pn)
            json_stems.add(posixpath.splitext(n)[0])
    for n in htmls:
        done += 1
        if progress:
            progress(done, total)
        if posixpath.splitext(n)[0] in json_stems:
            continue   # JSON wins; HTML is only the fallback
        try:
            pn = parse_html_note(n, source.read(n, MAX_NOTE_FILE))
        except TooLarge:
            res.failed.append((n, _("file too large")))
            continue
        except ValueError as e:
            res.failed.append((n, str(e)))
            continue
        if pn is not None:
            res.notes.append(pn)
    if not res.notes and not res.failed:
        raise ImportError_(_("No Google Keep notes were found here. Pick the Takeout zip "
                             "or the 'Keep' folder inside it."))
    return res


# --------------------------------------------------------------------- images

_MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
]


def sniff_image(data: bytes) -> Optional[str]:
    for magic, ext in _MAGIC:
        if data.startswith(magic):
            return ext
    if len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _find_attachment(source_names: set[str], wanted: str) -> Optional[str]:
    if wanted in source_names:
        return wanted
    # Takeout often says .jpeg in the JSON while the file is .jpg (or the reverse)
    stem, ext = posixpath.splitext(wanted)
    for alt in ("jpg", "jpeg", "png", "gif", "webp", "JPG", "JPEG", "PNG"):
        cand = f"{stem}.{alt}"
        if cand in source_names:
            return cand
    base = posixpath.basename(stem)
    for n in source_names:
        if posixpath.splitext(posixpath.basename(n))[0] == base:
            return n
    return None


# --------------------------------------------------------------------- apply

@dataclass
class Summary:
    imported: int = 0
    on_desktop: int = 0
    already_imported: int = 0
    trashed: int = 0
    archived_skipped: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    images: int = 0
    images_skipped: int = 0
    rejected_names: int = 0
    new_note_ids: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [_("Imported {n} note(s).").format(n=self.imported)]
        if self.on_desktop:
            out[0] = _("Imported {n} note(s) ({d} pinned, now on the desktop).").format(n=self.imported,
                                                                                        d=self.on_desktop)
        if self.images:
            out.append(_("Images copied: {n}.").format(n=self.images))
        skipped = []
        if self.already_imported:
            skipped.append(_("{n} already imported earlier").format(n=self.already_imported))
        if self.trashed:
            skipped.append(_("{n} in the Keep trash").format(n=self.trashed))
        if self.archived_skipped:
            skipped.append(_("{n} archived (you chose not to import them)").format(n=self.archived_skipped))
        if self.failed:
            skipped.append(_("{n} unreadable").format(n=len(self.failed)))
        if skipped:
            out.append(_("Skipped: {list}.").format(list="; ".join(skipped)))
        if self.images_skipped:
            out.append(_("Attachments skipped (missing, too large or not a normal image): {n}.")
                       .format(n=self.images_skipped))
        if self.rejected_names:
            out.append(_("Files ignored because their name or type looked unsafe: {n}.").format(n=self.rejected_names))
        return out


def apply(scan_result: ScanResult, source: Source, existing_keys: set[str],
          put_image: Callable[[bytes, str], str], add_note: Callable[[Note], None],
          include_archived: bool) -> Summary:
    s = Summary(failed=list(scan_result.failed), rejected_names=scan_result.rejected_names)
    names = set(source.names())
    seen = set(existing_keys)
    for pn in scan_result.notes:
        if pn.trashed:
            s.trashed += 1
            continue
        if pn.archived and not include_archived:
            s.archived_skipped += 1
            continue
        if pn.key in seen:
            s.already_imported += 1
            continue
        seen.add(pn.key)
        note = Note(
            title=pn.title, text=pn.text, checklist=pn.checklist, is_checklist=pn.is_checklist,
            color=pn.color, pinned=pn.pinned, archived=pn.archived, labels=pn.labels,
            on_desktop=pn.pinned and not pn.archived, source_key=pn.key,
        )
        if pn.created:
            note.created = pn.created
        if pn.edited:
            note.edited = pn.edited
        s.images_skipped += pn.unsafe_attachments
        for att in pn.attachments:
            real = _find_attachment(names, att)
            ext = posixpath.splitext(real or "")[1].lower().lstrip(".")
            if not real or ext not in IMAGE_TYPES:
                s.images_skipped += 1
                continue
            try:
                data = source.read(real, MAX_IMAGE_FILE)
            except TooLarge:
                s.images_skipped += 1
                continue
            kind = sniff_image(data)
            if kind is None:
                s.images_skipped += 1
                continue
            note.images.append(put_image(data, kind))
            s.images += 1
        add_note(note)
        s.imported += 1
        s.new_note_ids.append(note.id)
        if note.on_desktop:
            s.on_desktop += 1
    return s
