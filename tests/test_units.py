# SPDX-License-Identifier: GPL-3.0-or-later
import shutil
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from . import SCRATCH
from rclonefox import discovery, host, mounts


def unit(remote="Work", source="Work:", backend="webdav"):
    with mock.patch.object(mounts, "config_file", return_value=None):
        return mounts.unit_text(remote, source, mounts.default_flags(remote, backend))


class UnitText(unittest.TestCase):
    def test_socket_in_its_own_runtime_folder(self):
        text = unit()
        self.assertIn("--rc-addr unix://%t/rclonefox/rclone-work.sock", text)
        self.assertIn("RuntimeDirectory=rclonefox\nRuntimeDirectoryMode=0700\nRuntimeDirectoryPreserve=yes", text)
        self.assertIn("ExecStartPre=/usr/bin/rm -f %t/rclonefox/rclone-work.sock", text)
        self.assertIn("--rc-no-auth", text)

    def test_folder_listings_follow_whether_the_remote_reports_its_changes(self):
        for backend in ("webdav", "s3", "sftp", "ftp", "smb", "b2", "pcloud", "box"):   # not announced: rclone's 5 minutes
            flags = mounts.default_flags("W", backend)
            self.assertIn("--dir-cache-time 5m", flags, backend)
            self.assertEqual(sum(f.startswith("--dir-cache-time") for f in flags), 1)
        for backend in ("drive", "onedrive", "dropbox"):              # changes announced: kept long
            self.assertIn("--dir-cache-time 1000h", mounts.default_flags("W", backend), backend)
        self.assertIn("--dir-cache-time 1000h", mounts.DEFAULT_FLAGS)    # the shared list is not changed

    def test_fixed_path_not_the_session_one(self):
        self.assertIn("Environment=PATH=/usr/local/bin:/usr/bin:/bin\n", unit())

    def test_percent_and_dollar_stay_literal(self):
        text = unit("My Remote", "My Remote:dir with space/50% $x")
        self.assertIn("'My Remote:dir with space/50%% $$x'", text)
        self.assertIn('"%h/rclone_mounts/My Remote"', text)

    def test_backslash_refused(self):
        with self.assertRaises(RuntimeError):
            unit("R", "R:new\\test")

    def test_condition_follows_rclones_own_config_path(self):
        home = str(Path.home())
        with mock.patch.object(mounts, "config_file", return_value=home + "/.config/rclone/rclone.conf"):
            self.assertIn("ConditionPathExists=%h/.config/rclone/rclone.conf\n", mounts.unit_text("W", "W:", []))
        with mock.patch.object(mounts, "config_file", return_value=None):
            self.assertNotIn("ConditionPathExists", mounts.unit_text("W", "W:", []))

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze not installed")
    def test_systemd_accepts_it(self):
        folder = tempfile.mkdtemp(dir=SCRATCH)
        path = Path(folder) / "rclone-test.service"
        path.write_text(unit("My Remote", "My Remote:dir with space/50% $x", "sftp"))
        p = subprocess.run(["systemd-analyze", "--user", "verify", str(path)], capture_output=True, text=True)
        self.assertNotIn("Invalid", p.stderr)
        self.assertNotIn("Unknown", p.stderr)
        self.assertNotIn("Failed to parse", p.stderr)


