# SPDX-License-Identifier: GPL-3.0-or-later
"""What the storage service behind a mount offers for one file or folder, beyond the mount itself:
opening it on the service's website, its internal link, a public link, share options.

Nextcloud is asked directly with the account's app password. Google Drive and OneDrive are asked
through the mount's rclone (which knows the item's id); OneDrive's web address also needs one call
to Microsoft Graph with the sign-in rclone keeps. Public links on other services come from rclone.
"""
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .i18n import tr
from . import mounts as mountlib, nextcloud, rc

OPEN, COPY, SHARE, OPTIONS = "open-online", "copy-link", "share", "share-options"
ACTIONS = (OPEN, COPY, SHARE, OPTIONS)


@dataclass(frozen=True)
class Service:
    key: str            # nextcloud, drive, onedrive, or the rclone type of a service that only makes links
    name: str           # shown in menus: "Open in {name}"
    actions: tuple
    link_expires: str = ""      # rclone's links on this service stop working after this long ("" = until removed)
    folder_links: bool = True   # can it make a public link to a folder?
    link_scope: str = "anonymous"   # who can open rclone's links (OneDrive's link_scope setting)
    link_edit: bool = False         # rclone's links let people change the item (OneDrive's link_type = edit)
    link_password: bool = False     # rclone's links ask for a password set in its settings


_LINKS_ONLY = {"dropbox": "Dropbox", "box": "Box", "pcloud": "pCloud"}
SIGNED_LINK_LIFE = "7d"       # the longest an S3 signed address may live


def service_of(settings):
    """The service of a remote, from its rclone settings, or None when it offers nothing more."""
    kind = settings.get("type", "")
    if mountlib.is_nextcloud(settings):
        return Service("nextcloud", "ownCloud" if settings.get("vendor") == "owncloud" else "Nextcloud",
                       (OPEN, COPY, SHARE, OPTIONS))
    if kind == "drive":
        return Service("drive", "Google Drive", (OPEN, COPY, SHARE))
    if kind == "onedrive":       # rclone makes its links as the remote's settings say
        return Service("onedrive", "OneDrive", (OPEN, COPY, SHARE), link_scope=settings.get("link_scope") or "anonymous",
                       link_edit=settings.get("link_type") == "edit", link_password=bool(settings.get("link_password")))
    if kind in _LINKS_ONLY:
        return Service(kind, _LINKS_ONLY[kind], (SHARE,))
    if kind == "s3":
        return Service("s3", "S3", (SHARE,), link_expires=SIGNED_LINK_LIFE, folder_links=False)
    return None


def labels(service):
    """[(action, menu text)] for the file manager menus, in the interface language."""
    text = {OPEN: tr("Open in {0}").format(service.name), COPY: tr("Copy internal link"),
            SHARE: tr("Create public link") + "…", OPTIONS: tr("Share options") + "…"}
    return [(a, text[a]) for a in service.actions]


class OnlineError(Exception):
    pass


def _remote_path(mount, rel):
    """(remote name, path below the remote's root) of an item of a mount."""
    remote, _, sub = (mount.source or "").partition(":")
    return remote, "/".join(p for p in (sub.strip("/"), rel.strip("/")) if p)


def _item(mount, path):
    """rclone's listing entry for the item (with its id on services that have ids). path is below the
    remote's root, not the mount's: rclone gives no id for the top of what it was asked about, and
    the mount may be a folder of the remote."""
    remote, _path = _remote_path(mount, "")
    try:
        item = rc.call(mount, "operations/stat", {"fs": remote + ":", "remote": path,
                                                  "opt": {"noModTime": True, "noMimeType": True}},
                       timeout=60).get("item")
    except rc.RcError as e:
        raise OnlineError(tr("{0} could not look it up: {1}").format(mount.name, e)) from None
    if not isinstance(item, dict):
        raise OnlineError(tr("{0} does not have this item yet. Wait until it has finished uploading.").format(mount.name))
    return item


# ------------------------------------------------------------- Nextcloud
def _nextcloud(settings):
    server, _base = nextcloud.split_dav_url(settings["url"])
    return server, settings.get("user", ""), mountlib.reveal(settings["pass"])


def nextcloud_account(mount, rel):
    """(server, login, app password, path below the user's files) for an item of a Nextcloud mount."""
    remote, path = _remote_path(mount, rel)
    settings = mountlib.remote_config(remote)
    if not mountlib.is_nextcloud(settings):
        raise OnlineError(tr("{0} is not a Nextcloud account.").format(mount.name))
    server, base = nextcloud.split_dav_url(settings["url"])
    _server, login, password = _nextcloud(settings)
    return server, login, password, "/".join(p for p in (base, path) if p)


def _nextcloud_link(settings, path):
    server, login, password = _nextcloud(settings)
    return nextcloud.internal_link(server, nextcloud.file_id(settings["url"], login, password, path))


# ---------------------------------------------------------- Google Drive
def _drive_link(settings, mount, rel, path):
    if not path:        # the top of the remote: rclone gives no id for it
        for key in ("root_folder_id", "team_drive"):     # rclone's own order when both are set
            if settings.get(key):
                return "https://drive.google.com/drive/folders/" + urllib.parse.quote(settings[key], safe="")
        return "https://drive.google.com/drive/my-drive"
    item = _item(mount, path)
    # a shortcut's id is "target<TAB>shortcut": the page is the target's
    item_id = str(item.get("ID") or "").split("\t", 1)[0]
    if not item_id:
        raise OnlineError(tr("Google Drive did not give the id of this item."))
    quoted = urllib.parse.quote(item_id, safe="")
    if item.get("IsDir"):
        return "https://drive.google.com/drive/folders/" + quoted
    return f"https://drive.google.com/file/d/{quoted}/view"


