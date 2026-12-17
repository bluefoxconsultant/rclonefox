# SPDX-License-Identifier: GPL-3.0-or-later
import html
import os
import stat
import tempfile
from pathlib import Path

from .i18n import decimal, number, plural_word, unit as _unit

def human_size(n):
    n = float(n or 0)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.0f} {_unit(unit)}" if unit == "B" else f"{decimal(f'{n:.1f}')} {_unit(unit)}"
        n /= 1024


def human_rate(n):
    return human_size(n) + "/s"


def human_duration(seconds):
    s = int(max(0, seconds))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d} min"
    return f"{s // 86400} {_unit('d')} {s % 86400 // 3600} h"


def plural(n, word):
    return f"{number(n)} {plural_word(word, n)}"


def private_dir(path):
    """Create a folder only this user can enter (and tighten one that already exists)."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def write_private(path, text):
    """Replace a file in one step; it is readable by this user only from the moment it exists."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")    # created 0600
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def runtime_dir():
    """A folder for sockets that no other user can reach: $XDG_RUNTIME_DIR, else a private folder in the cache."""
    from . import host
    path = host.shared_runtime_dir() or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    try:
        st = os.stat(path)
        if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not stat.S_IMODE(st.st_mode) & 0o077:
            return path
    except OSError:
        pass
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "rclonefox" / "run"
    return str(private_dir(cache))


def instance_socket():
    """Where the running window listens for a second launch."""
    return os.path.join(runtime_dir(), "rclonefox.sock")


def plain(text):
    """Text from outside (file names, error messages) made safe for places that render markup."""
    return html.escape(str(text), quote=False)


def plain_tip(text):
    """A tooltip that shows the text literally, whatever it contains."""
    return "<span>" + plain(text).replace("\n", "<br>") + "</span>" if text else ""
