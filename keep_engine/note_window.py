"""A single sticky note window on the desktop."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QIcon, QPainter, QPen, QPixmap, QSyntaxHighlighter, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
    QPlainTextEdit, QScrollArea, QSizeGrip, QStackedWidget, QToolButton, QVBoxLayout, QWidget, QWidgetAction,
)

from . import bible, reminders, snapping, theme, winlayer
from .note_search import FindBar
from .i18n import _
from .model import COLOR_LABELS, COLORS, ChecklistItem, Note

if TYPE_CHECKING:
    from .app import Controller

SHADOW = 8          # px of soft shadow around the card (when the shadow is on)
MIN_W, MIN_H = 170, 120
EXTRA_BUTTONS_MIN_W = 230      # narrower notes show only + and ⋯ in the top bar


def line_icon(kind: str, color: QColor) -> QIcon:
    """Thin drawn icons for Lamplight: clock, plus, more, tick."""
    pm = QPixmap(48, 48)
    pm.setDevicePixelRatio(3)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(color, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if kind == "clock":
        p.drawEllipse(QRectF(2.2, 2.2, 11.6, 11.6))
        p.drawPolyline([QPointF(8, 4.8), QPointF(8, 8.2), QPointF(10.2, 9.5)])
    elif kind == "plus":
        p.drawLine(QPointF(8, 3), QPointF(8, 13))
        p.drawLine(QPointF(3, 8), QPointF(13, 8))
    elif kind == "tick":
        p.drawPolyline([QPointF(3, 8.4), QPointF(6.4, 11.8), QPointF(13, 4.6)])
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for x in (3, 8, 13):
            p.drawEllipse(QPointF(x, 8), 1.3, 1.3)
    p.end()
    return QIcon(pm)


def color_icon(name: str, size: int = 14, lamp: bool = False) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(theme.LAMP[name] if lamp else COLORS[name][0]))
    p.setPen(QColor(0, 0, 0, 70))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


def _tool_button(text: str, tip: str) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setFixedSize(24, 22)
    return b


def _jump_button(parent: QWidget, text: str, tip: str) -> QToolButton:
    b = QToolButton(parent)
    b.setText(text)
    b.setToolTip(tip)
    b.setObjectName("jump")
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setFixedSize(22, 22)
    b.hide()
    return b


class _DragArea(QWidget):
    """A strip you can grab to move the note (unless positions are locked)."""

    def __init__(self, win: "NoteWindow"):
        super().__init__(win)
        self.win = win
        self._press: QPoint | None = None
        self._dragging = False

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.win.ctl.locked:
            self._press = e.globalPosition().toPoint()
            self._dragging = False
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is None or not e.buttons() & Qt.LeftButton:
            return super().mouseMoveEvent(e)
        g = e.globalPosition().toPoint()
        if not self._dragging:
            if (g - self._press).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = self.win.begin_drag(self._press)
        if self._dragging:
            self.win.drag_to(g, e.modifiers())
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._press is not None and e.button() == Qt.LeftButton:
            if self._dragging:
                self.win.end_drag()
            self._press, self._dragging = None, False
            e.accept()
            return
        super().mouseReleaseEvent(e)


class _Header(_DragArea):
    """Top bar. Dragging anywhere on it moves the note, the title included:
    press on the title and move the mouse to drag, click without moving to type."""

    def mouseDoubleClickEvent(self, e):
        edit = self.win.subject_edit if self.win.title_edit.isReadOnly() else self.win.title_edit
        edit.setFocus()
        edit.selectAll()


class _Grip(QSizeGrip):
    """Bottom-right corner. Underlay Notes does the resizing itself, so the edges can snap
    to nearby notes and the screen edges. The new size is saved on release."""

    def __init__(self, win: "NoteWindow"):
        super().__init__(win)
        self.win = win
        self._press: QPoint | None = None
        self._start: QRect | None = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.win.ctl.locked:
            self._press = e.globalPosition().toPoint()
            self._start = self.win.card_rect()
            self.win.user_moving = True
            e.accept()

    def mouseMoveEvent(self, e):
        if self._press is None or not e.buttons() & Qt.LeftButton:
            return
        d = e.globalPosition().toPoint() - self._press
        self.win.resize_card_to(self._start.width() + d.x(), self._start.height() + d.y(), e.modifiers())
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._press is not None and e.button() == Qt.LeftButton:
            self._press = self._start = None
            self.win.user_moving = False
            self.win.position_set_by_user()
            e.accept()


class _TickBox(QCheckBox):
    """The normal checkbox, or a round tick in Lamplight."""

    def __init__(self, win: "NoteWindow | None" = None):
        super().__init__()
        self.win = win

    def paintEvent(self, e):
        pal = self.win.pal if self.win is not None else None
        if pal is None or not pal.lamp:
            return super().paintEvent(e)
        p = QPainter(self)
        theme.paint_tick(p, QRectF(0, (self.height() - 18) / 2, 18, 18), pal, self.isChecked())
        p.end()


class _Progress(QWidget):
    """Lamplight: a thin line above a checklist that fills up as items are ticked."""

    def __init__(self, win: "NoteWindow"):
        super().__init__(win)
        self.win = win
        self.part = 0.0
        self.setFixedHeight(12)
        self.hide()

    def paintEvent(self, e):
        if self.win.pal is None:
            return
        p = QPainter(self)
        theme.paint_progress(p, QRectF(18, 2, max(0, self.width() - 36), 3), self.win.pal, self.part)
        p.end()


class _StoryFormat(QSyntaxHighlighter):
    """Lamplight sets a Bible story like a page: small caption and reference, a clear closing thought.
    Only how it looks; the note's text stays plain text."""

    def __init__(self, doc):
        super().__init__(doc)
        self.style: tuple | None = None        # (text size, caption colour, thought colour)

    def set_style(self, style: tuple | None):
        if style != self.style:
            self.style = style
            self.rehighlight()

    def highlightBlock(self, text: str):
        if self.style is None or not text.strip():
            return
        size, quiet, warm = self.style
        after, b = 0, self.currentBlock().next()
        while b.isValid() and after < 2:
            after += bool(b.text().strip())
            b = b.next()
        f = QTextCharFormat()
        if self.currentBlock().blockNumber() == 0 or after == 0:
            f.setForeground(quiet)
            f.setFontPointSize(max(7, size - 1.5))
        elif after == 1:
            f.setForeground(warm)
            f.setFontPointSize(size + 1)
            f.setFontWeight(QFont.Bold)
        else:
            return
        self.setFormat(0, len(text), f)


