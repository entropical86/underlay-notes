"""Look and feel: themes, presets and painting of the note card.

All appearance settings live in settings["look"] (a plain dict, saved with the
notes). resolve() turns those settings plus a note's colour into a Palette,
and paint_card() draws the card from that palette. The note windows and the
preview in the Appearance window both use these same two functions, so the
preview always matches the real notes.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from .model import COLORS

IS_WINDOWS = sys.platform == "win32"
IS_WIN11 = IS_WINDOWS and sys.getwindowsversion().build >= 22000

HEADER_H = 30

SANS = "Underlay Sans"      # comes with the app: Figtree with more room between the lines
_fonts_loaded = False


def load_fonts() -> None:
    """Make the app's own font available. If that fails, Windows picks another font."""
    global _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True
    for f in sorted((Path(__file__).resolve().parent / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
STRIPE_MIN, STRIPE_MAX = 2, 24

# ------------------------------------------------------------------ settings

DEFAULT_LOOK: dict = {
    # Defaults for a fresh install
    "preset": "lamplight",
    "theme": "lamplight",       # keep | menu_dark | menu_light | menu_auto | aero | lamplight
    "bg_opacity": 88,           # % background only; text stays solid
    "opacity": 100,             # % whole note including text and images
    "blur": "off",              # off | blur | acrylic   (Windows only)
    "radius": 14,
    "shadow": True,
    "border": True,
    "accent_style": "stripe",   # tint | stripe | dot | none   (how the note colour shows)
    "stripe_width": 8,          # px, for the stripe on the left
    "aero_tint": "note",        # note | windows | custom
    "aero_custom": "#74b8fc",
    "aero_panel": True,         # frosted white writing area inside the glass
    "font_family": SANS,        # "" = system font
    "font_size": 11,
    "title_bold": True,
    "text_color": "",           # "" = automatic
    "header_mode": "hover",     # always | hover
    "before_lamp": "",          # font and buttons from before Lamplight, put back when leaving it
}

# (key, label, values). Picking a preset loads its values; everything stays tweakable.
PRESETS: list[tuple[str, str, dict]] = [
    ("lamplight", "Lamplight",
     dict(theme="lamplight", bg_opacity=88, blur="off", radius=14, shadow=True, border=True,
          header_mode="hover", font_family=SANS, font_size=11, title_bold=True)),
    ("keep", "Google Keep colours",
     dict(theme="keep", bg_opacity=100, blur="off", radius=10, shadow=True, border=True, accent_style="tint")),
    ("menu_dark", "Context menu: dark",
     dict(theme="menu_dark", bg_opacity=100, blur="off", radius=8, shadow=True, border=True, accent_style="stripe")),
    ("menu_light", "Context menu: light",
     dict(theme="menu_light", bg_opacity=100, blur="off", radius=8, shadow=True, border=True, accent_style="stripe")),
    ("menu_auto", "Context menu: follow Windows light/dark",
     dict(theme="menu_auto", bg_opacity=100, blur="off", radius=8, shadow=True, border=True, accent_style="stripe")),
    ("menu_dark_glass", "Context menu glass: dark (acrylic)",
     dict(theme="menu_dark", bg_opacity=72, blur="acrylic", radius=8, shadow=False, border=True, accent_style="stripe")),
    ("menu_light_glass", "Context menu glass: light (acrylic)",
     dict(theme="menu_light", bg_opacity=70, blur="acrylic", radius=8, shadow=False, border=True, accent_style="stripe")),
    ("aero", "Aero glass (Windows 7)",
     dict(theme="aero", bg_opacity=38, blur="blur", radius=8, shadow=False, border=True, aero_tint="note",
          aero_panel=True)),
    ("aero_clear", "Aero glass: clear, no writing panel",
     dict(theme="aero", bg_opacity=30, blur="blur", radius=8, shadow=False, border=True, aero_tint="windows",
          aero_panel=False)),
]
PRESET_LABELS = {k: label for k, label, _ in PRESETS}


def normalize_look(raw: Optional[dict], legacy: Optional[dict] = None) -> dict:
    """Fill in defaults, drop unknown keys, clamp values. `legacy` = old top-level settings."""
    look = dict(DEFAULT_LOOK)
    legacy = legacy or {}
    if "opacity" in legacy and (not raw or "opacity" not in raw):
        try:
            look["opacity"] = int(round(float(legacy["opacity"]) * 100))
        except (TypeError, ValueError):
            pass
    if "font_size" in legacy and (not raw or "font_size" not in raw):
        look["font_size"] = legacy["font_size"]
    for k, v in (raw or {}).items():
        if k in DEFAULT_LOOK and type(v) is type(DEFAULT_LOOK[k]):
            look[k] = v
    look["bg_opacity"] = max(0, min(100, int(look["bg_opacity"])))
    look["opacity"] = max(20, min(100, int(look["opacity"])))
    look["radius"] = max(0, min(20, int(look["radius"])))
    look["stripe_width"] = max(STRIPE_MIN, min(STRIPE_MAX, int(look["stripe_width"])))
    look["font_size"] = max(7, min(28, int(look["font_size"])))
    if look["theme"] not in ("keep", "menu_dark", "menu_light", "menu_auto", "aero", "lamplight"):
        look["theme"] = "keep"
    if look["blur"] not in ("off", "blur", "acrylic"):
        look["blur"] = "off"
    if look["accent_style"] not in ("tint", "stripe", "dot", "none"):
        look["accent_style"] = "tint"
    if look["aero_tint"] not in ("note", "windows", "custom"):
        look["aero_tint"] = "note"
    if look["header_mode"] not in ("always", "hover"):
        look["header_mode"] = "always"
    for key in ("aero_custom", "text_color"):
        if look[key] and not QColor.isValidColorName(look[key]):
            look[key] = DEFAULT_LOOK[key]
    look["font_family"] = safe_font_name(look["font_family"])
    look["before_lamp"] = look["before_lamp"][:200]
    return look


def enter_lamplight(look: dict) -> None:
    """Lamplight brings its own font, text size and quiet buttons. Remember what was there."""
    look["before_lamp"] = "|".join((look["font_family"], str(look["font_size"]), look["header_mode"]))


def leave_lamplight(look: dict) -> None:
    """Back to another style: put back what enter_lamplight remembered."""
    parts = look["before_lamp"].split("|")
    if len(parts) == 3 and parts[1].isdigit():
        look["font_family"], look["font_size"], look["header_mode"] = parts[0], int(parts[1]), parts[2]
    elif look["font_family"] == SANS:        # started out with Lamplight
        look["font_family"], look["font_size"], look["header_mode"] = "Verdana", 8, "always"
    look["before_lamp"] = ""


def adopt_lamplight(settings: dict) -> bool:
    """2.2 makes Lamplight the look for everyone: existing notes switch over once, at the first
    start. The old look is kept in settings["old_look"], and Appearance can put it back."""
    if settings.get("lamplight_default"):
        return False
    settings["lamplight_default"] = True
    old = settings.get("look")
    if not isinstance(old, dict) or not old:
        return False                             # a new install: Lamplight is the default anyway
    old = normalize_look(old, settings)
    if old["theme"] == "lamplight":
        return False
    settings["old_look"] = old
    new = dict(old)
    enter_lamplight(new)
    new.update(next(v for k, _l, v in PRESETS if k == "lamplight"), preset="lamplight", opacity=100, text_color="")
    settings["look"] = normalize_look(new)
    return True


def safe_font_name(name: str) -> str:
    """Font names go into a Qt stylesheet; strip anything that could break out of it."""
    return re.sub(r'[^\w \-.]', "", name or "")[:80]


# ------------------------------------------------------------------ Windows colours

def windows_uses_dark() -> bool:
    if not IS_WINDOWS:
        return True
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def windows_accent() -> QColor:
    if IS_WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as k:
                abgr = winreg.QueryValueEx(k, "AccentColor")[0] & 0xFFFFFFFF
                return QColor(abgr & 0xFF, (abgr >> 8) & 0xFF, (abgr >> 16) & 0xFF)
        except OSError:
            pass
    return QColor("#0078d4")


# Google Keep's own dark-mode note colours, used to tint notes in dark themes.
KEEP_DARK = {
    "DEFAULT": "#2c2c2c", "RED": "#77172e", "ORANGE": "#692b17", "YELLOW": "#7c4a03",
    "GREEN": "#264d3b", "TEAL": "#0c625d", "BLUE": "#256377", "CERULEAN": "#284255",
    "PURPLE": "#472e5b", "PINK": "#6c394f", "BROWN": "#4b443a", "GRAY": "#232427",
}
AERO_DEFAULT_TINT = "#74b8fc"     # Windows 7 'Sky'

# Lamplight: the light each note colour gives.
LAMP = {
    "DEFAULT": "#d9a07c", "RED": "#e8695c", "ORANGE": "#f09654", "YELLOW": "#f0bd52",
    "GREEN": "#93c46c", "TEAL": "#5ebeba", "BLUE": "#64aee0", "CERULEAN": "#6c92cc",
    "PURPLE": "#a88ce4", "PINK": "#de7096", "BROWN": "#bd8a62", "GRAY": "#a5a0a6",
}


# ------------------------------------------------------------------ palette

@dataclass
class Palette:
    body: QColor
    header: QColor
    text: QColor
    subtext: QColor
    hover: QColor
    divider: Optional[QColor]
    border_outer: Optional[QColor]
    border_inner: Optional[QColor]
    accent: QColor
    accent_style: str
    stripe_width: int
    radius: float
    shadow: bool
    blur: str                     # off | blur | acrylic
    acrylic_tint: QColor
    aero: bool
    panel: Optional[QColor]
    panel_border: Optional[QColor]
    glow: bool
    dark: bool
    opacity: float                # whole-note factor, already applied to all colours above
    check_fill: QColor
    lamp: Optional[QColor] = None  # Lamplight: the colour of the light
    header_h: int = HEADER_H

    def margin(self, shadow_px: int) -> int:
        """Transparent space around the card. Blur covers the whole window, so no margin then."""
        if self.blur != "off" or not self.shadow:
            return 0
        return shadow_px * 2 if self.lamp else shadow_px      # light reaches further than a shadow


def _a(c: QColor | str, alpha: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(max(0.0, min(1.0, c.alphaF() * alpha)))
    return c


def _mix(a: QColor | str, b: QColor | str, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def _luma(c: QColor) -> float:
    return 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()


def effective_radius(look: dict) -> float:
    r = look["radius"]
    if IS_WIN11 and look["blur"] != "off":
        # Windows 11 rounds blurred windows itself, with fixed sizes; match them
        return 0 if r == 0 else (4 if r <= 5 else 8)
    return r


def resolve(look: dict, note_color: str) -> Palette:
    theme = look["theme"]
    if theme == "menu_auto":
        theme = "menu_dark" if windows_uses_dark() else "menu_light"
    bg_a = look["bg_opacity"] / 100
    op = look["opacity"] / 100
    style = look["accent_style"]
    light_col, head_col = COLORS[note_color]
    accent = QColor(light_col)
    aero = theme == "aero"
    panel = panel_border = None
    glow = False
    lamp = None

    if theme == "keep":
        dark = False
        body, header = QColor(light_col), QColor(head_col)
        if style != "tint":   # the user asked to show colour another way: neutral card
            body, header = QColor(COLORS["DEFAULT"][0]), QColor(COLORS["DEFAULT"][1])
        text, sub = QColor("#202124"), QColor(0, 0, 0, 125)
        hover, divider = QColor(0, 0, 0, 28), None
        b_out, b_in = QColor(0, 0, 0, 34), None
        check = QColor("#5f6368")
    elif theme == "menu_dark":
        dark = True
        base = QColor("#2c2c2c")
        body = QColor(KEEP_DARK[note_color]) if style == "tint" else base
        header = body
        text, sub = QColor("#ffffff"), QColor(255, 255, 255, 150)
        hover, divider = QColor(255, 255, 255, 22), QColor(255, 255, 255, 20)
        b_out, b_in = QColor(0, 0, 0, 110), QColor(255, 255, 255, 26)
        check = QColor("#60cdff")
    elif theme == "menu_light":
        dark = False
        base = QColor("#f9f9f9")
        body = _mix(base, light_col, 0.55) if style == "tint" and note_color != "DEFAULT" else base
        header = body
        text, sub = QColor("#1b1b1b"), QColor(0, 0, 0, 140)
        hover, divider = QColor(0, 0, 0, 14), QColor(0, 0, 0, 18)
        b_out, b_in = QColor(0, 0, 0, 38), None
        check = QColor("#005fb8")
    elif theme == "lamplight":
        dark = True
        lamp = QColor(LAMP[note_color])
        body = header = _mix("#1c161b", lamp, 0.07)
        text, sub = QColor("#f8f0ea"), _a(_mix(lamp, "#ffffff", 0.62), 0.86)
        hover, divider = QColor(255, 255, 255, 30), None
        b_out, b_in = _a(_mix(lamp, "#ffffff", 0.45), 0.34), None
        check = _mix(lamp, "#ffffff", 0.25)
        accent = lamp
    else:  # aero
        src = look["aero_tint"]
        if src == "windows":
            tint = windows_accent()
        elif src == "custom":
            tint = QColor(look["aero_custom"])
        else:
            tint = QColor(AERO_DEFAULT_TINT if note_color == "DEFAULT" else COLORS[note_color][1])
        body = header = tint
        dark = False
        if look["aero_panel"]:
            panel = QColor(255, 255, 255, 215)
            panel_border = QColor(0, 0, 0, 60)
            text, sub = QColor("#1b1b1b"), QColor(0, 0, 0, 140)
        else:
            dark = _luma(tint) < 0.35 and bg_a > 0.6
            text = QColor("#ffffff") if dark else QColor("#000000")
            sub = _a(text, 0.62)
        glow = not dark
        hover, divider = QColor(255, 255, 255, 60), None
        b_out, b_in = QColor(0, 0, 0, 150), QColor(255, 255, 255, 120)
        check = QColor("#2b7cd3")
        accent = tint

    if look["text_color"]:
        text = QColor(look["text_color"])
        sub = _a(text, 0.6)
    if not look["border"]:
        b_out = b_in = None
        panel_border = None

    # Acrylic draws its own tint; keep it faint, our painted background does the colouring
    acrylic = QColor(body)
    acrylic.setAlpha(16)
    return Palette(
        body=_a(body, bg_a * op), header=_a(header, bg_a * op),
        text=_a(text, op), subtext=_a(sub, op), hover=_a(hover, op),
        divider=_a(divider, op) if divider else None,
        border_outer=_a(b_out, op) if b_out else None,
        border_inner=_a(b_in, op) if b_in else None,
        accent=_a(accent, op), accent_style=style if theme not in ("aero", "lamplight") else "none",
        stripe_width=look["stripe_width"],
        radius=effective_radius(look), shadow=look["shadow"], blur=look["blur"],
        acrylic_tint=acrylic, aero=aero,
        panel=_a(panel, op) if panel else None,
        panel_border=_a(panel_border, op) if panel_border else None,
        glow=glow, dark=dark, opacity=op, check_fill=_a(check, op),
        lamp=lamp, header_h=max(42, round((look["font_size"] + 3) * 2) + 12) if lamp else HEADER_H,
    )


# ------------------------------------------------------------------ painting

def text_left(pal: Palette) -> int:
    """Where the title text starts, so it never sits on the stripe or the dot."""
    if pal.lamp:
        return 16
    if pal.accent_style == "dot":
        return 24
    if pal.accent_style == "stripe":
        return pal.stripe_width + 8
    return 8


def panel_rect(card: QRectF, pal: Palette) -> Optional[QRectF]:
    if pal.panel is None:
        return None
    return QRectF(card.left() + 7, card.top() + HEADER_H, card.width() - 14, card.height() - HEADER_H - 7)


def paint_shadow(p: QPainter, card: QRectF, pal: Palette, size: int) -> None:
    if not pal.shadow or pal.blur != "off" or size <= 0:
        return
    if pal.lamp:
        return _paint_halo(p, card, pal, size)
    for i in range(size, 0, -1):
        alpha = (28 * (1 - i / size) ** 2 + 2) * pal.opacity
        path = QPainterPath()
        path.addRoundedRect(card.adjusted(-i, -i + 2, i, i + 2), pal.radius + i, pal.radius + i)
        p.fillPath(path, QColor(0, 0, 0, int(alpha)))


def _paint_halo(p: QPainter, card: QRectF, pal: Palette, size: int) -> None:
    """Light that spills over the edge of the note onto the desktop, fading to nothing."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    around, inside = QPainterPath(), QPainterPath()
    around.addRect(card.adjusted(-size, -size, size, size))
    inside.addRoundedRect(card, pal.radius, pal.radius)
    p.setClipPath(around.subtracted(inside))
    for i in range(size, 0, -1):
        path = QPainterPath()
        path.addRoundedRect(card.adjusted(-i, -i, i, i), pal.radius + i, pal.radius + i)
        p.fillPath(path, _a(pal.lamp, (0.004 + 0.019 * (1 - i / size) ** 1.4) * pal.opacity))
    p.restore()


def _paint_lamp(p: QPainter, card: QRectF, path: QPainterPath, pal: Palette) -> None:
    """The note is lit from above in its own colour."""
    p.save()
    p.setClipPath(path)
    p.translate(card.center().x(), card.top())
    p.scale(card.width() * 0.85, min(card.height() * 0.75, 210))
    g = QRadialGradient(QPointF(0, 0), 1)
    for at, a in ((0.0, 0.46), (0.35, 0.29), (0.7, 0.09), (1.0, 0.0)):
        g.setColorAt(at, _a(pal.lamp, a * pal.opacity))
    p.fillRect(QRectF(-1, 0, 2, 1), g)
    p.restore()


def paint_tick(p: QPainter, box: QRectF, pal: Palette, done: bool) -> None:
    """Lamplight's round tick."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    if done:
        p.setPen(Qt.NoPen)
        p.setBrush(pal.check_fill)
        p.drawEllipse(box)
        s = box.width()
        p.setPen(QPen(_a("#1c161b", pal.opacity), s * 0.115, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(box.left() + s * x, box.top() + s * y)
                        for x, y in ((0.29, 0.52), (0.44, 0.67), (0.72, 0.36))])
    else:
        p.setPen(QPen(pal.subtext, 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(box.adjusted(0.8, 0.8, -0.8, -0.8))
    p.restore()


def paint_progress(p: QPainter, r: QRectF, pal: Palette, part: float) -> None:
    """A thin line that fills up as items are ticked."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(_a(pal.text, 0.16))
    p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    if part > 0:
        p.setBrush(pal.check_fill)
        p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * part), r.height()),
                          r.height() / 2, r.height() / 2)
    p.restore()


def paint_card(p: QPainter, card: QRectF, pal: Palette, show_header_fill: bool = True) -> None:
    p.setRenderHint(QPainter.Antialiasing)
    r = pal.radius
    path = QPainterPath()
    path.addRoundedRect(card, r, r)

    # Windows lets clicks fall through pixels that are fully transparent. With the background
    # turned down to 0% the note would only react where text is drawn, so lay down an
    # invisible 1/255 layer first: nothing to see, but every spot on the card takes clicks.
    p.fillPath(path, QColor(0, 0, 0, 1))
    p.fillPath(path, pal.body)
    if show_header_fill and pal.header != pal.body:
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(card.left(), card.top(), card.width(), HEADER_H), pal.header)
        p.restore()

    if pal.lamp:
        _paint_lamp(p, card, path, pal)
    if pal.aero:
        _paint_aero_sheen(p, card, path, pal)

    if pal.accent_style == "stripe":
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(card.left(), card.top(), pal.stripe_width, card.height()), pal.accent)
        p.restore()
    elif pal.accent_style == "dot":
        p.setPen(Qt.NoPen)
        p.setBrush(pal.accent)
        p.drawEllipse(QPointF(card.left() + 14, card.top() + HEADER_H / 2), 5, 5)

    if pal.divider is not None and pal.panel is None:
        p.setPen(QPen(pal.divider, 1))
        y = card.top() + HEADER_H - 0.5
        p.drawLine(QPointF(card.left() + 8, y), QPointF(card.right() - 8, y))

    pr = panel_rect(card, pal)
    if pr is not None:
        pp = QPainterPath()
        pp.addRoundedRect(pr, max(0, r - 4), max(0, r - 4))
        p.fillPath(pp, pal.panel)
        if pal.panel_border is not None:
            p.setPen(QPen(pal.panel_border, 1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(pp)

    p.setBrush(Qt.NoBrush)
    if pal.border_outer is not None:
        p.setPen(QPen(pal.border_outer, 1))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
    if pal.border_inner is not None:
        p.setPen(QPen(pal.border_inner, 1))
        p.drawRoundedRect(card.adjusted(1.5, 1.5, -1.5, -1.5), max(0, r - 1), max(0, r - 1))


def _paint_aero_sheen(p: QPainter, card: QRectF, path: QPainterPath, pal: Palette) -> None:
    """Windows 7 style: a bright reflection at the top and soft diagonal streaks."""
    o = pal.opacity
    p.save()
    p.setClipPath(path)
    g = QLinearGradient(card.topLeft(), QPointF(card.left(), card.top() + min(card.height(), 120)))
    g.setColorAt(0.0, QColor(255, 255, 255, int(110 * o)))
    g.setColorAt(0.28, QColor(255, 255, 255, int(38 * o)))
    g.setColorAt(0.30, QColor(255, 255, 255, int(12 * o)))
    g.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(card, g)
    p.setPen(Qt.NoPen)
    w = card.width()
    for x0, width, alpha in ((0.18, 0.10, 16), (0.34, 0.05, 12), (0.62, 0.14, 10)):
        streak = QPainterPath()
        x = card.left() + w * x0
        streak.moveTo(x, card.bottom())
        streak.lineTo(x + w * width, card.bottom())
        streak.lineTo(x + w * width + card.height() * 0.6, card.top())
        streak.lineTo(x + card.height() * 0.6, card.top())
        streak.closeSubpath()
        p.fillPath(streak, QColor(255, 255, 255, int(alpha * o)))
    p.restore()


# ------------------------------------------------------------------ widget styling

def css_color(c: QColor) -> str:
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


def widget_stylesheet(look: dict, pal: Palette) -> str:
    size = look["font_size"]
    fam = f'font-family: "{look["font_family"]}";' if look["font_family"] else ""
    weight = 600 if look["title_bold"] else 400
    t, s, h = css_color(pal.text), css_color(pal.subtext), css_color(pal.hover)
    chk = css_color(pal.check_fill)
    box_border = css_color(pal.subtext)
    sb = css_color(_a(pal.text, 0.25))
    fbg = css_color(_a(pal.text, 0.07))
    fbd = css_color(_a(pal.text, 0.35))
    css = f"""
        * {{ {fam} }}
        #title {{ background: transparent; border: none; font-weight: {weight}; font-size: {size + 1}pt; color: {t}; }}
        #subject {{ background: transparent; border: none; font-weight: {weight}; font-size: {size}pt; color: {t};
                    padding: 4px 6px 0 8px; selection-background-color: {chk}; }}
        #title[stamp="true"] {{ selection-background-color: transparent; selection-color: {t}; }}
        #body, #listHost, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
        #body {{ font-size: {size}pt; color: {t}; padding: 4px 6px; selection-background-color: {chk}; }}
        #itemEdit {{ background: transparent; border: none; font-size: {size}pt; color: {t}; }}
        #itemEdit[done="true"] {{ color: {s}; }}
        #itemEdit[hit="hit"] {{ background: rgb(255, 213, 79); color: black; border-radius: 3px; }}
        #itemEdit[hit="current"] {{ background: rgb(255, 140, 0); color: black; border-radius: 3px; }}
        #findBar {{ background: transparent; border: none; }}
        #findField {{ background: {fbg}; border: 1px solid {fbd}; border-radius: 4px; padding: 1px 4px;
                      font-size: {size}pt; color: {t}; selection-background-color: {chk}; }}
        #findField:focus {{ border-color: {t}; }}
        #findField[miss="true"] {{ border-color: rgb(220, 60, 60); }}
        #findCount {{ background: transparent; color: {s}; font-size: {max(7, size - 1)}pt; padding: 0 3px; }}
        #findBar QToolButton {{ font-size: 9pt; }}
        #findBar QToolButton:disabled {{ color: {s}; }}
        #footer, #labels {{ background: transparent; color: {s}; font-size: {max(7, size - 2)}pt; }}
        #chip {{ color: {s}; font-size: {max(7, size - 1)}pt; padding: 1px 4px; border-radius: 4px; }}
        #chip:hover {{ background: {h}; color: {t}; }}
        #addItem {{ color: {s}; font-size: {size}pt; padding: 2px 0; }}
        QToolButton {{ border: none; border-radius: 4px; color: {t}; font-size: 12pt; background: transparent; }}
        QToolButton:hover {{ background: {h}; }}
        QCheckBox {{ background: transparent; }}
        QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid {box_border}; border-radius: 3px;
                               background: transparent; }}
        QCheckBox::indicator:checked {{ background: {chk}; border-color: {chk}; }}
        QScrollBar:vertical {{ width: 8px; background: transparent; }}
        QScrollBar::handle:vertical {{ background: {sb}; border-radius: 4px; min-height: 20px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    """
    if pal.lamp:
        pill = css_color(_a(pal.lamp, 0.24))
        css += f"""
        #title {{ font-size: {size + 3}pt; }}
        #subject {{ font-size: {size + 1}pt; padding: 0 16px 2px 16px; }}
        #body {{ padding: 0 14px 6px 14px; }}
        #count {{ background: transparent; color: {s}; font-size: {max(7, size - 2)}pt; padding-right: 10px; }}
        #chip {{ background: {pill}; color: {t}; font-size: {max(7, size - 1)}pt; padding: 1px 9px;
                 border-radius: 9px; }}
        #addItem {{ padding-left: 0; }}
        QCheckBox::indicator {{ width: 18px; height: 18px; }}
        """
    return css
