# SPDX-License-Identifier: GPL-3.0-or-later
"""Create, edit and remove rclone mount services (systemd user units)."""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import host
from .discovery import SOCKET_DIR     # in the runtime folder; the Flatpak build is given this folder and nothing else there
from .i18n import tr
from .util import private_dir, runtime_dir, write_private

UNIT_DIR = host.config_home() / "systemd" / "user"
MOUNT_ROOT = "rclone_mounts"

DEFAULT_FLAGS = """--vfs-cache-mode full
--vfs-cache-max-age 1000h
--vfs-cache-max-size 50G
--dir-cache-time 1000h
--attr-timeout 1m
--vfs-fast-fingerprint
--buffer-size 8M
--vfs-read-ahead 0
--vfs-read-chunk-size 4M
--vfs-write-back 10s
--vfs-disk-space-total-size 1P
--no-modtime
--no-checksum
--low-level-retries 20
--umask 077
--daemon-timeout=5m
--allow-non-empty""".splitlines()

_EXEC = re.compile(r"^ExecStart=(?:.*\\\n)*.*$", re.M)


def systemctl(*args, check=True):
    p = host.run(["systemctl", "--user", *args], text=True, timeout=180, stdin=subprocess.DEVNULL)
    if check and p.returncode:
        raise RuntimeError(p.stderr.strip() or f"systemctl {' '.join(args)} failed")
    return p


def list_remotes():
    """{remote name: backend type} from rclone's own config."""
    try:
        p = host.run(["rclone", "listremotes", "--long"], text=True, timeout=30,
                     stdin=subprocess.DEVNULL)       # no terminal: a protected config fails at once
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(tr("rclone listremotes failed") + f" ({e})") from None
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or tr("rclone listremotes failed"))
    remotes = {}
    for line in p.stdout.splitlines():
        name, _, kind = line.partition(":")
        if name.strip():
            remotes[name.strip()] = (kind.split() or [""])[0]     # newer rclone adds the description after the type
    return remotes


def remote_config(name):
    """A remote's settings as rclone stores them (passwords stay obscured).

    Read from "rclone config dump": "config show" replaces passwords with a placeholder.
    """
    import json
    p = host.run(["rclone", "config", "dump"], text=True, timeout=30, stdin=subprocess.DEVNULL)
    try:
        settings = json.loads(p.stdout).get(name)
    except (ValueError, AttributeError):
        settings = None
    return {str(k): str(v) for k, v in settings.items()} if isinstance(settings, dict) else {}


def is_nextcloud(settings):
    return (settings.get("type") == "webdav" and settings.get("vendor") in ("nextcloud", "owncloud")
            and "/remote.php/dav/files/" in settings.get("url", ""))


_OBSCURE_KEY = "9c935b48730a554d6bfd7c63c886a92bd390198eb8128afbf4de162b8b95f638"    # rclone's own, public


def reveal(obscured):
    """The password behind rclone's obscured form.

    "rclone reveal" only takes it as an argument, where other users of the machine can read it
    from the process list, so the same decoding is done here with the text sent through a pipe.
    """
    import base64
    try:
        raw = base64.urlsafe_b64decode(obscured + "=" * (-len(obscured) % 4))
    except ValueError:
        raw = b""
    if len(raw) < 16 or not host.which("openssl"):
        raise RuntimeError(tr("The stored password could not be read") + ("" if raw else tr(" (openssl is needed)")))
    p = host.run(["openssl", "enc", "-d", "-aes-256-ctr", "-K", _OBSCURE_KEY, "-iv", raw[:16].hex()],
                 input=raw[16:], timeout=30)
    if p.returncode:
        raise RuntimeError(tr("The stored password could not be read"))
    return p.stdout.decode(errors="replace")


REMOTE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+@-]*$")


def check_remote_name(name, existing=()):
    """Raise ValueError unless name is usable for a new remote."""
    if not REMOTE_NAME.match(name):
        raise ValueError(tr("Use letters, digits and . _ - + @ for the name, without spaces, starting with a letter or digit."))
    if name.lower() in {e.lower() for e in existing}:
        raise ValueError(tr("A remote called {0} already exists.").format(name))


