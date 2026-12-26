# SPDX-License-Identifier: GPL-3.0-or-later
"""Read folders again from the remote by itself, while rclonefox runs, as the preferences ask.

A mount keeps the listing of a folder for --dir-cache-time and reads it again only when something
opens the folder after that; a file manager already showing the folder is never told. Most remotes
(Nextcloud and other WebDAV servers, S3, SFTP...) do not report what changed on them, so a file
added on the website or on another computer can stay out of sight.

Two passes, each with its own interval (preferences, or a mount's own settings):

- folders in use: the top of the mount, the folders kept on this device, and the folders of files
  opened or transferred lately. Few folders, read again often.
- the whole mount, one folder after the other at a gentle pace, and only while the mount is idle
  (nothing waiting or moving): it stops as soon as uploads start and goes on later from where it
  was. Not on Google Drive, OneDrive and Dropbox, which tell rclone what changed on them.

A folder whose content differs from the last time it was read is announced to the file managers
(Dolphin lists it again by itself), so changes show without pressing F5.
"""
import collections
import os
import posixpath
import time

from . import rc
from .mounts import CHANGE_NOTICE

IN_USE_HOURS = 24        # a file opened or transferred this recently makes its folder one "in use"
IN_USE_LIMIT = 30        # at most this many folders in use per mount (besides the top and kept folders)
MAX_FOLDERS = 20000      # a whole-mount pass remembers at most this many folders
SWEEP_PAUSE = 0.2        # seconds between two folders of a whole-mount pass
STEP_SECONDS = 45        # one step of a whole-mount pass; the next one goes on from there
IDLE_SECONDS = 180       # a mount is idle once nothing has waited or moved for this long
GONE = "file does not exist"


def settings_for(cfg, name):
    """(minutes between passes over the folders in use, hours between whole-mount passes); 0 is never."""
    own = (cfg.get("mount_refresh") or {}).get(name) or {}
    minutes = own.get("refresh_minutes", cfg.get("refresh_minutes", 0))
    hours = own.get("sweep_hours", cfg.get("sweep_hours", 0))
    return int(minutes or 0), int(hours or 0)


def folders_in_use(mount_name, pins, entries, activity, now=None, hours=IN_USE_HOURS, limit=IN_USE_LIMIT):
    """Folders (relative to the mount) worth reading again often, the most recently used first.

    entries: the cache check's entries (path, atime: rclone notes when a cached file is opened).
    activity: finished transfers ({"mount", "path", "t"}). Kept items count as their own path and as
    the folder they are in: whichever is a folder is read, the other is skipped.
    """
    now = time.time() if now is None else now
    since = now - hours * 3600
    seen = {}
    for e in entries or ():
        if getattr(e, "atime", 0) >= since:
            folder = posixpath.dirname(e.path)
            seen[folder] = max(seen.get(folder, 0), e.atime)
    for e in activity or ():
        if e.get("mount") == mount_name and e.get("t", 0) >= since:
            folder = posixpath.dirname(str(e.get("path", "")))
            seen[folder] = max(seen.get(folder, 0), e["t"])
    recent = sorted(seen, key=lambda f: (-seen[f], f))[:limit]
    kept = []
    for p in pins or ():
        if p.get("mount") == mount_name:
            path = str(p.get("path", "")).strip("/")
            kept += [path, posixpath.dirname(path)] if path else [""]
    wanted = [""] + kept + recent
    return list(dict.fromkeys(f.strip("/") for f in wanted))


