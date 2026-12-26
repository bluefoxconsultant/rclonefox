# SPDX-License-Identifier: GPL-3.0-or-later
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from . import ROOT, SCRATCH
from rclonefox import cachescan, config, ctl, host, rc, services, store


def service(title):
    return next(s for s in services.SERVICES if s.label == title)


class Services(unittest.TestCase):
    def webdav(self, address):
        return services.parameters(service("WebDAV"), {0: address, 1: "other", 2: "alex", 3: "secret"})

    def test_https_is_accepted(self):
        self.assertEqual(self.webdav("https://cloud.example.org/dav")["url"], "https://cloud.example.org/dav")

    def test_http_only_on_your_own_network(self):
        for address in ("http://192.168.1.5/dav", "http://nas.local/dav", "http://nas/dav", "http://localhost:8080/"):
            self.webdav(address)
        for address in ("http://cloud.example.org/dav", "http://8.8.8.8/", "ftp://cloud.example.org/", "cloud.example.org"):
            with self.assertRaises(ValueError, msg=address):
                self.webdav(address)

    def test_required_fields(self):
        with self.assertRaises(ValueError):
            services.parameters(service("WebDAV"), {0: "", 2: "alex"})

    def test_r2_endpoint_comes_from_the_account_id(self):
        r2 = service("Cloudflare R2")
        values = {i: "abc123" for i, _ in enumerate(r2.fields)}
        params = services.parameters(r2, values)
        self.assertEqual(params["provider"], "Cloudflare")
        self.assertIn("abc123.r2.cloudflarestorage.com", params["endpoint"])

    def test_only_real_passwords_are_obscured(self):
        self.assertEqual(set(services.secret_params(service("WebDAV"))), {"pass"})
        self.assertEqual(set(services.secret_params(service("Amazon S3"))), set())

    def test_every_service_is_complete(self):
        for s in services.SERVICES:
            self.assertTrue(s.kind and s.label and s.family in dict(services.FAMILIES), s.label)


class Rules(unittest.TestCase):
    def test_a_rule_made_from_a_name_matches_only_that_name(self):
        lp = config.literal_pattern
        self.assertTrue(fnmatch.fnmatchcase("Photos [2023]/a.jpg", lp("Photos [2023]") + "/*"))
        self.assertFalse(fnmatch.fnmatchcase("docs/thesis.odt", lp("*")))
        self.assertTrue(fnmatch.fnmatchcase("a[1]?.txt", lp("a[1]?.txt")))
        self.assertFalse(fnmatch.fnmatchcase("a1x.txt", lp("a[1]?.txt")))

    def test_defaults_load_without_a_file(self):
        cfg = config.load()
        self.assertEqual(cfg["language"], "auto")
        self.assertIsInstance(cfg["rules"], list)
        self.assertIsInstance(cfg["pins"], list)


class History(unittest.TestCase):
    def test_impossible_timestamps_are_dropped(self):
        os.makedirs(os.path.dirname(store.ACTIVITY_PATH), exist_ok=True)
        with open(store.ACTIVITY_PATH, "w") as f:
            f.write('{"t": 1e30, "mount": "a", "path": "x", "dir": "up"}\n'
                    '{"t": NaN, "mount": "a", "path": "y", "dir": "up"}\n'
                    'not json\n'
                    '{"t": 1700000000, "mount": "a", "path": "z", "dir": "up"}\n')
        self.assertEqual([e["path"] for e in store.Activity().entries], ["z"])


