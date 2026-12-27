# SPDX-License-Identifier: GPL-3.0-or-later
"""Small files rclonefox keeps for itself: activity history, wanted queue state, state for Dolphin."""
import json
import math
import os
import subprocess
from datetime import datetime
from pathlib import Path

from . import host
from .i18n import LANGUAGE, tr
from .util import private_dir, write_private

DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "rclonefox"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "rclonefox"
ACTIVITY_PATH = DATA_DIR / "activity.jsonl"
WANTED_PATH = DATA_DIR / "wanted.json"
OVERLAY_PATH = CACHE_DIR / "overlay.json"
KEEP_LINES = 5000


def _write(path, text):
    # these files list the user's file names: keep them to this user
    private_dir(path.parent)
    write_private(path, text)


def _sane_time(t):
    """A timestamp that time.localtime can take."""
    return isinstance(t, (int, float)) and math.isfinite(t) and 0 < t < 4e9


def _activity_entry(e):
    """A line of the history file as a well-formed entry, or None if it is damaged."""
    if not isinstance(e, dict):
        return None
    try:
        if not _sane_time(float(e["t"])):
            return None
        return {"t": float(e["t"]), "mount": str(e["mount"]), "path": str(e["path"]),
                "size": int(e.get("size") or 0), "dir": str(e.get("dir") or ""), "error": str(e.get("error") or "")}
    except (KeyError, TypeError, ValueError):
        return None


def parse_time(text):
    """Epoch seconds from rclone's timestamps (nanosecond precision), or 0."""
    try:
        text = str(text)
        if "." in text:
            head, rest = text.split(".", 1)
            digits = "".join(ch for ch in rest[:rest.find("+") if "+" in rest else len(rest)] if ch.isdigit())
            zone = rest[len(digits):] if rest[:len(digits)].isdigit() else ""
            if not zone:
                for sign in ("+", "-", "Z"):
                    if sign in rest:
                        zone = rest[rest.index(sign):]
                        break
            text = f"{head}.{digits[:6]}{zone}"
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


