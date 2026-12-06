"""Load winlayer's Windows branch against a fake user32 with a simulated z-order."""
import ctypes, sys, importlib, os
import importlib.util
from pathlib import Path
import pytest
if sys.platform == "win32":
    pytest.skip("simulation replaces user32; on Windows the real thing is used", allow_module_level=True)
from ctypes import wintypes

class Win:
    def __init__(s, h, cls, pid=1, vis=True, ex=0, area=True, cloaked=False, icon=False):
        s.h, s.cls, s.pid, s.vis, s.ex, s.area, s.cloaked, s.icon = h, cls, pid, vis, ex, area, cloaked, icon

Z = []   # top -> bottom
def find(h): return next(w for w in Z if w.h == h)
def hv(x):
    if x is None: return 0
    return x.value if hasattr(x, "value") else int(x)

class F:
    def __init__(s, fn): s.fn = fn; s.argtypes = None; s.restype = None
    def __call__(s, *a): return s.fn(*a)

def SetWindowPos(h, after, x, y, cx, cy, flags):
    h = hv(h); a = after
    w = find(h); Z.remove(w)
    av = hv(a) if a is not None else None
    if av in (None,) or flags & 0x4: Z.insert(0, w) if av is None and not flags & 0x4 else Z.append(w) if False else None
    if flags & 0x4:  # NOZORDER: put back where? just at old spot approx
        Z.insert(0, w); return 1
    if av == 1:                  # BOTTOM: shell window Progman stays last (like real Windows)
        idx = next((i for i, x in enumerate(Z) if x.cls == "Progman"), len(Z))
        Z.insert(idx, w) if SIM_BOTTOM_ABOVE_SHELL else Z.append(w)
        w.ex &= ~8
    elif av == 0:
        i = next((i for i, x in enumerate(Z) if not x.ex & 8), len(Z)); Z.insert(i, w)
    elif av == 2**64 - 1 or av == -1 or (av & 0xFFFFFFFF) == 0xFFFFFFFF and av > 1000:
        w.ex |= 8; Z.insert(0, w)
    elif av == 2**64 - 2 or av == -2 or ((av & 0xFFFFFFFF) == 0xFFFFFFFE and av > 1000):
        w.ex &= ~8; i = next((i for i, x in enumerate(Z) if not x.ex & 8), len(Z)); Z.insert(i, w)
    else:
        i = [x.h for x in Z].index(av); Z.insert(i + 1, w)
    return 1

def GetTopWindow(_): return Z[0].h if Z else None
def GetWindow(h, d):
    i = [x.h for x in Z].index(hv(h)); j = i + 1 if d == 2 else i - 1
    return Z[j].h if 0 <= j < len(Z) else None
def GetClassNameW(h, buf, n): buf.value = find(hv(h)).cls; return 1
def GetWindowRect(h, r):
    w = find(hv(h)); rr = r._obj; rr.left = rr.top = 0; rr.right = rr.bottom = 100 if w.area else 0; return 1
def GetWindowThreadProcessId(h, pid): pid._obj.value = find(hv(h)).pid; return 1
def GetWindowLongPtrW(h, i): return find(hv(h)).ex
def SetWindowLongPtrW(h, i, v): find(hv(h)).ex = v; return 0
def DwmGet(h, attr, p, n):
    ctypes.cast(p, ctypes.POINTER(wintypes.DWORD))[0] = int(find(hv(h)).cloaked); return 0

CALLS = []
def SetWCA(h, data):
    d = data._obj
    acc = ctypes.cast(d.Data, ctypes.POINTER(ctypes.c_int * 4)).contents
    CALLS.append(("accent", hv(h), d.Attribute, acc[0], acc[1], acc[2] & 0xFFFFFFFF)); return 1
def DwmSet(h, attr, p, n):
    CALLS.append(("dwm", hv(h), attr, ctypes.cast(p, ctypes.POINTER(ctypes.c_int))[0])); return 0
def SetRgn(h, rgn, redraw):
    CALLS.append(("rgn", hv(h), rgn)); return 1