class RoundTrip(unittest.TestCase):
    def test_discovery_reads_what_mounts_writes(self):
        folder = Path(tempfile.mkdtemp(dir=SCRATCH))
        path = folder / "rclone-work.service"
        path.write_text(unit("Work", "Work:Projects/2026"))
        found = discovery.parse_unit(path)
        self.assertIsNotNone(found)
        self.assertEqual(found.name, "Work")
        self.assertEqual(found.source, "Work:Projects/2026")
        self.assertTrue(found.url.startswith("unix://") and found.url.endswith("/rclonefox/rclone-work.sock"))
        self.assertTrue(found.mountpoint.endswith("/rclone_mounts/Work"))

    def test_unit_without_remote_control_is_ignored(self):
        folder = Path(tempfile.mkdtemp(dir=SCRATCH))
        path = folder / "rclone-plain.service"
        path.write_text("[Service]\nExecStart=/usr/bin/rclone mount Work: /mnt/work --vfs-cache-mode full\n")
        self.assertIsNone(discovery.parse_unit(path))

    def test_saving_unchanged_options_writes_nothing_unless_the_file_is_older(self):
        folder = Path(tempfile.mkdtemp(dir=SCRATCH))
        flags = mounts.default_flags("Work", "webdav")
        (folder / "rclone-work.service").write_text(unit())
        with mock.patch.object(mounts, "UNIT_DIR", folder):
            old, new = mounts.updated_text("rclone-work.service", "Work:", flags)
            self.assertEqual(old, new)
            self.assertNotEqual(*mounts.updated_text("rclone-work.service", "Work:", flags + ["--buffer-size 16M"]))
            self.assertNotEqual(*mounts.updated_text("rclone-work.service", "Work:Docs", flags))
            # a unit from before the socket line: saving it brings the line in, so it counts as a change
            (folder / "rclone-work.service").write_text(
                "".join(l for l in unit().splitlines(keepends=True) if not l.startswith("ExecStartPre=/usr/bin/rm")))
            self.assertNotEqual(*mounts.updated_text("rclone-work.service", "Work:", flags))

    def test_edit_keeps_typed_percent_literal(self):
        self.assertEqual(mounts.source_for_edit("Work:50%% off"), "Work:50% off")
        self.assertEqual(mounts.source_for_edit("%h/data"), "%h/data")       # a hand-written unit's own specifier


class Flags(unittest.TestCase):
    def test_cache_limit(self):
        flags = mounts.with_cache_limit(mounts.default_flags("W", "s3"), 12)
        self.assertIn("--vfs-cache-max-size 12G", flags)
        self.assertEqual(sum(f.startswith("--vfs-cache-max-size") for f in flags), 1)

    def test_flag_lines_are_checked(self):
        self.assertEqual(mounts.clean_flags(["  --buffer-size 8M \\", "", "# note"]), ["--buffer-size 8M"])
        with self.assertRaises(ValueError):
            mounts.clean_flags(["buffer-size 8M"])
        with self.assertRaises(ValueError):
            mounts.clean_flags(["--x 'unbalanced"])

    def test_remote_names(self):
        mounts.check_remote_name("Work-2", existing=["Home"])
        for bad in ("", "has space", "-dash", "a:b", "a/b"):
            with self.assertRaises(ValueError):
                mounts.check_remote_name(bad)
        with self.assertRaises(ValueError):
            mounts.check_remote_name("home", existing=["Home"])


class Remotes(unittest.TestCase):
    def test_type_is_read_without_the_description(self):
        answer = types.SimpleNamespace(returncode=0, stdout="Sf:  sftp  office nas\nB2: b2\n", stderr="")
        with mock.patch.object(host, "run", return_value=answer):
            self.assertEqual(mounts.list_remotes(), {"Sf": "sftp", "B2": "b2"})

    def test_failed_start_leaves_no_unit_behind(self):
        calls = []

        def systemctl(*args, check=True):
            calls.append(args)
            if check and args[0] in ("enable", "start"):
                raise RuntimeError("boom")

        folder = Path(tempfile.mkdtemp(dir=SCRATCH))
        with mock.patch.object(mounts, "systemctl", systemctl), mock.patch.object(mounts, "UNIT_DIR", folder), \
                mock.patch.object(mounts, "config_file", return_value=None), \
                mock.patch.object(mounts.Path, "home", return_value=folder):
            with self.assertRaises(RuntimeError):
                mounts.create("Fail", "", mounts.default_flags("Fail", "s3"))
        self.assertFalse((folder / "rclone-fail.service").exists())
        self.assertIn(("disable", "--now", "rclone-fail.service"), calls)

    def test_password_never_offered_to_a_tcp_endpoint(self):
        from rclonefox import rc
        seen = []

        def call(mount, method, params=None, timeout=10):
            seen.append(mount.url)
            raise rc.RcError("stop")

        with mock.patch.object(rc, "call", call), mock.patch.object(mounts, "list_remotes", return_value={}), \
                mock.patch.object(host, "popen", side_effect=OSError("no helper in this test")):
            with self.assertRaises(Exception):
                mounts.create_remote("N", "webdav", {"pass": "secret"},
                                     [types.SimpleNamespace(url="http://127.0.0.1:5572"),
                                      types.SimpleNamespace(url="unix:///run/x.sock")])
        self.assertEqual(seen, ["unix:///run/x.sock"])


if __name__ == "__main__":
    unittest.main()