class Language(unittest.TestCase):
    def language(self, setting=None, **env):
        path = os.path.join(os.environ["XDG_CONFIG_HOME"], "rclonefox", "config.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if setting is None:
            if os.path.exists(path):
                os.unlink(path)
        else:
            with open(path, "w") as f:
                json.dump({"language": setting}, f)
        clean = {k: v for k, v in os.environ.items() if k not in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")}
        try:
            p = subprocess.run([sys.executable, "-c",
                                f"import sys; sys.path.insert(0, {ROOT!r}); from rclonefox import i18n; print(i18n.LANGUAGE)"],
                               capture_output=True, text=True, env={**clean, **env})
        finally:
            if os.path.exists(path):
                os.unlink(path)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def test_follows_the_session(self):
        self.assertEqual(self.language(LANG="de_DE.UTF-8"), "de")
        self.assertEqual(self.language(LANGUAGE="pt_BR:en", LANG="fr_FR.UTF-8"), "pt")
        self.assertEqual(self.language(LANG="C"), "en")

    def test_a_language_we_do_not_have_means_english(self):
        self.assertEqual(self.language(LANGUAGE="nl", LANG="fr_FR.UTF-8"), "en")

    def test_the_setting_wins(self):
        self.assertEqual(self.language("it", LANG="de_DE.UTF-8"), "it")

    def test_odd_settings_do_not_crash(self):
        for value in (["fr"], {}, 5, "xx"):
            self.assertEqual(self.language(value, LANG="en_GB.UTF-8"), "en")

    def test_catalogues_match_the_program(self):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "check_catalogue.py")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout)


class Host(unittest.TestCase):
    def test_outside_a_sandbox_commands_run_as_they_are(self):
        self.assertFalse(host.IN_FLATPAK)
        self.assertEqual(host.argv(["rclone", "version"]), ["rclone", "version"])
        self.assertIsNone(host.shared_runtime_dir())

    def test_in_a_sandbox_commands_go_to_the_host(self):
        with mock.patch.object(host, "IN_FLATPAK", True):
            self.assertEqual(host.argv(["rclone", "version"])[:2], ["flatpak-spawn", "--host"])

    def test_in_a_sandbox_secrets_travel_on_stdin_not_on_the_command_line(self):
        seen = {}

        def run(command, **kwargs):
            seen["command"], seen["input"] = command, kwargs.get("input")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        with mock.patch.object(host, "IN_FLATPAK", True), mock.patch.object(host.subprocess, "run", run):
            host.run(["rclone", "lsd", ":sftp:"], extra_env={"RCLONE_SFTP_PASS": "s3cret value"}, text=True)
        self.assertNotIn("s3cret", " ".join(seen["command"]))
        self.assertIn("RCLONE_SFTP_PASS=s3cret value\n", seen["input"])

    def test_the_stdin_form_really_sets_the_variables(self):
        script = host._WITH_ENV
        p = subprocess.run(["sh", "-c", script, "sh", "sh", "-c", 'printf "%s|%s" "$A" "$B"'],
                           input="A=one two\nB=$HOME `id` \"q\"\n", capture_output=True, text=True)
        self.assertEqual(p.stdout, 'one two|$HOME `id` "q"')

    def test_values_that_cannot_travel_are_refused(self):
        with mock.patch.object(host, "IN_FLATPAK", True):
            for bad in ({"A": "two\nlines"}, {"not a name": "x"}):
                with self.assertRaises(RuntimeError):
                    host.run(["true"], extra_env=bad)

    def test_only_the_shared_folder_is_reachable_from_a_sandbox(self):
        from rclonefox import discovery
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        inside = discovery.Mount(name="a", url=f"unix://{runtime}/rclonefox/rclone-a.sock")
        outside = discovery.Mount(name="b", url=f"unix://{runtime}/rclone-b.sock")
        self.assertTrue(discovery.reachable(outside))
        with mock.patch.object(host, "IN_FLATPAK", True):
            self.assertTrue(discovery.reachable(inside))
            self.assertFalse(discovery.reachable(outside))
            self.assertTrue(discovery.reachable(discovery.Mount(name="c", url="http://127.0.0.1:5572")))


