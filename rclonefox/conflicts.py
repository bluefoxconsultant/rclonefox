# SPDX-License-Identifier: GPL-3.0-or-later
"""Spot queued uploads that would overwrite something that changed on the remote.

rclone's cache record for a file holds the "fingerprint" (size and modified time)
of the remote copy the local edit started from. If the remote copy no longer
matches it, someone else changed the file in the meantime.
"""
import json
import os
import re
import shutil
import socket
import tempfile
import time
from datetime import datetime

from .i18n import tr
from . import rc
from .store import CACHE_DIR, parse_time
from .util import private_dir

_GO_TIME = re.compile(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)(\.\d+)? ([+-]\d{4})")


def base_version(fingerprint):
    """(size, modified time as epoch seconds) of the remote copy a local edit is based on, or None."""
    if not fingerprint:
        return None
    parts = fingerprint.split(",")
    try:
        size = int(parts[0])
    except ValueError:
        return None
    m = _GO_TIME.match(parts[1]) if len(parts) > 1 else None
    if not m:
        return size, None
    frac = (m.group(3) or "")[:7]
    try:
        when = datetime.strptime(f"{m.group(1)} {m.group(2)}{frac} {m.group(4)}",
                                 "%Y-%m-%d %H:%M:%S.%f %z" if frac else "%Y-%m-%d %H:%M:%S %z").timestamp()
    except ValueError:
        when = None
    return size, when


def _just_downloaded(mount, seconds=180):
    """Paths whose download finished very recently. The version rclonefox noted for them may be out of
    date (the note is refreshed a few seconds after a download), so it must not be used as a base."""
    try:
        done = rc.call(mount, "core/transferred").get("transferred") or []
    except rc.RcError:
        return set()
    recent = set()
    for x in done if isinstance(done, list) else []:
        if not isinstance(x, dict) or x.get("checked") or x.get("error"):
            continue
        if str(x.get("srcFs") or "").startswith((":local", "/")):
            continue    # an upload
        if time.time() - parse_time(x.get("completed_at")) < seconds:
            recent.add(str(x.get("name") or ""))
    return recent


def check(mount, meta_dir, queue_items, bases):
    """Compare queued files with the remote. Returns ({path: reason}, folders that could not be listed).

    A file counts as a conflict only when the remote copy exists and differs from the
    version the local file is known to be based on. That version comes from rclone's
    own record for a file edited in place, or from bases (path -> fingerprint, noted by
    rclonefox while the file sat unchanged in the cache) for programs that save by
    writing a new file over the old one. With no known base, nothing is claimed.
    """
    by_dir = {}
    for q in queue_items:
        by_dir.setdefault(os.path.dirname(q["name"]), []).append(q)
    found, failed = {}, 0
    if any(q["name"] in bases for q in queue_items):
        bases = {p: f for p, f in bases.items() if p not in _just_downloaded(mount)}
    for folder, items in by_dir.items():
        known = []
        for q in items:
            try:
                with open(os.path.join(meta_dir, q["name"])) as f:
                    info = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(info, dict):
                continue
            base = base_version(info.get("Fingerprint") or bases.get(q["name"]))
            if base is not None:
                known.append((q, base))
        if not known:
            continue        # nothing to compare: do not bother the remote
        if not rc.folder_exists(mount, folder):
            continue        # a new folder: nothing there to overwrite
        try:
            listing = rc.call(mount, "operations/list", {"fs": mount.source, "remote": folder,
                                                         "opt": {"noMimeType": True}}, timeout=90)
        except rc.RcError as e:
            if "not found" not in str(e).lower():
                failed += 1
            continue
        remote = {i["Name"]: i for i in listing.get("list") or []
                  if isinstance(i, dict) and "Name" in i and not i.get("IsDir")}
        for q, (size, when) in known:
            there = remote.get(os.path.basename(q["name"]))
            if there is None:
                continue    # renamed or new on the remote side: uploading overwrites nothing
            changed = there.get("Size") != size
            if not changed and when is not None:
                changed = abs(parse_time(there.get("ModTime")) - when) > 2
            if changed:
                found[q["name"]] = tr("It was changed on the remote after you opened it")
    return found, failed


def keep_both_name(path):
    """Name for the local version when both are kept: 'report (conflict from host 2026-01-31 1405).odt'."""
    stem, ext = os.path.splitext(path)
    return f"{stem} (conflict from {socket.gethostname()} {time.strftime('%Y-%m-%d %H%M')}){ext}"


def _unused(mountpoint, path):
    """path, or path with a number added, so that an earlier conflict copy is never overwritten."""
    stem, ext = os.path.splitext(path)
    candidate, n = path, 2
    while os.path.lexists(os.path.join(mountpoint, candidate)):
        candidate, n = f"{stem} {n}{ext}", n + 1
    return candidate


def keep_both(mount, path):
    """Keep the remote's version under the original name and yours under a 'conflict' name.

    The file must not simply be renamed in the mount: rclone would rename the remote
    copy with it and then upload yours on top, destroying the other version. Instead
    your version is copied to a new file, and the original is refreshed from the remote.
    Returns the new name (relative to the mount root).
    """
    new = _unused(mount.mountpoint, keep_both_name(path))
    mine, theirs_local = os.path.join(mount.mountpoint, path), os.path.join(mount.mountpoint, new)
    shutil.copyfile(mine, theirs_local)                     # 1. your version, as a brand-new file
    # The remote's version is fetched to disk, next to rclone's own cache: /tmp is often kept in memory,
    # which a large file would fill.
    with tempfile.TemporaryDirectory(prefix="keep-both-", dir=private_dir(CACHE_DIR)) as tmp:
        rc.call(mount, "operations/copyfile", {"srcFs": mount.source, "srcRemote": path,
                                               "dstFs": tmp, "dstRemote": "theirs"}, timeout=600)
        shutil.copyfile(os.path.join(tmp, "theirs"), mine)  # 2. the original name gets the remote's content back
    # 3. let the (now identical) original go; it was held when the conflict was found
    for q in rc.queue(mount, timeout=15):
        if q["name"] == path and not q.get("uploading"):
            rc.set_expiries(mount, [(q["id"], 0)])
    return new