class Lib:
    def __init__(s, name, **kw): pass
    def __getattr__(s, n):
        table = dict(SetWindowPos=SetWindowPos, GetTopWindow=GetTopWindow, GetWindow=GetWindow,
            IsWindowVisible=lambda h: find(hv(h)).vis, IsIconic=lambda h: find(hv(h)).icon, IsWindow=lambda h: 1,
            GetClassNameW=GetClassNameW, GetWindowRect=GetWindowRect, GetWindowThreadProcessId=GetWindowThreadProcessId,
            GetWindowLongPtrW=GetWindowLongPtrW, SetWindowLongPtrW=SetWindowLongPtrW, FindWindowExW=lambda *a: None,
            DwmGetWindowAttribute=DwmGet, SetWindowCompositionAttribute=SetWCA,
            DwmSetWindowAttribute=DwmSet, CreateRoundRectRgn=lambda *a: 777, DeleteObject=lambda h: 1,
            SetWindowRgn=SetRgn)
        f = F(table[n]); object.__setattr__(s, n, f); return f

_had = hasattr(ctypes, "WinDLL"); _old = getattr(ctypes, "WinDLL", None)
ctypes.WinDLL = Lib
real_platform = sys.platform; sys.platform = "win32"
os_getpid = os.getpid; os.getpid = lambda: 99
_had_gwv = hasattr(sys, "getwindowsversion")
class _V: build = 19045     # pretend Windows 10 so the region code runs
sys.getwindowsversion = lambda: _V
try:
    _spec = importlib.util.spec_from_file_location(
        "winlayer_sim", Path(__file__).resolve().parent.parent / "keep_engine" / "winlayer.py")
    wl = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(wl)
finally:
    sys.platform = real_platform; os.getpid = os_getpid
    if not _had_gwv:
        del sys.getwindowsversion
    if _had:
        ctypes.WinDLL = _old
    else:
        del ctypes.WinDLL
assert wl.IS_WINDOWS
OURS = 99
def zs(): return [f"{w.cls}{'*' if w.ex & 8 else ''}" for w in Z]

def setup():
    Z[:] = [Win(1, "Shell_TrayWnd", ex=8), Win(2, "Chrome"), Win(3, "Notepad"),
            Win(50, "NOTE", pid=OURS, ex=0x80), Win(51, "NOTE", pid=OURS, ex=0x80),
            Win(4, "Hidden", vis=False), Win(5, "UWP", cloaked=True),
            Win(10, "WorkerW"), Win(11, "WorkerW"), Win(12, "Progman")]

SIM_BOTTOM_ABOVE_SHELL = True