class Clipboard(unittest.TestCase):
    """On Wayland the link is copied by wl-copy and read back; the window is refused the clipboard there."""
    LINK = "https://cloud.example.org/index.php/f/85"

    def setUp(self):
        self.bin = tempfile.mkdtemp(dir=SCRATCH)
        self.held = os.path.join(self.bin, "held")
        self.addCleanup(shutil.rmtree, self.bin, True)

    def program(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(path, 0o755)

    def env(self, wayland=True):
        values = dict(os.environ, PATH=self.bin + os.pathsep + "/usr/bin:/bin")
        values.pop("WAYLAND_DISPLAY", None)
        if wayland:
            values["WAYLAND_DISPLAY"] = "wayland-0"
        return mock.patch.dict(os.environ, values, clear=True)

    def no_window(self):
        return mock.patch.object(ctl, "_to_window", side_effect=AssertionError("the window cannot copy on Wayland"))

    def test_wl_copy_puts_it_there_and_it_is_read_back(self):
        # like the real one, wl-copy leaves a helper behind that keeps its output open
        self.program("wl-copy", f'cat > "{self.held}"; (sleep 30 &) ; exit 0')
        self.program("wl-paste", f'cat "{self.held}"')
        start = time.monotonic()
        with self.env(), self.no_window():
            self.assertTrue(ctl.to_clipboard(self.LINK))
        self.assertLess(time.monotonic() - start, 5)
        with open(self.held) as f:
            self.assertEqual(f.read(), self.LINK)

    def test_not_said_copied_when_the_clipboard_holds_something_else(self):
        self.program("wl-copy", "cat > /dev/null")
        self.program("wl-paste", "printf before")
        with self.env(), self.no_window():
            self.assertFalse(ctl.to_clipboard(self.LINK))

    def test_without_wl_clipboard_nothing_is_claimed(self):
        with self.env(), self.no_window(), mock.patch.object(ctl.host, "which", return_value=None):
            self.assertFalse(ctl.to_clipboard(self.LINK))

    def test_on_x11_the_running_window_holds_it(self):
        with self.env(wayland=False), mock.patch.object(ctl, "_to_window", return_value=True) as window:
            self.assertTrue(ctl.to_clipboard(self.LINK))
        window.assert_called_once_with(self.LINK)

    def test_in_a_sandbox_wl_copy_outlives_the_command(self):
        commands = []

        def run(command, **kwargs):
            commands.append(command)
            return types.SimpleNamespace(returncode=0, stdout=self.LINK.encode(), stderr=b"")

        with self.env(), mock.patch.object(host, "IN_FLATPAK", True), mock.patch.object(host.subprocess, "run", run), \
                mock.patch.object(host, "which", return_value="/usr/bin/x"):
            self.assertTrue(ctl.to_clipboard(self.LINK))
        copy, paste = commands
        self.assertEqual(copy, ["flatpak-spawn", "--host", "wl-copy"])          # no --watch-bus: the helper stays
        self.assertNotIn(self.LINK, " ".join(copy))
        self.assertEqual(paste[:3], ["flatpak-spawn", "--host", "--watch-bus"])


class Refresh(unittest.TestCase):
    """Refresh folder: what is asked of rclone, what is said, and the call to Dolphin."""

    def setUp(self):
        self.root = tempfile.mkdtemp(dir=SCRATCH)
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "Docs"))
        open(os.path.join(self.root, "Docs", "old.txt"), "w").close()
        from rclonefox.discovery import Mount
        self.mount = Mount(name="Work", url="unix:///nowhere/rc.sock", mountpoint=self.root)
        self.calls, self.server = [], {}        # what rclone is asked; folder -> what it does when asked

    def rc_call(self, _mount, method, params, timeout=4):
        self.assertEqual(method, "vfs/refresh")
        self.calls.append(params)
        folder = params.get("dir", "")
        effect = self.server.get(folder)
        if callable(effect):
            effect()
        return {"result": {folder: effect if isinstance(effect, str) else "OK"}}

    def run_refresh(self, *rels, desktop="KDE", told=True):
        said = []
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}), \
                mock.patch.object(ctl.rc, "call", self.rc_call), \
                mock.patch.object(ctl, "notify", lambda text, quiet=False: said.append(text)), \
                mock.patch.object(ctl, "_tell_file_managers", return_value=told) as tell:
            code = ctl.refresh({"Work": (self.mount, list(rels))})
        return code, said[0], tell

    def test_a_file_stands_for_its_folder_and_changes_are_counted(self):
        def change():
            os.remove(os.path.join(self.root, "Docs", "old.txt"))
            for name in ("a", "b"):
                open(os.path.join(self.root, "Docs", name), "w").close()
        self.server["Docs"] = change
        code, said, told = self.run_refresh("Docs/old.txt")
        self.assertEqual((code, self.calls), (0, [{"dir": "Docs"}]))
        self.assertEqual(said, '"Docs" read again from the server. New: 2. Gone: 1.')
        told.assert_called_once_with([os.path.join(self.root, "Docs")])

    def test_the_top_of_the_mount_is_asked_with_no_folder(self):
        code, said, _ = self.run_refresh("")
        self.assertEqual((code, self.calls), (0, [{}]))       # dir="" would be "file does not exist"
        # nothing counted is not said as "nothing changed": an expired listing is already the new one
        self.assertEqual(said, '"{0}" read again from the server.'.format(os.path.basename(self.root)))

    def test_a_folder_removed_on_the_server_is_found_through_its_parent(self):
        os.makedirs(os.path.join(self.root, "Docs", "Gone"))
        # rclone lists the missing folder as empty; the parent no longer has it
        self.server["Docs"] = lambda: os.rmdir(os.path.join(self.root, "Docs", "Gone"))
        code, said, _ = self.run_refresh("Docs/Gone")
        self.assertEqual((code, self.calls), (0, [{"dir": "Docs/Gone"}, {"dir": "Docs"}]))
        self.assertEqual(said, '"Docs" read again from the server. New: 0. Gone: 1. "Gone" is no longer on the server.')

    def test_an_empty_folder_still_there_is_not_said_gone(self):
        os.makedirs(os.path.join(self.root, "Docs", "Empty"))
        code, said, _ = self.run_refresh("Docs/Empty")
        self.assertEqual(code, 0)
        self.assertNotIn("no longer", said)

    def test_a_refusal_is_said_and_fails(self):
        self.server["Docs"] = "permission denied"
        code, said, told = self.run_refresh("Docs")
        self.assertEqual(code, 1)
        self.assertEqual(said, "Could not read again from the server: Work/Docs: permission denied")
        told.assert_not_called()

    def test_press_f5_unless_dolphin_was_told(self):
        hint = "Press F5 in the file manager to see the changes."
        self.assertIn(hint, self.run_refresh("Docs", desktop="GNOME")[1])             # nobody listens
        self.assertNotIn(hint, self.run_refresh("Docs", desktop="KDE")[1])            # Dolphin lists it again
        self.assertIn(hint, self.run_refresh("Docs", desktop="KDE", told=False)[1])   # no gdbus: not told

    def test_dolphin_is_told_with_an_address_gdbus_reads_as_one_string(self):
        seen = []
        def run(command, **kw):
            seen.append(command)
            return types.SimpleNamespace(returncode=0)
        with mock.patch.object(ctl.host, "which", return_value="/usr/bin/gdbus"), mock.patch.object(ctl.host, "run", run):
            self.assertTrue(ctl._tell_file_managers(["/home/a/My 'odd' folder"]))
        self.assertEqual(seen[0][-2:], ["org.kde.KDirNotify.FilesAdded", "'file:///home/a/My%20%27odd%27%20folder'"])
        with mock.patch.object(ctl.host, "which", return_value=None):
            self.assertFalse(ctl._tell_file_managers(["/home/a"]))