# --------------------------------------------------------------- OneDrive
GRAPH = {"global": "https://graph.microsoft.com", "us": "https://graph.microsoft.us",
         "de": "https://graph.microsoft.de", "cn": "https://microsoftgraph.chinacloudapi.cn"}
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would pass the sign-in on to whatever address a redirect names
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OnlineError(tr("OneDrive sent the request on to another address, so it was not continued."))


_graph_opener = urllib.request.build_opener(urllib.request.ProxyHandler(), _NoRedirect())


def _when(text):
    """Seconds since the epoch for a time as rclone writes it (Go: up to nine decimals), or None."""
    from datetime import datetime
    text = re.sub(r"(\.\d{6})\d+", r"\1", text.strip()).replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


def _access_token(settings):
    """The OneDrive sign-in rclone keeps, while it is still valid. rclone renews it as the mount
    works, and the lookup just made through the mount renews it if it had run out."""
    try:
        token = json.loads(settings.get("token") or "{}")
        access = str(token["access_token"])
    except (ValueError, KeyError, TypeError):
        raise OnlineError(tr("rclone has no OneDrive sign-in for {0}.").format(settings.get("_name", "this remote"))) from None
    ends = _when(str(token.get("expiry") or ""))
    if ends is not None and ends < time.time() + 30:
        raise OnlineError(tr("The OneDrive sign-in has run out. Open a file on the mount, then try again."))
    return access


def _onedrive_link(settings, mount, rel, path):
    remote = settings.get("_name", "")
    if settings.get("tenant_url"):
        raise OnlineError(tr("OneDrive accounts set up with a tenant address are not supported for this yet."))
    graph = GRAPH.get(settings.get("region") or "global")
    if not graph:
        raise OnlineError(tr("Unknown OneDrive region: {0}").format(settings.get("region")))
    drive = settings.get("drive_id", "")
    if path:
        item_id = str(_item(mount, path).get("ID") or "")
        if "#" in item_id:                  # rclone writes "drive#item" for items of other drives too
            drive, item_id = item_id.split("#", 1)
        if not item_id:
            raise OnlineError(tr("OneDrive did not give the id of this item."))
        where = "items/" + urllib.parse.quote(item_id, safe="")
    else:
        _item(mount, "")        # one request through rclone, which renews the sign-in if it has run out
        root = settings.get("root_folder_id", "")
        where = "items/" + urllib.parse.quote(root, safe="") if root else "root"
    if remote:
        settings = {**mountlib.remote_config(remote), "_name": remote}     # the sign-in as rclone has it now
    if not drive:
        raise OnlineError(tr("rclone does not know which OneDrive this is (no drive_id)."))
    url = f"{graph}/v1.0/drives/{urllib.parse.quote(drive, safe='')}/{where}?$select=webUrl"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _access_token(settings),
                                               "Accept": "application/json"})
    try:
        with _graph_opener.open(req, timeout=30) as resp:
            data = json.loads(resp.read(1 << 20))
    except urllib.error.HTTPError as e:
        raise OnlineError(tr("OneDrive refused (status {0}).").format(e.code)) from None
    except (OSError, ValueError) as e:
        raise OnlineError(tr("Could not reach OneDrive: {0}").format(getattr(e, 'reason', e))) from None
    web = data.get("webUrl") if isinstance(data, dict) else None
    if not isinstance(web, str) or not web.startswith("https://"):
        raise OnlineError(tr("OneDrive did not give the web address of this item."))
    return web


# --------------------------------------------------------------- together
def web_link(mount, rel):
    """The item's page on the service's website, which opens for people who already have access."""
    remote, path = _remote_path(mount, rel)
    settings = mountlib.remote_config(remote)
    settings.setdefault("_name", remote)
    service = service_of(settings)
    try:
        if service is None or COPY not in service.actions:
            raise OnlineError(tr("{0} has no web page for its files.").format(mount.name))
        if service.key == "nextcloud":
            return _nextcloud_link(settings, path)
        if service.key == "drive":
            return _drive_link(settings, mount, rel, path)
        return _onedrive_link(settings, mount, rel, path)
    except (nextcloud.SignInError, RuntimeError, KeyError, subprocess.SubprocessError) as e:
        raise OnlineError(str(e)) from None


def public_link(mount, rel, service):
    """Ask rclone for a public link (services other than Nextcloud). It may give back one that exists."""
    params = {"fs": mount.source, "remote": rel}
    if service.link_expires:
        params["expire"] = service.link_expires
    try:
        url = rc.call(mount, "operations/publiclink", params, timeout=60).get("url")
    except rc.RcError as e:
        raise OnlineError(str(e)) from None
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        raise OnlineError(tr("{0} did not give a link.").format(service.name))
    return url


def service_of_mount(mount):
    remote, _path = _remote_path(mount, "")
    return service_of(mountlib.remote_config(remote)) if remote else None


def open_in_browser(url):
    """Open a web address with the desktop's browser. False when nothing could open it."""
    import shutil
    import subprocess
    opener = shutil.which("xdg-open")
    if opener:
        try:
            subprocess.Popen([opener, url], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    import webbrowser
    return webbrowser.open(url)


def is_folder(mount, rel):
    return os.path.isdir(os.path.join(mount.mountpoint, rel))
