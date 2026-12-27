# SPDX-License-Identifier: GPL-3.0-or-later
"""The window's own logic, with no display: automatic limits, pauses for a while, "Upload everything
now", folders opened in Dolphin, and the per-mount options dialog. rclone is a stand-in that notes
what it is asked; background jobs run on the spot."""
import datetime
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from . import SCRATCH
from .test_units import unit
from rclonefox import autorefresh, config, mounts, rc, schedule, store
from rclonefox import window as win
from rclonefox.dialogs import MountDialog
from rclonefox.discovery import Mount
from rclonefox.poller import Snapshot
from rclonefox.state import PAUSE_RATE

APP = QApplication.instance() or QApplication([])


class FakePoller(QObject):
    snapshot = pyqtSignal(str, object)
    finished = pyqtSignal()

    def __init__(self, mount, interval, parent=None):
        super().__init__(parent)
        self.mount = mount

    def start(self):
        pass

    def stop(self):
        pass

    def poke(self):
        pass

    def wait(self, _ms=0):
        return True

    def isRunning(self):
        return False


class OnTheSpot:
    """Stands in for a thread pool: a job runs as soon as it is started."""

    def start(self, task):
        task.run()

    def clear(self):
        pass

    def waitForDone(self, _ms=0):
        return True


def sync_run(self, fn, done):
    try:
        result, error = fn(), None
    except Exception as e:
        result, error = None, e
    done(result, error)


def snap(queue=(), limit=-1, transferring=()):
    s = Snapshot()
    s.ok, s.queue, s.bw = True, list(queue), {"bytesPerSecondTx": limit}
    s.stats = {"transferring": list(transferring)} if transferring else {}
    return s


def item(i, expiry, uploading=False, name=None):
    return {"id": i, "name": name or f"f{i}.txt", "expiry": expiry, "uploading": uploading, "size": 10}


class WindowTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(dir=SCRATCH)
        self.addCleanup(shutil.rmtree, self.root, True)
        for name in ("A", "B"):
            os.makedirs(os.path.join(self.root, name, "Docs"))
        self.mount_list = [Mount(name=n, url=f"unix:///nowhere/{n}.sock", mountpoint=os.path.join(self.root, n))
                           for n in ("A", "B")]
        for path in (store.WANTED_PATH, config.CONFIG_PATH):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        self.calls = []
        self.failing = set()            # (mount name, method) that rclone does not answer
        self.reason = None
        cfg = config.load()
        cfg.update(scan_on_launch=False, check_conflicts=False, scan_every_minutes=0, sweep_hours=0,
                   pause_on_metered=True, pause_on_battery=True)     # power.pause_reason stands in for both
        config.save(cfg)
        patches = [
            mock.patch.object(win, "discover", lambda _cfg: list(self.mount_list)),
            mock.patch.object(win, "Poller", FakePoller),
            mock.patch.object(win.MainWindow, "run", sync_run),
            mock.patch.object(win.MainWindow, "_detect_kinds", lambda self: None),
            mock.patch.object(win.MainWindow, "_export_overlay_state", lambda self: None),
            mock.patch.object(win.filemanagers, "refresh_installed", lambda launcher: []),
            mock.patch.object(win.power, "pause_reason", lambda cfg: self.reason),
            mock.patch.object(win.power, "logout_guard_works", lambda: False),
            mock.patch.object(rc, "call", self.rc_call),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.w = win.MainWindow(cfg, "rclonefox")
        self.addCleanup(self._close)
        self.w._auto_pool = OnTheSpot()
        self.told = []
        self.w.notify = lambda title, text, bad=True: self.told.append((title, text))
        for n in ("A", "B"):
            self.w.states[n].snap = snap()

    def _close(self):
        self.w.shutdown()
        self.w.deleteLater()

    def rc_call(self, mount, method, params=None, timeout=4):
        self.calls.append((mount.name, method, dict(params or {})))
        if (mount.name, method) in self.failing:
            raise rc.RcError("connection refused")
        if method == "vfs/refresh":
            folder = (params or {}).get("dir", "")
            return {"result": {folder: "OK"}}
        return {}

    def limits(self, name=None):
        return [(n, p["rate"]) for n, m, p in self.calls if m == "core/bwlimit" and name in (None, n)]

    def set_schedule(self, on=True, rate="1M"):
        now = datetime.datetime.now()
        start, end = now - datetime.timedelta(hours=1), now + datetime.timedelta(hours=1)
        if end.date() != now.date() or start.date() != now.date():
            self.skipTest("too close to midnight for a one-hour period on each side")
        self.w.cfg["upload_schedule"] = {"on": on, "from": start.strftime("%H:%M"), "to": end.strftime("%H:%M"),
                                         "rate": rate, "weekdays": False}


class Limits(WindowTest):
    def test_the_schedule_limits_mounts_without_their_own_then_puts_them_back(self):
        self.w.wanted.of("B")["limit"] = "5M"
        self.w.states["B"].snap = snap(limit=5 * 1024 ** 2)
        self.set_schedule()
        self.w._check_power()
        self.assertEqual(self.limits(), [("A", "1M:off")])
        self.assertTrue(self.w.wanted.of("A")["auto_paused"])
        self.assertIsNotNone(self.w._schedule_until)
        # rclone now reports the limit: nothing more to do
        del self.calls[:]
        self.w.states["A"].snap = snap(limit=1024 ** 2)
        self.w._check_power()
        self.assertEqual(self.limits(), [])
        # the period is over
        self.w.cfg["upload_schedule"]["on"] = False
        self.w._check_power()
        self.assertEqual(self.limits(), [("A", "off")])
        self.assertTrue(self.w.wanted.of("A")["auto_paused"])     # until rclone shows it
        self.w.states["A"].snap = snap(limit=-1)
        self.w._check_power()
        self.assertFalse(self.w.wanted.of("A")["auto_paused"])

    def test_a_lower_limit_of_the_mount_s_own_is_left_alone(self):
        self.w.states["A"].snap = snap(limit=300 * 1024)      # its own --bwlimit in the service file
        self.set_schedule()
        self.w._check_power()
        self.assertEqual(self.limits("A"), [])
        self.assertNotIn("Upload schedule", " ".join(self.w._limit_notes("A")))

    def test_a_higher_limit_of_the_mount_s_own_comes_back_after_the_schedule(self):
        self.w.states["A"].snap = snap(limit=5 * 1024 ** 2)
        self.set_schedule()
        self.w._check_power()
        self.assertEqual(self.limits("A"), [("A", "1M:off")])
        self.w.states["A"].snap = snap(limit=1024 ** 2)
        self.w._check_power()                                  # still lower than its own: stays
        self.assertEqual(self.limits("A"), [("A", "1M:off")])
        self.w.cfg["upload_schedule"]["on"] = False
        self.w._check_power()
        self.assertEqual(self.limits("A")[-1], ("A", f"{5 * 1024 ** 2}B:off"))

    def test_a_lift_that_fails_is_tried_again(self):
        self.set_schedule()
        self.w._check_power()
        self.w.states["A"].snap = snap(limit=1024 ** 2)
        self.w.cfg["upload_schedule"]["on"] = False
        self.failing.add(("A", "core/bwlimit"))
        self.w._check_power()
        self.assertTrue(self.w.wanted.of("A")["auto_paused"])
        self.failing.clear()
        del self.calls[:]
        self.w._check_power()
        self.assertEqual(self.limits("A"), [("A", "off")])

    def test_unlimited_chosen_by_hand_wins_until_the_period_ends(self):
        self.set_schedule()
        self.w._check_power()
        self.w._set_limit("off", names=["A"], over_schedule=True)
        self.assertGreater(self.w.wanted.of("A")["schedule_off_until"], time.time())
        del self.calls[:]
        self.w._check_power()
        self.w._check_power()
        self.assertNotIn(("A", "1M:off"), self.limits())
        # a limit chosen otherwise (back from a pause) leaves the schedule in charge
        self.w._set_limit("off", names=["B"])
        self.assertEqual(self.w.wanted.of("B")["schedule_off_until"], 0)

    def test_a_pause_on_a_metered_connection_covers_every_mount_then_each_goes_back(self):
        self.w.wanted.of("B")["limit"] = "5M"
        self.reason = "metered connection"
        self.w._check_power()
        self.assertEqual(sorted(self.limits()), [("A", "1B:off"), ("B", "1B:off")])
        self.assertEqual(self.told[0][0], "Uploads paused")
        for n in ("A", "B"):
            self.w.states[n].snap = snap(limit=1)
        del self.calls[:]
        self.reason = None
        self.w._check_power()
        self.assertEqual(sorted(self.limits()), [("A", "off"), ("B", "5M:off")])
        self.assertEqual(self.told[-1][0], "Uploads resumed")

    def test_a_pause_and_the_schedule_at_once_then_the_pause_ends(self):
        self.set_schedule()
        self.reason = "running on battery"
        self.w._check_power()
        self.assertIn(("A", "1B:off"), self.limits())
        self.w.states["A"].snap = snap(limit=1)
        del self.calls[:]
        self.reason = None
        self.w._check_power()
        self.assertEqual(self.limits("A"), [("A", "1M:off")])     # straight to the schedule's limit

    def test_a_mount_that_restarted_gets_the_limit_again(self):
        self.set_schedule()
        self.w._check_power()
        del self.calls[:]
        self.w.states["A"].snap = snap(limit=-1)               # rclone forgot it when it restarted
        self.w._lift_stale_pause("A")
        self.assertEqual(self.limits("A"), [("A", "1M:off")])

    def test_a_limit_left_by_an_earlier_run_is_lifted(self):
        w = self.w.wanted.of("A")
        w["auto_paused"], w["auto_prev"] = True, 0
        self.w.states["A"].snap = snap(limit=1)
        self.w._lift_stale_pause("A")
        self.assertEqual(self.limits("A"), [("A", "off")])


class TimedPause(WindowTest):
    def test_a_pause_for_a_while_ends_by_itself(self):
        self.w.wanted.of("B")["limit"] = "5M"
        self.w._pause_for(1)
        self.assertEqual(sorted(self.limits()), [("A", "1B:off"), ("B", "1B:off")])
        held = schedule.timed_pause(self.w.cfg["pause_until"])
        self.assertAlmostEqual(held[0], time.time() + 3600, delta=5)
        self.assertEqual(sorted(held[1]), ["A", "B"])
        self.assertEqual(config.load()["pause_until"], self.w.cfg["pause_until"])     # survives a restart
        self.assertIn("Paused until", self.w.tray.toolTip())
        for n in ("A", "B"):
            self.w.states[n].snap = snap(limit=1)
        del self.calls[:]
        self.w._check_power()
        self.assertEqual(self.limits(), [])                    # not yet
        self.w.cfg["pause_until"]["until"] = time.time() - 1
        self.w._check_power()
        self.assertEqual(sorted(self.limits()), [("A", "off"), ("B", "5M:off")])
        self.assertEqual((self.w.wanted.of("A")["limit"], self.w.wanted.of("B")["limit"]), (None, "5M"))
        self.assertIn(("Uploads resumed", "The pause you set has ended."), self.told)
        self.w.states["A"].snap, self.w.states["B"].snap = snap(limit=-1), snap(limit=5 * 1024 ** 2)
        self.w._check_power()
        self.assertEqual(self.w.cfg["pause_until"], {})        # done once rclone shows it
        self.assertEqual(len([t for t in self.told if t[0] == "Uploads resumed"]), 1)

    def test_a_mount_not_answering_when_the_pause_ends_is_resumed_once_it_answers(self):
        self.w._pause_for(1)
        self.w.states["A"].snap = Snapshot()                   # rclonefox started before the mount
        self.w.states["B"].snap = snap(limit=1)
        self.w.cfg["pause_until"]["until"] = time.time() - 1
        del self.calls[:]
        self.w._check_power()
        self.assertEqual(self.limits(), [("B", "off")])
        self.assertIsNone(self.w.wanted.of("A")["limit"])      # a restart of the mount no longer pauses it
        self.assertIn("A", self.w.cfg["pause_until"]["mounts"])
        self.w.states["A"].snap = snap(limit=1)                 # it answers, still paused
        self.w._check_power()
        self.assertIn(("A", "off"), self.limits())

    def test_the_end_of_a_pause_during_a_metered_connection_sends_nothing(self):
        self.w._pause_for(1)
        for n in ("A", "B"):
            self.w.states[n].snap = snap(limit=1)
        self.reason = "metered connection"
        self.w.cfg["pause_until"]["until"] = time.time() - 1
        del self.calls[:]
        self.w._check_power()
        self.assertEqual(self.limits(), [])                    # still paused, now for the connection
        self.assertEqual(self.w.cfg["pause_until"], {})
        self.reason = None
        self.w._check_power()
        self.assertEqual(sorted(self.limits()), [("A", "off"), ("B", "off")])

    def test_a_mount_paused_before_stays_paused(self):
        self.w._set_limit(PAUSE_RATE, names=["B"])
        self.w._pause_for(8)
        self.assertEqual(schedule.timed_pause(self.w.cfg["pause_until"])[1], ["A"])

    def test_a_longer_pause_over_a_running_one_keeps_its_mounts(self):
        self.w._pause_for(1)
        self.w._pause_for(8)
        held = schedule.timed_pause(self.w.cfg["pause_until"])
        self.assertEqual(sorted(held[1]), ["A", "B"])
        self.assertAlmostEqual(held[0], time.time() + 8 * 3600, delta=5)

    def test_a_choice_by_hand_takes_a_mount_out_of_it(self):
        self.w._pause_for(1)
        self.w._set_limit("2M", names=["A"])
        self.assertEqual(schedule.timed_pause(self.w.cfg["pause_until"])[1], ["B"])
        self.w._set_limit(PAUSE_RATE, win.ALL)                 # a pause with no end, for all
        self.assertEqual(self.w.cfg["pause_until"], {})

    def test_the_preferences_dialog_does_not_undo_it(self):
        self.w._pause_for(1)
        kept = dict(self.w.cfg["pause_until"])

        class Accepted:
            def __init__(self, parent, cfg, launcher):
                self.cfg = dict(cfg, pause_until={})        # what the dialog had when it opened
            def exec(self):
                return win.QDialog.DialogCode.Accepted
            def result_config(self):
                return self.cfg
        with mock.patch.object(win, "SettingsDialog", Accepted):
            self.w._preferences()
        self.assertEqual(config.load()["pause_until"], kept)


class UploadNow(WindowTest):
    def test_what_waits_leaves_at_once_and_held_files_stay(self):
        self.w.states["A"].snap = snap([item(1, 5), item(2, rc.HOLD), item(3, 0, uploading=True), item(4, 3)])
        self.w._upload_now()
        moved = {p["id"]: p["expiry"] for n, m, p in self.calls if m == "vfs/queue-set-expiry"}
        self.assertEqual(set(moved), {1, 4})
        self.assertLess(moved[4], moved[1])                     # the order they had is kept
        self.assertTrue(all(e <= 0 for e in moved.values()))
        self.assertEqual(self.w._send_wait, {"A"})
        # still going
        self.w.states["A"].snap = snap([item(2, rc.HOLD), item(4, -2, uploading=True)])
        self.w.refresh()
        self.assertEqual(self.told, [])
        # only the held file is left
        self.w.states["A"].snap = snap([item(2, rc.HOLD)])
        self.w.refresh()
        self.assertEqual(self.told[0][0], "Everything is on the server")
        self.assertIn("1 file", self.told[0][1])
        self.assertEqual(self.w._send_wait, set())

    def test_a_download_is_not_an_upload(self):
        self.w.states["A"].snap = snap(transferring=[{"name": "film.mkv"}])     # read from the mount
        self.w._upload_now()
        self.assertEqual(self.told[0], ("Everything is on the server", "Nothing is waiting to upload."))
        self.assertFalse(self.w._still_sending("A"))

    def test_nothing_waiting_says_so_at_once(self):
        self.w._upload_now()
        self.assertEqual(self.told[0], ("Everything is on the server", "Nothing is waiting to upload."))

    def test_the_desktop_is_asked_to_warn_before_logging_out_while_files_upload(self):
        held = []
        with mock.patch.object(win.power, "logout_guard_works", lambda: True), \
                mock.patch.object(win.power, "hold_logout", lambda reason: held.append(reason) or "h1"), \
                mock.patch.object(win.power, "let_logout", lambda h: held.append(("let", h))):
            self.w.states["A"].snap = snap([item(1, 5)])
            self.w.refresh()
            self.w.refresh()
            self.assertEqual(len(held), 1)                      # asked once, not at every refresh
            self.w.states["A"].snap = snap([item(1, 5)], limit=1)   # paused: nothing would leave anyway
            self.w.refresh()
            self.assertEqual(held[-1], ("let", "h1"))
            self.assertIsNone(self.w._logout_hold)

    def test_a_desktop_without_the_warning_is_not_asked_again(self):
        asked = []
        with mock.patch.object(win.power, "logout_guard_works", lambda: True), \
                mock.patch.object(win.power, "hold_logout", lambda reason: asked.append(reason) or ""):
            for queue in ([item(1, 5)], [], [item(2, 5)]):       # busy, idle, busy again
                self.w.states["A"].snap = snap(queue)
                self.w.refresh()
        self.assertEqual(len(asked), 1)


class FoldersOpened(WindowTest):
    def refreshed(self):
        return [p.get("dir", "") for n, m, p in self.calls if m == "vfs/refresh"]

    def setUp(self):
        super().setUp()
        self.w._auto_refresh()          # the first pass over the folders in use, done at the start
        self.first = self.w._trackers["A"].last_in_use
        del self.calls[:]

    def test_a_folder_opened_in_dolphin_is_read_again_at_once(self):
        self.w._folder_opened("file://" + os.path.join(self.root, "A", "Docs"))
        self.assertEqual(self.refreshed(), ["Docs"])
        self.assertEqual(self.w._trackers["A"].last_in_use, self.first)    # the usual pass keeps its time
        self.w._folder_opened("file://" + os.path.join(self.root, "A", "Docs"))
        self.assertEqual(self.refreshed(), ["Docs"])           # not again so soon
        self.w._folder_opened("file://" + os.path.join(self.root, "A"))
        self.assertEqual(self.refreshed(), ["Docs", ""])

    def test_the_innermost_of_nested_mounts_and_links_are_followed(self):
        inner = Mount(name="C", url="unix:///nowhere/C.sock", mountpoint=os.path.join(self.root, "A", "Docs"))
        os.makedirs(os.path.join(inner.mountpoint, "Sub"))
        self.mount_list.append(inner)
        self.w.reload_mounts()
        self.w.states["C"].snap = snap()
        self.w._folder_opened("file://" + os.path.join(self.root, "A", "Docs", "Sub"))
        read = [(n, p.get("dir", "")) for n, m, p in self.calls if m == "vfs/refresh"]
        self.assertEqual(read[0], ("C", "Sub"))                 # the opened folder first, on the inner mount
        self.assertNotIn(("A", "Docs/Sub"), read)
        link = os.path.join(self.root, "link-to-B")
        os.symlink(os.path.join(self.root, "B"), link)
        self.w._folder_opened("file://" + os.path.join(link, "Docs"))
        self.assertIn(("B", "Docs"), [(n, p.get("dir")) for n, m, p in self.calls if m == "vfs/refresh"])

    def test_folders_elsewhere_and_turned_off_mounts_are_left_alone(self):
        self.w._folder_opened("file://" + self.root)
        self.w._folder_opened("file://" + os.path.join(self.root, "AB"))
        self.w._folder_opened("sftp://host/" + os.path.join(self.root, "A"))
        self.w.cfg["mount_refresh"] = {"B": {"refresh_minutes": 0}}
        self.w._folder_opened("file://" + os.path.join(self.root, "B", "Docs"))
        self.reason = "metered connection"
        self.w._check_power()
        self.w._folder_opened("file://" + os.path.join(self.root, "A", "Docs"))
        self.assertEqual(self.refreshed(), [])

    def test_a_folder_opened_during_a_pass_is_read_right_after(self):
        self.w._auto_busy.add("A")
        self.w._folder_opened("file://" + os.path.join(self.root, "A", "Docs"))
        self.assertEqual(self.refreshed(), [])
        self.assertEqual(self.w._opened, {"A": ["Docs"]})
        self.w._auto_busy.discard("A")
        self.w._auto_refresh(["A"])
        self.assertEqual(self.refreshed()[0], "Docs")

    def test_a_folder_opened_while_a_pass_runs_is_read_when_it_ends(self):
        tracker = self.w._trackers["A"]
        tracker.last_in_use = 0                                 # the next pass over the folders in use is due
        real = tracker.in_use_pass

        def pass_with_a_folder_opened_meanwhile(folders, stop=lambda: False, timed=True):
            if timed:
                self.w._folder_opened("file://" + os.path.join(self.root, "A", "Docs"))
            return real(folders, stop, timed)
        tracker.in_use_pass = pass_with_a_folder_opened_meanwhile
        self.w._auto_refresh(["A"])
        self.assertNotIn("Docs", self.refreshed())              # the pass was under way
        APP.processEvents()
        self.assertIn("Docs", self.refreshed())                 # read as soon as it ended

    def test_the_header_says_when_folders_were_last_read(self):
        self.assertIn("folders in use 0 s ago", self.w._reread_note("A"))

    def test_a_mount_is_idle_only_after_a_quiet_while(self):
        self.w._last_busy["A"] = time.monotonic()
        self.assertFalse(self.w._idle("A"))
        self.w._last_busy["A"] = time.monotonic() - autorefresh.IDLE_SECONDS - 1
        self.assertTrue(self.w._idle("A"))
        self.reason = "running on battery"
        self.w._check_power()
        self.assertFalse(self.w._idle("A"))


class MountOptions(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(dir=SCRATCH))
        self.addCleanup(shutil.rmtree, self.folder, True)
        (self.folder / "rclone-work.service").write_text(unit())
        for p in (mock.patch.object(mounts, "UNIT_DIR", self.folder),
                  mock.patch.object(mounts, "is_enabled", lambda _unit: True)):
            p.start()
            self.addCleanup(p.stop)
        self.mount = Mount(name="Work", url="unix:///nowhere/rc.sock", unit="rclone-work.service")

    def dialog(self, cfg):
        dlg = MountDialog(None, mount=self.mount, cfg=cfg)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_its_own_intervals(self):
        cfg = config._repaired(dict(config.DEFAULTS, mount_refresh={"Work": {"refresh_minutes": 2}}))
        dlg = self.dialog(cfg)
        self.assertTrue(dlg.own_refresh.isChecked())
        self.assertEqual(dlg.refresh_settings(), {"refresh_minutes": 2, "sweep_hours": cfg["sweep_hours"]})
        dlg.own_refresh.setChecked(False)
        self.assertIsNone(dlg.refresh_settings())

    def test_saving_only_the_intervals_leaves_the_service_alone(self):
        dlg = self.dialog(config._repaired(dict(config.DEFAULTS)))
        dlg.accept()
        self.assertFalse(dlg.unit_changed())
        dlg.flags.setPlainText(dlg.flags.toPlainText() + "\n--buffer-size 16M")
        dlg.accept()
        self.assertTrue(dlg.unit_changed())


if __name__ == "__main__":
    unittest.main()