def entry(path, size=10):
    return cachescan.Entry(path=path, size=size, disk=size, dirty=False, atime=0, mtime=0)


class FreeSpace(unittest.TestCase):
    REMOTE = {"docs": {"a.txt": 10, "b.txt": 99}, "photos": {"p.jpg": 10}}

    def sizes(self, mount, folder):
        if folder == "broken":
            raise rc.RcError("timeout")
        return self.REMOTE.get(folder)

    def check(self, entries, **kwargs):
        with mock.patch.object(cachescan, "_remote_sizes", self.sizes):
            return cachescan.check_on_remote(None, entries, **kwargs)

    def test_sorted_by_what_the_remote_says(self):
        entries = [entry("docs/a.txt"), entry("docs/b.txt"), entry("docs/deleted.txt"), entry("photos/p.jpg"),
                   entry("gone/x.bin"), entry("broken/y.bin")]
        confirmed, absent, failed = self.check(entries)
        self.assertEqual(sorted(e.path for e in confirmed), ["docs/a.txt", "photos/p.jpg"])
        self.assertEqual(sorted(e.path for e in absent), ["docs/deleted.txt", "gone/x.bin"])
        self.assertEqual(failed, 1)         # docs/b.txt (another size) and broken/y.bin are in neither list

    def test_absent_entries_say_why(self):
        renamed, deleted, known = entry("photos/old.jpg"), entry("docs/deleted.txt", size=7), entry("docs/a.txt")
        _confirmed, absent, _failed = self.check([renamed, deleted, known, entry("gone/x.bin")])
        self.assertEqual({e.path: e.absent for e in absent},
                         {"photos/old.jpg": "renamed",      # p.jpg has its size and is not in this cache
                          "docs/deleted.txt": "gone",       # nothing of that size in docs
                          "gone/x.bin": "folder"})
        # a file of the same size that this cache also holds is not taken for the renamed one
        _confirmed, absent, _failed = self.check([entry("docs/deleted.txt"), entry("docs/a.txt")])
        self.assertEqual(absent[0].absent, "gone")

    def test_checksum_proves_a_rename(self):
        sha = lambda c: c * 40
        def fp(c): return f"10,2026-01-01 00:00:00 +0000 UTC,{sha(c)}"
        proven, other_content, no_sum = entry("photos/old.jpg"), entry("photos/other.jpg"), entry("photos/nosum.jpg")
        proven.fingerprint, other_content.fingerprint, no_sum.fingerprint = fp("a"), fp("b"), "10,2026-01-01,"
        asked = []
        def sums(mount, folder, hash_type):
            asked.append((folder, hash_type))
            return {sha("a"): "p.jpg"}
        with mock.patch.object(cachescan, "_remote_checksums", sums):
            confirmed, absent, _failed = self.check([proven, other_content, no_sum, entry("docs/deleted.txt", size=7)])
        self.assertEqual([(e.path, e.found_as) for e in confirmed], [("photos/old.jpg", "p.jpg")])
        self.assertEqual({e.path: e.absent for e in absent},
                         {"photos/other.jpg": "gone",       # same size as p.jpg, another checksum
                          "photos/nosum.jpg": "renamed",    # no checksum to compare: still only probable
                          "docs/deleted.txt": "gone"})
        self.assertEqual(asked, [("photos", "sha1")])       # only where a rename was possible

    def test_remote_without_checksums_changes_nothing(self):
        e = entry("photos/old.jpg")
        e.fingerprint = "10,2026-01-01 00:00:00 +0000 UTC," + "a" * 32
        with mock.patch.object(cachescan, "_remote_checksums", lambda *a: {}):
            confirmed, absent, _failed = self.check([e])
        self.assertEqual((confirmed, absent[0].absent), ([], "renamed"))

    def test_wait_for_the_mount_to_come_back(self):
        mount = types.SimpleNamespace(mountpoint="/mnt/x")
        answers = iter([False, False, True])
        with mock.patch("os.path.ismount", lambda p: next(answers)), mock.patch("time.sleep", lambda s: None):
            self.assertTrue(cachescan.wait_mounted(mount, 60))
        with mock.patch("os.path.ismount", lambda p: False), mock.patch("time.sleep", lambda s: None):
            self.assertFalse(cachescan.wait_mounted(mount, 0))
        self.assertTrue(cachescan.wait_mounted(types.SimpleNamespace(mountpoint=""), 0))

    def test_progress_reaches_the_total(self):
        seen = []
        self.check([entry("docs/a.txt"), entry("photos/p.jpg")], progress=lambda n, total: seen.append((n, total)))
        self.assertEqual(seen[0], (0, 2))
        self.assertEqual(seen[-1], (2, 2))

    def test_cancel(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(cachescan.Cancelled):
            self.check([entry("docs/a.txt")], cancelled=stop)

    def test_missing_folder_is_an_answer_and_leaves_no_error_behind(self):
        calls = []

        def call(mount, method, params=None, timeout=10):
            calls.append((method, params))
            if method == "operations/list":
                raise rc.RcError("error in ListJSON: directory not found")
            return {}

        with mock.patch.object(rc, "call", call):
            self.assertIsNone(cachescan._remote_sizes(types.SimpleNamespace(source="Work:"), "gone"))
        self.assertEqual(calls[0][1]["_group"], cachescan.CHECK_GROUP)
        self.assertEqual(calls[1], ("core/stats-delete", {"group": cachescan.CHECK_GROUP}))


if __name__ == "__main__":
    unittest.main()


class DolphinPluginFolders(unittest.TestCase):
    def test_default_folders_cover_arch_fedora_and_debian(self):
        from rclonefox import ctl
        for root in ("/usr/lib/qt6/plugins", "/usr/lib64/qt6/plugins", "/usr/lib/x86_64-linux-gnu/qt6/plugins"):
            self.assertIn(root, ctl.SYSTEM_PLUGIN_ROOTS)


class DolphinPlugins(unittest.TestCase):
    """Plugins installed by a package are found wherever the distribution keeps Qt's plugins."""

    def setUp(self):
        import tempfile
        from rclonefox import ctl
        self.ctl = ctl
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        user = os.path.join(self.tmp.name, "home", ".local/lib/qt6/plugins/kf6")
        files = [os.path.join(user, "overlayicon", "rclonefoxoverlay.so"),
                 os.path.join(user, "kfileitemaction", "rclonefoxmenu.so")]
        self.roots = [os.path.join(self.tmp.name, d) for d in ("usr/lib/qt6/plugins", "usr/lib64/qt6/plugins")]
        for patch in (mock.patch.object(ctl, "_PLUGIN_DIR", user), mock.patch.object(ctl, "PLUGIN_FILES", files),
                      mock.patch.object(ctl, "SYSTEM_PLUGIN_ROOTS", self.roots),
                      mock.patch.object(ctl, "_qt_plugin_root", lambda: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def install(self, root, which=("overlayicon/rclonefoxoverlay.so", "kfileitemaction/rclonefoxmenu.so")):
        for rel in which:
            path = os.path.join(root, "kf6", rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()

    def test_none_installed(self):
        self.assertFalse(self.ctl.dolphin_installed())

    def test_fedora_lib64_package_is_found(self):
        self.install(self.roots[1])
        self.assertTrue(self.ctl.dolphin_installed())
        self.assertTrue(self.ctl.dolphin_from_package())

    def test_arch_package_is_still_found(self):
        self.install(self.roots[0])
        self.assertTrue(self.ctl.dolphin_installed())

    def test_qt_own_plugin_folder_comes_first(self):
        own = os.path.join(self.tmp.name, "qt")
        self.install(own)
        with mock.patch.object(self.ctl, "_qt_plugin_root", lambda: own):
            self.assertEqual(self.ctl.system_plugin_files()[0],
                             os.path.join(own, "kf6", "overlayicon", "rclonefoxoverlay.so"))

    def test_both_plugins_must_be_in_the_same_folder(self):
        self.install(self.roots[0], ("overlayicon/rclonefoxoverlay.so",))
        self.install(self.roots[1], ("kfileitemaction/rclonefoxmenu.so",))
        self.assertFalse(self.ctl.dolphin_installed())
