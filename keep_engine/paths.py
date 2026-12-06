"""Where the app keeps its files.

Windows: %APPDATA%\\UnderlayNotes (notes, images, backups) and
%LOCALAPPDATA%\\UnderlayNotes (error log, lock file).
Other systems (development only): ~/.underlaynotes

Keep Engine 1.x used %APPDATA%\\KeepEngine and %LOCALAPPDATA%\\KeepEngine; migrate.py copies
those over once (see old_data_dir / old_local_dir).

UNDERLAY_HOME (or the older KEEPENGINE_HOME) points everything at one folder instead: used by
the tests and dev runs, never by the installed app.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from . import APP_ID, OLD_APP_ID

IS_WINDOWS = sys.platform == "win32"


def home_override() -> Optional[str]:
    return os.environ.get("UNDERLAY_HOME") or os.environ.get("KEEPENGINE_HOME") or None


def _root(env_var: str) -> Path:
    return Path(os.environ.get(env_var) or str(Path.home() / "AppData" / ("Roaming" if env_var == "APPDATA"
                                                                          else "Local")))


def _base(env_var: str) -> Path:
    override = home_override()
    if override:
        return Path(override)
    if IS_WINDOWS:
        return _root(env_var) / APP_ID
    return Path.home() / ".underlaynotes"


def data_dir() -> Path:
    p = _base("APPDATA")
    p.mkdir(parents=True, exist_ok=True)
    return p


def local_dir() -> Path:
    p = _base("LOCALAPPDATA")
    p.mkdir(parents=True, exist_ok=True)
    return p


def old_data_dir() -> Optional[Path]:
    """Keep Engine 1.x's data folder (not created here). None in test/dev runs with an override."""
    if home_override() or not IS_WINDOWS:
        return None
    return _root("APPDATA") / OLD_APP_ID


def old_local_dir() -> Optional[Path]:
    if home_override() or not IS_WINDOWS:
        return None
    return _root("LOCALAPPDATA") / OLD_APP_ID


def notes_file() -> Path:
    return data_dir() / "notes.dat"


def images_dir() -> Path:
    p = data_dir() / "images"
    p.mkdir(parents=True, exist_ok=True)
    return p


def backups_dir() -> Path:
    p = data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_file() -> Path:
    return local_dir() / "errors.log"


def lock_file() -> Path:
    return local_dir() / "instance.lock"
