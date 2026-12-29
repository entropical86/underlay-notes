"""Updates from the app's GitHub releases.

Once a day (and from the tray, "Check for updates") Underlay Notes asks GitHub for the newest
release. If it is newer, a notification and a tray item offer it. Updating:

1. downloads UnderlayNotes-Setup-<version>.exe and its .sha256 file from that release,
2. checks the download against the SHA-256 published next to it,
3. when this copy of the app is code-signed: also checks that the installer carries a valid
   Windows signature (WinVerifyTrust), so a tampered download never runs,
4. starts the installer quietly and quits; the installer waits until the app has closed,
   replaces it, and starts it again. Notes are in %APPDATA% and are never touched.

A copy that wasn't installed with the installer (a loose exe, a dev run) only opens the release
page. Only https and only GitHub's own addresses are used.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import APP_ID, __version__
from .i18n import _

log = logging.getLogger(__name__)

REPO = "entropical86/underlay-notes"        # github.com/<this>: where releases are published
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
INNO_APP_ID = "{8F2A6C1E-4B7D-4C1E-9E3A-2D5B7F9A1C42}"     # same as AppId in installer/UnderlayNotes.iss
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com", "github-releases.githubusercontent.com")
TIMEOUT_S = 30
MAX_INSTALLER = 400 * 1024 * 1024
CHECK_EVERY_S = 24 * 3600


class UpdateError(Exception):
    """str() is a plain explanation."""


@dataclass
class Release:
    version: str
    notes: str
    page: str
    installer_url: str = ""
    sha256_url: str = ""
    installer_name: str = ""


def parse_version(v: str) -> tuple[int, ...]:
    m = re.match(r"^\s*v?(\d+(?:\.\d+){0,3})", v or "")
    if not m:
        return ()
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(remote: str, local: str = __version__) -> bool:
    r, l_ = parse_version(remote), parse_version(local)
    if not r or not l_:
        return False
    width = max(len(r), len(l_))
    return r + (0,) * (width - len(r)) > l_ + (0,) * (width - len(l_))


def _allowed(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    return p.scheme == "https" and (p.hostname or "") in ALLOWED_HOSTS


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise UpdateError(_("The download was sent somewhere unexpected, so it was stopped."))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, opener: Optional[Callable] = None, accept: str = "application/octet-stream"):
    if not _allowed(url):
        raise UpdateError(_("The download was sent somewhere unexpected, so it was stopped."))
    req = urllib.request.Request(url, headers={"User-Agent": f"UnderlayNotes/{__version__}", "Accept": accept})
    if opener is None:
        opener = urllib.request.build_opener(_HttpsOnlyRedirects()).open
    return opener(req, timeout=TIMEOUT_S)


def latest(opener: Optional[Callable] = None) -> Optional[Release]:
    """The newest published release, or None when there is none yet."""
    try:
        with _open(API_LATEST, opener, accept="application/vnd.github+json") as resp:
            doc = json.loads(resp.read(2_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise UpdateError(_("GitHub answered with an error ({code}).").format(code=e.code)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        if isinstance(e, UpdateError):
            raise
        raise UpdateError(_("GitHub couldn't be reached. Is the internet connection working?")) from None
    if not isinstance(doc, dict) or doc.get("draft") or doc.get("prerelease"):
        return None
    version = ".".join(str(x) for x in parse_version(str(doc.get("tag_name", ""))))
    if not version:
        return None
    page = str(doc.get("html_url") or RELEASES_PAGE)
    rel = Release(version=version, notes=str(doc.get("body") or "")[:4000],
                  page=page if _allowed(page) else RELEASES_PAGE)
    want = f"UnderlayNotes-Setup-{version}.exe"
    for a in doc.get("assets") or []:
        if not isinstance(a, dict):
            continue
        name, url = str(a.get("name", "")), str(a.get("browser_download_url", ""))
        if not _allowed(url):
            continue
        if name == want:
            rel.installer_url, rel.installer_name = url, name
        elif name == want + ".sha256":
            rel.sha256_url = url
    return rel


# ------------------------------------------------------------------ installed or loose?

def installed_with_installer() -> bool:
    """True when this exe was put here by the installer (so the installer can replace it)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    import winreg
    key = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{INNO_APP_ID}_is1"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            location, _t = winreg.QueryValueEx(k, "InstallLocation")
    except OSError:
        return False
    try:
        return Path(sys.executable).resolve().parent == Path(str(location)).resolve()
    except OSError:
        return False


# ------------------------------------------------------------------ Windows signatures

