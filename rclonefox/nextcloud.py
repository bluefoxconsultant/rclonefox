# SPDX-License-Identifier: GPL-3.0-or-later
"""Sign in to a Nextcloud server with its browser login flow (Login Flow v2).

The user signs in on the server's own page, through whatever it uses (password,
two-factor, Authentik or another single sign-on), and Nextcloud hands back an
app password for this device. The app password is never logged or shown.
"""
import base64
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from .i18n import tr

USER_AGENT = f"rclonefox ({socket.gethostname()})"     # shown in Nextcloud's list of devices
FLOW_LIFETIME = 20 * 60                                 # Nextcloud keeps a login request for 20 minutes
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


class SignInError(Exception):
    pass


class Cancelled(SignInError):
    pass


def normalise(text):
    """Turn what the user typed into the server's base address."""
    text = text.strip()
    if not text:
        raise ValueError(tr("Enter the address of your Nextcloud server."))
    if "://" not in text:
        text = "https://" + text
    u = urllib.parse.urlsplit(text)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(tr("That does not look like a web address."))
    if u.scheme == "http" and u.hostname not in LOCAL_HOSTS:
        raise ValueError(tr("The address must start with https:// so the password is not sent in the clear."))
    path = u.path.rstrip("/")
    for tail in ("/index.php/login", "/login", "/index.php", "/remote.php/dav", "/remote.php/webdav"):
        if path.endswith(tail):
            path = path[:-len(tail)]
    if "/remote.php/dav/files/" in path:
        path = path.split("/remote.php/dav/files/")[0]
    return f"{u.scheme}://{u.netloc}{path}"


def _same_host(a, b):
    ua, ub = urllib.parse.urlsplit(a), urllib.parse.urlsplit(b)
    return ua.scheme == ub.scheme and ua.netloc.lower() == ub.netloc.lower()


class _Redirected(Exception):
    pass


def _may_follow(old, new):
    """A redirect is followed only within the same server (or from http to https on it)."""
    a, b = urllib.parse.urlsplit(old), urllib.parse.urlsplit(new)
    if (a.hostname or "").lower() != (b.hostname or "").lower():
        return False
    return (a.scheme == b.scheme and a.port == b.port) or (a.scheme == "http" and b.scheme == "https")


class _SameServerOnly(urllib.request.HTTPRedirectHandler):
    # urllib would pass the Authorization header on to whatever address a redirect names
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _may_follow(req.full_url, newurl):
            raise _Redirected(urllib.parse.urlsplit(newurl).netloc or newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameServerOnly())


def _call(url, form=None, headers=None, timeout=20, method=None):
    """POST the form (or GET when there is none; or the method named). Returns (status, parsed JSON or None)."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if form is not None else "GET"),
                                 headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    try:
        with _opener.open(req, timeout=timeout) as resp:
            body, status = resp.read(), resp.status
    except _Redirected as e:
        raise SignInError(tr("The server sent the request on to {0}, so it was not continued. If that is the right server, use its address instead.").format(e)) from None
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except (ValueError, OSError):
            return e.code, None
    except (OSError, ValueError) as e:
        problem = SignInError(tr("Could not reach the server: {0}").format(getattr(e, 'reason', e)))
        problem.transient = isinstance(e, OSError)      # the network, not the server's answer
        raise problem from None
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None


def start(server):
    """Begin a login. Returns (address to open in the browser, poll address, poll token)."""
    status, data = _call(server + "/index.php/login/v2", form={})
    try:
        login, endpoint, token = data["login"], data["poll"]["endpoint"], data["poll"]["token"]
    except (TypeError, KeyError):
        raise SignInError(tr("{0} did not answer like a Nextcloud server (status {1}). Check the address.").format(server, status)) from None
    if not _same_host(server, endpoint) or not _same_host(server, login):
        raise SignInError(tr("The server pointed the sign-in at a different address, so it was not continued."))
    return login, endpoint, token


def poll(endpoint, token):
    """None while the user has not finished; afterwards {"server", "loginName", "appPassword"}."""
    status, data = _call(endpoint, form={"token": token})
    if status == 200 and isinstance(data, dict) and data.get("appPassword") and data.get("loginName"):
        return data
    if status in (404, 200):
        return None
    raise SignInError(tr("The server stopped the sign-in (status {0}).").format(status))


def user_id(server, login, app_password):
    """The account's internal id, which is what the file address needs. Falls back to the login name."""
    token = base64.b64encode(f"{login}:{app_password}".encode()).decode()
    try:
        status, data = _call(server + "/ocs/v2.php/cloud/user?format=json",
                             headers={"Authorization": "Basic " + token, "OCS-APIRequest": "true"})
        uid = data["ocs"]["data"]["id"] if status == 200 else None
    except (SignInError, TypeError, KeyError):
        uid = None
    return str(uid) if uid else login


def dav_url(server, uid):
    return f"{server}/remote.php/dav/files/{urllib.parse.quote(uid, safe='')}"


