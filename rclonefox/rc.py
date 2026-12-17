# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal client for the rclone remote-control HTTP API."""
import base64
import http.client
import json
import socket
import urllib.error
import urllib.request

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

HOLD = 1e9          # expiry (seconds) used to park an item
HELD_ABOVE = 1e8    # anything above this counts as held


class RcError(Exception):
    pass


UNIX = "unix://"     # a mount can listen on a socket file instead of a port: only its owner can reach it


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def _error_text(body, fallback):
    try:
        data = json.loads(body)
    except ValueError:
        return fallback
    return str(data.get("error", fallback)) if isinstance(data, dict) else fallback


def call(mount, path, params=None, timeout=4):
    """Call one rc method. Always returns a dict; anything else raises RcError."""
    body = json.dumps(params or {}).encode()
    headers = {"Content-Type": "application/json"}
    if mount.user:
        token = base64.b64encode(f"{mount.user}:{mount.password or ''}".encode()).decode()
        headers["Authorization"] = "Basic " + token
    try:
        if mount.url.startswith(UNIX):
            conn = _UnixConnection(mount.url[len(UNIX):], timeout)
            try:
                conn.request("POST", "/" + path, body=body, headers=headers)
                resp = conn.getresponse()
                raw, status = resp.read(), resp.status
            finally:
                conn.close()
            if status >= 400:
                raise RcError(_error_text(raw, f"HTTP error {status}"))
        else:
            req = urllib.request.Request(f"{mount.url}/{path}", data=body, headers=headers, method="POST")
            with _opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
        data = json.loads(raw or b"{}")
    except urllib.error.HTTPError as e:
        raise RcError(_error_text(e.read(), str(e))) from None
    except (OSError, ValueError, http.client.HTTPException) as e:
        reason = getattr(e, "reason", e)
        raise RcError("timed out" if "timed out" in str(reason) else str(reason) or type(e).__name__) from None
    if not isinstance(data, dict):
        raise RcError("the answer did not come from rclone")
    return data


def folder_exists(mount, folder, timeout=60):
    """Is the folder on the remote? Asked this way a missing folder is an answer, not an error:
    listing a missing folder makes rclone count (and show) an error of its own."""
    if not folder:
        return True
    try:
        return call(mount, "operations/stat", {"fs": mount.source, "remote": folder,
                                               "opt": {"noModTime": True, "noMimeType": True}},
                    timeout=timeout).get("item") is not None
    except RcError:
        return True         # cannot tell: let the listing speak


def queue(mount, timeout=4):
    """The upload queue, keeping only well-formed items."""
    items = call(mount, "vfs/queue", timeout=timeout).get("queue") or []
    if not isinstance(items, list):
        raise RcError("the answer did not come from rclone")
    return [q for q in items if isinstance(q, dict) and isinstance(q.get("name"), str) and "id" in q
            and isinstance(q.get("expiry"), (int, float))]


def set_expiries(mount, pairs):
    """Apply [(id, expiry)]. Returns (done, skipped); items already uploaded are skipped."""
    done = skipped = 0
    for item_id, expiry in pairs:
        try:
            call(mount, "vfs/queue-set-expiry", {"id": item_id, "expiry": expiry})
            done += 1
        except RcError as e:
            if "not found" not in str(e).lower():
                raise
            skipped += 1
    return done, skipped


def plan(action, queue, selected_ids=()):
    """Work out new expiry times. Lowest expiry uploads first; items already uploading can't move."""
    movable = sorted((q for q in queue if not q.get("uploading")), key=lambda q: q["expiry"])
    order = list(selected_ids)
    selected_ids = set(order)
    sel = [q for q in movable if q["id"] in selected_ids]
    others = [q["expiry"] for q in movable if q["id"] not in selected_ids and q["expiry"] < HELD_ABOVE]
    if action == "order":
        others = [q["expiry"] for q in movable if q["expiry"] < HELD_ABOVE]
    if action == "first":
        base = min(others + [0]) - len(sel) - 1
        return [(q["id"], base + i) for i, q in enumerate(sel)]
    if action == "back":
        base = max(others + [0]) + 1
        return [(q["id"], base + i) for i, q in enumerate(sel)]
    if action == "hold":
        return [(q["id"], HOLD) for q in sel]
    if action == "release":
        return [(q["id"], 0) for q in sel if q["expiry"] >= HELD_ABOVE]
    if action == "order":
        # selected_ids is a sequence: put those files at the front, in exactly that order.
        can_move = {q["id"] for q in movable if q["expiry"] < HELD_ABOVE}    # held files stay held
        ordered = [i for i in order if i in can_move]
        base = min(others + [0]) - len(ordered) - 1
        return [(item_id, base + i) for i, item_id in enumerate(ordered)]
    raise ValueError(action)
