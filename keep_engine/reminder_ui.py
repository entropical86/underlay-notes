"""Reminder dialog and the alert popup."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QDate, QPoint, QRectF, Qt, QTime, QTimer
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QPushButton, QSlider, QTimeEdit, QToolButton, QVBoxLayout, QWidget,
)

from . import reminders, sounds, theme
from .i18n import _, locale
from .model import Note, Reminder

if TYPE_CHECKING:
    from .app import Controller

LEADS = (0, 5, 10, 15, 30, 60, 120, 1440)


def lead_label(m: int) -> str:
    if m == 0:
        return _("At the time itself")
    if m < 60:
        return _("{n} minutes before").format(n=m)
    if m < 1440:
        return _("{n} hour(s) before").format(n=m // 60)
    return _("{n} day(s) before").format(n=m // 1440)


class ReminderDialog(QDialog):
    def __init__(self, note: Note, ctl: "Controller"):
        super().__init__(None)
        self.note, self.ctl = note, ctl
        self.setWindowTitle(_("Reminder: {title}").format(title=note.display_title()))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(460)
        self.removed = False
        defaults = ctl.store.settings.get("reminder_defaults", {})
        r = note.reminder or Reminder(sound=defaults.get("sound", "builtin:chime"),
                                      volume=int(defaults.get("volume", 80)),
                                      loop_sound=bool(defaults.get("loop_sound", False)))
        self.r = replace(r)
        start = reminders.parse(r.at) if r.at else (datetime.now() + timedelta(hours=1)).replace(minute=0)

        lay = QVBoxLayout(self)
        quick = QHBoxLayout()
        for label, fn in ((_("In 1 hour"), lambda: datetime.now() + timedelta(hours=1)),
                          (_("This evening 20:00"), self._evening),
                          (_("Tomorrow 9:00"), lambda: (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0)),
                          (_("Next Monday 9:00"), self._next_monday)):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, f=fn: self._set_dt(f()))
            quick.addWidget(b)
        lay.addLayout(quick)

        form = QFormLayout()
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setLocale(locale())
        self.date.setDisplayFormat("dddd d MMMM yyyy")
        self.time = QTimeEdit()
        self.time.setDisplayFormat("HH:mm")
        row = QHBoxLayout()
        row.addWidget(self.date, 1)
        row.addWidget(self.time)
        form.addRow(_("When"), row)

        self.repeat = QComboBox()
        for key in reminders.REPEATS:
            self.repeat.addItem(reminders.repeat_label(key), key)
        form.addRow(_("Repeat"), self.repeat)

        self.lead = QComboBox()
        for m in sorted(set(LEADS) | {self.r.lead_min}):
            self.lead.addItem(lead_label(m), m)
        form.addRow(_("Alert me"), self.lead)

        self.popup = QCheckBox(_("Show a popup on the screen"))
        form.addRow("", self.popup)

        self.sound = QComboBox()
        self._fill_sounds()
        self.play_btn = QToolButton()
        self.play_btn.setText("▶")
        self.play_btn.setToolTip(_("Play"))
        self.stop_btn = QToolButton()
        self.stop_btn.setText("■")
        self.stop_btn.setToolTip(_("Stop"))
        srow = QHBoxLayout()
        srow.addWidget(self.sound, 1)
        srow.addWidget(self.play_btn)
        srow.addWidget(self.stop_btn)
        form.addRow(_("Sound"), srow)

        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(10, 100)
        self.vol_lbl = QLabel()
        self.vol_lbl.setMinimumWidth(40)
        vrow = QHBoxLayout()
        vrow.addWidget(self.volume, 1)
        vrow.addWidget(self.vol_lbl)
        form.addRow(_("Volume"), vrow)
        self.loop = QCheckBox(_("Keep ringing until I respond (at most 2 minutes)"))
        form.addRow("", self.loop)
        lay.addLayout(form)

        self.outlook_lbl = QLabel()
        self.outlook_lbl.setWordWrap(True)
        self.outlook_lbl.setStyleSheet("color: #777;")
        lay.addWidget(self.outlook_lbl)

        btns = QHBoxLayout()
        self.remove_btn = QPushButton(_("Remove reminder"))
        self.remove_btn.setVisible(note.reminder is not None)
        cancel = QPushButton(_("Cancel"))
        save = QPushButton(_("Save"))
        save.setDefault(True)
        btns.addWidget(self.remove_btn)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

        # values
        self._set_dt(start)
        self.repeat.setCurrentIndex(max(0, self.repeat.findData(self.r.repeat)))
        self.lead.setCurrentIndex(max(0, self.lead.findData(self.r.lead_min)))
        self.popup.setChecked(self.r.alert)
        self.volume.setValue(self.r.volume)
        self.loop.setChecked(self.r.loop_sound)
        self._vol_changed(self.r.volume)
        self._update_outlook_text()

        self.sound.activated.connect(self._sound_chosen)
        self.play_btn.clicked.connect(self._preview)
        self.stop_btn.clicked.connect(self.ctl.player.stop)
        self.volume.valueChanged.connect(self._vol_changed)
        self.remove_btn.clicked.connect(self._remove)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)

    # ---------------------------------------------------------- helpers
    @staticmethod
    def _evening() -> datetime:
        now = datetime.now()
        t = now.replace(hour=20, minute=0, second=0)
        return t if t > now else t + timedelta(days=1)

    @staticmethod
    def _next_monday() -> datetime:
        now = datetime.now()
        days = (7 - now.weekday()) % 7 or 7
        return (now + timedelta(days=days)).replace(hour=9, minute=0)

    def _set_dt(self, dt: datetime):
        self.date.setDate(QDate(dt.year, dt.month, dt.day))
        self.time.setTime(QTime(dt.hour, dt.minute))

    def _dt(self) -> datetime:
        d, t = self.date.date(), self.time.time()
        return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute())

    def _fill_sounds(self, select: Optional[str] = None):
        self.sound.clear()
        for key, label in sounds.available():
            self.sound.addItem(label, key)
        self.sound.addItem(_("Choose a WAV file…"), "__pick__")
        i = self.sound.findData(select or self.r.sound)
        self.sound.setCurrentIndex(i if i >= 0 else 1)

    def _sound_chosen(self, _i: int):
        if self.sound.currentData() != "__pick__":
            return
        path, _f = QFileDialog.getOpenFileName(self, _("Choose a sound"), str(Path.home()), _("Sounds (*.wav)"))
        if path:
            try:
                key = sounds.add_custom(Path(path))
                self._fill_sounds(select=key)
                return
            except (ValueError, OSError) as e:
                QMessageBox.warning(self, _("Sound"), str(e))
        self._fill_sounds()

    def _preview(self):
        key = self.sound.currentData()
        if key and key != "__pick__":
            self.ctl.player.play(key, self.volume.value(), loop=False)

    def _vol_changed(self, v: int):
        self.vol_lbl.setText(f"{v}%")

    def _update_outlook_text(self):
        if self.ctl.cal_source in ("microsoft", "ics"):
            src_key = self.ctl.cal_source
            label = self.ctl.calendar_label()
            st = self.ctl.calendar_settings()
            linked = bool(self.r.outlook_gid and self.r.link_source == src_key)
            if not st["enabled"]:
                self.outlook_lbl.setText(_("{calendar} sync is off. Turn it on in the tray menu under Calendar sync.")
                                         .format(calendar=label))
            elif src_key == "ics":
                self.outlook_lbl.setText(_("This reminder comes from your calendar link. Changes made here stay "
                                           "here.") if linked else
                                         _("Reminders made here stay in Underlay Notes: a calendar link can only "
                                           "be read."))
            elif linked:
                self.outlook_lbl.setText(_("This reminder is linked to your {calendar} calendar. Changes go there "
                                           "at the next sync.").format(calendar=label))
            else:
                self.outlook_lbl.setText(_("This reminder will be added to your {calendar} calendar at the next "
                                           "sync.").format(calendar=label))
            return
        if self.ctl.cal_source == "google":
            st = self.ctl.calendar_settings()
            if not st["enabled"]:
                self.outlook_lbl.setText(_("Google Calendar sync is off. Turn it on in the tray menu to see "
                                           "reminders in your Google Calendar."))
            elif self.r.outlook_gid and self.r.link_source == "google":
                src = _("from Google Calendar") if self.r.from_outlook else _("synced with Google Calendar")
                self.outlook_lbl.setText(_("This reminder is {src}. Changes go to Google at the next sync.")
                                         .format(src=src))
            else:
                self.outlook_lbl.setText(_("This reminder will be added to your Google Calendar at the next sync."))
            return
        st = self.ctl.outlook_settings()
        if not st["enabled"]:
            self.outlook_lbl.setText(_("Outlook sync is off. Turn it on in the tray menu to see reminders "
                                       "in your Outlook calendar."))
        elif self.r.outlook_gid:
            src = _("from Outlook") if self.r.from_outlook else _("synced with Outlook")
            self.outlook_lbl.setText(_("This reminder is {src}. Changes go to Outlook at the next sync.")
                                     .format(src=src))
        else:
            self.outlook_lbl.setText(_("This reminder will be added to your Outlook calendar at the next sync."))

    # ---------------------------------------------------------- results
    def _save(self):
        r = self.r
        dt = self._dt()
        new_at = reminders.fmt(dt)
        if new_at != r.at or self.repeat.currentData() != r.repeat:
            r.done = False
            r.snoozed_until = 0.0
        r.at = new_at
        r.anchor_day = dt.day
        r.repeat = self.repeat.currentData()
        if r.repeat == "weekdays":
            r.at = reminders.fmt(reminders._first_weekday(dt))
        r.lead_min = int(self.lead.currentData())
        r.alert = self.popup.isChecked()
        key = self.sound.currentData()
        r.sound = key if key and key != "__pick__" else "none"
        r.volume = self.volume.value()
        r.loop_sound = self.loop.isChecked()
        self.ctl.store.settings["reminder_defaults"] = {"sound": r.sound, "volume": r.volume,
                                                        "loop_sound": r.loop_sound}
        self.ctl.player.stop()
        self.accept()

    def _remove(self):
        self.removed = True
        self.ctl.player.stop()
        self.accept()

    def result_reminder(self) -> Optional[Reminder]:
        return None if self.removed else self.r

    def closeEvent(self, e):
        self.ctl.player.stop()
        super().closeEvent(e)


# ------------------------------------------------------------------ alert popup

class AlertWindow(QWidget):
    """Always-on-top reminder card in the bottom-right corner. Stays until he responds."""

    def __init__(self, note: Note, ctl: "Controller", missed: bool = False):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.note, self.ctl = note, ctl
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFixedWidth(360)
        look = dict(ctl.look)
        look.update(bg_opacity=max(look["bg_opacity"], 94), blur="off", shadow=True, opacity=100)
        pal = theme.resolve(look, note.color)
        self.pal = replace(pal, divider=None, panel=None, panel_border=None,
                           accent_style="stripe" if pal.accent_style in ("stripe", "dot", "tint") and not pal.aero
                           else pal.accent_style)
        self.setStyleSheet(theme.widget_stylesheet(look, self.pal) + f"""
            QLabel {{ color: {theme.css_color(self.pal.text)}; background: transparent; }}
            #kicker {{ color: {theme.css_color(self.pal.subtext)}; font-size: {look['font_size']}pt; }}
            #atitle {{ font-size: {look['font_size'] + 5}pt; font-weight: 600; }}
            #abody {{ font-size: {look['font_size'] + 1}pt; }}
            QPushButton {{ color: {theme.css_color(self.pal.text)}; background: {theme.css_color(self.pal.hover)};
                          border: 1px solid {theme.css_color(theme._a(self.pal.text, 0.25))}; border-radius: 5px;
                          padding: 6px 14px; font-size: {look['font_size'] + 1}pt; }}
            QPushButton:hover {{ background: {theme.css_color(theme._a(self.pal.text, 0.15))}; }}
            #done {{ background: {theme.css_color(self.pal.check_fill)}; color: white; border: none; }}
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 22, 20)
        lay.setSpacing(6)
        kicker = QLabel(("⏰  " + _("Missed reminder")) if missed else ("⏰  " + _("Reminder")))
        kicker.setObjectName("kicker")
        kicker.setTextFormat(Qt.PlainText)
        title = QLabel(note.display_title())
        title.setObjectName("atitle")
        title.setTextFormat(Qt.PlainText)
        title.setWordWrap(True)
        when = QLabel(reminders.describe(note.reminder, with_repeat=False) if note.reminder else "")
        when.setObjectName("kicker")
        when.setTextFormat(Qt.PlainText)
        lay.addWidget(kicker)
        lay.addWidget(title)
        lay.addWidget(when)
        preview = note.text.strip() or "\n".join(("✓ " if i.checked else "• ") + i.text for i in note.checklist)
        if preview:
            lines = preview.splitlines()
            short = "\n".join(lines[:5]) + ("\n…" if len(lines) > 5 else "")
            body = QLabel(short[:600])
            body.setObjectName("abody")
            body.setTextFormat(Qt.PlainText)
            body.setWordWrap(True)
            lay.addSpacing(4)
            lay.addWidget(body)
        lay.addSpacing(10)
        row = QHBoxLayout()
        done = QPushButton(_("Done"))
        done.setObjectName("done")
        done.setCursor(Qt.PointingHandCursor)
        snooze = QPushButton(_("Snooze"))
        snooze.setCursor(Qt.PointingHandCursor)
        open_btn = QPushButton(_("Open note"))
        open_btn.setCursor(Qt.PointingHandCursor)
        row.addWidget(done)
        row.addWidget(snooze)
        row.addStretch(1)
        row.addWidget(open_btn)
        lay.addLayout(row)

        m = QMenu(self)
        for label, mins in ((_("5 minutes"), 5), (_("10 minutes"), 10), (_("30 minutes"), 30),
                            (_("1 hour"), 60), (_("3 hours"), 180), (_("Tomorrow, same time"), 1440)):
            m.addAction(label, lambda mm=mins: self.ctl.alert_snooze(self.note.id, mm))
        snooze.setMenu(m)
        done.clicked.connect(lambda: self.ctl.alert_done(self.note.id))
        open_btn.clicked.connect(lambda: self.ctl.alert_open(self.note.id))
        self.adjustSize()

    def paintEvent(self, e):
        p = QPainter(self)
        card = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        theme.paint_shadow(p, card, self.pal, 8)
        theme.paint_card(p, card, self.pal, show_header_fill=False)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()


