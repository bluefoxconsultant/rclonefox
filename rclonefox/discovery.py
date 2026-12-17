# SPDX-License-Identifier: GPL-3.0-or-later
"""Find rclone mounts that expose remote control, from systemd user units."""
import os
import re
import shlex
from dataclasses import dataclass, replace
from pathlib import Path

from . import host


SOCKET_DIR = "rclonefox"


@dataclass(frozen=True)
class Mount:
    name: str
    url: str
    unit: str | None = None
    mountpoint: str | None = None
    user: str | None = None
    password: str | None = None
    source: str | None = None      # what is mounted, e.g. "Remote:" or "Remote:/sub/path"


def _flag(tokens, name):
    """Value of --name VALUE or --name=VALUE, else None."""
    for i, tok in enumerate(tokens):
        if tok == name and i + 1 < len(tokens):
            return tokens[i + 1]
        if tok.startswith(name + "="):
            return tok.split("=", 1)[1]
    return None


def _expand(token):
    """A word of a unit file as the service will see it: %h, %t and the doubled %% and $$."""
    known = {"h": str(Path.home()), "t": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "%": "%"}
    return re.sub(r"%([ht%])", lambda m: known[m.group(1)], token).replace("$$", "$")


def rc_url(addr):
    """Address rclonefox calls for a mount's --rc-addr value (a port, or a socket file)."""
    addr = addr or "127.0.0.1:5572"
    if addr.startswith("unix://"):
        return addr
    if addr.startswith("/"):
        return "unix://" + addr
    if addr.startswith(":"):
        addr = "127.0.0.1" + addr
    return (addr if "://" in addr else "http://" + addr).rstrip("/")


def parse_unit(path):
    try:
        text = Path(path).read_text()
    except OSError:
        return None
    text = re.sub(r"\\\n\s*", " ", text)
    for line in text.splitlines():
        if not line.startswith("ExecStart="):
            continue
        try:
            tokens = shlex.split(line.split("=", 1)[1].lstrip("-@+!"))
        except ValueError:
            continue
        if not tokens or os.path.basename(tokens[0]) != "rclone" or "mount" not in tokens[1:3]:
            continue
        if "--rc" not in tokens and not any(t.startswith("--rc-addr") for t in tokens):
            return None
        tokens = [_expand(t) for t in tokens]
        after = tokens[tokens.index("mount") + 1:]
        positional = []
        for tok in after:
            if tok.startswith("-"):
                break
            positional.append(tok)
        unit = Path(path).name
        remote = positional[0] if positional else unit
        name = remote.split(":", 1)[0] or unit.removesuffix(".service")
        return Mount(
            name=name,
            url=rc_url(_flag(tokens, "--rc-addr")),
            unit=unit,
            mountpoint=positional[1] if len(positional) > 1 else None,
            source=remote if positional else None,
            user=_flag(tokens, "--rc-user"),
            password=_flag(tokens, "--rc-pass"),
        )
    return None


def reachable(mount):
    """False for a mount the Flatpak build cannot call: its socket lies outside the one folder shared with it."""
    if not host.IN_FLATPAK or not str(mount.url).startswith("unix://"):
        return True
    shared = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", SOCKET_DIR) + os.sep
    return os.path.normpath(mount.url[len("unix://"):]).startswith(shared)


def discover(cfg):
    mounts = {}
    unit_dir = host.config_home() / "systemd" / "user"
    for path in sorted(unit_dir.glob("*.service")):
        m = parse_unit(path)
        if m:
            mounts[m.url] = m
    for ep in cfg.get("endpoints", []):
        try:
            if not isinstance(ep["name"], str) or not ep["name"]:
                continue
            m = Mount(name=ep["name"], url=rc_url(ep["url"]), unit=ep.get("unit"),
                      mountpoint=ep.get("mountpoint"), user=ep.get("user"), password=ep.get("password"),
                      source=ep.get("source"))
        except (KeyError, AttributeError, TypeError):
            continue
        mounts[m.url] = m
    # Two mounts of one remote (different folders) share its name: tell them apart by where they are mounted.
    names = [m.name.lower() for m in mounts.values()]
    out, used = [], set()
    for m in mounts.values():
        name = m.name
        if names.count(name.lower()) > 1:
            name = f"{m.name} ({os.path.basename(m.mountpoint or '') or (m.unit or m.url).removesuffix('.service')})"
        n = 2
        while name.lower() in used:
            name, n = f"{m.name} ({n})", n + 1
        used.add(name.lower())
        out.append(m if name == m.name else replace(m, name=name))
    return sorted(out, key=lambda m: m.name.lower())
