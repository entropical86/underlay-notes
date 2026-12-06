"""Settings windows for Outlook.com / Microsoft 365 and for a calendar link (Proton and others).
(Google Calendar has its own, google_ui.py.)"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

from . import graph_sync as msync
from . import ics_sync as isync
from .i18n import _

if TYPE_CHECKING:
    from .app import Controller

PROTON_STEPS = (
    "1. Open Proton Calendar in your browser (calendar.proton.me).\n"
    "2. Next to the calendar on the left, click ⋮ > Share.\n"
    "3. Under 'Share with anyone', choose 'Full view' and click 'Create link'.\n"
    "4. Copy the link and paste it here.\n\n"
    "Anyone with this link can see the calendar, so keep it to yourself. In Proton you can switch the "
    "link off again at any time. Other calendars work too: use their secret iCal (.ics) address."
)


def _days_box(current: int) -> QComboBox:
    box = QComboBox()
    for d in (14, 30, 60, 90, 180, 365):
        box.addItem(_("{n} days ahead").format(n=d), d)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


class MicrosoftDialog(QDialog):
    SRC = "microsoft"

    def __init__(self, ctl: "Controller"):
        super().__init__(None)
        self.ctl = ctl
        self.setWindowTitle(_("Outlook.com / Microsoft 365"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(520)
        self._sign_worker = None
        self._cal_worker = None
        st = ctl.web_settings(self.SRC)
        lay = QVBoxLayout(self)

        intro = QLabel(_("Underlay Notes syncs your reminders with your Outlook.com or Microsoft 365 calendar "
                         "(also the one in the new Outlook): appointments come in as notes, and reminders you make "
                         "here go into your calendar. It connects only to Microsoft, and only while this sync is on."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        g = QGroupBox(_("Microsoft account"))
        f = QFormLayout(g)
        self.account_lbl = QLabel()
        self.account_lbl.setTextFormat(Qt.PlainText)
        self.sign_btn = QPushButton()
        row = QHBoxLayout()
        row.addWidget(self.account_lbl, 1)
        row.addWidget(self.sign_btn)
        f.addRow(_("Account"), row)
        lay.addWidget(g)

        self.enabled = QCheckBox(_("Sync reminders with my Microsoft calendar"))
        self.enabled.setChecked(st["enabled"])
        lay.addWidget(self.enabled)
        form = QFormLayout()
        self.days = _days_box(st["days_ahead"])
        form.addRow(_("Bring in appointments"), self.days)
        lay.addLayout(form)

        cal_row = QHBoxLayout()
        cal_row.addWidget(QLabel(_("Calendars to bring in:")))
        cal_row.addStretch(1)
        self.find_btn = QPushButton(_("Find my calendars"))
        cal_row.addWidget(self.find_btn)
        lay.addLayout(cal_row)
        self.cal_list = QListWidget()
        self.cal_list.setMaximumHeight(140)
        lay.addWidget(self.cal_list)
        tform = QFormLayout()
        self.target = QComboBox()
        tform.addRow(_("New reminders go to"), self.target)
        lay.addLayout(tform)
        self._chosen = list(st["calendars"])
        self._target = (st["target"], st.get("target_name", ""))
        self._show_chosen()

        self.on_desktop = QCheckBox(_("Put new appointments on the desktop\n(otherwise: All notes)"))
        self.on_desktop.setChecked(st["on_desktop"])
        self.alert = QCheckBox(_("Show the Underlay Notes popup for these appointments"))
        self.alert.setChecked(st["alert"])
        self.remote_reminds = QCheckBox(_("Let Outlook remind me too for reminders made in Underlay Notes\n"
                                          "(also on my phone)"))
        self.remote_reminds.setChecked(st["outlook_reminds"])
        for w in (self.on_desktop, self.alert, self.remote_reminds):
            lay.addWidget(w)

        self.status = QLabel(ctl.web_status_text(self.SRC))
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        btns = QHBoxLayout()
        self.sync_btn = QPushButton(_("Sync now"))
        close = QPushButton(_("Close"))
        close.setDefault(True)
        btns.addWidget(self.sync_btn)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)

        self.sign_btn.clicked.connect(self._sign_in_or_out)
        self.find_btn.clicked.connect(self._find_calendars)
        self.sync_btn.clicked.connect(self._sync_now)
        close.clicked.connect(self.accept)
        self._refresh_account()

    # ---------------------------------------------------------- account
    def _refresh_account(self):
        st = self.ctl.web_settings(self.SRC)
        signed = msync.is_signed_in(st)
        if self._sign_worker is not None:
            self.account_lbl.setText(_("Waiting for you in the browser…"))
            self.sign_btn.setText(_("Cancel"))
            self.sign_btn.setEnabled(True)
        elif signed:
            self.account_lbl.setText(st["account"] or _("Signed in"))
            self.sign_btn.setText(_("Sign out"))
            self.sign_btn.setEnabled(True)
        elif not st["client_id"]:
            self.account_lbl.setText(_("Microsoft sign-in isn't set up in this copy of Underlay Notes."))
            self.sign_btn.setText(_("Sign in with Microsoft"))
            self.sign_btn.setEnabled(False)
        else:
            self.account_lbl.setText(_("Not signed in"))
            self.sign_btn.setText(_("Sign in with Microsoft"))
            self.sign_btn.setEnabled(True)
        for w in (self.enabled, self.find_btn, self.sync_btn):
            w.setEnabled(signed)
        self.status.setText(self.ctl.web_status_text(self.SRC))

    def _sign_in_or_out(self):
        if self._sign_worker is not None:
            self._sign_worker.stop.set()
            return
        st = self.ctl.web_settings(self.SRC)
        if msync.is_signed_in(st):
            ans = QMessageBox.question(self, _("Outlook.com / Microsoft 365"),
                                       _("Sign out of Microsoft? Notes stay as they are; syncing stops."))
            if ans != QMessageBox.Yes:
                return
            self.ctl.set_web_settings(self.SRC, refresh_token="", account="", enabled=False)
            self.enabled.setChecked(False)
            self._refresh_account()
            return
        from .app import MicrosoftSignInWorker
        self._sign_worker = MicrosoftSignInWorker(st["client_id"])
        self._sign_worker.finished_sign_in.connect(self._signed_in)
        self._sign_worker.start()
        self._refresh_account()

    def _signed_in(self, got, error: str):
        w, self._sign_worker = self._sign_worker, None
        if w is not None:
            w.wait()
        if error:
            QMessageBox.warning(self, _("Outlook.com / Microsoft 365"), error)
        elif got:
            self.ctl.set_web_settings(self.SRC, refresh_token=got["refresh_token"], account=got["account"])
            self.raise_()
            self.activateWindow()
            if not self.enabled.isChecked():
                self.enabled.setChecked(True)
            self._find_calendars()
        self._refresh_account()

    def cancel_workers(self):
        if self._sign_worker is not None:
            self._sign_worker.stop.set()
            self._sign_worker.wait(3000)
        if self._cal_worker is not None:
            self._cal_worker.wait(3000)

    # ---------------------------------------------------------- calendars
    def _show_chosen(self):
        self.cal_list.clear()
        if not self._chosen:
            it = QListWidgetItem(_("Only your main calendar (click 'Find my calendars' to add others)"))
            it.setFlags(Qt.ItemIsEnabled)
            self.cal_list.addItem(it)
        for c in self._chosen:
            it = QListWidgetItem(c.get("name", "?"))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            it.setData(Qt.UserRole, c)
            self.cal_list.addItem(it)
        self.target.clear()
        tid, tname = self._target
        self.target.addItem(_("Main calendar"), "")
        if tid:
            self.target.addItem(tname or tid, tid)
            self.target.setCurrentIndex(1)

    def _find_calendars(self):
        from .app import WebCalendarsWorker
        if self._cal_worker is not None:
            return
        self.find_btn.setEnabled(False)
        self.find_btn.setText(_("Searching…"))
        st = dict(self.ctl.web_settings(self.SRC))
        st["days_ahead"] = int(self.days.currentData())
        self._cal_worker = WebCalendarsWorker(self.SRC, st)
        self._cal_worker.finished_list.connect(self._calendars_found)
        self._cal_worker.start()

    def _calendars_found(self, cals: list, error: str):
        w, self._cal_worker = self._cal_worker, None
        if w is not None:
            w.wait()
        self.find_btn.setText(_("Find my calendars"))
        self.find_btn.setEnabled(msync.is_signed_in(self.ctl.web_settings(self.SRC)))
        if error:
            QMessageBox.warning(self, _("Outlook.com / Microsoft 365"), error)
            return
        chosen = {c.get("entry_id") for c in self._chosen}
        self.cal_list.clear()
        for c in cals:
            label = _("{name}: {n} appointment(s) coming up").format(name=c["name"], n=c["upcoming"])
            if c["default"]:
                label += "  · " + _("main calendar")
            if not c["writable"]:
                label += "  · " + _("read-only")
            it = QListWidgetItem(label)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            on = c["entry_id"] in chosen if chosen else c["default"]
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)
            it.setData(Qt.UserRole, {"entry_id": c["entry_id"], "store_id": "", "name": c["name"]})
            self.cal_list.addItem(it)
        if not cals:
            self.cal_list.addItem(_("No calendars found."))
        tid = self.target.currentData() or ""
        self.target.clear()
        for c in cals:
            if c["writable"]:
                self.target.addItem(c["name"] + ("  · " + _("main calendar") if c["default"] else ""),
                                    "" if c["default"] else c["entry_id"])
        self.target.setCurrentIndex(max(0, self.target.findData(tid)))

    def _checked_calendars(self) -> list:
        out, total = [], 0
        for i in range(self.cal_list.count()):
            it = self.cal_list.item(i)
            data = it.data(Qt.UserRole)
            if not data:
                continue
            total += 1
            if it.checkState() == Qt.Checked:
                out.append(data)
        return out if total else list(self._chosen)

    # ---------------------------------------------------------- store
    def _store(self):
        tid = self.target.currentData() or ""
        tname = self.target.currentText().split("  · ")[0] if tid else ""
        self._chosen = self._checked_calendars()
        self._target = (tid, tname)
        self.ctl.set_web_settings(
            self.SRC, enabled=self.enabled.isChecked() and msync.is_signed_in(self.ctl.web_settings(self.SRC)),
            days_ahead=int(self.days.currentData()), on_desktop=self.on_desktop.isChecked(),
            alert=self.alert.isChecked(), outlook_reminds=self.remote_reminds.isChecked(),
            calendars=self._chosen, target=tid, target_name=tname)

    def _sync_now(self):
        self._store()
        self.ctl.sync_web(self.SRC, manual=True)
        self.status.setText(_("Syncing…"))

    def accept(self):
        self._store()
        super().accept()

    def reject(self):
        self._store()
        super().reject()


class IcsDialog(QDialog):
    """A calendar link: paste it, choose how far ahead, done. Nothing goes back to that calendar."""
    SRC = "ics"

    def __init__(self, ctl: "Controller"):
        super().__init__(None)
        self.ctl = ctl
        self.setWindowTitle(_("Proton or another calendar link"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(540)
        st = ctl.web_settings(self.SRC)
        lay = QVBoxLayout(self)

        intro = QLabel(_("Appointments from the calendar behind this link come in as notes and follow changes "
                         "made there. This works one way only: reminders you make in Underlay Notes stay here. "
                         "Proton Calendar can only share this way."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://calendar.proton.me/api/calendar/v1/url/…")
        self.url.setEchoMode(QLineEdit.Password if st["url"] else QLineEdit.Normal)   # it's a secret address
        self.url.setText(st["url"])
        paste = QPushButton(_("Paste"))
        how = QPushButton(_("Where do I find it?"))
        row.addWidget(self.url, 1)
        row.addWidget(paste)
        row.addWidget(how)
        form = QFormLayout()
        form.addRow(_("Calendar link"), row)
        self.days = _days_box(st["days_ahead"])
        form.addRow(_("Bring in appointments"), self.days)
        lay.addLayout(form)

        self.enabled = QCheckBox(_("Bring in the appointments from this link"))
        self.enabled.setChecked(st["enabled"])
        self.on_desktop = QCheckBox(_("Put new appointments on the desktop\n(otherwise: All notes)"))
        self.on_desktop.setChecked(st["on_desktop"])
        self.alert = QCheckBox(_("Show the Underlay Notes popup for these appointments"))
        self.alert.setChecked(st["alert"])
        for w in (self.enabled, self.on_desktop, self.alert):
            lay.addWidget(w)

        self.status = QLabel(ctl.web_status_text(self.SRC))
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        btns = QHBoxLayout()
        self.sync_btn = QPushButton(_("Sync now"))
        forget = QPushButton(_("Forget the link"))
        close = QPushButton(_("Close"))
        close.setDefault(True)
        btns.addWidget(self.sync_btn)
        btns.addWidget(forget)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)

        paste.clicked.connect(self._paste)
        how.clicked.connect(self._how)
        forget.clicked.connect(self._forget)
        self.sync_btn.clicked.connect(self._sync_now)
        close.clicked.connect(self.accept)

    def cancel_workers(self):
        pass

    def _paste(self):
        text = (QGuiApplication.clipboard().text() or "").strip()
        self.url.setEchoMode(QLineEdit.Normal)
        self.url.setText(text)
        if text and not self.enabled.isChecked():
            self.enabled.setChecked(True)

    def _how(self):
        box = QMessageBox(QMessageBox.Information, _("Proton or another calendar link"), _(PROTON_STEPS))
        box.setTextFormat(Qt.PlainText)
        box.exec()

    def _forget(self):
        self.url.clear()
        self.enabled.setChecked(False)
        self.ctl.set_web_settings(self.SRC, url="", enabled=False, name="")
        self.status.setText(self.ctl.web_status_text(self.SRC))

    def _store(self) -> bool:
        raw = self.url.text().strip()
        url = ""
        if raw:
            try:
                url = isync.normalize_url(raw)
            except isync.IcsError as e:
                QMessageBox.warning(self, _("Proton or another calendar link"), str(e))
                return False
        self.ctl.set_web_settings(self.SRC, url=url, enabled=self.enabled.isChecked() and bool(url),
                                  days_ahead=int(self.days.currentData()), on_desktop=self.on_desktop.isChecked(),
                                  alert=self.alert.isChecked())
        return True

    def _sync_now(self):
        if not self._store():
            return
        self.ctl.sync_web(self.SRC, manual=True)
        self.status.setText(_("Syncing…"))

    def accept(self):
        if self._store():
            super().accept()

    def reject(self):
        self._store()
        super().reject()