# ------------------------------------------------------------------ Outlook settings

class OutlookDialog(QDialog):
    def __init__(self, ctl: "Controller"):
        super().__init__(None)
        self.ctl = ctl
        self.setWindowTitle(_("Outlook sync"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(480)
        st = ctl.outlook_settings()
        lay = QVBoxLayout(self)
        intro = QLabel(_("Underlay Notes syncs with classic Outlook (the Office program) on this PC. "
                         "It talks to Outlook directly and never goes online itself; Outlook keeps "
                         "syncing with your account as usual."))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.enabled = QCheckBox(_("Sync reminders with my Outlook calendar"))
        self.enabled.setChecked(st["enabled"])
        lay.addWidget(self.enabled)
        form = QFormLayout()
        self.days = QComboBox()
        for d in (14, 30, 60, 90, 180, 365):
            self.days.addItem(_("{n} days ahead").format(n=d), d)
        self.days.setCurrentIndex(max(0, self.days.findData(st["days_ahead"])))
        form.addRow(_("Bring in appointments"), self.days)
        lay.addLayout(form)

        cal_row = QHBoxLayout()
        cal_lbl = QLabel(_("Calendars to sync:"))
        self.find_btn = QPushButton(_("Find my calendars"))
        cal_row.addWidget(cal_lbl)
        cal_row.addStretch(1)
        cal_row.addWidget(self.find_btn)
        lay.addLayout(cal_row)
        self.cal_list = QListWidget()
        self.cal_list.setMaximumHeight(130)
        lay.addWidget(self.cal_list)
        self._chosen = list(st["calendars"])
        self._show_chosen()
        self.find_btn.clicked.connect(self._find_calendars)
        self._cal_worker = None
        self.on_desktop = QCheckBox(_("Put new Outlook appointments on the desktop\n(otherwise: All notes)"))
        self.on_desktop.setChecked(st["on_desktop"])
        self.alert = QCheckBox(_("Show the Underlay Notes popup for Outlook appointments"))
        self.alert.setChecked(st["alert"])
        self.outlook_reminds = QCheckBox(_("Let Outlook remind me too for reminders made in Underlay Notes\n"
                                           "(also on my phone)"))
        self.outlook_reminds.setChecked(st["outlook_reminds"])
        for w in (self.on_desktop, self.alert, self.outlook_reminds):
            lay.addWidget(w)
        note = QLabel(_("If Outlook is open it can show its own reminder as well, so you may get two "
                        "for the same appointment."))
        note.setWordWrap(True)
        note.setStyleSheet("color: #777;")
        lay.addWidget(note)
        self.status = QLabel(ctl.outlook_status_text())
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        btns = QHBoxLayout()
        sync = QPushButton(_("Sync now"))
        self.diag_btn = QPushButton(_("Copy diagnosis"))
        self.diag_btn.setToolTip(_("Copies a short technical report (no appointment titles) to paste into a message."))
        close = QPushButton(_("Close"))
        close.setDefault(True)
        btns.addWidget(sync)
        btns.addWidget(self.diag_btn)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)
        sync.clicked.connect(self._sync_now)
        self.diag_btn.clicked.connect(self._diagnose)
        close.clicked.connect(self.accept)
        self._diag_worker = None

    def _diagnose(self):
        from .app import DiagnoseWorker
        self.diag_btn.setEnabled(False)
        self.diag_btn.setText(_("Searching…"))
        self._diag_worker = DiagnoseWorker(int(self.days.currentData()))
        self._diag_worker.finished_report.connect(self._diagnosis_ready)
        self._diag_worker.start()

    def _diagnosis_ready(self, text: str):
        from PySide6.QtGui import QGuiApplication
        if self._diag_worker is not None:
            self._diag_worker.wait()
            self._diag_worker = None
        self.diag_btn.setEnabled(True)
        self.diag_btn.setText(_("Copy diagnosis"))
        QGuiApplication.clipboard().setText(text)
        box = QMessageBox(QMessageBox.Information, _("Copy diagnosis"),
                          _("The report is copied. Paste it into a message (Ctrl+V) and send it."))
        box.setDetailedText(text)
        box.exec()

    def _show_chosen(self):
        self.cal_list.clear()
        if not self._chosen:
            it = QListWidgetItem(_("All calendars in Outlook (click 'Find my calendars' to leave some out)"))
            it.setFlags(Qt.ItemIsEnabled)
            self.cal_list.addItem(it)
            return
        for c in self._chosen:
            it = QListWidgetItem(c.get("name", "?"))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            it.setData(Qt.UserRole, c)
            self.cal_list.addItem(it)

    def _find_calendars(self):
        from .app import CalendarsWorker
        self.find_btn.setEnabled(False)
        self.find_btn.setText(_("Searching…"))
        self._cal_worker = CalendarsWorker(int(self.days.currentData()))
        self._cal_worker.finished_list.connect(self._calendars_found)
        self._cal_worker.start()

    def _calendars_found(self, cals: list, error: str):
        if self._cal_worker is not None:
            self._cal_worker.wait()
            self._cal_worker = None
        self.find_btn.setEnabled(True)
        self.find_btn.setText(_("Find my calendars"))
        if error:
            QMessageBox.warning(self, _("Outlook sync"), error)
            return
        chosen_ids = {c.get("entry_id") for c in self._chosen}
        self.cal_list.clear()
        for c in cals:
            label = _("{name} ({store}): {n} appointment(s) coming up, {total} in total").format(
                name=c["name"], store=c["store"], n=c["upcoming"], total=c["total"])
            if c["default"]:
                label += "  · " + _("main calendar")
            it = QListWidgetItem(label)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            on = c["entry_id"] in chosen_ids or not chosen_ids
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)
            it.setData(Qt.UserRole, {"entry_id": c["entry_id"], "store_id": c["store_id"],
                                     "name": f"{c['name']} ({c['store']})"})
            self.cal_list.addItem(it)
        if not cals:
            self.cal_list.addItem(_("No calendars found."))

    def _checked_calendars(self) -> list:
        """Empty list = all calendars (so calendars added later in Outlook are synced too)."""
        out, total = [], 0
        for i in range(self.cal_list.count()):
            it = self.cal_list.item(i)
            data = it.data(Qt.UserRole)
            if not data:
                continue
            total += 1
            if it.checkState() == Qt.Checked:
                out.append(data)
        if not total:
            return list(self._chosen)
        return [] if len(out) == total else out

    def _store(self):
        self.ctl.set_outlook_settings(enabled=self.enabled.isChecked(), days_ahead=int(self.days.currentData()),
                                      on_desktop=self.on_desktop.isChecked(), alert=self.alert.isChecked(),
                                      outlook_reminds=self.outlook_reminds.isChecked(),
                                      calendars=self._checked_calendars())

    def _sync_now(self):
        self._store()
        self.ctl.sync_outlook(manual=True)
        self.status.setText(_("Syncing…"))

    def accept(self):
        self._store()
        super().accept()
