# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-mount health tracking: transfer rate, pause, stall and error detection."""
import time

from .i18n import tr
from .rc import HELD_ABOVE

PAUSE_RATE = "1B"            # rclone has no real pause; one byte a second is as close as it gets
PAUSED_BELOW = 1024          # an upload limit under 1 KiB/s is treated as paused
ERROR_WINDOW = 600           # seconds an error keeps the mount flagged
DOWN_GRACE = 25              # seconds a mount may be silent (a restart) before anyone is told

STATES = {
    "down": tr("Not responding"),
    "stalled": tr("Stalled"),
    "errors": tr("Errors"),
    "paused": tr("Paused"),
    "active": tr("Uploading"),
    "idle": tr("Idle"),
}
SEVERITY = ["idle", "active", "paused", "errors", "stalled", "down"]


def superseded(message):
    """True for the "error" rclone logs when a file is saved again while it uploads: rclone stops that
    upload and starts a new one with the newer content. Nothing failed."""
    return "context canceled" in str(message or "").lower()


class MountState:
    def __init__(self, mount, stall_seconds):
        self.mount = mount
        self.stall_seconds = stall_seconds
        self.snap = None
        self.rate = 0.0
        self.fails = 0
        self.stalled = False
        self.last_progress = time.monotonic()
        self.last_error_seen = float("-inf")
        self.superseded = 0         # in the last update: errors that were only an upload starting over
        self._start = None          # when the mount's rclone process started, on our clock
        self._sig = None
        self._prev = None        # (t, bytes)
        self._errors = None
        self._elapsed = None
        self._down_since = None
        self._down_told = False

    # -- derived facts ----------------------------------------------------
    @property
    def queue(self):
        return self.snap.queue if self.snap and self.snap.ok else []

    @property
    def queued_bytes(self):
        return sum(q.get("size", 0) for q in self.queue)

    @property
    def upload_limit(self):
        """Upload limit in bytes per second, or -1 for unlimited."""
        return (self.snap.bw or {}).get("bytesPerSecondTx", -1) if self.snap else -1

    @property
    def paused(self):
        return 0 <= self.upload_limit < PAUSED_BELOW

    @property
    def errors(self):
        """Errors rclone has counted since the mount started."""
        if not (self.snap and self.snap.ok):
            return 0
        count = self.snap.stats.get("errors", 0)
        return count if isinstance(count, int) and count > 0 else 0

    def clear_errors(self):
        """The errors are dealt with (dismissed, or the file uploaded after all): stop flagging the mount."""
        self.last_error_seen = float("-inf")

    @property
    def cache_used(self):
        """(bytes in the local cache, its size limit or 0), or None while unknown."""
        vfs = self.snap.vfs if self.snap else None
        disk = (vfs or {}).get("diskCache")
        if not disk or self.snap.vfs_hung:
            return None
        return disk.get("bytesUsed", 0) or 0, max((vfs.get("opt") or {}).get("CacheMaxSize") or 0, 0)

    @property
    def stalled_for(self):
        return time.monotonic() - self.last_progress

    @property
    def state(self):
        if self.snap is None:
            return "idle"
        if not self.snap.ok:
            # a mount that is only restarting is not shown as lost: same delay as for the alert
            return "down" if self._down_told or self._elapsed is None else "idle"
        if self.stalled:
            return "stalled"
        if time.monotonic() - self.last_error_seen < ERROR_WINDOW:
            return "errors"
        if self.paused:
            return "paused"
        return "active" if self.queue else "idle"

    # -- update -----------------------------------------------------------
    def update(self, snap):
        """Feed a new snapshot. Returns a list of events: 'down', 'up', 'stalled', 'recovered', 'error',
        plus 'first' for the first good answer and 'restarted' when the mount's own clock went back."""
        events = []
        was_ok = self.snap is None or self.snap.ok
        self.snap = snap
        now = snap.t
        if not snap.ok:
            self.fails += 1
            self.rate = 0.0
            self._prev = None
            if self._down_since is None:
                self._down_since = now
            if not self._down_told and now - self._down_since >= DOWN_GRACE:
                self._down_told = True
                events.append("down")
            return events
        if self._down_told:
            events.append("up")
        self._down_since, self._down_told = None, False
        self.fails = 0
        if not was_ok:
            self.last_progress = now

        elapsed = snap.stats.get("elapsedTime", 0) or 0
        start = now - elapsed
        restarted = False
        if self._elapsed is None:
            events.append("first")
        elif elapsed + 5 < self._elapsed or start > self._start + (10 if was_ok else 4):
            # the second test catches a process that lived only a few seconds before being replaced
            restarted = True
            events.append("restarted")
        self._elapsed, self._start = elapsed, start

        total = snap.stats.get("bytes", 0)
        if self._prev and now > self._prev[0] and total >= self._prev[1]:
            inst = (total - self._prev[1]) / (now - self._prev[0])
            self.rate = inst if self.rate == 0 else 0.6 * self.rate + 0.4 * inst
            if self.rate < 1:
                self.rate = 0.0
        self._prev = (now, total)

        pending = any(q.get("uploading") or q.get("expiry", 0) <= 0 for q in snap.queue
                      if q.get("expiry", 0) < HELD_ABOVE)
        sig = (total, len(snap.queue), tuple(q["id"] for q in snap.queue if q.get("uploading")))
        if sig != self._sig or not pending or self.paused:
            self._sig = sig
            self.last_progress = now
            if self.stalled:
                self.stalled = False
                events.append("recovered")
        elif not self.stalled and now - self.last_progress >= self.stall_seconds:
            self.stalled = True
            events.append("stalled")

        errors = self.errors
        self.superseded = 0
        if restarted or (self._errors is not None and errors < self._errors):
            self._errors = 0                # the new process counts from zero
        if self._errors is not None and errors > self._errors:
            if superseded(snap.stats.get("lastError")):
                self.superseded = errors - self._errors
                events.append("superseded")
            else:
                self.last_error_seen = now
                events.append("error")
        self._errors = errors
        return events
