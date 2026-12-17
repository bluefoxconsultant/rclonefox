# SPDX-License-Identifier: GPL-3.0-or-later
"""Read rclone's VFS cache metadata to find files not yet uploaded and space that can be freed."""
import glob
import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime

from .i18n import tr
from . import host, rc

SETTLE_SECONDS = 300    # a dirty file younger than this may simply still be open or about to queue


@dataclass
class Entry:
    path: str
    size: int
    disk: int          # bytes the cached copy takes on disk
    dirty: bool
    atime: float
    mtime: float       # of the metadata file
    fingerprint: str = ""   # size and modified time of the remote copy this cache entry came from
    absent: str = ""        # set by check_on_remote when the remote no longer lists it: renamed, folder or gone
    found_as: str = ""      # set by check_on_remote: the other name the remote has the same content under


@dataclass
class ScanResult:
    when: float = 0.0
    error: str = ""
    entries: list = field(default_factory=list)
    pending: list = field(default_factory=list)     # dirty and in the upload queue
    unqueued: list = field(default_factory=list)    # dirty, old, and not in the queue
    settling: list = field(default_factory=list)    # dirty and recent
    clean: list = field(default_factory=list)       # uploaded; cached copy can go

    @property
    def clean_bytes(self):
        return sum(e.disk for e in self.clean)


def cache_dirs(mount, vfs=None):
    """(data_dir, meta_dir) for a mount, from its own stats or by looking in the default cache."""
    disk = (vfs or {}).get("diskCache") or {}
    base = os.path.join(host.cache_home(), "rclone")
    if isinstance(disk.get("path"), str) and isinstance(disk.get("pathMeta"), str) and disk["path"] and disk["pathMeta"]:
        # a socket in this user's runtime folder is the mount itself; a TCP port could be answered by anyone,
        # so from there only folders inside rclone's own cache are accepted as places to delete from
        own = os.path.realpath(base) + os.sep
        if str(getattr(mount, "url", "")).startswith("unix://") or all(
                os.path.realpath(p).startswith(own) for p in (disk["path"], disk["pathMeta"])):
            return disk["path"], disk["pathMeta"]
    remote, _, sub = (mount.source or mount.name + ":").partition(":")
    found = [d for d in glob.glob(os.path.join(base, "vfsMeta", glob.escape(remote) + "*"))
             if os.path.basename(d) == remote or os.path.basename(d).startswith(remote + "{")]
    if len(found) != 1:
        return None, None
    meta = os.path.join(found[0], sub.strip("/")) if sub.strip("/") else found[0]
    return meta.replace(os.sep + "vfsMeta" + os.sep, os.sep + "vfs" + os.sep, 1), meta


def _parse_time(text):
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return 0.0


def read_entry(meta_dir, data_dir, rel):
    meta_path = os.path.join(meta_dir, rel)
    try:
        with open(meta_path) as f:
            info = json.load(f)
        mtime = os.stat(meta_path).st_mtime
        if not isinstance(info, dict):
            return None
        size = int(info.get("Size") or 0)
    except (OSError, ValueError, TypeError):
        return None
    try:
        disk = os.stat(os.path.join(data_dir, rel)).st_blocks * 512
    except OSError:
        disk = 0
    return Entry(rel, size, disk, bool(info.get("Dirty")),
                 _parse_time(info.get("ATime")), mtime, str(info.get("Fingerprint") or ""))


def scan(mount, data_dir, meta_dir):
    """Walk the cache metadata and sort every cached file into pending / unqueued / clean."""
    res = ScanResult(when=time.time())
    if not meta_dir or not os.path.isdir(meta_dir):
        res.error = tr("The cache folder for this mount was not found.")
        return res
    try:
        queued = {q["name"] for q in rc.queue(mount, timeout=15)}
    except rc.RcError as e:
        res.error = tr("Could not read the upload queue: {0}").format(e)
        return res
    for root, _dirs, files in os.walk(meta_dir):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), meta_dir)
            e = read_entry(meta_dir, data_dir, rel)
            if e:
                res.entries.append(e)
    suspects = []
    now = time.time()
    for e in res.entries:
        if not e.dirty:
            if e.disk:
                res.clean.append(e)
        elif e.path in queued:
            res.pending.append(e)
        elif now - e.mtime < SETTLE_SECONDS:
            res.settling.append(e)
        else:
            suspects.append(e)
    if suspects:
        # Look again: anything queued or uploaded since the walk is not a problem.
        try:
            queued = {q["name"] for q in rc.queue(mount, timeout=15)}
        except rc.RcError:
            pass
        for e in suspects:
            fresh = read_entry(meta_dir, data_dir, e.path)
            if fresh is None or not fresh.dirty:
                continue
            (res.pending if e.path in queued else res.unqueued).append(fresh)
    return res


