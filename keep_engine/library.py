"""'All notes' window: every note, including the ones not on the desktop."""
from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from . import reminders
from . import outlook_sync as osync
from .i18n import _
from .note_window import color_icon

if TYPE_CHECKING:
    from .app import Controller


class LibraryWindow(QWidget):
    def __init__(self, ctl: "Controller"):
        super().__init__(None, Qt.Window)
        self.ctl = ctl
        self.setWindowTitle(_("Underlay Notes: all notes"))
        self.resize(520, 600)

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Search notes"))
        self.search.setClearButtonEnabled(True)
        self.filter = QComboBox()
        self.filter.addItems([_("All notes"), _("On the desktop"), _("Not on the desktop"), _("Pinned"), _("Archived"),
                              _("With a reminder"),
                              self._appointments_label()])
        top.addWidget(self.search, 1)
        top.addWidget(self.filter)
        lay.addLayout(top)

        hint = QLabel(_("Tick a note to put it on the desktop, untick to hide it. Double-click to bring it forward."))
        hint.setTextFormat(Qt.PlainText)
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #666;")
        lay.addWidget(hint)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setAlternatingRowColors(True)

        # shown instead of an empty list, explaining why it's empty
        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        el.addStretch(1)
        self.empty_lbl = QLabel()
        self.empty_lbl.setTextFormat(Qt.PlainText)
        self.empty_lbl.setWordWrap(True)
        self.empty_lbl.setAlignment(Qt.AlignCenter)
        self.empty_lbl.setStyleSheet("font-size: 11pt; padding: 0 30px;")
        el.addWidget(self.empty_lbl)
        eb = QHBoxLayout()
        eb.addStretch(1)
        self.empty_sync = QPushButton(_("Sync now"))
        self.empty_settings = QPushButton(_("Google Calendar settings…") if self.ctl.cal_source == "google"
                                          else _("Outlook settings…") if self.ctl.cal_source == "outlook"
                                          else _("Calendar settings…"))
        eb.addWidget(self.empty_sync)
        eb.addWidget(self.empty_settings)
        eb.addStretch(1)
        el.addLayout(eb)
        el.addStretch(2)
        self.empty_sync.clicked.connect(self._sync_now)
        self.empty_settings.clicked.connect(self.ctl.show_calendar_dialog)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.list)
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)

        btns = QHBoxLayout()
        self.new_btn = QPushButton(_("New note"))
        self.show_btn = QPushButton(_("Put on desktop"))
        self.hide_btn = QPushButton(_("Hide"))
        self.rem_btn = QPushButton("⏰ " + _("Reminder…"))
        self.del_btn = QPushButton(_("Delete…"))
        self.import_btn = QPushButton(_("Import from Google Keep…"))
        for b in (self.new_btn, self.show_btn, self.hide_btn, self.rem_btn, self.del_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.import_btn)
        lay.addLayout(btns)

        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet("color: #666;")
        lay.addWidget(self.count_lbl)

        self.search.textChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.list.itemChanged.connect(self._item_toggled)
        self.list.itemDoubleClicked.connect(self._open)
        self.new_btn.clicked.connect(lambda: self.ctl.new_note())
        self.show_btn.clicked.connect(lambda: self._bulk(True))
        self.hide_btn.clicked.connect(lambda: self._bulk(False))
        self.del_btn.clicked.connect(self._delete)
        self.rem_btn.clicked.connect(self._reminder)
        self.import_btn.clicked.connect(self.ctl.start_import)
        self._refreshing = False

    def refresh(self):
        self._refreshing = True
        q = self.search.text().strip().lower()
        mode = self.filter.currentIndex()
        def order(n):
            # pinned first, then upcoming reminders soonest first, then the rest by last change
            active = n.reminder is not None and not n.reminder.done
            return (not n.pinned, not active, reminders.alert_ts(n.reminder) if active else -n.edited)

        notes = sorted(self.ctl.store.notes.values(), key=order)
        self.list.clear()
        shown = 0
        for n in notes:
            if mode == 1 and not n.on_desktop:
                continue
            if mode == 2 and n.on_desktop:
                continue
            if mode == 3 and not n.pinned:
                continue
            if mode == 4 and not n.archived:
                continue
            if mode == 5 and not (n.reminder and not n.reminder.done):
                continue
            if mode == 6 and not (n.reminder and n.reminder.from_outlook
                                  and not osync.linked_elsewhere(n.reminder, self.ctl.cal_source)):
                continue
            hay = " ".join([n.title, n.text, *(i.text for i in n.checklist), *n.labels]).lower()
            if q and q not in hay:
                continue
            flags = []
            if n.reminder:
                # the appointment's time is what matters here, not when the note was made
                flags.append(("✓ " if n.reminder.done else "⏰ ") + reminders.describe(n.reminder))
            else:
                from .i18n import locale
                from PySide6.QtCore import QDateTime
                day = locale().toString(QDateTime.fromSecsSinceEpoch(int(n.edited)).date(), "d MMM yyyy")
                flags.append(_("Changed {date}").format(date=day))
            if n.pinned:
                flags.append(_("pinned"))
            if n.archived:
                flags.append(_("archived"))
            if n.labels:
                flags.append(" ".join("#" + l for l in n.labels))
            label = f"{n.display_title()}\n" + "   ·   ".join(flags)
            it = QListWidgetItem(color_icon(n.color, 16), label)
            it.setData(Qt.UserRole, n.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n.on_desktop else Qt.Unchecked)
            self.list.addItem(it)
            shown += 1
        total = len(self.ctl.store.notes)
        on = sum(1 for n in self.ctl.store.notes.values() if n.on_desktop)
        self._show_empty(shown == 0, mode, bool(q))
        txt = _("{total} notes, {on} on the desktop").format(total=total, on=on)
        if shown != total:
            txt += ", " + _("{n} shown").format(n=shown)
        self.count_lbl.setText(txt)
        self._refreshing = False

    def _show_empty(self, empty: bool, mode: int, searching: bool):
        if not empty:
            self.stack.setCurrentWidget(self.list)
            return
        outlook = mode == 6
        self.empty_sync.setVisible(outlook and self.ctl.calendar_settings()["enabled"])
        self.empty_settings.setVisible(outlook)
        if searching:
            text = _("No notes match your search.")
        elif outlook and self.ctl.cal_source in ("microsoft", "ics"):
            st = self.ctl.calendar_settings()
            text = _("Here you'll find the appointments from your {calendar} calendar, each as a note with a "
                     "reminder.").format(calendar=self.ctl.calendar_label())
            if not st["enabled"]:
                text += "\n\n" + _("{calendar} sync is off. Turn it on with 'Calendar settings…' below.").format(
                    calendar=self.ctl.calendar_label())
            else:
                text += "\n\n" + self.ctl.calendar_status_text()
                if st["last_sync"] and not st["last_error"]:
                    text += "\n\n" + _("No appointments found in the next {n} days in the chosen calendars.").format(
                        n=st["days_ahead"])
        elif outlook and self.ctl.cal_source == "google":
            st = self.ctl.calendar_settings()
            text = _("Here you'll find the appointments from your Google Calendar, each as a note with a reminder.")
            if not st["enabled"]:
                text += "\n\n" + _("Google Calendar sync is off. Turn it on with 'Google Calendar settings…' below.")
            else:
                text += "\n\n" + self.ctl.calendar_status_text()
                if st["last_sync"] and not st["last_error"]:
                    text += "\n\n" + _("No appointments found in the next {n} days in the chosen calendars.").format(
                        n=st["days_ahead"])
        elif outlook:
            st = self.ctl.outlook_settings()
            text = _("Here you'll find the appointments from your Outlook calendar (Agenda), "
                     "each as a note with a reminder. Outlook's own 'Notes' are not used.")
            if not st["enabled"]:
                text += "\n\n" + _("Outlook sync is off. Turn it on with 'Outlook settings…' below.")
            else:
                text += "\n\n" + self.ctl.outlook_status_text()
                if st["last_sync"] and not st["last_error"]:
                    found = self.ctl.store.settings.get("outlook", {}).get("calendars_found", [])
                    others = [c for c in found if c.get("upcoming")]
                    if others:
                        text += "\n\n" + _("The chosen calendar has no appointments in the coming {n} days, but "
                                             "these calendars do:").format(n=st["days_ahead"]) + "\n" + \
                            "\n".join(f"• {c['name']} ({c['store']}): {c['upcoming']}" for c in others) + \
                            "\n\n" + _("Choose them in Outlook settings.")
                    else:
                        text += "\n\n" + _("No appointments found in the next {n} days. Add one to your Outlook "
                                             "calendar and press 'Sync now'.").format(n=st["days_ahead"])
        else:
            text = _("No notes here.")
        self.empty_lbl.setText(text)
        self.stack.setCurrentWidget(self.empty)

    def _sync_now(self):
        self.ctl.sync_calendar(manual=True)
        src = self.ctl.cal_source
        self.empty_lbl.setText(_("Syncing with Google Calendar…") if src == "google"
                               else _("Syncing with Outlook…") if src == "outlook"
                               else _("Syncing with {calendar}…").format(calendar=self.ctl.calendar_label()))

    def _appointments_label(self) -> str:
        src = self.ctl.cal_source
        if src == "google":
            return _("Google Calendar appointments")
        if src == "outlook":
            return _("Outlook calendar appointments")
        return _("{calendar} appointments").format(calendar=self.ctl.calendar_label())

    def _item_toggled(self, it: QListWidgetItem):
        if self._refreshing:
            return
        nid = it.data(Qt.UserRole)
        if it.checkState() == Qt.Checked:
            self.ctl.show_note(nid)
        else:
            self.ctl.hide_note(nid)

    def _open(self, it: QListWidgetItem):
        self.ctl.show_note(it.data(Qt.UserRole), focus=True)

    def _selected(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in self.list.selectedItems()]

    def _bulk(self, show: bool):
        for nid in self._selected():
            (self.ctl.show_note if show else self.ctl.hide_note)(nid)

    def _reminder(self):
        ids = self._selected()
        if ids:
            self.ctl.open_reminder(ids[0])

    def _delete(self):
        ids = self._selected()
        if ids:
            self.ctl.delete_notes(ids, ask=True)
