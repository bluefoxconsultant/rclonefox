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


def _call(url, form=None, headers=None, timeout=20):
    """POST the form (or GET when there is none). Returns (status, parsed JSON or None)."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if form is not None else "GET",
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


def existing_share(server, login, password, path):
    """Address of the public link a file or folder already has, or None. path is relative to the user's files."""
    path = "/" + path.strip("/")
    status, data = _call(server + _SHARES + "?format=json&reshares=false&path=" + urllib.parse.quote(path),
                         headers=_share_headers(login, password))
    try:
        for share in data["ocs"]["data"]:
            if share.get("share_type") == 3 and share.get("url"):
                return str(share["url"])
    except (TypeError, KeyError, AttributeError):
        pass
    return None


def create_share(server, login, password, path):
    """Make a file or folder public (read only) and return the link's address."""
    path = "/" + path.strip("/")
    status, data = _call(server + _SHARES + "?format=json", form={"path": path, "shareType": 3, "permissions": 1},
                         headers=_share_headers(login, password))
    try:
        return str(data["ocs"]["data"]["url"])
    except (TypeError, KeyError):
        message = ""
        try:
            message = data["ocs"]["meta"]["message"]
        except (TypeError, KeyError):
            pass
        raise SignInError(message or tr("The server refused to create a link (status {0}).").format(status)) from None