def sign_in(server, on_url, cancelled, interval=2.0):
    """Run the whole flow. on_url(address) is called once with the page to open.

    Returns {"server", "login", "password", "uid", "url"}; raises SignInError or Cancelled.
    """
    login_url, endpoint, token = start(server)
    if cancelled():
        raise Cancelled(tr("Sign-in cancelled."))
    on_url(login_url)
    deadline = time.monotonic() + FLOW_LIFETIME
    blips = 0
    while True:
        if cancelled():
            raise Cancelled(tr("Sign-in cancelled."))
        if time.monotonic() > deadline:
            raise SignInError(tr("The sign-in was not finished within 20 minutes. Start it again."))
        try:
            result = poll(endpoint, token)
            blips = 0
        except SignInError as e:
            if not getattr(e, "transient", False) or blips >= 5:
                raise
            blips, result = blips + 1, None     # the network dropped for a moment: keep waiting
        if result:
            break
        time.sleep(interval)
    final = result.get("server") or server
    try:
        final = normalise(final)
    except ValueError:
        final = server
    if not _same_host(server, final):
        final = server
    uid = user_id(final, result["loginName"], result["appPassword"])
    return {"server": final, "login": result["loginName"], "password": result["appPassword"],
            "uid": uid, "url": dav_url(final, uid)}


def split_dav_url(url):
    """(server base address, path below the user's files) from a Nextcloud WebDAV address."""
    marker = "/remote.php/dav/files/"
    if marker not in url:
        raise SignInError(tr("This remote does not use a Nextcloud files address."))
    server, rest = url.split(marker, 1)
    sub = rest.split("/", 1)[1] if "/" in rest else ""
    return server, urllib.parse.unquote(sub).strip("/")


_SHARES = "/ocs/v2.php/apps/files_sharing/api/v1/shares"


def _share_headers(login, password):
    token = base64.b64encode(f"{login}:{password}".encode()).decode()
    return {"Authorization": "Basic " + token, "OCS-APIRequest": "true"}


def share_rules(server, login, password):
    """What the administrator requires of public links, from the server's capabilities:
    {"password": required, "expire_days": default life in days (0: none), "expire_max": longest life allowed (0: any)}.
    When the server does not say, nothing is assumed: it still refuses what it does not allow."""
    rules = {"password": False, "expire_days": 0, "expire_max": 0}
    try:
        status, data = _call(server + "/ocs/v2.php/cloud/capabilities?format=json", headers=_share_headers(login, password))
        public = data["ocs"]["data"]["capabilities"]["files_sharing"]["public"]
    except (SignInError, TypeError, KeyError, AttributeError):
        return rules
    secret = public.get("password") if isinstance(public, dict) else None
    life = public.get("expire_date") if isinstance(public, dict) else None
    rules["password"] = isinstance(secret, dict) and bool(secret.get("enforced"))
    if isinstance(life, dict) and life.get("enabled"):
        try:
            longest = max(int(life.get("days") or 0), 0)
            rules["expire_days"] = max(int(life.get("default_days") or longest), 0)
        except (TypeError, ValueError):
            longest = 0
        if life.get("enforced") and longest:
            rules["expire_max"] = longest
            rules["expire_days"] = min(rules["expire_days"] or longest, longest)
    return rules


# ------------------------------------------------- one item: its id, its shares
DAV_NS = "DAV:"
OC_NS = "http://owncloud.org/ns"
_PROPFIND = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
             b'<d:prop><oc:fileid/></d:prop></d:propfind>')


def item_dav_url(dav_root, path):
    """WebDAV address of an item. dav_root: the remote's url; path: below it, with "/" between names."""
    names = [urllib.parse.quote(n, safe="") for n in path.split("/") if n]
    return "/".join([dav_root.rstrip("/")] + names)


def file_id(dav_root, login, password, path):
    """Nextcloud's internal number for a file or folder (what its internal link is made of)."""
    req = urllib.request.Request(item_dav_url(dav_root, path), data=_PROPFIND, method="PROPFIND",
                                 headers={"User-Agent": USER_AGENT, "Depth": "0",
                                          "Content-Type": "application/xml; charset=utf-8",
                                          **_share_headers(login, password)})
    try:
        with _opener.open(req, timeout=20) as resp:
            body = resp.read(1 << 20)
    except _Redirected as e:
        raise SignInError(tr("The server sent the request on to {0}, so it was not continued. If that is the right server, use its address instead.").format(e)) from None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SignInError(tr("Nextcloud does not have this item yet. Wait until it has finished uploading.")) from None
        raise SignInError(tr("The server refused (status {0}).").format(e.code)) from None
    except (OSError, ValueError) as e:
        raise SignInError(tr("Could not reach the server: {0}").format(getattr(e, 'reason', e))) from None
    try:
        found = ET.fromstring(body).find(f".//{{{OC_NS}}}fileid")
    except ET.ParseError:
        found = None
    if found is None or not (found.text or "").strip().isdigit():
        raise SignInError(tr("The server did not say which file this is."))
    return found.text.strip()


def internal_link(server, fileid):
    """The address Nextcloud itself gives as "internal link": it opens only for people who have access."""
    return f"{server}/index.php/f/{fileid}"


