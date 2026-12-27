# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window, tray icon and notifications."""
import datetime
import os
import threading
import time
from collections import defaultdict

from urllib.parse import quote

from PyQt6.QtCore import (QFileSystemWatcher, QRunnable, QSettings, QSize, Qt, QThreadPool, QTimer, QUrl, pyqtSignal,
                          pyqtSlot)
from PyQt6.QtDBus import QDBusConnection
from PyQt6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton, QSplitter, QSystemTrayIcon,
    QStackedWidget, QTabWidget, QToolButton, QTreeView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .i18n import tr
from . import i18n
from . import (APP_NAME, GUIDE_URL, __version__, autorefresh, cachescan, config, conflicts, ctl, filemanagers, host,
               mounts as mountlib, online, pins, power, rc, store)
from .dialogs import (FreeSpaceDialog, MountDialog, NextcloudDialog, PinsDialog, RulesDialog,
                      ScanDialog, SettingsDialog, warn)
from .discovery import discover, reachable
from .wizard import AccountWizard
from .icons import IconSet, colour, dot_icon
from .model import C_FOLDER, C_MOUNT, C_PROGRESS, C_STATUS, ROW_ROLE, ProgressDelegate, QueueModel, make_rows
from .panels import EmptyState, Flyout, HeaderPanel
from .poller import Poller
from . import schedule
from .state import PAUSE_RATE, SEVERITY, STATES, MountState, superseded
from .util import human_duration, human_rate, human_size, plain, plain_tip, plural, private_dir

ALL = "\0all"
LIMITS = [(tr("Paused"), PAUSE_RATE), ("256 KiB/s", "256k"), ("1 MiB/s", "1M"), ("5 MiB/s", "5M"),
          ("20 MiB/s", "20M"), (tr("Unlimited"), "off")]
ERROR_NOTIFY_EVERY = 600
# settings changed outside the Preferences dialog: rules and pins from the Dolphin menu, a mount's own
# intervals in Mount options, a pause for a while from the tray menu
KEPT_ELSEWHERE = ("rules", "pins", "mount_refresh", "pause_until")
ORDER_KEYS = {
    "smallest": lambda r: r["size"],
    "largest": lambda r: -r["size"],
    "type": lambda r: (r["ext"], r["folder"].lower(), r["name"].lower()),
}
DONE_TEXT = {"first": tr("moved to the front"), "back": tr("moved to the back"), "hold": tr("held"), "release": tr("released"),
             "order": tr("reordered")}


def limit_text(bps):
    if bps is None:
        return tr("mixed")
    if bps < 0:
        return tr("unlimited")
    if bps < 1024:
        return tr("paused")
    return human_rate(bps)


class _Task(QRunnable):
    def __init__(self, window, fn, done):
        super().__init__()
        self.window, self.fn, self.done = window, fn, done

    def run(self):
        try:
            result, error = self.fn(), None
        except Exception as e:  # reported to the user by the window
            result, error = None, e
        try:
            self.window.task_done.emit(self.done, result, error)
        except RuntimeError:
            pass            # the window is already gone (the program is quitting)


