# SPDX-License-Identifier: GPL-3.0-or-later
"""Table model for queued uploads, with built-in filter and sort that keep the selection."""
import os

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionProgressBar

from .i18n import tr
from .rc import HELD_ABOVE
from .util import human_duration, human_rate, human_size, plain_tip

COLUMNS = [tr("Name"), tr("Type"), tr("Folder"), tr("Size"), tr("Progress"), tr("Status"), tr("Tries"), tr("Mount")]
C_NAME, C_TYPE, C_FOLDER, C_SIZE, C_PROGRESS, C_STATUS, C_TRIES, C_MOUNT = range(8)
ROW_ROLE = Qt.ItemDataRole.UserRole


def status_text(row):
    if row.get("down"):
        return tr("Downloading")
    if row["uploading"]:
        return tr("Uploading")
    if row["expiry"] >= HELD_ABOVE:
        return tr("Held")
    if row["expiry"] <= 0:
        return tr("Waiting")
    return tr("Starts in ") + human_duration(row["expiry"])


def make_rows(mount_name, queue, stats):
    """Merge a mount's queue with its in-flight transfer progress."""
    transfers = stats.get("transferring") or []
    live = {t.get("name"): t for t in transfers}
    rows = []
    queued = {q["name"] for q in queue}
    for t in transfers:
        name, src = t.get("name") or "", str(t.get("srcFs") or "")
        if not name or name in queued or not src or src.startswith((":local", "/")):
            continue    # an upload, or not possible to tell
        rows.append({
            "key": (mount_name, "download", name), "mount": mount_name, "id": None, "path": name,
            "name": os.path.basename(name), "ext": os.path.splitext(name)[1][1:].lower(),
            "folder": os.path.dirname(name), "size": t.get("size", 0), "expiry": 0, "tries": 0,
            "uploading": True, "down": True, "pct": t.get("percentage", 0) or 0, "speed": t.get("speed", 0) or 0,
        })
    for q in queue:
        t = live.get(q["name"]) if q.get("uploading") else None
        rows.append({
            "key": (mount_name, q["id"]),
            "mount": mount_name,
            "id": q["id"],
            "path": q["name"],
            "name": os.path.basename(q["name"]),
            "ext": os.path.splitext(q["name"])[1][1:].lower(),
            "folder": os.path.dirname(q["name"]),
            "size": q.get("size", 0),
            "expiry": q.get("expiry", 0),
            "tries": q.get("tries", 0),
            "uploading": bool(q.get("uploading")),
            "pct": (t or {}).get("percentage", 0) or 0,
            "speed": (t or {}).get("speed", 0) or 0,
        })
    return rows


_SORT_KEYS = {
    C_NAME: lambda r: r["name"].lower(),
    C_TYPE: lambda r: (r["ext"], r["name"].lower()),
    C_FOLDER: lambda r: (r["folder"].lower(), r["name"].lower()),
    C_SIZE: lambda r: r["size"],
    C_PROGRESS: lambda r: (not r["uploading"], -r["pct"], r["expiry"]),
    C_STATUS: lambda r: (not r["uploading"], bool(r.get("down")), r["expiry"]),   # real queue order
    C_TRIES: lambda r: r["tries"],
    C_MOUNT: lambda r: (r["mount"].lower(), not r["uploading"], r["expiry"]),
}


class QueueModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._all = []
        self._rows = []
        self._filter = ""
        self._sort_col = C_STATUS
        self._sort_desc = False

    # -- data in ----------------------------------------------------------
    def set_rows(self, rows):
        self._all = rows
        self._rebuild()

    def set_filter(self, text):
        self._filter = text.strip().lower()
        self._rebuild()

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        self._sort_col = column
        self._sort_desc = order == Qt.SortOrder.DescendingOrder
        self._rebuild()

    def _rebuild(self):
        rows = self._all
        if self._filter:
            words = self._filter.split()
            rows = [r for r in rows if all(w in r["path"].lower() for w in words)]
        rows = sorted(rows, key=_SORT_KEYS[self._sort_col], reverse=self._sort_desc)
        self.layoutAboutToBeChanged.emit()
        old = self.persistentIndexList()
        keys = [(self._rows[i.row()]["key"], i.column()) for i in old]
        self._rows = rows
        where = {r["key"]: n for n, r in enumerate(rows)}
        new = [self.index(where[k], c) if k in where else QModelIndex() for k, c in keys]
        self.changePersistentIndexList(old, new)
        self.layoutChanged.emit()

    # -- Qt interface -----------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section]
        return None

    def row(self, n):
        return self._rows[n]

    def rows(self):
        """Rows as currently filtered and sorted."""
        return list(self._rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        c = index.column()
        if role == ROW_ROLE:
            return r
        if role == Qt.ItemDataRole.DisplayRole:
            if c == C_NAME:
                return r["name"]
            if c == C_TYPE:
                return r["ext"]
            if c == C_FOLDER:
                return r["folder"]
            if c == C_SIZE:
                return human_size(r["size"])
            if c == C_PROGRESS:
                return f"{r['pct']}%  {human_rate(r['speed'])}" if r["uploading"] else ""
            if c == C_STATUS:
                return status_text(r)
            if c == C_TRIES:
                return str(r["tries"])
            if c == C_MOUNT:
                return r["mount"]
        if role == Qt.ItemDataRole.ToolTipRole:
            return plain_tip(f"{r['mount']}: {r['path']}")
        if role == Qt.ItemDataRole.TextAlignmentRole and c in (C_SIZE, C_TRIES):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        r = index.data(ROW_ROLE)
        if not r or not r["uploading"]:
            super().paint(painter, option, index)
            return
        style = option.widget.style() if option.widget else QApplication.style()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
        bar = QStyleOptionProgressBar()
        bar.rect = option.rect.adjusted(3, 3, -3, -3)
        bar.minimum, bar.maximum = 0, 100
        bar.progress = max(0, min(100, int(r["pct"])))
        bar.text = index.data(Qt.ItemDataRole.DisplayRole)
        bar.textVisible = True
        bar.textAlignment = Qt.AlignmentFlag.AlignCenter
        bar.state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Horizontal
        bar.palette = option.palette
        style.drawControl(QStyle.ControlElement.CE_ProgressBar, bar, painter, option.widget)
