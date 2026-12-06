"""First start on a new PC: a short setup (language, calendar, start with Windows) and a page with
the few things worth knowing. The tips page can be opened again from the tray (Getting started)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QRadioButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from . import APP_NAME, autostart, i18n
from .i18n import _

if TYPE_CHECKING:
    from .app import Controller

LANGUAGES = (("auto", None), ("en", "English"), ("nl", "Nederlands"), ("fr", "Français"), ("de", "Deutsch"))
CALENDARS = ("none", "outlook", "microsoft", "google", "ics")


@dataclass
class SetupChoice:
    language: str = "auto"
    calendar: str = "none"
    autostart: bool = True
    bible: bool = False
    examples: bool = True


def tips() -> list[str]:
    return [
        _("Your notes live on the desktop, under your windows, like notes on a real desk. Press Windows key + D "
          "to see them all at once."),
        _("Type straight into a note. Drag the top bar to move it, and the bottom-right corner to make it bigger."),
        _("Hover over a note for its buttons: colour, reminder, a new note, and ⋯ for everything else."),
        _("Right-click the yellow icon next to the clock for all your notes, the look of the notes, calendar sync "
          "and backups."),
        _("Long notes remember where you were. Ctrl+F searches inside a note."),
    ]


def _title(text: str) -> QLabel:
    lbl = QLabel(text)
    f = QFont(lbl.font())
    f.setPointSizeF(f.pointSizeF() * 1.45)
    f.setBold(True)
    lbl.setFont(f)
    lbl.setWordWrap(True)
    return lbl


def _text(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.PlainText)
    return lbl


def tips_widget() -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    for t in tips():
        lay.addWidget(_text("•  " + t))
    lay.addStretch(1)
    return w


class SetupDialog(QDialog):
    """Four small pages. Closing it early keeps whatever was chosen so far (plus the defaults)."""

    def __init__(self, ctl: Optional["Controller"] = None):
        super().__init__(None)
        self.ctl = ctl
        self.choice = SetupChoice(language=i18n.default_setting())
        self.setWindowTitle(APP_NAME)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumSize(560, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 16)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        nav = QHBoxLayout()
        self.step = QLabel()
        self.back_btn = QPushButton()
        self.next_btn = QPushButton()
        self.next_btn.setDefault(True)
        nav.addWidget(self.step)
        nav.addStretch(1)
        nav.addWidget(self.back_btn)
        nav.addWidget(self.next_btn)
        lay.addLayout(nav)
        self.back_btn.clicked.connect(self.back)
        self.next_btn.clicked.connect(self.forward)
        self._build_language_page()
        self._built_rest = False
        self._update_nav()

    # ---------------------------------------------------------- pages
    def _build_language_page(self):
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.addWidget(_title(_("Welcome to {app}").format(app=APP_NAME)))
        lay.addWidget(_text(_("Sticky notes for your desktop. They sit behind your windows, right on the "
                              "wallpaper, so they never get in the way of your work.")))
        lay.addSpacing(12)
        row = QHBoxLayout()
        row.addWidget(QLabel(_("Language")))
        self.lang_box = QComboBox()
        for code, name in LANGUAGES:
            self.lang_box.addItem(name or _("Automatic (follow Windows)"), code)
        self.lang_box.setCurrentIndex(max(0, self.lang_box.findData(self.choice.language)))
        row.addWidget(self.lang_box, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        self.stack.addWidget(p)

    def _build_rest(self):
        """Built after the language is chosen, so they come in that language."""
        # calendar
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.addWidget(_title(_("Connect a calendar?")))
        lay.addWidget(_text(_("Appointments then show up as notes, and reminders you set on a note go into your "
                              "calendar. You can change this later: right-click the tray icon > Calendar sync.")))
        lay.addSpacing(6)
        self.cal_group = QButtonGroup(p)
        labels = {
            "none": _("No calendar, just notes"),
            "outlook": _("Outlook (the Office program on this PC)"),
            "microsoft": _("Outlook.com / Microsoft 365 (also the new Outlook)"),
            "google": _("Google Calendar"),
            "ics": _("Proton or another calendar link (view only)"),
        }
        for i, key in enumerate(CALENDARS):
            rb = QRadioButton(labels[key])
            rb.setChecked(key == self.choice.calendar)
            self.cal_group.addButton(rb, i)
            lay.addWidget(rb)
        lay.addSpacing(4)
        lay.addWidget(_text(_("You sign in or paste the link right after this setup. Notes stay on this PC; "
                              "only appointments and reminders are synced.")))
        lay.addStretch(1)
        self.stack.addWidget(p)
        # options
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.addWidget(_title(_("A few choices")))
        self.autostart_box = QCheckBox(_("Start {app} with Windows").format(app=APP_NAME))
        self.autostart_box.setChecked(self.choice.autostart)
        self.autostart_box.setVisible(autostart.AVAILABLE)
        self.examples_box = QCheckBox(_("Put a few example notes on the desktop to get started"))
        self.examples_box.setChecked(self.choice.examples)
        self.bible_box = QCheckBox(_("A short Bible story in a note, three times a day (in Dutch)"))
        self.bible_box.setChecked(self.choice.bible)
        for w in (self.autostart_box, self.examples_box, self.bible_box):
            lay.addWidget(w)
        lay.addStretch(1)
        self.stack.addWidget(p)
        # tips
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.addWidget(_title(_("Good to know")))
        lay.addWidget(tips_widget(), 1)
        self.stack.addWidget(p)
        self._built_rest = True

    # ---------------------------------------------------------- navigation
    def _update_nav(self):
        i, n = self.stack.currentIndex(), 4
        self.step.setText(_("Step {i} of {n}").format(i=i + 1, n=n))
        self.back_btn.setText(_("Back"))
        self.back_btn.setVisible(i > 0)
        self.next_btn.setText(_("Start") if i == n - 1 else _("Next"))

    def _collect(self):
        self.choice.language = self.lang_box.currentData() or "auto"
        if self._built_rest:
            self.choice.calendar = CALENDARS[max(0, self.cal_group.checkedId())]
            self.choice.autostart = self.autostart_box.isChecked() and autostart.AVAILABLE
            self.choice.examples = self.examples_box.isChecked()
            self.choice.bible = self.bible_box.isChecked()

    def forward(self):
        i = self.stack.currentIndex()
        self._collect()
        if i == 0 and (i18n.current() != i18n.resolve(self.choice.language) or not self._built_rest):
            i18n.set_language(self.choice.language)
            self._rebuild_in_language()
        if i >= 3:
            self.accept()
            return
        self.stack.setCurrentIndex(i + 1)
        self._update_nav()

    def back(self):
        self._collect()
        self.stack.setCurrentIndex(max(0, self.stack.currentIndex() - 1))
        self._update_nav()

    def _rebuild_in_language(self):
        """Every page again, now in the chosen language (the first page too, for Back)."""
        idx = self.lang_box.currentIndex()
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self._build_language_page()
        self.lang_box.setCurrentIndex(idx)
        self._build_rest()
        self.stack.setCurrentIndex(0)

    def done(self, r: int):
        self._collect()
        super().done(r)


class TipsDialog(QDialog):
    def __init__(self):
        super().__init__(None)
        self.setWindowTitle(_("Getting started"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.addWidget(_title(_("Good to know")))
        lay.addWidget(tips_widget(), 1)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton(_("Close"))
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        lay.addLayout(row)
