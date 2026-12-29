"""App controller: tray icon, note windows, saving, desktop layer, import."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Optional

from PySide6.QtCore import (QLibraryInfo, QLockFile, QProcess, QRect, QStandardPaths, Qt, QThread, QTime, QTimer,
                            QTranslator, QUrl, Signal)
from PySide6.QtGui import QAction, QColor, QDesktopServices, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QMenu, QMessageBox,
    QProgressDialog, QScrollArea, QSystemTrayIcon, QTimeEdit, QVBoxLayout,
)

from . import APP_NAME, __version__, autostart, dpapi, i18n, keep_import, paths, reminders, snapping, sounds, theme, winlayer
from . import bible, migrate, updater, xml_backup
from . import google_sync as gsync
from . import graph_sync as msync
from . import ics_sync as isync
from . import outlook_sync as osync
from .i18n import _
from .library import LibraryWindow
from .model import ChecklistItem, Geometry, Note
from .note_window import SHADOW, NoteWindow
from .storage import Store, StorageError

log = logging.getLogger("keep_engine")

REMINDER_TICK_MS = 10_000
SYNC_EVERY_MS = 5 * 60 * 1000
BACKUP_CHECK_MS = 30 * 60 * 1000   # look every half hour whether today's XML backup is still missing
BACKUP_FIRST_MS = 20_000           # first look, shortly after starting
ICS_EVERY_S = 30 * 60              # a calendar link is fetched at most this often by itself
UPDATE_FIRST_MS = 3 * 60 * 1000    # first look for an update, a few minutes after starting
UPDATE_TICK_MS = 60 * 60 * 1000    # then every hour: is a day gone since the last look?
BIBLE_TICK_MS = 30_000             # look this often whether it's time for the next Bible story
BIBLE_W, BIBLE_H = 390, 460
QUIET_FAILS = 3        # automatic syncs that may fail in a row before a popup (Outlook starting, busy...)
CLOSED_SYNC_EVERY_S = 30 * 60   # with Outlook closed, the 5-minute sync starts it only this often
MAX_ALERTS = 6


def should_warn(streak: int, last_error: str, error: str) -> bool:
    """Automatic syncs stay quiet until they have failed QUIET_FAILS times in a row; after that,
    warn once, and again only if the reason changes."""
    if streak < QUIET_FAILS:
        return False
    return streak == QUIET_FAILS or error != last_error


class CalendarsWorker(QThread):
    """Lists Outlook's calendars (with counts) off the UI thread, for the settings window."""
    finished_list = Signal(object, str)

    def __init__(self, days_ahead: int):
        super().__init__()
        self.days_ahead = days_ahead

    def run(self):
        from datetime import datetime, timedelta
        try:
            be = osync.ComBackend()
            try:
                now = datetime.now()
                cals = be.list_calendars(now - timedelta(days=1), now + timedelta(days=self.days_ahead))
            finally:
                be.close()
            self.finished_list.emit(cals, "")
        except Exception as e:  # noqa: BLE001
            self.finished_list.emit([], osync.explain_error(e))


class DiagnoseWorker(QThread):
    finished_report = Signal(str)

    def __init__(self, days_ahead: int):
        super().__init__()
        self.days_ahead = days_ahead

    def run(self):
        from datetime import datetime, timedelta
        head = f"Underlay Notes {__version__}\n"
        try:
            be = osync.ComBackend()
            try:
                now = datetime.now()
                text = be.diagnose(now - timedelta(days=1), now + timedelta(days=self.days_ahead))
            finally:
                be.close()
        except Exception as e:  # noqa: BLE001
            text = "Outlook could not be reached: " + osync.explain_error(e) + "\n" + \
                "\n".join(osync._running_outlooks())
        self.finished_report.emit(head + text)


def skip_closed_sync(auto: bool, running: Optional[bool], last_closed_sync: float, now: float) -> bool:
    """Leave out an automatic sync while Outlook is closed if one ran recently. Syncs he asked for,
    and syncs after he changed a reminder, always run (Outlook then starts in the background)."""
    return auto and running is False and now - last_closed_sync < CLOSED_SYNC_EVERY_S


class SyncWorker(QThread):
    """Runs one Outlook sync off the UI thread (Outlook can be slow to answer)."""
    finished_sync = Signal(object)

    def __init__(self, snap: osync.Snapshot, auto: bool = False, last_closed_sync: float = 0.0):
        super().__init__()
        self.snap = snap
        self.auto = auto
        self.last_closed_sync = last_closed_sync

    def run(self):
        res = osync.SyncResult()
        running = osync.outlook_running()
        if skip_closed_sync(self.auto, running, self.last_closed_sync, time.time()):
            res.skipped = True
            self.finished_sync.emit(res)
            return
        res.started_outlook = running is False
        try:
            be = osync.ComBackend(self.snap.settings.get("calendars"), was_running=running)
            try:
                res = osync.run_sync(self.snap, be)
            finally:
                be.close()
        except Exception as e:  # noqa: BLE001 - pywintypes.com_error and friends
            code = osync.com_error_code(e) or osync.com_error_code(e.__cause__ or e)
            log.error("Outlook sync failed: %s %s", type(e).__name__,
                      f"0x{code & 0xFFFFFFFF:08X}" if code is not None else "")
            res.error = osync.explain_error(e)
        res.started_outlook = running is False
        self.finished_sync.emit(res)

def make_backend(src: str, st: dict):
    """The calendar backend for one sync (Outlook's runs through SyncWorker instead)."""
    if src == "google":
        return gsync.GoogleBackend(st)
    if src == "microsoft":
        return msync.GraphBackend(st)
    if src == "ics":
        return isync.IcsBackend(st)
    raise ValueError(src)


class WebSyncWorker(QThread):
    """Runs one sync with an online calendar (Google, Microsoft, a calendar link) off the UI thread."""
    finished_sync = Signal(object)

    def __init__(self, src: str, snap: osync.Snapshot):
        super().__init__()
        self.src = src
        self.snap = snap

    def run(self):
        res = osync.SyncResult()
        mod = WEB_SOURCES[self.src]
        try:
            be = make_backend(self.src, self.snap.settings)
            try:
                res = osync.run_sync(self.snap, be)
            finally:
                res.new_refresh_token = getattr(be, "new_refresh_token", "")
                be.close()
        except Exception as e:  # noqa: BLE001
            log.error("%s sync failed: %s %s", self.src, type(e).__name__, getattr(e, "status", "") or "")
            res.error = mod.explain_error(e)
        self.finished_sync.emit(res)


class WebCalendarsWorker(QThread):
    """Lists the calendars of a Microsoft account (with upcoming counts) for the settings window."""
    finished_list = Signal(object, str)

    def __init__(self, src: str, st: dict):
        super().__init__()
        self.src, self.st = src, st

    def run(self):
        from datetime import datetime, timedelta
        try:
            be = make_backend(self.src, self.st)
            now = datetime.now()
            self.finished_list.emit(be.list_calendars(now, now + timedelta(days=self.st["days_ahead"])), "")
        except Exception as e:  # noqa: BLE001
            log.error("Listing %s calendars failed: %s", self.src, type(e).__name__)
            self.finished_list.emit([], WEB_SOURCES[self.src].explain_error(e))


class UpdateCheckWorker(QThread):
    finished_check = Signal(object, str)        # Release or None, error

    def run(self):
        try:
            self.finished_check.emit(updater.latest(), "")
        except Exception as e:  # noqa: BLE001
            log.warning("Update check failed: %s", type(e).__name__)
            self.finished_check.emit(None, str(e) if isinstance(e, updater.UpdateError) else type(e).__name__)


class UpdateDownloadWorker(QThread):
    progress = Signal(int, int)
    finished_download = Signal(str, str)        # installer path, error

    def __init__(self, rel):
        super().__init__()
        self.rel = rel
        self.cancelled = False

    def run(self):
        try:
            path = updater.download(self.rel, progress=self._progress)
            self.finished_download.emit(str(path), "")
        except Exception as e:  # noqa: BLE001
            log.warning("Update download failed: %s", type(e).__name__)
            self.finished_download.emit("", str(e) if isinstance(e, updater.UpdateError) else
                                        _("The download failed ({error}).").format(error=type(e).__name__))

    def _progress(self, done: int, total: int) -> bool:
        self.progress.emit(min(done, 2**31 - 1), min(total, 2**31 - 1))
        return not self.cancelled


class MicrosoftSignInWorker(QThread):
    finished_sign_in = Signal(object, str)

    def __init__(self, client_id: str):
        super().__init__()
        self.client_id = client_id
        self.stop = __import__("threading").Event()

    def run(self):
        import webbrowser
        try:
            got = msync.sign_in(self.client_id, webbrowser.open, stop=self.stop)
            self.finished_sign_in.emit(got, "")
        except Exception as e:  # noqa: BLE001
            log.error("Microsoft sign-in failed: %s", type(e).__name__)
            self.finished_sign_in.emit(None, msync.explain_error(e))


class GoogleCalendarsWorker(QThread):
    """Lists the Google calendars (with upcoming counts) for the settings window."""
    finished_list = Signal(object, str)

    def __init__(self, st: dict):
        super().__init__()
        self.st = st

    def run(self):
        from datetime import datetime, timedelta
        try:
            be = gsync.GoogleBackend(self.st)
            now = datetime.now()
            self.finished_list.emit(be.list_calendars(now, now + timedelta(days=self.st["days_ahead"])), "")
        except Exception as e:  # noqa: BLE001
            log.error("Listing Google calendars failed: %s", type(e).__name__)
            self.finished_list.emit([], gsync.explain_error(e))


class GoogleSignInWorker(QThread):
    finished_sign_in = Signal(object, str)

    def __init__(self, client_id: str, client_secret: str):
        super().__init__()
        self.client_id, self.client_secret = client_id, client_secret
        self.stop = __import__("threading").Event()

    def run(self):
        import webbrowser
        try:
            got = gsync.sign_in(self.client_id, self.client_secret, webbrowser.open, stop=self.stop)
            self.finished_sign_in.emit(got, "")
        except Exception as e:  # noqa: BLE001
            log.error("Google sign-in failed: %s", type(e).__name__)
            self.finished_sign_in.emit(None, gsync.explain_error(e))


CALENDAR_SOURCES = ("outlook", "google", "microsoft", "ics")
WEB_SOURCES = {"google": gsync, "microsoft": msync, "ics": isync}


def calendar_source(settings: Optional[dict] = None) -> str:
    """Which calendar to sync with: the 'calendar_source' setting (tray > Calendar sync). The
    environment variable is only for tests and dev runs (Keep Engine 1.x had a separate exe)."""
    env = (os.environ.get("UNDERLAY_CALENDAR") or os.environ.get("KEEPENGINE_CALENDAR") or "").lower()
    if env in CALENDAR_SOURCES:
        return env
    v = (settings or {}).get("calendar_source")
    return v if v in CALENDAR_SOURCES else "outlook"


def settings_after_migration(settings: dict, mig: Optional["migrate.Migration"]) -> list[str]:
    """Fill in what the Keep Engine exe used to decide, for settings never chosen by hand.
    Returns the names of the settings it set."""
    done = []
    if "calendar_source" not in settings:
        g = gsync.settings_of(settings)
        google_in_use = bool(g["enabled"] and gsync.is_signed_in(g))
        settings["calendar_source"] = "google" if (google_in_use or (mig and mig.calendar == "google")) \
            else "outlook"
        done.append("calendar_source")
    if mig and mig.lang and "language" not in settings:
        settings["language"] = mig.lang
        done.append("language")
    return done


