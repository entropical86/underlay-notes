"""Search inside one note (Ctrl+F).

A small bar opens at the top of the note. Every match lights up while you type, the
current one in a stronger colour, and the note scrolls to it. Enter / F3 goes to the
next match, Shift+Enter / Shift+F3 to the previous one, Esc closes the bar.

Works on plain-text notes (matches are highlighted in the text) and on checklists
(matching items are highlighted). Case doesn't matter.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QTextEdit, QToolButton

from .i18n import _

if TYPE_CHECKING:
    from .note_window import NoteWindow

MAX_HITS = 10000                       # a safety cap; nobody scrolls through more than this
HIT_BG = QColor(255, 213, 79)          # every match: soft yellow
CURRENT_BG = QColor(255, 140, 0)       # the match you're on: orange
HIT_FG = QColor(0, 0, 0)               # always readable on those, on light and dark notes


@dataclass
class Hit:
    start: int                         # plain text: position in the document; checklist: position in the item
    length: int
    row: object = None                 # checklist only: the _ChecklistRow


def find_all(haystack: str, needle: str, limit: int = MAX_HITS) -> list[tuple[int, int]]:
    """Case-insensitive, non-overlapping matches as (start, length). Positions are in `haystack`."""
    if not needle:
        return []
    doc = QTextDocument()
    doc.setPlainText(haystack)
    return _doc_find_all(doc, needle, limit)


def _doc_find_all(doc: QTextDocument, needle: str, limit: int = MAX_HITS) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    if not needle:
        return out
    c = QTextCursor(doc)
    while len(out) < limit:
        c = doc.find(needle, c)          # no flags: case-insensitive, forward
        if c.isNull():
            break
        a, b = c.selectionStart(), c.selectionEnd()
        if b <= a:                       # never loop on an empty match
            break
        out.append((a, b - a))
    return out


def _tool(text: str, tip: str) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setFixedSize(22, 20)
    return b


class FindBar(QFrame):
    """The search bar of one note."""

    def __init__(self, win: "NoteWindow"):
        super().__init__(win)
        self.win = win
        self.setObjectName("findBar")
        self.hits: list[Hit] = []
        self.index = -1

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 3, 4, 3)
        lay.setSpacing(2)
        self.field = QLineEdit()
        self.field.setObjectName("findField")
        self.field.setPlaceholderText(_("Search in note"))
        self.field.setClearButtonEnabled(False)
        self.count = QLabel()
        self.count.setObjectName("findCount")
        self.count.setTextFormat(Qt.PlainText)
        self.prev_btn = _tool("▲", _("Previous match (Shift+Enter)"))
        self.next_btn = _tool("▼", _("Next match (Enter)"))
        self.close_btn = _tool("×", _("Close search (Esc)"))
        lay.addWidget(self.field, 1)
        lay.addWidget(self.count)
        lay.addWidget(self.prev_btn)
        lay.addWidget(self.next_btn)
        lay.addWidget(self.close_btn)
        self.setVisible(False)

        # typing in a very long note: wait a moment so every key press doesn't search everything
        self._timer = QTimer(self, singleShot=True, interval=120)
        self._timer.timeout.connect(lambda: self.search(keep_place=True))
        self.field.textEdited.connect(lambda _t: self._timer.start())
        self.field.installEventFilter(self)
        self.prev_btn.clicked.connect(self.prev)
        self.next_btn.clicked.connect(self.next)
        self.close_btn.clicked.connect(lambda: self.close_bar())

        # the text changed while the bar is open: search again, stay near the same spot
        self._retimer = QTimer(self, singleShot=True, interval=250)
        self._retimer.timeout.connect(lambda: self.search(keep_place=True, move=False))
        win.text_edit.textChanged.connect(self._content_changed)

        for keys, fn in (("Ctrl+F", self.open_bar), ("F3", self.next), ("Shift+F3", self.prev)):
            sc = QShortcut(QKeySequence(keys), win)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
        # Esc anywhere in the note closes the bar, but only while it's open
        self._esc = QShortcut(QKeySequence(Qt.Key_Escape), win)
        self._esc.setContext(Qt.WindowShortcut)
        self._esc.setEnabled(False)
        self._esc.activated.connect(lambda: self.close_bar())
        self._update_count()

    # ------------------------------------------------------------ open / close
    def open_bar(self):
        w = self.win
        sel = ""
        if not w.note.is_checklist:
            sel = w.text_edit.textCursor().selectedText()
        else:
            fw = w.focusWidget()
            if isinstance(fw, QLineEdit) and fw is not self.field:
                sel = fw.selectedText()
        if sel and " " not in sel and len(sel) <= 200:     # a word or phrase you selected
            self.field.setText(sel)
        self.setVisible(True)
        self._esc.setEnabled(True)
        w.activateWindow()
        self.field.setFocus(Qt.ShortcutFocusReason)
        self.field.selectAll()
        self.search(keep_place=True)

    def close_bar(self, focus_text: bool = True):
        if not self.isVisible():
            return
        current = self.hits[self.index] if 0 <= self.index < len(self.hits) else None
        self._timer.stop()
        self._retimer.stop()
        self.setVisible(False)
        self._esc.setEnabled(False)
        self._clear_marks()
        self.hits, self.index = [], -1
        if not focus_text:
            return
        w = self.win
        if w.note.is_checklist:
            if current is not None and current.row is not None:
                try:
                    current.row.edit.setFocus()
                    current.row.edit.setSelection(current.start, current.length)
                except RuntimeError:         # that item was just removed
                    pass
        else:
            w.text_edit.setFocus()
            if current is not None:          # leave the cursor on what you found
                c = w.text_edit.textCursor()
                c.setPosition(current.start)
                c.setPosition(current.start + current.length, QTextCursor.KeepAnchor)
                w.text_edit.setTextCursor(c)
                w.text_edit.ensureCursorVisible()

    def is_open(self) -> bool:
        return self.isVisible()

    # ------------------------------------------------------------ searching
    def search(self, keep_place: bool = False, move: bool = True):
        if not self.isVisible():
            return
        needle = self.field.text()
        w = self.win
        old = self.hits[self.index] if 0 <= self.index < len(self.hits) else None
        self.hits = []
        if needle:
            if w.note.is_checklist:
                for row in w._rows():
                    for a, n in find_all(row.edit.text(), needle, MAX_HITS - len(self.hits)):
                        self.hits.append(Hit(a, n, row))
            else:
                for a, n in _doc_find_all(w.text_edit.document(), needle):
                    self.hits.append(Hit(a, n))
        self.index = self._pick_start(old, keep_place) if self.hits else -1
        self._paint()
        if move:
            self._reveal()
        self._update_count()

    def _pick_start(self, old: Hit | None, keep_place: bool) -> int:
        """Which match to show first: the one at or after where you were (in the text: the cursor)."""
        w = self.win
        if w.note.is_checklist:
            rows = w._rows()
            if old is not None and old.row in rows:
                key = (rows.index(old.row), old.start)
            else:
                fw = w.focusWidget()
                r = next((i for i, row in enumerate(rows) if row.edit is fw), 0)
                key = (r, 0)
            for i, h in enumerate(self.hits):
                if (rows.index(h.row), h.start) >= key:
                    return i
            return 0
        pos = old.start if (old is not None and keep_place) else w.text_edit.textCursor().selectionStart()
        for i, h in enumerate(self.hits):
            if h.start >= pos:
                return i
        return 0                               # past the last match: start again at the top

    def next(self):
        if not self.isVisible():
            self.open_bar()
            return
        if self._timer.isActive():             # Enter right after typing: search first
            self._timer.stop()
            self.search(keep_place=True)
            return
        if not self.hits:
            return
        self.index = (self.index + 1) % len(self.hits)
        self._paint()
        self._reveal()
        self._update_count()

    def prev(self):
        if not self.isVisible():
            self.open_bar()
            return
        if self._timer.isActive():
            self._timer.stop()
            self.search(keep_place=True)
        if not self.hits:
            return
        self.index = (self.index - 1) % len(self.hits)
        self._paint()
        self._reveal()
        self._update_count()

    def _content_changed(self):
        if self.isVisible() and not self.win.note.is_checklist:
            self._retimer.start()

    # ------------------------------------------------------------ showing the matches
    def _paint(self):
        w = self.win
        if w.note.is_checklist:
            current_row = self.hits[self.index].row if 0 <= self.index < len(self.hits) else None
            hit_rows = {id(h.row) for h in self.hits}
            for row in w._rows():
                state = "current" if row is current_row else ("hit" if id(row) in hit_rows else "")
                if row.edit.property("hit") != state:
                    row.edit.setProperty("hit", state)
                    row.edit.style().unpolish(row.edit)
                    row.edit.style().polish(row.edit)
            return
        doc = w.text_edit.document()
        sels = []
        for i, h in enumerate(self.hits):
            s = QTextEdit.ExtraSelection()
            fmt = QTextCharFormat()
            fmt.setBackground(CURRENT_BG if i == self.index else HIT_BG)
            fmt.setForeground(HIT_FG)
            s.format = fmt
            c = QTextCursor(doc)
            c.setPosition(h.start)
            c.setPosition(h.start + h.length, QTextCursor.KeepAnchor)
            s.cursor = c
            sels.append(s)
        w.text_edit.setExtraSelections(sels)

    def _reveal(self):
        if not (0 <= self.index < len(self.hits)):
            return
        h = self.hits[self.index]
        w = self.win
        if w.note.is_checklist:
            if h.row is not None:
                w.list_area.ensureWidgetVisible(h.row, 0, 24)
            return
        te = w.text_edit
        c = te.textCursor()
        c.setPosition(h.start)                 # move the cursor there (no selection: the highlight shows it)
        te.setTextCursor(c)
        te.centerCursor()                      # show some text around it

    def _clear_marks(self):
        w = self.win
        w.text_edit.setExtraSelections([])
        for row in w._rows():
            if row.edit.property("hit"):
                row.edit.setProperty("hit", "")
                row.edit.style().unpolish(row.edit)
                row.edit.style().polish(row.edit)

    def _update_count(self):
        needle = self.field.text()
        if not needle:
            text, miss = "", False
        elif not self.hits:
            text, miss = _("No results"), True
        else:
            more = "+" if len(self.hits) >= MAX_HITS else ""
            text, miss = f"{self.index + 1}/{len(self.hits)}{more}", False
        self.count.setText(text)
        self.count.setVisible(bool(text))
        if self.field.property("miss") != miss:
            self.field.setProperty("miss", miss)
            self.field.style().unpolish(self.field)
            self.field.style().polish(self.field)
        has = bool(self.hits)
        self.prev_btn.setEnabled(has)
        self.next_btn.setEnabled(has)

    def note_reloaded(self):
        """The note's content was rebuilt (switched to checklist, reloaded): search again."""
        if self.isVisible():
            self.hits, self.index = [], -1
            self.search(keep_place=False, move=False)

    # ------------------------------------------------------------ keys in the search field
    def eventFilter(self, obj, ev):
        if obj is self.field and ev.type() == QEvent.Type.KeyPress:
            k, mods = ev.key(), ev.modifiers()
            if k == Qt.Key_Escape:
                self.close_bar()
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.prev() if mods & Qt.ShiftModifier else self.next()
                return True
            if k == Qt.Key_Down:
                self.next()
                return True
            if k == Qt.Key_Up:
                self.prev()
                return True
        return False