class Tracker:
    """What one mount's folders held when last read, and where its whole-mount pass is.

    Used by one background job at a time.
    """

    def __init__(self, mount, backend=""):
        self.mount = mount
        self.notices = backend in CHANGE_NOTICE     # rclone already keeps these listings up to date
        self.known = {}                 # folder -> frozenset of the names in it
        self.pending = collections.deque()
        self.sweep_started = None       # time.time() of the pass under way, or None
        self.sweep_done = None          # time.time() the last whole-mount pass ended
        self.sweep_read = 0             # folders read in the pass under way
        self.sweep_changed = 0
        self.last_in_use = None         # time.time() of the last pass over the folders in use

    # -- reading ---------------------------------------------------------
    def _path(self, rel):
        return os.path.join(self.mount.mountpoint, rel) if rel else self.mount.mountpoint

    def _list(self, rel):
        """(names, sub-folders) as the mount shows the folder now; None if it is not a folder."""
        names, subs = set(), []
        try:
            with os.scandir(self._path(rel)) as it:
                for entry in it:
                    names.add(entry.name)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            subs.append(posixpath.join(rel, entry.name))
                    except OSError:
                        pass
        except (NotADirectoryError, FileNotFoundError):
            return None
        return frozenset(names), sorted(subs)

    def _refresh(self, rel):
        """Have the mount read the folder from the remote. None, or rclone's reason it could not."""
        if self.notices:
            return None
        # rclone takes the top of the mount only as "no folder named": dir="" is "file does not exist"
        result = rc.call(self.mount, "vfs/refresh", {"dir": rel} if rel else {}, timeout=120).get("result")
        return result.get(rel, "OK") if isinstance(result, dict) else "OK"

    def _forget(self, rel):
        prefix = rel + "/"
        for folder in [f for f in self.known if f == rel or f.startswith(prefix)]:
            del self.known[folder]

    def visit(self, rel, baseline=False):
        """Read one folder again. Returns (changed, sub-folders).

        changed is True when the folder was read before (or, with baseline, listed just now from what
        the mount had) and its names differ. A folder gone from the remote is forgotten, with all
        below it; its parent shows the change. RcError when the mount does not answer.
        """
        before = self.known.get(rel)
        if before is None and baseline and not self.notices:
            try:
                listed = self._list(rel)
            except OSError:
                listed = None
            before = listed[0] if listed else None
        answer = self._refresh(rel)
        if answer not in (None, "OK"):
            if answer == GONE:
                self._forget(rel)
            return False, []
        try:
            listed = self._list(rel)
        except OSError:
            return False, []            # unreadable here (no permission...): left as it was
        if listed is None:
            self._forget(rel)
            return False, []
        names, subs = listed
        for name in (before or frozenset()) - names:
            self._forget(posixpath.join(rel, name))     # a folder gone from here, and all below it
        if rel in self.known or len(self.known) < MAX_FOLDERS:
            self.known[rel] = names
        return before is not None and before != names, subs

    # -- the two passes --------------------------------------------------
    def in_use_pass(self, folders, stop=lambda: False):
        """Read the folders in use again. Returns the full paths of those that changed."""
        changed = []
        for rel in folders:
            if stop():
                break
            differs, _subs = self.visit(rel, baseline=True)
            if differs:
                changed.append(self._path(rel))
        self.last_in_use = time.time()
        return changed

    def sweep_step(self, stop=lambda: False, seconds=STEP_SECONDS, pause=SWEEP_PAUSE):
        """Go on with the whole-mount pass for a while. Returns (changed full paths, True once it is done).

        stop() says to put it aside (the mount got busy, the program is ending): it goes on next time.
        """
        if self.sweep_started is None:
            self.sweep_started, self.sweep_read, self.sweep_changed = time.time(), 0, 0
            self.pending = collections.deque([""])
        changed = []
        until = time.monotonic() + seconds
        while self.pending and not stop() and time.monotonic() < until:
            rel = self.pending.popleft()
            differs, subs = self.visit(rel)
            self.sweep_read += 1
            if differs:
                changed.append(self._path(rel))
                self.sweep_changed += 1
            room = MAX_FOLDERS - self.sweep_read - len(self.pending)
            self.pending.extend(subs[:max(room, 0)])
            if self.pending and pause:
                time.sleep(pause)
        if not self.pending:
            self.sweep_started, self.sweep_done = None, time.time()
            return changed, True
        return changed, False

    def sweep_due(self, hours, now=None):
        """True when a whole-mount pass is under way or the last one is older than hours."""
        if hours <= 0 or self.notices:
            return False
        if self.sweep_started is not None:
            return True
        now = time.time() if now is None else now
        return self.sweep_done is None or now - self.sweep_done >= hours * 3600

    def in_use_due(self, minutes, now=None):
        if minutes <= 0:
            return False
        now = time.time() if now is None else now
        return self.last_in_use is None or now - self.last_in_use >= minutes * 60 - 5