CHECK_GROUP = "rclonefox-check"       # rclone keeps these calls' statistics apart from the mount's own
CHECKERS = 6


class Cancelled(Exception):
    pass


HASH_NAMES = {32: "md5", 40: "sha1", 64: "sha256"}     # by the length of the checksum in a fingerprint


def _checksum(entry):
    """(type, value) of the remote checksum rclone noted for this cached copy, or (None, "")."""
    value = entry.fingerprint.rpartition(",")[2].strip().lower() if entry.fingerprint.count(",") >= 2 else ""
    return HASH_NAMES.get(len(value)), value


def _listing(mount, folder, hash_type=None):
    """The files of a folder on the remote, or None when the folder is not there.

    One listing, no question beforehand: on a slow server every request counts. A missing folder
    makes rclone count an error; it is counted in a group of its own, which is deleted at once so
    that the mount does not show an error that is not one.
    """
    opt = {"noModTime": True, "noMimeType": True}
    if hash_type:
        opt.update(showHash=True, hashTypes=[hash_type])
    try:
        listing = rc.call(mount, "operations/list",
                          {"fs": mount.source, "remote": folder, "_group": CHECK_GROUP, "opt": opt}, timeout=120)
    except rc.RcError as e:
        try:
            rc.call(mount, "core/stats-delete", {"group": CHECK_GROUP}, timeout=10)
        except rc.RcError:
            pass
        if "directory not found" in str(e).lower():
            return None
        raise
    return [i for i in listing.get("list") or [] if isinstance(i, dict) and "Name" in i and not i.get("IsDir")]


def _remote_sizes(mount, folder):
    """{file name: size} for a folder on the remote, or None when the folder is not there."""
    files = _listing(mount, folder)
    return None if files is None else {i["Name"]: i.get("Size") for i in files}


def _remote_checksums(mount, folder, hash_type):
    """{checksum: file name} for a folder on the remote; empty when it cannot be had."""
    try:
        files = _listing(mount, folder, hash_type) or []
    except rc.RcError:
        return {}
    found = {}
    for i in files:
        value = (i.get("Hashes") or {}).get(hash_type) if isinstance(i.get("Hashes"), dict) else None
        if isinstance(value, str) and value:
            found[value.lower()] = i["Name"]
    return found


def _check_folder(mount, folder, entries):
    """(confirmed, absent) for the entries of one folder. Raises RcError when it cannot be listed."""
    sizes = _remote_sizes(mount, folder)
    known = {os.path.basename(e.path) for e in entries}
    other = {size for name, size in (sizes or {}).items() if name not in known}
    confirmed, absent = [], []
    for e in entries:
        name = os.path.basename(e.path)
        if sizes is None or name not in sizes:
            e.absent = "folder" if sizes is None else "renamed" if e.size in other else "gone"
            absent.append(e)
        elif sizes[name] == e.size:
            confirmed.append(e)
    # "renamed" so far only means a file of that size is there. Where rclone noted the checksum of
    # the remote copy, ask the remote for its checksums: the same one under another name proves it.
    types = {_checksum(e)[0] for e in absent if e.absent == "renamed"} - {None}
    for hash_type in sorted(types):
        sums = _remote_checksums(mount, folder, hash_type)
        if not sums:
            continue            # this remote gives none: those entries stay "probably renamed"
        for e in [e for e in absent if e.absent == "renamed" and _checksum(e)[0] == hash_type]:
            if _checksum(e)[1] in sums:
                e.absent, e.found_as = "", sums[_checksum(e)[1]]
                absent.remove(e)
                confirmed.append(e)
            else:
                e.absent = "gone"       # same size, other content: not this file under a new name
    return confirmed, absent


