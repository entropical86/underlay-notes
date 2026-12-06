"""Google Calendar settings window (KeepEngine-Google build)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

from . import google_sync as gsync
from .i18n import _

if TYPE_CHECKING:
    from .app import Controller

SETUP_STEPS = (
    "1. Go to console.cloud.google.com and sign in with your Google account.\n"
    "2. Make a new project (any name, for example 'Underlay Notes').\n"
    "3. APIs & Services > Library: search 'Google Calendar API' and click Enable.\n"
    "4. Google Auth Platform (OAuth consent screen): Get started. App name 'Underlay Notes', your address "
    "as support and contact address, audience 'External'.\n"
    "5. Audience: click 'Publish app' so it's 'In production'. Otherwise Google signs you out every 7 days. "
    "You don't need Google's verification for your own use.\n"
    "6. Clients: Create client, type 'Desktop app', name 'Underlay Notes'. Download the JSON file.\n"
    "7. Here: 'Choose client file…', pick that JSON file, then 'Sign in with Google'.\n\n"
    "On Google's page you'll see 'Google hasn't verified this app'. That's expected for your own app: "
    "click Advanced > Go to Underlay Notes, and allow both calendar permissions."
)


class GoogleDialog(QDialog):
    def __init__(self, ctl: "Controller"):
        super().__init__(None)
        self.ctl = ctl
        self.setWindowTitle(_("Google Calendar sync"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(520)
        self._sign_worker = None
        self._cal_worker = None
        st = ctl.google_settings()
        lay = QVBoxLayout(self)

        intro = QLabel(_("Underlay Notes syncs your reminders with Google Calendar: appointments come in as notes, "
                         "and reminders you make here go into your calendar. It connects only to Google, "
                         "and only while this sync is on."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # account
        g = QGroupBox(_("Google account"))
        f = QFormLayout(g)
        self.client_lbl = QLabel()
        self.client_btn = QPushButton(_("Choose client file…"))
        how = QPushButton(_("How do I get one?"))
        row = QHBoxLayout()
        row.addWidget(self.client_lbl, 1)
        row.addWidget(self.client_btn)
        row.addWidget(how)
        f.addRow(_("Client"), row)
        if st.get("built_in_client"):        # this copy of the app has its own: nothing to choose
            for i in range(row.count()):
                row.itemAt(i).widget().hide()
            f.labelForField(row).hide()
        self.account_lbl = QLabel()
        self.account_lbl.setTextFormat(Qt.PlainText)
        self.sign_btn = QPushButton()
        row = QHBoxLayout()
        row.addWidget(self.account_lbl, 1)
        row.addWidget(self.sign_btn)
        f.addRow(_("Account"), row)
        lay.addWidget(g)

        # sync
        self.enabled = QCheckBox(_("Sync reminders with my Google Calendar"))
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

        self.on_desktop = QCheckBox(_("Put new Google appointments on the desktop\n(otherwise: All notes)"))
        self.on_desktop.setChecked(st["on_desktop"])
        self.alert = QCheckBox(_("Show the Underlay Notes popup for Google appointments"))
        self.alert.setChecked(st["alert"])
        self.google_reminds = QCheckBox(_("Let Google Calendar remind me too for reminders made in Underlay Notes\n"
                                          "(also on my phone)"))
        self.google_reminds.setChecked(st["outlook_reminds"])
        for w in (self.on_desktop, self.alert, self.google_reminds):
            lay.addWidget(w)

        self.status = QLabel(ctl.google_status_text())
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

        self.client_btn.clicked.connect(self._choose_client)
        how.clicked.connect(self._how)
        self.sign_btn.clicked.connect(self._sign_in_or_out)
        self.find_btn.clicked.connect(self._find_calendars)
        self.sync_btn.clicked.connect(self._sync_now)
        close.clicked.connect(self.accept)
        self._refresh_account()

    # ---------------------------------------------------------- account
    def _refresh_account(self):
        st = self.ctl.google_settings()
        has_client = bool(st["client_id"])
        self.client_lbl.setText(_("Chosen") if has_client else _("Not chosen yet"))
        signed = gsync.is_signed_in(st)
        if self._sign_worker is not None:
            self.account_lbl.setText(_("Waiting for you in the browser…"))
            self.sign_btn.setText(_("Cancel"))
            self.sign_btn.setEnabled(True)
        elif signed:
            self.account_lbl.setText(st["account"] or _("Signed in"))
            self.sign_btn.setText(_("Sign out"))
            self.sign_btn.setEnabled(True)
        else:
            self.account_lbl.setText(_("Not signed in"))
            self.sign_btn.setText(_("Sign in with Google"))
            self.sign_btn.setEnabled(has_client)
        for w in (self.enabled, self.find_btn, self.sync_btn):
            w.setEnabled(signed)
        self.status.setText(self.ctl.google_status_text())

    def _how(self):
        box = QMessageBox(QMessageBox.Information, _("Google Calendar sync"),
                          _("Google only lets apps into your calendar with their own key. Making one is free "
                            "and takes about 10 minutes, once:"))
        box.setInformativeText(_(SETUP_STEPS))
        box.exec()

    def _choose_client(self):
        path, _f = QFileDialog.getOpenFileName(self, _("Choose client file…"), "", _("Client file (*.json)"))
        if not path:
            return
        try:
            with open(path, "rb") as fh:
                raw = fh.read(100_000)
            cid, sec = gsync.read_client_file(raw)
        except OSError:
            QMessageBox.warning(self, _("Google Calendar sync"), _("That file couldn't be read."))
            return
        except gsync.GoogleError as e:
            QMessageBox.warning(self, _("Google Calendar sync"), str(e))
            return
        st = self.ctl.google_settings()
        if cid != st["client_id"]:
            # a different client can't use the old sign-in
            self.ctl.set_google_settings(client_id=cid, client_secret=sec, refresh_token="", account="",
                                         enabled=False)
        else:
            self.ctl.set_google_settings(client_secret=sec)
        self._refresh_account()

    def _sign_in_or_out(self):
        if self._sign_worker is not None:
            self._sign_worker.stop.set()
            return
        st = self.ctl.google_settings()
        if gsync.is_signed_in(st):
            ans = QMessageBox.question(self, _("Google Calendar sync"),
                                       _("Sign out of Google? Notes stay as they are; syncing stops."))
            if ans != QMessageBox.Yes:
                return
            token = st["refresh_token"]
            self.ctl.set_google_settings(refresh_token="", account="", enabled=False)
            self.enabled.setChecked(False)
            gsync.revoke(token)
            self._refresh_account()
            return
        from .app import GoogleSignInWorker
        self._sign_worker = GoogleSignInWorker(st["client_id"], st["client_secret"])
        self._sign_worker.finished_sign_in.connect(self._signed_in)
        self._sign_worker.start()
        self._refresh_account()

    def _signed_in(self, got, error: str):
        w, self._sign_worker = self._sign_worker, None
        if w is not None:
            w.wait()
        if error:
            QMessageBox.warning(self, _("Google Calendar sync"), error)
        elif got:
            self.ctl.set_google_settings(refresh_token=got["refresh_token"], account=got["account"])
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
        from .app import GoogleCalendarsWorker
        if self._cal_worker is not None:
            return
        self.find_btn.setEnabled(False)
        self.find_btn.setText(_("Searching…"))
        st = dict(self.ctl.google_settings())
        st["days_ahead"] = int(self.days.currentData())
        self._cal_worker = GoogleCalendarsWorker(st)
        self._cal_worker.finished_list.connect(self._calendars_found)
        self._cal_worker.start()

    def _calendars_found(self, cals: list, error: str):
        w, self._cal_worker = self._cal_worker, None
        if w is not None:
            w.wait()
        self.find_btn.setText(_("Find my calendars"))
        self.find_btn.setEnabled(gsync.is_signed_in(self.ctl.google_settings()))
        if error:
            QMessageBox.warning(self, _("Google Calendar sync"), error)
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
        self.ctl.set_google_settings(
            enabled=self.enabled.isChecked() and gsync.is_signed_in(self.ctl.google_settings()),
            days_ahead=int(self.days.currentData()), on_desktop=self.on_desktop.isChecked(),
            alert=self.alert.isChecked(), outlook_reminds=self.google_reminds.isChecked(),
            calendars=self._chosen, target=tid, target_name=tname)

    def _sync_now(self):
        self._store()
        self.ctl.sync_google(manual=True)
        self.status.setText(_("Syncing…"))

    def accept(self):
        self._store()
        super().accept()

    def reject(self):
        self._store()
        super().reject()
