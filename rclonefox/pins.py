# SPDX-License-Identifier: GPL-3.0-or-later
"""'Always keep on this device': keep chosen files and folders in the local cache.

rclone has no pinning, so this is best effort: pinned files are read through the
mount (which caches them) and re-opened on every pass, which keeps them at the
recently-used end of rclone's own cache clean-up.
"""
import json
import os
from .i18n import tr

CHUNK = 4 * 1024 * 1024


def _fully_cached(meta_dir, rel):
    try:
        with open(os.path.join(meta_dir, rel)) as f:
            info = json.load(f)
    except (OSError, ValueError):
        return False
    return sum(r.get("Size", 0) for r in info.get("Rs") or []) >= int(info.get("Size") or 0)


def pinned_files(mount, pins):
    """Paths (relative to the mount root) of every file covered by this mount's pins."""
    if not mount.mountpoint:
        return
    seen = set()
    for pin in pins:
        if pin.get("mount") != mount.name:
            continue
        rel = pin.get("path", "")
        full = os.path.join(mount.mountpoint, rel)
        if os.path.isfile(full):
            found = [rel]
        else:
            found = (os.path.relpath(os.path.join(root, n), mount.mountpoint)
                     for root, _d, names in os.walk(full) for n in names)
        for path in found:
            if path not in seen:
                seen.add(path)
                yield path


def sync(mount, pins, meta_dir, progress=None, should_stop=lambda: False):
    """Download pinned files that are not cached and touch the ones that are.

    Returns (files_checked, files_downloaded, bytes_downloaded, errors).
    """
    checked = fetched = nbytes = errors = 0
    for rel in pinned_files(mount, pins):
        if should_stop():
            break
        checked += 1
        full = os.path.join(mount.mountpoint, rel)
        cached = bool(meta_dir) and _fully_cached(meta_dir, rel)
        try:
            with open(full, "rb") as f:
                if cached:
                    f.read(1)       # opening it is enough to mark it recently used
                    continue
                if progress:
                    progress(tr("Keeping on this device: {0}").format(rel))
                while chunk := f.read(CHUNK):
                    nbytes += len(chunk)
                    if should_stop():
                        break
                else:
                    fetched += 1
        except OSError:
            errors += 1
    return checked, fetched, nbytes, errors
