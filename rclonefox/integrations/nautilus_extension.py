# SPDX-License-Identifier: GPL-3.0-or-later
"""rclonefox in GNOME Files (Nautilus): a right-click submenu inside rclone mounts, and status emblems.

Installed by rclonefox into ~/.local/share/nautilus-python/extensions/. Needs the nautilus-python
package. It reads the state file the rclonefox window keeps up to date and starts the rclonefox
command for every action; it does not talk to rclone itself.
"""
import json
import os
import shutil
import subprocess

from gi.repository import GObject, Nautilus

STATE_FILE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                          "rclonefox", "overlay.json")
ACTIONS = [("refresh", "Refresh folder"), ("keep", "Always keep on this device"), ("free", "Free up space"),
           ("first", "Upload first"), ("back", "Upload last"), ("hold", "Hold upload"), ("release", "Release upload"),
           ("always-first", "Always upload this first"), ("always-hold", "Always hold this"),
           ("forget", "Forget rule for this")]
QUEUE_ACTIONS = ("first", "back", "hold", "release")      # they act only on files waiting to upload
# What a storage service may offer for one item; the state file says which ones each mount has.
SERVICE_ACTIONS = ("open-online", "copy-link", "share", "share-options")


def _same_process(pid, start):
    """Is the rclonefox that wrote the state file still running (and not another program with its pid)?"""
    try:
        with open(f"/proc/{int(pid)}/stat") as f:
            now = int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError, TypeError):
        return False
    return not start or now == start


class State:
    """The mounts rclonefox knows, what is queued in each, and what is kept on this device."""

    def __init__(self, path=STATE_FILE):
        self.path, self.stamp = path, None
        self.mounts, self.pins, self.labels = [], [], {}

    def refresh(self):
        try:
            st = os.stat(self.path)
            stamp = (st.st_mtime_ns, st.st_ino)
        except OSError:
            stamp = None
        if stamp == self.stamp:
            return
        self.stamp, self.mounts, self.pins, self.labels = stamp, [], [], {}
        try:
            with open(self.path) as f:
                data = json.load(f)
            labels = data.get("labels")                     # menu texts in rclonefox's language
            self.labels = labels if isinstance(labels, dict) else {}
            live = _same_process(data.get("pid"), data.get("start"))    # the queue is only current while it runs
            for m in data.get("mounts") or []:
                root = os.path.normpath(str(m.get("root") or ""))
                if not root or root == "/" or root == ".":
                    continue
                queued = set(q for q in m.get("queued") or [] if isinstance(q, str)) if live else set()
                dirs = set()
                for q in queued:
                    while "/" in q:
                        q = q.rsplit("/", 1)[0]
                        if q in dirs:
                            break
                        dirs.add(q)
                offered = [(str(a[0]), str(a[1])) for a in m.get("actions") or []
                           if isinstance(a, list) and len(a) == 2 and a[0] in SERVICE_ACTIONS and a[1]]
                if not offered and m.get("nextcloud"):         # state written by an older rclonefox
                    offered = [("share", str(self.labels.get("share") or "Create public link…"))]
                self.mounts.append({"root": root, "data": str(m.get("data") or ""), "meta": str(m.get("meta") or ""),
                                    "actions": offered, "live": live,
                                    "queued": queued, "queued_dirs": dirs})
            self.pins = [os.path.normpath(p) for p in data.get("pins") or [] if isinstance(p, str)]
        except (OSError, ValueError, AttributeError, TypeError):
            self.mounts, self.pins = [], []

    def mount_of(self, path):
        """The innermost mount holding path, as the rclonefox command picks it."""
        found = [m for m in self.mounts if path == m["root"] or path.startswith(m["root"] + "/")]
        return max(found, key=lambda m: len(m["root"])) if found else None

    def waiting(self, path):
        """Something under path waits to upload, or rclonefox is not running to say otherwise."""
        m = self.mount_of(path)
        if m is None or not m["live"]:
            return True
        if path == m["root"]:
            return bool(m["queued"])
        rel = path[len(m["root"]) + 1:]
        return rel in m["queued"] or rel in m["queued_dirs"]

    def emblem(self, path):
        """Emblem name for a path, or None. Same rules as the Dolphin plugin."""
        m = self.mount_of(path)
        if m is None:
            return None
        if path == m["root"]:
            return "rclonefox-syncing" if m["queued"] else None
        rel = path[len(m["root"]) + 1:]
        if rel in m["queued"] or rel in m["queued_dirs"]:
            return "rclonefox-syncing"
        if not m["data"]:
            return None
        cached = os.path.join(m["data"], rel)
        if not os.path.lexists(cached):
            return "rclonefox-cloud"            # nothing of it is on this device
        is_dir = os.path.isdir(cached)
        if not m["live"] and not is_dir and _dirty(os.path.join(m["meta"], rel)):
            return "rclonefox-syncing"
        if any(path == pin or path.startswith(pin + "/") for pin in self.pins):
            return "rclonefox-kept"
        return None if is_dir else "rclonefox-local"


def _dirty(meta_path):
    """rclone's own record says the file is not uploaded yet (used when rclonefox is not running)."""
    try:
        with open(meta_path) as f:
            return bool(json.loads(f.read(1 << 20)).get("Dirty"))
    except (OSError, ValueError, AttributeError):
        return False


def _local_path(item):
    if item.get_uri_scheme() != "file":
        return None
    location = item.get_location()
    path = location.get_path() if location is not None else None
    return os.path.normpath(path) if path else None


class RclonefoxExtension(GObject.GObject, Nautilus.MenuProvider, Nautilus.InfoProvider):
    def __init__(self):
        super().__init__()
        self.state = State()

    # ---- right-click menu -------------------------------------------------
    def _menu(self, paths, tag):
        self.state.refresh()
        mounts = [self.state.mount_of(p) for p in paths]
        if not paths or any(m is None for m in mounts):
            return []                           # only inside rclone mounts
        top = Nautilus.MenuItem(name=f"Rclonefox::{tag}", label="rclonefox", icon="rclonefox")
        sub = Nautilus.Menu()
        top.set_submenu(sub)
        entries = [(action, str(self.state.labels.get(action) or label)) for action, label in ACTIONS]
        if len(paths) == 1:
            entries += mounts[0]["actions"]
        waiting = any(self.state.waiting(p) for p in paths)
        for action, label in entries:
            item = Nautilus.MenuItem(name=f"Rclonefox::{tag}::{action}", label=label)
            if action in QUEUE_ACTIONS and not waiting:
                item.set_property("sensitive", False)         # greyed out: there is nothing to act on
            item.connect("activate", self._run, action, paths)
            sub.append_item(item)
        return [top]

    def _run(self, _item, action, paths):
        program = shutil.which("rclonefox") or os.path.expanduser("~/.local/bin/rclonefox")
        try:
            subprocess.Popen([program, action, "--", *paths], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def get_file_items(self, *args):            # (files) in Nautilus 43+, (window, files) before
        paths = [_local_path(f) for f in args[-1]]
        return [] if None in paths else self._menu(paths, "files")

    def get_background_items(self, *args):      # right-click on the empty part of a folder
        path = _local_path(args[-1])
        return self._menu([path], "folder") if path else []

    # ---- status emblems ---------------------------------------------------
    def update_file_info(self, item):
        path = _local_path(item)
        if path:
            self.state.refresh()
            emblem = self.state.emblem(path)
            if emblem:
                item.add_emblem(emblem)
        return Nautilus.OperationResult.COMPLETE
