# SPDX-License-Identifier: GPL-3.0-or-later
"""Pieces of the main window: the summary cards, the "nothing to do" page and the compact tray panel."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

from .i18n import tr
from . import APP_NAME


def _muted(label):
    label.setEnabled(False)         # the palette's own "disabled" colour: readable in light and dark themes
    return label


class Card(QFrame):
    """One figure with a caption, an optional fill bar and a line of detail."""

    def __init__(self, title):
        super().__init__()
        self.setObjectName("card")
        self.setStyleSheet("QFrame#card { border: 1px solid palette(mid); border-radius: 6px; "
                           "background: palette(base); }")
        self.title = _muted(QLabel(title))
        self.value = QLabel()
        self.value.setTextFormat(Qt.TextFormat.PlainText)
        font = self.value.font()
        font.setPointSizeF(font.pointSizeF() * 1.25)
        font.setBold(True)
        self.value.setFont(font)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setRange(0, 1000)
        self.sub = QLabel()
        self.sub.setTextFormat(Qt.TextFormat.RichText)
        for label in (self.value, self.sub):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(3)
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.bar)
        lay.addWidget(self.sub)
        lay.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def show_figure(self, value, sub="", fraction=None, title=None):
        """fraction: how full the bar is (0..1), or None for no bar. sub is rich text."""
        if title:
            self.title.setText(title)
        self.value.setText(value)
        self.sub.setText(sub or "&nbsp;")
        # the bar keeps its place when unused, so the cards do not change height
        self.bar.setValue(int(max(0.0, min(1.0, fraction or 0.0)) * 1000))
        policy = self.bar.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.bar.setSizePolicy(policy)
        self.bar.setVisible(fraction is not None)


class HeaderPanel(QWidget):
    """Top of the window: what is selected, three cards, and notes that need the user's eye."""
    link = pyqtSignal(str)

    def __init__(self, card_titles):
        super().__init__()
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.RichText)
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.title.setFont(font)
        self.cards = [Card(t) for t in card_titles]
        row = QHBoxLayout()
        row.setSpacing(8)
        for card in self.cards:
            row.addWidget(card, 1)
        self.notes = QLabel()
        self.notes.setTextFormat(Qt.TextFormat.RichText)
        self.notes.setWordWrap(True)
        self.notes.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.notes.linkActivated.connect(self.link.emit)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(6)
        lay.addWidget(self.title)
        lay.addLayout(row)
        lay.addWidget(self.notes)

    def show_summary(self, title_html, figures, notes):
        """figures: one dict of Card.show_figure arguments per card. notes: rich-text lines."""
        self.title.setText(title_html)
        for card, figure in zip(self.cards, figures):
            card.show_figure(**figure)
        self.notes.setText("<br>".join(notes))
        self.notes.setVisible(bool(notes))


class EmptyState(QWidget):
    """Shown instead of an empty table: says why it is empty and what can be done next."""

    def __init__(self):
        super().__init__()
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)     # may hold a mount name
        font = self.heading.font()
        font.setPointSizeF(font.pointSizeF() * 1.5)
        self.heading.setFont(font)
        self.heading.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.detail = QLabel()
        self.detail.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        _muted(self.detail)
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        self._tail = None
        lay = QVBoxLayout(self)
        lay.addStretch(2)
        lay.addWidget(self.picture)
        lay.addWidget(self.heading)
        lay.addWidget(self.detail)
        lay.addSpacing(6)
        lay.addLayout(self.buttons)
        lay.addStretch(3)

    def add_button(self, button):
        self.buttons.insertWidget(self.buttons.count() - (1 if self._tail else 0), button)
        if self._tail is None:
            self._tail = True
            self.buttons.addStretch(1)
        return button

    def show_message(self, pixmap, heading, detail):
        self.picture.setPixmap(pixmap)
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))


