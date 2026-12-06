"""Moving over from Keep Engine 1.x (three separate exes) to Underlay Notes (one app).

What happens on the first start of Underlay Notes on a PC that had Keep Engine:

1. If Keep Engine is still running, Underlay Notes stops and asks to quit it first, so the two
   never write notes at the same time.
2. %APPDATA%\\KeepEngine is *copied* to %APPDATA%\\UnderlayNotes. notes.dat is copied last,
   under a temporary name, then renamed: if the copy is interrupted, the next start simply
   copies again. The old folder is left untouched as a safety copy (a short text file in it
   explains where the notes went). The notes stay encrypted the same way (Windows DPAPI is tied
   to the Windows user, not to the folder), so nothing has to be decrypted for the move.
3. Keep Engine's 'Start with Windows' entry is removed; if it was on, Underlay Notes' own entry
   is turned on instead.
4. Which Keep Engine exe was in use is read from that entry: KeepEngine-NL.exe means Dutch,
   KeepEngine-Google.exe means Google Calendar. app.py turns that into settings, but only for
   settings that were never chosen by hand.
"""
from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import APP_NAME, OLD_APP_ID, autostart, paths

log = logging.getLogger("keep_engine")

NOTES = "notes.dat"
README_NAME = "Moved to Underlay Notes.txt"


@dataclass
class Migration:
    copied: bool = False              # notes were copied over just now
    lang: Optional[str] = None        # "nl" when the Dutch exe was in use
    calendar: Optional[str] = None    # "google" when the Google exe was in use, "outlook" for the others
    autostart_moved: bool = False


def copy_data(old: Path, new: Path) -> bool:
    """Copy Keep Engine's data folder into the new one. Does nothing when the new folder already
    has notes, or the old one has none. Returns True when notes were copied."""
    if (new / NOTES).exists() or not (old / NOTES).is_file():
        return False
    new.mkdir(parents=True, exist_ok=True)
    for src in sorted(old.rglob("*")):
        rel = src.relative_to(old)
        if rel == Path(NOTES) or rel.name == README_NAME or src.is_symlink():
            continue
        dst = new / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
        elif src.is_file() and not dst.exists():      # left by an interrupted earlier copy: keep
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    tmp = new / (NOTES + ".moving")
    data = (old / NOTES).read_bytes()
    with open(tmp, "wb") as f:                        # on disk before it gets the real name
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if tmp.read_bytes() != data:                      # read back: exactly the same bytes
        tmp.unlink(missing_ok=True)
        raise OSError("copy of notes.dat differs")
    os.replace(tmp, new / NOTES)
    try:
        (old / README_NAME).write_text(
            f"Keep Engine is now called {APP_NAME}.\r\n\r\n"
            f"Your notes were copied to:\r\n{new}\r\n\r\n"
            "This folder is the old copy. It is no longer used; you can delete it once you are sure "
            f"{APP_NAME} shows all your notes.\r\n", encoding="utf-8")
    except OSError:
        pass
    return True


def flavor(command: str) -> tuple[Optional[str], Optional[str]]:
    """(language, calendar) of the Keep Engine exe in a 'Start with Windows' command."""
    c = command.lower().replace("_", "-")
    if "keepengine-nl" in c:
        return "nl", "outlook"
    if "keepengine-google" in c:
        return None, "google"
    if "keepengine" in c:
        return None, "outlook"
    return None, None


def old_instance_running() -> bool:
    """Keep Engine 1.x holds a lock file while it runs (and the lock is released when it quits
    or crashes)."""
    d = paths.old_local_dir()
    if d is None or not (d / "instance.lock").exists():
        return False
    from PySide6.QtCore import QLockFile
    lf = QLockFile(str(d / "instance.lock"))
    lf.setStaleLockTime(0)
    if lf.tryLock(0):
        lf.unlock()
        return False
    return True


def run() -> Migration:
    m = Migration()
    old = paths.old_data_dir()
    if old is not None:
        try:
            m.copied = copy_data(old, paths.data_dir())
        except OSError as e:
            log.error("Copying Keep Engine's notes failed: %s", type(e).__name__)
            raise
    cmd = autostart.read_value(OLD_APP_ID)
    if cmd:
        m.lang, m.calendar = flavor(cmd)
        try:
            autostart.delete_value(OLD_APP_ID)
            if not autostart.is_enabled():
                autostart.set_enabled(True)
            m.autostart_moved = True
        except OSError as e:
            log.error("Moving 'Start with Windows' failed: %s", type(e).__name__)
    return m
