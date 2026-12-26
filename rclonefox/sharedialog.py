# SPDX-License-Identifier: GPL-3.0-or-later
"""Share options of one Nextcloud file or folder: its public links and the people and groups it is
shared with, each with its rights, password and expiry date. Opened from the file manager menu.

Every change is sent to Nextcloud at once; nothing is kept here. Names and server messages are
shown as plain text.
"""
from PyQt6.QtCore import QDate, Qt, QTimer
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout,
)

from .i18n import tr
from .util import plural
from . import APP_ID, i18n, nextcloud as nc
from .nextcloud import CREATE, DELETE, GROUP, LINK, READ, SHARE, UPDATE, USER

FOLDER_EDIT = READ | UPDATE | CREATE | DELETE
EDITABLE = (LINK, USER, GROUP)      # e-mail, federated, Talk and circle shares are only listed here
FILE_EDIT = READ | UPDATE


def rights(kind, folder):
    """[(text, permissions)] offered for a kind of share, as Nextcloud's own page offers them."""
    if kind == LINK:
        offer = [(tr("View only"), READ), (tr("Can edit"), FOLDER_EDIT if folder else FILE_EDIT)]
        if folder:
            offer.append((tr("File drop (upload only)"), CREATE))
        return offer
    return [(tr("View only"), READ | SHARE), (tr("Can edit"), (FOLDER_EDIT if folder else FILE_EDIT) | SHARE)]


def rights_index(kind, folder, permissions):
    """Which of the offered rights a share has, or None. Nextcloud adds the right to share again
    to public links by itself, so that bit does not decide."""
    offer = [value for _text, value in rights(kind, folder)]
    if permissions in offer:
        return offer.index(permissions)
    loose = [value & ~SHARE for value in offer]
    return loose.index(permissions & ~SHARE) if permissions & ~SHARE in loose else None


def same_rights(a, b):
    return (a & ~SHARE) == (b & ~SHARE)


def rights_text(share):
    index = rights_index(share["type"], share["folder"], share["permissions"])
    if index is not None:
        return rights(share["type"], share["folder"])[index][0]
    if share["permissions"] & ~SHARE == CREATE:
        return tr("File drop (upload only)")
    return tr("Can edit") if share["permissions"] & (UPDATE | CREATE) else tr("View only")


def who_text(share):
    if share["type"] == LINK:
        return tr("Public link") + (f" ({share['label']})" if share["label"] else "")
    if share["type"] == GROUP:
        return tr("Group: {0}").format(share["with"])
    return share["with"] or tr("Someone")


