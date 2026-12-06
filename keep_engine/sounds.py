"""Reminder sounds: built-in chimes (synthesized here), Windows' own sounds, or a WAV file.

Playback uses Python's built-in winsound module, so no extra dependency is needed.
Volume is applied by writing a scaled copy of the sound (cached in the local folder).
"""
from __future__ import annotations

import array
import hashlib
import math
import os
import shutil
import sys
import wave
from pathlib import Path
from typing import Optional

from . import paths
from .i18n import _

RATE = 22050
MAX_CUSTOM_BYTES = 10 * 1024 * 1024
MAX_CUSTOM_SECONDS = 90
IS_WINDOWS = sys.platform == "win32"
WIN_MEDIA = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Media"


# ------------------------------------------------------------------ synthesis

def _tone(buf: list[float], start: float, freq: float, dur: float, amp: float, decay: float,
          partials=((1, 1.0),), attack: float = 0.005) -> None:
    i0 = int(start * RATE)
    n = int(dur * RATE)
    if len(buf) < i0 + n:
        buf.extend([0.0] * (i0 + n - len(buf)))
    two_pi = 2 * math.pi
    for i in range(n):
        t = i / RATE
        env = math.exp(-t * decay) * (min(1.0, t / attack) if attack else 1.0)
        v = 0.0
        for mult, a in partials:
            v += a * math.sin(two_pi * freq * mult * t)
        buf[i0 + i] += amp * env * v


BELL = ((1, 1.0), (2.0, 0.5), (2.76, 0.35), (5.4, 0.15), (8.9, 0.06))
WARM = ((1, 1.0), (2, 0.25), (3, 0.08))


def _synth(name: str) -> list[float]:
    b: list[float] = []
    if name == "chime":
        _tone(b, 0.00, 1046.5, 1.4, 0.45, 3.2, WARM)
        _tone(b, 0.18, 1318.5, 1.6, 0.40, 2.8, WARM)
    elif name == "bell":
        _tone(b, 0.0, 660, 2.6, 0.42, 1.6, BELL)
    elif name == "marimba":
        for k, f in enumerate((523.3, 659.3, 784.0, 1046.5)):
            _tone(b, k * 0.13, f, 0.5, 0.45, 9.0, ((1, 1.0), (4, 0.12)))
    elif name == "beeps":
        for k in range(3):
            _tone(b, k * 0.22, 1000, 0.13, 0.35, 0.0, ((1, 1.0), (3, 0.18)), attack=0.004)
    elif name == "rise":
        for k, f in enumerate((392.0, 523.3, 659.3)):
            _tone(b, k * 0.28, f, 1.3, 0.35, 2.2, WARM, attack=0.03)
    elif name == "alarm":
        for k in range(8):
            _tone(b, k * 0.12, 880 if k % 2 == 0 else 1175, 0.1, 0.38, 0.0, ((1, 1.0), (3, 0.2)), attack=0.003)
    elif name == "ding":
        _tone(b, 0.0, 1568, 2.0, 0.45, 2.4, BELL)
    else:
        raise KeyError(name)
    b.extend([0.0] * int(0.9 * RATE))   # breathing room when it loops
    return b


BUILTIN = ("chime", "bell", "marimba", "rise", "ding", "beeps", "alarm")


def builtin_label(name: str) -> str:
    return {"chime": _("Soft chime"), "bell": _("Bell"), "marimba": _("Marimba"), "rise": _("Gentle rise"),
            "ding": _("Kitchen timer ding"), "beeps": _("Three beeps"), "alarm": _("Alarm clock")}[name]


def _write_wav(path: Path, samples: list[float]) -> None:
    peak = max(1e-9, max(abs(x) for x in samples))
    scale = 32767 * min(1.0, 0.95 / peak)
    data = array.array("h", (int(max(-32767, min(32767, x * scale))) for x in samples))
    if sys.byteorder == "big":
        data.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    os.replace(tmp, path)


def sounds_dir() -> Path:
    p = paths.local_dir() / "sounds"
    p.mkdir(parents=True, exist_ok=True)
    return p


def custom_dir() -> Path:
    p = paths.data_dir() / "sounds"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------ catalogue