class MainWindow(QMainWindow):
    task_done = pyqtSignal(object, object, object)
    progress = pyqtSignal(str)
    job_progress = pyqtSignal(str, int, int)

    def __init__(self, cfg, launcher):
        super().__init__()
        self.cfg = cfg
        self.launcher = launcher
        self.icons = IconSet(cfg["tray"])
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(self.icons.app_icon())
        self.resize(1180, 700)
        self.mounts, self.states, self.pollers = {}, {}, {}
        self.scans = {}                 # mount name -> ScanResult
        self._scanning = set()
        self._scanned_once = set()
        self._unqueued_notified = {}
        self._rules_seen = {}           # mount name -> queue ids already put through the rules
        self._quiet = set()             # mounts being restarted on purpose: no "not responding" alerts
        self._retired = []
        self._pin_busy = False
        self.activity = store.Activity()
        self.wanted = store.Wanted()
        self._capture_order = {}        # mount name -> snapshots to wait before recording the order
        self._dirs = {}                 # mount name -> (cache data dir, cache metadata dir)
        self._overlay_last = None
        self._problems = []
        self._problems_busy = False
        self._problems_again = False
        self.about = {}                 # mount name -> storage figures from the remote
        self._low_space_told = set()
        self._auto_paused = None        # why uploads are paused automatically, if they are
        self._schedule_until = None     # datetime the upload schedule's period under way ends, if one is
        self._send_wait = set()         # mounts "Upload everything now" waits on, to say when all is sent
        self._logout_hold = None        # the desktop's handle while it warns before logging out
        self._logout_refused = False    # the desktop has no such warning: not asked again
        self._opened = {}               # mount name -> folders opened in Dolphin, to read again right away
        self._opened_at = {}            # (mount name, folder) -> time.monotonic() it was last read for that
        self.conflicts = {}             # mount name -> {path: reason}
        self._conflict_seen = {}        # mount name -> queue ids already compared with the remote
        self._conflict_busy = set()
        self._conflict_skip = {}        # mount name -> paths we renamed ourselves ("keep both")
        self._bases = {}                # mount name -> {path: fingerprint of the remote copy it was cached from}
        self.services = {}          # mount name -> online.Service, for the file manager menus
        self.backends = {}              # mount name -> rclone backend type of its remote (webdav, drive...)
        self._trackers = {}             # mount name -> autorefresh.Tracker
        self._auto_busy = set()         # mounts with a pass of autorefresh under way
        self._last_busy = {}            # mount name -> time.monotonic() something was last due or moving there
        self._sweeps = autorefresh.load_done()      # mount name -> when its last whole-mount pass ended
        self._failed_uploads = {}       # mount name -> paths whose last upload try failed
        self._errors_ack = {}           # mount name -> error count the user has dismissed
        self._stop_work = threading.Event()
        self.scope = ALL
        self.quitting = False
        self._closed = False
        self._frame = 0
        self._tray_state = ("idle", 0)
        self._error_notified = defaultdict(lambda: float("-inf"))
        self._pool = QThreadPool(self)
        # reading folders again runs for long stretches: in its own pool, it never holds up what the user asked for
        self._auto_pool = QThreadPool(self)
        self._auto_pool.setMaxThreadCount(2)
        self.task_done.connect(self._on_task_done)
        self.progress.connect(self.say)
        self._job_box = None
        self.job_progress.connect(self._job_progress)

        self._build_ui()
        self._build_tray()

        self._refresh_timer = QTimer(self, singleShot=True, interval=120)
        self._refresh_timer.timeout.connect(self.refresh)
        self._tick = QTimer(self, interval=15000)   # keeps "stalled for" text fresh
        self._tick.timeout.connect(self.refresh)
        self._tick.start()
        self._anim = QTimer(self, interval=self.icons.frame_interval)
        self._anim.timeout.connect(self._animate)
        self._scan_timer = QTimer(self)
        self._scan_timer.timeout.connect(self._periodic)
        self._pin_timer = QTimer(self, interval=5 * 60000)
        self._pin_timer.timeout.connect(self.sync_pins)
        self._pin_timer.start()
        self._auto_timer = QTimer(self, interval=60000)
        self._auto_timer.timeout.connect(self._auto_refresh)
        self._auto_timer.start()
        self._about_timer = QTimer(self, interval=15 * 60000)
        self._about_timer.timeout.connect(lambda: [self._fetch_about(n) for n in list(self.mounts)])
        self._about_timer.start()
        self._power_timer = QTimer(self, interval=20000)
        self._power_timer.timeout.connect(self._check_power)
        self._power_timer.start()
        self._apply_timers()

        private_dir(config.CONFIG_DIR)
        self._watcher = QFileSystemWatcher([str(config.CONFIG_DIR)], self)
        self._watcher.directoryChanged.connect(self._config_changed)

        self._welcomed = False
        self.before_shutdown = None     # called first thing when the program quits
        self.reload_mounts()
        # Dolphin announces each folder it opens: those are read again from the server at once
        QDBusConnection.sessionBus().connect("", "", "org.kde.KDirNotify", "enteredDirectory", self._folder_opened)
        QTimer.singleShot(0, self._check_power)     # a pause for a while that ended while rclonefox was not running
        if not host.IN_FLATPAK:         # after an update or a change of language, the menus follow
            self.run(lambda: filemanagers.refresh_installed(launcher), self._menus_refreshed)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.sidebar = QListWidget()
        self.sidebar.setIconSize(QSize(20, 20))
        self.sidebar.setMinimumWidth(210)
        self.sidebar.setSpacing(1)
        self.sidebar.currentItemChanged.connect(self._scope_changed)

        self.header = HeaderPanel([tr("Upload queue"), tr("Local cache"), tr("Remote storage")])
        self.header.link.connect(self._header_link)

        self.search = QLineEdit(placeholderText=tr("Filter by file, folder or type, for example: invoices pdf"))
        self.search.setClearButtonEnabled(True)

        self.model = QueueModel(self)
        self.view = QTreeView()
        self.view.setModel(self.model)
        self.view.setRootIsDecorated(False)
        self.view.setUniformRowHeights(True)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(C_STATUS, Qt.SortOrder.AscendingOrder)
        self.view.setItemDelegateForColumn(C_PROGRESS, ProgressDelegate(self.view))
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.selectionModel().selectionChanged.connect(self._update_actions)
        head = self.view.header()
        head.setStretchLastSection(False)
        for col, width in enumerate([250, 60, 200, 85, 150, 110, 50, 100]):
            self.view.setColumnWidth(col, width)
        head.setSectionResizeMode(C_FOLDER, QHeaderView.ResizeMode.Stretch)
        self.search.textChanged.connect(self.model.set_filter)

        queue_page = QWidget()
        qlay = QVBoxLayout(queue_page)
        qlay.setContentsMargins(0, 6, 0, 0)
        self.empty = EmptyState()
        self.empty_recent = self.empty.add_button(QPushButton(QIcon.fromTheme("document-open-recent"),
                                                              tr("Show recently finished")))
        self.empty_recent.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        self.empty_free = self.empty.add_button(QPushButton(QIcon.fromTheme("edit-clear-all"),
                                                            tr("Free up local space…")))
        self.empty_free.clicked.connect(lambda: self._free_space())
        self.queue_stack = QStackedWidget()
        self.queue_stack.addWidget(self.view)
        self.queue_stack.addWidget(self.empty)
        qlay.addWidget(self.search)
        qlay.addWidget(self.queue_stack, 1)

        def table(headers, widths):
            t = QTreeWidget()
            t.setHeaderLabels(headers)
            t.setRootIsDecorated(False)
            t.setUniformRowHeights(True)
            t.setAlternatingRowColors(True)
            t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            for col, width in enumerate(widths):
                t.setColumnWidth(col, width)
            return t

        self.activity_view = table([tr("When"), tr("File"), tr("Folder"), tr("Size"), tr("Result"), tr("Mount")],
                                   [130, 260, 260, 85, 110, 100])
        self.problem_view = table([tr("File"), tr("Folder"), tr("What failed"), tr("Times"), tr("Last"), tr("Now"), tr("Last message"), tr("Mount")],
                                  [230, 200, 90, 50, 120, 130, 320, 100])
        self.problem_note = QLabel()
        self.retry_button = QPushButton(QIcon.fromTheme("view-refresh"), tr("Retry upload now"))
        self.retry_button.setToolTip(tr("Move the selected files that are still waiting to the front of the queue"))
        self.retry_button.clicked.connect(self._retry_problems)
        self.mine_button = QPushButton(tr("Upload my version"))
        self.mine_button.setToolTip(tr("For a held conflict: upload your file and replace what is on the remote"))
        self.mine_button.clicked.connect(lambda: self._resolve_conflicts(False))
        self.both_button = QPushButton(tr("Keep both"))
        self.both_button.setToolTip(tr("For a held conflict: leave the remote's version in place and save yours next to it under a new name"))
        self.both_button.clicked.connect(lambda: self._resolve_conflicts(True))
        reload_button = QPushButton(tr("Read the logs again"))
        reload_button.clicked.connect(self._load_problems)
        self.problem_all = QCheckBox(tr("Show past errors too"))
        self.problem_all.setToolTip(tr("Also list errors that need nothing from you: files that uploaded on a later try, and downloads that rclone retries by itself when the file is opened"))
        self.problem_all.toggled.connect(lambda _on: self._fill_problems())
        self.problem_detail = QLabel()
        self.problem_detail.setWordWrap(True)
        self.problem_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.problem_detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.problem_detail.setFrameShape(QLabel.Shape.StyledPanel)
        self.problem_detail.setMargin(6)
        self.problem_detail.hide()
        self.problem_view.itemSelectionChanged.connect(self._show_problem_detail)
        prow = QHBoxLayout()
        prow.addWidget(self.problem_note, 1)
        prow.addWidget(self.problem_all)
        prow.addWidget(self.mine_button)
        prow.addWidget(self.both_button)
        prow.addWidget(self.retry_button)
        prow.addWidget(reload_button)
        problems_page = QWidget()
        play = QVBoxLayout(problems_page)
        play.setContentsMargins(0, 6, 0, 0)
        play.addLayout(prow)
        play.addWidget(self.problem_view, 1)
        play.addWidget(self.problem_detail)

        self.tabs = QTabWidget()
        self.tabs.addTab(queue_page, tr("Queue"))
        self.tabs.addTab(self.activity_view, tr("Recently finished"))
        self.tabs.addTab(problems_page, tr("Problems"))
        self.tabs.currentChanged.connect(self._tab_changed)

        right = QWidget()
        lay = QVBoxLayout(right)
        lay.setContentsMargins(6, 6, 6, 0)
        lay.addWidget(self.header)
        lay.addWidget(self.tabs, 1)

        split = QSplitter()
        split.addWidget(self.sidebar)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([230, 950])
        self.setCentralWidget(split)

        def action(text, icon, slot, shortcut=None, tip=None):
            a = QAction(QIcon.fromTheme(icon), text, self)
            a.triggered.connect(lambda _checked=False: slot())
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setToolTip(tip or text)
            return a

        self.act_first = action(tr("Upload first"), "go-top", lambda: self._reorder("first"), "Ctrl+Up",
                                tr("Move the selected files to the front of the queue"))
        self.act_back = action(tr("Move to back"), "go-bottom", lambda: self._reorder("back"), "Ctrl+Down",
                               tr("Move the selected files to the end of the queue"))
        self.act_hold = action(tr("Hold"), "media-playback-pause", lambda: self._reorder("hold"), "Ctrl+H",
                               tr("Keep the selected files out of the upload until released"))
        self.act_release = action(tr("Release"), "media-playback-start", lambda: self._reorder("release"), "Ctrl+R",
                                  tr("Let held files upload again"))
        self.act_folder = action(tr("Upload this folder first"), "folder-open", self._folder_first)
        self.act_type = action(tr("Upload this file type first"), "view-list-details", self._type_first)
        self.act_rule_folder = action(tr("Always upload this folder first"), "favorite", lambda: self._add_rule("folder"))
        self.act_rule_type = action(tr("Always upload this file type first"), "favorite", lambda: self._add_rule("type"))
        self.act_open = action(tr("Open folder"), "document-open-folder", self._open_folder)
        self.act_copy = action(tr("Copy path"), "edit-copy", self._copy_path, "Ctrl+Shift+C")
        self.act_rules = action(tr("Priority rules…"), "view-filter", self._edit_rules)
        self.act_new = action(tr("New mount…"), "list-add", self._new_mount)
        self.act_nextcloud = action(tr("Add Nextcloud account…"), "folder-cloud", self._add_nextcloud)
        self.act_cloud = action(tr("Add storage account…"), "list-add", self._add_cloud)
        self.act_edit = action(tr("Mount options…"), "configure", self._edit_mount)
        self.act_restart = action(tr("Restart mount"), "view-refresh", self._restart_mount)
        self.act_remove = action(tr("Remove mount…"), "list-remove", self._remove_mount)
        self.act_scan = action(tr("Check for files not uploaded"), "edit-find", lambda: self.start_scan(show=True), "F5")
        self.act_scan_show = action(tr("Show last check…"), "view-list-text", self._show_scan)
        self.act_free = action(tr("Free up local space…"), "edit-clear-all", self._free_space)
        self.act_pins = action(tr("Kept on this device…"), "cloud-download", self._show_pins)
        self.act_prefs = action(tr("Preferences…"), "configure", self._preferences, "Ctrl+,")
        self.act_quit = action(tr("Quit"), "application-exit", self.quit, "Ctrl+Q")
        self.act_mount_folder = action(tr("Open mount folder"), "folder-open", self._open_mount_folder, "Ctrl+O",
                                       tr("Open the selected mount in the file manager"))
        self.act_panel = action(tr("Compact panel"), "view-list-icons", self._show_flyout, "Ctrl+P",
                                tr("The small panel that also opens from the tray icon"))
        self.act_about = action(tr("About {0}").format(APP_NAME), "help-about", self._about)
        self.act_readme = action(tr("User guide"), "help-contents", self._open_readme, "F1")
        self.view.addActions([self.act_first, self.act_back, self.act_hold, self.act_release, self.act_copy])

        self.order_menu = QMenu(tr("Reorder"), self)
        self.order_menu.setIcon(QIcon.fromTheme("view-sort"))
        self.order_menu.addAction(tr("Smallest files first"), lambda: self._reorder_by("smallest"))
        self.order_menu.addAction(tr("Largest files first"), lambda: self._reorder_by("largest"))
        self.order_menu.addAction(tr("Grouped by file type"), lambda: self._reorder_by("type"))
        self.order_menu.addSeparator()
        self.order_menu.addAction(tr("As the table is sorted now"), lambda: self._reorder_by("table"))
        self.order_button = QToolButton(text=tr("Reorder"), popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.order_button.setIcon(QIcon.fromTheme("view-sort"))
        self.order_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.order_button.setMenu(self.order_menu)
        self.order_button.setToolTip(tr("Change the upload order. Sort the table by any column, then choose \"As the table is sorted now\" to upload in that order."))

        self.limit_menu = QMenu(tr("Upload speed limit"), self)
        self.limit_menu.setIcon(QIcon.fromTheme("speedometer"))
        for label, rate in LIMITS:
            self.limit_menu.addAction(label, lambda r=rate: self._set_limit(r, over_schedule=True))
        self.limit_menu.addSeparator()
        self.limit_menu.addAction(tr("Custom…"), self._custom_limit)
        self.limit_button = QToolButton(popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.limit_button.setIcon(QIcon.fromTheme("speedometer"))
        self.limit_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.limit_button.setMenu(self.limit_menu)
        self.limit_button.setToolTip(tr("Upload speed limit for the selected mount, or for all of them"))

        bar = self.addToolBar("Main")
        bar.setObjectName("main")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        bar.addActions([self.act_first, self.act_back, self.act_hold, self.act_release])
        bar.addWidget(self.order_button)
        bar.addSeparator()
        bar.addWidget(self.limit_button)
        bar.addSeparator()
        bar.addActions([self.act_scan, self.act_free])

        menus = self.menuBar()
        file_menu = menus.addMenu(tr("&File"))
        file_menu.addActions([self.act_mount_folder, self.act_panel])
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)
        queue = menus.addMenu(tr("&Queue"))
        queue.addActions([self.act_first, self.act_back, self.act_hold, self.act_release])
        queue.addMenu(self.order_menu)
        queue.addSeparator()
        queue.addAction(self.act_rules)
        queue.addMenu(self.limit_menu)
        queue.addAction(QIcon.fromTheme("go-up"), tr("Upload everything now"), self._upload_now)
        mount = menus.addMenu(tr("&Mount"))
        mount.addAction(self.act_mount_folder)
        mount.addSeparator()
        mount.addActions([self.act_cloud, self.act_nextcloud, self.act_new])
        mount.addSeparator()
        mount.addActions([self.act_edit, self.act_restart])
        mount.addSeparator()
        mount.addAction(self.act_remove)
        cache = menus.addMenu(tr("&Cache"))
        cache.addActions([self.act_scan, self.act_scan_show])
        cache.addSeparator()
        cache.addActions([self.act_free, self.act_pins])
        menus.addMenu(tr("&Settings")).addAction(self.act_prefs)
        help_menu = menus.addMenu(tr("&Help"))
        help_menu.addActions([self.act_readme, self.act_about])

        settings = QSettings()
        if settings.value("geometry"):
            self.restoreGeometry(settings.value("geometry"))

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self.icons.icon("idle"), self)
        self.flyout = Flyout(self.icons.app_icon())
        self.flyout.open_window.connect(self._flyout_open)
        self.flyout.open_folder.connect(lambda f: QDesktopServices.openUrl(QUrl.fromLocalFile(f)))
        self.flyout.toggle_pause.connect(self._toggle_pause_all)
        self.flyout.upload_now.connect(self._upload_now)
        menu = QMenu(self)
        menu.addAction(tr("Show window"), self.show_window)
        menu.addAction(self.act_panel)
        self.recent_menu = menu.addMenu(QIcon.fromTheme("document-open-recent"), tr("Recently uploaded"))
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        menu.addSeparator()
        menu.addAction(tr("Upload everything now"), self._upload_now)
        menu.addAction(tr("Pause all uploads"), lambda: self._set_limit(PAUSE_RATE, ALL))
        timed = menu.addMenu(tr("Pause all uploads for"))
        for hours, label in zip(schedule.PAUSE_HOURS, (tr("1 hour"), tr("8 hours"), tr("24 hours"))):
            timed.addAction(label, lambda h=hours: self._pause_for(h))
        menu.addAction(tr("Resume all at full speed"), lambda: self._set_limit("off", ALL, over_schedule=True))
        menu.addSeparator()
        menu.addAction(self.act_prefs)
        menu.addAction(self.act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()

    def _apply_timers(self):
        minutes = int(self.cfg.get("scan_every_minutes") or 0)
        if minutes > 0:
            self._scan_timer.start(minutes * 60000)
        else:
            self._scan_timer.stop()
        for st in self.states.values():
            st.stall_seconds = self.cfg["stall_minutes"] * 60

    # ------------------------------------------------------------- mounts
    def reload_mounts(self):
        """Pick up created, edited or removed mount services."""
        found = {m.name: m for m in discover(self.cfg)}
        self._quiet &= set(found)           # a mount that is gone is no longer "being restarted"
        for name in list(self.mounts):
            if found.get(name) != self.mounts[name]:
                poller = self.pollers.pop(name)
                poller.snapshot.disconnect(self._on_snapshot)
                poller.stop()
                self._retired.append(poller)
                poller.finished.connect(lambda p=poller: p in self._retired and self._retired.remove(p))
                for kept in (self.mounts, self.states, self.scans, self._rules_seen, self._dirs, self.about,
                             self.conflicts, self._conflict_seen, self._trackers, self._last_busy):
                    kept.pop(name, None)
                self._scanned_once.discard(name)
        for name, m in found.items():
            if name not in self.mounts:
                self.mounts[name] = m
                self.states[name] = MountState(m, self.cfg["stall_minutes"] * 60)
                self._last_busy[name] = time.monotonic()     # no whole-mount pass in the first minutes
                p = Poller(m, self.cfg["poll_seconds"], self)
                p.snapshot.connect(self._on_snapshot)
                self.pollers[name] = p
                p.start()
        self.mounts = dict(sorted(self.mounts.items(), key=lambda kv: kv[0].lower()))
        if self.scope != ALL and self.scope not in self.mounts:
            self.scope = ALL
        self.sidebar.blockSignals(True)
        self.sidebar.clear()
        for key, label in [(ALL, tr("All mounts"))] + [(n, n) for n in self.mounts]:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.sidebar.addItem(item)
            if key == self.scope:
                self.sidebar.setCurrentItem(item)
        self.sidebar.blockSignals(False)
        self.refresh()
        self._detect_kinds()

    # ------------------------------------------------------------- helpers
    def scope_names(self, scope=None):
        scope = scope or self.scope
        return list(self.mounts) if scope == ALL else [scope] if scope in self.mounts else []

    def current_mount(self):
        return self.mounts.get(self.scope)

    def run(self, fn, done):
        self._pool.start(_Task(self, fn, done))

    def _on_task_done(self, done, result, error):
        if not self._closed:
            done(result, error)

    def say(self, text):
        self.statusBar().showMessage(text, 10000)

    def notify(self, title, text, bad=True):
        icon = QSystemTrayIcon.MessageIcon.Warning if bad else QSystemTrayIcon.MessageIcon.Information
        # the desktop renders notification text as markup: file names and errors must show literally
        self.tray.showMessage(title, plain(text), icon, 10000)

    def selected_rows(self):
        """Selected queue rows. Downloads shown in the table are not part of the queue and are left out."""
        rows = [i.data(ROW_ROLE) for i in self.view.selectionModel().selectedRows()]
        return [r for r in rows if r and r["id"] is not None]

    def _vfs(self, name):
        st = self.states.get(name)
        return st.snap.vfs if st and st.snap else None

    # ------------------------------------------------------------- polling
    def _on_snapshot(self, name, snap):
        st = self.states.get(name)
        if st is None:
            return
        quiet = name in self._quiet
        try:
            events = st.update(snap)
        except (TypeError, ValueError, AttributeError, KeyError, IndexError) as e:
            # an endpoint that answers with something other than rclone's shapes counts as not answering
            snap.ok, snap.error, snap.queue, snap.stats, snap.vfs, snap.transferred = False, f"unexpected answer ({e})", [], {}, None, None
            events = st.update(snap)
        for event in events:
            if event == "superseded":
                self._acknowledge(name, self._errors_ack.get(name, 0) + st.superseded)
                continue
            if event == "restarted":
                self._acknowledge(name, 0)
                self._failed_uploads.pop(name, None)
            # the delay before "not responding" already covers a restart; a mount that stays away is told
            if quiet and event not in ("first", "restarted", "down", "up"):
                continue
            if event == "down":
                self.notify(tr("{0} is not responding").format(name), tr("The mount's remote control did not answer: {0}").format(snap.error))
            elif event == "up":
                self.notify(tr("{0} is back").format(name), tr("The mount is answering again."), bad=False)
            elif event == "stalled":
                self.notify(tr("{0} uploads have stalled").format(name),
                            tr("{0} waiting, but nothing has moved for {1}.").format(plural(len(st.queue), 'file'), human_duration(st.stalled_for)))
            elif event == "recovered":
                self.notify(tr("{0} uploads are moving again").format(name), tr("{0} left.").format(plural(len(st.queue), "file")), bad=False)
            elif event == "error" and time.monotonic() - self._error_notified[name] > ERROR_NOTIFY_EVERY:
                self._error_notified[name] = time.monotonic()
                self.notify(tr("{0} reported an upload error").format(name),
                            str(snap.stats.get("lastError", ""))[:300]
                            + tr("\n\nrclone tries again by itself. If a choice is needed from you, the Problems tab shows it."))
            elif event in ("first", "restarted"):
                self._mount_started(name, snap, event == "restarted")
                self._lift_stale_pause(name)
                self._fetch_about(name)
                if event == "restarted":
                    self._conflict_seen.pop(name, None)
        if snap.transferred is not None:
            fresh = self.activity.add(name, snap.transferred)
            if fresh and self.tabs.currentIndex() == 1:
                self._fill_activity()
            self._transfers_finished(name, [e["path"] for e in fresh if not e["error"]])
            self._settle_errors(name, st, fresh)
        if snap.ok and autorefresh.queue_busy(st.queue, snap.stats):
            self._last_busy[name] = time.monotonic()
        if snap.ok:
            left = self._capture_order.get(name)
            if left is not None:
                if left <= 1:
                    del self._capture_order[name]
                    self._record_order(name)
                else:
                    self._capture_order[name] = left - 1
            self._apply_rules(name)
            self._check_conflicts(name)
            if (name not in self._scanned_once and self.cfg.get("scan_on_launch")
                    and (snap.vfs is not None or snap.vfs_hung)):
                self._scanned_once.add(name)
                self.start_scan([name])
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def refresh(self):
        tray = self.cfg["tray"]
        rows = []
        for name in self.scope_names():
            st = self.states[name]
            if st.snap and st.snap.ok:
                rows += make_rows(name, st.snap.queue, st.snap.stats)
        self.model.set_rows(rows)
        self.view.setColumnHidden(C_MOUNT, self.scope != ALL)

        worst, total, total_bytes = "idle", 0, 0
        for i in range(self.sidebar.count()):
            item = self.sidebar.item(i)
            key = item.data(Qt.ItemDataRole.UserRole)
            if key == ALL or key not in self.states:
                continue
            st = self.states[key]
            total += len(st.queue)
            total_bytes += st.queued_bytes
            if SEVERITY.index(st.state) > SEVERITY.index(worst):
                worst = st.state
            item.setIcon(dot_icon(colour(tray, st.state)))
            item.setText(f"{key}\n{self._summary(st)}")
        if self.sidebar.count():
            all_item = self.sidebar.item(0)
            all_item.setIcon(dot_icon(colour(tray, worst)))
            all_item.setText(tr("All mounts\n{0} queued").format(plural(total, 'file')) if total else tr("All mounts\nUp to date"))

        self._show_header()
        self._show_empty(bool(rows))
        limits = {self.states[n].upload_limit for n in self.scope_names()
                  if self.states[n].snap and self.states[n].snap.ok}
        self.limit_button.setText(tr("Limit: ") + limit_text(limits.pop() if len(limits) == 1 else None if limits else -1))

        self._tray_state = (worst, total, total_bytes)
        self._update_tray_icon()
        animate = worst == "active" and tray.get("animate", True) and self.icons.frame_count > 1
        if animate != self._anim.isActive():
            self._anim.start() if animate else self._anim.stop()
        lines = [f"{n}: {self._summary(s).replace(chr(10), ', ')}" for n, s in self.states.items() if s.state != "idle"]
        unqueued = sum(len(r.unqueued) for r in self.scans.values())
        if unqueued:
            lines.append(tr("{0} not uploaded and not queued").format(plural(unqueued, 'file')))
        held = sum(len(c) for c in self.conflicts.values())
        if held:
            lines.append(tr("{0} held: see the Problems tab").format(plural(held, 'conflict')))
        lines += self._limit_notes()
        if total:
            lines.insert(0, tr("{0}, {1} left to upload").format(plural(total, 'file'), human_size(total_bytes)))
        self.tray.setToolTip(APP_NAME + "\n" + ("\n".join(lines) if lines else tr("Everything is uploaded")))
        self._watch_sending()
        self._update_actions()
        self._export_overlay_state()
        if self.flyout.isVisible():
            self._fill_flyout()

    def _update_tray_icon(self):
        state, total, size = self._tray_state
        self.tray.setIcon(self.icons.icon(state, total, self._frame, size))

    def _animate(self):
        self._frame = (self._frame + 1) % self.icons.frame_count
        self._update_tray_icon()

    def _summary(self, st):
        state = st.state
        if state == "down":
            return tr("Not responding")
        if not st.queue:
            if state == "errors":
                return tr("Recent errors")
            if st.snap is None:
                return tr("Connecting…")
            about = self.about.get(st.mount.name) or {}
            if about.get("total") and about.get("free") is not None and about["free"] / about["total"] < 0.05:
                return tr("Up to date · only {0} free").format(human_size(about['free']))
            cache = st.cache_used
            return tr("Up to date") + (tr(" · cache {0}").format(human_size(cache[0])) if cache and cache[0] else "")
        text = f"{plural(len(st.queue), 'file')} · {human_size(st.queued_bytes)}"
        if state == "stalled":
            return text + tr("\nStalled for {0}").format(human_duration(st.stalled_for))
        if state == "paused":
            return text + tr("\nPaused")
        return text + (f"\n{human_rate(st.rate)}" if st.rate else "")

    def _scan_note(self, name):
        """One line about the last cache check, only when it found something the user should know."""
        res = self.scans.get(name)
        if res is None:
            return ""
        when = time.strftime("%H:%M", time.localtime(res.when))
        warn = colour(self.cfg["tray"], "stalled").name()
        if res.error:
            return tr("Cache check at {0} failed: {1}").format(when, plain(res.error))
        if res.unqueued:
            return (tr("<span style='color:{0}'><b>{1} not uploaded and not in the queue</b></span> (cache check at {2}). <a href='scan'>Show them</a>").format(warn, plural(len(res.unqueued), 'file'), when))
        return ""

    def _settle_errors(self, name, st, fresh):
        """When every upload that failed has since gone through, the mount is no longer flagged."""
        failed = self._failed_uploads.setdefault(name, set())
        had = bool(failed)
        for e in fresh:
            if e["dir"] != "up":
                continue
            if e["error"] and not superseded(e["error"]):
                failed.add(e["path"])
            else:
                failed.discard(e["path"])
        if had and not failed:
            st.clear_errors()
            self._acknowledge(name, st.errors)

    def _acknowledge(self, name, count):
        """Errors up to this count need no more attention. Remembered, so the note stays away after a restart of rclonefox."""
        self._errors_ack[name] = count
        w = self.wanted.of(name)
        if w["errors_ack"] != count:
            w["errors_ack"] = count
            self.wanted.save()

    def _error_note(self, name, st):
        """Errors rclone has counted, until the user dismisses them. Loud only while they are fresh."""
        count = st.errors
        if count < self._errors_ack.get(name, 0):
            self._acknowledge(name, 0)          # the mount restarted and counts from zero again
        fresh = count - self._errors_ack.get(name, 0)
        if fresh <= 0:
            return ""
        last = str(st.snap.stats.get("lastError") or "")
        text = plural(fresh, "error") + (tr(" in the last minutes") if st.state == "errors" else tr(" earlier"))
        if last:
            text += tr(", the last one: {0}{1}").format(plain(last[:200]), '…' if len(last) > 200 else '')
        text += tr(" · <a href='problems'>Details</a> · <a href='ack:{0}'>Dismiss</a>").format(quote(name, safe=""))
        return text if st.state == "errors" else f"<span style='color:gray'>{text}</span>"

    def _show_header(self):
        names = self.scope_names()
        states = [self.states[n] for n in names]
        tray = self.cfg["tray"]
        warn = colour(tray, "stalled").name()
        files = sum(len(s.queue) for s in states)
        size = sum(s.queued_bytes for s in states)
        uploading = sum(1 for s in states for q in s.queue if q.get("uploading"))
        rate = sum(s.rate for s in states)
        single = self.scope != ALL and len(states) == 1
        st = states[0] if single else None
        notes = []

        # --- upload queue
        if files:
            detail = tr("{0} uploading").format(uploading)
            if rate:
                detail += tr(" · {0} · about {1} left").format(human_rate(rate), human_duration(size / rate))
            queue = {"value": f"{plural(files, 'file')} · {human_size(size)}", "sub": detail}
        else:
            last = next((e for e in reversed(self.activity.entries)
                         if e["dir"] == "up" and not e["error"] and e["mount"] in names), None)
            queue = {"value": tr("Everything is uploaded"),
                     "sub": (tr("Last upload ") + i18n.strftime("%d %b %H:%M", time.localtime(last["t"]))) if last else ""}

        # --- local cache
        used = [s.cache_used for s in states if s.cache_used]
        freeable = sum(self.scans[n].clean_bytes for n in names if n in self.scans and not self.scans[n].error)
        if used:
            total_used, total_cap = sum(u for u, _ in used), sum(c for _, c in used)
            sub = tr("{0} can be freed").format(human_size(freeable)) if freeable else ""
            if any(n in self._scanning for n in names):
                sub = tr("Checking the cache…")
            out = [n for n in names if ((self._vfs(n) or {}).get("diskCache") or {}).get("outOfSpace")]
            if out:
                sub = tr("<span style='color:{0}'><b>Out of space</b></span>").format(warn)
            cache = {"value": human_size(total_used) + (tr(" of {0}").format(human_size(total_cap)) if total_cap else ""),
                     "sub": sub, "fraction": total_used / total_cap if total_cap else None}
        else:
            hung = single and st.snap is not None and st.snap.vfs_hung
            cache = {"value": "…", "sub": tr("Cache details are not answering") if hung else ""}

        # --- third card: the remote's storage for one mount, the mounts themselves for all
        if single:
            title = (f"<b>{plain(names[0])}</b> — <span style='color:{colour(tray, st.state).name()}'><b>"
                     f"{STATES[st.state]}"
                     + (tr(" for {0}").format(human_duration(st.stalled_for)) if st.state == "stalled" else "") + "</b></span>")
            a = self.about.get(names[0]) or {}
            if a.get("used") is not None or a.get("free") is not None:
                total, free, taken = a.get("total"), a.get("free"), a.get("used")
                if taken is None and total and free is not None:
                    taken = total - free
                value = (tr("{0} used").format(human_size(taken)) if taken is not None else tr("{0} free").format(human_size(free)))
                sub = tr("{0} free").format(human_size(free)) if free is not None and taken is not None else ""
                if total and free is not None and free / total < 0.05:
                    sub = f"<span style='color:{warn}'><b>{sub}</b></span>"
                third = {"title": tr("Remote storage"), "value": value + (tr(" of {0}").format(human_size(total)) if total else ""),
                         "sub": sub, "fraction": taken / total if total and taken is not None else None}
            else:
                third = {"title": tr("Remote storage"), "value": "…" if st.snap is None or st.snap.ok else "—",
                         "sub": "" if st.snap is None or st.snap.ok else tr("Not available")}
            if st.snap is None:
                notes.append(tr("Waiting for the first answer…"))
            elif not st.snap.ok:
                notes.append(tr("<span style='color:{0}'>The mount does not answer: {1}</span>").format(colour(tray, 'down').name(), plain(st.snap.error)))
            else:
                reads = sum(1 for r in make_rows(names[0], st.snap.queue, st.snap.stats) if r.get("down"))
                if reads:
                    notes.append(tr("{0} in progress").format(plural(reads, 'download')))
                notes += self._limit_notes(names[0])
                reread = self._reread_note(names[0])
                if reread:
                    notes.append(reread)
                disk = (st.snap.vfs or {}).get("diskCache") or {}
                if disk.get("erroredFiles"):
                    notes.append(tr("{0} in the cache could not be uploaded and are being retried").format(plural(disk['erroredFiles'], 'file')))
                notes += [n for n in (self._scan_note(names[0]), self._error_note(names[0], st)) if n]
        else:
            title = tr("<b>All mounts</b>")
            bad = [(n, s) for n, s in self.states.items() if s.state in ("down", "stalled", "errors")]
            ok_count = sum(1 for s in self.states.values() if s.snap and s.snap.ok)
            third = {"title": tr("Mounts"),
                     "value": (tr("{0} of {1} connected").format(ok_count, len(self.states)) if ok_count != len(self.states)
                               else tr("{0} connected").format(plural(len(self.states), "mount"))) if self.states else tr("None yet"),
                     "sub": ", ".join(f"{plain(n)}: {STATES[s.state]}" for n, s in bad)
                            if bad else (tr("All running normally") if self.states else "")}
            if bad:
                third["sub"] = f"<span style='color:{warn}'>{third['sub']}</span>"
            unqueued = {n: len(r.unqueued) for n, r in self.scans.items() if r.unqueued}
            if unqueued:
                notes.append(tr("<span style='color:{0}'><b>Not uploaded and not queued: ").format(warn)
                             + ", ".join(f"{plain(n)} {c:,}" for n, c in unqueued.items())
                             + tr("</b></span> · <a href='scan'>Show them</a>"))
            notes += self._limit_notes()
        self.header.show_summary(title, [queue, cache, third], notes)

    def _limit_notes(self, name=None):
        """Why uploads are paused or slowed by rclonefox itself, for the tray tooltip and the header."""
        notes = []
        if self._auto_paused and (name is None or self.states[name].paused):
            notes.append(tr("Paused automatically: {0}").format(self._auto_paused))
        held = schedule.timed_pause(self.cfg.get("pause_until"))
        if held and held[0] > time.time() and (name is None or name in held[1]):
            notes.append(tr("Paused until {0}").format(self._clock(held[0])))
        rate = self.cfg["upload_schedule"]["rate"]
        if self._schedule_until and not self._auto_paused and any(
                self._auto_target(n, None, rate) for n in ([name] if name else self.states)):
            notes.append(tr("Upload schedule: limit of {0} until {1}").format(
                self.cfg["upload_schedule"]["rate"], self._clock(self._schedule_until.timestamp())))
        return notes

    def _reread_note(self, name):
        """When the folders were last read again from the server (see autorefresh)."""
        tracker = self._trackers.get(name)
        if tracker is None or tracker.notices:
            return ""
        now, parts = time.time(), []
        if tracker.last_in_use:
            parts.append(tr("folders in use {0} ago").format(human_duration(now - tracker.last_in_use)))
        if tracker.sweep_started:
            parts.append(tr("whole mount under way, {0} so far").format(plural(tracker.sweep_read, "folder")))
        elif self._sweeps.get(name):
            parts.append(tr("whole mount {0} ago").format(human_duration(now - self._sweeps[name])))
        return tr("Read again from the server: {0}").format(", ".join(parts)) if parts else ""

    def _header_link(self, target):
        if target == "scan":
            self._show_scan()
        elif target == "problems":
            self.tabs.setCurrentIndex(2)
        elif target.startswith("ack:"):
            for name, st in self.states.items():
                if quote(name, safe="") == target[4:]:
                    self._acknowledge(name, st.errors)
                    st.clear_errors()
                    self._failed_uploads.pop(name, None)
            self.refresh()

    def _show_empty(self, has_rows):
        """An empty queue says so, instead of showing an empty table."""
        self.queue_stack.setCurrentIndex(0 if has_rows else 1)
        if has_rows:
            return
        names = self.scope_names()
        states = [self.states[n] for n in names]
        down = [n for n in names if self.states[n].snap is not None and not self.states[n].snap.ok]
        waiting = [n for n in names if self.states[n].snap is None]
        size = self.icons.icon("idle").pixmap(72, 72)
        if not names:
            self.empty.show_message(size, tr("No mounts yet"), tr("Add an account from the Mount menu to get started."))
        elif down and len(down) == len(names):
            self.empty.show_message(self.icons.icon("down").pixmap(72, 72),
                                    tr("{0} is not responding").format(down[0]) if len(down) == 1 else tr("The mounts are not responding"),
                                    tr("The queue shows again as soon as the mount answers. Mount > Restart mount starts it afresh.")
                                    if all(reachable(self.mounts[n]) for n in down if n in self.mounts) else
                                    tr("The Flatpak version only reaches mounts whose remote control listens in the rclonefox folder of the runtime directory. In Mount > Mount options, set --rc-addr to {0} and restart the mount.").format("unix://%t/rclonefox/rclone-NAME.sock"))
        elif waiting and len(waiting) == len(names):
            self.empty.show_message(size, tr("Connecting…"), "")
        else:
            freeable = sum(self.scans[n].clean_bytes for n in names if n in self.scans and not self.scans[n].error)
            last = next((e for e in reversed(self.activity.entries)
                         if e["dir"] == "up" and not e["error"] and e["mount"] in names), None)
            lines = []
            if last:
                lines.append(tr("Last upload: {0}, ").format(os.path.basename(last['path']))
                             + i18n.strftime("%d %b at %H:%M", time.localtime(last["t"])))
            if down:
                lines.append(tr("Not responding: ") + ", ".join(down))
            if freeable:
                lines.append(tr("{0} of uploaded files are still kept in the local cache.").format(human_size(freeable)))
            self.empty.show_message(size, tr("Everything is uploaded"), "\n".join(lines))
        self.empty_free.setVisible(bool(self.current_mount() and self.current_mount().source and states
                                        and states[0].snap is not None and states[0].snap.ok))
        self.empty_recent.setVisible(bool(self.activity.entries))

    def _scope_changed(self, item, _old=None):
        if item:
            self.scope = item.data(Qt.ItemDataRole.UserRole)
            self.view.clearSelection()
            self.refresh()
            self._tab_changed(self.tabs.currentIndex())

    def _update_actions(self, *_):
        rows = self.selected_rows()
        movable = [r for r in rows if not r["uploading"]]
        held = [r for r in movable if r["expiry"] >= rc.HELD_ABOVE]
        self.act_first.setEnabled(bool(movable))
        self.act_back.setEnabled(bool(movable))
        self.act_hold.setEnabled(len(movable) > len(held))
        self.act_release.setEnabled(bool(held))
        one_row = len(rows) == 1
        for act in (self.act_folder, self.act_rule_folder):
            act.setEnabled(one_row)
        for act in (self.act_type, self.act_rule_type):
            act.setEnabled(one_row and bool(rows[0]["ext"]))
        self.act_open.setEnabled(one_row and bool(self.mounts[rows[0]["mount"]].mountpoint))
        self.act_copy.setEnabled(bool(rows))
        m = self.current_mount()
        has_unit = bool(m and m.unit)
        for act in (self.act_edit, self.act_restart, self.act_remove):
            act.setEnabled(has_unit)
        self.act_free.setEnabled(bool(m.source if m else any(x.source for x in self.mounts.values())))
        self.act_mount_folder.setEnabled(bool(m and m.mountpoint))
        self.act_scan_show.setEnabled(bool(self.scans))

    def _context_menu(self, pos):
        if not self.view.indexAt(pos).isValid():
            return
        rows = self.selected_rows()
        if len(rows) == 1:
            ext = rows[0]["ext"]
            self.act_type.setText(tr("Upload all .{0} files first").format(ext) if ext else tr("Upload this file type first"))
            self.act_rule_type.setText(tr("Always upload .{0} files first").format(ext) if ext else tr("Always upload this file type first"))
        menu = QMenu(self)
        menu.addActions([self.act_first, self.act_back, self.act_folder, self.act_type])
        menu.addSeparator()
        menu.addActions([self.act_hold, self.act_release])
        menu.addSeparator()
        menu.addActions([self.act_rule_folder, self.act_rule_type, self.act_rules])
        menu.addSeparator()
        menu.addActions([self.act_open, self.act_copy])
        menu.exec(self.view.viewport().mapToGlobal(pos))

    def _reorder(self, action, selection=None, quiet=False):
        """Apply a queue change. selection is {mount: ids}; defaults to the selected rows."""
        if selection is None:
            selection = defaultdict(list)
            for r in self.selected_rows():
                selection[r["mount"]].append(r["id"])
        jobs = []
        for name, ids in selection.items():
            if name in self.states:
                pairs = rc.plan(action, self.states[name].queue, ids)
                if pairs:
                    jobs.append((self.mounts[name], pairs))
                    self._remember(name, action, {i for i, _ in pairs})
        if not jobs:
            if not quiet:
                self.say(tr("Nothing to change: files that are already uploading cannot be moved."))
            return
        self._send(jobs, lambda done, skipped: f"{plural(done, 'file')} {DONE_TEXT[action]}"
                   + (tr("; {0} had already uploaded").format(skipped) if skipped else ""))

    def _send(self, jobs, message):
        """Run [(mount, [(id, expiry)])] in the background and report with message(done, skipped)."""
        def work():
            done = skipped = 0
            for mount, pairs in jobs:
                d, s = rc.set_expiries(mount, pairs)
                done, skipped = done + d, skipped + s
            return done, skipped

        def finished(result, error):
            for mount, _ in jobs:
                if mount.name in self.pollers:
                    self.pollers[mount.name].poke()
            self.say(tr("Could not change the queue: {0}").format(error) if error else message(*result))

        self.say(tr("Updating the queue…"))
        self.run(work, finished)

    def _reorder_by(self, how):
        selection = {}
        if how == "table":
            for r in self.model.rows():
                if r["id"] is not None:
                    selection.setdefault(r["mount"], []).append(r["id"])
        else:
            for name in self.scope_names():
                st = self.states[name]
                if st.snap and st.snap.ok:
                    rows = sorted(make_rows(name, st.snap.queue, {}), key=ORDER_KEYS[how])
                    selection[name] = [r["id"] for r in rows]
        self._reorder("order", selection)

    def _folder_first(self):
        rows = self.selected_rows()
        if len(rows) != 1:
            return
        r = rows[0]
        prefix = r["folder"] + "/" if r["folder"] else ""
        ids = [q["id"] for q in self.states[r["mount"]].queue if q["name"].startswith(prefix)]
        self._reorder("first", {r["mount"]: ids})

    def _type_first(self):
        rows = self.selected_rows()
        if len(rows) != 1 or not rows[0]["ext"]:
            return
        suffix = "." + rows[0]["ext"]
        ids = [q["id"] for q in self.states[rows[0]["mount"]].queue if q["name"].lower().endswith(suffix)]
        self._reorder("first", {rows[0]["mount"]: ids})

    def _open_folder(self):
        rows = self.selected_rows()
        if len(rows) == 1 and self.mounts[rows[0]["mount"]].mountpoint:
            path = os.path.join(self.mounts[rows[0]["mount"]].mountpoint, rows[0]["folder"])
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _copy_path(self):
        rows = self.selected_rows()
        if rows:
            QApplication.clipboard().setText("\n".join(
                os.path.join(self.mounts[r["mount"]].mountpoint or r["mount"] + ":", r["path"]) for r in rows))

    def _set_limit(self, rate, scope=None, names=None, remember=True, timed=False, over_schedule=False):
        """Set the upload limit. remember=False is for automatic pauses, which must not replace the user's choice.

        timed: set by a pause for a while, starting or ending. Any other choice takes the mounts out of
        such a pause. over_schedule: "no limit" chosen by hand wins over the upload schedule until its
        period ends.
        """
        names = names if names is not None else self.scope_names(scope)
        if not names:
            return
        value = rate if rate == "off" else f"{rate}:off"    # limit uploads only, leave reads alone
        targets = [(n, self.mounts[n]) for n in names]

        def work():
            failed = []
            for n, m in targets:
                try:
                    rc.call(m, "core/bwlimit", {"rate": value})
                except rc.RcError as e:
                    failed.append(f"{n} ({e})")
            return failed

        def finished(failed, error):
            for n in names:
                if n in self.pollers:
                    self.pollers[n].poke()
            target = tr("all mounts") if len(names) > 1 else names[0] if names else ""
            label = next((l for l, r in LIMITS if r == rate), rate)
            if not error and remember:
                done = [n for n in names if not any(f.startswith(n + " (") for f in failed)]
                for n in done:
                    w = self.wanted.of(n)
                    if rate == PAUSE_RATE:
                        if w["limit"] != PAUSE_RATE:
                            w["before_pause"] = w["limit"] or "off"
                    else:
                        w["before_pause"] = None
                    w["limit"] = None if rate == "off" else rate
                    if over_schedule or rate != "off":
                        w["schedule_off_until"] = (self._schedule_until.timestamp()
                                                   if rate == "off" and self._schedule_until else 0)
                self.wanted.save()
                if not timed:
                    self._leave_timed_pause(done)
            if not remember and not (error or failed):
                return
            if error or failed:
                self.say(tr("Could not set the limit on ") + (", ".join(failed) if failed else str(error)))
            else:
                self.say(tr("Upload limit for {0}: {1}").format(target, label))

        self.run(work, finished)

    def _custom_limit(self):
        text, ok = QInputDialog.getText(self, tr("Upload limit"), tr("Limit per mount, for example 500k or 2.5M:"))
        if ok and text.strip():
            self._set_limit(text.strip())

    # --------------------------------------------------------------- rules
    def _apply_rules(self, name):
        st = self.states[name]
        seen = self._rules_seen.get(name)
        fresh = [q for q in st.queue if not q.get("uploading") and (seen is None or q["id"] not in seen)]
        self._rules_seen[name] = {q["id"] for q in st.queue}
        rules = self.cfg.get("rules") or []
        if not rules or not fresh:
            return
        first, hold = [], []
        for q in fresh:
            rule = config.matching_rule(rules, name, q["name"])
            if not rule:
                continue
            if rule.get("action") == "hold":
                if q["expiry"] < rc.HELD_ABOVE:
                    hold.append(q["id"])
            else:
                first.append(q["id"])
        pairs = rc.plan("first", st.queue, first) + rc.plan("hold", st.queue, hold)
        if pairs:
            self._send([(self.mounts[name], pairs)],
                       lambda done, _s: tr("Priority rules on {0}: {1:,} to the front, {2:,} held").format(name, len(first), len(hold)))

    def _rules_changed(self):
        self._rules_seen.clear()        # next snapshot applies the rules to everything queued

    def _add_rule(self, kind):
        rows = self.selected_rows()
        if len(rows) != 1:
            return
        r = rows[0]
        pattern = (r["folder"] + "/*" if r["folder"] else "*") if kind == "folder" else "*." + r["ext"]
        rule = {"mount": r["mount"], "pattern": pattern, "action": "first"}
        if rule not in self.cfg["rules"]:
            self.cfg["rules"].insert(0, rule)
            config.save(self.cfg, only=("rules",))
            self._rules_changed()
        self.say(tr("Rule added: on {0}, files matching {1} always upload first").format(r['mount'], pattern))

    def _edit_rules(self):
        dlg = RulesDialog(self, self.cfg["rules"], list(self.mounts))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.cfg["rules"] = dlg.rules()
            config.save(self.cfg, only=("rules",))
            self._rules_changed()
            self.say(tr("{0} saved").format(plural(len(self.cfg["rules"]), "priority rule")))

    def _config_changed(self, *_):
        """Rules and pins can be changed from outside (the Dolphin menu)."""
        new = config.load()
        if new["rules"] != self.cfg["rules"]:
            self.cfg["rules"] = new["rules"]
            self._rules_changed()
            self.say(tr("Priority rules updated"))
        if new["pins"] != self.cfg["pins"]:
            self.cfg["pins"] = new["pins"]
            self.sync_pins()

    # --------------------------------------------------------------- cache
    def start_scan(self, names=None, show=False):
        names = [n for n in (names or self.scope_names()) if n not in self._scanning and n in self.mounts]
        for name in names:
            mount = self.mounts[name]
            data_dir, meta_dir = self.cache_dirs(name)
            self._scanning.add(name)

            def finished(res, error, name=name):
                self._scanning.discard(name)
                if name not in self.mounts:
                    return
                if error:
                    res = cachescan.ScanResult(when=time.time(), error=str(error))
                self.scans[name] = res
                # remember which remote version each unchanged cached file came from (for conflict checks)
                self._bases[name] = {e.path: e.fingerprint for e in res.clean if e.fingerprint}
                count = len(res.unqueued)
                if count and self._unqueued_notified.get(name) != count:
                    self.notify(tr("{0}: files not uploaded").format(name),
                                tr("{0} in the local cache are not uploaded and not in the upload queue. Open Cache > Show last check for the list.").format(plural(count, 'file')))
                self._unqueued_notified[name] = count
                self.refresh()
                if show and not self._scanning:
                    self._show_scan()

            self.run(lambda m=mount, d=data_dir, md=meta_dir: cachescan.scan(m, d, md), finished)
        if names:
            self.refresh()

    def _show_scan(self):
        wanted = {n: self.scans[n] for n in self.scope_names() if n in self.scans} or self.scans
        ScanDialog(self, wanted).exec()

    def _periodic(self):
        self.start_scan(list(self.mounts))

    def sync_pins(self):
        """Download files marked 'always keep on this device' and keep them fresh in the cache."""
        if self._pin_busy or not self.cfg.get("pins"):
            return
        self._pin_busy = True
        jobs = [(m, self.cache_dirs(n)[1]) for n, m in self.mounts.items()
                if any(p.get("mount") == n for p in self.cfg["pins"])]
        pin_list = list(self.cfg["pins"])

        def work():
            totals = [0, 0, 0, 0]
            for mount, meta_dir in jobs:
                result = pins.sync(mount, pin_list, meta_dir, self.progress.emit, self._stop_work.is_set)
                totals = [a + b for a, b in zip(totals, result)]
            return totals

        def finished(totals, error):
            self._pin_busy = False
            if error:
                self.say(tr("Could not keep files on this device: {0}").format(error))
            elif totals[1] or totals[3]:
                self.say(tr("Kept on this device: downloaded {0} ({1})").format(plural(totals[1], 'file'), human_size(totals[2]))
                         + (tr(", {0} could not be read").format(totals[3]) if totals[3] else ""))

        self.run(work, finished)

    def _busy(self, title, text):
        """A small window that shows a long job is running. Returns it; job_progress updates it."""
        box = QProgressDialog(self)
        box.setWindowTitle(title)
        box.setLabelText(text)
        box.setRange(0, 0)
        box.setMinimumDuration(0)
        box.setMinimumWidth(460)
        box.setAutoClose(False)
        box.setAutoReset(False)
        box.setWindowModality(Qt.WindowModality.WindowModal)
        box.setValue(0)
        self._job_box = box
        return box

    def _job_progress(self, text, done, total):
        box = self._job_box
        if box is None:
            return
        box.setLabelText(text)
        box.setRange(0, total)
        box.setValue(done)
        if total == 0:
            box.setCancelButton(None)       # past the point where stopping is safe

    def _end_busy(self, box):
        if self._job_box is box:
            self._job_box = None
        box.blockSignals(True)      # closing it must not count as pressing Cancel
        box.reset()
        box.close()
        box.deleteLater()

    def _mount_to_free(self, title):
        """The mount shown, or, with all mounts shown, the one the user picks."""
        mount = self.current_mount()
        if mount:
            return mount if mount.source else None
        names = sorted((n for n, m in self.mounts.items() if m.source), key=str.lower)
        if len(names) < 2:
            return self.mounts[names[0]] if names else None

        def kept(n):
            return self.scans[n].clean_bytes if n in self.scans and not self.scans[n].error else 0
        labels = {(tr("{0}: {1} in the local cache").format(n, human_size(kept(n))) if kept(n) else n): n for n in names}
        fullest = max(labels, key=lambda label: kept(labels[label]))
        label, ok = QInputDialog.getItem(self, title, tr("Free up local space on:"), list(labels),
                                         list(labels).index(fullest), False)
        return self.mounts.get(labels.get(label)) if ok else None

    def _free_space(self):
        title = tr("Free up local space")
        mount = self._mount_to_free(title)
        if not mount:
            return
        name = mount.name
        data_dir, meta_dir = self.cache_dirs(name)
        box = self._busy(title, tr("Checking the {0} cache…").format(name))
        box.setCancelButton(None)

        def scanned(res, error):
            self._end_busy(box)
            if error or res.error:
                warn(self, title, str(error or res.error))
                return
            self.scans[name] = res
            keep = [e for e in res.clean if config.is_pinned(self.cfg["pins"], name, e.path)]
            entries = [e for e in res.clean if not config.is_pinned(self.cfg["pins"], name, e.path)]
            if not entries:
                QMessageBox.information(self, title,
                                        tr("Nothing to free: {0} has no uploaded files in its local cache.").format(name))
                return
            dlg = FreeSpaceDialog(self, mount, entries, len(keep))
            if not mount.unit:
                dlg.restart.setChecked(False)
                dlg.restart.setEnabled(False)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._do_free(mount, data_dir, meta_dir, dlg.chosen(), dlg.verify.isChecked(), dlg.restart.isChecked())

        self.run(lambda: cachescan.scan(mount, data_dir, meta_dir), scanned)

    def _do_free(self, mount, data_dir, meta_dir, entries, verify, restart):
        """Confirm with the remote, ask about copies the remote no longer has, then remove."""
        name = mount.name
        title = tr("Free up local space")
        if not verify:
            return self._remove_cached(mount, data_dir, meta_dir, entries, restart, 0, 0)
        self._quiet.add(name)
        stop = threading.Event()
        box = self._busy(title, tr("Confirming files on {0}: folder {1} of {2}").format(name, 1, "…"))
        box.canceled.connect(stop.set)

        def work():
            return cachescan.check_on_remote(
                mount, entries, lambda n, total: self.job_progress.emit(
                    tr("Confirming files on {0}: folder {1} of {2}").format(name, min(n + 1, total), total), n, total), stop)

        def checked(result, error):
            stopped = stop.is_set()
            self._end_busy(box)
            if isinstance(error, cachescan.Cancelled) or stopped:
                self._quiet.discard(name)
                self.say(tr("Cancelled: nothing was removed."))
                return
            if error:
                self._quiet.discard(name)
                warn(self, title, tr("Could not finish on {0}: {1}").format(name, error))
                return
            confirmed, absent, failed = result
            chosen = list(confirmed)
            if absent:
                kinds = (("renamed", tr("{0} probably renamed: the folder holds a file of the same size under "
                                        "another name")),
                         ("folder", tr("{0} in a folder that was renamed, moved or deleted")),
                         ("gone", tr("{0} deleted or moved to another folder")))
                groups = [(text, sorted(e.path for e in absent if e.absent == kind)) for kind, text in kinds]
                groups = [(text.format(plural(len(paths), 'file')), paths) for text, paths in groups if paths]
                ask = QMessageBox(QMessageBox.Icon.Question, title, tr(
                    "{0} in {1} are in the local cache but no longer on {2} under that name. None of them is "
                    "waiting to be uploaded: each one was on {2} and has been renamed, moved or deleted there "
                    "since, from another device or program.").format(
                        human_size(sum(e.disk for e in absent)), plural(len(absent), 'file'), name)
                    + "\n\n" + "\n".join("• " + text for text, _paths in groups) + "\n\n"
                    + tr("If that was on purpose, these copies only take up space; if not, they are the last "
                         "copy.\n\nRemove them as well?"), parent=self)
                ask.setTextFormat(Qt.TextFormat.PlainText)
                shown, lines = 2000, []
                for text, paths in groups:
                    lines += [text] + ["    " + p for p in paths[:shown]] + [""]
                    shown = max(0, shown - len(paths))
                ask.setDetailedText("\n".join(lines).rstrip())
                yes = ask.addButton(tr("Remove them too"), QMessageBox.ButtonRole.DestructiveRole)
                keep = ask.addButton(tr("Keep them"), QMessageBox.ButtonRole.RejectRole)
                ask.setDefaultButton(keep)
                ask.setEscapeButton(keep)
                ask.exec()
                if ask.clickedButton() is yes:
                    chosen += absent
            if not chosen:
                self._quiet.discard(name)
                QMessageBox.information(self, title, tr("Nothing was removed from {0}.").format(name)
                                        + self._unconfirmed_note(len(entries), failed))
                return
            self._remove_cached(mount, data_dir, meta_dir, chosen, restart, len(entries) - len(chosen), failed)

        self.run(work, checked)

    @staticmethod
    def _unconfirmed_note(unconfirmed, failed):
        if not unconfirmed:
            return ""
        return (tr(" {0} could not be confirmed on the remote and were kept").format(plural(unconfirmed, 'file'))
                + (tr(" ({0} could not be listed).").format(plural(failed, 'folder')) if failed else "."))

    def _remove_cached(self, mount, data_dir, meta_dir, chosen, restart, unconfirmed, failed):
        name = mount.name
        title = tr("Free up local space")
        self._quiet.add(name)           # the mount restarting on purpose is not news
        box = self._busy(title, tr("Removing {0:,} cached files from {1}…").format(len(chosen), name))
        box.setCancelButton(None)

        def finished(result, error):
            self._end_busy(box)
            QTimer.singleShot(20000, lambda: self._quiet.discard(name))
            if name in self.pollers:
                self.pollers[name].poke()
            if error:
                warn(self, title, tr("Could not finish on {0}: {1}").format(name, error))
                return
            removed, freed, back = result
            text = (tr("Freed {0} by removing {1} from {2}.").format(human_size(freed), plural(removed, 'cached file'), name)
                    + self._unconfirmed_note(unconfirmed, failed))
            skipped = len(chosen) - removed
            if skipped > 0:
                text += " " + tr("{0} in use or changed meanwhile were left alone.").format(plural(skipped, 'file'))
            renamed = sum(1 for e in chosen if e.found_as)
            if renamed:
                text += " " + tr("{0} among those removed had been renamed on {1}: the same content is there "
                                 "under another name, as its checksum shows.").format(plural(renamed, 'file'), name)
            if restart and not back:
                text += "\n\n" + tr("{0} was started again but its folder is still empty: rclone is waiting for the "
                                    "storage to answer. The files will appear by themselves once it does.").format(name)
            self.say(text.replace("\n\n", " "))
            self.start_scan([name])
            if self.isVisible():
                (QMessageBox.information if back or not restart else QMessageBox.warning)(self, title, text)
            else:
                self.notify(tr("Local space freed"), text.replace("\n\n", " "), bad=bool(restart and not back))

        def work():
            removed, freed = cachescan.free_space(mount, data_dir, meta_dir, chosen, restart)
            if not restart:
                return removed, freed, True
            self.job_progress.emit(tr("Waiting for {0} to be mounted again…").format(name), 0, 0)
            return removed, freed, cachescan.wait_mounted(mount)

        self.run(work, finished)

    # ------------------------------------------------------- mount actions
    def _mount_task(self, text, fn, done_text):
        self.say(text)

        def finished(_result, error):
            if error:
                warn(self, APP_NAME, tr("{0} failed:\n\n{1}").format(text.rstrip('…'), error))
            else:
                self.say(done_text)
            self.reload_mounts()
            for p in self.pollers.values():
                p.poke()

        self.run(fn, finished)

    def _new_mount(self):
        try:
            remotes = {n: k for n, k in mountlib.list_remotes().items()
                       if not (mountlib.UNIT_DIR / mountlib.unit_name(n)).exists()}
        except (RuntimeError, OSError) as e:
            warn(self, tr("New mount"), tr("Could not list rclone remotes: {0}").format(e))
            return
        if not remotes:
            QMessageBox.information(self, tr("New mount"), tr("Every remote in your rclone configuration already has a mount. Add a remote with \"rclone config\" first."))
            return
        dlg = MountDialog(self, remotes=remotes)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        remote, sub, flags, login = dlg.remote.currentData(), dlg.subpath.text(), dlg.clean, dlg.login.isChecked()
        self._mount_task(tr("Creating the mount for {0}…").format(remote),
                         lambda: mountlib.create(remote, sub, flags, login),
                         tr("{0} is mounted at ~/{1}/{2}").format(remote, mountlib.MOUNT_ROOT, remote))

    def _add_nextcloud(self):
        try:
            existing = mountlib.list_remotes()
        except (RuntimeError, OSError) as e:
            warn(self, tr("Add a Nextcloud account"), tr("Could not read rclone's remotes: {0}").format(e))
            return
        live = [m for n, m in self.mounts.items() if self.states[n].snap and self.states[n].snap.ok]
        dlg = NextcloudDialog(self, existing, live)
        dlg.exec()
        if dlg.created:
            self.reload_mounts()
            where = tr(" and mounted at ~/{0}/{1}").format(mountlib.MOUNT_ROOT, dlg.created) if dlg.mounted else ""
            self.say(tr("Nextcloud account {0} saved{1}").format(dlg.created, where))
            QTimer.singleShot(4000, self.reload_mounts)

    def _edit_mount(self):
        mount = self.current_mount()
        if not mount or not mount.unit:
            return
        try:
            dlg = MountDialog(self, mount=mount, cfg=self.cfg)
        except (OSError, TypeError) as e:
            warn(self, tr("Mount options"), tr("Could not read {0}: {1}").format(mount.unit, e))
            return
        was_enabled = dlg.login.isChecked()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        own = dlg.refresh_settings()

        def set_own(cfg):
            if own is None:
                cfg["mount_refresh"].pop(mount.name, None)
            else:
                cfg["mount_refresh"][mount.name] = own

        if own != self.cfg["mount_refresh"].get(mount.name):
            self.cfg["mount_refresh"] = config.update(set_own)["mount_refresh"]
            self.say(tr("Intervals saved for {0}").format(mount.name))
        source, flags, restart, login = dlg.source.text().strip(), dlg.clean, dlg.restart.isChecked(), dlg.login.isChecked()
        if not dlg.unit_changed():
            # nothing to write: the mount is not restarted, which would interrupt its uploads for nothing
            if login != was_enabled:
                self._mount_task(tr("Saving options for {0}…").format(mount.name),
                                 lambda: mountlib.set_enabled(mount.unit, login), tr("Options saved for {0}").format(mount.name))
            return
        if restart:
            self._quiet.add(mount.name)
            QTimer.singleShot(30000, lambda: self._quiet.discard(mount.name))

        def work():
            mountlib.update(mount.unit, source, flags, restart)
            if login != was_enabled:
                mountlib.set_enabled(mount.unit, login)

        self._mount_task(tr("Saving options for {0}…").format(mount.name), work,
                         tr("Options saved for {0}").format(mount.name) + ("" if restart else tr("; they apply at the next restart")))

    def _restart_mount(self):
        mount = self.current_mount()
        if not mount or not mount.unit:
            return
        answer = QMessageBox.question(
            self, tr("Restart mount"),
            tr("Restart {0}?\n\nQueued files stay in the cache and are queued again afterwards, but uploads in progress start over, and holds, custom order and the speed limit are lost. Programs with files open on the mount will lose access to them.").format(mount.unit))
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._quiet.add(mount.name)
        QTimer.singleShot(30000, lambda: self._quiet.discard(mount.name))
        self._mount_task(tr("Restarting {0}…").format(mount.unit), lambda: mountlib.systemctl("restart", mount.unit),
                         tr("{0} restarted").format(mount.unit))

    def _remove_mount(self):
        mount = self.current_mount()
        if not mount or not mount.unit:
            return
        waiting = len(self.states[mount.name].queue)
        text = (tr("Remove the mount service {0}?\n\nThe mount is stopped and no longer starts at login. The remote itself, its rclone configuration and the local cache are left alone.").format(mount.unit))
        if waiting:
            text += (tr("\n\n{0} are still waiting to upload. They stay in the local cache and only upload if you create this mount again.").format(plural(waiting, 'file')))
        if QMessageBox.question(self, tr("Remove mount"), text) != QMessageBox.StandardButton.Yes:
            return
        self._quiet.add(mount.name)
        QTimer.singleShot(60000, lambda n=mount.name: self._quiet.discard(n))
        mountpoint = mount.mountpoint
        self._mount_task(tr("Removing {0}…").format(mount.unit), lambda: mountlib.remove(mount.unit, mountpoint),
                         tr("{0} removed").format(mount.unit))

    # ---------------------------------------- remembered state and restarts
    def cache_dirs(self, name):
        """(data dir, metadata dir) of a mount's cache; looked up once it can be known."""
        found = self._dirs.get(name)
        if not found or not found[1]:
            found = cachescan.cache_dirs(self.mounts[name], self._vfs(name))
            self._dirs[name] = found
        return found

    def _remember(self, name, action, ids):
        """Note what the user asked for, by file path, so it can be applied again after a restart."""
        w = self.wanted.of(name)
        paths = {q["name"] for q in self.states[name].queue if q["id"] in ids}
        if action == "hold":
            w["held"] = sorted(set(w["held"]) | paths)
        else:
            w["held"] = sorted(set(w["held"]) - paths)      # releasing or moving a held file frees it
            if action != "release":
                self._capture_order[name] = 2               # record the resulting order once it shows
        self.wanted.save()

    def _record_order(self, name):
        st, w = self.states[name], self.wanted.of(name)
        queued = {q["name"] for q in st.queue}
        waiting = sorted((q for q in st.queue if not q.get("uploading") and q["expiry"] < rc.HELD_ABOVE),
                         key=lambda q: q["expiry"])
        w["order"] = [q["name"] for q in waiting][:5000]
        w["held"] = [p for p in w["held"] if p in queued]
        self.wanted.save()

    def _mount_started(self, name, snap, restarted):
        """First answer from a mount, or its rclone process was restarted: put back what rclone forgot."""
        w = self.wanted.of(name)
        started = time.time() - (snap.stats.get("elapsedTime", 0) or 0)
        was = w.get("started")
        new_process = restarted or (was is not None and abs(started - was) > 15)
        w["started"] = started
        if new_process or was is None:
            w["errors_ack"] = 0
        self._errors_ack[name] = w["errors_ack"]      # same rclone process as last time: what was dismissed stays so
        self.wanted.save()
        if not new_process:
            return
        if restarted:
            self._rules_seen.pop(name, None)        # rules apply again to everything queued
        # give rclone a moment to rebuild its queue from the cache before touching it
        QTimer.singleShot(8000 if restarted else 2000, lambda: self._restore(name))

    def _restore(self, name):
        st = self.states.get(name)
        if st is None or not st.snap or not st.snap.ok:
            return
        mount, w = self.mounts[name], self.wanted.of(name)
        queue = st.queue
        by_name = {q["name"]: q for q in queue}
        order_ids = [by_name[p]["id"] for p in w["order"] if p in by_name]
        held_ids = [by_name[p]["id"] for p in w["held"]
                    if p in by_name and by_name[p]["expiry"] < rc.HELD_ABOVE and not by_name[p].get("uploading")]
        pairs = (rc.plan("order", queue, order_ids) if order_ids else []) + rc.plan("hold", queue, held_ids)
        limit = w.get("limit")
        if not pairs and not limit:
            return

        def work():
            if limit:
                rc.call(mount, "core/bwlimit", {"rate": f"{limit}:off"})
            return rc.set_expiries(mount, pairs) if pairs else (0, 0)

        def finished(_result, error):
            if name in self.pollers:
                self.pollers[name].poke()
            if error:
                self.say(tr("Could not restore the queue settings on {0}: {1}").format(name, error))
                return
            parts = []
            if limit:
                parts.append(tr("upload paused") if limit == PAUSE_RATE else tr("speed limit {0}").format(limit))
            if held_ids:
                parts.append(plural(len(held_ids), "held file"))
            if order_ids:
                parts.append(tr("upload order"))
            self.say(tr("Restored on {0} after its restart: ").format(name) + ", ".join(parts))

        self.run(work, finished)

    def _export_overlay_state(self):
        """Tell the Dolphin status-icon plugin what is queued, cached and kept."""
        mounts = []
        for name, m in self.mounts.items():
            if not m.mountpoint:
                continue
            data_dir, meta_dir = self.cache_dirs(name) if self.states[name].snap else (None, None)
            mounts.append({"name": name, "root": os.path.abspath(m.mountpoint), "data": data_dir or "",
                           "nextcloud": getattr(self.services.get(name), "key", "") == "nextcloud",
                           "service": getattr(self.services.get(name), "name", ""),
                           "actions": online.labels(self.services[name]) if name in self.services else [],
                           "meta": meta_dir or "",
                           "queued": sorted(q["name"] for q in self.states[name].queue)})
        kept = sorted(os.path.join(os.path.abspath(self.mounts[p["mount"]].mountpoint), p.get("path", "")).rstrip("/")
                      for p in self.cfg["pins"]
                      if p.get("mount") in self.mounts and self.mounts[p["mount"]].mountpoint)
        state = (mounts, kept)
        if state != self._overlay_last:
            self._overlay_last = state
            store.write_overlay_state(mounts, kept)

    # ------------------------------------------------- activity and problems
    def _tab_changed(self, index):
        if index == 1:
            self._fill_activity()
        elif index == 2:
            self._load_problems()

    def _fill_activity(self):
        names = set(self.scope_names())
        rows = [e for e in reversed(self.activity.entries) if e["mount"] in names][:2000]
        self.activity_view.clear()
        items = []
        for e in rows:
            result = (tr("Started over (saved again)") if superseded(e["error"]) else tr("Failed") if e["error"] else
                      {"up": tr("Uploaded"), "down": tr("Downloaded")}.get(e["dir"], tr("Finished")))
            item = QTreeWidgetItem([i18n.strftime("%d %b %H:%M:%S", time.localtime(e["t"])),
                                    os.path.basename(e["path"]), os.path.dirname(e["path"]),
                                    human_size(e["size"]), result, e["mount"]])
            item.setToolTip(4, plain_tip(e["error"] or result))
            item.setTextAlignment(3, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            items.append(item)
        self.activity_view.addTopLevelItems(items)
        self.activity_view.setColumnHidden(5, self.scope != ALL)

    def _fill_recent_menu(self):
        self.recent_menu.clear()
        recent = [e for e in reversed(self.activity.entries) if e["dir"] == "up" and not e["error"]][:10]
        if not recent:
            self.recent_menu.addAction(tr("Nothing yet")).setEnabled(False)
        for e in recent:
            label = f"{os.path.basename(e['path'])}   {time.strftime('%H:%M', time.localtime(e['t']))}   {e['mount']}"
            mount = self.mounts.get(e["mount"])
            act = self.recent_menu.addAction(label.replace("&", "&&"))
            if mount and mount.mountpoint:
                folder = os.path.join(mount.mountpoint, os.path.dirname(e["path"]))
                act.triggered.connect(lambda _c=False, f=folder: QDesktopServices.openUrl(QUrl.fromLocalFile(f)))
            else:
                act.setEnabled(False)

    def _load_problems(self):
        if self._problems_busy:
            self._problems_again = True     # the scope changed meanwhile: read once more afterwards
            return
        self._problems_again = False
        targets = [(n, self.mounts[n].unit) for n in self.scope_names() if n in self.mounts and self.mounts[n].unit]
        self._problems_busy = True
        self.problem_note.setText(tr("Reading the mount logs…"))

        def work():
            found = []
            for name, unit in targets:
                for e in store.read_errors(unit):
                    e["mount"] = name
                    found.append(e)
            return found

        def finished(found, error):
            self._problems_busy = False
            if self._problems_again:
                QTimer.singleShot(0, self._load_problems)
            if error:
                self.problem_note.setText(tr("Could not read the logs: {0}").format(error))
                return
            self._problems = found
            self._fill_problems()

        self.run(work, finished)

    def _fill_problems(self):
        groups = {}
        for e in self._problems:
            g = groups.setdefault((e["mount"], e["path"], e["kind"]), {"n": 0, "t": 0, "message": ""})
            g["n"] += 1
            if e["t"] >= g["t"]:
                g["t"], g["message"] = e["t"], e["message"]
        self.problem_view.clear()
        waiting = past = 0
        items = []
        for mount in self.scope_names():
            st = self.states[mount]
            answering = bool(st.snap and st.snap.ok)
            queued = {q["name"] for q in st.queue}
            held = self.conflicts.get(mount, {})
            for path in [p for p in held if answering and p not in queued]:
                del held[path]          # uploaded, renamed or removed meanwhile (only a mount that answers can tell)
            for path, reason in sorted(held.items()):
                item = QTreeWidgetItem([os.path.basename(path), os.path.dirname(path), tr("Conflict"), "", "",
                                        tr("Held until you choose"), reason, mount])
                detail = reason + tr(". Choose \"Upload my version\" or \"Keep both\".")
                item.setToolTip(6, plain_tip(detail))
                item.setData(0, Qt.ItemDataRole.UserRole, (mount, path, "conflict"))
                item.setData(1, Qt.ItemDataRole.UserRole, detail)
                items.append(item)
                waiting += 1
        names = set(self.scope_names())
        for (mount, path, kind), g in sorted(groups.items(), key=lambda kv: -kv[1]["t"]):
            if mount not in names:
                continue
            queued = mount in self.states and any(q["name"] == path for q in self.states[mount].queue)
            if kind == "up":
                now = tr("Waiting to retry") if queued else tr("No longer queued")
            else:
                now = tr("Retries when opened")
            if kind == "up" and queued:
                waiting += 1
            else:
                past += 1
                if not self.problem_all.isChecked():
                    continue            # nothing to do about it: shown only on request
            item = QTreeWidgetItem([os.path.basename(path), os.path.dirname(path),
                                    tr("Upload") if kind == "up" else tr("Download"), str(g["n"]),
                                    i18n.strftime("%d %b %H:%M", time.localtime(g["t"])), now,
                                    g["message"].replace("\n", " "), mount])
            item.setToolTip(6, plain_tip(g["message"]))
            item.setData(0, Qt.ItemDataRole.UserRole, (mount, path, kind))
            item.setData(1, Qt.ItemDataRole.UserRole, g["message"])
            items.append(item)
        self.problem_view.addTopLevelItems(items)
        self.problem_view.setColumnHidden(7, self.scope != ALL)
        self.tabs.setTabText(2, tr("Problems ({0})").format(waiting) if waiting else tr("Problems"))
        text = (tr("{0} need your attention or are waiting to be tried again.").format(plural(waiting, 'file'))
                if waiting else tr("Nothing needs your attention."))
        if past:
            text += (tr(" {0} from the last 48 hours ").format(plural(past, 'past error'))
                     + (tr("are listed too.") if self.problem_all.isChecked() else tr("are hidden.")))
        self.problem_note.setText(text)
        self.problem_all.setVisible(bool(past))
        for button in (self.mine_button, self.both_button, self.retry_button):
            button.setVisible(bool(waiting))
        self._show_problem_detail()

    def _show_problem_detail(self):
        chosen = self.problem_view.selectedItems()
        if len(chosen) != 1 or not chosen[0].data(0, Qt.ItemDataRole.UserRole):
            self.problem_detail.hide()
            return
        mount, path, _kind = chosen[0].data(0, Qt.ItemDataRole.UserRole)
        self.problem_detail.setText(f"{mount}: {path}\n{chosen[0].data(1, Qt.ItemDataRole.UserRole) or ''}")
        self.problem_detail.show()

    def _retry_problems(self):
        selection = defaultdict(list)
        for item in self.problem_view.selectedItems():
            mount, path, kind = item.data(0, Qt.ItemDataRole.UserRole)
            if kind == "up" and mount in self.states:
                selection[mount] += [q["id"] for q in self.states[mount].queue if q["name"] == path]
        if not any(selection.values()):
            self.say(tr("Select files that are still waiting to retry. Downloads retry when the file is opened."))
            return
        self._reorder("first", selection)

    # ------------------------------------------------ kept on this device
    def _show_pins(self):
        info = {}
        for name, m in self.mounts.items():
            data_dir, meta_dir = self.cache_dirs(name)
            cap = ((self._vfs(name) or {}).get("opt") or {}).get("CacheMaxSize") or 0
            info[name] = {"data": data_dir, "meta": meta_dir, "cap": cap, "unit": m.unit}
        dlg = PinsDialog(self, self.cfg["pins"], info)
        dlg.exec()
        if dlg.pins != self.cfg["pins"]:
            self.cfg["pins"] = dlg.pins
            config.save(self.cfg, only=("pins",))
            self.refresh()
        for name, gib in dlg.raise_to.items():
            self._raise_cache_limit(name, gib)

    def _raise_cache_limit(self, name, gib):
        mount = self.mounts.get(name)
        if mount is None:
            return                      # removed while the dialog was open

        def work():
            _b, source, _mp, flags = mountlib.parse_exec((mountlib.UNIT_DIR / mount.unit).read_text())
            flags = [f for f in flags if not f.startswith("--vfs-cache-max-size")] + [f"--vfs-cache-max-size {gib}G"]
            mountlib.update(mount.unit, source, flags, restart=False)

        self._mount_task(tr("Raising the cache limit for {0}…").format(name), work,
                         tr("{0}: cache limit set to {1} GiB; it applies the next time the mount restarts").format(name, gib))

    # ------------------------------------------- storage, power, conflicts
    def _fetch_about(self, name):
        mount = self.mounts.get(name)
        if not mount or not mount.source:
            return

        def finished(result, error):
            if error or name not in self.mounts:
                return
            self.about[name] = result
            total, free = result.get("total"), result.get("free")
            if total and free is not None and free / total >= 0.05:
                self._low_space_told.discard(name)
            if total and free is not None and free / total < 0.02 and name not in self._low_space_told:
                self._low_space_told.add(name)
                self.notify(tr("{0} is almost full").format(name),
                            tr("Only {0} of {1} is free on the remote.").format(human_size(free), human_size(total)))
            self.refresh()

        self.run(lambda: rc.call(mount, "operations/about", {"fs": mount.source}, timeout=45), finished)

    def _check_power(self):
        """Automatic upload limits, every 20 seconds: a pause for a while that has ended, a pause on a
        metered connection or on battery, and the upload schedule. Each mount goes back to its own limit
        when they end."""
        wanted = self.cfg.get("pause_on_metered") or self.cfg.get("pause_on_battery")
        reason = power.pause_reason(self.cfg) if wanted else None
        if reason != self._auto_paused:
            if reason and not self._auto_paused:
                self.notify(tr("Uploads paused"), tr("Paused automatically: {0}.").format(reason), bad=False)
            elif not reason:
                self.notify(tr("Uploads resumed"), tr("The automatic pause has ended."), bad=False)
            self._auto_paused = reason
        sched = self.cfg.get("upload_schedule") or {}
        until = schedule.window_end(sched)
        if bool(until) != bool(self._schedule_until):
            self.say(tr("Upload schedule: limit of {0} until {1}").format(sched.get("rate"), self._clock(until.timestamp()))
                     if until else tr("Upload schedule: its period has ended"))
        self._schedule_until = until
        pause, scheduled = PAUSE_RATE if reason else None, sched.get("rate") if until else None
        self._end_timed_pause(pause, scheduled)
        self._apply_auto_limits(pause, scheduled)
        self.refresh()

    def _auto_target(self, name, pause, scheduled):
        """The limit rclonefox sets on a mount by itself right now, or None. A pause covers every mount;
        the schedule only those without a limit chosen here, nor one of their own (their service
        file's --bwlimit) that is lower already."""
        if pause:
            return pause
        w = self.wanted.of(name)
        if not scheduled or w["limit"] or w["schedule_off_until"] > time.time():
            return None
        own = (w["auto_prev"] or -1) if w["auto_paused"] else self.states[name].upload_limit
        if 1024 <= own <= (schedule.rate_bytes(scheduled) or 0):
            return None
        return scheduled

    @staticmethod
    def _shows(st, rate):
        """True when rclone reports the mount at this limit."""
        wanted = schedule.rate_bytes(rate)
        if wanted is not None and 0 <= wanted < 1024:
            return st.paused
        return wanted is not None and st.upload_limit == wanted

    def _apply_auto_limits(self, pause, scheduled):
        apply, lift, noted = {}, [], False
        for n, st in self.states.items():
            if not (st.snap and st.snap.ok):
                continue                # a mount not answering is dealt with when it answers again
            w = self.wanted.of(n)
            target = self._auto_target(n, pause, scheduled)
            if target:
                if not w["auto_paused"]:
                    # written down first, so that it can be lifted even if rclonefox is killed meanwhile
                    found = st.upload_limit
                    w["auto_prev"] = int(found) if found >= 1024 else 0
                    w["auto_paused"] = noted = True
                # also catches mounts that restarted and lost it
                if (not st.paused) if target == PAUSE_RATE else st.upload_limit != schedule.rate_bytes(target):
                    apply.setdefault(target, []).append(n)
            elif w["auto_paused"]:
                back = self._limit_after_auto_pause(n)
                if self._shows(st, back):
                    w["auto_paused"], noted = False, True       # lifted, as rclone shows
                else:
                    lift.append(n)      # sent again at the next check until it shows (a call can fail)
                    if schedule.rate_bytes(back) is None:
                        w["auto_paused"], noted = False, True   # a limit we cannot read back: sent once
        if noted:
            self.wanted.save()
        for target, names in apply.items():
            self._set_limit(target, names=names, remember=False)
        for n in lift:
            self._set_limit(self._limit_after_auto_pause(n), names=[n], remember=False)

    def _limit_after_auto_pause(self, name):
        """What a mount goes back to: the limit set here, else the one it had (its own --bwlimit), else none."""
        w = self.wanted.of(name)
        if w["limit"]:
            return w["limit"]
        return f"{w['auto_prev']}B" if w["auto_prev"] else "off"

    def _lift_stale_pause(self, name):
        """A mount (re)started: put back, or lift, what rclonefox set on it by itself (it may be left
        from an earlier run that could not lift it)."""
        if self.wanted.of(name)["auto_paused"] or self._auto_paused or self._schedule_until:
            self._check_power()

    # ---------------------------------------------------- pausing for a while
    @staticmethod
    def _clock(when):
        """A time of day, with "tomorrow" or the date when it is not today."""
        at = datetime.datetime.fromtimestamp(when)
        days = (at.date() - datetime.date.today()).days
        text = at.strftime("%H:%M")
        if days == 0:
            return text
        return tr("tomorrow {0}").format(text) if days == 1 else at.strftime("%Y-%m-%d ") + text

    def _save_timed_pause(self, value):
        self.cfg["pause_until"] = value
        try:
            config.update(lambda c: c.__setitem__("pause_until", value))
        except OSError as e:
            self.say(tr("Could not save the settings: {0}").format(e))

    def _pause_for(self, hours):
        """Pause every mount for a while: uploads start again by themselves when the time is up."""
        if not self.mounts:
            return
        held = schedule.timed_pause(self.cfg.get("pause_until"))
        names = [n for n in self.mounts if self.wanted.of(n)["limit"] != PAUSE_RATE or (held and n in held[1])]
        until = time.time() + hours * 3600
        self._set_limit(PAUSE_RATE, names=list(self.mounts), timed=True)
        self._save_timed_pause({"until": until, "mounts": names})
        self.say(tr("All uploads paused until {0}").format(self._clock(until)))
        self.refresh()

    def _leave_timed_pause(self, names):
        """A limit chosen by hand takes these mounts out of the pause for a while."""
        held = schedule.timed_pause(self.cfg.get("pause_until"))
        if held and set(names) & set(held[1]):
            left = [n for n in held[1] if n not in names]
            self._save_timed_pause(dict(self.cfg["pause_until"], mounts=left) if left else {})

    def _end_timed_pause(self, pause, scheduled):
        """When the time is up: each mount it paused gets back the limit it had, written down first (so
        that a mount restart puts that back, not the pause). A mount stays on the list until rclone
        shows the limit, so a mount not answering yet (rclonefox starting before it) is not left paused.
        An automatic pause or the schedule under way takes over instead."""
        held = schedule.timed_pause(self.cfg.get("pause_until"))
        if held is None:
            if self.cfg.get("pause_until"):
                self._save_timed_pause({})
            return
        until, names = held
        if until > time.time():
            return
        resumed, left = [], []
        for n in names:
            if n not in self.mounts:
                continue
            w, st = self.wanted.of(n), self.states[n]
            if w["limit"] == PAUSE_RATE:
                before = w["before_pause"] or "off"
                w["limit"], w["before_pause"] = (None if before == "off" else before), None
                resumed.append(n)
            if not (st.snap and st.snap.ok):
                left.append(n)
            elif not self._auto_target(n, pause, scheduled) and not self._shows(st, w["limit"] or "off"):
                self._set_limit(w["limit"] or "off", names=[n], remember=False)
                if schedule.rate_bytes(w["limit"] or "off") is not None:
                    left.append(n)      # a limit we cannot read back is sent once
        if resumed:                     # only at the first check after the end: their limit is written then
            self.wanted.save()
            self.notify(tr("Uploads resumed"), tr("The pause you set has ended."), bad=False)
        self._save_timed_pause({"until": until, "mounts": left} if left else {})

    # ------------------------------------------------------ upload everything now
    def _upload_now(self):
        """Send what waits on --vfs-write-back right away, and say when everything is on the server."""
        jobs, waiting = [], []
        for n, st in self.states.items():
            if not (st.snap and st.snap.ok):
                continue
            movable = [q for q in st.queue if not q.get("uploading") and q["expiry"] < rc.HELD_ABOVE]
            if movable or any(q.get("uploading") for q in st.queue):     # downloads are not in the queue
                waiting.append(n)
            if any(q["expiry"] > 0 for q in movable):
                jobs.append((self.mounts[n], rc.plan("first", st.queue, [q["id"] for q in movable])))
        if not waiting:
            self.notify(tr("Everything is on the server"), self._held_note() or tr("Nothing is waiting to upload."), bad=False)
            return
        self._send_wait = set(waiting)
        paused = [n for n in waiting if self.states[n].paused]
        note = tr(" Paused, so they leave when it resumes: {0}.").format(", ".join(paused)) if paused else ""
        if jobs:
            self._send(jobs, lambda done, _s: tr("Uploading now: {0}.").format(plural(done, "file")) + note)
        else:
            self.say(tr("Already uploading; you will be told when everything is on the server.") + note)

    def _held_note(self):
        held = sum(1 for st in self.states.values() for q in st.queue if q["expiry"] >= rc.HELD_ABOVE)
        return tr("Held, so not sent: {0}.").format(plural(held, "file")) if held else ""

    def _still_sending(self, name):
        st = self.states.get(name)
        if st is None:
            return False                # the mount is gone
        if not (st.snap and st.snap.ok):
            return True
        # files uploading stay in the queue until done; rclone's list of transfers also holds downloads
        return any(q["expiry"] < rc.HELD_ABOVE for q in st.queue)

    def _watch_sending(self):
        """After "Upload everything now": say once all is on the server. While files upload on a desktop
        that honours it (GNOME), have it warn before logging out."""
        if self._send_wait and not any(self._still_sending(n) for n in self._send_wait):
            # a file still being copied into the mount is not in the queue until it is closed, and rclone
            # tells nothing of files open (vfs/stats "inUse" counts users of the mount, not files)
            self._send_wait = set()
            self.notify(tr("Everything is on the server"),
                        (tr("You can shut down.") + " " + self._held_note()).strip(), bad=False)
        if not power.logout_guard_works() or self._logout_refused:
            return
        busy = any(st.snap and st.snap.ok and not st.paused and self._still_sending(n) for n, st in self.states.items())
        if busy and self._logout_hold is None:
            self._logout_hold = power.hold_logout(tr("Files are still uploading to the cloud."))
            self._logout_refused = not self._logout_hold      # no portal here: not asked again
        elif not busy and self._logout_hold is not None:
            power.let_logout(self._logout_hold)
            self._logout_hold = None

    def _end_auto_pause(self):
        """On quitting: an automatic pause must not outlive the program that would lift it."""
        for name, mount in self.mounts.items():
            w = self.wanted.of(name)
            if not w["auto_paused"]:
                continue
            limit = self._limit_after_auto_pause(name)
            try:
                rc.call(mount, "core/bwlimit", {"rate": f"{limit}:off" if limit != "off" else "off"}, timeout=2)
                w["auto_paused"] = False
            except rc.RcError:
                pass                    # still noted: lifted at the next start
        self._auto_paused = None
        self.wanted.save()

    def _check_conflicts(self, name):
        """Compare files new to the queue with the remote; hold any the remote changed underneath."""
        if not self.cfg.get("check_conflicts", True) or name in self._conflict_busy:
            return
        mount, st = self.mounts[name], self.states[name]
        seen = self._conflict_seen.setdefault(name, set())
        skip = self._conflict_skip.get(name, set())
        fresh = [q for q in st.queue if q["id"] not in seen and not q.get("uploading")]
        seen.intersection_update({q["id"] for q in st.queue})
        if not fresh or not mount.source:
            return
        meta_dir = self.cache_dirs(name)[1] if st.snap.vfs is not None or st.snap.vfs_hung else None
        if not meta_dir or not os.path.isdir(meta_dir):
            return
        seen.update(q["id"] for q in fresh)
        queued = {q["name"] for q in st.queue}
        w = self.wanted.of(name)
        if w["mine"] and not set(w["mine"]) <= queued:
            w["mine"] = [p for p in w["mine"] if p in queued]       # uploaded since
            self.wanted.save()
        # skip: files we renamed ourselves; mine: the user already chose to upload theirs (kept across restarts)
        fresh = [q for q in fresh if q["name"] not in skip and q["name"] not in w["mine"]]
        skip.intersection_update(queued)                            # forget files that have since uploaded
        if not fresh:
            return
        self._conflict_busy.add(name)

        def finished(result, error):
            self._conflict_busy.discard(name)
            if error or name not in self.states:
                return
            found, _failed = result
            queue = {q["name"]: q for q in self.states[name].queue}
            found = {p: r for p, r in found.items() if p in queue and not queue[p].get("uploading")}
            if not found:
                return
            self.conflicts.setdefault(name, {}).update(found)
            self._reorder("hold", {name: [queue[p]["id"] for p in found]}, quiet=True)
            first = next(iter(found))
            self.notify(tr("{0}: upload held because of a conflict").format(name),
                        f"{os.path.basename(first)}: {found[first]}."
                        + (tr(" {0} more.").format(len(found) - 1) if len(found) > 1 else "")
                        + tr(" Open the Problems tab to choose what to keep."))
            if self.tabs.currentIndex() == 2:
                self._fill_problems()
            self.refresh()

        bases = dict(self._bases.get(name, {}))
        self.run(lambda: conflicts.check(mount, meta_dir, fresh, bases), finished)

    def _transfers_finished(self, name, paths):
        """After an upload the remote copy is new, and after a download the cached copy is: note which remote
        version the file now stands for, so that the next save is compared with the right one."""
        bases = self._bases.get(name)
        if not paths or bases is None:
            return
        data_dir, meta_dir = self.cache_dirs(name)
        for path in paths:
            entry = cachescan.read_entry(meta_dir, data_dir, path) if meta_dir else None
            if entry and not entry.dirty and entry.fingerprint:
                bases[path] = entry.fingerprint
            else:
                bases.pop(path, None)

    def _resolve_conflicts(self, keep_both):
        chosen = [item.data(0, Qt.ItemDataRole.UserRole) for item in self.problem_view.selectedItems()]
        chosen = [(m, p) for m, p, kind in chosen if kind == "conflict" and m in self.states]
        if not chosen:
            self.say(tr("Select one or more rows marked Conflict first."))
            return
        if not keep_both:
            selection = defaultdict(list)
            for m, p in chosen:
                selection[m] += [q["id"] for q in self.states[m].queue if q["name"] == p]
                self.conflicts.get(m, {}).pop(p, None)
                mine = self.wanted.of(m)["mine"]
                if p not in mine:
                    mine.append(p)      # saved by _reorder below
            self.wanted.save()
            self._reorder("first", selection)
            self._fill_problems()
            return
        jobs = [(self.mounts[m], p) for m, p in chosen if self.mounts[m].mountpoint and self.mounts[m].source]
        for mount, p in jobs:
            # the refreshed original still carries its old record; do not flag it again
            self._conflict_skip.setdefault(mount.name, set()).add(p)
            held = self.wanted.of(mount.name)["held"]
            if p in held:
                held.remove(p)
        self.wanted.save()
        self.say(tr("Keeping both versions…"))

        def work():
            done, failed = [], []
            for mount, p in jobs:
                try:
                    done.append((mount.name, p, conflicts.keep_both(mount, p)))
                except (OSError, rc.RcError) as e:
                    failed.append(f"{os.path.basename(p)}: {e}")
            return done, failed

        def finished(result, error):
            done, failed = result if result else ([], [str(error)])
            for m, p, _new in done:
                self.conflicts.get(m, {}).pop(p, None)
                if m in self.pollers:
                    self.pollers[m].poke()
            if failed:
                warn(self, tr("Keep both"), tr("Could not keep both versions of:\n\n") + "\n".join(failed))
            else:
                self.say(tr("{0}: the remote's version keeps its name, yours was saved next to it with \"conflict\" in the name").format(plural(len(done), 'file')))
            self._fill_problems()

        self.run(work, finished)

    def _detect_kinds(self):
        """Find out which service each mount is on (what it offers beyond the mount: links, share options)."""
        targets = [(n, (m.source or "").partition(":")[0]) for n, m in self.mounts.items() if m.source]

        def work():
            found = {}
            for n, remote in targets:
                service = online.service_of(mountlib.remote_config(remote)) if remote else None
                if service:
                    found[n] = service
            try:
                kinds = mountlib.list_remotes()
            except (RuntimeError, OSError):
                return found, None          # not known this time: what was known stays
            return found, {n: kinds[r] for n, r in targets if r in kinds}

        def finished(result, error):
            if error:
                return
            found, backends = result
            if backends is not None and backends != self.backends:
                for n in set(backends) | set(self.backends):
                    if backends.get(n) != self.backends.get(n):
                        self._trackers.pop(n, None)     # a tracker knows whether its remote announces changes
                self.backends = backends
            if found != self.services:
                self.services = found
                self._export_overlay_state()

        self.run(work, finished)

    def _menus_refreshed(self, done, error):
        if done:
            self.say(tr("File-manager menus brought up to date: {0}").format(", ".join(done)))

    # ------------------------------------------------------- auto refresh
    def _idle(self, name):
        """True when nothing has waited to upload or moved on this mount for a while, and nothing says to hold back."""
        st = self.states.get(name)
        return bool(st and st.snap and st.snap.ok and not self._auto_paused and not self._stop_work.is_set()
                    and time.monotonic() - self._last_busy.get(name, 0) >= autorefresh.IDLE_SECONDS)

    @pyqtSlot(str)
    def _folder_opened(self, url):
        """Dolphin opened a folder: if it is on a mount, read it again from the server right away."""
        path = QUrl(url).toLocalFile()
        if not path or self._auto_paused or self._stop_work.is_set():
            return
        path = os.path.realpath(path)
        found = []          # the innermost mount wins: one may be mounted inside another
        for name, mount in self.mounts.items():
            root = os.path.realpath(mount.mountpoint) if mount.mountpoint else ""
            if root and (path == root or path.startswith(root.rstrip(os.sep) + os.sep)):
                found.append((len(root), name, root))
        if not found:
            return
        _length, name, root = max(found)
        if name in self._quiet or autorefresh.settings_for(self.cfg, name)[0] <= 0:
            return              # reading the folders in use again is turned off for this mount
        rel = os.path.relpath(path, root)
        rel = "" if rel == "." else rel
        now = time.monotonic()
        if now - self._opened_at.get((name, rel), float("-inf")) < autorefresh.OPENED_AGAIN:
            return
        if len(self._opened_at) > 1000:
            self._opened_at = {k: t for k, t in self._opened_at.items() if now - t < autorefresh.OPENED_AGAIN}
        self._opened_at[(name, rel)] = now
        wanted = self._opened.setdefault(name, [])
        if rel not in wanted:
            wanted.append(rel)
        self._auto_refresh([name])

    def _auto_refresh(self, names=None):
        """Read folders again from the remotes, as often as the preferences ask (see autorefresh), and
        the folders just opened in Dolphin."""
        if self._auto_paused or self._stop_work.is_set():
            return              # on battery or a metered connection, when uploads are paused for it
        for name in list(names or self.mounts):
            mount, st = self.mounts.get(name), self.states.get(name)
            if mount is None or name in self._auto_busy or name in self._quiet or not (st and st.snap and st.snap.ok):
                continue        # folders opened meanwhile wait in self._opened for the pass under way to end
            minutes, hours, own = autorefresh.settings_for(self.cfg, name)
            tracker = self._trackers.get(name)
            if tracker is None or tracker.mount is not mount:
                tracker = self._trackers[name] = autorefresh.Tracker(mount, self.backends.get(name, ""),
                                                                     self._sweeps.get(name))
            opened = self._opened.pop(name, []) if minutes > 0 else []
            in_use = tracker.in_use_due(minutes)
            sweep = tracker.sweep_due(hours, own) and self._idle(name)
            if not (opened or in_use or sweep):
                continue
            folders = autorefresh.folders_in_use(name, self.cfg.get("pins"), getattr(self.scans.get(name), "entries", None),
                                                 self.activity.entries) if in_use else []
            folders = [f for f in folders if f not in opened]
            self._auto_busy.add(name)

            def work(tracker=tracker, name=name, folders=folders, sweep=sweep, opened=opened, in_use=in_use):
                changed = tracker.in_use_pass(opened, self._stop_work.is_set, timed=False) if opened else []
                if in_use:
                    changed += tracker.in_use_pass(folders, self._stop_work.is_set)
                done = False
                if sweep:
                    more, done = tracker.sweep_step(lambda: not self._idle(name))
                    changed += more
                if changed:
                    ctl.tell_file_managers(changed)
                return changed, done

            def finished(result, error, tracker=tracker, name=name, in_use=in_use):
                self._auto_busy.discard(name)
                if self._opened.get(name):
                    QTimer.singleShot(0, lambda: self._auto_refresh([name]))
                if error:
                    if in_use:
                        tracker.last_in_use = time.time()   # not again before the next interval
                    return
                changed, done = result
                if done:
                    self._sweeps[name] = tracker.sweep_done
                    autorefresh.save_done(name, tracker.sweep_done)
                if done and tracker.sweep_ok:
                    self.say(tr("{0}: whole mount read again from the server, {1}. Changed: {2}.").format(
                        name, plural(tracker.sweep_read, "folder"), tracker.sweep_changed))
                elif changed:
                    self.say(tr("{0}: changes on the server in {1}").format(name, plural(len(changed), "folder")))

            self._auto_pool.start(_Task(self, work, finished))

    def _add_cloud(self):
        try:
            existing = mountlib.list_remotes()
        except (RuntimeError, OSError) as e:
            warn(self, tr("Add a storage account"), tr("Could not read rclone's remotes: {0}").format(e))
            return
        live = [m for n, m in self.mounts.items() if self.states[n].snap and self.states[n].snap.ok]
        dlg = AccountWizard(self, existing, live)
        dlg.exec()
        if dlg.want_nextcloud:
            self._add_nextcloud()
            return
        if dlg.created:
            self.reload_mounts()
            self.say(tr("Account {0} saved").format(dlg.created) + (tr(" and mounted") if dlg.mounted else ""))
            QTimer.singleShot(4000, self.reload_mounts)

    def _welcome(self):
        box = QMessageBox(self)
        box.setWindowTitle(tr("Welcome to {0}").format(APP_NAME))
        box.setText(tr("No rclone mounts were found yet."))
        box.setInformativeText(tr("Add an account to get a folder that syncs with your cloud storage, or mount a remote you have already set up in rclone."))
        nc = box.addButton(tr("Add Nextcloud account"), QMessageBox.ButtonRole.ActionRole)
        cloud = box.addButton(tr("Add another storage account"), QMessageBox.ButtonRole.ActionRole)
        existing = box.addButton(tr("Mount an existing remote"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr("Later"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is nc:
            self._add_nextcloud()
        elif clicked is cloud:
            self._add_cloud()
        elif clicked is existing:
            self._new_mount()

    # --------------------------------------------------------- preferences
    def _preferences(self):
        dlg = SettingsDialog(self, self.cfg, self.launcher)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new = dlg.result_config()
        if new.get("language") != self.cfg.get("language"):
            QMessageBox.information(self, APP_NAME, tr("The language changes the next time rclonefox starts."))
        for key in KEPT_ELSEWHERE:
            new[key] = self.cfg[key]
        self.cfg = new
        config.save(self.cfg, only=[k for k in new if k not in KEPT_ELSEWHERE])
        self.icons = IconSet(self.cfg["tray"])
        self.setWindowIcon(self.icons.app_icon())
        self._frame = 0
        self._anim.setInterval(self.icons.frame_interval)
        self._apply_timers()
        self._check_power()             # the upload schedule as just set
        self.refresh()

    # -------------------------------------------------------------- window
    def show_window(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def _tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.show_window()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.cfg["tray"].get("click", "panel") == "panel":
                self.flyout.hide() if self.flyout.isVisible() else self._show_flyout()
            elif self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.show_window()

    # ------------------------------------------------------ compact panel
    def _show_flyout(self):
        self._fill_flyout()
        self.flyout.show()
        self.flyout.raise_()
        self.flyout.activateWindow()

    def _all_paused(self):
        live = [s for s in self.states.values() if s.snap and s.snap.ok]
        return bool(live) and all(s.paused for s in live)

    def _toggle_pause_all(self):
        if self._all_paused():
            for n in self.mounts:       # back to what each mount had before the pause, not blindly to full speed
                w = self.wanted.of(n)
                limit = w["limit"]
                self._set_limit((w["before_pause"] or "off") if limit in (None, PAUSE_RATE) else limit, names=[n])
        else:
            self._set_limit(PAUSE_RATE, ALL)       # with no end: also ends a pause for a while

    def _flyout_open(self, name):
        self.flyout.hide()
        if name in self.mounts:
            for i in range(self.sidebar.count()):
                if self.sidebar.item(i).data(Qt.ItemDataRole.UserRole) == name:
                    self.sidebar.setCurrentRow(i)
        self.show_window()

    def _fill_flyout(self):
        worst, total, total_bytes = self._tray_state
        rate = sum(s.rate for s in self.states.values())
        if worst == "idle" or (worst == "active" and not total):
            heading, detail = tr("Everything is uploaded"), ""
        else:
            heading = STATES[worst] if worst != "active" else tr("Uploading")
            detail = tr("{0} · {1} left").format(plural(total, 'file'), human_size(total_bytes)) if total else ""
            if rate and total_bytes:
                detail += tr(" · about {0}").format(human_duration(total_bytes / rate))
        if self._auto_paused:
            detail = (detail + "\n" if detail else "") + tr("Paused automatically: {0}").format(self._auto_paused)
        held = sum(len(c) for c in self.conflicts.values())
        if held:
            detail = (detail + "\n" if detail else "") + tr("{0} waiting for your choice").format(plural(held, 'conflict'))
        mounts = [(n, dot_icon(colour(self.cfg["tray"], s.state)), f"{n} — " + self._summary(s).replace("\n", " · "))
                  for n, s in self.states.items()]
        recent = []
        for e in [e for e in reversed(self.activity.entries) if e["dir"] == "up" and not e["error"]][:6]:
            mount = self.mounts.get(e["mount"])
            folder = (os.path.join(mount.mountpoint, os.path.dirname(e["path"]))
                      if mount and mount.mountpoint else None)
            recent.append((f"{os.path.basename(e['path'])}   {time.strftime('%H:%M', time.localtime(e['t']))}", folder))
        self.flyout.show_state(self.icons.icon(worst, total, 0, total_bytes).pixmap(40, 40), heading, detail,
                               mounts, recent, self._all_paused(),
                               any(self._still_sending(n) for n, st in self.states.items() if st.snap and st.snap.ok))

    # ------------------------------------------------------- file and help
    def _open_mount_folder(self):
        mount = self.current_mount()
        if mount and mount.mountpoint:
            QDesktopServices.openUrl(QUrl.fromLocalFile(mount.mountpoint))
        else:
            self.say(tr("Select a mount in the list on the left first."))

    def _open_readme(self):
        """The user guide: the copy installed with the program if there is one, else the one online."""
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for path in (os.path.join(here, "docs", "user-guide", "index.md"), "/usr/share/doc/rclonefox/user-guide/index.md"):
            if os.path.exists(path) and not host.IN_FLATPAK:
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                return
        QDesktopServices.openUrl(QUrl(GUIDE_URL))

    def _about(self):
        box = QMessageBox(self)
        box.setWindowTitle(tr("About {0}").format(APP_NAME))
        box.setIconPixmap(self.icons.app_icon().pixmap(64, 64))
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(tr("<b>{0} {1}</b><br>Watch and steer the upload queues of rclone mounts.").format(APP_NAME, __version__))
        box.setInformativeText(tr("Settings: {0}<br>History: {1}<br>Mount services: {2}").format(plain(str(config.CONFIG_PATH)), plain(str(store.ACTIVITY_PATH)), plain(str(mountlib.UNIT_DIR))))
        box.exec()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.mounts and not self._welcomed:      # first run: offer to set something up
            self._welcomed = True
            QTimer.singleShot(600, self._welcome)

    def closeEvent(self, event):
        QSettings().setValue("geometry", self.saveGeometry())
        if not self.quitting and self.tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            event.ignore()
            return
        self.shutdown()
        event.accept()
        QApplication.quit()         # no tray to live in: closing the window ends the program

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        if self.before_shutdown:
            self.before_shutdown()
        self._stop_work.set()
        self._end_auto_pause()
        if self._logout_hold:
            power.let_logout(self._logout_hold)
            self._logout_hold = None
        self._pool.clear()              # jobs not started yet are dropped
        self._auto_pool.clear()
        self._auto_timer.stop()
        for p in self.pollers.values():
            p.stop()
        for p in list(self.pollers.values()) + self._retired:
            p.wait(6000)
        self.flyout.close()
        self.tray.hide()

    def threads_running(self):
        """True while a poller is still inside a slow request (its thread must not be destroyed under it)."""
        return any(p.isRunning() for p in list(self.pollers.values()) + list(self._retired))

    def wait_for_tasks(self, ms):
        """True once no background job is running any more."""
        start = time.monotonic()
        done = self._pool.waitForDone(ms)
        return self._auto_pool.waitForDone(max(0, ms - int((time.monotonic() - start) * 1000))) and done

    def quit(self):
        self.quitting = True
        self.close()
        QApplication.quit()
