"""Appearance window: themes, transparency, glass, shape, text. Changes apply live."""
from __future__ import annotations

import random
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFontComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from . import snapping, theme
from .i18n import _
from .model import COLOR_LABELS, COLORS
from .note_window import color_icon

if TYPE_CHECKING:
    from .app import Controller


# ------------------------------------------------------------------ preview

class Preview(QWidget):
    """A sample note on a fake wallpaper, painted with the same code as the real notes."""

    BACKGROUNDS = ("Colourful", "Dark", "Light")

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 330)
        self.look = theme.normalize_look(None)
        self.note_color = "YELLOW"
        self.bg_kind = "Colourful"
        self._wall: QImage | None = None
        self._noise = self._make_noise()

    @staticmethod
    def _make_noise() -> QPixmap:
        img = QImage(128, 128, QImage.Format_ARGB32)
        rnd = random.Random(7)
        for y in range(128):
            for x in range(128):
                v = rnd.randint(0, 255)
                img.setPixelColor(x, y, QColor(v, v, v, 10))
        return QPixmap.fromImage(img)

    def set_state(self, look: dict, note_color: str, bg_kind: str):
        if bg_kind != self.bg_kind:
            self._wall = None
        self.look, self.note_color, self.bg_kind = dict(look), note_color, bg_kind
        self.update()

    def resizeEvent(self, e):
        self._wall = None
        super().resizeEvent(e)

    def _wallpaper(self) -> QImage:
        if self._wall is not None and self._wall.size() == self.size():
            return self._wall
        img = QImage(self.size(), QImage.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if self.bg_kind == "Dark":
            base = [("#0b1020", 0.0), ("#1b2440", 1.0)]
            blobs = [("#3a2f6b", 0.25, 0.3), ("#14506b", 0.8, 0.75), ("#5b2340", 0.75, 0.15)]
        elif self.bg_kind == "Light":
            base = [("#e9eef5", 0.0), ("#cfd9e6", 1.0)]
            blobs = [("#ffffff", 0.2, 0.25), ("#b7cbe2", 0.85, 0.8), ("#f3d9c6", 0.8, 0.2)]
        else:
            base = [("#103a5c", 0.0), ("#2d7a6e", 1.0)]
            blobs = [("#ff8a3d", 0.15, 0.2), ("#ffd23d", 0.85, 0.15), ("#c63dff", 0.8, 0.85), ("#3dd6ff", 0.1, 0.9)]
        g = QLinearGradient(0, 0, w, h)
        for c, t in base:
            g.setColorAt(t, QColor(c))
        p.fillRect(img.rect(), g)
        for c, fx, fy in blobs:
            rg = QRadialGradient(QPointF(w * fx, h * fy), max(w, h) * 0.45)
            col = QColor(c)
            rg.setColorAt(0, col)
            col.setAlpha(0)
            rg.setColorAt(1, col)
            p.fillRect(img.rect(), rg)
        p.setPen(QPen(QColor(255, 255, 255, 70), 2))
        for i in range(9):   # some detail so blur and transparency are visible
            p.drawLine(QPointF(0, h * (0.1 + i * 0.1)), QPointF(w, h * (0.02 + i * 0.1)))
        f = QFont()
        f.setPointSize(26)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 120))
        p.drawText(QRectF(0, h * 0.3, w, 60), Qt.AlignCenter, _("Wallpaper"))
        p.end()
        self._wall = img
        return img

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        wall = self._wallpaper()
        p.drawImage(0, 0, wall)
        look = self.look
        pal = theme.resolve(look, self.note_color)
        cw, ch = 250, 236
        card = QRectF((self.width() - cw) / 2, (self.height() - ch) / 2, cw, ch)
        path = QPainterPath()
        path.addRoundedRect(card, pal.radius, pal.radius)

        if pal.blur != "off":
            # fake the Windows blur for the preview: shrink and grow the wallpaper
            small = wall.scaled(max(1, wall.width() // 14), max(1, wall.height() // 14),
                                Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            blurred = small.scaled(wall.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p.save()
            p.setClipPath(path)
            p.drawImage(0, 0, blurred)
            if pal.blur == "acrylic":
                p.fillRect(card, QColor(255, 255, 255, 18) if not pal.dark else QColor(0, 0, 0, 30))
                p.drawTiledPixmap(card, self._noise)
            p.restore()

        theme.paint_shadow(p, card, pal, pal.margin(8))
        theme.paint_card(p, card, pal)
        self._paint_sample(p, card, pal, look)
        p.end()

    def _paint_sample(self, p: QPainter, card: QRectF, pal: theme.Palette, look: dict):
        size = look["font_size"]
        base = QFont(look["font_family"]) if look["font_family"] else QFont()
        title_f = QFont(base)
        title_f.setPointSizeF(size + (3 if pal.lamp else 1))
        title_f.setWeight(QFont.DemiBold if look["title_bold"] else QFont.Normal)
        body_f = QFont(base)
        body_f.setPointSizeF(size)
        small_f = QFont(base)
        small_f.setPointSizeF(max(7, size - 2))

        left = theme.text_left(pal) if pal.lamp or pal.accent_style in ("dot", "stripe") else 10
        hy = card.top() + pal.header_h / 2
        title = _("Groceries")
        p.setFont(title_f)
        fm = QFontMetricsF(title_f)
        ty = hy + fm.ascent() / 2 - fm.descent() / 2
        if pal.lamp:
            ty = hy + fm.capHeight() / 2
        if pal.glow:
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1), (0, 2), (0, -2)):
                p.setPen(QColor(255, 255, 255, int(70 * pal.opacity)))
                p.drawText(QPointF(card.left() + left + dx, ty + dy), title)
        p.setPen(pal.text)
        p.drawText(QPointF(card.left() + left, ty), title)

        if look["header_mode"] == "always":
            p.setFont(QFont(base.family(), 12))
            p.setPen(pal.text)
            p.drawText(QPointF(card.right() - 46, ty), "+")
            p.drawText(QPointF(card.right() - 24, ty), "⋯")

        pr = theme.panel_rect(card, pal)
        inner = pr.adjusted(6, 4, -6, -4) if pr is not None else card.adjusted(left, pal.header_h + 6, -left if pal.lamp else -10, -10)
        if pr is None and pal.accent_style == "stripe":
            inner.adjust(2, 0, 0, 0)
        tight = 0.8 if pal.lamp else 1.0       # its font already has room between the lines
        if pal.lamp:
            theme.paint_progress(p, QRectF(inner.left(), inner.top() - 4, inner.width(), 3), pal, 0.5)
            inner.adjust(0, 6, 0, 0)
        p.setFont(body_f)
        fm = QFontMetricsF(body_f)
        y = inner.top() + fm.ascent()
        p.setPen(pal.text)
        p.drawText(QPointF(inner.left(), y), _("Pick up on the way home:"))
        y += fm.height() * 1.45 * tight
        for text, done in ((_("Oat milk"), True), (_("Basil"), False), (_("Lemons"), False), (_("Coffee beans"), True)):
            box = QRectF(inner.left(), y - fm.ascent() + 1, 13, 13)
            if pal.lamp:
                theme.paint_tick(p, QRectF(box.left(), y - fm.capHeight() / 2 - 8, 16, 16), pal, done)
            elif done:
                p.setPen(Qt.NoPen)
                p.setBrush(pal.check_fill)
                p.drawRoundedRect(box, 3, 3)
                p.setPen(QPen(QColor(255, 255, 255, int(255 * pal.opacity)), 1.8))
                p.drawPolyline([QPointF(box.left() + 3, box.center().y()),
                                QPointF(box.left() + 5.5, box.bottom() - 3.5),
                                QPointF(box.right() - 3, box.top() + 3.5)])
            else:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(pal.subtext, 1))
                p.drawRoundedRect(box, 3, 3)
            f = QFont(body_f)
            f.setStrikeOut(done)
            p.setFont(f)
            p.setPen(pal.subtext if done else pal.text)
            p.drawText(QPointF(inner.left() + (26 if pal.lamp else 20), y), text)
            y += fm.height() * 1.35 * tight
        p.setFont(small_f)
        p.setPen(pal.subtext)
        p.drawText(QPointF(inner.left(), min(inner.bottom() - 2, y + 4)), "#" + _("home"))