def available() -> list[tuple[str, str]]:
    """(key, label) for every sound to choose from."""
    out = [("none", _("No sound"))]
    out += [(f"builtin:{n}", builtin_label(n)) for n in BUILTIN]
    if WIN_MEDIA.is_dir():
        files = sorted(WIN_MEDIA.glob("*.wav"), key=lambda p: (not p.stem.lower().startswith(("alarm", "ring")),
                                                               p.stem.lower()))
        out += [(f"win:{p.name}", "Windows: " + p.stem) for p in files]
    for p in sorted(custom_dir().glob("*.wav")):
        out.append((f"file:{p.name}", _("My sound: {name}").format(name=p.stem.split("__", 1)[-1])))
    return out


def label_for(key: str) -> str:
    return dict(available()).get(key, key)


def path_for(key: str) -> Optional[Path]:
    if key == "none" or ":" not in key:
        return None
    kind, name = key.split(":", 1)
    if "/" in name or "\\" in name or ".." in name:
        return None
    if kind == "builtin" and name in BUILTIN:
        p = sounds_dir() / f"builtin_{name}.wav"
        if not p.exists():
            _write_wav(p, _synth(name))
        return p
    if kind == "win":
        p = WIN_MEDIA / name
        return p if p.is_file() else None
    if kind == "file":
        p = custom_dir() / name
        return p if p.is_file() else None
    return None


def add_custom(src: Path) -> str:
    """Validate a WAV file and copy it into the app's folder. Returns its key."""
    src = Path(src)
    if src.stat().st_size > MAX_CUSTOM_BYTES:
        raise ValueError(_("That sound file is too large (max 10 MB)."))
    try:
        with wave.open(str(src), "rb") as w:
            frames, rate, width = w.getnframes(), w.getframerate(), w.getsampwidth()
    except (wave.Error, EOFError, OSError):
        raise ValueError(_("That isn't a WAV sound file Windows can play."))
    if width not in (1, 2) or not rate or frames / rate > MAX_CUSTOM_SECONDS:
        raise ValueError(_("Use a normal WAV file of at most 90 seconds."))
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:10]
    stem = "".join(c for c in src.stem if c.isalnum() or c in " -_")[:40] or "sound"
    dest = custom_dir() / f"{digest}__{stem}.wav"
    if not dest.exists():
        shutil.copyfile(src, dest)
    return f"file:{dest.name}"


def with_volume(src: Path, volume: int) -> Path:
    """A copy of the sound at `volume` percent (cached). Falls back to the original."""
    volume = max(5, min(100, int(volume)))
    if volume >= 100:
        return src
    tag = hashlib.sha256(str(src).encode()).hexdigest()[:10]
    dest = sounds_dir() / "cache" / f"{tag}_{volume}.wav"
    if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
        return dest
    try:
        with wave.open(str(src), "rb") as w:
            params = w.getparams()
            raw = w.readframes(params.nframes)
        f = (volume / 100) ** 1.6      # closer to how loud it feels
        if params.sampwidth == 2:
            a = array.array("h", raw)
            if sys.byteorder == "big":
                a.byteswap()
            a = array.array("h", (int(x * f) for x in a))
            if sys.byteorder == "big":
                a.byteswap()
            raw = a.tobytes()
        elif params.sampwidth == 1:
            raw = bytes(int(128 + (x - 128) * f) for x in raw)
        else:
            return src
        dest.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(dest), "wb") as w:
            w.setparams(params)
            w.writeframes(raw)
        return dest
    except (wave.Error, EOFError, OSError):
        return src


# ------------------------------------------------------------------ playback

class Player:
    def __init__(self):
        self.last: Optional[tuple] = None   # for tests

    def play(self, key: str, volume: int = 80, loop: bool = False) -> bool:
        src = path_for(key)
        if src is None:
            return False
        path = with_volume(src, volume)
        self.last = (str(path), loop)
        if not IS_WINDOWS:
            return True
        import winsound
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        if loop:
            flags |= winsound.SND_LOOP
        try:
            winsound.PlaySound(str(path), flags)
            return True
        except RuntimeError:
            return False

    def stop(self) -> None:
        self.last = None
        if IS_WINDOWS:
            import winsound
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
