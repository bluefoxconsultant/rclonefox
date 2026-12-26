# SPDX-License-Identifier: GPL-3.0-or-later
import os
import shutil
import tempfile
import unittest
from unittest import mock

from . import SCRATCH
from rclonefox import autorefresh, cachescan, config
from rclonefox.discovery import Mount


def touch(*parts):
    os.makedirs(os.path.dirname(os.path.join(*parts)), exist_ok=True)
    open(os.path.join(*parts), "w").close()


class Tracking(unittest.TestCase):
    """A mount is a plain folder here; rclone's vfs/refresh is the server changing that folder."""

    def setUp(self):
        self.root = tempfile.mkdtemp(dir=SCRATCH)
        self.addCleanup(shutil.rmtree, self.root, True)
        touch(self.root, "Docs", "a.txt")
        touch(self.root, "Docs", "Deep", "b.txt")
        touch(self.root, "Photos", "p.jpg")
        self.mount = Mount(name="Work", url="unix:///nowhere/rc.sock", mountpoint=self.root)
        self.calls, self.server = [], {}
        patcher = mock.patch.object(autorefresh.rc, "call", self.rc_call)
        patcher.start()
        self.addCleanup(patcher.stop)

    def rc_call(self, _mount, method, params, timeout=4):
        self.assertEqual(method, "vfs/refresh")
        self.assertNotIn("recursive", params)       # one folder at a time, never the whole tree at once
        self.calls.append(params)
        folder = params.get("dir", "")
        effect = self.server.pop(folder, None)
        if callable(effect):
            effect()
        return {"result": {folder: effect if isinstance(effect, str) else "OK"}}

    def path(self, rel):
        return os.path.join(self.root, rel) if rel else self.root

    def test_a_whole_pass_reads_every_folder_once_and_reports_nothing_the_first_time(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        changed, done = t.sweep_step(pause=0)
        self.assertEqual((changed, done), ([], True))
        self.assertEqual([c.get("dir", "") for c in self.calls], ["", "Docs", "Photos", "Docs/Deep"])
        self.assertEqual(self.calls[0], {})         # the top: dir="" would be "file does not exist"
        self.assertEqual((t.sweep_read, t.sweep_changed), (4, 0))

    def test_the_next_pass_reports_the_folders_that_changed(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.sweep_step(pause=0)
        self.server["Docs/Deep"] = lambda: touch(self.root, "Docs", "Deep", "new.txt")
        self.server["Photos"] = lambda: os.remove(self.path("Photos/p.jpg"))
        changed, done = t.sweep_step(pause=0)
        self.assertTrue(done)
        self.assertEqual(sorted(changed), sorted([self.path("Docs/Deep"), self.path("Photos")]))
        self.assertEqual(t.sweep_changed, 2)

    def test_a_pass_put_aside_goes_on_where_it_was(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        asked = []
        changed, done = t.sweep_step(stop=lambda: len(asked) >= 2 or asked.append(1), pause=0)
        self.assertFalse(done)
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(t.sweep_due(6))             # under way: due whatever the interval
        changed, done = t.sweep_step(pause=0)
        self.assertTrue(done)
        self.assertEqual([c.get("dir", "") for c in self.calls], ["", "Docs", "Photos", "Docs/Deep"])
        self.assertFalse(t.sweep_due(6))
        self.assertTrue(t.sweep_due(6, now=t.sweep_done + 6 * 3600))

    def test_a_folder_gone_from_the_server_is_forgotten_with_all_below(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.sweep_step(pause=0)
        self.server[""] = lambda: shutil.rmtree(self.path("Docs"))
        changed, _ = t.sweep_step(pause=0)
        self.assertEqual(changed, [self.root])      # the top lost "Docs"
        self.assertEqual([c.get("dir", "") for c in self.calls[4:]], ["", "Photos"])
        self.assertEqual(sorted(t.known), ["", "Photos"])

    def test_rclone_saying_the_folder_is_gone_forgets_it(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.sweep_step(pause=0)
        self.server["Docs/Deep"] = autorefresh.GONE
        t.visit("Docs/Deep")
        self.assertNotIn("Docs/Deep", t.known)

    def test_an_unreadable_folder_does_not_end_the_pass(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        real = t._list
        def listing(rel, detail=False):
            if rel == "Docs":
                raise PermissionError(13, "Permission denied")
            return real(rel, detail)
        with mock.patch.object(t, "_list", listing):
            changed, done = t.sweep_step(pause=0)
        self.assertTrue(done)
        self.assertNotIn("Docs", t.known)
        self.assertIn("Photos", t.known)

    def test_folders_in_use_compare_with_what_the_mount_had_the_first_time(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        self.server["Docs"] = lambda: touch(self.root, "Docs", "from-the-website.txt")
        changed = t.in_use_pass(["", "Docs"])
        self.assertEqual(changed, [self.path("Docs")])
        self.assertIsNotNone(t.last_in_use)
        self.assertFalse(t.in_use_due(5))
        self.assertTrue(t.in_use_due(5, now=t.last_in_use + 300))
        self.assertFalse(t.in_use_due(0, now=t.last_in_use + 10 ** 6))     # 0 is never

    def test_a_kept_file_is_skipped_and_its_folder_read(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        self.server["Docs/a.txt"] = "invalid argument"       # rclone's answer for a file (1.76.1)
        self.assertEqual(t.in_use_pass(["Docs/a.txt", "Docs"]), [])
        self.assertEqual(sorted(t.known), ["Docs"])
        t.in_use_pass(["Docs/a.txt", "Docs"])
        self.assertEqual([c.get("dir") for c in self.calls], ["Docs/a.txt", "Docs", "Docs"])   # not asked twice

    def test_a_folder_rclone_does_not_read_does_not_stop_the_others(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        real = self.rc_call
        def slow(mount, method, params, timeout=4):
            if params.get("dir") == "Docs":
                raise autorefresh.rc.RcError("timed out")
            return real(mount, method, params, timeout)
        self.server["Photos"] = lambda: touch(self.root, "Photos", "new.jpg")
        with mock.patch.object(autorefresh.rc, "call", slow):
            self.assertEqual(t.in_use_pass(["Docs", "Photos"]), [self.path("Photos")])
        self.assertIsNotNone(t.last_in_use)

    def test_a_pass_puts_itself_aside_when_rclone_stops_answering(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        with mock.patch.object(autorefresh.rc, "call", side_effect=autorefresh.rc.RcError("connection refused")):
            changed, done = t.sweep_step(pause=0)
            self.assertFalse(done)
            self.assertEqual(list(t.pending), [""])     # tried again next time
            changed, done = t.in_use_pass(["", "Docs", "Photos", "Docs/Deep"]), None
        self.assertEqual(changed, [])
        _, done = t.sweep_step(pause=0)
        self.assertTrue(done)
        self.assertTrue(t.sweep_ok)

    def test_a_folder_too_slow_to_list_is_tried_once_more_then_left(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        real = self.rc_call
        def slow(mount, method, params, timeout=4):
            if params.get("dir") == "Docs":
                raise autorefresh.rc.RcError("timed out")
            return real(mount, method, params, timeout)
        with mock.patch.object(autorefresh.rc, "call", slow):
            _, done = t.sweep_step(pause=0)
        self.assertTrue(done)
        self.assertEqual([c.get("dir", "") for c in self.calls], ["", "Photos"])
        self.assertIn("Photos", t.known)

    def test_a_top_that_cannot_be_read_is_not_a_finished_pass(self):
        t = autorefresh.Tracker(Mount(name="Away", url="unix:///nowhere", mountpoint=self.path("missing")), "webdav")
        changed, done = t.sweep_step(pause=0)
        self.assertEqual((changed, done, t.sweep_ok), ([], True, False))

    def test_storage_billed_per_request_gets_a_whole_pass_only_when_asked(self):
        t = autorefresh.Tracker(self.mount, "s3")
        self.assertFalse(t.sweep_due(6))
        self.assertTrue(t.sweep_due(6, own=True))

    def test_the_last_whole_pass_is_remembered_across_starts(self):
        autorefresh.save_done("Work", 1234.5)
        self.assertEqual(autorefresh.load_done().get("Work"), 1234.5)
        t = autorefresh.Tracker(self.mount, "webdav", autorefresh.load_done().get("Work"))
        self.assertFalse(t.sweep_due(6, now=1234.5 + 3600))
        self.assertTrue(t.sweep_due(6, now=1234.5 + 6 * 3600))

    def test_remotes_that_announce_changes_are_not_asked_and_get_no_whole_pass(self):
        t = autorefresh.Tracker(self.mount, "drive")
        t.in_use_pass(["", "Docs"])
        self.assertEqual(self.calls, [])            # rclone keeps those listings up to date itself
        touch(self.root, "Docs", "new.txt")
        self.assertEqual(t.in_use_pass(["Docs"]), [self.path("Docs")])     # the file manager is still told
        self.assertFalse(t.sweep_due(6))

    def test_a_whole_pass_stops_growing_at_the_limit(self):
        for i in range(10):
            os.makedirs(self.path(f"Many/{i}"))
        t = autorefresh.Tracker(self.mount, "webdav")
        with mock.patch.object(autorefresh, "MAX_FOLDERS", 5):
            _, done = t.sweep_step(pause=0)
        self.assertTrue(done)
        self.assertLessEqual(len(self.calls), 5)
        self.assertLessEqual(len(t.known), 5)
        self.assertEqual(len(t.beyond), 5)          # what had no room: the next pass starts there

    def test_a_mount_too_big_for_one_pass_is_read_over_the_next_ones(self):
        for i in range(10):
            os.makedirs(self.path(f"Many/{i:02d}"))
        t = autorefresh.Tracker(self.mount, "webdav")
        read = []
        with mock.patch.object(autorefresh, "MAX_FOLDERS", 8):
            for _ in range(3):
                del self.calls[:]
                _, done = t.sweep_step(pause=0)
                self.assertTrue(done)
                read.append([c.get("dir", "") for c in self.calls])
        everything = {"", "Docs", "Docs/Deep", "Photos", "Many"} | {f"Many/{i:02d}" for i in range(10)}
        self.assertEqual(set(read[0]) | set(read[1]), everything)
        self.assertNotIn("", read[1])               # the second pass goes on where the first stopped
        self.assertEqual(read[2][0], "")            # and once all is read, the next starts at the top again

    def test_a_file_changed_in_place_shows_in_the_folders_in_use(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.in_use_pass(["", "Docs"])
        def rewrite():
            with open(self.path("Docs/a.txt"), "w") as f:
                f.write("new content, same name")
        self.server["Docs"] = rewrite
        self.assertEqual(t.in_use_pass(["", "Docs"]), [self.path("Docs")])

    def test_the_whole_pass_compares_names_only(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.sweep_step(pause=0)
        self.server["Docs"] = lambda: open(self.path("Docs/a.txt"), "w").write("changed")
        changed, _done = t.sweep_step(pause=0)
        self.assertEqual(changed, [])

    def test_a_folder_known_by_its_names_is_compared_in_full_once_in_use(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.sweep_step(pause=0)                       # Docs known by its names only
        self.server["Docs"] = lambda: open(self.path("Docs/a.txt"), "w").write("changed")
        self.assertEqual(t.in_use_pass(["Docs"]), [self.path("Docs")])

    def test_a_folder_read_out_of_turn_leaves_the_next_pass_on_time(self):
        t = autorefresh.Tracker(self.mount, "webdav")
        t.in_use_pass(["Docs"], timed=False)
        self.assertIsNone(t.last_in_use)
        self.assertTrue(t.in_use_due(5))


class InUse(unittest.TestCase):
    NOW = 1_800_000_000

    def entry(self, path, hours_ago):
        return cachescan.Entry(path=path, size=1, disk=1, dirty=False, atime=self.NOW - hours_ago * 3600, mtime=0)

    def test_recent_files_bring_their_folders_most_recent_first(self):
        entries = [self.entry("Docs/a.txt", 5), self.entry("Old/b.txt", 48), self.entry("Top.txt", 1)]
        activity = [{"mount": "Work", "path": "Sent/c.txt", "t": self.NOW - 60},
                    {"mount": "Other", "path": "Elsewhere/d.txt", "t": self.NOW}]
        pins = [{"mount": "Work", "path": "Kept/Folder"}, {"mount": "Other", "path": "Not/Mine"}]
        found = autorefresh.folders_in_use("Work", pins, entries, activity, now=self.NOW)
        self.assertEqual(found, ["", "Kept/Folder", "Kept", "Sent", "Docs"])

    def test_the_list_is_capped(self):
        entries = [self.entry(f"F{i}/x", i / 100) for i in range(50)]
        found = autorefresh.folders_in_use("Work", [], entries, [], now=self.NOW, limit=3)
        self.assertEqual(found, ["", "F0", "F1", "F2"])

    def test_a_pin_on_the_whole_mount(self):
        self.assertEqual(autorefresh.folders_in_use("Work", [{"mount": "Work", "path": ""}], [], [], now=self.NOW), [""])


class Settings(unittest.TestCase):
    def test_a_mount_can_have_its_own_intervals(self):
        cfg = config._repaired(dict(config.DEFAULTS, mount_refresh={"Work": {"refresh_minutes": 1, "sweep_hours": 0}}))
        self.assertEqual(autorefresh.settings_for(cfg, "Work"), (1, 0, True))
        self.assertEqual(autorefresh.settings_for(cfg, "Other"), (5, 6, False))

    def test_held_files_and_later_retries_do_not_keep_a_mount_busy(self):
        busy = autorefresh.queue_busy
        self.assertFalse(busy([{"expiry": autorefresh.rc.HOLD}], {}))     # held by hand, a rule or a conflict
        self.assertFalse(busy([{"expiry": 300}], {}))                       # waiting to try again later
        self.assertTrue(busy([{"expiry": 10}], {}))                         # just saved: write-back delay
        self.assertTrue(busy([{"expiry": 0}], {}))                          # due now
        self.assertTrue(busy([{"expiry": 30, "uploading": True}], {}))
        self.assertTrue(busy([], {"transferring": [{"name": "a"}]}))
        self.assertFalse(busy([], {}))

    def test_hand_edits_are_repaired(self):
        cfg = dict(config.DEFAULTS, refresh_minutes=-4, sweep_hours=float("inf"),
                   mount_refresh={"Work": {"refresh_minutes": "often", "sweep_hours": 10 ** 6}, "Bad": [1], "Empty": {}})
        cfg = config._repaired(cfg)
        self.assertEqual((cfg["refresh_minutes"], cfg["sweep_hours"]), (0, 0))
        self.assertEqual(cfg["mount_refresh"], {"Work": {"sweep_hours": config.SWEEP_HOURS_MAX}})


if __name__ == "__main__":
    unittest.main()