def check_on_remote(mount, entries, progress=None, cancelled=None):
    """Sort entries by what the remote itself says. One listing per folder, several at a time.

    Returns (confirmed, absent, failed_dirs): entries the remote has, entries it does not list
    (deleted, renamed or moved there), and the number of folders that could not be listed. An
    entry listed with another size is in neither list.
    Confirmed means listed under the same name with the same size, or, with .found_as set to the
    new name, listed in the same folder under another name with the very checksum rclone noted
    for this copy. Each absent entry says why in .absent: "folder" (its folder is not there),
    "renamed" (the folder holds a file of the same size under a name this cache does not know, and
    no checksum could settle it) or "gone".
    progress(done, total) is called as folders are answered; cancelled is a threading.Event.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    by_dir = {}
    for e in entries:
        by_dir.setdefault(os.path.dirname(e.path), []).append(e)
    confirmed, absent, failed_dirs, done = [], [], 0, 0
    if progress:
        progress(0, len(by_dir))
    with ThreadPoolExecutor(max_workers=CHECKERS) as pool:
        jobs = {pool.submit(_check_folder, mount, folder, by_dir[folder]): folder for folder in sorted(by_dir)}
        try:
            for job in as_completed(jobs):
                if cancelled is not None and cancelled.is_set():
                    raise Cancelled()
                done += 1
                if progress:
                    progress(done, len(by_dir))
                try:
                    found, missing = job.result()
                except rc.RcError:
                    failed_dirs += 1
                    continue
                confirmed += found
                absent += missing
        finally:
            for job in jobs:
                job.cancel()        # those not started yet; the few in flight finish on their own
    return confirmed, absent, failed_dirs


def verify_on_remote(mount, entries, progress=None, cancelled=None):
    """Keep only entries the remote lists with the same size. Returns (confirmed, folders not listed)."""
    confirmed, _absent, failed_dirs = check_on_remote(mount, entries, progress, cancelled)
    return confirmed, failed_dirs


def entries_under(data_dir, meta_dir, rel):
    """Cache entries for one file or everything below a folder (rel is relative to the mount root)."""
    start = os.path.join(meta_dir, rel) if rel else meta_dir
    if os.path.isfile(start):
        e = read_entry(meta_dir, data_dir, rel)
        return [e] if e else []
    found = []
    for root, _dirs, files in os.walk(start):
        for name in files:
            e = read_entry(meta_dir, data_dir, os.path.relpath(os.path.join(root, name), meta_dir))
            if e:
                found.append(e)
    return found


def _open_in_rclone(mount):
    """Paths the mount's rclone process currently has open, or None if that cannot be read."""
    try:
        pid = rc.call(mount, "core/pid")["pid"]
        paths = host.open_files(pid)
        return None if paths is None else {p.removesuffix(" (deleted)") for p in paths}
    except (rc.RcError, OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        return None


def _delete(data_dir, meta_dir, entries, skip=()):
    removed = freed = 0
    for e in entries:
        data = os.path.join(data_dir, e.path)
        if data in skip or os.path.realpath(data) in skip:      # /proc names open files by their real path
            continue
        now = read_entry(meta_dir, data_dir, e.path)
        if now is None or now.dirty or now.size != e.size:
            continue    # changed since it was checked: leave it alone
        try:
            os.unlink(data)
            os.unlink(os.path.join(meta_dir, e.path))
        except OSError:
            continue
        removed += 1
        freed += now.disk
    return removed, freed


MOUNT_WAIT = 300        # seconds to wait for a restarted mount; a slow storage can take minutes to answer


def wait_mounted(mount, seconds=MOUNT_WAIT):
    """Wait until the mount's folder is a mount again. The service counts as started before that."""
    folder = getattr(mount, "mountpoint", "") or ""
    if not folder:
        return True
    deadline = time.monotonic() + seconds
    while not os.path.ismount(folder):
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)
    return True


def free_space(mount, data_dir, meta_dir, entries, restart):
    """Delete cached copies of uploaded files. Returns (files_removed, bytes_freed).

    With restart, the mount is stopped first and started afterwards: rclone's
    documented-safe way. Without it the mount keeps running; rclone notices a
    missing cache file and fetches it again when next opened, and anything it
    has open or still has queued is skipped.
    """
    entries = [e for e in entries if not e.dirty and e.disk]
    if restart:
        def systemctl(verb):
            p = host.run(["systemctl", "--user", verb, mount.unit], text=True, timeout=180, stdin=subprocess.DEVNULL)
            if p.returncode:
                raise RuntimeError(p.stderr.strip() or f"systemctl {verb} failed")
        systemctl("stop")
        try:
            return _delete(data_dir, meta_dir, entries)
        finally:
            systemctl("start")
    open_now = _open_in_rclone(mount)
    if open_now is None:
        raise RuntimeError(tr("Could not see which files the mount has open, so nothing was removed."))
    queued = {q["name"] for q in rc.queue(mount, timeout=15)}
    return _delete(data_dir, meta_dir, [e for e in entries if e.path not in queued], skip=open_now)