def create_remote(name, kind, params, rc_mounts=()):
    """Add a remote to rclone's configuration. Passwords in params are plain and get obscured.

    The password never appears on a command line (other users could read it there): it goes
    through a running mount's remote control, or through a short-lived rclone started for the purpose.
    """
    from . import rc
    from .discovery import Mount
    request = {"name": name, "type": kind, "parameters": params, "opt": {"obscure": True, "nonInteractive": True}}
    # only a socket in this user's runtime folder is known to be the mount itself; a TCP port could be anyone
    for mount in [m for m in rc_mounts if str(m.url).startswith("unix://")]:
        try:
            rc.call(mount, "config/create", request, timeout=20)
        except rc.RcError:
            _drop_partial(name)
            continue
        if name in list_remotes():
            return
    problem = ""
    with tempfile.TemporaryDirectory(prefix="rclonefox-", dir=runtime_dir()) as folder:    # private folder
        sock = os.path.join(folder, "rc.sock")
        helper = host.popen(["rclone", "rcd", "--rc-addr", "unix://" + sock, "--rc-no-auth"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 15
            while not os.path.exists(sock) and helper.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
            try:
                rc.call(Mount(name="", url="unix://" + sock), "config/create", request, timeout=30)
            except rc.RcError as e:
                problem = str(e)
        finally:
            helper.terminate()
            try:
                helper.wait(10)
            except subprocess.TimeoutExpired:
                helper.kill()
    if problem:
        _drop_partial(name)         # rclone can leave a half-written section behind
        raise RuntimeError(problem)
    if name not in list_remotes():
        raise RuntimeError(tr("rclone could not save the new remote"))


def _drop_partial(name):
    """Remove what a failed attempt left of a new remote (the callers checked that the name was free)."""
    try:
        if name in list_remotes():
            host.run(["rclone", "config", "delete", name], timeout=30, stdin=subprocess.DEVNULL)
    except (RuntimeError, OSError, subprocess.SubprocessError):
        pass


def obscure(password):
    """A password in the form rclone keeps in its configuration. It goes in on stdin, never on a command line."""
    p = host.run(["rclone", "obscure", "-"], input=password, text=True, timeout=20)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "rclone obscure failed")
    return p.stdout.strip()


def test_remote(kind, params, folder="", secrets=(), timeout=40):
    """Try to list a storage that is not saved yet. Returns "" when it answers, else rclone's message.

    The settings are handed to rclone in its environment, which other users cannot read, and no
    configuration file is touched.
    """
    env = {}
    for key, value in params.items():
        if key in secrets:
            value = obscure(value)
        env[f"RCLONE_{kind}_{key}".upper()] = str(value)
    env["RCLONE_CONFIG"] = os.devnull
    try:
        p = host.run(["rclone", "lsd", f":{kind}:{folder.strip()}", "--max-depth", "1", "--retries", "1",
                      "--low-level-retries", "1", "--contimeout", "10s", "--timeout", "20s"],
                     extra_env=env, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return tr("The storage did not answer within {0} seconds.").format(timeout)
    if p.returncode == 0:
        return ""
    lines = [line for line in p.stderr.strip().splitlines() if "Config file" not in line and "NOTICE" not in line]
    last = lines[-1] if lines else p.stderr.strip() or tr("rclone could not reach the storage")
    return re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (ERROR|CRITICAL)\s*: ", "", last)[:600]


# ---- SFTP: who is the server? rclone accepts any server key unless it is handed a known_hosts file.
APP_KNOWN_HOSTS = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "rclonefox" / "known_hosts"
_HOST = re.compile(r"^[A-Za-z0-9_\[][A-Za-z0-9_.:\[\]%-]*$")


def _ssh_tool(name):
    path = host.which(name)
    if not path:
        raise RuntimeError(tr("SFTP needs the OpenSSH tools (ssh-keygen and ssh-keyscan) to check which server answers."))
    return path


def _host_entry(server, port):
    return server if str(port) == "22" else f"[{server}]:{port}"


def host_key_file(server, port="22"):
    """The known_hosts file that already knows this server: the user's own, else rclonefox's. "" if neither."""
    if not _HOST.match(server):
        raise RuntimeError(tr("That does not look like a server name."))
    tool = _ssh_tool("ssh-keygen")
    for path in (Path.home() / ".ssh" / "known_hosts", APP_KNOWN_HOSTS):
        # no look at the file from here: in a sandbox the user's ~/.ssh is out of sight, ssh-keygen sees it
        p = host.run([tool, "-F", _host_entry(server, port), "-f", str(path)], timeout=15, stdin=subprocess.DEVNULL)
        if p.returncode == 0:
            return str(path)
    return ""


def scan_host_keys(server, port="22"):
    """Ask a server for its keys. Returns (known_hosts lines, fingerprints to show). Nothing is trusted yet."""
    if not _HOST.match(server) or not str(port).isdigit():
        raise RuntimeError(tr("That does not look like a server name."))
    try:
        p = host.run([_ssh_tool("ssh-keyscan"), "-T", "8", "-p", str(port), server], text=True,
                     timeout=30, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        p = None
    lines = [line for line in (p.stdout.splitlines() if p else []) if line.strip() and not line.startswith("#")]
    if not lines:
        raise RuntimeError(tr("No SSH server answered at {0}, port {1}.").format(server, port))
    f = host.run([_ssh_tool("ssh-keygen"), "-lf", "-"], input="\n".join(lines) + "\n", text=True, timeout=15)
    prints = []
    for line in f.stdout.splitlines():
        words = line.split()
        if len(words) >= 4:
            prints.append(f"{words[-1].strip('()')}  {words[1]}")
    if f.returncode != 0 or not prints:
        raise RuntimeError(tr("No SSH server answered at {0}, port {1}.").format(server, port))
    return lines, prints


def trust_host_keys(lines):
    """Remember a server's keys in rclonefox's own known_hosts file. Returns that file's path."""
    try:
        old = APP_KNOWN_HOSTS.read_text()
    except OSError:
        old = ""
    private_dir(APP_KNOWN_HOSTS.parent)
    write_private(APP_KNOWN_HOSTS, old + ("" if not old or old.endswith("\n") else "\n") + "\n".join(lines) + "\n")
    return str(APP_KNOWN_HOSTS)


def with_cache_limit(flags, gib):
    """The flags with the local cache limit set to gib GiB."""
    return [f"--vfs-cache-max-size {gib}G" if f.split()[0].split("=")[0] == "--vfs-cache-max-size" else f for f in flags]


def _slug(remote):
    """The remote's name reduced to what a unit or socket file name may hold (no spaces, no @)."""
    return re.sub(r"[^a-z0-9_.-]", "_", remote.lower())


def unit_name(remote):
    return f"rclone-{_slug(remote)}.service"


def rc_socket(remote):
    """Where the mount's remote control listens: a socket file in the user's runtime folder (%t).

    Unlike a port on 127.0.0.1, which every program and every user on the machine can call,
    a socket there can only be reached by this user. So --rc-no-auth is safe with it.
    """
    return f"unix://%t/{SOCKET_DIR}/rclone-{_slug(remote)}.sock"


# Remotes that tell rclone what changed on them (rclone backend features: ChangeNotify), so a
# folder listing can be kept long. On every other remote (WebDAV and Nextcloud, S3, B2, SFTP, FTP,
# SMB, pCloud, Box...) a listing kept 1000 hours would never show what was added or deleted
# elsewhere; they get 5 minutes, rclone's own default. Too short on a remote that does announce
# changes only costs a few more listings.
CHANGE_NOTICE = ("drive", "onedrive", "dropbox")
SHORT_DIR_CACHE = "--dir-cache-time 5m"


def default_flags(remote, backend):
    flags = list(DEFAULT_FLAGS) + ["--rc", f"--rc-addr {rc_socket(remote)}", "--rc-no-auth"]
    if backend not in CHANGE_NOTICE:
        flags = [SHORT_DIR_CACHE if f.split()[0] == "--dir-cache-time" else f for f in flags]
    if backend == "sftp":
        flags.append("--sftp-idle-timeout 5m")
    return flags


def sd_escape(text):
    """Text as systemd needs it in a command line, so that % and $ in a name stay what they are."""
    return text.replace("%", "%%").replace("$", "$$")


def _has_specifier(text):
    """True if a hand-written unit uses systemd's own % or $ forms (%h, $VAR) in this word."""
    return bool(re.search(r"[%$]", text.replace("%%", "").replace("$$", "")))


def source_for_edit(raw):
    """The remote path of a unit as a person would type it."""
    return raw if _has_specifier(raw) else raw.replace("%%", "%").replace("$$", "$")


def _sd_word(text):
    """One argument for an ExecStartPre/ExecStop line (quoted when it holds spaces or quotes)."""
    if re.search(r"[\s\"'\\;]", text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


_CLEAR_SOCKET = "ExecStartPre=/usr/bin/rm -f "


def _socket_line(flags):
    """rclone refuses to start if its socket file is left over from a crash: remove it first."""
    for flag in flags:
        try:
            words = shlex.split(flag.replace("=", " ", 1) if flag.startswith("--rc-addr=") else flag)
        except ValueError:
            continue
        if len(words) == 2 and words[0] == "--rc-addr" and words[1].startswith("unix://"):
            return _CLEAR_SOCKET + _sd_word(words[1][len("unix://"):]) + "\n"
    return ""


def parse_exec(text):
    """(rclone binary, source, mountpoint, [flag lines]) from a unit's ExecStart, or None."""
    m = _EXEC.search(text)
    if not m:
        return None
    try:
        tokens = shlex.split(re.sub(r"\\\n\s*", " ", m.group(0).split("=", 1)[1]))
    except ValueError:
        return None
    if len(tokens) < 4 or "mount" not in tokens[1:3]:
        return None
    rest = tokens[tokens.index("mount") + 1:]
    if len(rest) < 2 or rest[0].startswith("-") or rest[1].startswith("-"):
        return None
    lines = []
    for tok in rest[2:]:
        if tok.startswith("-") or not lines:
            lines.append(shlex.quote(tok))
        else:
            lines[-1] += " " + shlex.quote(tok)
    return tokens[0], rest[0], rest[1], lines


def clean_flags(lines):
    """Validate the flag lines typed by the user. Returns the cleaned list or raises ValueError."""
    out = []
    for line in lines:
        line = line.strip().rstrip("\\").strip()
        if not line or line.startswith("#"):
            continue
        if not line.startswith("-"):
            raise ValueError(tr("Each line must start with a flag such as --buffer-size, but found: {0}").format(line))
        try:
            shlex.split(line)
        except ValueError as e:
            raise ValueError(tr("Unbalanced quotes in: {0} ({1})").format(line, e)) from None
        out.append(line)
    return out


def exec_line(binary, source, mountpoint, flags):
    if "\\" in source:
        # systemd reads \t, \n and the like inside quotes too, so a different folder would be mounted
        raise RuntimeError(tr("A backslash cannot be used in the remote folder."))
    return "ExecStart=" + " \\\n  ".join([f"{binary} mount {shlex.quote(source)} {shlex.quote(mountpoint)}"] + flags)


# systemd makes %t/rclonefox before the mount starts and leaves it there when it stops: other mounts use it too
_RUNTIME_DIR = f"RuntimeDirectory={SOCKET_DIR}\nRuntimeDirectoryMode=0700\nRuntimeDirectoryPreserve=yes\n"


def config_file():
    """Where rclone keeps its configuration, as rclone itself says, or None."""
    try:
        p = host.run(["rclone", "config", "file"], text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    last = (p.stdout.strip().splitlines() or [""])[-1].strip()
    if p.returncode != 0 or not last.startswith("/"):
        return None
    if not host.IN_FLATPAK:
        return last if os.path.isfile(last) else None
    try:        # the sandbox does not see rclone's configuration folder: ask the host
        there = host.run(["test", "-f", last], timeout=20, stdin=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None
    return last if there else None


def _condition():
    """Do not start the mount while rclone's configuration is not there (an encrypted home not yet open)."""
    path = config_file()
    if not path or re.search(r"[\s\\\"']", path):
        return ""
    home = str(Path.home()) + "/"
    shown = "%h/" + sd_escape(path[len(home):]) if path.startswith(home) else sd_escape(path)
    return f"ConditionPathExists={shown}\n"


def unit_text(remote, source, flags):
    """The service file. source is as typed (Remote: or Remote:/folder); flags are unit-file text."""
    binary = host.which("rclone") or "/usr/bin/rclone"
    mountpoint = f"%h/{MOUNT_ROOT}/{sd_escape(remote)}"
    unmount = host.which("fusermount3") or host.which("fusermount") or "/usr/bin/fusermount3"
    source = sd_escape(source)
    return f"""[Unit]
Description=Mount {sd_escape(remote)} via rclone
After=network-online.target
Wants=network-online.target
{_condition()}
[Service]
Type=exec
ExecStartPre=-{unmount} -uz {_sd_word(mountpoint)}
ExecStartPre=/usr/bin/mkdir -p {_sd_word(mountpoint)}
{_socket_line(flags)}{exec_line(binary, source, mountpoint, flags)}
ExecStop={unmount} -uz {_sd_word(mountpoint)}
Restart=on-failure
RestartSec=10
{_RUNTIME_DIR}Environment=PATH=/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=default.target
"""


def _write_unit(path, text):
    write_private(path, text)       # never readable by others, not even while it is being written


def create(remote, subpath, flags, start_at_login=True):
    """Write the unit, then enable and start it. Returns the unit name."""
    unit = unit_name(remote)
    path = UNIT_DIR / unit
    if path.exists():
        raise RuntimeError(tr("{0} already exists").format(unit))
    mount_dir = Path.home() / MOUNT_ROOT / remote
    mount_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(mount_dir, 0o700)
    _write_unit(path, unit_text(remote, f"{remote}:{subpath.strip()}", flags))
    try:
        systemctl("daemon-reload")
        systemctl("enable" if start_at_login else "start", *(["--now"] if start_at_login else []), unit)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        # do not leave a service behind that failed to start: New mount can then be tried again
        systemctl("disable", "--now", unit, check=False)
        try:
            path.unlink()
        except OSError:
            pass
        systemctl("daemon-reload", check=False)
        raise RuntimeError(str(e)) from None
    return unit


def updated_text(unit, source, flags):
    """(the unit file as it is, as update() would write it)."""
    path = UNIT_DIR / unit
    old = text = path.read_text()
    parsed = parse_exec(text)
    if not parsed:
        raise RuntimeError(tr("Could not understand the ExecStart line in {0}").format(unit))
    binary, old_source, mountpoint, _ = parsed
    if not _has_specifier(old_source):
        source = sd_escape(source)      # as typed: % and $ are part of the name
    new_exec = _socket_line(flags) + exec_line(binary, source, mountpoint, flags)
    text = "".join(line for line in text.splitlines(keepends=True)
                   if not (line.startswith(_CLEAR_SOCKET) and line.rstrip().rstrip('"').endswith(".sock")))
    if any(f"%t/{SOCKET_DIR}/" in flag for flag in flags) and "RuntimeDirectory=" not in text:
        text = text.replace("[Service]\n", "[Service]\n" + _RUNTIME_DIR, 1)      # the folder the socket goes in
    return old, _EXEC.sub(lambda _m: new_exec, text, count=1)


def update(unit, source, flags, restart):
    """Rewrite a unit's ExecStart, keeping the rest and leaving a .bak copy of the old file."""
    path = UNIT_DIR / unit
    _old, new = updated_text(unit, source, flags)
    shutil.copy2(path, path.with_suffix(".service.bak"))
    _write_unit(path, new)
    systemctl("daemon-reload")
    if restart:
        systemctl("restart", unit)


def is_enabled(unit):
    return systemctl("is-enabled", unit, check=False).stdout.strip() == "enabled"


def set_enabled(unit, enabled):
    systemctl("enable" if enabled else "disable", unit)


def remove(unit, mountpoint=None):
    systemctl("stop", unit, check=False)
    systemctl("disable", unit, check=False)
    if mountpoint:
        for tool in ("fusermount3", "fusermount"):
            if host.which(tool) and host.run([tool, "-uz", mountpoint], timeout=60, stdin=subprocess.DEVNULL).returncode == 0:
                break
    (UNIT_DIR / unit).unlink(missing_ok=True)
    (UNIT_DIR / "default.target.wants" / unit).unlink(missing_ok=True)
    systemctl("daemon-reload")
