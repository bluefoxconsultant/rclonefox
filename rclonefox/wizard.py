# SPDX-License-Identifier: GPL-3.0-or-later
"""The account wizard: choose a storage service, enter its details, mount it."""
import os
import re
import subprocess
import threading

from PyQt6.QtCore import QProcess, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .i18n import tr
from . import host, i18n, mounts as mountlib
from .services import FAMILIES, SERVICES, parameters, secret_params
from .util import plain

RED = "#da4453"
GREEN = "#27ae60"


class AccountWizard(QDialog):
    """Three pages: service, details (or browser sign-in), mount. `created` is the new remote's name."""
    tested = pyqtSignal(int, str)       # test number, problem ("" when the storage answered)

    def __init__(self, parent, existing_remotes, rc_mounts=()):
        super().__init__(parent)
        self.setWindowTitle(tr("Add a storage account"))
        self.setMinimumSize(620, 470)
        self.existing = list(existing_remotes)
        self.rc_mounts = list(rc_mounts)
        self.created = None             # remote saved in rclone's configuration
        self.mounted = False
        self.want_nextcloud = False     # the caller opens the Nextcloud sign-in instead
        self.service = None
        self.inputs = []
        self.proc = None                # rclone's browser sign-in, while it runs
        self._link = ""
        self._output = ""
        self._test = 0
        self.tested.connect(self._tested)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._service_page())
        self.details = QWidget()
        self.pages.addWidget(self.details)
        self.pages.addWidget(self._mount_page())

        self.step = QLabel()
        self.step.setStyleSheet("color: palette(placeholder-text);")
        self.back = QPushButton(tr("Back"))
        self.back.clicked.connect(self._go_back)
        self.next = QPushButton()
        self.next.setDefault(True)
        self.next.clicked.connect(self._go_next)
        self.copy = QPushButton(tr("Copy sign-in link"))
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._link))
        self.cancel = QPushButton(tr("Cancel"))
        self.cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.step)
        row.addStretch(1)
        for b in (self.copy, self.back, self.next, self.cancel):
            row.addWidget(b)
        lay = QVBoxLayout(self)
        lay.addWidget(self.pages, 1)
        lay.addLayout(row)
        self._show_page(0)

    # ------------------------------------------------------------ page 1
    def _service_page(self):
        page = QWidget()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(14)
        for family, title in FAMILIES:
            head = QTreeWidgetItem([title])
            head.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font = head.font(0)
            font.setBold(True)
            head.setFont(0, font)
            self.tree.addTopLevelItem(head)
            for s in SERVICES:
                if s.family == family:
                    item = QTreeWidgetItem([s.label])
                    item.setIcon(0, QIcon.fromTheme(s.icon, QIcon.fromTheme("folder-remote")))
                    item.setData(0, Qt.ItemDataRole.UserRole, s)
                    head.addChild(item)
        self.tree.expandAll()
        self.tree.currentItemChanged.connect(lambda *_: self._show_page(0))
        self.tree.itemDoubleClicked.connect(lambda item, _c: self._go_next() if self._picked() else None)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel(tr("Where are the files you want as a folder on this computer?")))
        lay.addWidget(self.tree, 1)
        return page

    def _picked(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    # ------------------------------------------------------------ page 2
    def _build_details(self, service):
        """The form for one service, made from its description."""
        old = self.details
        self.details = QWidget()
        self.pages.insertWidget(1, self.details)
        self.pages.removeWidget(old)
        old.deleteLater()
        self.service, self.inputs = service, []
        self._test += 1                 # an answer still on its way belongs to the form that is gone
        form = QFormLayout()
        self.name = QLineEdit(self._free_name(service.base))
        form.addRow(tr("Name for this account:"), self.name)
        for f in service.fields:
            if f.kind == "choice":
                w = QComboBox()
                for label, value in f.choices:
                    w.addItem(label, value)
                w.setCurrentIndex(max(0, w.findData(f.default)))
            elif f.kind == "check":
                w = QCheckBox(f.label)
                w.setChecked(f.default == "true")
            else:
                w = QLineEdit(f.default)
                w.setPlaceholderText(f.hint)
                if f.kind == "secret":
                    w.setEchoMode(QLineEdit.EchoMode.Password)
            self.inputs.append(w)
            for signal in ("textEdited", "currentIndexChanged", "toggled"):
                if hasattr(w, signal):
                    getattr(w, signal).connect(self._edited)
            if f.kind == "check":
                form.addRow(w)
            elif f.kind == "file":
                browse = QPushButton(tr("Browse…"))
                browse.clicked.connect(lambda _=False, box=w: self._browse(box))
                line = QHBoxLayout()
                line.addWidget(w, 1)
                line.addWidget(browse)
                form.addRow(f.label, line)
            else:
                form.addRow(f.label, w)
        lay = QVBoxLayout(self.details)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QLabel(f"<b>{plain(service.label)}</b>")
        lay.addWidget(title)
        if service.family == "browser":
            intro = QLabel(tr("rclone opens the service's sign-in page in your browser and stores the access it is given. Where the service asks further questions (for example which OneDrive library), rclone's default answer is used; run \"rclone config\" for anything else."))
        else:
            intro = QLabel(tr("These details are saved in rclone's configuration file, which only you can read. Passwords are stored obscured, not encrypted."))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        lay.addLayout(form)
        if service.note:
            note = QLabel(service.note)
            note.setWordWrap(True)
            note.setStyleSheet("color: palette(placeholder-text);")
            lay.addWidget(note)
        self.test = QPushButton(tr("Test the connection"))
        self.test.clicked.connect(self._run_test)
        self.test.setVisible(service.family != "browser")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        line = QHBoxLayout()
        line.addWidget(self.test)
        line.addWidget(self.status, 1)
        lay.addLayout(line)
        lay.addStretch(1)

    def _edited(self, *_):
        """The details changed: what an earlier test said is no longer about them."""
        self._test += 1
        if hasattr(self, "test"):
            self.test.setEnabled(True)
            self.status.setText("")

    def _free_name(self, base):
        taken = {e.lower() for e in self.existing}
        name, n = base, 2
        while name.lower() in taken or (mountlib.UNIT_DIR / mountlib.unit_name(name)).exists():
            name, n = f"{base}{n}", n + 1
        return name

    def _browse(self, box):
        start = os.path.expanduser(box.text() or "~/.ssh")
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose a private key file"), start)
        if path:
            box.setText(path)

    def _values(self):
        out = {}
        for i, (f, w) in enumerate(zip(self.service.fields, self.inputs)):
            if f.kind == "choice":
                out[i] = w.currentData()
            elif f.kind == "check":
                out[i] = "true" if w.isChecked() else "false"
            elif f.kind == "file":
                out[i] = os.path.expanduser(w.text().strip())
            else:
                out[i] = w.text()
        return out

    def _checked(self):
        """(name, parameters) from the form, or None after showing what is wrong."""
        name = self.name.text().strip()
        try:
            mountlib.check_remote_name(name, self.existing)
            if (mountlib.UNIT_DIR / mountlib.unit_name(name)).exists():
                raise ValueError(tr("A mount service for the name {0} already exists. Choose another name.").format(name))
            return name, parameters(self.service, self._values())
        except ValueError as e:
            self._say(str(e), RED)
            return None

    def _host_key(self, params):
        """SFTP: make sure which server answers before a password is sent to it. False if the user stops here."""
        if self.service.kind != "sftp":
            return True
        host, port = params["host"], params.get("port", "22")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            known = mountlib.host_key_file(host, port)
            lines, prints = ([], []) if known else mountlib.scan_host_keys(host, port)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            self._say(str(e), RED)
            return False
        finally:
            QApplication.restoreOverrideCursor()
        if not known:
            box = QMessageBox(QMessageBox.Icon.Warning, self.windowTitle(),
                              tr("This computer has not connected to {0} before. The server identifies itself with:\n\n{1}\n\nIf you can, compare this with the fingerprint its administrator gives you. Continue only if it matches, or if you trust the network you are on.").format(host, "\n".join(prints)),
                              QMessageBox.StandardButton.Cancel, self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            trust = box.addButton(tr("Trust this server"), QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is not trust:
                self._say(tr("Nothing was sent to the server."))
                return False
            known = mountlib.trust_host_keys(lines)
        params["known_hosts_file"] = known      # from now on rclone refuses any other server under this name
        return True

    def _say(self, text, colour=None):
        self.status.setText(f"<span style='color:{colour}'>{plain(text)}</span>" if colour else plain(text))

    def _run_test(self, folder=""):
        got = self._checked()
        if not got or not self._host_key(got[1]):
            return
        self._test += 1
        number, service, params = self._test, self.service, got[1]
        self.test.setEnabled(False)
        self._say(tr("Contacting the storage…"))

        def work():
            try:
                problem = mountlib.test_remote(service.kind, params, folder or "", secret_params(service))
            except Exception as e:      # shown to the user
                problem = str(e) or type(e).__name__
            try:
                self.tested.emit(number, problem)
            except RuntimeError:
                pass                    # the window was closed meanwhile
        threading.Thread(target=work, daemon=True).start()

    def _tested(self, number, problem):
        if number != self._test:
            return
        self.test.setEnabled(True)
        if problem and self.service.family == "keys" and re.search(r"AccessDenied|StatusCode: 403|\b401\b", problem) is None:
            self._say(tr("It did not work: {0}").format(problem), RED)
        elif problem and self.service.family == "keys":
            # keys limited to one bucket may not list the buckets: that is not a wrong key
            self._say(tr("The storage refused to list the buckets. Wrong keys do this, and so do keys limited to one bucket: with such keys, go on and enter the bucket on the next page."), "#c77700")
        elif problem:
            self._say(tr("It did not work: {0}").format(problem), RED)
        else:
            self._say(tr("The storage answered. These details work."), GREEN)

    # -- browser sign-in ----------------------------------------------------
    def _sign_in(self):
        name = self.name.text().strip()
        try:
            mountlib.check_remote_name(name, self.existing)
            if (mountlib.UNIT_DIR / mountlib.unit_name(name)).exists():
                raise ValueError(tr("A mount service for the name {0} already exists. Choose another name.").format(name))
        except ValueError as e:
            self._say(str(e), RED)
            return
        self.name.setEnabled(False)
        self.next.setEnabled(False)
        self.back.setEnabled(False)
        self._say(tr("Starting rclone's sign-in. Your browser should open in a moment…"))
        self._output, self._link = "", ""
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._signed_in)
        self.proc.errorOccurred.connect(self._not_started)
        program, *arguments = host.argv(["rclone", "config", "create", name, self.service.kind])
        self.proc.start(program, arguments)

    def _read(self):
        self._output += bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        for word in self._output.split():
            if word.startswith("http://127.0.0.1:") and not self._link:
                self._link = word
                self.copy.show()
                self._say(tr("Finish signing in in your browser; this window continues by itself. If no page opened, use Copy sign-in link and paste it into your browser."))

    def _not_started(self, error):
        if error == QProcess.ProcessError.FailedToStart and self.proc is not None:
            self._output = self.proc.errorString()
            self._signed_in(1, None)        # "finished" is not sent for a program that never started

    def _signed_in(self, code, _status):
        name = self.name.text().strip()
        self.proc = None
        self.copy.hide()
        try:
            saved = name in mountlib.list_remotes()
        except (RuntimeError, OSError):
            saved = False
        if code != 0 or not saved:
            self.name.setEnabled(True)
            self.next.setEnabled(True)
            self.back.setEnabled(True)
            # rclone prints the saved settings, access token included: never put "key = value" lines on screen
            lines = [line for line in self._output.strip().splitlines()
                     if "127.0.0.1" not in line and not re.match(r"^\s*\S+\s*=", line) and not line.startswith("[")][-3:]
            self.status.setText(tr("<span style='color:#da4453'>The sign-in did not finish.</span> ")
                                + plain(" ".join(lines))[:400])
            return
        self.created = name
        self._show_page(2)

    # ------------------------------------------------------------ page 3
    def _mount_page(self):
        page = QWidget()
        self.mount_title = QLabel()
        self.folder_label = QLabel()
        self.folder = QLineEdit()
        self.cache = QSpinBox()
        self.cache.setRange(1, 4000)
        self.cache.setValue(50)
        self.cache.setSuffix(" " + i18n.unit("GiB"))
        self.cache.setToolTip(tr("How much disk space the local copies of this storage's files may take. Files are downloaded when opened and removed again, oldest first, when the limit is reached."))
        self.mount = QCheckBox(tr("Mount it in ~/{0} now").format(mountlib.MOUNT_ROOT))
        self.mount.setChecked(True)
        self.login = QCheckBox(tr("Start this mount when I log in"))
        self.login.setChecked(True)
        self.mount.toggled.connect(lambda on: [w.setEnabled(on) for w in (self.login, self.cache, self.folder)])
        form = QFormLayout()
        form.addRow(self.folder_label, self.folder)
        form.addRow(tr("Local cache limit:"), self.cache)
        self.mount_status = QLabel()
        self.mount_status.setWordWrap(True)
        self.mount_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.mount_title)
        lay.addWidget(self.mount)
        lay.addLayout(form)
        lay.addWidget(self.login)
        lay.addWidget(self.mount_status)
        lay.addStretch(1)
        return page

    def _finish(self):
        s, folder = self.service, self.folder.text().strip().rstrip("/")
        if s.kind != "sftp":
            folder = folder.lstrip("/")         # on SFTP a leading / means "from the root", not "from my home"
        if self.mount.isChecked() and s.need_folder and not folder:
            self.mount_status.setText(f"<span style='color:{RED}'>{plain(tr('Fill in: {0}').format(s.folder.rstrip(':： ')))}</span>")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if not self.created:
                name, params = self._pending
                if not self._host_key(params):          # normally settled on the page before
                    return
                mountlib.create_remote(name, s.kind, params, self.rc_mounts)
                self.created = name
            if self.mount.isChecked():
                flags = mountlib.with_cache_limit(mountlib.default_flags(self.created, s.kind), self.cache.value())
                mountlib.create(self.created, folder, flags, start_at_login=self.login.isChecked())
                self.mounted = True
        except Exception as e:      # shown to the user
            text = (tr("The account {0} was saved, but the mount could not be started:\n\n{1}").format(self.created, e)
                    if self.created else tr("Could not save the account: {0}").format(e))
            self.mount_status.setText(f"<span style='color:{RED}'>{plain(text)}</span>")
            if self.created:
                self.mount.setChecked(False)        # Finish now closes; New mount can try again
                self.back.setEnabled(False)         # the account exists: no going back to make another in its place
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.accept()

    # ------------------------------------------------------------ moving between pages
    def _show_page(self, index):
        self.pages.setCurrentIndex(index)
        self.step.setText(tr("Step {0} of 3").format(index + 1))
        browser = bool(self.service) and self.service.family == "browser"
        self.copy.setVisible(index == 1 and bool(self._link) and self.proc is not None)
        self.back.setVisible(index > 0)
        self.back.setEnabled(not (index == 2 and self.created))     # a saved account is not undone by going back
        if index == 0:
            self.next.setText(tr("Next"))
            self.next.setEnabled(self._picked() is not None)
        elif index == 1:
            self.next.setText(tr("Sign in with browser") if browser else tr("Next"))
            self.next.setEnabled(True)
        else:
            self.next.setText(tr("Finish"))
            self.next.setEnabled(True)
            s = self.service
            name = self.created or self._pending[0]
            self.mount_title.setText(tr("<b>{0}</b> as a folder on this computer").format(plain(name)))
            self.folder_label.setText(s.folder or tr("Folder to mount (empty: everything):"))
            self.mount.setText(tr("Mount it in ~/{0}/{1} now").format(mountlib.MOUNT_ROOT, name))

    def _go_next(self):
        index = self.pages.currentIndex()
        if index == 0:
            service = self._picked()
            if service is None:
                return
            if service.family == "nextcloud":
                self.want_nextcloud = True
                self.accept()
                return
            if service is not self.service:
                self._build_details(service)
            self._show_page(1)
        elif index == 1:
            if self.service.family == "browser":
                self._sign_in()
                return
            got = self._checked()
            if got and self._host_key(got[1]):
                self._pending = got
                self._show_page(2)
        else:
            self._finish()

    def _go_back(self):
        self._show_page(self.pages.currentIndex() - 1)

    def reject(self):
        if self.proc is not None:
            self.proc.finished.disconnect(self._signed_in)
            self.proc.kill()
            self.proc.waitForFinished(2000)
        super().reject()
