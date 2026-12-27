# SPDX-License-Identifier: GPL-3.0-or-later
"""Upload limits that follow the clock: a pause for a set time, and a limit during set hours.

Both work through the same rclone setting as a limit chosen by hand (core/bwlimit, on uploads only).
The window applies them and puts each mount back to its own limit when they end.
"""
import datetime
import re

# no space inside: rclone reads "1 M" as a timetable, and refuses it
_RATE = re.compile(r"^\s*(\d+(?:\.\d+)?)([bkmgtp]?)\s*$", re.IGNORECASE)
_UNITS = {"b": 1, "": 1024, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3, "t": 1024 ** 4, "p": 1024 ** 5}
_TIME = re.compile(r"^\s*([01]?\d|2[0-3]):([0-5]\d)\s*$")
MIN_RATE = 1024             # a smaller limit reads as a pause (state.PAUSED_BELOW)
PAUSE_HOURS = (1, 8, 24)    # the timed pauses the tray menu offers

DEFAULT_SCHEDULE = {"on": False, "from": "08:00", "to": "18:00", "rate": "1M", "weekdays": False}


def rate_bytes(text):
    """Bytes a second for a limit written the way rclone takes it ("512k", "2.5M"; a bare number is
    KiB), -1 for "off", None for anything rclone would not take."""
    text = str(text if text is not None else "").strip()
    if text.lower() == "off":
        return -1
    found = _RATE.match(text)
    if not found:
        return None
    return int(float(found.group(1)) * _UNITS[found.group(2).lower()])


def valid_rate(text):
    """A limit fit for the schedule: one rclone takes, and not so small that it reads as a pause."""
    value = rate_bytes(text)
    return value is not None and value >= MIN_RATE


def minutes(text):
    """"07:30" -> 450; None if it is not a time of day."""
    found = _TIME.match(str(text or ""))
    return int(found.group(1)) * 60 + int(found.group(2)) if found else None


def clean(sched):
    """The schedule from the settings file, with the default wherever a hand edit left something unusable."""
    sched = sched if isinstance(sched, dict) else {}
    out = dict(DEFAULT_SCHEDULE)
    for key in ("on", "weekdays"):
        if isinstance(sched.get(key), bool):
            out[key] = sched[key]
    for key in ("from", "to"):
        if minutes(sched.get(key)) is not None:
            out[key] = "%02d:%02d" % divmod(minutes(sched[key]), 60)
    if isinstance(sched.get("rate"), str) and valid_rate(sched["rate"]):
        out["rate"] = sched["rate"].strip()
    return out


def window_end(sched, now=None):
    """When the period of the schedule under way ends (a datetime), or None outside it.

    A period may run past midnight (22:00 to 06:00). With weekdays, only periods that start Monday to
    Friday count: Friday 22:00 to Saturday 06:00 does, Saturday's does not.
    """
    sched = clean(sched)
    start, end = minutes(sched["from"]), minutes(sched["to"])
    if not sched["on"] or start == end:
        return None
    now = now or datetime.datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    at = now.hour * 60 + now.minute
    if start < end:
        began = today if start <= at < end else None
    elif at >= start:
        began = today
    elif at < end:
        began = today - datetime.timedelta(days=1)
    else:
        began = None
    if began is None or (sched["weekdays"] and began.weekday() >= 5):
        return None
    finish = began + datetime.timedelta(minutes=end)
    return finish if end > start else finish + datetime.timedelta(days=1)


def timed_pause(value):
    """(when the pause the user set for a while ends, the mounts it paused), or None when there is none."""
    if not isinstance(value, dict):
        return None
    until, names = value.get("until"), value.get("mounts")
    if not isinstance(until, (int, float)) or isinstance(until, bool) or not isinstance(names, list):
        return None
    return until, [n for n in names if isinstance(n, str)]
