# SPDX-License-Identifier: GPL-3.0-or-later
"""Dialogs: mount editor, preferences, priority rules, cache check results, free space."""
import copy
import os
import threading
from datetime import datetime

from PyQt6.QtCore import QProcess, QSize, Qt, QTime, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFontDatabase, QGuiApplication, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QTabWidget, QTableWidget, QTimeEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .i18n import tr
from . import cachescan, config, ctl, filemanagers, host, i18n, mounts as mountlib, nextcloud, schedule
from .icons import DEFAULT_COLOURS, IconSet, colour
from .state import STATES
from .util import human_size, plain, plural


def warn(parent, title, text):
    """A warning whose text is shown literally: error messages and file names can hold anything."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, str(text), QMessageBox.StandardButton.Ok, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()


def interval_box(value, unit, maximum):
    """A spin box for "every N minutes/hours" where 0 means never."""
    box = QSpinBox(minimum=0, maximum=maximum, value=int(value), suffix=" " + unit)
    box.setSpecialValueText(tr("Never"))
    return box


REFRESH_TIP = tr("The top of the mount, the folders kept on this device and those of the files opened or transferred "
                 "in the last 24 hours. A folder that changed on the server is shown again in the file manager.")
SWEEP_TIP = tr("Every folder, one after the other, only while nothing waits to upload or moves on the mount: it stops "
               "when uploads start and goes on later. Not on Google Drive, OneDrive and Dropbox, which report their changes.")


def _buttons(dialog, ok_text=None):
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    if ok_text:
        box.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class MountDialog(QDialog):
    """Create a mount service for a remote, or edit the options of an existing one."""

    def __init__(self, parent, remotes=None, mount=None, cfg=None):
        super().__init__(parent)
        self.mount = mount
        self.remotes = remotes or {}
        self.setWindowTitle(tr("Mount options: {0}").format(mount.name) if mount else tr("New mount"))
        self.resize(560, 620)
        form = QFormLayout()
        self.flags = QPlainTextEdit()
        self.flags.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.flags.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.login = QCheckBox(tr("Start this mount when I log in"))
        self.restart = QCheckBox(tr("Restart the mount now to apply the changes"))
        self._auto_flags = None

        if mount:
            text = (mountlib.UNIT_DIR / mount.unit).read_text()
            _binary, source, mountpoint, lines = mountlib.parse_exec(text)
            self.source = QLineEdit(mountlib.source_for_edit(source))
            form.addRow(tr("Service:"), QLabel(mount.unit))
            form.addRow(tr("Mounted at:"), QLabel(mountpoint.replace("%h", "~")))
            form.addRow(tr("Remote path:"), self.source)
            self.flags.setPlainText("\n".join(lines))
            self.login.setChecked(mountlib.is_enabled(mount.unit))
            self.restart.setChecked(True)
            note = (tr("One rclone flag per line. The previous service file is kept next to it as a .bak copy. Restarting interrupts uploads in progress; queued files are kept."))
        else:
            self.remote = QComboBox()
            for name, kind in sorted(self.remotes.items(), key=lambda kv: kv[0].lower()):
                self.remote.addItem(f"{name}  ({kind})", name)
            self.subpath = QLineEdit(placeholderText=tr("Optional folder on the remote, for example /mnt/data"))
            form.addRow(tr("Remote:"), self.remote)
            form.addRow(tr("Folder:"), self.subpath)
            self.where = QLabel()
            form.addRow(tr("Mounted at:"), self.where)
            self.login.setChecked(True)
            self.restart.hide()
            self.remote.currentIndexChanged.connect(self._remote_changed)
            self._remote_changed()
            note = (tr("One rclone flag per line. The mount starts as soon as you press Create."))
        info = QLabel(note)
        info.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QLabel(tr("Options:")))
        lay.addWidget(self.flags, 1)
        lay.addWidget(info)
        lay.addWidget(self.login)
        self.own_refresh = None
        if mount and cfg is not None:
            lay.addWidget(self._refresh_box(mount.name, cfg))
        lay.addWidget(self.restart)
        lay.addWidget(_buttons(self, None if mount else tr("Create")))

    def _refresh_box(self, name, cfg):
        """This mount's own intervals for reading folders again, or the preferences' ones."""
        own = (cfg.get("mount_refresh") or {}).get(name) or {}
        box = QGroupBox(tr("Its own intervals for reading folders again from the server"), checkable=True)
        box.setChecked(bool(own))
        form = QFormLayout(box)
        self.refresh_every = interval_box(own.get("refresh_minutes", cfg["refresh_minutes"]), tr("min"),
                                          config.REFRESH_MINUTES_MAX)
        self.refresh_every.setToolTip(REFRESH_TIP)
        self.sweep_every = interval_box(own.get("sweep_hours", cfg["sweep_hours"]), tr("h"), config.SWEEP_HOURS_MAX)
        self.sweep_every.setToolTip(SWEEP_TIP)
        form.addRow(tr("Folders in use, every:"), self.refresh_every)
        form.addRow(tr("Whole mount, when it is idle, every:"), self.sweep_every)
        form.addRow(QLabel(tr("Unticked, this mount follows the preferences.")))
        self.own_refresh = box
        return box

    def refresh_settings(self):
        """{"refresh_minutes", "sweep_hours"} for this mount, or None to follow the preferences."""
        if self.own_refresh is None or not self.own_refresh.isChecked():
            return None
        return {"refresh_minutes": self.refresh_every.value(), "sweep_hours": self.sweep_every.value()}

    def unit_changed(self):
        """False when the service file would be written back exactly as it is (only the intervals changed,
        or nothing). An older file that saving brings up to date (its socket line) counts as changed."""
        if not self.mount:
            return True
        try:
            old, new = mountlib.updated_text(self.mount.unit, self.source.text().strip(), self.clean)
        except (OSError, RuntimeError):
            return True                 # update() will say what is wrong
        return old != new

    def _remote_changed(self):
        name = self.remote.currentData()
        if not name:
            return
        self.where.setText(f"~/{mountlib.MOUNT_ROOT}/{name}")
        if self._auto_flags is None or self.flags.toPlainText() == self._auto_flags:
            self._auto_flags = "\n".join(mountlib.default_flags(name, self.remotes[name]))
            self.flags.setPlainText(self._auto_flags)

    def accept(self):
        try:
            self.clean = mountlib.clean_flags(self.flags.toPlainText().splitlines())
        except ValueError as e:
            warn(self, self.windowTitle(), str(e))
            return
        if not any(f.startswith("--rc-addr") for f in self.clean) or "--rc" not in self.clean:
            answer = QMessageBox.question(
                self, self.windowTitle(),
                tr("Without --rc and --rc-addr this mount will not appear in rclonefox. Save anyway?"))
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self.mount and ":" not in self.source.text():
            warn(self, self.windowTitle(), tr("The remote path must look like Remote: or Remote:/folder."))
            return
        super().accept()


class ColourButton(QPushButton):
    def __init__(self, col):
        super().__init__()
        self.setFixedWidth(64)
        self.set(col)
        self.clicked.connect(self._pick)
        self.changed = lambda: None

    def set(self, col):
        self.col = QColor(col)
        pm = QPixmap(40, 16)
        pm.fill(self.col)
        self.setIcon(QIcon(pm))
        self.setIconSize(QSize(40, 16))
        self.setToolTip(tr("{0} (opacity {1}%)").format(self.col.name(QColor.NameFormat.HexArgb), round(self.col.alphaF() * 100)))

    def _pick(self):
        col = QColorDialog.getColor(self.col, self, tr("Choose a colour"),
                                    QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if col.isValid():
            self.set(col)
            self.changed()


class SettingsDialog(QDialog):
    def __init__(self, parent, cfg, launcher):
        super().__init__(parent)
        self.setWindowTitle(tr("Preferences"))
        self.setMinimumWidth(600)
        self.cfg = copy.deepcopy(cfg)
        self.launcher = launcher
        tray = self.cfg["tray"]

        general = QWidget()
        gform = QFormLayout(general)
        self.stall = QSpinBox(minimum=1, maximum=240, value=int(self.cfg["stall_minutes"]), suffix=" " + tr("min"))
        self.scan_launch = QCheckBox(tr("Check each cache for files not uploaded when rclonefox starts"))
        self.scan_launch.setChecked(bool(self.cfg["scan_on_launch"]))
        self.scan_every = QSpinBox(minimum=0, maximum=1440, value=int(self.cfg["scan_every_minutes"]), suffix=" " + tr("min"))
        self.scan_every.setSpecialValueText(tr("Never"))
        self.metered = QCheckBox(tr("Pause uploads on a metered network connection"))
        self.metered.setChecked(bool(self.cfg.get("pause_on_metered")))
        self.battery = QCheckBox(tr("Pause uploads while on battery"))
        self.battery.setChecked(bool(self.cfg.get("pause_on_battery")))
        self.refresh_every = interval_box(self.cfg["refresh_minutes"], tr("min"), config.REFRESH_MINUTES_MAX)
        self.refresh_every.setToolTip(REFRESH_TIP)
        self.sweep_every = interval_box(self.cfg["sweep_hours"], tr("h"), config.SWEEP_HOURS_MAX)
        self.sweep_every.setToolTip(SWEEP_TIP)
        self.conflicts = QCheckBox(tr("Hold a file when the copy on the remote changed while it waited to upload"))
        self.conflicts.setChecked(bool(self.cfg.get("check_conflicts", True)))
        self.autostart = QCheckBox(tr("Start rclonefox in the tray when I log in"))
        self.autostart.setChecked(ctl.autostart_enabled())
        gform.addRow(self.autostart)
        self.language = QComboBox()
        self.language.addItem(tr("Same as the system"), "auto")
        for code, name in i18n.AVAILABLE.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(self.cfg.get("language", "auto"))))
        self.language.setToolTip(tr("The language changes the next time rclonefox starts."))
        gform.addRow(tr("Language:"), self.language)
        gform.addRow(tr("Warn when uploads stall for:"), self.stall)
        gform.addRow(self.scan_launch)
        gform.addRow(tr("Repeat the cache check every:"), self.scan_every)
        gform.addRow(tr("Read the folders in use again every:"), self.refresh_every)
        gform.addRow(tr("Read each whole mount again, when it is idle, every:"), self.sweep_every)
        gform.addRow(self.conflicts)
        gform.addRow(self.metered)
        gform.addRow(self.battery)
        gform.addRow(self._schedule_box())

        icon_box = QWidget()
        iform = QFormLayout(icon_box)
        self.click = QComboBox()
        for label, value in [(tr("The compact panel"), "panel"), (tr("The full window"), "window")]:
            self.click.addItem(label, value)
        self.click.setCurrentIndex(max(0, self.click.findData(tray.get("click", "panel"))))
        iform.addRow(tr("A click on the icon opens:"), self.click)
        self.icon_path = QLineEdit(tray.get("icon", ""), placeholderText=tr("Built-in fox (SVG or PNG file to replace it)"))
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.icon_path, 1)
        row.addWidget(browse)
        iform.addRow(tr("Artwork:"), row)
        self.animate = QCheckBox(tr("Shuffle the icon's own colours while uploading"))
        self.vivid = QCheckBox(tr("Use extra colours in the shuffle"))
        self.badge = QComboBox()
        for label, value in [(tr("How many files are waiting"), "count"), (tr("How much is left to upload"), "size"),
                             (tr("Nothing"), "none")]:
            self.badge.addItem(label, value)
        self.badge.setCurrentIndex(max(0, self.badge.findData(tray.get("badge", "count"))))
        self.badge.currentIndexChanged.connect(self._preview)
        self.synced_check = QCheckBox(tr("Show a tick when everything is uploaded"))
        self.gray = QCheckBox(tr("Turn the icon gray when synced or paused"))
        self.vivid.setChecked(bool(tray.get("vivid", False)))
        self.vivid.toggled.connect(self._preview)
        self.animate.toggled.connect(self.vivid.setEnabled)
        for box, key in [(self.animate, "animate"),
                         (self.synced_check, "synced_check"), (self.gray, "gray_when_synced")]:
            box.setChecked(bool(tray.get(key, True)))
            box.toggled.connect(self._preview)
            iform.addRow(box)
            if box is self.animate:
                iform.addRow(self.vivid)
                iform.addRow(tr("While uploading, show:"), self.badge)
        self.vivid.setEnabled(self.animate.isChecked())
        self.opacity = QSpinBox(minimum=10, maximum=100, value=int(tray.get("opacity", 100)), suffix=" %")
        self.opacity.valueChanged.connect(self._preview)
        iform.addRow(tr("Icon opacity when synced or paused:"), self.opacity)
        self.colours = {}
        crow = QGridLayout()
        for col, state in enumerate(("idle", "active", "paused", "errors", "stalled", "down")):
            btn = ColourButton(colour(tray, state))
            btn.changed = self._preview
            self.colours[state] = btn
            label = QLabel(tr("Synced") if state == "idle" else STATES[state])
            crow.addWidget(btn, 0, col, Qt.AlignmentFlag.AlignHCenter)
            crow.addWidget(label, 1, col, Qt.AlignmentFlag.AlignHCenter)
        iform.addRow(QLabel(tr("Badge colours (each can be made partly transparent):")))
        iform.addRow(crow)
        reset = QPushButton(tr("Reset colours"))
        reset.clicked.connect(self._reset)
        self.preview = QLabel()
        prow = QHBoxLayout()
        prow.addWidget(self.preview, 1)
        prow.addWidget(reset)
        iform.addRow(prow)
        self.icon_path.editingFinished.connect(self._preview)

        dolphin = QWidget()
        dbox = QVBoxLayout(dolphin)
        dlay = QHBoxLayout()
        dbox.addLayout(dlay)
        self.menu_label = QLabel()
        self.menu_label.setWordWrap(True)
        self.menu_button = QPushButton()
        self.menu_button.clicked.connect(self._toggle_menu)
        dlay.addWidget(self.menu_label, 1)
        dlay.addWidget(self.menu_button)
        self._menu_state()
        self.fm_rows = {}
        for key, text in (("thunar", tr("Thunar: rclonefox entries in the right-click menu (custom actions; they show in every folder).")),
                          ("nautilus", tr("GNOME Files (Nautilus): right-click menu inside mounts and status emblems. Needs the nautilus-python package."))):
            row = QHBoxLayout()
            label = QLabel(text)
            label.setWordWrap(True)
            button = QPushButton()
            button.clicked.connect(lambda _c=False, k=key: self._toggle_fm(k))
            row.addWidget(label, 1)
            row.addWidget(button)
            dbox.addLayout(row)
            self.fm_rows[key] = button
        self._fm_state()
        dbox.addStretch(1)

        self.pages = QTabWidget()
        self.pages.addTab(general, tr("General"))
        self.pages.addTab(icon_box, tr("Tray icon"))
        managers = self.pages.addTab(dolphin, tr("File managers"))
        if host.IN_FLATPAK:
            self.pages.setTabEnabled(managers, False)
            self.pages.setTabToolTip(managers, tr("Not in the Flatpak version: file managers cannot load anything from a sandbox. Install rclonefox the ordinary way for the emblems and the right-click menu."))
        lay = QVBoxLayout(self)
        lay.addWidget(self.pages)
        lay.addWidget(_buttons(self))
        self._preview()

    def _tray(self):
        colours = {s: b.col.name(QColor.NameFormat.HexArgb) for s, b in self.colours.items()
                   if b.col != QColor(DEFAULT_COLOURS[s])}
        return {"icon": self.icon_path.text().strip(), "click": self.click.currentData(),
                "animate": self.animate.isChecked(),
                "vivid": self.vivid.isChecked(),
                "badge": self.badge.currentData(), "synced_check": self.synced_check.isChecked(),
                "gray_when_synced": self.gray.isChecked(), "opacity": self.opacity.value(), "colors": colours}

    def _preview(self, *_):
        icons = IconSet(self._tray())
        mid = icons.frame_count // 2
        cells = [("idle", 0, 0), ("active", 128, 0), ("active", 128, mid), ("paused", 4, 0),
                 ("errors", 0, 0), ("stalled", 4, 0), ("down", 0, 0)]
        sheet = QPixmap(44 * len(cells), 40)
        sheet.fill(Qt.GlobalColor.transparent)
        from PyQt6.QtGui import QPainter
        p = QPainter(sheet)
        for i, (state, count, frame) in enumerate(cells):
            p.drawPixmap(i * 44 + 2, 2, icons.icon(state, count, frame, 8.3 * 2**30).pixmap(36, 36))
        p.end()
        self.preview.setPixmap(sheet)

    def _reset(self):
        for state, btn in self.colours.items():
            btn.set(DEFAULT_COLOURS[state])
        self._preview()

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose an icon"), os.path.dirname(self.icon_path.text()) or
                                              os.path.expanduser("~"), tr("Images (*.svg *.png)"))
        if path:
            self.icon_path.setText(path)
            self._preview()

    def _menu_state(self):
        on = ctl.dolphin_installed()
        self.menu_label.setText(
            tr("Dolphin: integration is installed, with status emblems on files in your mounts (cloud, tick, syncing) and an rclonefox right-click menu that only appears inside mounts.") if on else
            tr("Dolphin: add status emblems to files in your mounts and an rclonefox right-click menu. This compiles two small plugins, which takes about half a minute."))
        self.menu_button.setText(tr("Remove") if on else tr("Install"))
        packaged = ctl.dolphin_from_package()
        self.menu_button.setEnabled(not packaged)
        self.menu_button.setToolTip(tr("Installed with the rclonefox package: remove the package to remove it.") if packaged else "")

    def _fm_state(self):
        self.fm_rows["thunar"].setText(tr("Remove") if filemanagers.thunar_installed() else tr("Install"))
        self.fm_rows["nautilus"].setText(tr("Remove") if filemanagers.nautilus_installed() else tr("Install"))

    def _toggle_fm(self, key):
        try:
            if key == "thunar":
                note = (filemanagers.remove_thunar() if filemanagers.thunar_installed()
                        else filemanagers.install_thunar(self.launcher))
            else:
                note = (filemanagers.remove_nautilus() if filemanagers.nautilus_installed()
                        else filemanagers.install_nautilus())
        except OSError as e:
            warn(self, tr("File manager integration"), tr("Could not change the integration:\n\n{0}").format(e))
            return
        if note:
            QMessageBox.information(self, tr("File manager integration"), note)
        self._fm_state()

    def _toggle_menu(self):
        if ctl.dolphin_installed():
            ctl.remove_dolphin()
        else:
            QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                note = ctl.install_dolphin()
            except Exception as e:      # shown to the user
                QGuiApplication.restoreOverrideCursor()
                warn(self, tr("Dolphin integration"), tr("Could not build the plugins:\n\n{0}").format(e))
                return
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.information(self, tr("Dolphin integration"), note)
        self._menu_state()

    def _schedule_box(self):
        sched = schedule.clean(self.cfg.get("upload_schedule"))
        box = self.schedule = QGroupBox(tr("Limit uploads during set hours"), checkable=True)
        box.setChecked(sched["on"])
        box.setToolTip(tr("For example slower during the working day and full speed at night. A limit chosen by hand "
                          "for a mount wins, and so does \"Unlimited\" chosen by hand until the period ends."))
        self.sched_from, self.sched_to = (QTimeEdit(QTime.fromString(sched[k], "HH:mm"), displayFormat="HH:mm")
                                          for k in ("from", "to"))
        self.sched_rate = QLineEdit(sched["rate"], maximumWidth=90)
        self.sched_rate.setToolTip(tr("For example 500k or 2.5M, in bytes a second"))
        self.sched_weekdays = QCheckBox(tr("Monday to Friday only"))
        self.sched_weekdays.setChecked(sched["weekdays"])
        row = QHBoxLayout()
        for widget in (QLabel(tr("From")), self.sched_from, QLabel(tr("to")), self.sched_to,
                       QLabel(tr("at most")), self.sched_rate, QLabel(tr("per second, each mount"))):
            row.addWidget(widget)
        row.addStretch()
        layout = QVBoxLayout(box)
        layout.addLayout(row)
        layout.addWidget(self.sched_weekdays)
        return box

    def accept(self):
        if self.schedule.isChecked():
            if not schedule.valid_rate(self.sched_rate.text()):
                warn(self, tr("Preferences"), tr("The upload limit for set hours should be a speed such as 500k or "
                                                 "2.5M, of at least 1k."))
                return
            if self.sched_from.time() == self.sched_to.time():
                warn(self, tr("Preferences"), tr("The set hours should start and end at different times."))
                return
        if self.autostart.isChecked() != ctl.autostart_enabled():
            ctl.set_autostart(self.autostart.isChecked(), self.launcher)
        super().accept()

    def result_config(self):
        self.cfg["language"] = self.language.currentData()
        self.cfg["stall_minutes"] = self.stall.value()
        self.cfg["scan_on_launch"] = self.scan_launch.isChecked()
        self.cfg["scan_every_minutes"] = self.scan_every.value()
        self.cfg["pause_on_metered"] = self.metered.isChecked()
        self.cfg["pause_on_battery"] = self.battery.isChecked()
        self.cfg["check_conflicts"] = self.conflicts.isChecked()
        self.cfg["refresh_minutes"] = self.refresh_every.value()
        self.cfg["sweep_hours"] = self.sweep_every.value()
        self.cfg["upload_schedule"] = schedule.clean({
            "on": self.schedule.isChecked(), "from": self.sched_from.time().toString("HH:mm"),
            "to": self.sched_to.time().toString("HH:mm"), "rate": self.sched_rate.text().strip(),
            "weekdays": self.sched_weekdays.isChecked()})
        self.cfg["tray"] = self._tray()
        return self.cfg


class RulesDialog(QDialog):
    """Standing rules applied to files as they enter a queue. The first matching rule wins."""
    ACTIONS = [(tr("Upload first"), "first"), (tr("Hold"), "hold")]

    def __init__(self, parent, rules, mount_names):
        super().__init__(parent)
        self.setWindowTitle(tr("Priority rules"))
        self.resize(640, 380)
        self.mount_names = mount_names
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("Mount"), tr("Files matching"), tr("Action")])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setColumnWidth(0, 150)
        self.table.setColumnWidth(2, 140)
        for rule in rules:
            self._add(rule)
        add = QPushButton(tr("Add rule"))
        add.clicked.connect(lambda: self._add({"mount": "*", "pattern": "*.jpg", "action": "first"}))
        remove = QPushButton(tr("Remove selected"))
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        up = QPushButton(tr("Move up"))
        up.clicked.connect(self._move_up)
        help_text = QLabel(tr("Patterns match the path inside the mount and ignore case: <b>*.heic</b> for a file type, <b>Documents/Invoices/*</b> for a folder and everything in it. When several rules match a file, the one highest in the list applies. Rules are applied while rclonefox is running."))
        help_text.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        row.addWidget(up)
        row.addStretch(1)
        lay = QVBoxLayout(self)
        lay.addWidget(help_text)
        lay.addWidget(self.table, 1)
        lay.addLayout(row)
        lay.addWidget(_buttons(self))

    def _add(self, rule, at=None):
        r = self.table.rowCount() if at is None else at
        self.table.insertRow(r)
        mount = QComboBox()
        mount.addItem(tr("Any mount"), "*")
        for n in self.mount_names:
            mount.addItem(n, n)
        if rule.get("mount", "*") not in ["*"] + list(self.mount_names):
            mount.addItem(rule["mount"], rule["mount"])
        mount.setCurrentIndex(max(0, mount.findData(rule.get("mount", "*"))))
        action = QComboBox()
        for label, value in self.ACTIONS:
            action.addItem(label, value)
        action.setCurrentIndex(max(0, action.findData(rule.get("action", "first"))))
        self.table.setCellWidget(r, 0, mount)
        self.table.setCellWidget(r, 1, QLineEdit(str(rule.get("pattern", ""))))
        self.table.setCellWidget(r, 2, action)
        self.table.setCurrentCell(r, 1)

    def _rule(self, r):
        return {"mount": self.table.cellWidget(r, 0).currentData(),
                "pattern": self.table.cellWidget(r, 1).text().strip(),
                "action": self.table.cellWidget(r, 2).currentData()}

    def _move_up(self):
        r = self.table.currentRow()
        if r > 0:
            rule = self._rule(r)
            self.table.removeRow(r)
            self._add(rule, r - 1)

    def rules(self):
        return [rule for rule in (self._rule(r) for r in range(self.table.rowCount())) if rule["pattern"]]


class ScanDialog(QDialog):
    """Results of the cache check for one or more mounts."""

    def __init__(self, parent, results):
        super().__init__(parent)
        self.setWindowTitle(tr("Files not uploaded yet"))
        self.resize(820, 520)
        tree = QTreeWidget()
        tree.setHeaderLabels([tr("File"), tr("Size"), tr("Last changed")])
        tree.setColumnWidth(0, 540)
        tree.setColumnWidth(1, 90)
        summary = []
        for name, res in results.items():
            if res.error:
                summary.append(f"<b>{plain(name)}</b>: {plain(res.error)}")
                continue
            summary.append(
                tr("<b>{0}</b> (checked {1:%H:%M}): {2} not uploaded and not queued, {3:,} waiting in the queue, {4:,} just written, {5} in {6} could be freed").format(plain(name), datetime.fromtimestamp(res.when), plural(len(res.unqueued), 'file'), len(res.pending), len(res.settling), human_size(res.clean_bytes), plural(len(res.clean), 'uploaded file')))
            groups = [(tr("Not uploaded and not in the queue"), res.unqueued, True),
                      (tr("Just written, not queued yet"), res.settling, False),
                      (tr("Waiting in the upload queue"), res.pending, False)]
            for title, entries, expand in groups:
                if not entries:
                    continue
                top = QTreeWidgetItem(tree, [f"{name}: {title} ({len(entries):,})",
                                             human_size(sum(e.size for e in entries)), ""])
                for e in sorted(entries, key=lambda e: e.path)[:5000]:
                    QTreeWidgetItem(top, [e.path, human_size(e.size), f"{datetime.fromtimestamp(e.mtime):%Y-%m-%d %H:%M}"])
                top.setExpanded(expand)
        label = QLabel("<br>".join(summary) or tr("No check has run yet."))
        label.setWordWrap(True)
        note = QLabel(tr("A file listed as not queued may still be open in a program. If it stays there, restarting the mount makes rclone queue it again."))
        note.setWordWrap(True)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(label)
        lay.addWidget(tree, 1)
        lay.addWidget(note)
        lay.addWidget(box)


class FreeSpaceDialog(QDialog):
    def __init__(self, parent, mount, entries, kept):
        super().__init__(parent)
        self.setWindowTitle(tr("Free up local space: {0}").format(mount.name))
        self.entries = entries
        self.summary = QLabel()
        self.days = QSpinBox(minimum=0, maximum=3650, value=0, suffix=" " + tr("days"))
        self.days.setSpecialValueText(tr("Any time"))
        self.days.valueChanged.connect(self._update)
        self.verify = QCheckBox(tr("First confirm with the remote that each file is there with the same size"))
        self.verify.setChecked(True)
        self.restart = QCheckBox(tr("Stop {0} while removing, then start it again").format(mount.unit))
        self.restart.setChecked(True)
        text = (tr("This removes local cached copies of files that are already uploaded. Nothing is deleted from the remote, and files still waiting to upload are never touched."))
        if kept:
            text += tr(" {0} marked \"always keep on this device\" are left in place.").format(plural(kept, 'file'))
        text += (tr("\n\nStopping the mount is the way rclone documents as safe: uploads in progress start over, programs lose files they have open on the mount, and holds, custom order and the speed limit are reset. Without it the mount keeps running and files rclone has open are skipped; rclone fetches a removed file again the next time it is opened."))
        warn = QLabel(text)
        warn.setWordWrap(True)
        form = QFormLayout()
        form.addRow(tr("Only files not opened for:"), self.days)
        lay = QVBoxLayout(self)
        lay.addWidget(self.summary)
        lay.addLayout(form)
        lay.addWidget(self.verify)
        lay.addWidget(self.restart)
        lay.addWidget(warn)
        self.box = _buttons(self, tr("Free up space"))
        lay.addWidget(self.box)
        self._update()

    def chosen(self):
        import time
        limit = time.time() - self.days.value() * 86400
        return [e for e in self.entries if self.days.value() == 0 or e.atime < limit]

    def _update(self):
        entries = self.chosen()
        self.summary.setText(tr("<b>{0}</b> in {1} can be removed from the local cache.").format(human_size(sum((e.disk for e in entries))), plural(len(entries), 'uploaded file')))
        self.box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(entries))


class NextcloudDialog(QDialog):
    """Sign in to Nextcloud in the browser and save the result as an rclone remote (and a mount)."""
    opened = pyqtSignal(str)
    step = pyqtSignal(str)
    finished_work = pyqtSignal(object, object)

    def __init__(self, parent, existing_remotes, rc_mounts):
        super().__init__(parent)
        self.setWindowTitle(tr("Add a Nextcloud account"))
        self.setMinimumWidth(560)
        self.existing = list(existing_remotes)
        self.rc_mounts = list(rc_mounts)
        self.created = None            # remote name once saved
        self.mounted = False
        self._cancel = threading.Event()
        self.saving = threading.Event()
        self._busy = False
        self._login_url = ""

        self.server = QLineEdit(placeholderText="cloud.example.com")
        name = "Nextcloud"
        n = 2
        while name.lower() in {e.lower() for e in self.existing}:
            name, n = f"Nextcloud{n}", n + 1
        self.name = QLineEdit(name)
        self.mount = QCheckBox(tr("Mount it in ~/{0} now and at every login").format(mountlib.MOUNT_ROOT))
        self.mount.setChecked(True)
        form = QFormLayout()
        form.addRow(tr("Server address:"), self.server)
        form.addRow(tr("Name for this account:"), self.name)
        intro = QLabel(tr("Your browser opens the server's own sign-in page, so this works with two-factor and with single sign-on such as Authentik. rclonefox receives an app password for this device only; you can revoke it in Nextcloud under Settings > Security."))
        intro.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.copy = QPushButton(tr("Copy sign-in link"))
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._login_url))
        self.copy.hide()
        self.go = QPushButton(tr("Sign in with browser"))
        self.go.setDefault(True)
        self.go.clicked.connect(self._start)
        self.cancel = QPushButton(tr("Cancel"))
        self.cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.copy)
        row.addStretch(1)
        row.addWidget(self.go)
        row.addWidget(self.cancel)
        lay = QVBoxLayout(self)
        lay.addWidget(intro)
        lay.addLayout(form)
        lay.addWidget(self.mount)
        lay.addWidget(self.status)
        lay.addLayout(row)
        self.opened.connect(self._opened)
        self.step.connect(self.status.setText)
        self.finished_work.connect(self._done)

    def _set_busy(self, busy):
        self._busy = busy
        for w in (self.server, self.name, self.mount, self.go):
            w.setEnabled(not busy)

    def _start(self):
        name = self.name.text().strip()
        try:
            server = nextcloud.normalise(self.server.text())
            mountlib.check_remote_name(name, self.existing)
            if self.mount.isChecked() and (mountlib.UNIT_DIR / mountlib.unit_name(name)).exists():
                raise ValueError(tr("A mount service for the name {0} already exists. Choose another name.").format(name))
        except ValueError as e:
            self.status.setText(f"<span style='color:#da4453'>{plain(e)}</span>")
            return
        want_mount = self.mount.isChecked()
        self._cancel.clear()
        self.saving.clear()
        self._set_busy(True)
        self.status.setText(tr("Contacting {0}…").format(server))

        def work():
            try:
                account = nextcloud.sign_in(server, self.opened.emit, self._cancel.is_set)
                if self._cancel.is_set():
                    raise nextcloud.Cancelled(tr("Sign-in cancelled."))
                self.saving.set()               # from here on Cancel waits: an account is being written
                self.step.emit(tr("Signed in. Saving the account…"))
                mountlib.create_remote(name, "webdav", {"url": account["url"], "vendor": "nextcloud",
                                                        "user": account["login"], "pass": account["password"]},
                                       self.rc_mounts)
                mounted, problem = False, ""
                if want_mount:
                    self.step.emit(tr("Account saved. Starting the mount…"))
                    try:
                        mountlib.create(name, "", mountlib.default_flags(name, "webdav"))
                        mounted = True
                    except Exception as e:
                        problem = str(e)
                self.finished_work.emit((name, mounted, problem), None)
            except Exception as e:      # shown to the user
                self.finished_work.emit(None, e)

        threading.Thread(target=work, daemon=True).start()

    def _opened(self, url):
        self._login_url = url
        self.copy.show()
        QDesktopServices.openUrl(QUrl(url))
        self.status.setText(tr("Your browser has opened the sign-in page. Finish signing in there and grant access; this window continues by itself. The link is valid for 20 minutes."))

    def _done(self, result, error):
        self.saving.clear()
        self._set_busy(False)
        self.copy.hide()
        if error:
            if self.created is None and not isinstance(error, nextcloud.Cancelled):
                self.status.setText(f"<span style='color:#da4453'>{plain(error)}</span>")
            return
        self.created, self.mounted, problem = result
        if problem:
            warn(self, self.windowTitle(),
                                tr("The account {0} was saved, but the mount could not be started:\n\n{1}\n\nTry Mount > New mount.").format(self.created, problem))
        self.accept()

    def reject(self):
        if self.saving.is_set() and self.created is None:
            return                      # the account is being saved: closing now would hide that it exists
        self._cancel.set()
        super().reject()


class PinsDialog(QDialog):
    """Files and folders marked 'always keep on this device', with how much room they need."""
    HEADROOM = 0.6      # warn when kept files take more than this share of a mount's cache limit

    sized = pyqtSignal(object)

    def __init__(self, parent, pins, info):
        super().__init__(parent)
        self.setWindowTitle(tr("Kept on this device"))
        self.resize(760, 460)
        self.pins = list(pins)
        self.info = info
        self.raise_to = {}          # mount name -> new cache limit in GiB, chosen by the user
        self._sizes = None          # (mount, path) -> (files, bytes); None while the cache is being read
        self.sized.connect(self._sized)
        intro = QLabel(tr("These files and folders are downloaded and kept in the local cache. rclone has no way to lock a file in its cache, so rclonefox re-opens them every few minutes to keep them the most recently used, downloads any that went missing, and warns here when a mount's cache limit is too small for what you keep. Add items from Dolphin's right-click menu."))
        intro.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Mount"), tr("File or folder"), tr("Files cached"), tr("Size on disk")])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 130)
        self.tree.setColumnWidth(1, 390)
        self.warnings = QVBoxLayout()
        remove = QPushButton(tr("Stop keeping selected"))
        remove.clicked.connect(self._remove)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(remove)
        row.addStretch(1)
        row.addWidget(box)
        lay = QVBoxLayout(self)
        lay.addWidget(intro)
        lay.addWidget(self.tree, 1)
        lay.addLayout(self.warnings)
        lay.addLayout(row)
        self._fill()
        # reading a large cache takes a while: not on the thread that draws the window
        threading.Thread(target=self._measure, args=(list(self.pins),), daemon=True).start()

    def _measure(self, pins):
        sizes = {}
        for pin in pins:
            name, rel = pin.get("mount", ""), pin.get("path", "")
            dirs = self.info.get(name) or {}
            try:
                entries = (cachescan.entries_under(dirs["data"], dirs["meta"], rel)
                           if dirs.get("meta") and os.path.isdir(dirs["meta"]) else [])
            except OSError:
                entries = []
            sizes[(name, rel)] = (len(entries), sum(e.disk for e in entries))
        try:
            self.sized.emit(sizes)
        except RuntimeError:
            pass                    # the window was closed meanwhile

    def _sized(self, sizes):
        self._sizes = sizes
        self._fill()

    def _fill(self):
        self.tree.clear()
        while self.warnings.count():
            self.warnings.takeAt(0).widget().deleteLater()
        totals = {}
        for pin in self.pins:
            name, rel = pin.get("mount", ""), pin.get("path", "")
            count, size = (self._sizes or {}).get((name, rel), (None, 0))
            totals[name] = totals.get(name, 0) + size
            item = QTreeWidgetItem(self.tree, [name, rel or tr("(everything)"),
                                               "…" if count is None else f"{count:,}",
                                               "…" if count is None else human_size(size)])
            item.setData(0, Qt.ItemDataRole.UserRole, pin)
        if not self.pins:
            QTreeWidgetItem(self.tree, ["", tr("Nothing is kept yet"), "", ""])
        for name, size in totals.items():
            cap = (self.info.get(name) or {}).get("cap") or 0
            if cap <= 0 or size <= cap * self.HEADROOM or name in self.raise_to:
                continue
            want = max(int(size * 2 / 2**30) + 1, int(cap / 2**30) + 10)
            line = QHBoxLayout()
            label = QLabel(tr("<b>{0}</b>: kept files take {1} of a {2} cache limit. When the cache fills, rclone may drop some of them.").format(plain(name), human_size(size), human_size(cap)))
            label.setWordWrap(True)
            button = QPushButton(tr("Raise limit to {0} GiB").format(want))
            button.setEnabled(bool((self.info.get(name) or {}).get("unit")))
            button.clicked.connect(lambda _c=False, n=name, w=want: self._raise(n, w))
            holder = QWidget()
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(label, 1)
            line.addWidget(button)
            holder.setLayout(line)
            self.warnings.addWidget(holder)

    def _raise(self, name, gib):
        self.raise_to[name] = gib
        self._fill()

    def _remove(self):
        chosen = [i.data(0, Qt.ItemDataRole.UserRole) for i in self.tree.selectedItems()]
        self.pins = [p for p in self.pins if p not in chosen]
        self._fill()