class _ChecklistRow(QWidget):
    def __init__(self, item: ChecklistItem, on_change: Callable, on_enter: Callable, on_delete: Callable,
                 win: "NoteWindow | None" = None):
        super().__init__()
        self.item = item
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.box = _TickBox(win)
        self.box.setChecked(item.checked)
        self.box.setFocusPolicy(Qt.NoFocus)
        self.edit = QLineEdit(item.text)
        self.edit.setFrame(False)
        self.edit.setObjectName("itemEdit")
        self.delete = _tool_button("×", _("Remove item"))
        self.delete.setFixedSize(18, 18)
        self.delete.setVisible(False)
        lay.addWidget(self.box)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.delete)
        self._style()

        def changed():
            item.text = self.edit.text()
            item.checked = self.box.isChecked()
            self._style()
            on_change()

        self.box.toggled.connect(lambda _=None: changed())
        self.edit.textEdited.connect(lambda _=None: changed())
        self.edit.returnPressed.connect(lambda: on_enter(self))
        self.delete.clicked.connect(lambda: on_delete(self))

    def _style(self):
        f = self.edit.font()
        f.setStrikeOut(self.box.isChecked())
        self.edit.setFont(f)
        self.edit.setProperty("done", self.box.isChecked())
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)

    def enterEvent(self, e):
        self.delete.setVisible(True)

    def leaveEvent(self, e):
        self.delete.setVisible(False)


