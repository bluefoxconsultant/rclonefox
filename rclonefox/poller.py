# SPDX-License-Identifier: GPL-3.0-or-later
"""One background thread per mount, polling its rc endpoint."""
import threading
import time

from PyQt6.QtCore import QThread, pyqtSignal

from . import rc


class Snapshot:
    __slots__ = ("t", "ok", "error", "queue", "stats", "bw", "vfs", "vfs_hung", "transferred")

    def __init__(self):
        self.t = time.monotonic()
        self.ok = False
        self.error = ""
        self.queue = []
        self.stats = {}
        self.bw = {}
        self.vfs = None
        self.vfs_hung = False
        self.transferred = None     # completed transfers, fetched every few polls


class Poller(QThread):
    snapshot = pyqtSignal(str, object)

    def __init__(self, mount, interval, parent=None):
        super().__init__(parent)
        self.mount = mount
        self.interval = interval
        self._wake = threading.Event()
        self._stopping = False

    def poke(self):
        self._wake.set()

    def stop(self):
        self._stopping = True
        self._wake.set()

    def run(self):
        vfs, vfs_hung, next_vfs, next_done = None, False, 0.0, 0.0
        while not self._stopping:
            s = Snapshot()
            try:
                s.queue = rc.queue(self.mount)
                s.stats = rc.call(self.mount, "core/stats")
                s.bw = rc.call(self.mount, "core/bwlimit")
                s.ok = True
            except rc.RcError as e:
                s.error = str(e)
            except Exception as e:      # an uncaught error in a thread would end the whole program
                s.ok, s.error = False, f"unexpected answer ({e})"
            # Cache stats can block for a long time on a struggling mount, so
            # ask rarely and back off further when they do not answer.
            if s.ok and time.monotonic() >= next_vfs:
                try:
                    vfs = rc.call(self.mount, "vfs/stats", timeout=3)
                    vfs_hung, next_vfs = False, time.monotonic() + 10
                except rc.RcError:
                    vfs_hung, next_vfs = True, time.monotonic() + 60
            if s.ok and time.monotonic() >= next_done:
                next_done = time.monotonic() + 10
                try:
                    done = rc.call(self.mount, "core/transferred").get("transferred") or []
                    s.transferred = [x for x in done if isinstance(x, dict)] if isinstance(done, list) else []
                except rc.RcError:
                    pass
            s.vfs, s.vfs_hung = vfs, vfs_hung
            s.t = time.monotonic()
            if self._stopping:
                break
            self.snapshot.emit(self.mount.name, s)
            self._wake.wait(self.interval)
            self._wake.clear()
