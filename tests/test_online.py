# SPDX-License-Identifier: GPL-3.0-or-later
"""What the services offer beyond the mount: which actions each one gets, and the addresses
built for Google Drive and OneDrive (rclone and Microsoft Graph are stood in for)."""
import json
import os
import sys
import time
import types
import unittest
from datetime import datetime, timezone
from unittest import mock

from . import ROOT, SCRATCH
from rclonefox import ctl, nextcloud, online, rc
from rclonefox.discovery import Mount

NEXTCLOUD = {"type": "webdav", "vendor": "nextcloud", "url": "https://cloud.example.org/remote.php/dav/files/alex",
             "user": "alex", "pass": "x"}


def mount(source="Remote:", mountpoint=None):
    return Mount(name="Work", url="unix:///nowhere/rc.sock", mountpoint=mountpoint or SCRATCH, source=source)


def token(seconds_left):
    when = datetime.fromtimestamp(time.time() + seconds_left, timezone.utc).astimezone()
    iso = when.isoformat(timespec="microseconds")
    # rclone writes Go's format: nine decimals and the local offset
    return json.dumps({"access_token": "the-token", "expiry": iso[:26] + "789" + iso[26:]})


class Services(unittest.TestCase):
    def test_each_service_gets_what_it_can_do(self):
        self.assertEqual(online.service_of(NEXTCLOUD).actions, online.ACTIONS)
        self.assertEqual(online.service_of({**NEXTCLOUD, "vendor": "owncloud"}).name, "ownCloud")
        self.assertEqual(online.service_of({"type": "drive"}).actions, (online.OPEN, online.COPY, online.SHARE))
        self.assertEqual(online.service_of({"type": "onedrive"}).actions, (online.OPEN, online.COPY, online.SHARE))
        self.assertEqual(online.service_of({"type": "dropbox"}).actions, (online.SHARE,))
        s3 = online.service_of({"type": "s3", "provider": "AWS"})
        self.assertEqual((s3.actions, s3.link_expires), ((online.SHARE,), "7d"))

    def test_nothing_for_plain_storage(self):
        for settings in ({"type": "webdav", "vendor": "other", "url": "https://dav.example.org/"}, {"type": "sftp"},
                         {"type": "crypt"}, {"type": "local"}, {}):
            self.assertIsNone(online.service_of(settings), settings)

    def test_menu_texts_name_the_service(self):
        self.assertEqual(online.labels(online.service_of({"type": "drive"})),
                         [(online.OPEN, "Open in Google Drive"), (online.COPY, "Copy internal link"),
                          (online.SHARE, "Create public link…")])

    def test_every_action_is_a_command(self):
        for action in online.ACTIONS:
            self.assertIn(action, ctl.ALL_ACTIONS)


class Drive(unittest.TestCase):
    def link(self, rel, item=None, settings=None):
        settings = {"type": "drive", **(settings or {})}
        with mock.patch.object(online.mountlib, "remote_config", return_value=settings), \
                mock.patch.object(rc, "call", return_value={"item": item}) as call:
            return online.web_link(mount("Remote:Projets"), rel), call

    def test_file_and_folder(self):
        url, call = self.link("Plan.pdf", {"ID": "1AbC_d-9", "IsDir": False})
        self.assertEqual(url, "https://drive.google.com/file/d/1AbC_d-9/view")
        self.assertEqual(call.call_args.args[1:3], ("operations/stat", {"fs": "Remote:", "remote": "Projets/Plan.pdf",
                                                                        "opt": {"noModTime": True, "noMimeType": True}}))

    def test_top_of_a_mounted_folder_is_looked_up_from_its_parent(self):
        _url, call = self.link("", {"ID": "0Proj", "IsDir": True})
        self.assertEqual(call.call_args.args[2]["fs"], "Remote:")
        self.assertEqual(call.call_args.args[2]["remote"], "Projets")
        self.assertEqual(_url, "https://drive.google.com/drive/folders/0Proj")
        url, _ = self.link("Dossier", {"ID": "0Fold", "IsDir": True})
        self.assertEqual(url, "https://drive.google.com/drive/folders/0Fold")

    def test_top_of_the_drive_needs_no_lookup(self):
        with mock.patch.object(online.mountlib, "remote_config", return_value={"type": "drive"}), \
                mock.patch.object(rc, "call") as call:
            self.assertEqual(online.web_link(mount("Remote:"), ""), "https://drive.google.com/drive/my-drive")
            call.assert_not_called()
        with mock.patch.object(online.mountlib, "remote_config", return_value={"type": "drive", "team_drive": "0ATeam"}):
            self.assertEqual(online.web_link(mount("Remote:"), ""), "https://drive.google.com/drive/folders/0ATeam")

    def test_shortcut_opens_its_target(self):
        url, _ = self.link("Raccourci", {"ID": "1Target\t1Shortcut", "IsDir": False})
        self.assertEqual(url, "https://drive.google.com/file/d/1Target/view")

    def test_root_folder_id_wins_over_the_shared_drive_as_in_rclone(self):
        with mock.patch.object(online.mountlib, "remote_config",
                               return_value={"type": "drive", "team_drive": "0ATeam", "root_folder_id": "1Sub"}):
            self.assertEqual(online.web_link(mount("Remote:"), ""), "https://drive.google.com/drive/folders/1Sub")

    def test_not_uploaded_yet(self):
        with self.assertRaises(online.OnlineError) as e:
            self.link("nouveau.txt", None)
        self.assertIn("finished uploading", str(e.exception))

    def test_id_is_quoted(self):
        url, _ = self.link("x", {"ID": "a/../b?c", "IsDir": False})
        self.assertEqual(url, "https://drive.google.com/file/d/a%2F..%2Fb%3Fc/view")