SAVE_DELAY_MS = 700
LAYER_TICK_MS = 250
REASSERT_EVERY_TICKS = 12          # ~3 s: recovers from Explorer/Wallpaper Engine restarts, sleep
POSITION_CHECK_TICKS = 40          # ~10 s: put notes back if Windows moved them on its own
RESTORE_DELAYS_MS = (1500, 5000)   # after monitors change: once things settle, and once more later
NOTE_W, NOTE_H, GAP = 250, 230, 18


# ---------------------------------------------------------------- logging

def setup_logging() -> None:
    """Errors only. Messages never contain note contents; tracebacks are reduced
    to file/line/function so no data from exception messages ends up on disk."""
    handler = logging.handlers.RotatingFileHandler(paths.log_file(), maxBytes=512_000, backupCount=2,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.WARNING)
    root.addHandler(handler)

    def hook(exc_type, exc, tb):
        frames = "; ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_tb(tb))
        log.error("Unhandled %s at %s", exc_type.__name__, frames)

    sys.excepthook = hook


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        s = size / 32
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#00000030"))
        p.drawRoundedRect(QRect(int(4 * s), int(5 * s), int(25 * s), int(25 * s)), 4 * s, 4 * s)
        p.setBrush(QColor("#fbd75b"))
        p.drawRoundedRect(QRect(int(3 * s), int(3 * s), int(25 * s), int(25 * s)), 4 * s, 4 * s)
        p.setBrush(QColor("#f2c12e"))
        p.drawRoundedRect(QRect(int(3 * s), int(3 * s), int(25 * s), int(7 * s)), 4 * s, 4 * s)
        p.setBrush(QColor("#00000055"))
        for i, w in enumerate((17, 13, 15)):
            p.drawRoundedRect(QRect(int(7 * s), int((14 + i * 4.5) * s), int(w * s), max(1, int(2 * s))), s, s)
        p.end()
        icon.addPixmap(pm)
    return icon