class Activity:
    """Finished transfers, newest last, kept across restarts."""

    def __init__(self):
        self.entries = []
        self._keys = set()
        try:
            with open(ACTIVITY_PATH) as f:
                for line in f:
                    try:
                        e = _activity_entry(json.loads(line))
                    except ValueError:
                        continue
                    if e:
                        self.entries.append(e)
                        self._keys.add((e["mount"], e["path"], e["t"]))
            os.chmod(ACTIVITY_PATH, 0o600)
        except (OSError, UnicodeDecodeError):
            pass
        if len(self.entries) > KEEP_LINES * 2:
            self.entries = self.entries[-KEEP_LINES:]
            self._keys = {(e["mount"], e["path"], e["t"]) for e in self.entries}
            _write(ACTIVITY_PATH, "".join(json.dumps(e) + "\n" for e in self.entries))

    def add(self, mount_name, transferred):
        """Record rclone's list of completed transfers. Returns the entries that were new."""
        fresh = []
        for x in transferred or []:
            if not isinstance(x, dict):
                continue
            if x.get("checked") or not x.get("completed_at"):
                continue
            t = round(parse_time(x["completed_at"]), 3)
            key = (mount_name, x.get("name", ""), t)
            if not t or key in self._keys:
                continue
            src = str(x.get("srcFs") or "")
            direction = "up" if src.startswith((":local", "/")) else "down" if src else ""
            e = _activity_entry({"t": t, "mount": mount_name, "path": x.get("name", ""), "size": x.get("size", 0),
                                 "dir": direction, "error": x.get("error")})
            if e is None:
                continue
            self._keys.add(key)
            fresh.append(e)
        if fresh:
            fresh.sort(key=lambda e: e["t"])
            self.entries += fresh
            self.entries.sort(key=lambda e: e["t"])
            try:
                private_dir(ACTIVITY_PATH.parent)
                with open(os.open(ACTIVITY_PATH, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as f:
                    f.writelines(json.dumps(e) + "\n" for e in fresh)
            except OSError:
                pass
        return fresh


class Wanted:
    """What the user asked of each mount: speed limit, held files, upload order.

    rclone forgets all three when a mount restarts, so rclonefox remembers them
    by file path and applies them again.
    """

    def __init__(self):
        try:
            self.data = json.loads(WANTED_PATH.read_text())
        except (OSError, ValueError):
            self.data = {}
        if not isinstance(self.data, dict):
            self.data = {}

    def of(self, mount_name):
        d = self.data.get(mount_name)
        if not isinstance(d, dict):         # also repairs a damaged file
            d = self.data[mount_name] = {}
        if not isinstance(d.get("limit"), str):
            d["limit"] = None
        for key in ("held", "order", "mine"):   # mine: conflicts settled with "upload my version"
            if not isinstance(d.get(key), list):
                d[key] = []
            elif not all(isinstance(p, str) for p in d[key]):
                d[key] = [p for p in d[key] if isinstance(p, str)]
        if not isinstance(d.get("started"), (int, float)):
            d["started"] = None
        if not isinstance(d.get("before_pause"), str):
            d["before_pause"] = None        # the limit a manual pause replaced
        for key in ("auto_prev", "errors_ack"):     # limit an automatic pause replaced; errors already dismissed
            if not isinstance(d.get(key), int) or isinstance(d.get(key), bool) or d[key] < 0:
                d[key] = 0
        d["auto_paused"] = d.get("auto_paused") is True     # rclonefox limited it itself and must lift that again
        # "no limit" chosen by hand while the upload schedule applies: the schedule leaves it alone until then
        if not isinstance(d.get("schedule_off_until"), (int, float)) or isinstance(d.get("schedule_off_until"), bool):
            d["schedule_off_until"] = 0
        return d

    def save(self):
        try:
            _write(WANTED_PATH, json.dumps(self.data))
        except OSError:
            pass


def process_start(pid):
    """When a process started (clock ticks since boot), to tell it from a later one with the same pid."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return 0


def menu_labels():
    """Right-click menu texts in the interface language, for the file manager plugins (None in English)."""
    if LANGUAGE == "en":
        return None
    return {"refresh": tr("Refresh folder"), "keep": tr("Always keep on this device"), "free": tr("Free up space"), "first": tr("Upload first"),
            "back": tr("Upload last"), "hold": tr("Hold upload"), "release": tr("Release upload"),
            "always-first": tr("Always upload this first"), "always-hold": tr("Always hold this"),
            "forget": tr("Forget rule for this"), "share": tr("Create public link") + "…"}


def write_overlay_state(mounts, pins):
    """State for the Dolphin status-icon plugin. mounts: [{"name", "root", "data", "queued": [paths]}]."""
    try:
        _write(OVERLAY_PATH, json.dumps({"pid": os.getpid(), "start": process_start(os.getpid()), "lang": LANGUAGE, "labels": menu_labels(),
                                         "mounts": mounts, "pins": pins}))
    except OSError:
        pass


def read_errors(unit, hours=48, limit=20000):
    """Per-file errors from a mount's journal: [{"t", "path", "kind": "up"|"down", "message"}]."""
    p = host.run(["journalctl", "--user", "-u", unit, "--since", f"-{hours}h", "-n", str(limit), "-o", "json",
                  "--output-fields=MESSAGE,__REALTIME_TIMESTAMP", "--no-pager"],
                 text=True, timeout=60, stdin=subprocess.DEVNULL)
    errors = []
    for line in p.stdout.splitlines():
        try:
            rec = json.loads(line)
            msg = rec["MESSAGE"]
            t = int(rec["__REALTIME_TIMESTAMP"]) / 1e6
        except (ValueError, KeyError, TypeError):
            continue
        if not isinstance(msg, str) or not msg.startswith("ERROR : "):
            continue
        path, sep, detail = msg[len("ERROR : "):].partition(": ")
        if not sep or path in ("/", "IO error", "rc") or path.endswith("/"):
            continue        # "rc": a remote-control request that failed, not a file
        low = detail.lower()
        if "dir.stat" in low or "couldn't list" in low or low.startswith("error listing") or "listjson" in low:
            continue        # a folder could not be listed: nothing was lost
        if "context canceled" in low:
            continue        # saved again while uploading: rclone started the upload over
        kind = "down" if ("failed to download" in low or "vfs reader" in low or "failed to open" in low) else "up"
        errors.append({"t": t, "path": path, "kind": kind, "message": detail})
    return errors