def test_layering_scenarios():
    global SIM_BOTTOM_ABOVE_SHELL
    notes = frozenset({50, 51})
    for SIM_BOTTOM_ABOVE_SHELL in (True, False):
        print("== HWND_BOTTOM", "stays above shell" if SIM_BOTTOM_ABOVE_SHELL else "goes below shell (worst case)")
        setup()
        print("normal: showing =", wl.desktop_is_showing(notes))
        wl.push_to_bottom(50); wl.push_to_bottom(51)
        print(" after push:", zs(), "forced=", wl._forced_insert_after)
        ni = [i for i, w in enumerate(Z) if w.cls == "NOTE"]; di = min(i for i, w in enumerate(Z) if w.cls in ("WorkerW", "Progman"))
        assert all(i < di for i in ni), "notes must be above desktop"
        assert all(i > [w.cls for w in Z].index("Notepad") for i in ni), "notes must be below apps"
        # Win+D: desktop window raised above apps
        wk = find(10); Z.remove(wk); Z.insert(1, wk)
        print("win+d: showing =", wl.desktop_is_showing(notes))
        assert wl.desktop_is_showing(notes)
        wl.lift_over_desktop(50); wl.lift_over_desktop(51)
        print(" lifted:", zs())
        assert wl.desktop_is_showing(notes), "still showing with our topmost notes"
        # our own library window in front -> counts as app
        Z.insert(2, Win(60, "Library", pid=OURS))
        assert not wl.desktop_is_showing(notes); Z.remove(find(60))
        # user activates Chrome: comes above desktop
        c = find(2); Z.remove(c); Z.insert(3, c)   # below topmost notes/tray, above WorkerW
        print("chrome activated: showing =", wl.desktop_is_showing(notes))
        assert not wl.desktop_is_showing(notes)
        wl.push_to_bottom(50); wl.push_to_bottom(51)
        print(" after push:", zs(), "forced=", wl._forced_insert_after)
        ni = [i for i, w in enumerate(Z) if w.cls == "NOTE"]; di = min(i for i, w in enumerate(Z) if w.cls in ("WorkerW", "Progman"))
        assert all(i < di for i in ni) and all(not (w.ex & 8) for w in Z if w.cls == "NOTE")
        assert all(i > [w.cls for w in Z].index("Chrome") for i in ni)
        # WINDOWPOSCHANGING rewrite
        wp = wl.WINDOWPOS(50, 0, 0, 0, 0, 0, 0)
        msg = wintypes.MSG(None, wl.WM_WINDOWPOSCHANGING, 0, ctypes.addressof(wp))
        wl.handle_windowposchanging(ctypes.addressof(msg), True)
        print(" WINDOWPOSCHANGING HWND_TOP ->", wp.hwndInsertAfter)
        assert wp.hwndInsertAfter == (wl._forced_insert_after or None) or wp.hwndInsertAfter == wl._forced_insert_after
        wp2 = wl.WINDOWPOS(50, 0, 0, 0, 0, 0, wl.SWP_NOZORDER)
        msg2 = wintypes.MSG(None, wl.WM_WINDOWPOSCHANGING, 0, ctypes.addressof(wp2))
        wl.handle_windowposchanging(ctypes.addressof(msg2), True); assert not wp2.hwndInsertAfter
        wl.handle_windowposchanging(ctypes.addressof(msg), False)
        # locked notes: Windows may not move or resize them, z-order still handled
        wp3 = wl.WINDOWPOS(50, 0, 40, 40, 300, 200, 0)
        msg3 = wintypes.MSG(None, wl.WM_WINDOWPOSCHANGING, 0, ctypes.addressof(wp3))
        wl.handle_windowposchanging(ctypes.addressof(msg3), False, True)
        assert wp3.flags & wl.SWP_NOMOVE and wp3.flags & wl.SWP_NOSIZE
        wp4 = wl.WINDOWPOS(50, 0, 40, 40, 300, 200, 0)
        msg4 = wintypes.MSG(None, wl.WM_WINDOWPOSCHANGING, 0, ctypes.addressof(wp4))
        wl.handle_windowposchanging(ctypes.addressof(msg4), True, False)
        assert not wp4.flags & wl.SWP_NOMOVE, "unlocked notes move freely"
        # the messages a note reacts to
        def kind(m, wparam=0):
            mm = wintypes.MSG(None, m, wparam, 0)
            return wl.message_kind(ctypes.addressof(mm))
        assert kind(wl.WM_ENTERSIZEMOVE) == "enter_move" and kind(wl.WM_EXITSIZEMOVE) == "exit_move"
        assert kind(wl.WM_DISPLAYCHANGE) == "screens"
        assert kind(wl.WM_SETTINGCHANGE, wl.SPI_SETWORKAREA) == "screens" and kind(wl.WM_SETTINGCHANGE, 0) == ""
        assert kind(wl.WM_POWERBROADCAST, wl.PBT_APMRESUMEAUTOMATIC) == "resumed"
        assert kind(wl.WM_WINDOWPOSCHANGING) == "" and wl.message_kind(0) == ""
        # all apps minimized
        for w in Z:
            if w.cls in ("Chrome", "Notepad"): w.icon = True
        print("all minimized: showing =", wl.desktop_is_showing(notes)); assert wl.desktop_is_showing(notes)
        wl.make_tool_window(50)


def test_glass_backdrop_calls():
    CALLS.clear()
    Z[:] = [Win(50, "NOTE", pid=OURS)]
    assert wl.set_backdrop(50, "blur", (0, 0, 0, 0), 8, 200, 180)
    assert CALLS[0][:4] == ("accent", 50, 19, 3)
    assert CALLS[1][0] == "rgn" and CALLS[1][2] == 777      # Windows 10: rounded region
    CALLS.clear()
    wl.set_backdrop(50, "acrylic", (0x11, 0x22, 0x33, 0x10), 8, 200, 180)
    _, _, _, state, flags, color = CALLS[0]
    assert state == 4 and flags == 2 and color == 0x10332211   # ABGR
    CALLS.clear()
    wl.set_backdrop(50, "off")
    assert CALLS[0][3] == 0 and CALLS[1][:2] == ("rgn", 50) and not CALLS[1][2]