# Permission bits of a Nextcloud share
READ, UPDATE, CREATE, DELETE, SHARE = 1, 2, 4, 8, 16
LINK, USER, GROUP = 3, 0, 1


def _ocs_error(data, status, fallback):
    if status == 429:       # Nextcloud limits how many shares one user makes in a few minutes
        return SignInError(tr("Nextcloud is limiting how many shares can be made in a short time. Try again in a few minutes."))
    try:
        message = data["ocs"]["meta"]["message"]
    except (TypeError, KeyError):
        message = ""
    return SignInError(str(message) if message else fallback.format(status))


def _share(raw):
    """The parts of a share the dialog shows, from the server's answer."""
    kind = int(raw.get("share_type", -1))
    expiration = str(raw.get("expiration") or "")[:10]
    return {"id": str(raw.get("id", "")), "type": kind,
            "with": str(raw.get("share_with_displayname") or raw.get("share_with") or ""),
            "label": str(raw.get("label") or ""), "permissions": int(raw.get("permissions") or 0),
            "expires": expiration, "url": str(raw.get("url") or ""), "folder": raw.get("item_type") == "folder",
            # a link with a password carries it (hashed) in share_with, or says so in "password"
            "protected": kind == LINK and bool(raw.get("password") or raw.get("share_with"))}


def shares(server, login, password, path):
    """Every share of this one item made by this account (links, people, groups)."""
    path = "/" + path.strip("/")
    status, data = _call(server + _SHARES + "?format=json&reshares=false&path=" + urllib.parse.quote(path),
                         headers=_share_headers(login, password))
    if status == 404:       # the path itself is unknown; an item without shares gets an empty list
        raise SignInError(tr("Nextcloud does not have this item yet. Wait until it has finished uploading."))
    if status != 200:       # a refusal also comes with an empty list: it must not read as "not shared"
        raise _ocs_error(data, status, tr("The server refused (status {0})."))
    try:
        return [_share(s) for s in data["ocs"]["data"] if isinstance(s, dict)]
    except (TypeError, KeyError, ValueError):
        raise _ocs_error(data, status, tr("The server did not list the shares (status {0}).")) from None


def add_share(server, login, password, path, kind, permissions, share_with="", link_password="", expires=None):
    """Share with a link, a person or a group. Returns the new share.
    expires: "YYYY-MM-DD"; "" for none, which must be said, or the server puts its default date;
    None leaves the server's default."""
    form = {"path": "/" + path.strip("/"), "shareType": kind, "permissions": permissions}
    if share_with:
        form["shareWith"] = share_with
    if link_password:
        form["password"] = link_password
    if expires is not None:
        form["expireDate"] = expires
    status, data = _call(server + _SHARES + "?format=json", form=form, headers=_share_headers(login, password))
    try:
        share = _share(data["ocs"]["data"]) if status == 200 else None
    except (TypeError, KeyError, ValueError, AttributeError):
        share = None
    if not share or not share["id"] or (kind == LINK and not share["url"]):
        raise _ocs_error(data, status, tr("The server refused to share it (status {0})."))
    return share


def change_share(server, login, app_password, share_id, **changes):
    """Change permissions, password ("" removes it) or expireDate ("" removes it), one at a time:
    older servers take a single change per request."""
    for name, value in changes.items():
        status, data = _call(server + _SHARES + "/" + urllib.parse.quote(share_id, safe="") + "?format=json",
                             form={name: value}, method="PUT", headers=_share_headers(login, app_password))
        meta = data.get("ocs") if isinstance(data, dict) else None
        meta = meta.get("meta") if isinstance(meta, dict) else None
        if status >= 400 or not isinstance(meta, dict) or meta.get("status") == "failure":
            raise _ocs_error(data, status, tr("The server refused the change (status {0})."))


def remove_share(server, login, password, share_id):
    status, data = _call(server + _SHARES + "/" + urllib.parse.quote(share_id, safe="") + "?format=json",
                         method="DELETE", headers=_share_headers(login, password))
    if status >= 400:
        raise _ocs_error(data, status, tr("The server refused to remove the share (status {0})."))


def find_people(server, login, password, text, folder):
    """People and groups this account may share with, for what was typed: [(label, kind, id)]."""
    query = urllib.parse.urlencode({"format": "json", "search": text, "itemType": "folder" if folder else "file",
                                    "perPage": 20, "lookup": "false"})
    status, data = _call(server + "/ocs/v2.php/apps/files_sharing/api/v1/sharees?" + query,
                         headers=_share_headers(login, password))
    found = []
    try:
        result = data["ocs"]["data"]
        for bucket in (result.get("exact") or {}, result):
            for key in ("users", "groups"):
                for entry in bucket.get(key) or []:
                    value = entry.get("value") or {}
                    kind, who = int(value.get("shareType", -1)), str(value.get("shareWith") or "")
                    if kind in (USER, GROUP) and who and (kind, who) not in [(k, w) for _, k, w in found]:
                        found.append((str(entry.get("label") or who), kind, who))
    except (TypeError, KeyError, ValueError, AttributeError):
        raise _ocs_error(data, status, tr("The server did not search (status {0}).")) from None
    return found
