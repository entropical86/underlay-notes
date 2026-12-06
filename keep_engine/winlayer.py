"""Win32 window-layer tricks that keep notes on the desktop layer.

Normal state
    Every note is a top-level tool window (no taskbar button, not in Alt+Tab)
    kept at HWND_BOTTOM. Notes are never reparented into Progman/WorkerW, so
    Wallpaper Engine keeps that layer to itself. A WM_WINDOWPOSCHANGING hook
    rewrites any z-order change (clicking the note, Qt raising it) back to the
    bottom, so a note never covers an app window.

Show Desktop state (Win+D, or the corner of the taskbar)
    Explorer lifts the desktop window above all app windows, which would hide
    anything sitting at the bottom. The controller detects this by walking the
    z-order from the top: if the first "real" app-like window it meets is the
    desktop itself, the desktop is showing. Notes are then made topmost until
    a normal app window is on top again, when they go back to the bottom.
    (Rainmeter handles its "on desktop" skins the same way.)

Self-check
    After pushing a note to HWND_BOTTOM we verify it really ended up above the
    desktop windows. If some shell layout put it underneath, the note is
    instead inserted directly above the highest desktop window.

On non-Windows systems every function here is a harmless no-op so the rest
of the app can be developed and tested anywhere.
"""
from __future__ import annotations

import os
import sys

IS_WINDOWS = sys.platform == "win32"

