"""'Start with Windows' via the per-user Run key (no admin rights needed)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from . import APP_ID

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AVAILABLE = sys.platform == "win32"


def _command() -> str:
    if getattr(sys, "frozen", False):          # the packaged exe
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    run_py = Path(__file__).resolve().parent.parent / "run.py"
    return f'"{exe}" "{run_py}"'


def read_value(name: str) -> Optional[str]:
    """The command stored under name in the Run key, or None."""
    if not AVAILABLE:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            val, _ = winreg.QueryValueEx(k, name)
            return str(val) if val else None
    except OSError:
        return None


def delete_value(name: str) -> None:
    if not AVAILABLE:
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        try:
            winreg.DeleteValue(k, name)
        except FileNotFoundError:
            pass


def is_enabled() -> bool:
    return bool(read_value(APP_ID))


def set_enabled(on: bool) -> None:
    if not AVAILABLE:
        return
    if not on:
        delete_value(APP_ID)
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, _command())
