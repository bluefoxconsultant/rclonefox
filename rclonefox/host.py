# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the programs rclonefox drives (rclone, systemctl, journalctl, the OpenSSH tools) on the host.

Installed normally, that is a plain subprocess. As a Flatpak, rclonefox sits in a sandbox while the
mounts are services of the user's session outside it, so each command is passed out with
"flatpak-spawn --host". Folders that belong to the host (systemd units, rclone's cache) are named
by their real path: inside the sandbox XDG_CONFIG_HOME and XDG_CACHE_HOME point at the app's own.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

IN_FLATPAK = os.path.exists("/.flatpak-info")
FLATPAK_ID = os.environ.get("FLATPAK_ID", "") if IN_FLATPAK else ""
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# reads NAME=value lines from stdin into the environment, then runs the command with no input
_WITH_ENV = 'while IFS= read -r line; do export "$line"; done; exec "$@" </dev/null'
_found = {}


def argv(command, watch_bus=True):
    """The command as it has to be started from here.

    In the sandbox the command is ended when rclonefox ends; watch_bus=False lets it live on
    (wl-copy stays behind to hold the clipboard after a short-lived command has quit).
    """
    if not IN_FLATPAK:
        return list(command)
    return ["flatpak-spawn", "--host", *(["--watch-bus"] if watch_bus else []), *command]


def _env_lines(extra_env):
    lines = []
    for name, value in extra_env.items():
        value = str(value)
        if not _ENV_NAME.match(name) or "\n" in value or "\r" in value or "\0" in value:
            raise RuntimeError("That value cannot be passed to the program (line break or odd name).")
        lines.append(f"{name}={value}")
    return "\n".join(lines) + "\n"


def run(command, *, extra_env=None, watch_bus=True, **kwargs):
    """subprocess.run on the host. extra_env adds variables for that one command.

    In the sandbox the variables travel through the command's input, not through
    "flatpak-spawn --env=…": a command line can be read by other programs, and they may hold secrets.
    """
    kwargs.setdefault("capture_output", True)
    if extra_env and IN_FLATPAK:
        data = _env_lines(extra_env)
        kwargs.pop("stdin", None)
        kwargs["input"] = data if kwargs.get("text") else data.encode()
        return subprocess.run(argv(["sh", "-c", _WITH_ENV, "sh", *command], watch_bus), **kwargs)
    if extra_env:
        kwargs["env"] = {**os.environ, **{k: str(v) for k, v in extra_env.items()}}
    return subprocess.run(argv(command, watch_bus), **kwargs)


def popen(command, **kwargs):
    return subprocess.Popen(argv(command), **kwargs)


def which(name):
    """Full path of a program on the host, or None."""
    if not IN_FLATPAK:
        return shutil.which(name)
    if name not in _found:
        try:
            p = run(["sh", "-c", 'command -v -- "$1"', "sh", name], text=True, timeout=15, stdin=subprocess.DEVNULL)
            path = p.stdout.strip().splitlines()[-1] if p.returncode == 0 and p.stdout.strip() else ""
        except (OSError, subprocess.SubprocessError):
            return None             # not remembered: the host may answer next time
        _found[name] = path if path.startswith("/") else None
    return _found[name]


def _xdg(variable, fallback):
    value = os.environ.get(("HOST_" if IN_FLATPAK else "") + variable)
    if IN_FLATPAK and not value:
        return Path.home() / fallback           # the sandbox's own variable names the app's private folder
    return Path(value or os.environ.get(variable) or Path.home() / fallback)


def config_home():
    """The host's ~/.config: where systemd keeps the user's units."""
    return _xdg("XDG_CONFIG_HOME", ".config")


def cache_home():
    """The host's ~/.cache: where rclone keeps its VFS cache."""
    return _xdg("XDG_CACHE_HOME", ".cache")


def shared_runtime_dir():
    """A folder for sockets that both this program and programs on the host can open, or None outside the sandbox."""
    if not IN_FLATPAK or not FLATPAK_ID:
        return None
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return os.path.join(base, "app", FLATPAK_ID)


def open_files(pid):
    """Paths a host process has open, or None. The sandbox cannot read the host's /proc itself."""
    folder = f"/proc/{int(pid)}/fd"
    if not IN_FLATPAK:
        paths = set()
        for fd in os.listdir(folder):
            try:
                paths.add(os.readlink(os.path.join(folder, fd)))
            except OSError:
                pass
        return paths
    p = run(["find", folder, "-maxdepth", "1", "-type", "l", "-printf", "%l\\0"], timeout=30, stdin=subprocess.DEVNULL)
    if p.returncode != 0 and not p.stdout:
        return None
    return {os.fsdecode(name) for name in p.stdout.split(b"\0") if name}