# ------------------------------------------------------------------ dialog

def _slider(lo: int, hi: int) -> QSlider:
    s = QSlider(Qt.Horizontal)
    s.setRange(lo, hi)
    s.setPageStep(5)
    return s


class _ColorButton(QPushButton):
    def __init__(self, title: str):
        super().__init__()
        self.title = title
        self.color = QColor("#74b8fc")
        self.setFixedWidth(64)
        self.clicked.connect(self._pick)
        self.on_change = lambda c: None

    def set_color(self, c: QColor):
        self.color = QColor(c)
        self.setStyleSheet(f"background: {self.color.name()}; border: 1px solid #888; border-radius: 4px; "
                           "min-height: 20px;")

    def _pick(self):
        c = QColorDialog.getColor(self.color, self, self.title)
        if c.isValid():
            self.set_color(c)
            self.on_change(c)


class AppearanceDialog(QDialog):
    def __init__(self, ctl: "Controller"):
        super().__init__(None)
        self.ctl = ctl
        self.setWindowTitle(_("Underlay Notes: appearance"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(820, 640)
        self.look = dict(ctl.look)
        self._loading = False
        self._apply_timer = QTimer(self, singleShot=True, interval=90)
        self._apply_timer.timeout.connect(lambda: self.ctl.set_look(self.look))

        root = QHBoxLayout(self)

        # left: preview
        left = QVBoxLayout()
        self.preview = Preview()
        left.addWidget(self.preview, 1)
        pv = QFormLayout()
        self.pv_color = QComboBox()
        for k in COLORS:
            self.pv_color.addItem(color_icon(k), _(COLOR_LABELS[k]), k)
        self.pv_color.setCurrentIndex(list(COLORS).index("YELLOW"))
        self.pv_bg = QComboBox()
        for b in Preview.BACKGROUNDS:
            self.pv_bg.addItem(_(b), b)
        pv.addRow(_("Preview note colour"), self.pv_color)
        pv.addRow(_("Preview wallpaper"), self.pv_bg)
        left.addLayout(pv)
        hint = QLabel(_("Changes apply to your notes right away. The preview imitates the Windows blur; "
                      "the real notes use the real one."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #777;")
        left.addWidget(hint)
        root.addLayout(left, 5)

        # right: settings
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        host = QWidget()
        form_lay = QVBoxLayout(host)
        scroll.setWidget(host)
        root.addWidget(scroll, 6)

        g = QGroupBox(_("Theme"))
        f = QFormLayout(g)
        self.preset = QComboBox()
        for key, label, _v in theme.PRESETS:
            self.preset.addItem(_(label), key)
        f.addRow(_("Style"), self.preset)
        self.accent = QComboBox()
        for key, label in (("tint", _("Tinted background")), ("stripe", _("Stripe on the left")),
                           ("dot", _("Dot in the title bar")), ("none", _("Not shown"))):
            self.accent.addItem(label, key)
        f.addRow(_("Note colour shows as"), self.accent)
        self.stripe, self.stripe_lbl = _slider(theme.STRIPE_MIN, theme.STRIPE_MAX), QLabel()
        f.addRow(_("Stripe width"), self._with_label(self.stripe, self.stripe_lbl))
        note = QLabel(_("Picking a style loads its recommended settings. Everything below stays adjustable."))
        note.setWordWrap(True)
        note.setStyleSheet("color: #777;")
        f.addRow(note)
        form_lay.addWidget(g)

        g = QGroupBox(_("Transparency"))
        f = QFormLayout(g)
        self.bg_op, self.bg_op_lbl = _slider(0, 100), QLabel()
        self.op, self.op_lbl = _slider(20, 100), QLabel()
        f.addRow(_("Background"), self._with_label(self.bg_op, self.bg_op_lbl))
        f.addRow(_("Whole note"), self._with_label(self.op, self.op_lbl))
        expl = QLabel(_("Background makes only the card see-through; text stays solid. "
                      "Whole note fades everything, text included."))
        expl.setWordWrap(True)
        expl.setStyleSheet("color: #777;")
        f.addRow(expl)
        form_lay.addWidget(g)

        g = QGroupBox(_("Glass"))
        f = QFormLayout(g)
        self.blur = QComboBox()
        for key, label in (("off", _("Off")), ("blur", _("Aero blur (Windows 7 style)")),
                           ("acrylic", _("Acrylic (like Windows 11 menus)"))):
            self.blur.addItem(label, key)
        f.addRow(_("Blur behind the note"), self.blur)
        self.aero_tint = QComboBox()
        for key, label in (("note", _("Note colour")), ("windows", _("Windows accent colour")), ("custom", _("Custom"))):
            self.aero_tint.addItem(label, key)
        self.aero_color = _ColorButton(_("Glass colour"))
        f.addRow(_("Aero glass colour"), self._row(self.aero_tint, self.aero_color))
        self.aero_panel = QCheckBox(_("Frosted white writing area inside the glass"))
        f.addRow("", self.aero_panel)
        gl = QLabel(_("Blur works on Windows 10 and 11, and needs the background to be partly transparent. "
                    "Acrylic can feel a bit laggy while dragging on some PCs; Aero blur doesn't."))
        gl.setWordWrap(True)
        gl.setStyleSheet("color: #777;")
        f.addRow(gl)
        form_lay.addWidget(g)

        g = QGroupBox(_("Shape"))
        f = QFormLayout(g)
        self.radius, self.radius_lbl = _slider(0, 20), QLabel()
        f.addRow(_("Rounded corners"), self._with_label(self.radius, self.radius_lbl))
        self.shadow = QCheckBox(_("Soft shadow"))
        self.border = QCheckBox(_("Thin border"))
        f.addRow("", self._row(self.shadow, self.border))
        if theme.IS_WIN11:
            w11 = QLabel(_("With blur on, Windows 11 rounds the corners itself (small or normal)."))
            w11.setStyleSheet("color: #777;")
            f.addRow(w11)
        form_lay.addWidget(g)

        g = QGroupBox(_("Text"))
        f = QFormLayout(g)
        self.sys_font = QCheckBox(_("System font"))
        self.font = QFontComboBox()
        f.addRow(_("Font"), self._row(self.sys_font, self.font))
        self.size = QSpinBox()
        self.size.setRange(7, 28)
        self.size.setSuffix(" pt")
        self.bold = QCheckBox(_("Bold titles"))
        f.addRow(_("Size"), self._row(self.size, self.bold))
        self.auto_text = QCheckBox(_("Automatic"))
        self.text_color = _ColorButton(_("Text colour"))
        f.addRow(_("Text colour"), self._row(self.auto_text, self.text_color))
        form_lay.addWidget(g)

        g = QGroupBox(_("Title bar"))
        f = QFormLayout(g)
        self.header_mode = QComboBox()
        self.header_mode.addItem(_("Always show the buttons"), "always")
        self.header_mode.addItem(_("Show buttons only when the mouse is over the note"), "hover")
        f.addRow(_("Buttons"), self.header_mode)
        form_lay.addWidget(g)

        g = QGroupBox(_("Snapping"))
        f = QFormLayout(g)
        self.snap_on = QCheckBox(_("Snap to other notes and screen edges"))
        f.addRow(self.snap_on)
        self.snap_gap, self.snap_gap_lbl = _slider(snapping.GAP_MIN, snapping.GAP_MAX), QLabel()
        f.addRow(_("Space between notes"), self._with_label(self.snap_gap, self.snap_gap_lbl))
        self.snap_dist, self.snap_dist_lbl = _slider(snapping.DIST_MIN, snapping.DIST_MAX), QLabel()
        f.addRow(_("Snap distance"), self._with_label(self.snap_dist, self.snap_dist_lbl))
        sn = QLabel(_("While you drag or resize a note, it jumps into line with nearby notes and the screen "
                      "edges once it comes within the snap distance. Hold Alt to place it freely."))
        sn.setWordWrap(True)
        sn.setStyleSheet("color: #777;")
        f.addRow(sn)
        form_lay.addWidget(g)

        btns = QHBoxLayout()
        reset = QPushButton(_("Reset to defaults"))
        self.old_look = QPushButton(_("Put my old look back"))
        self.old_look.clicked.connect(self._old_look)
        close = QPushButton(_("Close"))
        close.setDefault(True)
        btns.addWidget(reset)
        btns.addWidget(self.old_look)
        btns.addStretch(1)
        btns.addWidget(close)
        form_lay.addLayout(btns)
        form_lay.addStretch(1)

        # signals
        self.preset.activated.connect(self._preset_chosen)
        self.pv_color.currentIndexChanged.connect(self._refresh_preview)
        self.pv_bg.currentIndexChanged.connect(self._refresh_preview)
        for combo, key in ((self.accent, "accent_style"), (self.blur, "blur"), (self.aero_tint, "aero_tint"),
                           (self.header_mode, "header_mode")):
            combo.currentIndexChanged.connect(lambda _i, c=combo, k=key: self._set(k, c.currentData()))
        for slider, key in ((self.bg_op, "bg_opacity"), (self.op, "opacity"), (self.radius, "radius"),
                            (self.stripe, "stripe_width")):
            slider.valueChanged.connect(lambda v, k=key: self._set(k, int(v)))
        for box, key in ((self.aero_panel, "aero_panel"), (self.shadow, "shadow"), (self.border, "border"),
                         (self.bold, "title_bold")):
            box.toggled.connect(lambda v, k=key: self._set(k, bool(v)))
        self.size.valueChanged.connect(lambda v: self._set("font_size", int(v)))
        self.sys_font.toggled.connect(self._font_changed)
        self.font.currentFontChanged.connect(lambda _f: self._font_changed())
        self.auto_text.toggled.connect(self._text_color_changed)
        self.text_color.on_change = lambda c: self._text_color_changed()
        self.aero_color.on_change = lambda c: self._set("aero_custom", c.name())
        self.snap_on.toggled.connect(lambda v: self._set_snap(enabled=bool(v)))
        self.snap_gap.valueChanged.connect(lambda v: self._set_snap(gap=int(v)))
        self.snap_dist.valueChanged.connect(lambda v: self._set_snap(distance=int(v)))
        reset.clicked.connect(self._reset)
        close.clicked.connect(self.close)

    # ---------------------------------------------------------- helpers
    @staticmethod
    def _row(*widgets) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            lay.addWidget(x)
        lay.addStretch(1)
        return w

    @staticmethod
    def _with_label(slider: QSlider, label: QLabel) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(slider, 1)
        label.setMinimumWidth(44)
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(label)
        return w

    @staticmethod
    def _select(combo: QComboBox, data):
        i = combo.findData(data)
        combo.setCurrentIndex(max(0, i))

    # ---------------------------------------------------------- load / sync
    def load(self):
        self.look = dict(self.ctl.look)
        self.old_look.setVisible(isinstance(self.ctl.store.settings.get("old_look"), dict))
        self._sync_widgets()

    def _sync_widgets(self):
        self._loading = True
        lk = self.look
        self._select(self.preset, lk["preset"])
        self._select(self.accent, lk["accent_style"])
        self._select(self.blur, lk["blur"])
        self._select(self.aero_tint, lk["aero_tint"])
        self._select(self.header_mode, lk["header_mode"])
        self.bg_op.setValue(lk["bg_opacity"])
        self.op.setValue(lk["opacity"])
        self.radius.setValue(lk["radius"])
        self.stripe.setValue(lk["stripe_width"])
        self.aero_panel.setChecked(lk["aero_panel"])
        self.shadow.setChecked(lk["shadow"])
        self.border.setChecked(lk["border"])
        self.bold.setChecked(lk["title_bold"])
        self.size.setValue(lk["font_size"])
        self.sys_font.setChecked(not lk["font_family"])
        if lk["font_family"]:
            self.font.setCurrentFont(QFont(lk["font_family"]))
        self.auto_text.setChecked(not lk["text_color"])
        self.text_color.set_color(QColor(lk["text_color"] or "#202124"))
        self.aero_color.set_color(QColor(lk["aero_custom"]))
        sn = self.ctl.snap
        self.snap_on.setChecked(sn["enabled"])
        self.snap_gap.setValue(sn["gap"])
        self.snap_dist.setValue(sn["distance"])
        self._loading = False
        self._update_enabled()
        self._refresh_preview()

    def _update_enabled(self):
        lk = self.look
        aero = lk["theme"] == "aero"
        self.aero_tint.setEnabled(aero)
        self.aero_color.setEnabled(aero and lk["aero_tint"] == "custom")
        self.aero_panel.setEnabled(aero)
        own = aero or lk["theme"] == "lamplight"       # these show the note colour their own way
        self.accent.setEnabled(not own)
        self.stripe.setEnabled(not own and lk["accent_style"] == "stripe")
        self.font.setEnabled(not self.sys_font.isChecked())
        self.text_color.setEnabled(not self.auto_text.isChecked())
        self.shadow.setEnabled(lk["blur"] == "off")
        self.bg_op_lbl.setText(f"{lk['bg_opacity']}%")
        self.op_lbl.setText(f"{lk['opacity']}%")
        self.radius_lbl.setText(f"{lk['radius']} px")
        self.stripe_lbl.setText(f"{lk['stripe_width']} px")
        self.snap_gap.setEnabled(self.snap_on.isChecked())
        self.snap_dist.setEnabled(self.snap_on.isChecked())
        self.snap_gap_lbl.setText(f"{self.snap_gap.value()} px")
        self.snap_dist_lbl.setText(f"{self.snap_dist.value()} px")

    def _refresh_preview(self):
        self.preview.set_state(theme.normalize_look(self.look), self.pv_color.currentData() or "YELLOW",
                               self.pv_bg.currentData() or "Colourful")

    # ---------------------------------------------------------- changes
    def _set(self, key: str, value):
        if self._loading:
            return
        self.look[key] = value
        self._changed()

    def _set_snap(self, **changes):
        if self._loading:
            return
        self.ctl.set_snap(**changes)
        self._update_enabled()

    def _changed(self):
        self.look = theme.normalize_look(self.look)
        self._update_enabled()
        self._refresh_preview()
        self._apply_timer.start()

    def _preset_chosen(self, _index: int):
        key = self.preset.currentData()
        values = next(v for k, _l, v in theme.PRESETS if k == key)
        was, now = self.look["theme"] == "lamplight", values["theme"] == "lamplight"
        if now and not was:
            theme.enter_lamplight(self.look)
        elif was and not now:
            theme.leave_lamplight(self.look)
        self.look.update(values)
        self.look["preset"] = key
        self.look = theme.normalize_look(self.look)
        self._sync_widgets()
        self._apply_timer.start()

    def _font_changed(self):
        if self._loading:
            return
        self.look["font_family"] = "" if self.sys_font.isChecked() else self.font.currentFont().family()
        self._changed()

    def _text_color_changed(self):
        if self._loading:
            return
        self.look["text_color"] = "" if self.auto_text.isChecked() else self.text_color.color.name()
        self._changed()

    def _old_look(self):
        """Exactly what the notes looked like before the update to Lamplight."""
        self.look = theme.normalize_look(self.ctl.store.settings.get("old_look"))
        self._sync_widgets()
        self._apply_timer.start()

    def _reset(self):
        self.look = theme.normalize_look(None)
        self.ctl.set_snap(**snapping.DEFAULTS)
        self._sync_widgets()
        self._apply_timer.start()

    def closeEvent(self, e):
        if self._apply_timer.isActive():
            self._apply_timer.stop()
            self.ctl.set_look(self.look)
        super().closeEvent(e)