class Controller:
    def __init__(self, app: QApplication, migration: Optional["migrate.Migration"] = None):
        self.app = app
        self.migration = migration
        self.store = Store()
        self.windows: dict[str, NoteWindow] = {}
        self.library: Optional[LibraryWindow] = None
        self.keep_bottom = True         # False while Show Desktop is active
        self._ticks = 0
        self._peek_until = 0.0
        self._save_failed = False
        self._backup_failed = False
        self._image_viewers: list = []
        self.appearance = None
        self.outlook_dialog = None
        self.google_dialog = None
        self.web_dialog = None            # Microsoft or calendar link settings
        self._update: Optional[updater.Release] = None      # a newer release, once found
        self._update_worker = None
        self._download_worker = None
        self._update_manual = False
        self._progress = None
        self.cal_source = calendar_source()
        self.quitting = False
        self.player = sounds.Player()
        self.alerts: dict = {}
        self.sync_worker: Optional[SyncWorker] = None
        self._sync_pending = False
        self._sync_manual = False
        self._last_closed_sync = 0.0     # when an automatic sync last had to start a closed Outlook
        self._reminder_ticks = 0
        self._translator = None

        self.save_timer = QTimer(singleShot=True, interval=SAVE_DELAY_MS)
        self.save_timer.timeout.connect(self.save_now)
        self.retry_timer = QTimer(singleShot=True, interval=10_000)
        self.retry_timer.timeout.connect(self.save_now)
        self.lib_timer = QTimer(singleShot=True, interval=500)
        self.lib_timer.timeout.connect(self._do_refresh_library)
        self.layer_timer = QTimer(interval=LAYER_TICK_MS)
        self.layer_timer.timeout.connect(self._layer_tick)
        self.reminder_timer = QTimer(interval=REMINDER_TICK_MS)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.loop_stop_timer = QTimer(singleShot=True, interval=120_000)
        self.loop_stop_timer.timeout.connect(self.player.stop)
        self.update_timer = QTimer(interval=UPDATE_TICK_MS)
        self.update_timer.timeout.connect(lambda: self.check_updates())
        self.sync_timer = QTimer(interval=SYNC_EVERY_MS)
        self.sync_timer.timeout.connect(lambda: self.sync_calendar(auto=True))
        self.sync_soon_timer = QTimer(singleShot=True, interval=5000)
        self.sync_soon_timer.timeout.connect(self.sync_calendar)
        self.backup_timer = QTimer(interval=BACKUP_CHECK_MS)
        self.backup_timer.timeout.connect(self.auto_backup)
        theme.load_fonts()
        self.bible_timer = QTimer(interval=BIBLE_TICK_MS)
        self.bible_timer.timeout.connect(self.check_bible)
        self.bible_dialog = None
        self.restore_timer = QTimer(singleShot=True, interval=RESTORE_DELAYS_MS[0])
        self.restore_timer.timeout.connect(self._restore_after_screens)
        self.restore_again_timer = QTimer(singleShot=True, interval=RESTORE_DELAYS_MS[1])
        self.restore_again_timer.timeout.connect(self._restore_after_screens)

        self.icon = app_icon()
        app.setWindowIcon(self.icon)
        self.tray = QSystemTrayIcon(self.icon)
        self.tray.setToolTip(APP_NAME)
        self.tray.activated.connect(self._tray_activated)

    # ---------------------------------------------------------- startup
    def start(self) -> bool:
        fresh = not self.store.path.exists()      # a new PC: nothing saved yet
        try:
            self.store.load()
        except StorageError as e:
            i18n.set_language(i18n.default_setting())
            QMessageBox.critical(None, APP_NAME,
                                 _("{error}\n\nNothing was changed. Your notes file is here:\n{path}\n\n"
                                   "Backups are in the 'backups' folder next to it.").format(error=e,
                                                                                           path=self.store.path))
            return False
        moved = self.migration is not None and self.migration.copied
        if settings_after_migration(self.store.settings, self.migration):
            self.schedule_save()
        if moved and "language" not in self.store.settings:
            self._ask_language_once()
        setup = self._run_setup() if self._setup_wanted(fresh, moved) else None
        self.cal_source = calendar_source(self.store.settings)
        self.apply_language()
        new_look = theme.adopt_lamplight(self.store.settings)
        self.store.settings["look"] = theme.normalize_look(self.store.settings.get("look"), self.store.settings)
        for old in ("opacity", "font_size"):
            self.store.settings.pop(old, None)
        if setup is not None:
            if setup.examples:
                self._example_notes()
        elif not self.store.notes:
            self._welcome_note()
        if new_look:
            self._restyle_story()
            self.schedule_save()
            QTimer.singleShot(4500, lambda: self.notify(
                _("Your notes have a new look: Lamplight. Rather have the old one? Choose Appearance in the tray menu, "
                  "then 'Put my old look back'.")))
        self._build_tray_menu()
        self.tray.show()
        if setup is not None and setup.calendar in WEB_SOURCES:
            QTimer.singleShot(1200, self.show_calendar_dialog)      # sign in / paste the link now
        for n in self.store.notes.values():
            if n.on_desktop:
                self._open_window(n)
        self._fix_offscreen()
        self.layer_timer.start()
        for sig in (QGuiApplication.instance().screenAdded, QGuiApplication.instance().screenRemoved,
                    QGuiApplication.instance().primaryScreenChanged):
            sig.connect(self.screens_changed)
        self._watch_screens()
        self.app.aboutToQuit.connect(self._on_quit)
        # Windows shutdown / log off: let the notes close and save first
        self.app.commitDataRequest.connect(lambda _mgr: self._prepare_quit())
        self.store.remove_unused_images()
        osync.cleanup_old_outlook_notes(self.store)
        self.reminder_timer.start()
        QTimer.singleShot(1500, lambda: self.check_reminders(startup=True))
        if self.calendar_settings()["enabled"]:
            QTimer.singleShot(8000, lambda: self.sync_calendar(auto=True))
            self.sync_timer.start()
        self.backup_timer.start()
        QTimer.singleShot(BACKUP_FIRST_MS, self.auto_backup)
        self.bible_timer.start()
        QTimer.singleShot(2500, lambda: self.check_bible(startup=True))
        if getattr(sys, "frozen", False):          # only the real app looks for updates by itself
            self.update_timer.start()
            QTimer.singleShot(UPDATE_FIRST_MS, lambda: self.check_updates())
        if not dpapi.ENCRYPTION_AVAILABLE:
            log.warning("Running without DPAPI encryption (not Windows): development mode")
        if moved:
            QTimer.singleShot(3000, lambda: self.notify(
                _("Keep Engine is now called {app}. All your notes and settings came along.").format(app=APP_NAME)))
        return True

    def _ask_language_once(self):
        """After moving over from Keep Engine, when it isn't clear which language the old exe
        showed (its Dutch build gave Dutch on any Windows) and Windows itself isn't Dutch."""
        if i18n.resolve("auto") == "nl":
            return
        box = QMessageBox(QMessageBox.Question, APP_NAME, "Choose your language\nKies uw taal")
        en = box.addButton("English", QMessageBox.AcceptRole)
        nl = box.addButton("Nederlands", QMessageBox.AcceptRole)
        box.setDefaultButton(en)
        box.exec()
        self.store.settings["language"] = "nl" if box.clickedButton() is nl else "en"
        self.schedule_save()

    @staticmethod
    def _setup_wanted(fresh: bool, moved: bool) -> bool:
        """The first-start setup: on a new PC only (people coming from Keep Engine already have
        everything set up). Never in tests or dev runs with their own folder, unless asked for."""
        if os.environ.get("UNDERLAY_SETUP") == "1":
            return True
        return fresh and not moved and not paths.home_override()

    def _run_setup(self):
        from .setup_ui import SetupDialog
        dlg = SetupDialog(self)
        dlg.exec()
        ch = dlg.choice
        st = self.store.settings
        st["language"] = ch.language
        st["calendar_source"] = ch.calendar if ch.calendar in CALENDAR_SOURCES else "outlook"
        if ch.calendar == "outlook":
            st.setdefault("outlook", {})["enabled"] = True       # nothing to sign in to: on right away
        if ch.bible:
            st["bible"] = bible.normalize({"enabled": True}, default_enabled=False)
        if autostart.AVAILABLE:
            try:
                autostart.set_enabled(ch.autostart)
            except OSError as e:
                log.error("Start with Windows couldn't be set: %s", type(e).__name__)
        st["setup_done"] = True
        self.schedule_save()
        return ch

    def show_tips(self):
        from .setup_ui import TipsDialog
        self._tips = TipsDialog()
        self._tips.show()
        self._tips.raise_()
        self._tips.activateWindow()

    def _example_notes(self):
        """Two notes that show what's what, top right of the main screen."""
        scr = QGuiApplication.primaryScreen().availableGeometry()
        x = scr.right() - NOTE_W - 60
        welcome = Note(title=_("Welcome to Underlay Notes"), color="YELLOW",
                       text=_("This note lives on your desktop, under your windows.\n\n"
                              "Type anywhere in it. Drag the top bar to move it, the corner to resize it.\n\n"
                              "Right-click the yellow icon next to the clock for everything else."),
                       geometry=Geometry(x, scr.top() + 60, NOTE_W + 30, NOTE_H + 20))
        todo = Note(title=_("Things to try"), color="GREEN", is_checklist=True,
                    checklist=[ChecklistItem(_("Change my colour with the dot at the top")),
                               ChecklistItem(_("Set a reminder with the clock")),
                               ChecklistItem(_("Make a new note with +")),
                               ChecklistItem(_("Press Windows key + D to see all notes")),
                               ChecklistItem(_("Tick this list off"))],
                    geometry=Geometry(x, scr.top() + 60 + NOTE_H + 20 + GAP, NOTE_W + 30, NOTE_H + 40))
        for n in (welcome, todo):
            self.store.notes[n.id] = n
        self.schedule_save()

    def _welcome_note(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        n = Note(title=_("Welcome to Underlay Notes"), color="YELLOW",
                 text=_("Type here. Drag the top bar to move, the corner to resize.\n\n"
                        "Use ⋯ on a note for colours and reminders. Right-click the tray icon for all notes, "
                        "appearance, Outlook sync and importing your Google Keep export."),
                 geometry=Geometry(scr.right() - NOTE_W - 60, scr.top() + 60, NOTE_W + 30, NOTE_H + 20))
        self.store.notes[n.id] = n
        self.schedule_save()

    # ---------------------------------------------------------- tray
    def _build_tray_menu(self):
        m = QMenu()
        m.addAction(_("New note"), self.new_note)
        m.addAction(_("All notes…"), self.show_library)
        m.addAction(_("Getting started…"), self.show_tips)
        self.update_action = m.addAction("", self.show_update)
        self.update_action.setVisible(False)
        self._upcoming_menu = m.addMenu(_("Upcoming reminders"))
        self._upcoming_menu.aboutToShow.connect(self._fill_upcoming)
        m.addSeparator()
        m.addAction(_("Appearance…"), self.show_appearance)
        lang = m.addMenu(_("Language"))
        for code, label in (("auto", _("Automatic (follow Windows)")), ("en", "English"), ("nl", "Nederlands"),
                            ("fr", "Français"), ("de", "Deutsch")):
            a = lang.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.store.settings.get("language", i18n.default_setting()) == code)
            a.triggered.connect(lambda _c=False, c=code: self.change_language(c))
        m.addAction(_("Bring notes back on screen"), self._gather_notes)
        self.lock_action = QAction(_("Lock note positions"), m, checkable=True)
        self.lock_action.triggered.connect(self.set_locked)
        m.addAction(self.lock_action)
        self.snap_action = QAction(_("Snap to other notes and screen edges"), m, checkable=True)
        self.snap_action.triggered.connect(lambda on: self.set_snap(enabled=bool(on)))
        m.addAction(self.snap_action)
        m.addSeparator()
        ol = m.addMenu(_("Calendar sync"))
        self._cal_actions = {}
        for src, label in (("outlook", _("Outlook (the Office program)")), ("google", _("Google Calendar")),
                           ("microsoft", _("Outlook.com / Microsoft 365")),
                           ("ics", _("Proton or another calendar link (view only)"))):
            a = ol.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.cal_source == src)
            a.triggered.connect(lambda _c=False, s=src: self.set_calendar_source(s))
            self._cal_actions[src] = a
        ol.addSeparator()
        if self.cal_source == "google":
            self.outlook_toggle = QAction(_("Sync with Google Calendar"), ol, checkable=True)
            self.outlook_toggle.triggered.connect(self._toggle_google)
            ol.addAction(self.outlook_toggle)
            ol.addAction(_("Sync now"), lambda: self.sync_calendar(manual=True))
            ol.addAction(_("Google Calendar settings…"), self.show_calendar_dialog)
        elif self.cal_source in WEB_SOURCES:
            self.outlook_toggle = QAction(_("Sync with {calendar}").format(calendar=self.calendar_label()), ol,
                                          checkable=True)
            self.outlook_toggle.triggered.connect(lambda on, s=self.cal_source: self._toggle_web(s, on))
            ol.addAction(self.outlook_toggle)
            ol.addAction(_("Sync now"), lambda: self.sync_calendar(manual=True))
            ol.addAction(_("Calendar settings…"), self.show_calendar_dialog)
        else:
            self.outlook_toggle = QAction(_("Sync with Outlook"), ol, checkable=True)
            self.outlook_toggle.triggered.connect(lambda on: self.set_outlook_settings(enabled=on))
            ol.addAction(self.outlook_toggle)
            ol.addAction(_("Sync now"), lambda: self.sync_outlook(manual=True))
            ol.addAction(_("Outlook settings…"), self.show_outlook_dialog)
        self.outlook_status_action = ol.addAction("")
        self.outlook_status_action.setEnabled(False)
        m.addAction(_("Import from Google Keep…"), self.start_import)
        bm = m.addMenu(_("Backup"))
        bm.addAction(_("Back up now"), lambda: self.make_backup(manual=True))
        bm.addAction(_("Restore backup…"), self.restore_backup)
        bm.addSeparator()
        self.backup_toggle = QAction(_("Automatic daily backup"), bm, checkable=True)
        self.backup_toggle.triggered.connect(lambda on: self.set_backup_settings(enabled=bool(on)))
        bm.addAction(self.backup_toggle)
        bm.addAction(_("Choose backup folder…"), self.choose_backup_folder)
        bm.addAction(_("Open backup folder"), self.open_backup_folder)
        self.backup_status_action = bm.addAction("")
        self.backup_status_action.setEnabled(False)
        um = m.addMenu(_("Updates"))
        um.addAction(_("Check for updates now"), lambda: self.check_updates(manual=True))
        self.update_auto_action = QAction(_("Check for updates automatically"), um, checkable=True)
        self.update_auto_action.triggered.connect(lambda on: self.set_update_settings(auto=bool(on)))
        um.addAction(self.update_auto_action)
        um.addAction(_("Version {v}").format(v=__version__)).setEnabled(False)
        bb = m.addMenu(_("Bible story"))
        self.bible_toggle = QAction(_("Bible story 3 times a day"), bb, checkable=True)
        self.bible_toggle.triggered.connect(self.set_bible_enabled)
        bb.addAction(self.bible_toggle)
        bb.addAction(_("Show the story"), self.show_bible)
        bb.addAction(_("Another story"), self.another_bible_story)
        bb.addAction(_("Times and notification…"), self.show_bible_dialog)
        self.bible_status_action = bb.addAction("")
        self.bible_status_action.setEnabled(False)
        m.addSeparator()
        if autostart.AVAILABLE:
            self.autostart_action = QAction(_("Start with Windows"), m, checkable=True)
            self.autostart_action.triggered.connect(self._toggle_autostart)
            m.addAction(self.autostart_action)
        m.addAction(_("Open data folder"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.data_dir()))))
        m.addAction(_("About {app}").format(app=APP_NAME), self._about)
        m.addSeparator()
        m.addAction(_("Quit"), self.quit_app)
        m.aboutToShow.connect(self._sync_tray_menu)
        self.tray.setContextMenu(m)
        self._tray_menu = m

    def _sync_tray_menu(self):
        if autostart.AVAILABLE:
            self.autostart_action.setChecked(autostart.is_enabled())
        self.outlook_toggle.setChecked(self.calendar_settings()["enabled"])
        for src, a in self._cal_actions.items():
            a.setChecked(src == self.cal_source)
        self.outlook_status_action.setText(self.calendar_status_text())
        self.lock_action.setChecked(self.locked)
        self.snap_action.setChecked(self.snap["enabled"])
        bs = self.backup_settings()
        self.backup_toggle.setChecked(bs["enabled"])
        self.backup_status_action.setText(self.backup_status_text())
        self.bible_toggle.setChecked(self.bible_settings()["enabled"])
        self.update_auto_action.setChecked(self.update_settings()["auto"])
        self._show_update_action()
        self.bible_status_action.setText(self.bible_status_text())

    def _fill_upcoming(self):
        m = self._upcoming_menu
        m.clear()
        items = sorted(((reminders.alert_ts(n.reminder), n) for n in self.store.notes.values()
                        if n.reminder and not n.reminder.done), key=lambda t: t[0])[:10]
        if not items:
            a = m.addAction(_("No reminders"))
            a.setEnabled(False)
        for _ts, n in items:
            title = n.display_title()
            label = f"{reminders.describe(n.reminder, with_repeat=False)}  ·  {title[:40]}"
            m.addAction(label.replace("&", "&&"), lambda nid=n.id: self.show_note(nid, focus=True))

    # ---------------------------------------------------------- language
    def apply_language(self):
        code = i18n.set_language(self.store.settings.get("language", i18n.default_setting()))
        if self._translator is not None:
            self.app.removeTranslator(self._translator)
            self._translator = None
        if code != "en":   # Qt's own buttons and dialogs (Yes/No, file dialog, calendar)
            t = QTranslator()
            if t.load(i18n.locale(), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
                self.app.installTranslator(t)
                self._translator = t

    def change_language(self, code: str):
        if self.store.settings.get("language", i18n.default_setting()) == code:
            return
        self.store.settings["language"] = code
        self.save_now()
        ans = QMessageBox.question(None, APP_NAME, _("Restart Underlay Notes now to switch the language?"),
                                   QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if ans == QMessageBox.Yes:
            self.restart()

    def set_calendar_source(self, src: str):
        # (a cancelled switch leaves a tick on the clicked item until the menu opens again:
        # _sync_tray_menu puts the ticks right every time it opens)
        if src not in CALENDAR_SOURCES or src == self.cal_source:
            return
        if self.sync_worker is not None:
            QMessageBox.information(None, APP_NAME, _("A sync is running. Try again in a moment."))
            return
        ans = QMessageBox.question(None, APP_NAME, _(
            "Sync with {calendar} instead?\n\n{app} restarts to switch. Notes that came from the other "
            "calendar stay as they are, and switching back later picks up where it left off.").format(
            calendar=self.calendar_label(src) if src != "outlook" else "Outlook", app=APP_NAME),
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Yes)
        if ans != QMessageBox.Yes:
            return
        self.store.settings["calendar_source"] = src
        self.save_now()
        self.restart()

    def restart(self):
        if getattr(sys, "frozen", False):
            prog, args = sys.executable, []
        else:
            prog, args = sys.executable, [str(Path(__file__).resolve().parent.parent / "run.py")]
        lock = getattr(self.app, "_lock", None)
        self.quit_app()
        if lock is not None:
            lock.unlock()
        # the new copy must unpack its own files, not use this one's folder (see updater.fresh_start_env)
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        QProcess.startDetached(prog, args)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_library()

    def _toggle_autostart(self, on: bool):
        try:
            autostart.set_enabled(on)
        except OSError as e:
            log.error("Autostart change failed: %s", type(e).__name__)
            self.notify(_("Could not change 'Start with Windows'."), error=True)

    def _about(self):
        enc = _("encrypted with Windows DPAPI (only your Windows account can read them)") \
            if dpapi.ENCRYPTION_AVAILABLE else _("NOT encrypted (development mode, not Windows)")
        QMessageBox.information(None, APP_NAME,
                                _("{app} {version}\n\nNo account needed and no telemetry. Your notes stay on this "
                                  "PC. It only goes online for what you switch on: calendar sync with Google or "
                                  "Microsoft, a calendar link, and looking for updates (GitHub). Classic Outlook "
                                  "sync talks only to the Outlook program on this PC.\nNotes are {enc}.\n\n"
                                  "Data folder:\n{folder}").format(
                                    app=APP_NAME, version=__version__, enc=enc, folder=paths.data_dir()))

    def notify(self, text: str, error: bool = False):
        icon = QSystemTrayIcon.Warning if error else QSystemTrayIcon.Information
        if self.tray.isVisible() and QSystemTrayIcon.supportsMessages():
            self.tray.showMessage(APP_NAME, text, icon, 6000)

    @property
    def look(self) -> dict:
        lk = self.store.settings.get("look")
        if lk is None:
            lk = self.store.settings["look"] = theme.normalize_look(None)
        return lk

    @property
    def locked(self) -> bool:
        return bool(self.store.settings.get("lock_positions", False))

    def set_locked(self, on: bool):
        self.store.settings["lock_positions"] = bool(on)
        for w in self.windows.values():
            w.apply_lock()
        if on:
            self._restore_positions()     # snap anything Windows moved back before locking
        self.schedule_save()

    @property
    def snap(self) -> dict:
        return snapping.normalize(self.store.settings.get("snap"))

    def set_snap(self, **changes):
        s = self.snap
        s.update(changes)
        self.store.settings["snap"] = snapping.normalize(s)
        self.schedule_save()

    def snap_targets(self, exclude: NoteWindow) -> list[tuple[int, int, int, int]]:
        """The other notes on the desktop, as rectangles a dragged note can line up with."""
        return [w.card_rect().getRect() for w in self.windows.values() if w is not exclude and w.isVisible()]

    def snap_areas(self) -> list[tuple[int, int, int, int]]:
        """Each screen without its taskbar."""
        return [s.availableGeometry().getRect() for s in QGuiApplication.screens()]

    def set_look(self, look: dict):
        was = self.look["theme"]
        self.store.settings["look"] = theme.normalize_look(look)
        if (was == "lamplight") != (self.look["theme"] == "lamplight"):
            self._restyle_story()
        for w in self.windows.values():
            w.apply_style()
        self.schedule_save()

    def show_appearance(self):
        from .appearance import AppearanceDialog
        if self.appearance is None:
            self.appearance = AppearanceDialog(self)
        self.appearance.load()
        self.appearance.show()
        self.appearance.raise_()
        self.appearance.activateWindow()

    # ---------------------------------------------------------- windows
    def _open_window(self, note: Note) -> NoteWindow:
        w = self.windows.get(note.id)
        if w is None:
            w = NoteWindow(note, self)
            w.changed.connect(self._note_changed)
            w.geometry_changed.connect(lambda _id: self.schedule_save())
            w.view_changed.connect(lambda _id: self.schedule_save())
            self.windows[note.id] = w
        w.show()
        return w

    def _close_window(self, note_id: str):
        w = self.windows.pop(note_id, None)
        if w is not None:
            w.flush_view()
            w.allow_close = True
            w.close()

    def _note_changed(self, _note_id: str):
        self.schedule_save()
        self._refresh_library()

    def new_note(self, near: Optional[NoteWindow] = None):
        if near is not None:
            r = near.card_rect()
            geo = Geometry(r.x() + 30, r.y() + 30, NOTE_W, NOTE_H)
        else:
            geo = self._free_slot()
        n = Note(geometry=geo)
        self.store.notes[n.id] = n
        w = self._open_window(n)
        self._ensure_on_screen(w)
        w.position_set_by_user()
        w.activateWindow()
        w.text_edit.setFocus()
        self.schedule_save()
        self._refresh_library()

    def show_note(self, note_id: str, focus: bool = False):
        n = self.store.notes.get(note_id)
        if not n:
            return
        if not n.on_desktop:
            n.on_desktop = True
            if self._overlaps_any(QRect(n.geometry.x, n.geometry.y, n.geometry.w, n.geometry.h), exclude=n.id):
                n.geometry = self._free_slot(n.geometry.w, n.geometry.h)
            self.schedule_save()
        w = self._open_window(n)
        self._ensure_on_screen(w)
        if focus:
            # briefly lift it so the user can find it, then back to the desktop layer
            self.keep_bottom = False
            self._peek_until = time.monotonic() + 1.5
            winlayer.lift_over_desktop(int(w.winId()))
            w.activateWindow()
            QTimer.singleShot(1600, self._end_peek)
        self._refresh_library()

    def _end_peek(self):
        self._peek_until = 0.0
        self.keep_bottom = True
        self.reassert_layer(force_bottom=True)

    def hide_note(self, note_id: str):
        n = self.store.notes.get(note_id)
        if n:
            n.on_desktop = False
            self._close_window(note_id)
            self.schedule_save()
            self._refresh_library()

    def delete_note(self, note_id: str, ask: bool = True):
        self.delete_notes([note_id], ask=ask)

    def delete_notes(self, ids: list[str], ask: bool = True):
        ids = [i for i in ids if i in self.store.notes]
        if not ids:
            return
        if ask:
            what = f'"{self.store.notes[ids[0]].display_title()}"' if len(ids) == 1 \
                else _("{n} notes").format(n=len(ids))
            box = QMessageBox(QMessageBox.Question, APP_NAME,
                              _("Delete {what}?\n\nRecent backups still contain it.").format(what=what),
                              QMessageBox.Yes | QMessageBox.Cancel)
            box.setTextFormat(Qt.PlainText)
            if box.exec() != QMessageBox.Yes:
                return
        linked = [self.store.notes[i] for i in ids if self.linked_here(self.store.notes[i])]
        if linked:
            also = self._ask_delete_in_calendar(len(linked))
            if also is None:
                return
            for n in linked:
                self._tombstone(n, "delete" if also else "ignore")
        for i in ids:
            self._close_alert(i)
            self._close_window(i)
            self.store.notes.pop(i, None)
        self.schedule_save()
        self._refresh_library()
        if linked:
            self.sync_soon_timer.start()

    def show_library(self):
        if self.library is None:
            self.library = LibraryWindow(self)
        self.library.refresh()
        self.library.show()
        self.library.raise_()
        self.library.activateWindow()

    def _refresh_library(self):
        self.lib_timer.start()

    def _do_refresh_library(self):
        if self.library and self.library.isVisible():
            self.library.refresh()

    def show_image(self, pm: QPixmap):
        v = QScrollArea()
        v.setWindowTitle("Image")
        lbl = QLabel()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        if pm.width() > scr.width() * 0.8 or pm.height() > scr.height() * 0.8:
            pm = pm.scaled(int(scr.width() * 0.8), int(scr.height() * 0.8), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        lbl.setPixmap(pm)
        v.setWidget(lbl)
        v.resize(pm.width() + 4, pm.height() + 4)
        v.setAttribute(Qt.WA_DeleteOnClose)
        v.show()
        self._image_viewers = [x for x in self._image_viewers if x.isVisible()] + [v]

    # ---------------------------------------------------------- layout helpers
    def _overlaps_any(self, r: QRect, exclude: str = "") -> bool:
        for nid, w in self.windows.items():
            if nid != exclude and w.card_rect().adjusted(-GAP // 2, -GAP // 2, GAP // 2, GAP // 2).intersects(r):
                return True
        return False

    def _free_slot(self, w: int = NOTE_W, h: int = NOTE_H, taken: Optional[list[QRect]] = None) -> Geometry:
        scr = QGuiApplication.primaryScreen().availableGeometry()
        taken = taken or []
        y = scr.top() + 40
        while y + h <= scr.bottom() - 20:
            x = scr.left() + 40
            while x + w <= scr.right() - 20:
                r = QRect(x, y, w, h)
                if not self._overlaps_any(r) and not any(t.intersects(r) for t in taken):
                    return Geometry(x, y, w, h)
                x += w + GAP
            y += h + GAP
        return Geometry(scr.center().x() - w // 2, scr.center().y() - h // 2, w, h)

    @staticmethod
    def _visible(r: QRect, screens: Optional[list[QRect]] = None) -> bool:
        """Visible enough if the header area is on some screen."""
        if screens is None:
            screens = [s.availableGeometry() for s in QGuiApplication.screens()]
        head = QRect(r.x() + 20, r.y(), max(40, r.width() - 40), 30)
        return any(s.intersects(head) and s.intersected(head).width() >= 40 for s in screens)

    def _ensure_on_screen(self, w: NoteWindow):
        """Pull a note onto the main screen if it can't be seen. This is a temporary spot:
        it isn't saved, so the note goes home when its monitor comes back."""
        r = w.card_rect()
        if self._visible(r):
            return
        scr = QGuiApplication.primaryScreen().availableGeometry()
        x = min(max(r.x(), scr.left() + 20), scr.right() - r.width() - 20)
        y = min(max(r.y(), scr.top() + 20), scr.bottom() - r.height() - 20)
        w.move_card_to(x, y)

    def _fix_offscreen(self):
        for w in self.windows.values():
            self._ensure_on_screen(w)

    def _restore_positions(self) -> int:
        """Put every note back where the user last put it, if that spot is on a screen now.
        Notes whose monitor is missing wait on the main screen. Returns how many moved."""
        screens = [s.geometry() for s in QGuiApplication.screens()]
        moved = 0
        for w in self.windows.values():
            if w.user_moving or not w.isVisible():
                continue
            want, now = w.saved_rect(), w.card_rect()
            if self._visible(want, screens):
                if any(abs(a - b) > 2 for a, b in zip(want.getRect(), now.getRect())):
                    w.place_card(want)
                    moved += 1
            else:
                self._ensure_on_screen(w)
        return moved

    def _watch_screens(self):
        for scr in QGuiApplication.screens():
            if scr.property("keepengine_watched"):
                continue
            scr.setProperty("keepengine_watched", True)
            scr.availableGeometryChanged.connect(self.screens_changed)
            scr.geometryChanged.connect(self.screens_changed)

    def screens_changed(self, *_):
        """A monitor slept, woke, was plugged in or the taskbar moved. Windows shuffles
        windows around while that happens; wait for it to settle, then put notes back."""
        self._watch_screens()
        self.restore_timer.start()          # restarts while changes keep coming
        self.restore_again_timer.start()    # Windows sometimes moves windows a few seconds later

    def _restore_after_screens(self):
        self._restore_positions()
        self.reassert_layer(force_bottom=True)

    def _gather_notes(self):
        taken: list[QRect] = []
        windows = list(self.windows.values())
        for w in windows:   # temporarily ignore existing positions
            w.hide()
        saved = self.windows
        self.windows = {}
        for w in windows:
            r = w.card_rect()
            g = self._free_slot(r.width(), r.height(), taken)
            taken.append(QRect(g.x, g.y, g.w, g.h))
            w.move_card_to(g.x, g.y, save=True)
        self.windows = saved
        for w in windows:
            w.show()
        self.schedule_save()

    # ---------------------------------------------------------- desktop layer
    def reassert_layer(self, force_bottom: bool = False):
        for w in self.windows.values():
            if not w.isVisible():
                continue
            hwnd = int(w.winId())
            if self.keep_bottom or force_bottom:
                winlayer.push_to_bottom(hwnd)
            else:
                winlayer.lift_over_desktop(hwnd)

    def _layer_tick(self):
        self._ticks += 1
        if time.monotonic() < self._peek_until:
            return
        try:
            hwnds = frozenset(int(w.winId()) for w in self.windows.values() if w.isVisible())
            showing = winlayer.desktop_is_showing(hwnds)
        except Exception as e:  # noqa: BLE001
            log.error("desktop check failed: %s", type(e).__name__)
            return
        if showing and self.keep_bottom:
            self.keep_bottom = False
            self.reassert_layer()
        elif not showing and not self.keep_bottom:
            self.keep_bottom = True
            self.reassert_layer()
        elif self.keep_bottom and self._ticks % REASSERT_EVERY_TICKS == 0:
            self.reassert_layer()
        if self._ticks % POSITION_CHECK_TICKS == 0 and winlayer.REPORTS_MOVES \
                and not self.restore_timer.isActive():
            self._restore_positions()
        if self._ticks % 20 == 0 and self.look["theme"] == "menu_auto":
            dark = theme.windows_uses_dark()      # follow Windows switching light/dark
            if dark != getattr(self, "_last_dark", dark):
                for w in self.windows.values():
                    w.apply_style()
            self._last_dark = dark

    # ---------------------------------------------------------- saving
    def schedule_save(self):
        self.save_timer.start()

    def save_now(self):
        self.save_timer.stop()
        try:
            self.store.save()
        except OSError as e:
            reason = _("the disk is full") if getattr(e, "errno", None) == 28 or \
                getattr(e, "winerror", None) in (112, 39) else _("the file could not be written")
            log.error("Saving failed: %s (errno=%s)", type(e).__name__, getattr(e, "errno", None))
            if not self._save_failed:
                self.notify(_("Saving notes failed because {reason}. Retrying every 10 seconds.").format(reason=reason),
                            error=True)
            self._save_failed = True
            self.retry_timer.start()
            return
        if self._save_failed:
            self._save_failed = False
            self.notify(_("Notes are being saved again."))

    def _prepare_quit(self):
        self.quitting = True
        self.layer_timer.stop()
        self.reminder_timer.stop()
        self.sync_timer.stop()
        osync.STOP.set()
        for dlg in (self.google_dialog, self.web_dialog):
            if dlg is not None:
                dlg.cancel_workers()
        self.backup_timer.stop()
        self.bible_timer.stop()
        self.update_timer.stop()
        self.player.stop()
        for w in list(self.alerts.values()):
            w.close()
        self.alerts.clear()
        if self.sync_worker is not None:
            self.sync_worker.wait(5000)
        for w in self.windows.values():
            w.flush_view()                    # a scroll position from the last second still counts
        if self.backup_settings()["enabled"]:
            self.make_backup(quiet=True)      # today's file gets the state you quit with
        self.save_now()

    def quit_app(self):
        self._prepare_quit()
        for w in list(self.windows.values()):
            w.allow_close = True
        self.tray.hide()
        self.app.quit()

    def _on_quit(self):
        self.quitting = True
        self.layer_timer.stop()
        self.save_now()

    # ---------------------------------------------------------- XML backups
    @staticmethod
    def default_backup_folder() -> str:
        test_home = paths.home_override()
        if test_home:                       # tests and dev runs: never the real desktop
            return str(Path(test_home) / "Archief")
        desk = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or str(Path.home() / "Desktop")
        return str(Path(desk) / "Archief")

    def backup_settings(self) -> dict:
        raw = self.store.settings.get("xml_backup")
        raw = raw if isinstance(raw, dict) else {}
        folder = raw.get("folder") if isinstance(raw.get("folder"), str) and raw.get("folder") \
            else self.default_backup_folder()
        enabled = raw.get("enabled")
        if not isinstance(enabled, bool):
            enabled = Path(folder).is_dir()     # on by itself on a PC that has the Archief folder
        last = raw.get("last") if isinstance(raw.get("last"), str) else ""
        return {"enabled": enabled, "folder": folder, "last": last}

    def set_backup_settings(self, **changes):
        s = self.backup_settings()
        s.update(changes)
        self.store.settings["xml_backup"] = s
        self.schedule_save()
        if changes.get("enabled"):
            QTimer.singleShot(0, self.auto_backup)

    def backup_status_text(self) -> str:
        s = self.backup_settings()
        if self._backup_failed:
            return _("Last backup failed, retrying")
        if s["last"]:
            return _("Last backup: {when}").format(when=s["last"].replace("T", " ")[:16])
        return _("No backup made yet")

    def auto_backup(self):
        s = self.backup_settings()
        if self.quitting or not s["enabled"]:
            return
        if s["last"][:10] == xml_backup.today() and not self._backup_failed:
            return
        self.make_backup()

    def make_backup(self, manual: bool = False, quiet: bool = False) -> Optional[Path]:
        """Write today's XML backup. manual: say so either way. quiet: never pop anything up."""
        s = self.backup_settings()
        try:
            path = xml_backup.write(Path(s["folder"]), list(self.store.notes.values()), self.store.settings,
                                    self.store.get_image, __version__)
        except xml_backup.BackupError as e:
            log.error("XML backup failed")
            if manual:
                box = QMessageBox(QMessageBox.Warning, APP_NAME,
                                  _("The backup could not be made.\n\n{error}\n\nYour notes themselves are fine.")
                                  .format(error=e))
                box.setTextFormat(Qt.PlainText)
                box.exec()
            elif not quiet and not self._backup_failed:
                self.notify(_("Backup failed: {error} Underlay Notes tries again later. Your notes themselves are "
                              "fine.").format(error=e), error=True)
            self._backup_failed = True
            return None
        was_failing = self._backup_failed
        self._backup_failed = False
        self.set_backup_settings(last=time.strftime("%Y-%m-%dT%H:%M"))
        if manual:
            self.notify(_("Backup saved: {file}").format(file=path.name))
        elif was_failing and not quiet:
            self.notify(_("Backups work again."))
        return path

    def choose_backup_folder(self):
        s = self.backup_settings()
        start = s["folder"] if Path(s["folder"]).is_dir() else str(Path.home())
        folder = QFileDialog.getExistingDirectory(None, _("Backup folder"), start)
        if folder:
            self._backup_failed = False
            self.store.settings.setdefault("xml_backup", {})
            self.store.settings["xml_backup"].update(folder=str(Path(folder)), enabled=True)
            self.schedule_save()
            self.make_backup(manual=True)     # straight away, so you see it land there

    def open_backup_folder(self):
        folder = self.backup_settings()["folder"]
        if not Path(folder).is_dir():
            self.notify(_("The folder {folder} does not exist.").format(folder=folder), error=True)
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def restore_backup(self, path: Optional[str] = None, ask: bool = True) -> bool:
        s = self.backup_settings()
        if path is None:
            start = s["folder"] if Path(s["folder"]).is_dir() else str(Path.home())
            path, _f = QFileDialog.getOpenFileName(None, _("Restore backup"), start,
                                                   _("Underlay Notes backups (*.xml)"))
            if not path:
                return False
        try:
            loaded = xml_backup.read(Path(path))
        except xml_backup.BackupError as e:
            box = QMessageBox(QMessageBox.Warning, APP_NAME,
                              _("This backup can't be restored.\n\n{error}").format(error=e))
            box.setTextFormat(Qt.PlainText)
            box.exec()
            return False
        if ask:
            box = QMessageBox(QMessageBox.Question, APP_NAME,
                              _("Restore this backup?\n\n{file}\nMade on {when}, with {n} notes.\n\n"
                                "Your current {m} notes are replaced by the ones in the backup. A backup of "
                                "your current notes is made first, so you can go back.").format(
                                  file=Path(path).name, when=loaded.created.replace("T", " ")[:16],
                                  n=len(loaded.notes), m=len(self.store.notes)),
                              QMessageBox.Yes | QMessageBox.Cancel)
            box.setTextFormat(Qt.PlainText)
            box.setDefaultButton(QMessageBox.Cancel)
            if box.exec() != QMessageBox.Yes:
                return False
        # 1. keep what's there now: an encrypted copy, and a readable one next to the backups
        self.save_now()
        self.store._maybe_backup(force=True)
        safety_name = time.strftime("UnderlayNotes-before-restore-%Y-%m-%d-%H%M%S.xml")
        notes_now = list(self.store.notes.values())
        safety = None
        for folder in (Path(s["folder"]), paths.backups_dir()):
            try:
                safety = xml_backup.write(folder, notes_now, self.store.settings, self.store.get_image,
                                          __version__, name=safety_name)
                break
            except xml_backup.BackupError:
                continue
        if safety is None:
            QMessageBox.warning(None, APP_NAME, _("Nothing was restored: a backup of your current notes "
                                                  "could not be made first."))
            return False
        # 2. swap the notes
        remap = {}
        for img_id, data in loaded.images.items():
            ext = img_id.rsplit(".", 1)[-1] if "." in img_id else "png"
            remap[img_id] = self.store.put_image(data, ext)
        for n in loaded.notes.values():
            n.images = [remap.get(i, i) for i in n.images]
        for i in list(self.alerts):
            self._close_alert(i)
        for i in list(self.windows):
            self._close_window(i)
        self.store.notes = loaded.notes
        for key in xml_backup.RESTORABLE_SETTINGS:
            if key in loaded.settings:
                self.store.settings[key] = loaded.settings[key]
        self.store.settings["look"] = theme.normalize_look(self.store.settings.get("look"), self.store.settings)
        self.store.settings["lamplight_default"] = True      # keep the look that was in the backup
        self.save_now()
        for n in self.store.notes.values():
            if n.on_desktop:
                self._open_window(n)
        self._fix_offscreen()
        self._refresh_library()
        if self.calendar_settings()["enabled"]:
            self.sync_soon_timer.start()
        self.notify(_("Backup restored: {n} notes. Your notes from before are in {file}.").format(
            n=len(self.store.notes), file=safety.name))
        return True

    # ---------------------------------------------------------- reminders
    def open_reminder(self, note_id: str):
        from .reminder_ui import ReminderDialog
        n = self.store.notes.get(note_id)
        if not n:
            return
        dlg = ReminderDialog(n, self)
        if dlg.exec() != ReminderDialog.Accepted:
            return
        new = dlg.result_reminder()
        if new is None:
            if self.linked_here(n):
                also = self._ask_delete_in_calendar(1)
                if also is None:
                    return
                self._tombstone(n, "delete" if also else "ignore")
            n.reminder = None
        else:
            n.reminder = new
        n.touch()
        self._close_alert(note_id)
        self.reminder_changed(note_id)

    def reminder_changed(self, note_id: str):
        w = self.windows.get(note_id)
        if w is not None:
            w.refresh_reminder_chip()
        self.schedule_save()
        self._refresh_library()
        if self.calendar_settings()["enabled"]:
            self.sync_soon_timer.start()

    def check_reminders(self, startup: bool = False):
        now = time.time()
        self._reminder_ticks += 1
        if self._reminder_ticks % 60 == 0:      # every 10 minutes: "Today"/"Tomorrow" labels stay right
            for w in self.windows.values():
                w.refresh_reminder_chip()
        due = sorted((n for n in self.store.notes.values() if n.reminder and n.id not in self.alerts
                      and reminders.is_due(n.reminder, now)), key=lambda n: reminders.alert_ts(n.reminder))
        for n in due[:max(0, MAX_ALERTS - len(self.alerts))]:
            missed = reminders.alert_ts(n.reminder) < now - (120 if startup else 15 * 60)
            self._show_alert(n, missed)

    def _show_alert(self, n: Note, missed: bool):
        from .reminder_ui import AlertWindow
        w = AlertWindow(n, self, missed)
        self.alerts[n.id] = w
        self._position_alerts()
        w.show()
        w.raise_()
        r = n.reminder
        if r.sound != "none":
            self.player.play(r.sound, r.volume, loop=r.loop_sound)
            if r.loop_sound:
                self.loop_stop_timer.start()
        self.notify(_("Reminder: {title}").format(title=n.display_title()))

    def _position_alerts(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        y = scr.bottom() - 4
        for w in self.alerts.values():
            w.adjustSize()
            y -= w.height()
            w.move(scr.right() - w.width() - 4, y)
            y -= 2

    def _close_alert(self, note_id: str):
        w = self.alerts.pop(note_id, None)
        if w is not None:
            w.close()
            if not self.alerts:
                self.player.stop()
            self._position_alerts()

    def alert_done(self, note_id: str):
        self.player.stop()
        n = self.store.notes.get(note_id)
        if n and n.reminder:
            reminders.complete(n.reminder)
        self._close_alert(note_id)
        self.reminder_changed(note_id)

    def alert_snooze(self, note_id: str, minutes: int):
        self.player.stop()
        n = self.store.notes.get(note_id)
        if n and n.reminder:
            reminders.snooze(n.reminder, minutes)
        self._close_alert(note_id)
        self.reminder_changed(note_id)

    def alert_open(self, note_id: str):
        self.player.stop()
        self.show_note(note_id, focus=True)

    # ---------------------------------------------------------- Outlook
    # ---------------------------------------------------------- calendar (Outlook or Google)
    def calendar_label(self, src: Optional[str] = None, stored: bool = False) -> str:
        """The calendar's name. stored=True: the English name put on notes as a label (it must stay
        the same whatever the language); otherwise translated, for showing."""
        src = src or self.cal_source
        label = WEB_SOURCES[src].LABEL if src in WEB_SOURCES else osync.OUTLOOK_LABEL
        return label if stored else _(label)

    def calendar_settings(self) -> dict:
        if self.cal_source in WEB_SOURCES:
            return self.web_settings(self.cal_source)
        return self.outlook_settings()

    def calendar_status_text(self) -> str:
        if self.cal_source == "google":
            return self.google_status_text()
        if self.cal_source in WEB_SOURCES:
            return self.web_status_text(self.cal_source)
        return self.outlook_status_text()

    def show_calendar_dialog(self):
        if self.cal_source == "google":
            self.show_google_dialog()
        elif self.cal_source in WEB_SOURCES:
            self.show_web_dialog(self.cal_source)
        else:
            self.show_outlook_dialog()

    def sync_calendar(self, manual: bool = False, auto: bool = False):
        if self.cal_source in WEB_SOURCES:
            self.sync_web(self.cal_source, manual=manual)
        else:
            self.sync_outlook(manual=manual, auto=auto)

    def linked_here(self, n: Note) -> bool:
        """Has a reminder linked to this build's calendar."""
        r = n.reminder
        return bool(r and r.outlook_gid and not osync.linked_elsewhere(r, self.cal_source))

    def _ask_delete_in_calendar(self, count: int) -> Optional[bool]:
        if self.cal_source == "ics":
            return False                  # a calendar link can't be changed: the appointment stays there
        if self.cal_source == "microsoft":
            return self._ask_delete_in_web(count)
        if self.cal_source != "google":
            return self._ask_delete_in_outlook(count)
        box = QMessageBox(QMessageBox.Question, _("Google Calendar"),
                          _("This is linked to an appointment in your Google Calendar.\n\n"
                            "Delete the appointment in Google Calendar too?") if count == 1 else
                          _("{n} of these are linked to appointments in your Google Calendar.\n\n"
                            "Delete those appointments in Google Calendar too?").format(n=count))
        yes = box.addButton(_("Delete in Google Calendar too"), QMessageBox.DestructiveRole)
        no = box.addButton(_("Keep it in Google Calendar"), QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(no)
        box.exec()
        c = box.clickedButton()
        return True if c is yes else (False if c is no else None)

    # ---------------------------------------------------------- Google Calendar
    def google_settings(self) -> dict:
        return gsync.settings_of(self.store.settings)

    def set_google_settings(self, **kw):
        g = self.store.settings.setdefault("google", {})
        was = self.google_settings()["enabled"]
        g.update(kw)
        self.schedule_save()
        st = self.google_settings()
        if st["enabled"] and gsync.is_signed_in(st):
            self.sync_timer.start()
            if not was:
                self.sync_google(manual=True)
        else:
            self.sync_timer.stop()

    def _toggle_google(self, on: bool):
        if on and not gsync.is_signed_in(self.google_settings()):
            self.outlook_toggle.setChecked(False)
            self.show_google_dialog()
            return
        self.set_google_settings(enabled=on)

    def google_status_text(self) -> str:
        st = self.google_settings()
        if self.sync_worker is not None:
            return _("Syncing with Google Calendar…")
        if not gsync.is_signed_in(st):
            return _("Not signed in to Google")
        if not st["enabled"]:
            return _("Google Calendar sync is off")
        if st["last_error"]:
            return _("Last sync failed: {error}").format(error=st["last_error"])
        if st["last_sync"]:
            return _("Last synced at {time}").format(time=time.strftime("%H:%M", time.localtime(st["last_sync"])))
        return _("Not synced yet")

    def show_google_dialog(self):
        from .google_ui import GoogleDialog
        if self.google_dialog is None or not self.google_dialog.isVisible():
            self.google_dialog = GoogleDialog(self)
        self.google_dialog.show()
        self.google_dialog.raise_()
        self.google_dialog.activateWindow()

    def sync_google(self, manual: bool = False):
        self.sync_web("google", manual=manual)

    # ---------------------------------------------------------- online calendars (Google, Microsoft, link)
    def web_settings(self, src: str) -> dict:
        return WEB_SOURCES[src].settings_of(self.store.settings)

    def set_web_settings(self, src: str, **kw):
        if src == "google":
            self.set_google_settings(**kw)
            return
        mod = WEB_SOURCES[src]
        g = self.store.settings.setdefault(src, {})
        was = self.web_settings(src)["enabled"]
        g.update(kw)
        self.schedule_save()
        st = self.web_settings(src)
        if src != self.cal_source:
            return
        if st["enabled"] and mod.is_signed_in(st):
            self.sync_timer.start()
            if not was:
                self.sync_web(src, manual=True)
        else:
            self.sync_timer.stop()

    def _toggle_web(self, src: str, on: bool):
        if on and not WEB_SOURCES[src].is_signed_in(self.web_settings(src)):
            self.outlook_toggle.setChecked(False)
            self.show_web_dialog(src)
            return
        self.set_web_settings(src, enabled=on)

    def web_status_text(self, src: str) -> str:
        st = self.web_settings(src)
        label = self.calendar_label(src)
        if self.sync_worker is not None:
            return _("Syncing with {calendar}…").format(calendar=label)
        if not WEB_SOURCES[src].is_signed_in(st):
            return _("No calendar link yet") if src == "ics" else _("Not signed in to Microsoft")
        if not st["enabled"]:
            return _("{calendar} sync is off").format(calendar=label)
        if st["last_error"]:
            return _("Last sync failed: {error}").format(error=st["last_error"])
        if st["last_sync"]:
            return _("Last synced at {time}").format(time=time.strftime("%H:%M", time.localtime(st["last_sync"])))
        return _("Not synced yet")

    def show_web_dialog(self, src: str):
        from .web_ui import IcsDialog, MicrosoftDialog
        cls = IcsDialog if src == "ics" else MicrosoftDialog
        if self.web_dialog is None or not self.web_dialog.isVisible() or not isinstance(self.web_dialog, cls):
            if self.web_dialog is not None:
                self.web_dialog.cancel_workers()
            self.web_dialog = cls(self)
        self.web_dialog.show()
        self.web_dialog.raise_()
        self.web_dialog.activateWindow()

    def sync_web(self, src: str, manual: bool = False):
        mod = WEB_SOURCES[src]
        st = self.web_settings(src)
        if src != self.cal_source or not st["enabled"] or not mod.is_signed_in(st) or self.quitting:
            return
        if src == "ics" and not manual and time.time() - st["last_sync"] < ICS_EVERY_S and not st["last_error"]:
            return            # a calendar link changes slowly (Proton refreshes it every few hours)
        if self.sync_worker is not None:
            self._sync_pending = True
            self._sync_manual = self._sync_manual or manual
            return
        g = self.store.settings.get(src, {})
        snap = osync.Snapshot([osync.snap_note(n) for n in self.store.notes.values()
                               if not osync.linked_elsewhere(n.reminder, src)],
                              list(g.get("tombstones", [])), set(g.get("ignored", [])), st)
        self._sync_manual = manual
        self.sync_worker = WebSyncWorker(src, snap)
        self.sync_worker.finished_sync.connect(self._sync_done)
        self.sync_worker.start()

    def _ask_delete_in_web(self, count: int) -> Optional[bool]:
        label = self.calendar_label()
        box = QMessageBox(QMessageBox.Question, label,
                          _("This is linked to an appointment in your {calendar} calendar.\n\n"
                            "Delete the appointment there too?").format(calendar=label) if count == 1 else
                          _("{n} of these are linked to appointments in your {calendar} calendar.\n\n"
                            "Delete those appointments there too?").format(n=count, calendar=label))
        yes = box.addButton(_("Delete there too"), QMessageBox.DestructiveRole)
        no = box.addButton(_("Keep it there"), QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(no)
        box.exec()
        c = box.clickedButton()
        return True if c is yes else (False if c is no else None)

    def outlook_settings(self) -> dict:
        return osync.settings_of(self.store.settings)

    def set_outlook_settings(self, **kw):
        out = self.store.settings.setdefault("outlook", {})
        was = self.outlook_settings()["enabled"]
        out.update(kw)
        self.schedule_save()
        if self.outlook_settings()["enabled"]:
            self.sync_timer.start()
            if not was:
                self.sync_outlook(manual=True)
        else:
            self.sync_timer.stop()

    def outlook_status_text(self) -> str:
        st = self.outlook_settings()
        if self.sync_worker is not None:
            return _("Syncing with Outlook…")
        if not st["enabled"]:
            return _("Outlook sync is off")
        if st["last_error"]:
            return _("Last sync failed: {error}").format(error=st["last_error"])
        if st["last_sync"]:
            return _("Last synced at {time}").format(time=time.strftime("%H:%M", time.localtime(st["last_sync"])))
        return _("Not synced yet")

    def show_outlook_dialog(self):
        from .reminder_ui import OutlookDialog
        self.outlook_dialog = OutlookDialog(self)
        self.outlook_dialog.show()
        self.outlook_dialog.raise_()
        self.outlook_dialog.activateWindow()

    def _ask_delete_in_outlook(self, count: int) -> Optional[bool]:
        box = QMessageBox(QMessageBox.Question, _("Outlook"),
                          _("This is linked to an appointment in your Outlook calendar.\n\n"
                            "Delete the appointment in Outlook too?") if count == 1 else
                          _("{n} of these are linked to appointments in your Outlook calendar.\n\n"
                            "Delete those appointments in Outlook too?").format(n=count))
        yes = box.addButton(_("Delete in Outlook too"), QMessageBox.DestructiveRole)
        no = box.addButton(_("Keep it in Outlook"), QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(no)
        box.exec()
        c = box.clickedButton()
        return True if c is yes else (False if c is no else None)

    def _tombstone(self, n: Note, action: str):
        out = self.store.settings.setdefault(self.cal_source, {})
        out.setdefault("tombstones", []).append({"gid": n.reminder.outlook_gid, "entry_id": n.reminder.outlook_id,
                                                 "store_id": n.reminder.outlook_store, "action": action})

    def _place_new_note(self, n: Note):
        n.geometry = self._free_slot()

    def sync_outlook(self, manual: bool = False, auto: bool = False):
        st = self.outlook_settings()
        if not st["enabled"] or self.quitting:
            return
        if self.sync_worker is not None:
            self._sync_pending = True
            self._sync_manual = self._sync_manual or manual
            return
        out = self.store.settings.get("outlook", {})
        snap = osync.Snapshot([osync.snap_note(n) for n in self.store.notes.values()
                               if not osync.linked_elsewhere(n.reminder, "outlook")],
                              list(out.get("tombstones", [])), set(out.get("ignored", [])), st)
        self._sync_manual = manual
        self.sync_worker = SyncWorker(snap, auto=auto and not manual, last_closed_sync=self._last_closed_sync)
        self.sync_worker.finished_sync.connect(self._sync_done)
        self.sync_worker.start()

    def _sync_done(self, res: osync.SyncResult):
        worker, self.sync_worker = self.sync_worker, None
        if worker is not None:
            worker.wait()
        manual, self._sync_manual = self._sync_manual, False
        google = self.cal_source == "google"
        web = self.cal_source in WEB_SOURCES and not google        # Microsoft or a calendar link
        out = self.store.settings.setdefault(self.cal_source, {})
        new_rt = getattr(res, "new_refresh_token", "")
        if new_rt and out.get("refresh_token") and new_rt != out["refresh_token"]:
            out["refresh_token"] = new_rt     # Microsoft handed out a new one (not if he signed out meanwhile)
        st = self.calendar_settings()
        if res.started_outlook:
            self._last_closed_sync = time.time()
        if res.skipped:      # Outlook is closed and was synced not long ago: nothing to do now
            if self._sync_pending:
                self._sync_pending = False
                self.sync_soon_timer.start()
            return
        if res.error:
            streak = int(out.get("fail_streak", 0) or 0) + 1
            out["fail_streak"] = streak
            if manual:      # he asked for it, so say it where he'll see it
                if web:
                    QMessageBox.warning(None, self.calendar_label(), _(
                        "Syncing with {calendar} didn't work.").format(calendar=self.calendar_label())
                        + "\n\n" + res.error)
                elif google:
                    QMessageBox.warning(None, _("Google Calendar sync"),
                                        _("Syncing with Google Calendar didn't work.") + "\n\n" + res.error)
                else:
                    QMessageBox.warning(None, _("Outlook sync"),
                                        _("Syncing with Outlook didn't work.") + "\n\n" + res.error)
            elif should_warn(streak, out.get("last_error", ""), res.error):
                self.notify(res.error, error=True)
            out["last_error"] = res.error
        else:
            changed = osync.apply_result(self.store, res, st, place_note=self._place_new_note,
                                         source=self.cal_source, label=self.calendar_label(stored=True))
            # remember the other calendars when nothing was found, so the empty list can explain it
            out["calendars_found"] = [{k: c[k] for k in ("name", "store", "upcoming", "default")}
                                      for c in res.calendars][:30]
            changed += osync.cleanup_old_outlook_notes(self.store)
            out["last_sync"], out["last_error"], out["fail_streak"] = time.time(), "", 0
            for nid in set(changed):
                n = self.store.notes.get(nid)
                if n is None:
                    self._close_alert(nid)
                    self._close_window(nid)
                elif n.on_desktop:
                    w = self.windows.get(nid)
                    if w is None:
                        self._ensure_on_screen(self._open_window(n))
                    elif not w.isActiveWindow():
                        w.load_from_note()
            others = [c for c in res.calendars if c["upcoming"]]
            if manual and others and self.cal_source == "microsoft":
                QMessageBox.information(None, self.calendar_label(), _(
                    "The chosen calendars have no appointments in the coming {n} days, but these calendars do:\n\n"
                    "{list}\n\nChoose them in the calendar settings.").format(
                    n=st["days_ahead"], list="\n".join(f"• {c['name']}: {c['upcoming']}" for c in others)))
                self.show_calendar_dialog()
            elif manual and web:
                self.notify(_("{calendar} sync done: {new} new, {upd} updated.").format(
                    calendar=self.calendar_label(), new=res.new_notes, upd=res.updated_notes)
                    if self.cal_source == "ics" else
                    _("{calendar} sync done: {new} new, {upd} updated, {out} sent.").format(
                    calendar=self.calendar_label(), new=res.new_notes, upd=res.updated_notes,
                    out=res.created_in_outlook + res.updated_in_outlook))
            elif manual and others and google:
                QMessageBox.information(None, _("Google Calendar sync"), _(
                    "The chosen calendars have no appointments in the coming {n} days, but these calendars do:\n\n"
                    "{list}\n\nChoose them in Google Calendar settings.").format(
                    n=st["days_ahead"], list="\n".join(f"• {c['name']}: {c['upcoming']}" for c in others)))
                self.show_calendar_dialog()
            elif manual and others:
                QMessageBox.information(None, _("Outlook sync"), _(
                    "The chosen calendar has no appointments in the coming {n} days, but these calendars do:\n\n"
                    "{list}\n\nChoose them in Outlook settings.").format(
                    n=st["days_ahead"], list="\n".join(f"• {c['name']} ({c['store']}): {c['upcoming']}" for c in others)))
                self.show_outlook_dialog()
            elif manual and google:
                self.notify(_("Google Calendar sync done: {new} new, {upd} updated, {out} sent to Google.").format(
                    new=res.new_notes, upd=res.updated_notes, out=res.created_in_outlook + res.updated_in_outlook))
            elif manual:
                self.notify(_("Outlook sync done: {new} new, {upd} updated, {out} sent to Outlook.").format(
                    new=res.new_notes, upd=res.updated_notes, out=res.created_in_outlook + res.updated_in_outlook))
        self.schedule_save()
        self._refresh_library()
        for dlg in (self.outlook_dialog, self.google_dialog, self.web_dialog):
            if dlg is not None and dlg.isVisible():
                dlg.status.setText(self.calendar_status_text())
        if self._sync_pending:
            self._sync_pending = False
            self.sync_soon_timer.start()

    # ---------------------------------------------------------- updates
    def update_settings(self) -> dict:
        raw = self.store.settings.get("updates")
        raw = raw if isinstance(raw, dict) else {}
        return {"auto": raw.get("auto") if isinstance(raw.get("auto"), bool) else True,
                "last_check": float(raw.get("last_check") or 0.0),
                "skip": str(raw.get("skip") or "")}

    def set_update_settings(self, **kw):
        s = self.update_settings()
        s.update(kw)
        self.store.settings["updates"] = s
        self.schedule_save()

    def check_updates(self, manual: bool = False):
        s = self.update_settings()
        if self._update_worker is not None or self.quitting:
            return
        if not manual and (not s["auto"] or time.time() - s["last_check"] < updater.CHECK_EVERY_S):
            return
        self._update_manual = manual
        self._update_worker = UpdateCheckWorker()
        self._update_worker.finished_check.connect(self._update_checked)
        self._update_worker.start()

    def _update_checked(self, rel, error: str):
        w, self._update_worker = self._update_worker, None
        if w is not None:
            w.wait()
        manual, self._update_manual = self._update_manual, False
        if error:
            if manual:
                QMessageBox.warning(None, APP_NAME, _("Looking for an update didn't work.") + "\n\n" + error)
            return
        self.set_update_settings(last_check=time.time())
        if rel is not None and updater.is_newer(rel.version):
            self._update = rel
            self._show_update_action()
            if manual:
                self.show_update()
            elif rel.version != self.update_settings()["skip"]:
                self.notify(_("{app} {version} is available. Right-click the yellow icon next to the clock "
                              "and choose Update.").format(app=APP_NAME, version=rel.version))
        elif manual:
            QMessageBox.information(None, APP_NAME, _("You have the newest version ({version}).").format(
                version=__version__))

    def _show_update_action(self):
        if not hasattr(self, "update_action"):
            return
        rel = self._update
        self.update_action.setVisible(rel is not None)
        if rel is not None:
            self.update_action.setText(_("Update to {version}…").format(version=rel.version))

    def show_update(self):
        rel = self._update
        if rel is None:
            return
        can_install = updater.installed_with_installer() and bool(rel.installer_url and rel.sha256_url)
        box = QMessageBox(QMessageBox.Information, APP_NAME,
                          _("{app} {version} is available. You have {current}.").format(
                              app=APP_NAME, version=rel.version, current=__version__))
        box.setTextFormat(Qt.PlainText)
        if rel.notes:
            box.setInformativeText(rel.notes[:1500])
        go = box.addButton(_("Update now") if can_install else _("Open the download page"), QMessageBox.AcceptRole)
        skip = box.addButton(_("Skip this version"), QMessageBox.RejectRole)
        box.addButton(_("Later"), QMessageBox.RejectRole)
        box.setDefaultButton(go)
        box.exec()
        if box.clickedButton() is skip:
            self.set_update_settings(skip=rel.version)
        elif box.clickedButton() is go:
            if can_install:
                self._start_update_download(rel)
            else:
                QDesktopServices.openUrl(QUrl(rel.page))

    def _start_update_download(self, rel):
        if self._download_worker is not None:
            return
        self._progress = QProgressDialog(_("Downloading {app} {version}…").format(app=APP_NAME, version=rel.version),
                                         _("Cancel"), 0, 100)
        self._progress.setWindowTitle(APP_NAME)
        self._progress.setMinimumDuration(0)
        self._progress.setValue(0)
        self._download_worker = UpdateDownloadWorker(rel)
        self._download_worker.progress.connect(self._update_progress)
        self._download_worker.finished_download.connect(self._update_downloaded)
        self._progress.canceled.connect(lambda: setattr(self._download_worker, "cancelled", True)
                                        if self._download_worker else None)
        self._download_worker.start()

    def _update_progress(self, done: int, total: int):
        if total > 0 and self._progress is not None:
            self._progress.setValue(int(done * 100 / total))

    def _update_downloaded(self, path: str, error: str):
        w, self._download_worker = self._download_worker, None
        if w is not None:
            w.wait()
        if self._progress is not None:
            self._progress.close()
            self._progress = None
        if error:
            if error != _("Update cancelled."):
                QMessageBox.warning(None, APP_NAME, error)
            return
        try:
            updater.run_installer(Path(path))
        except Exception as e:  # noqa: BLE001
            log.error("Starting the installer failed: %s", type(e).__name__)
            QMessageBox.warning(None, APP_NAME, _("The installer couldn't be started ({error}).").format(
                error=type(e).__name__))
            return
        self.quit_app()               # the installer waits for this, then updates and starts the app again

    # ---------------------------------------------------------- daily Bible story
    def bible_settings(self) -> dict:
        # off until switched on (tray > Bible story); Keep Engine 1.9's Google exe had it on by itself
        # and saved that, so it stays on there
        return bible.normalize(self.store.settings.get("bible"), default_enabled=False)

    def set_bible_settings(self, **changes):
        s = self.bible_settings()
        s.update(changes)
        self.store.settings["bible"] = s
        self.schedule_save()

    def is_bible_note(self, note_id: str) -> bool:
        n = self.store.notes.get(note_id)
        return n is not None and (n.source_key == bible.SOURCE_KEY or note_id == self.bible_settings()["note_id"])

    def bible_status_text(self) -> str:
        s = self.bible_settings()
        if not s["enabled"]:
            return _("Off")
        from datetime import datetime
        return _("Next story at {time}").format(time=bible.next_change(datetime.now(), s["times"]).strftime("%H:%M"))

    def check_bible(self, startup: bool = False, force: bool = False) -> Optional[str]:
        """Put the story for this part of the day in the Bible note. Does nothing if it's already
        there. A deleted note comes back with the next story; a hidden one stays hidden.
        Returns the id of the note when it wrote a story."""
        from datetime import datetime
        s = self.bible_settings()
        if self.quitting or not (s["enabled"] or force):
            return None
        day, slot = bible.current_slot(datetime.now(), s["times"])
        key = bible.slot_key(day, slot)
        n = self.store.notes.get(s["note_id"])
        if key == s["shown"] and not force:
            return None
        w = self.windows.get(n.id) if n is not None else None
        if w is not None and w.isActiveWindow() and not force:
            return None          # he's busy in that note right now: try again in half a minute
        story = bible.pick(day, slot, s["offset"][slot])
        if n is None:
            n = Note(color=bible.NOTE_COLOR, source_key=bible.SOURCE_KEY,
                     geometry=self._free_slot(BIBLE_W, BIBLE_H))
            self.store.notes[n.id] = n
        calm = self.look["theme"] == "lamplight"
        n.title = bible.note_title(story, slot, calm)
        n.text = bible.note_text(story, slot, day, calm)
        n.is_checklist, n.checklist = False, []
        n.view_top, n.view_bottom, n.caret = -1, False, -1      # a new story starts at the top
        n.touch()
        self.set_bible_settings(note_id=n.id, shown=key)
        if n.on_desktop:
            if w is None:
                self._ensure_on_screen(self._open_window(n))
            else:
                w.load_from_note(keep_view=False)
        self.schedule_save()
        self._refresh_library()
        if s["notify"] and not startup and not force:
            msg = {"morning": _("New morning story: {title}"),
                   "afternoon": _("New afternoon story: {title}"),
                   "evening": _("New evening story: {title}")}[slot]
            self.notify(msg.format(title=story.title))
        return n.id

    def story_color(self, note: Note) -> Optional[str]:
        """Lamplight: the story's light follows the time of day, unless the note got another colour."""
        if self.look["theme"] != "lamplight" or note.color != bible.NOTE_COLOR or not self.is_bible_note(note.id):
            return None
        return bible.LIGHT.get(self.bible_settings()["shown"].rpartition(":")[2])

    def _restyle_story(self):
        """After switching to or from Lamplight: write today's story the other way. If he changed
        the text himself, it's left alone."""
        from datetime import date
        s = self.bible_settings()
        n = self.store.notes.get(s["note_id"])
        day_s, _sep, slot = s["shown"].rpartition(":")
        if n is None or slot not in bible.SLOTS:
            return
        try:
            day = date.fromisoformat(day_s)
        except ValueError:
            return
        calm = self.look["theme"] == "lamplight"
        story = bible.pick(day, slot, s["offset"][slot])
        if n.text != bible.note_text(story, slot, day, not calm):
            return
        n.title, n.text = bible.note_title(story, slot, calm), bible.note_text(story, slot, day, calm)
        n.touch()
        w = self.windows.get(n.id)
        if w is not None:
            w.load_from_note(keep_view=False)
        self._refresh_library()

    def set_bible_enabled(self, on: bool):
        self.set_bible_settings(enabled=bool(on))
        if on:
            self.show_bible()

    def show_bible(self):
        s = self.bible_settings()
        if s["note_id"] not in self.store.notes or not s["enabled"]:
            self.check_bible(force=True)
        else:
            self.check_bible()
        nid = self.bible_settings()["note_id"]
        if nid in self.store.notes:
            self.show_note(nid, focus=True)

    def another_bible_story(self):
        from datetime import datetime
        s = self.bible_settings()
        _day, slot = bible.current_slot(datetime.now(), s["times"])
        offset = dict(s["offset"])
        offset[slot] += 1
        self.set_bible_settings(offset=offset)
        self.check_bible(force=True)
        nid = self.bible_settings()["note_id"]
        if nid in self.store.notes and not self.store.notes[nid].on_desktop:
            self.show_note(nid, focus=True)

    def show_bible_dialog(self):
        if self.bible_dialog is None:
            self.bible_dialog = BibleDialog(self)
        self.bible_dialog.load()
        self.bible_dialog.show()
        self.bible_dialog.raise_()
        self.bible_dialog.activateWindow()

    def apply_bible_dialog(self, times: dict, notify: bool):
        old = self.bible_settings()
        self.set_bible_settings(times=times, notify=notify)
        if old["times"] != times and old["enabled"]:
            self.check_bible(startup=True)      # the part of the day may have moved: no popup for that

    # ---------------------------------------------------------- import
    def start_import(self):
        box = QMessageBox(QMessageBox.Question, _("Import from Google Keep"),
                          _("Pick the Google Takeout zip, or the unzipped 'Keep' folder.\n\n"
                            "Underlay Notes only reads these files. It never connects to your Google account."),
                          QMessageBox.Cancel)
        zip_btn = box.addButton(_("Choose zip file…"), QMessageBox.AcceptRole)
        dir_btn = box.addButton(_("Choose folder…"), QMessageBox.AcceptRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is zip_btn:
            path, _f = QFileDialog.getOpenFileName(None, _("Google Takeout zip"), str(Path.home() / "Downloads"),
                                                   _("Zip files (*.zip)"))
        elif clicked is dir_btn:
            path = QFileDialog.getExistingDirectory(None, _("Unzipped Keep folder"), str(Path.home() / "Downloads"))
        else:
            return
        if path:
            self.run_import(Path(path))

    def run_import(self, path: Path, include_archived: Optional[bool] = None) -> Optional[keep_import.Summary]:
        src = None
        progress = QProgressDialog(_("Reading your Keep export…"), None, 0, 0)
        progress.setWindowTitle(_("Import from Google Keep"))
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.ApplicationModal)

        def on_progress(done, total):
            progress.setMaximum(total)
            progress.setValue(done)
            if done % 25 == 0:
                QApplication.processEvents()

        try:
            src = keep_import.open_source(path)
            res = keep_import.scan(src, on_progress)
            progress.close()
            if include_archived is None:
                include_archived = False
                if res.archived_count:
                    ans = QMessageBox.question(None, _("Archived notes"),
                                               _("The export has {n} archived note(s).\n\n"
                                                 "Import them too? They go into 'All notes', not onto the desktop.")
                                               .format(n=res.archived_count),
                                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    include_archived = ans == QMessageBox.Yes
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                summary = keep_import.apply(res, src, self.store.source_keys(), self.store.put_image,
                                            lambda n: self.store.notes.__setitem__(n.id, n), include_archived)
            finally:
                QApplication.restoreOverrideCursor()
        except keep_import.ImportError_ as e:
            progress.close()
            self.notify(_("Import failed: {error}").format(error=e), error=True)
            QMessageBox.warning(None, _("Import from Google Keep"), _("Import failed.\n\n{error}").format(error=e))
            return None
        except Exception as e:  # noqa: BLE001
            progress.close()
            log.error("Import failed: %s", type(e).__name__)
            self.notify(_("Import failed: unexpected error (see errors.log)."), error=True)
            QMessageBox.warning(None, _("Import from Google Keep"),
                                _("Import failed: unexpected error ({name}).\nDetails are in {log}").format(
                                    name=type(e).__name__, log=paths.log_file()))
            return None
        finally:
            if src is not None:
                src.close()

        # lay pinned notes out neatly; whatever doesn't fit stays in All notes
        overflow = 0
        taken: list[QRect] = []
        pinned = [self.store.notes[i] for i in summary.new_note_ids if self.store.notes[i].on_desktop]
        pinned.sort(key=lambda n: -n.edited)
        for n in pinned:
            g = self._free_slot(NOTE_W, NOTE_H, taken)
            r = QRect(g.x, g.y, g.w, g.h)
            scr = QGuiApplication.primaryScreen().availableGeometry()
            if any(t.intersects(r) for t in taken) or self._overlaps_any(r) or not scr.contains(r):
                n.on_desktop = False
                overflow += 1
                continue
            n.geometry = g
            taken.append(r)
            self._open_window(n)
        summary.on_desktop -= overflow
        self.save_now()
        lines = summary.lines()
        if overflow:
            lines.append(_("{n} more pinned note(s) didn't fit on the screen; they are in All notes.")
                         .format(n=overflow))
        if summary.imported > summary.on_desktop:
            lines.append(_("Open 'All notes' to choose which other notes go on the desktop."))
        self.notify(lines[0] if summary.imported else _("Import finished: nothing new to import."))
        box = QMessageBox(QMessageBox.Information, _("Import finished"), "\n\n".join(lines))
        box.setTextFormat(Qt.PlainText)
        if summary.failed:
            box.setDetailedText(_("Unreadable files:") + "\n" +
                                "\n".join(f"{n}: {r}" for n, r in summary.failed[:500]))
        open_btn = box.addButton(_("Open All notes"), QMessageBox.AcceptRole) if summary.imported else None
        box.addButton(QMessageBox.Close)
        box.exec()
        if open_btn is not None and box.clickedButton() is open_btn:
            self.show_library()
        self._refresh_library()
        return summary


class BibleDialog(QDialog):
    """The three times a new Bible story arrives, and whether to show a notification."""

    def __init__(self, ctl: "Controller"):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle(_("Bible story times"))
        lay = QVBoxLayout(self)
        intro = QLabel(_("A new story arrives at these times. The stories are in Dutch."))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QFormLayout()
        self.edits = {}
        for slot, label in (("morning", _("Morning")), ("afternoon", _("Afternoon")), ("evening", _("Evening"))):
            e = QTimeEdit()
            e.setDisplayFormat("HH:mm")
            self.edits[slot] = e
            form.addRow(label, e)
        lay.addLayout(form)
        self.notify_box = QCheckBox(_("Show a notification when a new story arrives"))
        lay.addWidget(self.notify_box)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def load(self):
        s = self.ctl.bible_settings()
        for slot, e in self.edits.items():
            h, m = (int(x) for x in s["times"][slot].split(":"))
            e.setTime(QTime(h, m))
        self.notify_box.setChecked(s["notify"])

    def times(self) -> dict:
        return {slot: e.time().toString("HH:mm") for slot, e in self.edits.items()}

    def save(self):
        t = self.times()
        if not bible.valid_times(t):
            QMessageBox.warning(self, APP_NAME, _("The times must go from morning to afternoon to evening."))
            return
        self.ctl.apply_bible_dialog(t, self.notify_box.isChecked())
        self.accept()


def main() -> int:
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    setup_logging()

    lock = QLockFile(str(paths.lock_file()))
    lock.setStaleLockTime(0)
    if not lock.tryLock(3000):      # a restart may still be releasing it
        i18n.set_language(i18n.default_setting())
        QMessageBox.information(None, APP_NAME, _("{app} is already running (see the tray icon).").format(app=APP_NAME))
        return 0
    app._lock = lock
    app._running_mutex = updater.hold_running_mutex()      # the installer waits until this is gone

    if migrate.old_instance_running():
        i18n.set_language(i18n.default_setting())
        QMessageBox.information(None, APP_NAME, _(
            "Keep Engine is still running. Close it first: right-click its yellow icon next to the clock "
            "and choose Quit. Then start {app} again.").format(app=APP_NAME))
        return 0
    try:
        mig = migrate.run()
    except OSError as e:
        i18n.set_language(i18n.default_setting())
        QMessageBox.critical(None, APP_NAME, _(
            "Your notes could not be copied over from Keep Engine ({error}). Nothing was changed: "
            "Keep Engine still has all your notes.").format(error=type(e).__name__))
        return 1

    ctl = Controller(app, migration=mig)
    if not ctl.start():
        return 1
    app._controller = ctl   # keep alive
    return app.exec()