DESKTOP_CLASSES = ("Progman", "WorkerW")

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:  # pragma: no cover
        dwmapi = None

    HWND_TOP = wintypes.HWND(0)
    HWND_BOTTOM = wintypes.HWND(1)
    HWND_TOPMOST = wintypes.HWND(-1)
    HWND_NOTOPMOST = wintypes.HWND(-2)
    HWND_BOTTOM_VAL = 1

    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    SWP_FRAMECHANGED = 0x0020
    SWP_NOOWNERZORDER = 0x0200
    SWP_NOSENDCHANGING = 0x0400
    _Z_FLAGS = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER

    GWL_EXSTYLE = -20
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_APPWINDOW = 0x00040000
    WS_EX_LAYERED = 0x00080000
    WS_EX_NOACTIVATE = 0x08000000

    GW_HWNDNEXT = 2
    GW_HWNDPREV = 3

    WM_WINDOWPOSCHANGING = 0x0046
    WM_SETTINGCHANGE = 0x001A
    WM_DISPLAYCHANGE = 0x007E
    WM_POWERBROADCAST = 0x0218
    WM_ENTERSIZEMOVE = 0x0231
    WM_EXITSIZEMOVE = 0x0232
    PBT_APMRESUMESUSPEND = 0x0007
    PBT_APMRESUMEAUTOMATIC = 0x0012
    SPI_SETWORKAREA = 0x002F
    DWMWA_CLOAKED = 14

    class WINDOWPOS(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("hwndInsertAfter", wintypes.HWND),
            ("x", ctypes.c_int),
            ("y", ctypes.c_int),
            ("cx", ctypes.c_int),
            ("cy", ctypes.c_int),
            ("flags", wintypes.UINT),
        ]

    _ptr_sized = ctypes.c_ssize_t
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        _GetWindowLongPtr = user32.GetWindowLongPtrW
        _SetWindowLongPtr = user32.SetWindowLongPtrW
    else:  # pragma: no cover - 32-bit Python
        _GetWindowLongPtr = user32.GetWindowLongW
        _SetWindowLongPtr = user32.SetWindowLongW
    _GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
    _GetWindowLongPtr.restype = _ptr_sized
    _SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, _ptr_sized]
    _SetWindowLongPtr.restype = _ptr_sized

    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.GetTopWindow.argtypes = [wintypes.HWND]
    user32.GetTopWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    if dwmapi is not None:
        dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

    REPORTS_MOVES = True     # Windows tells a window when a user drag/resize ends
    _OUR_PID = os.getpid()
    # What WM_WINDOWPOSCHANGING rewrites z-order changes to. Normally HWND_BOTTOM;
    # if the self-check had to fall back, the window directly above the desktop.
    _forced_insert_after = HWND_BOTTOM_VAL

    def _h(hwnd) -> wintypes.HWND:
        return wintypes.HWND(int(hwnd))

    def _class_name(hwnd) -> str:
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def _pid(hwnd) -> int:
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _exstyle(hwnd) -> int:
        return int(_GetWindowLongPtr(hwnd, GWL_EXSTYLE)) & 0xFFFFFFFF

    def _has_area(hwnd) -> bool:
        r = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return False
        return (r.right - r.left) > 1 and (r.bottom - r.top) > 1

    def _cloaked(hwnd) -> bool:
        if dwmapi is None:
            return False
        val = wintypes.DWORD(0)
        hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
        return hr == 0 and val.value != 0

    def _is_desktop_window(hwnd) -> bool:
        return _class_name(hwnd) in DESKTOP_CLASSES

    _FROM_TOP = object()

    def _iter_zorder(start=_FROM_TOP, direction=GW_HWNDNEXT, limit=2000):
        hwnd = user32.GetTopWindow(None) if start is _FROM_TOP else start
        n = 0
        while hwnd and n < limit:
            yield hwnd
            hwnd = user32.GetWindow(hwnd, direction)
            n += 1

    # ------------------------------------------------------------------ public

    def make_tool_window(hwnd) -> None:
        """No taskbar button, not in Alt+Tab."""
        h = _h(hwnd)
        ex = _exstyle(h)
        new = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if new != ex:
            _SetWindowLongPtr(h, GWL_EXSTYLE, new)
            user32.SetWindowPos(h, None, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)

    def push_to_bottom(hwnd) -> None:
        global _forced_insert_after
        h = _h(hwnd)
        if _exstyle(h) & WS_EX_TOPMOST:
            user32.SetWindowPos(h, HWND_NOTOPMOST, 0, 0, 0, 0, _Z_FLAGS | SWP_NOSENDCHANGING)
        user32.SetWindowPos(h, HWND_BOTTOM, 0, 0, 0, 0, _Z_FLAGS | SWP_NOSENDCHANGING)
        if _is_above_desktop(h):
            _forced_insert_after = HWND_BOTTOM_VAL
            return
        anchor = _window_above_desktop(h)
        target = anchor if anchor else HWND_TOP
        user32.SetWindowPos(h, target, 0, 0, 0, 0, _Z_FLAGS | SWP_NOSENDCHANGING)
        _forced_insert_after = int(anchor or 0)

    def lift_over_desktop(hwnd) -> None:
        """Show Desktop is active: put the note above everything until it ends."""
        user32.SetWindowPos(_h(hwnd), HWND_TOPMOST, 0, 0, 0, 0, _Z_FLAGS | SWP_NOSENDCHANGING)

    def _is_above_desktop(h) -> bool:
        """True if no visible desktop window sits above this note in the z-order."""
        own = int(h.value or 0)
        for w in _iter_zorder():
            if w == own:
                return True
            if user32.IsWindowVisible(w) and _is_desktop_window(w) and _has_area(w):
                return False
        return True

    def _window_above_desktop(own):
        """The window directly above the highest desktop window (skipping our own).
        Returns None when the note should simply go to HWND_TOP."""
        prev = None
        for w in _iter_zorder():
            if user32.IsWindowVisible(w) and _is_desktop_window(w) and _has_area(w):
                break
            if _pid(w) != _OUR_PID:
                prev = w
        else:
            return None
        if prev is None or _exstyle(prev) & WS_EX_TOPMOST:
            return None     # inserting below a topmost window could make the note topmost
        return prev

    def desktop_is_showing(note_hwnds=frozenset()) -> bool:
        """True when nothing but the desktop is in front (Win+D, or every app minimized).
        Our note windows are ignored; our other windows (All notes, dialogs) count as apps."""
        for w in _iter_zorder():
            if not user32.IsWindowVisible(w) or user32.IsIconic(w):
                continue
            if w in note_hwnds:
                continue
            if _is_desktop_window(w):
                if _has_area(w):
                    return True
                continue
            ex = _exstyle(w)
            if ex & (WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
                continue
            if (ex & WS_EX_LAYERED) and (ex & WS_EX_TRANSPARENT):
                continue
            if not _has_area(w) or _cloaked(w):
                continue
            return False   # an ordinary app window is in front of the desktop
        return False

    def message_kind(message_addr: int) -> str:
        """Names the few window messages the notes care about, '' for everything else.
        enter_move / exit_move: the user starts / finishes dragging or resizing a note.
        screens: monitors changed (one went to sleep, woke up, or the taskbar moved).
        resumed: the PC woke up from sleep."""
        if not message_addr:
            return ""
        msg = wintypes.MSG.from_address(message_addr)
        m = msg.message
        if m == WM_ENTERSIZEMOVE:
            return "enter_move"
        if m == WM_EXITSIZEMOVE:
            return "exit_move"
        if m == WM_DISPLAYCHANGE or (m == WM_SETTINGCHANGE and msg.wParam == SPI_SETWORKAREA):
            return "screens"
        if m == WM_POWERBROADCAST and msg.wParam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            return "resumed"
        return ""

    def handle_windowposchanging(message_addr: int, keep_bottom: bool, hold_position: bool = False) -> None:
        """Called from QWidget.nativeEvent: rewrite z-order changes to the bottom, and with
        hold_position refuse moves and resizes (Windows shuffling windows around when a
        monitor sleeps or wakes). Underlay Notes' own moves pass hold_position=False."""
        if not message_addr or not (keep_bottom or hold_position):
            return
        msg = wintypes.MSG.from_address(message_addr)
        if msg.message != WM_WINDOWPOSCHANGING or not msg.lParam:
            return
        wp = WINDOWPOS.from_address(msg.lParam)
        if hold_position:
            wp.flags |= SWP_NOMOVE | SWP_NOSIZE
        if not keep_bottom or wp.flags & SWP_NOZORDER:
            return
        if _forced_insert_after == HWND_BOTTOM_VAL:
            target = HWND_BOTTOM_VAL
        else:
            # fallback mode: recompute now, a cached window handle could be stale
            target = int(_window_above_desktop(None) or 0)
            if target and wp.hwnd and target == int(wp.hwnd):
                target = HWND_BOTTOM_VAL
        wp.hwndInsertAfter = target

    # ------------------------------------------------------------------ glass

    class _ACCENT_POLICY(ctypes.Structure):
        _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                    ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]

    class _WINCOMPATTRDATA(ctypes.Structure):
        _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]

    try:
        _SetWindowCompositionAttribute = user32.SetWindowCompositionAttribute
        _SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.POINTER(_WINCOMPATTRDATA)]
        _SetWindowCompositionAttribute.restype = wintypes.BOOL
    except AttributeError:  # pragma: no cover - very old Windows
        _SetWindowCompositionAttribute = None

    gdi32 = ctypes.WinDLL("gdi32")
    gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
    gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    user32.SetWindowRgn.restype = ctypes.c_int
    if dwmapi is not None:
        dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

    WCA_ACCENT_POLICY = 19
    ACCENT_DISABLED = 0
    ACCENT_ENABLE_BLURBEHIND = 3
    ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
    DWMWA_WINDOW_CORNER_PREFERENCE = 33
    DWMWCP_DONOTROUND, DWMWCP_ROUND, DWMWCP_ROUNDSMALL = 1, 2, 3
    IS_WIN11 = sys.getwindowsversion().build >= 22000

    def set_backdrop(hwnd, mode: str, tint_rgba=(0, 0, 0, 0), radius: int = 0,
                     width: int = 0, height: int = 0) -> bool:
        """Blur what's behind the window. mode: off | blur (Aero) | acrylic (Windows 10/11 menus).
        radius/width/height are in physical pixels and only used to round the corners."""
        h = _h(hwnd)
        ok = False
        if _SetWindowCompositionAttribute is not None:
            accent = _ACCENT_POLICY()
            if mode == "acrylic":
                r, g, b, a = tint_rgba
                accent.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
                accent.AccentFlags = 2
                accent.GradientColor = ((max(1, a) & 0xFF) << 24) | ((b & 0xFF) << 16) | ((g & 0xFF) << 8) | (r & 0xFF)
            elif mode == "blur":
                accent.AccentState = ACCENT_ENABLE_BLURBEHIND
            else:
                accent.AccentState = ACCENT_DISABLED
            data = _WINCOMPATTRDATA(WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p),
                                    ctypes.sizeof(accent))
            ok = bool(_SetWindowCompositionAttribute(h, ctypes.byref(data)))

        # rounded corners for the blurred area
        blurred = mode != "off"
        if IS_WIN11 and dwmapi is not None:
            pref = DWMWCP_DONOTROUND
            if blurred and radius > 0:
                pref = DWMWCP_ROUNDSMALL if radius <= 5 else DWMWCP_ROUND
            val = ctypes.c_int(pref)
            dwmapi.DwmSetWindowAttribute(h, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(val), ctypes.sizeof(val))
        else:
            if blurred and radius > 0 and width > 0 and height > 0:
                rgn = gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, radius * 2, radius * 2)
                if rgn and not user32.SetWindowRgn(h, rgn, True):
                    gdi32.DeleteObject(rgn)      # the system owns it only on success
            else:
                user32.SetWindowRgn(h, None, True)
        return ok

else:
    def set_backdrop(hwnd, mode: str, tint_rgba=(0, 0, 0, 0), radius: int = 0,
                     width: int = 0, height: int = 0) -> bool:
        return False

    def make_tool_window(hwnd) -> None:  # noqa: D401
        pass

    def push_to_bottom(hwnd) -> None:
        pass

    def lift_over_desktop(hwnd) -> None:
        pass

    def desktop_is_showing(note_hwnds=frozenset()) -> bool:
        return False

    REPORTS_MOVES = False    # elsewhere (development), any move counts as the user's

    def message_kind(message_addr: int) -> str:
        return ""

    def handle_windowposchanging(message_addr: int, keep_bottom: bool, hold_position: bool = False) -> None:
        pass