class NoteWindow(QWidget):
    changed = Signal(str)              # note id; content changed
    geometry_changed = Signal(str)
    view_changed = Signal(str)         # note id; scrolled somewhere else (saved, but isn't an edit)

    def __init__(self, note: Note, controller: "Controller"):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.note = note
        self.ctl = controller
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(note.display_title())
        self.margin = SHADOW
        self.pal: theme.Palette | None = None
        self._hover = False
        self._backdrop_key = None
        self._img_opacity = None
        self.setMinimumSize(MIN_W + 2 * SHADOW, MIN_H + 2 * SHADOW)
        self._loading = True
        self.allow_close = False
        self.user_moving = False        # true while the user drags or resizes it
        self._own_move = False          # true while Underlay Notes itself moves it
        self._settled = False           # a moment after showing; before that Windows may still place it
        self._title_press: QPoint | None = None
        self._drag_from: tuple[QPoint, QPoint] | None = None   # (mouse, window) when a title drag started
        self._geom_timer = QTimer(self, singleShot=True, interval=400)
        self._geom_timer.timeout.connect(self._store_geometry)

        outer = QVBoxLayout(self)
        self.outer = outer
        outer.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        self.card = QFrame()
        self.card.setObjectName("card")
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # header
        self.header = _Header(self)
        self.header.setObjectName("header")
        self.header.setFixedHeight(theme.HEADER_H)
        h = QHBoxLayout(self.header)
        self.header_lay = h
        h.setContentsMargins(8, 2, 4, 2)
        h.setSpacing(2)
        self.title_edit = QLineEdit(note.title)
        self.title_edit.setPlaceholderText(_("Title"))
        self.title_edit.setFrame(False)
        self.title_edit.setObjectName("title")
        self.title_edit.setMaxLength(2000)
        # A click must not give the title focus straight away: Qt would do that before the press
        # reaches us, and a focused title selects text instead of dragging. eventFilter decides.
        self.title_edit.setFocusPolicy(Qt.TabFocus)
        self.color_btn = _tool_button("", _("Colour"))
        self.color_btn.setIconSize(QSize(13, 13))
        self.remind_btn = _tool_button("⏰", _("Remind me…"))
        self.add_btn = _tool_button("+", _("New note"))
        self.menu_btn = _tool_button("⋯", _("Note menu"))
        self.count_lbl = QLabel()                  # Lamplight: "2 of 5", where the buttons appear
        self.count_lbl.setObjectName("count")
        self.count_lbl.hide()
        h.addWidget(self.title_edit, 1)
        h.addWidget(self.count_lbl)
        h.addWidget(self.color_btn)
        h.addWidget(self.remind_btn)
        h.addWidget(self.add_btn)
        h.addWidget(self.menu_btn)
        lay.addWidget(self.header)

        # everything under the header; inset when the Aero writing panel is on
        self.content = QWidget()
        clay = QVBoxLayout(self.content)
        self.content_lay = clay
        clay.setContentsMargins(0, 0, 0, 0)
        clay.setSpacing(0)
        lay.addWidget(self.content, 1)
        lay = clay

        # search bar (Ctrl+F); hidden until you open it. Built once the body exists, see below.
        self._find_slot = lay.count()

        # with a reminder, the title bar shows the date and the note's title moves down here
        self.subject_edit = QLineEdit()
        self.subject_edit.setObjectName("subject")
        self.subject_edit.setFrame(False)
        self.subject_edit.setPlaceholderText(_("Title"))
        self.subject_edit.setMaxLength(2000)
        self.subject_edit.setVisible(False)
        lay.addWidget(self.subject_edit)

        # images
        self.images_row = QWidget()
        self.images_lay = QHBoxLayout(self.images_row)
        self.images_lay.setContentsMargins(8, 6, 8, 0)
        self.images_lay.setSpacing(6)
        lay.addWidget(self.images_row)

        self.progress = _Progress(self)
        lay.addWidget(self.progress)

        # body: plain text or checklist
        self.stack = QStackedWidget()
        self.text_edit = QPlainTextEdit()
        self.text_edit.setObjectName("body")
        self.text_edit.setPlaceholderText("")      # a hint shows only while the mouse is over the note
        self.text_edit.setFrameShape(QFrame.NoFrame)
        self.story_format: _StoryFormat | None = None
        self.stack.addWidget(self.text_edit)

        self.list_area = QScrollArea()
        self.list_area.setWidgetResizable(True)
        self.list_area.setFrameShape(QFrame.NoFrame)
        self.list_host = QWidget()
        self.list_host.setObjectName("listHost")
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(8, 4, 8, 4)
        self.list_lay.setSpacing(1)
        self.add_item_btn = QToolButton()
        self.add_item_btn.setText("+  " + _("List item"))
        self.add_item_btn.setAutoRaise(True)
        self.add_item_btn.setObjectName("addItem")
        self.add_item_btn.setCursor(Qt.PointingHandCursor)
        self.add_item_btn.clicked.connect(lambda: self._add_item(focus=True))
        self.list_area.setWidget(self.list_host)
        self.stack.addWidget(self.list_area)
        lay.addWidget(self.stack, 1)

        # footer
        foot = _DragArea(self)
        foot.setObjectName("footer")
        f = QHBoxLayout(foot)
        self.foot_lay = f
        f.setContentsMargins(10, 0, 0, 0)
        f.setSpacing(4)
        self.reminder_chip = QToolButton()
        self.reminder_chip.setObjectName("chip")
        self.reminder_chip.setAutoRaise(True)
        self.reminder_chip.setCursor(Qt.PointingHandCursor)
        self.reminder_chip.setFocusPolicy(Qt.NoFocus)
        self.reminder_chip.setToolTip(_("Change the reminder"))
        self.reminder_chip.clicked.connect(lambda: self.ctl.open_reminder(self.note.id))
        f.addWidget(self.reminder_chip, 0, Qt.AlignLeft | Qt.AlignVCenter)
        self.labels_lbl = QLabel()
        self.labels_lbl.setTextFormat(Qt.PlainText)   # user data is never rich text
        self.labels_lbl.setObjectName("labels")
        f.addWidget(self.labels_lbl, 1)
        grip = _Grip(self)
        grip.setFixedSize(16, 16)
        self.grip = grip
        f.addWidget(grip, 0, Qt.AlignBottom | Qt.AlignRight)
        self.foot = foot
        lay.addWidget(foot)

        self.title_edit.textEdited.connect(self._on_title)
        self.subject_edit.textEdited.connect(self._on_title)
        self.subject_edit.returnPressed.connect(self._subject_enter)
        self.text_edit.textChanged.connect(self._on_text)
        self.add_btn.clicked.connect(lambda: self.ctl.new_note(near=self))
        self.menu_btn.clicked.connect(self._show_menu)
        self.color_btn.clicked.connect(self._show_colors)
        self.remind_btn.clicked.connect(lambda: self.ctl.open_reminder(self.note.id))

        self.find_bar = FindBar(self)
        lay.insertWidget(self._find_slot, self.find_bar)

        # Reopen where it was scrolled to. The saved view is put back once the note is on screen
        # (only then is the text laid out); from then on scrolling is remembered, a moment after
        # it stops. Scrolled all the way down "sticks" to the end: new text keeps it at the bottom.
        self._view_ready = False
        self._restoring = False
        self._stick_bottom = False
        self._view_timer = QTimer(self, singleShot=True, interval=800)
        self._view_timer.timeout.connect(self._store_view)
        self.jump_top = _jump_button(self.stack, "↑", _("Jump to the top"))
        self.jump_end = _jump_button(self.stack, "↓", _("Jump to the end"))
        self.jump_top.clicked.connect(lambda: self.jump(end=False))
        self.jump_end.clicked.connect(lambda: self.jump(end=True))
        for sb in (self.text_edit.verticalScrollBar(), self.list_area.verticalScrollBar()):
            sb.valueChanged.connect(self._scrolled)
            sb.rangeChanged.connect(self._range_changed)
        self.text_edit.cursorPositionChanged.connect(self._caret_moved)
        self.stack.currentChanged.connect(lambda _i: self._update_jump())
        self.stack.installEventFilter(self)

        self.load_from_note()
        g = note.geometry
        self.place_card(QRect(g.x, g.y, g.w, g.h))
        self.title_edit.installEventFilter(self)
        self.apply_lock()
        self._loading = False

    # ------------------------------------------------------------ native layer
    def showEvent(self, e):
        super().showEvent(e)
        hwnd = int(self.winId())
        winlayer.make_tool_window(hwnd)
        self._backdrop_key = None
        self._apply_backdrop()
        QTimer.singleShot(0, self.ctl.reassert_layer)
        QTimer.singleShot(1500, lambda: setattr(self, "_settled", True))
        if not self._view_ready:
            QTimer.singleShot(0, self, self._first_restore)

    def nativeEvent(self, event_type, message):
        try:
            addr = int(message)
            hold = self.ctl.locked and self._settled and not self._own_move and not self.user_moving
            winlayer.handle_windowposchanging(addr, self.ctl.keep_bottom, hold)
            kind = winlayer.message_kind(addr)
            if kind == "enter_move":
                self.user_moving = True
            elif kind == "exit_move":
                self.user_moving = False
                self.position_set_by_user()
            elif kind in ("screens", "resumed"):
                self.ctl.screens_changed()
        except Exception:  # noqa: BLE001 - never let a hook crash the app
            pass
        return False, 0

    def closeEvent(self, e):
        # Alt+F4 on a focused note must not destroy it. Notes close only when the
        # controller closes them, or when the app quits (Qt 6 cancels quitting if a
        # window refuses to close, so refusing then would make Quit do nothing).
        if self.allow_close or self.ctl.quitting:
            super().closeEvent(e)
        else:
            e.ignore()

    # ------------------------------------------------------------ painting
    def paintEvent(self, e):
        if self.pal is None:
            return
        p = QPainter(self)
        card = QRectF(self.rect()).adjusted(self.margin, self.margin, -self.margin, -self.margin)
        theme.paint_shadow(p, card, self.pal, self.margin)
        theme.paint_card(p, card, self.pal)
        p.end()

    # ------------------------------------------------------------ look and feel
    def apply_style(self):
        look = self.ctl.look
        pal = theme.resolve(look, self.shown_color())
        self.pal = pal
        self.header.setFixedHeight(pal.header_h)

        m = pal.margin(SHADOW)
        if m != self.margin:
            r = self.card_rect()
            self.margin = m
            self.outer.setContentsMargins(m, m, m, m)
            self.setMinimumSize(MIN_W + 2 * m, MIN_H + 2 * m)
            self.place_card(r)

        self.setStyleSheet(theme.widget_stylesheet(look, pal))
        self._style_jump()
        self._refresh_header_buttons()
        if pal.panel is not None:
            self.content_lay.setContentsMargins(9, 2, 9, 9)
        else:
            self.content_lay.setContentsMargins(pal.stripe_width if pal.accent_style == "stripe" else 0, 0, 0, 0)
        self.header_lay.setContentsMargins(theme.text_left(pal), 2, 4, 2)
        self.list_lay.setContentsMargins(*((18, 4, 14, 8) if pal.lamp else (8, 4, 8, 4)))
        self.list_lay.setSpacing(4 if pal.lamp else 1)
        self.foot_lay.setContentsMargins(*((16, 0, 0, 8 if self.note.reminder else 0) if pal.lamp else (10, 0, 0, 0)))
        self._style_chip()
        self._style_story()
        self._update_progress()

        if pal.glow:   # Windows 7 style white glow behind the title on glass
            fx = QGraphicsDropShadowEffect(self.title_edit)
            fx.setOffset(0, 0)
            fx.setBlurRadius(16)
            fx.setColor(QColor(255, 255, 255, int(235 * pal.opacity)))
            self.title_edit.setGraphicsEffect(fx)
        else:
            self.title_edit.setGraphicsEffect(None)

        self.setWindowOpacity(1.0)     # opacity is painted; a layered window would disable the blur
        if self._img_opacity != pal.opacity:
            self._rebuild_images()
        self._update_header_visibility()
        self._backdrop_key = None
        self._apply_backdrop()
        self.update()

    def shown_color(self) -> str:
        """The colour the note is drawn in: its own, except a Bible story in Lamplight, which follows
        the time of day as long as nobody gave that note another colour."""
        pick = getattr(self.ctl, "story_color", None)
        return (pick(self.note) if pick else None) or self.note.color

    def _style_story(self):
        """Lay out a Bible story as caption, story, closing thought and reference (Lamplight only)."""
        pal, size = self.pal, self.ctl.look["font_size"]
        style = None
        if pal.lamp and not self.note.is_checklist and bible.is_calm(self.note.text):
            warm = theme._a(theme._mix(pal.lamp, "#ffffff", 0.62), pal.opacity)
            style = (size, pal.subtext, warm)
        if self.story_format is None:
            if style is None:
                return
            self.story_format = _StoryFormat(self.text_edit.document())
        self.story_format.set_style(style)

    def _update_progress(self):
        items = [i for i in self.note.checklist if i.text.strip()] if self.note.is_checklist else []
        lamp = self.pal is not None and self.pal.lamp is not None
        done = sum(1 for i in items if i.checked)
        self.progress.setVisible(bool(lamp and items))
        self.progress.part = done / len(items) if items else 0.0
        self.progress.update()
        self.count_lbl.setText(_("{done} of {n}").format(done=done, n=len(items)) if lamp and items else "")

    def _apply_backdrop(self):
        if self.pal is None or not self.testAttribute(Qt.WA_WState_Created):
            return
        dpr = self.devicePixelRatioF()
        t = self.pal.acrylic_tint
        key = (self.pal.blur, t.rgba(), int(self.pal.radius * dpr),
               0 if theme.IS_WIN11 else int(self.width() * dpr), 0 if theme.IS_WIN11 else int(self.height() * dpr))
        if key == self._backdrop_key:
            return
        self._backdrop_key = key
        try:
            winlayer.set_backdrop(int(self.winId()), self.pal.blur, (t.red(), t.green(), t.blue(), t.alpha()),
                                  key[2], int(self.width() * dpr), int(self.height() * dpr))
        except Exception:  # noqa: BLE001 - glass is cosmetic, never crash on it
            pass

    def _update_header_visibility(self):
        hover_mode = self.ctl.look["header_mode"] == "hover"
        show = not hover_mode or self._hover or self.title_edit.hasFocus()
        self.add_btn.setVisible(show)
        self.menu_btn.setVisible(show)
        roomy = self.card_rect().width() >= EXTRA_BUTTONS_MIN_W     # a narrow note keeps just + and ⋯
        self.color_btn.setVisible(show and roomy)
        self.remind_btn.setVisible(show and roomy)
        self.count_lbl.setVisible(not show and bool(self.count_lbl.text()))
        self.grip.setVisible(show and not self.ctl.locked)
        hint = _("Click here to add text") if self._hover else ""
        if self.text_edit.placeholderText() != hint:
            self.text_edit.setPlaceholderText(hint)
        if not self.title_edit.isReadOnly():
            self.title_edit.setPlaceholderText(_("Title") if show else "")
        self._update_title_cursor()

    def apply_lock(self):
        """Locked: no dragging, no resizing, and Windows can't shove the note around."""
        locked = self.ctl.locked
        cur = Qt.ArrowCursor if locked else Qt.SizeAllCursor
        self.header.setCursor(cur)
        self.foot.setCursor(cur)
        self._update_header_visibility()

    def _update_title_cursor(self):
        if self.title_edit.isReadOnly():          # the date: only for dragging
            self.title_edit.setCursor(Qt.ArrowCursor if self.ctl.locked else Qt.SizeAllCursor)
            return
        editing = self.title_edit.hasFocus() or self.ctl.locked
        self.title_edit.setCursor(Qt.IBeamCursor if editing else Qt.SizeAllCursor)

    def start_move(self) -> bool:
        """Let Windows move the note with the mouse. Windows reports the end of the move.
        (Not used for dragging any more: begin_drag/drag_to do that, so notes can snap.)"""
        h = self.windowHandle()
        if self.ctl.locked or h is None:
            return False
        if h.startSystemMove():
            return True
        return False

    # Dragging and resizing are done here rather than by Windows, so the note can snap
    # into line with other notes and the screen edges while it moves. Hold Alt to skip that.
    def _snap_on(self, modifiers) -> bool:
        return self.ctl.snap["enabled"] and not (modifiers & Qt.AltModifier)

    def begin_drag(self, mouse_global: QPoint) -> bool:
        if self.ctl.locked:
            return False
        self._drag_from = (mouse_global, self.pos())    # the grabbed spot stays under the mouse
        self.user_moving = True
        return True

    def drag_to(self, mouse_global: QPoint, modifiers=Qt.NoModifier):
        if self._drag_from is None:
            return
        mouse0, win0 = self._drag_from
        p = win0 + (mouse_global - mouse0)
        if self._snap_on(modifiers):
            m, r = self.margin, self.card_rect()
            s = self.ctl.snap
            x, y = snapping.snap_move((p.x() + m, p.y() + m, r.width(), r.height()),
                                      self.ctl.snap_targets(self), self.ctl.snap_areas(), s["gap"], s["distance"])
            p = QPoint(x - m, y - m)
        if p != self.pos():
            self.move(p)

    def end_drag(self):
        self._drag_from = None
        self.user_moving = False
        self.position_set_by_user()

    def resize_card_to(self, w: int, h: int, modifiers=Qt.NoModifier):
        r = self.card_rect()
        w, h = max(MIN_W, w), max(MIN_H, h)
        if self._snap_on(modifiers):
            s = self.ctl.snap
            w, h = snapping.snap_resize((r.x(), r.y(), w, h), self.ctl.snap_targets(self), self.ctl.snap_areas(),
                                        s["gap"], s["distance"], MIN_W, MIN_H)
        if (w, h) != (r.width(), r.height()):
            self.place_card(QRect(r.x(), r.y(), w, h))

    def enterEvent(self, e):
        self._hover = True
        self._update_header_visibility()
        self._update_jump()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self._update_header_visibility()
        self._update_jump()
        super().leaveEvent(e)

    def eventFilter(self, obj, ev):
        if obj is self.stack:
            if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest):
                self._place_jump()
            return False
        if obj is not self.title_edit:
            return False
        t = ev.type()
        if t in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            if t == QEvent.Type.FocusOut:
                self.title_edit.setCursorPosition(0)
            QTimer.singleShot(0, self._update_header_visibility)
            return False
        stamp = self.title_edit.isReadOnly()
        if t == QEvent.Type.MouseButtonDblClick and stamp:
            self.subject_edit.setFocus()
            self.subject_edit.selectAll()
            return True
        if self.ctl.locked or (self.title_edit.hasFocus() and not stamp):
            return False                     # normal typing and selecting
        # Not editing yet: press + move drags the note, a plain click starts typing (the date: nothing).
        # The note is moved here directly: Windows won't start its own move from a mouse *move*.
        if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.LeftButton:
            self._title_press = ev.position().toPoint()
            self._press_global = ev.globalPosition().toPoint()
            self._drag_from = None
            return True
        if t == QEvent.Type.MouseMove and self._title_press is not None and ev.buttons() & Qt.LeftButton:
            g = ev.globalPosition().toPoint()
            if self._drag_from is None:
                if (ev.position().toPoint() - self._title_press).manhattanLength() < QApplication.startDragDistance():
                    return True
                if not self.begin_drag(self._press_global):
                    return True
            self.drag_to(g, ev.modifiers())
            return True
        if t == QEvent.Type.MouseButtonRelease and self._title_press is not None:
            pos, dragged = self._title_press, self._drag_from is not None
            self._title_press = None
            if dragged:
                self.end_drag()
            elif not stamp:
                self.title_edit.setFocus(Qt.MouseFocusReason)
                self.title_edit.setCursorPosition(self.title_edit.cursorPositionAt(pos))
            return True
        return False

    def load_from_note(self, keep_view: bool = True):
        """Show the note's current content. keep_view: stay at the same spot (a sync brought
        changes); otherwise start at the top (the content is something new, like the next story)."""
        n = self.note
        if not keep_view:
            n.view_top, n.view_bottom, n.caret = -1, False, -1
        keep = (n.is_checklist, -1, False, -1) if not keep_view else \
            (self._current_view() if self._view_ready else None)
        self._loading = True
        self._restoring = True
        try:
            self.title_edit.setText(n.title)
            if not self.title_edit.hasFocus():
                self.title_edit.setCursorPosition(0)      # a long title shows its beginning
            if self.text_edit.toPlainText() != n.text:
                self.text_edit.setPlainText(n.text)
            self._rebuild_checklist()
            self.stack.setCurrentIndex(1 if n.is_checklist else 0)
        finally:
            self._restoring = False
        if keep is not None and keep[0] == n.is_checklist and self._view_ready:   # same kind: same spot
            QTimer.singleShot(0, self, lambda v=keep: self._apply_view(*v[1:]))
        self.labels_lbl.setText("  ".join(f"#{l}" for l in n.labels))
        self.labels_lbl.setVisible(bool(n.labels))
        self.refresh_reminder_chip()
        self._rebuild_images()
        self.apply_style()
        self._loading = False
        if hasattr(self, "find_bar"):
            self.find_bar.note_reloaded()

    def _apply_title_mode(self):
        """Notes with a reminder show its date in the title bar; their title goes above the text."""
        r = self.note.reminder
        stamp = r is not None
        loading, self._loading = self._loading, True
        self.title_edit.setReadOnly(stamp)
        self.title_edit.setProperty("stamp", stamp)
        self.title_edit.style().unpolish(self.title_edit)
        self.title_edit.style().polish(self.title_edit)
        if stamp:
            if self.title_edit.hasFocus():
                self.subject_edit.setFocus()
            self.title_edit.setText(reminders.title_stamp(r))
            self.title_edit.setCursorPosition(0)
            if self.subject_edit.text() != self.note.title:
                self.subject_edit.setText(self.note.title)
        elif self.title_edit.text() != self.note.title or self.subject_edit.isVisible():
            self.title_edit.setText(self.note.title)
        self.subject_edit.setVisible(stamp)
        self.title_edit.setToolTip(reminders.describe(r) if stamp else "")
        self._loading = loading
        self._update_title_cursor()

    def _subject_enter(self):
        if self.note.is_checklist:
            rows = self._rows()
            if rows:
                rows[0].edit.setFocus()
            else:
                self._add_item(focus=True)
        else:
            self.text_edit.setFocus()

    def refresh_reminder_chip(self):
        r = self.note.reminder
        self._apply_title_mode()
        if hasattr(self, "remind_btn"):
            self._refresh_header_buttons()
        if r is None:
            self.reminder_chip.setVisible(False)
            return
        self._style_chip()
        f = self.reminder_chip.font()
        f.setStrikeOut(r.done)
        self.reminder_chip.setFont(f)
        self.reminder_chip.setVisible(True)

    def _style_chip(self):
        r = self.note.reminder
        if r is None:
            return
        lamp = self.pal is not None and self.pal.lamp is not None
        text = reminders.describe(r).replace("&", "&&")
        self.reminder_chip.setText(text if lamp else ("✓ " if r.done else "⏰ ") + text)
        self.reminder_chip.setIcon(line_icon("tick" if r.done else "clock", self.pal.text) if lamp else QIcon())
        self.reminder_chip.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if lamp else Qt.ToolButtonIconOnly)

    def _rebuild_images(self):
        while self.images_lay.count():
            w = self.images_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        shown = 0
        op = self.pal.opacity if self.pal else 1.0
        self._img_opacity = op
        for image_id in self.note.images:
            data = self.ctl.store.get_image(image_id)
            pm = QPixmap()
            if not data or not pm.loadFromData(data):
                continue
            lbl = QLabel()
            thumb = pm.scaledToHeight(84, Qt.SmoothTransformation)
            if op < 1.0:
                faded = QPixmap(thumb.size())
                faded.fill(Qt.transparent)
                fp = QPainter(faded)
                fp.setOpacity(op)
                fp.drawPixmap(0, 0, thumb)
                fp.end()
                thumb = faded
            lbl.setPixmap(thumb)
            lbl.setCursor(Qt.PointingHandCursor)
            lbl.setToolTip(_("Click to view"))
            lbl.mousePressEvent = (lambda ev, p=pm: self.ctl.show_image(p))  # type: ignore[assignment]
            self.images_lay.addWidget(lbl)
            shown += 1
        self.images_lay.addStretch(1)
        self.images_row.setVisible(shown > 0)

    def _rebuild_checklist(self):
        while self.list_lay.count():
            it = self.list_lay.takeAt(0)
            w = it.widget()
            if w and w is not self.add_item_btn:
                w.deleteLater()
        for item in self.note.checklist:
            self.list_lay.addWidget(self._make_row(item))
        self.list_lay.addWidget(self.add_item_btn, 0, Qt.AlignLeft)
        self.list_lay.addStretch(1)

    def _make_row(self, item: ChecklistItem) -> _ChecklistRow:
        return _ChecklistRow(item, self._content_changed, self._row_enter, self._row_delete, self)

    def _rows(self) -> list[_ChecklistRow]:
        return [self.list_lay.itemAt(i).widget() for i in range(self.list_lay.count())
                if isinstance(self.list_lay.itemAt(i).widget(), _ChecklistRow)]

    def _add_item(self, after: _ChecklistRow | None = None, focus: bool = False):
        item = ChecklistItem()
        rows = self._rows()
        idx = rows.index(after) + 1 if after in rows else len(rows)
        self.note.checklist.insert(idx, item)
        row = self._make_row(item)
        self.list_lay.insertWidget(idx, row)
        if focus:
            row.edit.setFocus()
        self._content_changed()

    def _row_enter(self, row: _ChecklistRow):
        self._add_item(after=row, focus=True)

    def _row_delete(self, row: _ChecklistRow):
        if row.item in self.note.checklist:
            self.note.checklist.remove(row.item)
        row.deleteLater()
        self._content_changed()

    def _on_title(self, text: str):
        self.note.title = text
        self.setWindowTitle(self.note.display_title())
        self._content_changed()

    def _on_text(self):
        if self._loading:
            return
        text = self.text_edit.toPlainText()
        if text == self.note.text:
            return                      # only the layout changed (a story being styled)
        self.note.text = text
        self._content_changed()

    def _content_changed(self):
        if self._loading:
            return
        if self.note.is_checklist and self.find_bar.is_open():
            self.find_bar._retimer.start()
        self._update_progress()
        self.note.touch()
        self.changed.emit(self.note.id)

    # ------------------------------------------------------------ remembering the view
    def _scrollbar(self):
        return (self.list_area if self.note.is_checklist else self.text_edit).verticalScrollBar()

    def _current_view(self) -> tuple[bool, int, bool, int]:
        """(is_checklist, top, at_bottom, caret) as shown right now."""
        sb = self._scrollbar()
        bottom = sb.maximum() > 0 and sb.value() >= sb.maximum()
        if self.note.is_checklist:
            top = -1
            if sb.value() > 0:
                rows = self._rows()
                top = next((i for i, r in enumerate(rows) if r.geometry().bottom() > sb.value()), len(rows) - 1)
            return True, top, bottom, -1
        top = -1 if sb.value() <= 0 else self.text_edit.cursorForPosition(QPoint(4, 4)).position()
        return False, top, bottom, self.text_edit.textCursor().position()

    def _first_restore(self):
        if self._view_ready:
            return
        n = self.note
        self._apply_view(n.view_top, n.view_bottom, n.caret)
        self._view_ready = True
        self._place_jump()
        self._update_jump()

    def _apply_view(self, top: int, bottom: bool, caret: int):
        self._restoring = True
        try:
            sb = self._scrollbar()
            if self.note.is_checklist:
                rows = self._rows()
                if bottom:
                    sb.setValue(sb.maximum())
                elif 0 < top < len(rows):
                    sb.setValue(rows[top].y())
                else:
                    sb.setValue(0)
            else:
                te = self.text_edit
                last = max(0, te.document().characterCount() - 1)

                def put_caret(pos: int):
                    c = QTextCursor(te.document())
                    c.setPosition(max(0, min(pos, last)))
                    te.setTextCursor(c)            # (scrolls to show it; the view is set after)
                if bottom:
                    put_caret(last)                # typing goes on at the end
                    sb.setValue(sb.maximum())
                else:
                    v = 0
                    if top > 0:                    # scrolling up to a line puts that line at the top
                        sb.setValue(sb.maximum())
                        put_caret(top)
                        v = sb.value()
                    put_caret(caret if caret >= 0 else 0)
                    sb.setValue(v)
            self._stick_bottom = bool(bottom and sb.maximum() > 0)
        finally:
            self._restoring = False
        self._update_jump()

    def _scrolled(self, _value: int):
        self._update_jump()
        if self._restoring or not self._view_ready or self.sender() is not self._scrollbar():
            return
        sb = self._scrollbar()
        self._stick_bottom = sb.maximum() > 0 and sb.value() >= sb.maximum()
        self._view_timer.start()

    def _range_changed(self, _lo: int, hi: int):
        if self._view_ready and self._stick_bottom and self.sender() is self._scrollbar() and not self._restoring:
            self._restoring = True
            try:
                self._scrollbar().setValue(hi)      # stays at the end while text is added or laid out
            finally:
                self._restoring = False
        self._update_jump()

    def _caret_moved(self):
        if self._view_ready and not self._restoring and not self._loading:
            self._view_timer.start()

    def _store_view(self):
        if not self._view_ready:
            return
        _cl, top, bottom, caret = self._current_view()
        n = self.note
        if (top, bottom, caret) != (n.view_top, n.view_bottom, n.caret):
            n.view_top, n.view_bottom, n.caret = top, bottom, caret
            self.view_changed.emit(n.id)

    def flush_view(self):
        """Save a pending scroll position right away (before quitting or hiding)."""
        if self._view_timer.isActive():
            self._view_timer.stop()
            self._store_view()

    def jump(self, end: bool):
        sb = self._scrollbar()
        if not self.note.is_checklist and end:
            self.text_edit.moveCursor(QTextCursor.End)
        sb.setValue(sb.maximum() if end else 0)

    def _place_jump(self):
        st = self.stack
        sb = self._scrollbar()
        right = st.width() - (sb.width() if sb.isVisible() else 0) - 6
        y = st.height() - self.jump_end.height() - 6
        self.jump_end.move(right - self.jump_end.width(), y)
        self.jump_top.move(right - self.jump_top.width(), y - self.jump_top.height() - 4)
        self.jump_top.raise_()
        self.jump_end.raise_()

    def _update_jump(self):
        if not hasattr(self, "jump_top"):
            return
        sb = self._scrollbar()
        can = self._hover and sb.maximum() > 0 and not self._loading
        self.jump_top.setVisible(can and sb.value() > 0)
        self.jump_end.setVisible(can and sb.value() < sb.maximum())
        if can:
            self._place_jump()

    def _style_jump(self):
        c = self.pal.text if self.pal else QColor("#202124")
        rgb = f"{c.red()}, {c.green()}, {c.blue()}"
        css = (f"QToolButton#jump {{ background: rgba({rgb}, 30); color: rgba({rgb}, 210); border: none; "
               f"border-radius: 11px; font-size: 12px; font-weight: 600; padding: 0; }}"
               f"QToolButton#jump:hover {{ background: rgba({rgb}, 64); }}"
               f"QToolButton#jump:pressed {{ background: rgba({rgb}, 96); }}")
        for b in (self.jump_top, self.jump_end):
            b.setStyleSheet(css)

    # ------------------------------------------------------------ menu actions
    def _show_menu(self):
        m = QMenu(self)
        m.addAction("⏰  " + (_("Change reminder…") if self.note.reminder else _("Remind me…")),
                    lambda: self.ctl.open_reminder(self.note.id))
        m.addAction("🔍  " + _("Search in note") + "\tCtrl+F", self.find_bar.open_bar)
        if getattr(self.ctl, "is_bible_note", None) and self.ctl.is_bible_note(self.note.id):
            m.addAction("📖  " + _("Another Bible story"), self.ctl.another_bible_story)
        m.addSeparator()
        colors = m.addMenu(_("Colour"))
        for key in COLORS:
            a = colors.addAction(color_icon(key), _(COLOR_LABELS[key]))
            a.setCheckable(True)
            a.setChecked(key == self.note.color)
            a.triggered.connect(lambda _=False, k=key: self.set_color(k))
        if self.note.is_checklist:
            m.addAction(_("Turn into plain text"), self.to_text)
        else:
            m.addAction(_("Turn into checklist"), self.to_checklist)
        m.addSeparator()
        m.addAction(_("Hide from desktop"), lambda: self.ctl.hide_note(self.note.id))
        m.addAction(_("Delete note…"), lambda: self.ctl.delete_note(self.note.id, ask=True))
        m.addSeparator()
        lock = m.addAction(_("Lock note positions"))
        lock.setCheckable(True)
        lock.setChecked(self.ctl.locked)
        lock.triggered.connect(self.ctl.set_locked)
        m.addAction(_("Appearance…"), self.ctl.show_appearance)
        m.addAction(_("All notes…"), self.ctl.show_library)
        m.addAction(_("Import from Google Keep…"), self.ctl.start_import)
        m.exec(self.menu_btn.mapToGlobal(QPoint(0, self.menu_btn.height())))

    def _show_colors(self):
        """A small grid of colour dots under the colour button; one click picks it."""
        m = QMenu(self)
        grid_host = QWidget()
        g = QGridLayout(grid_host)
        g.setContentsMargins(8, 6, 8, 6)
        g.setSpacing(4)
        for i, key in enumerate(COLORS):
            b = QToolButton()
            b.setIcon(color_icon(key, 22))
            b.setIconSize(QSize(22, 22))
            b.setAutoRaise(True)
            b.setCheckable(True)
            b.setChecked(key == self.note.color)
            b.setToolTip(_(COLOR_LABELS[key]))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: (self.set_color(k), m.close()))
            g.addWidget(b, i // 4, i % 4)
        act = QWidgetAction(m)
        act.setDefaultWidget(grid_host)
        m.addAction(act)
        m.exec(self.color_btn.mapToGlobal(QPoint(0, self.color_btn.height())))

    def _refresh_header_buttons(self):
        lamp = self.pal is not None and self.pal.lamp is not None
        self.color_btn.setIcon(color_icon(self.shown_color(), 13, lamp))
        for b, kind, text in ((self.remind_btn, "clock", "⏰"), (self.add_btn, "plus", "+"),
                              (self.menu_btn, "more", "⋯")):
            b.setText("" if lamp else text)
            b.setIcon(line_icon(kind, self.pal.text) if lamp else QIcon())
            b.setIconSize(QSize(16, 16))
        self.remind_btn.setToolTip(_("Change reminder…") if self.note.reminder else _("Remind me…"))

    def set_color(self, key: str):
        self.note.color = key
        self.apply_style()
        self._content_changed()

    def to_checklist(self):
        lines = [l for l in self.note.text.splitlines() if l.strip()]
        self.note.checklist = [ChecklistItem(l.strip()) for l in lines]
        self.note.is_checklist = True
        self.note.text = ""
        self.load_from_note()
        self._content_changed()

    def to_text(self):
        self.note.text = "\n".join(i.text for i in self.note.checklist)
        self.note.checklist = []
        self.note.is_checklist = False
        self.load_from_note()
        self._content_changed()

    # ------------------------------------------------------------ geometry
    # Where a note belongs is saved only when the *user* puts it there (Windows reports
    # the end of a drag or resize), or when Underlay Notes places it on purpose. Moves that
    # Windows makes by itself, like when a monitor goes to sleep, are never saved, so the
    # note can go back to its spot once the monitor wakes up.
    def moveEvent(self, e):
        super().moveEvent(e)
        if not self._loading and not winlayer.REPORTS_MOVES:
            self._geom_timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "color_btn") and hasattr(self, "grip"):
            self._update_header_visibility()     # the colour and reminder buttons need room
        if not theme.IS_WIN11:
            self._apply_backdrop()      # the rounded blur region follows the size
        if not self._loading and not winlayer.REPORTS_MOVES:
            self._geom_timer.start()

    def position_set_by_user(self):
        if not self._loading:
            self._geom_timer.stop()
            self._store_geometry()

    def place_card(self, r: QRect, save: bool = False):
        """Underlay Notes moving the note itself (allowed even when locked)."""
        m = self.margin
        self._own_move = True
        try:
            self.setGeometry(r.x() - m, r.y() - m, r.width() + 2 * m, r.height() + 2 * m)
        finally:
            self._own_move = False
        if save:
            self._store_geometry()

    def saved_rect(self) -> QRect:
        g = self.note.geometry
        return QRect(g.x, g.y, g.w, g.h)

    def card_rect(self) -> QRect:
        g = self.geometry()
        m = self.margin
        return QRect(g.x() + m, g.y() + m, g.width() - 2 * m, g.height() - 2 * m)

    def _store_geometry(self):
        r = self.card_rect()
        g = self.note.geometry
        g.x, g.y, g.w, g.h = r.x(), r.y(), r.width(), r.height()
        self.geometry_changed.emit(self.note.id)

    def move_card_to(self, x: int, y: int, save: bool = False):
        r = self.card_rect()
        self.place_card(QRect(x, y, r.width(), r.height()), save=save)

    def sizeHint(self) -> QSize:
        g = self.note.geometry
        return QSize(g.w + 2 * self.margin, g.h + 2 * self.margin)