class OneDrive(unittest.TestCase):
    def link(self, rel, item_id, settings, answer=None):
        asked = []

        class Answer:
            def __init__(self, request):
                asked.append(request)

            def read(self, _limit=None):
                return json.dumps(answer if answer is not None else {"webUrl": "https://example-my.sharepoint.com/x"}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        with mock.patch.object(online.mountlib, "remote_config", return_value={"type": "onedrive", **settings}), \
                mock.patch.object(rc, "call", return_value={"item": {"ID": item_id}}), \
                mock.patch.object(online._graph_opener, "open", lambda request, timeout: Answer(request)):
            return online.web_link(mount("Remote:"), rel), asked

    def test_item_of_this_drive(self):
        url, asked = self.link("Plan.pdf", "b!drive#01ITEM", {"drive_id": "b!drive", "token": token(3000)})
        self.assertEqual(url, "https://example-my.sharepoint.com/x")
        self.assertEqual(asked[0].full_url, "https://graph.microsoft.com/v1.0/drives/b%21drive/items/01ITEM?$select=webUrl")
        self.assertEqual(asked[0].get_header("Authorization"), "Bearer the-token")

    def test_item_shared_from_another_drive_uses_that_drive(self):
        _url, asked = self.link("Partagé/Plan.pdf", "OTHER#99", {"drive_id": "mine", "token": token(3000)})
        self.assertIn("/drives/OTHER/items/99?", asked[0].full_url)

    def test_region(self):
        _url, asked = self.link("a", "d#i", {"drive_id": "d", "region": "cn", "token": token(3000)})
        self.assertTrue(asked[0].full_url.startswith("https://microsoftgraph.chinacloudapi.cn/v1.0/"))

    def test_top_of_the_drive(self):
        _url, asked = self.link("", "", {"drive_id": "d", "token": token(3000)})
        self.assertEqual(asked[0].full_url, "https://graph.microsoft.com/v1.0/drives/d/root?$select=webUrl")

    def test_sign_in_is_read_again_after_rclone_looked_the_item_up(self):
        reads = [{"type": "onedrive", "drive_id": "d", "token": token(-60)},       # before: run out
                 {"type": "onedrive", "drive_id": "d", "token": token(3000)}]      # rclone renewed it
        with mock.patch.object(online.mountlib, "remote_config", side_effect=reads), \
                mock.patch.object(rc, "call", return_value={"item": {"ID": "d#i"}}), \
                mock.patch.object(online._graph_opener, "open", side_effect=AssertionError("checked below")) as opened:
            with self.assertRaises(AssertionError):
                online.web_link(mount("Remote:"), "a")
            self.assertEqual(opened.call_args.args[0].get_header("Authorization"), "Bearer the-token")

    def test_top_with_a_root_folder(self):
        _url, asked = self.link("", "", {"drive_id": "d", "root_folder_id": "R1", "token": token(3000)})
        self.assertEqual(asked[0].full_url, "https://graph.microsoft.com/v1.0/drives/d/items/R1?$select=webUrl")

    def test_a_redirect_is_not_followed_with_the_sign_in(self):
        handler = next(h for h in online._graph_opener.handlers if isinstance(h, online.urllib.request.HTTPRedirectHandler))
        with self.assertRaises(online.OnlineError):
            handler.redirect_request(None, None, 302, "Found", {}, "http://elsewhere.example/")

    def test_run_out_sign_in_is_not_sent(self):
        with self.assertRaises(online.OnlineError) as e:
            self.link("a", "d#i", {"drive_id": "d", "token": token(-60)})
        self.assertIn("run out", str(e.exception))

    def test_only_a_web_address_is_accepted(self):
        for answer in ({}, {"webUrl": "javascript:alert(1)"}, {"webUrl": "file:///etc/passwd"}, ["webUrl"]):
            with self.assertRaises(online.OnlineError, msg=answer):
                self.link("a", "d#i", {"drive_id": "d", "token": token(3000)}, answer)

    def test_tenant_address_is_said_not_guessed(self):
        with self.assertRaises(online.OnlineError):
            self.link("a", "d#i", {"drive_id": "d", "tenant_url": "https://x", "token": token(3000)})

    def test_go_time_format(self):
        self.assertAlmostEqual(online._when("2026-12-22T17:04:05.123456789-05:00"),
                               datetime(2026, 12, 22, 22, 4, 5, 123456, timezone.utc).timestamp(), places=3)
        self.assertIsNone(online._when("2026-12-22T17:04:05"))       # no offset: not trusted
        self.assertIsNone(online._when(""))


class PublicLinks(unittest.TestCase):
    def test_rclone_is_asked_with_the_signed_link_life(self):
        with mock.patch.object(rc, "call", return_value={"url": "https://s3.example.org/b/f?X-Amz-Expires=604800"}) as call:
            online.public_link(mount("S3:b"), "f", online.service_of({"type": "s3"}))
        self.assertEqual(call.call_args.args[1:3], ("operations/publiclink", {"fs": "S3:b", "remote": "f", "expire": "7d"}))
        with mock.patch.object(rc, "call", return_value={"url": "https://www.dropbox.com/s/x"}) as call:
            online.public_link(mount("D:"), "f", online.service_of({"type": "dropbox"}))
        self.assertNotIn("expire", call.call_args.args[2])

    def test_anything_but_a_web_address_is_refused(self):
        with mock.patch.object(rc, "call", return_value={"url": "file:///etc/passwd"}), \
                self.assertRaises(online.OnlineError):
            online.public_link(mount(), "f", online.service_of({"type": "dropbox"}))

    def test_command_asks_before_publishing_and_says_how_long(self):
        asked = []
        with mock.patch.object(ctl, "confirm", lambda title, text, yes: asked.append(text) or False), \
                mock.patch.object(online.mountlib, "remote_config", return_value={"type": "s3"}), \
                mock.patch.object(rc, "call") as call:
            status = ctl.share({"Work": (mount("S3:b"), ["f"])}, quiet=True)
        self.assertEqual(status, 1)
        call.assert_not_called()
        self.assertIn("7 days", asked[0])

    def test_s3_folder_refused_before_asking(self):
        folder = os.path.join(SCRATCH, "dossier-s3")
        os.makedirs(folder, exist_ok=True)
        with mock.patch.object(ctl, "confirm") as confirm, \
                mock.patch.object(online.mountlib, "remote_config", return_value={"type": "s3"}):
            self.assertEqual(ctl.share({"Work": (mount("S3:b"), ["dossier-s3"])}, quiet=True), 1)
        confirm.assert_not_called()

    def test_one_item_only(self):
        self.assertEqual(ctl.web_link({"Work": (mount(), ["a", "b"])}, online.COPY, quiet=True), 1)


class NextcloudItems(unittest.TestCase):
    def test_item_address_quotes_each_name(self):
        self.assertEqual(nextcloud.item_dav_url("https://c.example.org/remote.php/dav/files/alex/", "Dossier/Rapport #1 é.txt"),
                         "https://c.example.org/remote.php/dav/files/alex/Dossier/Rapport%20%231%20%C3%A9.txt")

    def test_internal_link(self):
        self.assertEqual(nextcloud.internal_link("https://c.example.org", "85"), "https://c.example.org/index.php/f/85")

    def test_account_path_includes_the_mounted_folder(self):
        settings = {**NEXTCLOUD, "url": NEXTCLOUD["url"] + "/Clients"}
        with mock.patch.object(online.mountlib, "remote_config", return_value=settings), \
                mock.patch.object(online.mountlib, "reveal", return_value="pw"):
            self.assertEqual(online.nextcloud_account(mount("Remote:Acme/2026"), "Plan.pdf"),
                             ("https://cloud.example.org", "alex", "pw", "Clients/Acme/2026/Plan.pdf"))


class Nautilus(unittest.TestCase):
    """The GNOME Files extension reads the actions each mount offers from the state file."""

    def setUp(self):
        gi = types.ModuleType("gi")
        repository = types.ModuleType("gi.repository")
        repository.GObject = types.SimpleNamespace(GObject=type("GObject", (), {}))
        repository.Nautilus = types.SimpleNamespace(MenuProvider=type("MenuProvider", (), {}),
                                                    InfoProvider=type("InfoProvider", (), {}))
        gi.repository = repository
        patcher = mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.path.insert(0, os.path.join(ROOT, "rclonefox", "integrations"))
        self.addCleanup(sys.path.remove, os.path.join(ROOT, "rclonefox", "integrations"))
        import importlib
        sys.modules.pop("nautilus_extension", None)
        self.ext = importlib.import_module("nautilus_extension")
        self.addCleanup(sys.modules.pop, "nautilus_extension", None)

    def state(self, mounts, labels=None, live=False):
        path = os.path.join(SCRATCH, "overlay-test.json")
        from rclonefox.store import process_start
        pid = os.getpid() if live else 0
        with open(path, "w") as f:
            json.dump({"pid": pid, "start": process_start(pid) if live else 0, "labels": labels,
                       "mounts": mounts, "pins": []}, f)
        state = self.ext.State(path)
        state.refresh()
        return state

    def test_actions_come_from_the_state_file(self):
        state = self.state([{"root": "/m/drive", "actions": [["open-online", "Ouvrir dans Google Drive"],
                                                            ["rm -rf", "Not ours"], ["share"]]}])
        self.assertEqual(state.mounts[0]["actions"], [("open-online", "Ouvrir dans Google Drive")])

    def test_innermost_mount_wins(self):
        state = self.state([{"root": "/m", "actions": []}, {"root": "/m/inner", "actions": [["share", "Lien"]]}])
        self.assertEqual(state.mount_of("/m/inner/f")["root"], "/m/inner")
        self.assertEqual(state.mount_of("/m/other")["root"], "/m")

    def test_waiting_follows_the_queue_while_rclonefox_runs(self):
        mounts = [{"root": "/m", "queued": ["Docs/sub/a.txt"]}, {"root": "/n", "queued": []}]
        state = self.state(mounts, live=True)
        self.assertEqual([state.waiting(p) for p in ("/m", "/m/Docs", "/m/Docs/sub/a.txt", "/m/Other", "/m/Docs/b", "/n")],
                         [True, True, True, False, False, False])
        stale = self.state(mounts)                     # rclonefox not running: the queue is not known
        self.assertTrue(stale.waiting("/m/Other"))

    def test_queue_entries_are_greyed_out_when_nothing_waits(self):
        made = []

        class Item:
            def __init__(self, name, label):
                self.name, self.sensitive = name, True
                made.append(self)

            def set_property(self, key, value):
                self.sensitive = value if key == "sensitive" else self.sensitive

            def connect(self, *args):
                pass

            def set_submenu(self, menu):
                pass

        self.ext.Nautilus.MenuItem = lambda name, label, icon=None: Item(name, label)
        self.ext.Nautilus.Menu = lambda: types.SimpleNamespace(append_item=lambda item: None)
        extension = self.ext.RclonefoxExtension.__new__(self.ext.RclonefoxExtension)
        extension.state = self.state([{"root": "/m", "queued": ["Docs/a.txt"]}], live=True)
        extension.state.refresh = lambda: None
        greyed = lambda: {i.name.rsplit("::", 1)[-1] for i in made if not i.sensitive}
        extension._menu(["/m/Other"], "files")
        self.assertEqual(greyed(), {"first", "back", "hold", "release"})
        made.clear()
        extension._menu(["/m/Other", "/m/Docs"], "files")
        self.assertEqual(greyed(), set())

    def test_state_from_an_older_rclonefox(self):
        state = self.state([{"root": "/m/nc", "nextcloud": True}, {"root": "/m/other"}], {"share": "Créer un lien public…"})
        self.assertEqual(state.mounts[0]["actions"], [("share", "Créer un lien public…")])
        self.assertEqual(state.mounts[1]["actions"], [])


class _ShareServer(unittest.TestCase):
    """The Nextcloud server stood in for."""

    def answers(self, *replies):
        asked = []

        def call(url, form=None, headers=None, timeout=20, method=None):
            asked.append((method or ("POST" if form is not None else "GET"), url, form))
            return replies[len(asked) - 1]
        return mock.patch.object(nextcloud, "_call", call), asked

    def nextcloud_share(self, *replies, yes=True):
        patch, asked = self.answers(*replies)
        with patch, mock.patch.object(online.mountlib, "remote_config", return_value=NEXTCLOUD), \
                mock.patch.object(online.mountlib, "reveal", return_value="pw"), \
                mock.patch.object(ctl, "to_clipboard", return_value=False), \
                mock.patch.object(ctl, "notify") as said, \
                mock.patch.object(ctl, "confirm", return_value=True) as confirm:
            status = ctl.share({"Work": (mount("Remote:"), ["Plan.pdf"])}, quiet=True, yes=yes)
        return status, asked, said.call_args.args[0], confirm

    NONE = (200, {"ocs": {"meta": {"status": "ok"}, "data": []}})
    MADE = (200, {"ocs": {"meta": {"status": "ok"}, "data": {"id": "9", "share_type": 3, "permissions": 17,
                                                             "url": "https://c/s/abc", "expiration": "2027-01-05 00:00:00"}}})


class NextcloudShareCalls(_ShareServer):
    """The share requests, with the server stood in for: a refusal never reads as "nothing there"."""

    def test_refused_listing_raises(self):
        refused = (401, {"ocs": {"meta": {"status": "failure", "message": "Unauthorised"}, "data": []}})
        patch, _ = self.answers(refused)
        with patch, self.assertRaises(nextcloud.SignInError):
            nextcloud.shares("https://c", "a", "p", "f")

    def test_rate_limit_is_explained(self):
        patch, _ = self.answers((429, {"ocs": {"meta": {"status": "failure", "message": ""}, "data": []}}))
        with patch, self.assertRaises(nextcloud.SignInError) as e:
            nextcloud.add_share("https://c", "a", "p", "f", nextcloud.LINK, nextcloud.READ)
        self.assertIn("Try again in a few minutes", str(e.exception))

    def test_rules_from_the_capabilities(self):
        caps = {"ocs": {"data": {"capabilities": {"files_sharing": {"public": {
            "password": {"enforced": True}, "expire_date": {"enabled": True, "days": 14, "default_days": 7, "enforced": True}}}}}}}
        patch, _ = self.answers((200, caps))
        with patch:
            self.assertEqual(nextcloud.share_rules("https://c", "a", "p"), {"password": True, "expire_days": 7, "expire_max": 14})
        patch, _ = self.answers((500, None))
        with patch:
            self.assertEqual(nextcloud.share_rules("https://c", "a", "p"), {"password": False, "expire_days": 0, "expire_max": 0})

    def test_listing_refused_makes_no_second_link(self):
        status, asked, said, _ = self.nextcloud_share((401, {"ocs": {"meta": {"message": "Unauthorised"}, "data": []}}))
        self.assertEqual(status, 1)
        self.assertEqual([m for m, _u, _f in asked], ["GET"])
        self.assertIn("Unauthorised", said)

    def test_required_password_makes_no_link_and_says_where_to_go(self):
        caps = (200, {"ocs": {"data": {"capabilities": {"files_sharing": {"public": {"password": {"enforced": True}}}}}}})
        status, asked, said, _ = self.nextcloud_share(self.NONE, caps)
        self.assertEqual(status, 1)
        self.assertNotIn("POST", [m for m, _u, _f in asked])
        self.assertIn("Share options", said)

    def test_expiring_links_are_announced_and_dated(self):
        caps = (200, {"ocs": {"data": {"capabilities": {"files_sharing": {"public": {
            "expire_date": {"enabled": True, "days": 14, "enforced": True}}}}}}})
        status, asked, said, confirm = self.nextcloud_share(self.NONE, caps, self.MADE, yes=False)
        self.assertEqual(status, 0)
        self.assertIn("stops working after 14 days", confirm.call_args.args[1])
        self.assertNotIn("does not expire", confirm.call_args.args[1])
        self.assertEqual(asked[-1][2], {"path": "/Plan.pdf", "shareType": nextcloud.LINK, "permissions": nextcloud.READ})
        self.assertEqual(said, "New public link: https://c/s/abc\nIt stops working on 2027-01-05.")

    def test_existing_link_is_reused_without_a_question(self):
        existing = (200, {"ocs": {"data": [{"id": "3", "share_type": 3, "url": "https://c/s/old", "permissions": 17}]}})
        status, asked, said, confirm = self.nextcloud_share(existing, yes=False)
        self.assertEqual((status, len(asked)), (0, 1))
        confirm.assert_not_called()
        self.assertEqual(said, "Existing public link: https://c/s/old")


class ReviewFixes(_ShareServer):
    def test_an_edit_link_is_not_handed_out_as_a_view_link(self):
        edit_only = (200, {"ocs": {"data": [{"id": "3", "share_type": 3, "url": "https://c/s/edit", "permissions": 31},
                                            {"id": "4", "share_type": 3, "url": "https://c/s/pw", "permissions": 17,
                                             "password": "redacted"}]}})
        caps = (200, {"ocs": {"data": {"capabilities": {"files_sharing": {"public": {}}}}}})
        status, asked, said, confirm = self.nextcloud_share(edit_only, caps, self.MADE, yes=False)
        self.assertEqual(status, 0)
        confirm.assert_called_once()
        self.assertTrue(said.startswith("New public link: https://c/s/abc"))

    def test_menu_leaves_the_server_default_date(self):
        caps = (200, {"ocs": {"data": {"capabilities": {"files_sharing": {"public": {}}}}}})
        _status, asked, _said, _ = self.nextcloud_share(self.NONE, caps, self.MADE)
        self.assertNotIn("expireDate", asked[-1][2])

    def test_no_expiry_is_said_to_the_server(self):
        patch, asked = self.answers(self.MADE)
        with patch:
            nextcloud.add_share("https://c", "a", "p", "f", nextcloud.LINK, nextcloud.READ, expires="")
        self.assertEqual(asked[0][2]["expireDate"], "")

    def test_an_answer_without_a_share_is_a_refusal(self):
        for reply in ((403, {"ocs": {"meta": {"message": "Nope"}, "data": {"id": "1", "url": "x"}}}),
                      (200, {"ocs": {"data": {"id": "", "url": ""}}})):
            patch, _ = self.answers(reply)
            with patch, self.assertRaises(nextcloud.SignInError, msg=reply):
                nextcloud.add_share("https://c", "a", "p", "f", nextcloud.LINK, nextcloud.READ)

    def rclone_link(self, settings):
        asked = []
        with mock.patch.object(online.mountlib, "remote_config", return_value=settings), \
                mock.patch.object(ctl, "confirm", lambda t, text, y: asked.append(text) or True), \
                mock.patch.object(rc, "call", return_value={"url": "https://x/s/1"}), \
                mock.patch.object(ctl, "to_clipboard", return_value=True), \
                mock.patch.object(ctl, "notify") as said:
            ctl.share({"Work": (mount("R:"), ["f.txt"])}, quiet=True)
        return asked[0], said.call_args.args[0]

    def test_rclone_link_is_not_called_new(self):
        _question, said = self.rclone_link({"type": "dropbox"})
        self.assertEqual(said, "Public link copied to the clipboard: https://x/s/1")

    def test_onedrive_question_follows_rclone_settings(self):
        question, _ = self.rclone_link({"type": "onedrive"})
        self.assertIn("without signing in", question)
        question, _ = self.rclone_link({"type": "onedrive", "link_scope": "organization", "link_type": "edit",
                                        "link_password": "x"})
        self.assertNotIn("without signing in", question)
        self.assertIn("in your organization", question)
        self.assertIn("also change it", question)
        self.assertIn("asks for the password", question)

    def test_one_day_is_singular(self):
        caps = (200, {"ocs": {"data": {"capabilities": {"files_sharing": {"public": {
            "expire_date": {"enabled": True, "days": 1, "enforced": True}}}}}}})
        _status, _asked, _said, confirm = self.nextcloud_share(self.NONE, caps, self.MADE, yes=False)
        self.assertIn("after 1 day.", confirm.call_args.args[1])