def _warn(parent, text):
    box = QMessageBox(QMessageBox.Icon.Warning, tr("Share options"), str(text), QMessageBox.StandardButton.Ok, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()


class _Busy:
    """A wait cursor while Nextcloud answers."""
    def __enter__(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

    def __exit__(self, *_):
        QApplication.restoreOverrideCursor()


class ShareEditor(QDialog):
    """Rights, password and expiry of one share, new or existing."""

    def __init__(self, parent, kind, folder, who, share=None, rules=None):
        super().__init__(parent)
        self.kind, self.share = kind, share
        # what the administrator requires of public links (nc.share_rules); other shares follow other settings
        rules = rules if kind == LINK and rules else {"password": False, "expire_days": 0, "expire_max": 0}
        self.rules = rules
        self.setWindowTitle(tr("Share options"))
        form = QFormLayout()
        name = QLabel(who)
        name.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(tr("Shared with:"), name)
        self.rights = QComboBox()
        for text, value in rights(kind, folder):
            self.rights.addItem(text, value)
        if share:
            index = rights_index(kind, folder, share["permissions"])
            if index is None:       # rights set on Nextcloud's page that none of these choices matches: kept as they are
                self.rights.addItem(tr("As set in Nextcloud"), share["permissions"])
                index = self.rights.count() - 1
            self.rights.setCurrentIndex(index)
        form.addRow(tr("Rights:"), self.rights)

        self.protect = self.password = None
        if kind == LINK:
            self.protect = QCheckBox(tr("Protect with a password"))
            self.password = QLineEdit()
            self.password.setEchoMode(QLineEdit.EchoMode.Password)
            if share and share["protected"]:
                self.protect.setChecked(True)
                self.password.setPlaceholderText(tr("Unchanged if left empty"))
            if rules["password"]:           # required by the server: it cannot be taken off
                self.protect.setChecked(True)
                self.protect.setEnabled(False)
                self.protect.setToolTip(tr("This Nextcloud server requires a password on public links."))
            self.password.setEnabled(self.protect.isChecked())
            self.protect.toggled.connect(self.password.setEnabled)
            form.addRow(self.protect, self.password)

        self.expire = QCheckBox(tr("Stops working on"))
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")         # as in the list, whatever the desktop's language
        self.date.setMinimumDate(QDate.currentDate().addDays(1))
        self.date.setDate(QDate.currentDate().addDays(rules["expire_days"] or 7))
        if share is None and rules["expire_days"]:          # the server would set it anyway: show it
            self.expire.setChecked(True)
        if share and share["expires"]:
            when = QDate.fromString(share["expires"], "yyyy-MM-dd")
            if when.isValid():
                self.expire.setChecked(True)
                self.date.setMinimumDate(min(when, QDate.currentDate().addDays(1)))
                self.date.setDate(when)
        if rules["expire_max"]:        # a maximum the server holds to
            latest = QDate.currentDate().addDays(rules["expire_max"])
            self.date.setMaximumDate(max(latest, self.date.date()))
            self.expire.setChecked(True)
            self.expire.setEnabled(False)
            self.expire.setToolTip(tr("This Nextcloud server requires public links to stop working within {0}.").format(
                plural(rules["expire_max"], "day")))
        self.date.setEnabled(self.expire.isChecked())
        self.expire.toggled.connect(self.date.setEnabled)
        form.addRow(self.expire, self.date)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        if kind == LINK and share is None:
            note = QLabel(tr("Anyone who gets the link will be able to open it without signing in."))
            note.setWordWrap(True)
            layout.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.button(QDialogButtonBox.StandardButton.Ok).setText(
            tr("Save") if share else tr("Create link") if kind == LINK else tr("Share"))
        box.accepted.connect(self._check)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _check(self):
        if self.protect is not None and self.protect.isChecked() and not self.password.text() \
                and not (self.share and self.share["protected"]):
            _warn(self, tr("Type the password: this Nextcloud server requires one.") if self.rules["password"]
                  else tr("Type the password, or untick \"Protect with a password\"."))
            return
        self.accept()

    def values(self):
        """What was chosen: {"permissions", "password" (None = unchanged, "" = none), "expires" ("" = none)}."""
        password = None
        if self.protect is not None:
            if not self.protect.isChecked():
                password = "" if (self.share and self.share["protected"]) or not self.share else None
            elif self.password.text():
                password = self.password.text()
        return {"permissions": self.rights.currentData(), "password": password,
                "expires": self.date.date().toString("yyyy-MM-dd") if self.expire.isChecked() else ""}


class PeoplePicker(QDialog):
    """Find a person or a group of the Nextcloud server by name."""

    def __init__(self, parent, account, folder):
        super().__init__(parent)
        self.account, self.folder, self.chosen = account, folder, None
        self.setWindowTitle(tr("Share with someone"))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Name, user name or group"))
        self.results = QListWidget()
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.timer = QTimer(self, singleShot=True, interval=400)
        self.timer.timeout.connect(self._find)
        self.search.textChanged.connect(lambda _text: self.timer.start())
        self.results.itemDoubleClicked.connect(lambda _item: self._pick())
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Next"))
        box.accepted.connect(self._pick)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (self.search, self.results, self.status, box):
            layout.addWidget(widget)
        self.resize(420, 360)

    def _find(self):
        text = self.search.text().strip()
        self.results.clear()
        if len(text) < 2:
            self.status.setText("")
            return
        server, login, password, _path = self.account
        try:
            with _Busy():
                found = nc.find_people(server, login, password, text, self.folder)
        except nc.SignInError as e:
            self.status.setText(str(e))
            return
        for label, kind, who in found:
            item = QListWidgetItem(tr("Group: {0}").format(label) if kind == GROUP else label)
            item.setData(Qt.ItemDataRole.UserRole, (kind, who, label))
            self.results.addItem(item)
        self.status.setText("" if found else tr("Nobody found."))
        if found:
            self.results.setCurrentRow(0)

    def _pick(self):
        item = self.results.currentItem()
        if item is None:
            return
        self.chosen = item.data(Qt.ItemDataRole.UserRole)
        self.accept()


class ShareDialog(QDialog):
    def __init__(self, account, name, folder, service, copy):
        super().__init__()
        self.account, self.folder, self.copy = account, folder, copy
        self.setWindowTitle(tr("Share options") + ": " + name)
        self.setWindowIcon(QIcon.fromTheme(APP_ID))
        heading = QLabel(tr("Shares of \"{0}\" on {1}").format(name, service))
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([tr("Shared with"), tr("Rights"), tr("Password"), tr("Expires")])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemSelectionChanged.connect(self._selection)
        self.tree.itemDoubleClicked.connect(lambda _item, _col: self._change())

        self.add_link = QPushButton(QIcon.fromTheme("insert-link"), tr("New public link…"))
        self.add_person = QPushButton(QIcon.fromTheme("im-user"), tr("Share with someone…"))
        self.change = QPushButton(tr("Change…"))
        self.copy_link = QPushButton(QIcon.fromTheme("edit-copy"), tr("Copy link"))
        self.remove = QPushButton(QIcon.fromTheme("edit-delete"), tr("Remove"))
        self.add_link.clicked.connect(lambda: self._add(LINK))
        self.add_person.clicked.connect(lambda: self._add(USER))
        self.change.clicked.connect(self._change)
        self.copy_link.clicked.connect(self._copy)
        self.remove.clicked.connect(self._remove)
        row = QHBoxLayout()
        for button in (self.add_link, self.add_person, self.change, self.copy_link, self.remove):
            row.addWidget(button)
        row.addStretch()
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(heading)
        layout.addWidget(self.tree)
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addWidget(close)
        self.resize(680, 340)
        self.shares = []
        server, login, password, _path = account
        try:
            self.rules = nc.share_rules(server, login, password)
        except (OSError, ValueError):
            self.rules = None
        self._load()

    # ------------------------------------------------------------ helpers
    def _call(self, function, *args, **kwargs):
        """Run one request; on failure show why and return None."""
        server, login, password, _path = self.account
        try:
            with _Busy():
                return function(server, login, password, *args, **kwargs) or True
        except (nc.SignInError, OSError, ValueError) as e:
            _warn(self, e)
            return None

    def _load(self, select=None):
        found = self._call(nc.shares, self.account[3])
        # links first, then people and groups by name
        self.shares = sorted(found, key=lambda s: (s["type"] != LINK, s["with"].lower())) if isinstance(found, list) else []
        failed = found is None
        self.tree.clear()
        for share in self.shares:
            item = QTreeWidgetItem([who_text(share), rights_text(share),
                                    (tr("Yes") if share["protected"] else tr("No")) if share["type"] == LINK else "",
                                    share["expires"] or tr("Never")])
            item.setData(0, Qt.ItemDataRole.UserRole, share["id"])
            self.tree.addTopLevelItem(item)
            if share["id"] == select:
                self.tree.setCurrentItem(item)
        self.status.setText(tr("The shares could not be read.") if failed else "" if self.shares else tr("Not shared yet."))
        self._selection()

    def _current(self):
        item = self.tree.currentItem()
        sid = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        return next((s for s in self.shares if s["id"] == sid), None)

    def _selection(self):
        share = self._current()
        self.change.setEnabled(share is not None and share["type"] in EDITABLE)
        self.remove.setEnabled(share is not None)
        self.copy_link.setEnabled(bool(share and share["url"]))

    # ------------------------------------------------------------ actions
    def _add(self, kind):
        who, target = tr("Anyone with the link"), ""
        if kind != LINK:
            picker = PeoplePicker(self, self.account, self.folder)
            if not picker.exec() or not picker.chosen:
                return
            kind, target, who = picker.chosen
        editor = ShareEditor(self, kind, self.folder, who, rules=self.rules)
        if not editor.exec():
            return
        chosen = editor.values()
        made = self._call(nc.add_share, self.account[3], kind, chosen["permissions"], share_with=target,
                          link_password=chosen["password"] or "", expires=chosen["expires"])   # "": none, said
        if made:
            self._load(select=made["id"])
            if kind == LINK and made.get("url"):
                self._copy()

    def _change(self):
        share = self._current()
        if share is None or share["type"] not in EDITABLE:
            return
        editor = ShareEditor(self, share["type"], share["folder"], who_text(share), share, self.rules)
        if not editor.exec():
            return
        chosen, changes = editor.values(), {}
        if not same_rights(chosen["permissions"], share["permissions"]):
            changes["permissions"] = chosen["permissions"]
        if chosen["password"] is not None:
            changes["password"] = chosen["password"]
        if chosen["expires"] != share["expires"]:
            changes["expireDate"] = chosen["expires"]
        if changes:
            self._call(nc.change_share, share["id"], **changes)
            self._load(select=share["id"])

    def _copy(self):
        share = self._current()
        if not share or not share["url"]:
            return
        if not self.copy(share["url"]):             # the running rclonefox keeps it after this window closes
            QGuiApplication.clipboard().setText(share["url"])
        self.status.setText(tr("Link copied to the clipboard: ") + share["url"])

    def _remove(self):
        share = self._current()
        if share is None:
            return
        box = QMessageBox(QMessageBox.Icon.Warning, tr("Remove share"),
                          tr("Stop sharing with {0}? Whoever uses this share loses access.").format(who_text(share)),
                          parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        yes = box.addButton(tr("Remove"), QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        if box.clickedButton() is yes and self._call(nc.remove_share, share["id"]):
            self._load()


def show(account, name, folder, service, copy):
    """account: (server, login, app password, path below the user's files). Returns an exit status."""
    app = QApplication.instance() or QApplication([APP_ID])
    i18n.install_qt(app)
    app.setDesktopFileName(APP_ID)
    dialog = ShareDialog(account, name, folder, service, copy)
    dialog.exec()
    return 0