class Flyout(QWidget):
    """The compact panel opened from the tray icon: how things stand, recent uploads, pause."""
    open_window = pyqtSignal(str)       # mount to select, or "" for the window as it is
    open_folder = pyqtSignal(str)
    toggle_pause = pyqtSignal()
    upload_now = pyqtSignal()

    def __init__(self, icon):
        super().__init__(None, Qt.WindowType.Dialog)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icon)
        self.setFixedWidth(400)
        self.picture = QLabel()
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)     # may hold a mount name
        font = self.heading.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.heading.setFont(font)
        self.detail = _muted(QLabel())
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(self.heading)
        text.addWidget(self.detail)
        top = QHBoxLayout()
        top.addWidget(self.picture)
        top.addLayout(text, 1)
        self.mounts = QListWidget()
        self.recent = QListWidget()
        for lst in (self.mounts, self.recent):
            lst.setFrameShape(QFrame.Shape.NoFrame)
            lst.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            lst.setTextElideMode(Qt.TextElideMode.ElideMiddle)
            lst.setStyleSheet("QListWidget { background: transparent; }")
        self.mounts.itemActivated.connect(lambda i: self.open_window.emit(i.data(Qt.ItemDataRole.UserRole) or ""))
        self.mounts.itemClicked.connect(lambda i: self.open_window.emit(i.data(Qt.ItemDataRole.UserRole) or ""))
        self.recent.itemClicked.connect(lambda i: i.data(Qt.ItemDataRole.UserRole)
                                        and self.open_folder.emit(i.data(Qt.ItemDataRole.UserRole)))
        self.recent_title = _muted(QLabel(tr("Recently uploaded")))
        self.pause = QPushButton()
        self.pause.clicked.connect(self.toggle_pause.emit)
        self.now = QPushButton(QIcon.fromTheme("go-up"), tr("Upload now"))
        self.now.setToolTip(tr("Send at once what waits to upload, and be told when everything is on the server"))
        self.now.clicked.connect(self.upload_now.emit)
        full = QPushButton(QIcon.fromTheme("window-new"), tr("Open rclonefox"))
        full.setDefault(True)
        full.clicked.connect(lambda: self.open_window.emit(""))
        buttons = QHBoxLayout()
        buttons.addWidget(self.pause)
        buttons.addWidget(self.now)
        buttons.addStretch(1)
        buttons.addWidget(full)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.mounts)
        lay.addWidget(self.recent_title)
        lay.addWidget(self.recent)
        lay.addLayout(buttons)

    @staticmethod
    def _fit(lst):
        rows = lst.count()
        lst.setFixedHeight(sum(lst.sizeHintForRow(i) for i in range(rows)) + 4 if rows else 0)
        lst.setVisible(bool(rows))

    def show_state(self, pixmap, heading, detail, mounts, recent, paused, waiting=False):
        """mounts: [(name, icon, text)]. recent: [(text, folder or None)]. waiting: files wait to upload."""
        self.picture.setPixmap(pixmap)
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.mounts.clear()
        for name, icon, text in mounts:
            item = QListWidgetItem(icon, text)
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.mounts.addItem(item)
        self.recent.clear()
        for text, folder in recent:
            item = QListWidgetItem(QIcon.fromTheme("document-open-folder"), text)
            item.setData(Qt.ItemDataRole.UserRole, folder)
            self.recent.addItem(item)
        self.recent_title.setVisible(bool(recent))
        self._fit(self.mounts)
        self._fit(self.recent)
        self.pause.setText(tr("Resume uploads") if paused else tr("Pause uploads"))
        self.pause.setIcon(QIcon.fromTheme("media-playback-start" if paused else "media-playback-pause"))
        self.now.setVisible(waiting and not paused)
        self.adjustSize()

    def changeEvent(self, event):
        super().changeEvent(event)
        # behaves like a pop-up: clicking anywhere else puts it away
        if event.type() == event.Type.ActivationChange and not self.isActiveWindow():
            self.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)