def signature_ok(path: str) -> bool:
    """Windows' own Authenticode check (the same one SmartScreen uses). False outside Windows."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class WINTRUST_FILE_INFO(ctypes.Structure):
        _fields_ = [("cbStruct", wintypes.DWORD), ("pcwszFilePath", wintypes.LPCWSTR),
                    ("hFile", wintypes.HANDLE), ("pgKnownSubject", ctypes.c_void_p)]

    class WINTRUST_DATA(ctypes.Structure):
        _fields_ = [("cbStruct", wintypes.DWORD), ("pPolicyCallbackData", ctypes.c_void_p),
                    ("pSIPClientData", ctypes.c_void_p), ("dwUIChoice", wintypes.DWORD),
                    ("fdwRevocationChecks", wintypes.DWORD), ("dwUnionChoice", wintypes.DWORD),
                    ("pFile", ctypes.POINTER(WINTRUST_FILE_INFO)), ("dwStateAction", wintypes.DWORD),
                    ("hWVTStateData", wintypes.HANDLE), ("pwszURLReference", wintypes.LPCWSTR),
                    ("dwProvFlags", wintypes.DWORD), ("dwUIContext", wintypes.DWORD),
                    ("pSignatureSettings", ctypes.c_void_p)]

    # WINTRUST_ACTION_GENERIC_VERIFY_V2
    action = GUID(0x00AAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
    finfo = WINTRUST_FILE_INFO(ctypes.sizeof(WINTRUST_FILE_INFO), path, None, None)
    data = WINTRUST_DATA()
    data.cbStruct = ctypes.sizeof(WINTRUST_DATA)
    data.dwUIChoice = 2                 # WTD_UI_NONE
    data.fdwRevocationChecks = 0        # WTD_REVOKE_NONE
    data.dwUnionChoice = 1              # WTD_CHOICE_FILE
    data.pFile = ctypes.pointer(finfo)
    data.dwStateAction = 1              # WTD_STATEACTION_VERIFY
    try:
        wvt = ctypes.windll.wintrust.WinVerifyTrust
        wvt.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(WINTRUST_DATA)]
        wvt.restype = wintypes.LONG
        result = wvt(None, ctypes.byref(action), ctypes.byref(data))
        data.dwStateAction = 2          # WTD_STATEACTION_CLOSE
        wvt(None, ctypes.byref(action), ctypes.byref(data))
    except OSError:
        return False
    return result == 0


def this_copy_is_signed() -> bool:
    return getattr(sys, "frozen", False) and signature_ok(sys.executable)


# ------------------------------------------------------------------ download and install

def download(rel: Release, progress: Optional[Callable[[int, int], bool]] = None,
             opener: Optional[Callable] = None, folder: Optional[Path] = None,
             require_signature: Optional[bool] = None) -> Path:
    """Download and check the installer. progress(done, total) returning False stops it.
    Returns the checked installer's path."""
    if not rel.installer_url or not rel.sha256_url:
        raise UpdateError(_("This release has no installer to download. Use the release page instead."))
    with _open(rel.sha256_url, opener) as resp:
        line = resp.read(4096).decode("ascii", "replace").strip()
    m = re.match(r"^([0-9a-fA-F]{64})\b", line)
    if not m:
        raise UpdateError(_("The release's checksum file couldn't be read."))
    want = m.group(1).lower()

    folder = folder or Path(tempfile.gettempdir()) / f"{APP_ID}-update"
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / rel.installer_name
    part = folder / (rel.installer_name + ".part")
    h = hashlib.sha256()
    done = 0
    with _open(rel.installer_url, opener) as resp, open(part, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0) if getattr(resp, "headers", None) else 0
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            done += len(chunk)
            if done > MAX_INSTALLER:
                raise UpdateError(_("The download is far bigger than an installer can be, so it was stopped."))
            h.update(chunk)
            out.write(chunk)
            if progress is not None and progress(done, total) is False:
                out.close()
                part.unlink(missing_ok=True)
                raise UpdateError(_("Update cancelled."))
    if h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise UpdateError(_("The download doesn't match the release's checksum, so it wasn't used. Try again "
                            "later."))
    os.replace(part, final)
    if require_signature is None:
        require_signature = this_copy_is_signed()
    if require_signature and not signature_ok(str(final)):
        final.unlink(missing_ok=True)
        raise UpdateError(_("The downloaded installer isn't properly signed, so it wasn't used."))
    return final


def fresh_start_env() -> dict:
    """The environment for a program that may start this app again.

    The exe unpacks itself in a temporary folder and names that folder in _PYI_* variables. A new copy
    that inherits them uses the old folder, which is deleted as the old copy quits ("No such file or
    directory: ...\\_MEI...\\base_library.zip"). This makes the new copy unpack its own."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("_PYI_")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def run_installer(path: Path) -> None:
    """Start the installer quietly. It waits for the app to quit, updates it, and starts it again."""
    if sys.platform != "win32":
        raise UpdateError("Windows only")
    flags = 0x00000008 | 0x00000200     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1"],
                     creationflags=flags, close_fds=True, env=fresh_start_env())


# ------------------------------------------------------------------ the running app's "I'm here" sign

MUTEX_NAME = "UnderlayNotesRunning"       # the installer waits for this to disappear


def hold_running_mutex():
    """A named mutex that exists as long as the app runs (Windows); the installer checks it."""
    if sys.platform != "win32":
        return None
    import ctypes
    try:
        return ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    except OSError:
        return None
