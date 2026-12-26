# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings file: ~/.config/rclonefox/config.json."""
import contextlib
import copy
import fcntl
import json
import os
from pathlib import Path

from . import schedule
from .util import private_dir, write_private

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "rclonefox"
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULTS = {
    "language": "auto",       # "auto" follows the desktop session; or "en", "fr"
    "poll_seconds": 2,
    "stall_minutes": 5,
    "scan_on_launch": True,
    "scan_every_minutes": 30,
    "pause_on_metered": False,  # pause uploads while the network connection is metered
    "pause_on_battery": False,  # pause uploads while running on battery
    "check_conflicts": True,    # hold a queued file when the remote copy changed underneath it
    "refresh_minutes": 5,       # read the folders in use again from the remote this often; 0 never
    "sweep_hours": 6,           # read a whole mount again, while it is idle, this often; 0 never
    "mount_refresh": {},        # mount name -> {"refresh_minutes", "sweep_hours"}: its own settings
    "upload_schedule": dict(schedule.DEFAULT_SCHEDULE),     # an upload limit during set hours
    "pause_until": {},          # a pause set for a while: {"until": time.time(), "mounts": [names it paused]}
    "endpoints": [],          # extra rc endpoints: {"name", "url", "unit", "mountpoint", "source"}
    "rules": [],              # {"mount": name or "*", "pattern": glob on the path, "action": "first" | "hold"}
    "pins": [],               # {"mount": name, "path": file or folder kept in the local cache}
    "tray": {
        "icon": "",           # custom icon file (SVG or PNG); empty uses the built-in one
        "animate": True,      # shuffle the icon's colours while uploading
        "vivid": False,       # also bring in the artwork's spare colours while shuffling
        "click": "panel",     # a click on the icon opens the compact "panel" or the full "window"
        "badge": "count",     # while uploading: "count" of files, "size" left to upload, or "none"
        "synced_check": True, # green tick when everything is uploaded
        "gray_when_synced": True,
        "opacity": 100,       # percent, for the icon when synced or paused
        "colors": {},         # state -> "#AARRGGBB"
    },
}


def load():
    cfg = copy.deepcopy(DEFAULTS)
    try:
        data = json.loads(CONFIG_PATH.read_text())
    except FileNotFoundError:
        return cfg
    except (OSError, ValueError) as e:
        print(f"Ignoring {CONFIG_PATH}: {e}")
        return cfg
    if isinstance(data, dict):
        tray = data.pop("tray", None)
        cfg.update(data)
        if isinstance(tray, dict):
            if "badge" not in tray and tray.get("show_count") is False:
                tray["badge"] = "none"       # setting from before the size badge existed
            tray.pop("show_count", None)
            cfg["tray"].update(tray)
    return _repaired(cfg)


def _same_kind(value, default):
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, type(default))


def _repaired(cfg):
    """Put the default back wherever the file holds something of the wrong kind (a hand edit gone wrong)."""
    for key, default in DEFAULTS.items():
        if not _same_kind(cfg.get(key), default):
            print(f"Ignoring \"{key}\" in {CONFIG_PATH}: not the kind of value expected")
            cfg[key] = copy.deepcopy(default)
    for key, default in DEFAULTS["tray"].items():
        if not _same_kind(cfg["tray"].get(key), default):
            cfg["tray"][key] = copy.deepcopy(default)
    cfg["tray"]["colors"] = {k: v for k, v in cfg["tray"]["colors"].items() if isinstance(v, str)}
    for key in ("endpoints", "rules", "pins"):
        cfg[key] = [x for x in cfg[key] if isinstance(x, dict)]
    cfg["pins"] = [p for p in cfg["pins"] if isinstance(p.get("path", ""), str)]
    cfg["poll_seconds"] = min(max(cfg["poll_seconds"], 1), 3600)
    cfg["stall_minutes"] = min(max(int(cfg["stall_minutes"]), 1), 240)
    cfg["scan_every_minutes"] = min(max(int(cfg["scan_every_minutes"]), 0), 1440)
    cfg["refresh_minutes"] = _interval(cfg["refresh_minutes"], REFRESH_MINUTES_MAX)
    cfg["sweep_hours"] = _interval(cfg["sweep_hours"], SWEEP_HOURS_MAX)
    own = {}
    for name, values in cfg["mount_refresh"].items():
        if isinstance(name, str) and isinstance(values, dict):
            kept = {key: _interval(values[key], top) for key, top in
                    (("refresh_minutes", REFRESH_MINUTES_MAX), ("sweep_hours", SWEEP_HOURS_MAX))
                    if _same_kind(values.get(key), 0)}
            if kept:
                own[name] = kept
    cfg["mount_refresh"] = own
    cfg["upload_schedule"] = schedule.clean(cfg["upload_schedule"])
    if cfg["pause_until"] and schedule.timed_pause(cfg["pause_until"]) is None:
        cfg["pause_until"] = {}
    return cfg


REFRESH_MINUTES_MAX = 1440
SWEEP_HOURS_MAX = 168


def _interval(value, top):
    try:
        return min(max(int(value), 0), top)
    except (ValueError, OverflowError):        # NaN or Infinity, which JSON from a hand edit can hold
        return 0


@contextlib.contextmanager
def _locked():
    """One writer at a time: the window and the command line (Dolphin's menu) both change this file."""
    private_dir(CONFIG_DIR)
    fd = os.open(CONFIG_DIR / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _write(cfg):
    write_private(CONFIG_PATH, json.dumps(cfg, indent=2) + "\n")


def update(change):
    """Read the file, apply change(cfg) and write it back as one step. Returns the new settings."""
    with _locked():
        cfg = load()
        change(cfg)
        _write(cfg)
    return cfg


def save(cfg, only=None):
    """Write settings. With only=(keys), just those are taken from cfg and the rest stays as the file
    has it, so that a change made elsewhere in the meantime (a rule added from Dolphin) is not lost."""
    if only is None:
        with _locked():
            _write(cfg)
        return
    update(lambda disk: disk.update({k: copy.deepcopy(cfg[k]) for k in only}))


def literal_pattern(path):
    """A file or folder path as a rule pattern that matches exactly that name (* ? [ are ordinary characters in it)."""
    return "".join(f"[{ch}]" if ch in "*?[" else ch for ch in path)


def matching_rule(rules, mount_name, path):
    """First rule that applies to this file, or None."""
    from fnmatch import fnmatchcase
    low = path.lower()
    for rule in rules:
        if rule.get("mount", "*") in ("*", mount_name) and fnmatchcase(low, str(rule.get("pattern", "")).lower()):
            return rule
    return None


def is_pinned(pins, mount_name, path):
    for pin in pins:
        root = pin.get("path", "")
        if pin.get("mount") == mount_name and (not root or path == root or path.startswith(root + "/")):
            return True
    return False
