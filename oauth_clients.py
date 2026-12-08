"""The app's own sign-in keys for Google and Microsoft, so people don't have to make their own.

They are not in the source code. build.bat bundles them when these files sit next to it:

- client_google.json      the "Desktop app" OAuth client file from Google Cloud Console
- client_microsoft.txt    the Application (client) ID of the app registered in Microsoft Entra
                          (a public client: there is no secret)

For desktop apps neither counts as a secret (Google and Microsoft both say so: anyone can take
them out of an installed app). They only say which app is asking; every person still signs in
and approves access themselves.

Without the files (dev runs, or a build without them) Google asks for a client file as before,
and Microsoft sign-in says it isn't set up in this copy.
"""
from __future__ import annotations

import logging
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

GOOGLE_FILE = "client_google.json"
MICROSOFT_FILE = "client_microsoft.txt"
_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _ignored() -> bool:
    """The tests set this, so a key file next to build.bat doesn't change what they check."""
    return bool(os.environ.get("UNDERLAY_IGNORE_BUILT_IN_KEYS"))


def bundle_dir() -> Path:
    """Where build.bat put the files: inside the exe, or the project folder in dev runs."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def google() -> Optional[tuple[str, str]]:
    p = bundle_dir() / GOOGLE_FILE
    if _ignored() or not p.is_file():
        return None
    from . import google_sync
    try:
        return google_sync.read_client_file(p.read_bytes()[:20_000])
    except (OSError, google_sync.GoogleError) as e:
        log.error("The built-in Google client file can't be used: %s", type(e).__name__)
        return None


@lru_cache(maxsize=1)
def microsoft() -> str:
    p = bundle_dir() / MICROSOFT_FILE
    try:
        cid = p.read_text(encoding="utf-8-sig").strip() if p.is_file() and not _ignored() else ""
    except OSError:
        cid = ""
    if cid and not _GUID.match(cid):
        log.error("The built-in Microsoft client id isn't an id")
        return ""
    return cid
