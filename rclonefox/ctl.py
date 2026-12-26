# SPDX-License-Identifier: GPL-3.0-or-later
"""Command-line actions on files and folders inside a mount (used by the Dolphin menu)."""
import os
import posixpath
import shutil
import subprocess
import sys
from pathlib import Path

from .i18n import tr
from . import APP_ID, APP_NAME, cachescan, host, config, i18n, mounts as mountlib, nextcloud, online, rc
from .discovery import discover
from .util import human_size, instance_socket, plain, plural

ACTIONS = {"first": tr("moved to the front of the upload queue"), "back": tr("moved to the back of the upload queue"),
           "hold": tr("held back from uploading"), "release": tr("released for upload")}
RULES = {"always-first": "first", "always-hold": "hold", "forget": None}
CACHE = ("keep", "free")
REFRESH = "refresh"
ALL_ACTIONS = [REFRESH] + list(ACTIONS) + list(RULES) + list(CACHE) + list(online.ACTIONS)
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
                         "autostart", "rclonefox.desktop")


def locate(mounts, path):
    """(mount, path relative to the mount root) for a local path, or (None, None)."""
    best = None
    for path in dict.fromkeys((os.path.abspath(path), os.path.realpath(path))):    # also through a symlink
        for m in mounts:
            if not m.mountpoint:
                continue
            root = os.path.abspath(m.mountpoint)
            if path == root or path.startswith(root + os.sep):
                if best is None or len(root) > len(os.path.abspath(best.mountpoint)):
                    best = m
        if best is not None:
            break
    if best is None:
        return None, None
    rel = os.path.relpath(path, os.path.abspath(best.mountpoint)).replace(os.sep, "/")
    return best, "" if rel == "." else rel


def under(name, rel):
    return not rel or name == rel or name.startswith(rel + "/")


def notify(text, quiet=False):
    print(text)
    if not quiet and shutil.which("notify-send"):
        # notification text is rendered as markup; file names and server messages must show literally
        subprocess.run(["notify-send", "-a", APP_NAME, "-i", APP_ID, "--", APP_NAME, plain(text)], check=False)


def confirm(title, text, yes_label):
    """Ask before something that cannot be taken back quietly. In a terminal, or in a small window."""
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            return input(f"{text}\n{yes_label}? [y/N] ").strip().lower() in ("y", "yes", "o", "oui")
        except EOFError:
            return False
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return False
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([APP_ID])
    i18n.install_qt(app)
    app.setDesktopFileName(APP_ID)
    box = QMessageBox(QMessageBox.Icon.Warning, title, text)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowIcon(QIcon.fromTheme(APP_ID))
    yes = box.addButton(yes_label, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    return box.clickedButton() is yes


def run(action, paths, quiet=False, yes=False):
    cfg = config.load()
    mounts = discover(cfg)
    per_mount, outside = {}, 0
    for p in paths:
        m, rel = locate(mounts, p)
        if m is None:
            outside += 1
        else:
            per_mount.setdefault(m.name, (m, []))[1].append(rel)
    if not per_mount:
        notify(tr("That is not inside an rclone mount."), quiet)
        return 1

    if action in RULES:
        changed = 0

        def change_rules(cfg):
            nonlocal changed
            for m, rels in per_mount.values():
                for rel in rels:
                    full = os.path.join(m.mountpoint, rel)
                    literal = config.literal_pattern(rel)
                    pattern = (literal + "/*" if rel else "*") if os.path.isdir(full) else literal
                    before = len(cfg["rules"])
                    cfg["rules"] = [r for r in cfg["rules"]
                                    if not (r.get("mount") == m.name and r.get("pattern") == pattern)]
                    if RULES[action]:
                        cfg["rules"].insert(0, {"mount": m.name, "pattern": pattern, "action": RULES[action]})
                        changed += 1
                    else:
                        changed += before - len(cfg["rules"])

        config.update(change_rules)
        what = {"always-first": tr("will always upload first"), "always-hold": tr("will always be held"),
                "forget": tr("removed")}[action]
        notify(tr("{0} {1}. Rules apply while {2} is running.").format(plural(changed, 'rule'), what, APP_NAME), quiet)
        return 0

    if action == "keep":
        added = 0

        def add_pins(cfg):
            nonlocal added
            for m, rels in per_mount.values():
                for rel in rels:
                    if not any(p.get("mount") == m.name and p.get("path") == rel for p in cfg["pins"]):
                        cfg["pins"].append({"mount": m.name, "path": rel})
                        added += 1

        config.update(add_pins)
        notify(tr("{0} will always be kept on this device. {1} downloads them while it is running.").format(plural(added, 'item'), APP_NAME), quiet)
        return 0

    if action == "free":
        return free(cfg, per_mount, quiet)
    if action == REFRESH:
        return refresh(per_mount, quiet)

    if action == online.SHARE:
        return share(per_mount, quiet, yes)
    if action in (online.OPEN, online.COPY):
        return web_link(per_mount, action, quiet)
    if action == online.OPTIONS:
        return share_options(per_mount, quiet)

    done = skipped = 0
    errors = []
    for m, rels in per_mount.values():
        try:
            queue = rc.queue(m, timeout=15)
            ids = [q["id"] for q in queue if any(under(q["name"], rel) for rel in rels)]
            d, s = rc.set_expiries(m, rc.plan(action, queue, ids))
            done, skipped = done + d, skipped + s
        except rc.RcError as e:
            errors.append(f"{m.name}: {e}")
    if errors:
        notify(tr("Could not change the queue. ") + "; ".join(errors), quiet)
        return 1
    notify(f"{plural(done, 'file')} {ACTIONS[action]}." if done else
           tr("Nothing there is waiting to upload.") if action != "release" else tr("Nothing there is held."), quiet)
    return 0


def _entries(mount, folder):
    try:
        return set(os.listdir(os.path.join(mount.mountpoint, folder)))
    except OSError:
        return set()


def _tell_file_managers(paths):
    """Ask Dolphin (and every KDE program showing these folders) to list them again. True if asked.

    A mount gives no change events, so a file manager would keep showing the old listing.
    """
    if not host.which("gdbus"):
        return False
    told = True
    for path in paths:
        try:
            told = host.run(["gdbus", "emit", "--session", "--object-path", "/", "--signal",
                             "org.kde.KDirNotify.FilesAdded", repr(Path(path).as_uri())],
                            timeout=10, stdin=subprocess.DEVNULL).returncode == 0 and told
        except (OSError, subprocess.SubprocessError):
            told = False
    return told


def refresh(per_mount, quiet=False):
    """Read folders again from the remote, for changes made elsewhere (on the website, another computer).

    A mount keeps the listing of a folder for a long time (--dir-cache-time), and a service that does
    not report its changes (Nextcloud and other WebDAV servers, S3, SFTP) shows nothing new until then.
    A selected file stands for the folder it is in. Files waiting to upload stay listed.
    """
    added = gone = 0
    done, errors, vanished = [], [], []

    def read_again(m, f):
        """Refresh one folder and count what changed in it. None, or rclone's reason."""
        nonlocal added, gone
        path = os.path.join(m.mountpoint, f)
        if path in done:
            return None
        before = _entries(m, f)
        # rclone takes the top of the mount only as "no folder named": dir="" is "file does not exist"
        answer = (rc.call(m, "vfs/refresh", {"dir": f} if f else {}, timeout=120).get("result") or {}).get(f, "OK")
        if answer != "OK":
            return answer
        after = _entries(m, f)
        added, gone = added + len(after - before), gone + len(before - after)
        done.append(path)
        return None

    for m, rels in per_mount.values():
        # sorted, a folder comes after the folders above it
        folders = sorted({rel if os.path.isdir(os.path.join(m.mountpoint, rel)) else posixpath.dirname(rel)
                          for rel in rels})
        for f in folders:
            try:
                error = read_again(m, f)
                if f and (error == "file does not exist" or (error is None and not _entries(m, f))):
                    # rclone lists a folder removed on the server as empty, and its parent still shows it:
                    # the parent says whether it is still there
                    parent = posixpath.dirname(f)
                    if read_again(m, parent) is None and posixpath.basename(f) not in _entries(m, parent):
                        vanished.append(posixpath.basename(f))
                        error = None
                        if os.path.join(m.mountpoint, f) in done:
                            done.remove(os.path.join(m.mountpoint, f))
            except rc.RcError as e:
                errors.append(f"{m.name}: {e}")
                continue
            if error:
                errors.append(f"{m.name}/{f}: {error}" if f else f"{m.name}: {error}")
    told = _tell_file_managers(done) if done else False
    texts = []
    if done:
        if len(done) == 1:
            texts.append(tr("\"{0}\" read again from the server.").format(os.path.basename(done[0].rstrip("/")) or done[0]))
        else:
            texts.append(tr("{0} read again from the server.").format(plural(len(done), "folder")))
        # counted from the listing the mount had: once it has expired, that listing is already
        # the new one, so a count of nothing does not prove that nothing changed
        if added or gone:
            texts.append(tr("New: {0}. Gone: {1}.").format(added, gone))
    texts += [tr("\"{0}\" is no longer on the server.").format(name) for name in vanished]
    kde = "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    if done and not (kde and told):
        texts.append(tr("Press F5 in the file manager to see the changes."))    # only KDE programs listen for the call
    if errors:
        texts.append(tr("Could not read again from the server: ") + "; ".join(errors))
    notify(" ".join(texts), quiet)
    return 1 if errors else 0


def free(cfg, per_mount, quiet=False):
    """Drop the local cached copies under the given paths, once the remote confirms it has them."""
    removed = freed = waiting = unconfirmed = 0
    def drop_pins(c):
        for m, rels in per_mount.values():
            c["pins"] = [p for p in c["pins"] if not (p.get("mount") == m.name and p.get("path") in rels)]

    if any(p.get("mount") == m.name and p.get("path") in rels for m, rels in per_mount.values() for p in cfg["pins"]):
        cfg = config.update(drop_pins)
    errors = []
    for m, rels in per_mount.values():
        try:
            vfs = rc.call(m, "vfs/stats", timeout=5)
        except rc.RcError:
            vfs = None
        data_dir, meta_dir = cachescan.cache_dirs(m, vfs)
        if not meta_dir or not os.path.isdir(meta_dir):
            errors.append(tr("{0}: cache folder not found").format(m.name))
            continue
        entries = [e for rel in rels for e in cachescan.entries_under(data_dir, meta_dir, rel)]
        waiting += sum(1 for e in entries if e.dirty)
        clean = [e for e in entries if not e.dirty and e.disk
                 and not config.is_pinned(cfg["pins"], m.name, e.path)]
        try:
            confirmed, _failed = cachescan.verify_on_remote(m, clean)
            unconfirmed += len(clean) - len(confirmed)
            r, f = cachescan.free_space(m, data_dir, meta_dir, confirmed, restart=False)
            removed, freed = removed + r, freed + f
        except (rc.RcError, RuntimeError) as e:
            errors.append(f"{m.name}: {e}")
    text = tr("Freed {0} from {1}.").format(human_size(freed), plural(removed, 'file')) if removed else tr("Nothing to free there.")
    if waiting:
        text += tr(" {0} still waiting to upload were kept.").format(plural(waiting, 'file'))
    if unconfirmed:
        text += tr(" {0} could not be confirmed on the remote and were kept.").format(plural(unconfirmed, 'file'))
    if errors:
        text += " " + "; ".join(errors)
    notify(text, quiet)
    return 1 if errors else 0


def to_clipboard(text):
    """Put text on the clipboard. True only when it is there.

    On Wayland a program may set the clipboard only just after the user typed or clicked in one of
    its own windows. The menu entry is clicked in the file manager, so the running rclonefox window
    is refused there, without an error (KWin cancels the copy). wl-copy, from wl-clipboard, goes
    through the desktop's clipboard-manager protocol instead and stays behind to hold the text after
    this command has ended; the clipboard is read back before saying it was copied. On X11 the
    running window, which owns a clipboard, keeps it.
    """
    if os.environ.get("WAYLAND_DISPLAY"):
        return _wl_copy(text)
    return _to_window(text)


def _wl_copy(text):
    """Copy with wl-copy on the host, then check with wl-paste. False if wl-clipboard is missing."""
    if not host.which("wl-copy"):
        return False
    data = text.encode()
    try:
        # the text goes in through the input: a command line can be read by other programs.
        # wl-copy leaves a helper holding the clipboard: its output is not waited for, and in the
        # sandbox it must not be ended with rclonefox (no --watch-bus)
        if host.run(["wl-copy"], input=data, capture_output=False, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=10, watch_bus=False).returncode != 0:
            return False
        if not host.which("wl-paste"):
            return True
        back = host.run(["wl-paste", "--no-newline"], stdin=subprocess.DEVNULL, timeout=10)
        return back.returncode == 0 and back.stdout == data
    except (OSError, subprocess.SubprocessError):
        return False


def _to_window(text):
    """Hand text to the running rclonefox window (X11). False if it is not running."""
    import socket
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(instance_socket())
            s.sendall(b"copy:" + text.encode() + b"\n")
        return True
    except OSError:
        return False


def _one_item(per_mount, quiet):
    items = [(m, rel) for m, rels in per_mount.values() for rel in rels]
    if len(items) != 1:
        notify(tr("Choose one file or folder."), quiet)
        return None, None
    return items[0]


def share(per_mount, quiet=False, yes=False):
    """Create (or reuse) a public link for one file or folder and put it on the clipboard.

    On Nextcloud an existing link is reused, which changes nothing, so it is not asked about.
    Making a new one publishes the file or the whole folder, so the user confirms first
    (yes=True skips the question). Other services make the link through rclone.
    """
    mount, rel = _one_item(per_mount, quiet)
    if mount is None:
        return 1
    name = os.path.basename(rel) or mount.name
    what = tr("this folder and everything in it") if online.is_folder(mount, rel) else tr("this file")
    try:
        service = online.service_of_mount(mount)
        if service is None or online.SHARE not in service.actions:
            notify(tr("{0} cannot make public links.").format(mount.name), quiet)
            return 1
        if not service.folder_links and online.is_folder(mount, rel):
            notify(tr("{0} can make public links to files only, not to folders.").format(service.name), quiet)
            return 1
        if service.key == "nextcloud":
            server, login, password, path = online.nextcloud_account(mount, rel)
            # a refusal must not read as "no link yet": that would make a second one
            # only a view-only link without a password is reused: an edit or file-drop link is not what was asked
            links = [s for s in nextcloud.shares(server, login, password, path) if s["type"] == nextcloud.LINK and s["url"]
                     and s["permissions"] & ~nextcloud.SHARE == nextcloud.READ and not s["protected"]]
            link, created = (links[0] if links else None), False
            if link is None:
                rules = nextcloud.share_rules(server, login, password)
                if rules["password"]:
                    notify(tr("This Nextcloud server requires a password on public links. Use Share options… to create one."), quiet)
                    return 1
                life = (tr("The link has no password and stops working after {0}.").format(plural(rules["expire_days"], "day"))
                        if rules["expire_days"] else tr("The link has no password and does not expire."))
                if not yes and not confirm(
                        tr("Create public link"),
                        tr("Make \"{0}\" public?\n\nAnyone who gets the link will be able to open {1} without signing in. {2} You can remove it later in Nextcloud.").format(name, what, life),
                        tr("Create public link")):
                    notify(tr("No link was created."), quiet)
                    return 1
                link, created = nextcloud.add_share(server, login, password, path, nextcloud.LINK, nextcloud.READ), True
            url, expires = link["url"], link["expires"]
        else:
            if service.link_expires:
                question = tr("Make \"{0}\" public?\n\nAnyone who gets the link will be able to open {1} without signing in, until the link stops working in 7 days.").format(name, what)
            elif service.link_scope == "organization":
                question = tr("Share \"{0}\" by link?\n\nAnyone in your organization who gets the link will be able to open {1}. If it already has such a link, that one is given back. You can remove it later in {2}.").format(name, what, service.name)
            else:
                question = tr("Make \"{0}\" public?\n\nAnyone who gets the link will be able to open {1} without signing in. If it already has a public link, that one is given back. You can remove it later in {2}.").format(name, what, service.name)
            if service.link_edit:
                question += " " + tr("With this link they can also change it, not only open it.")
            if service.link_password:
                question += " " + tr("The link asks for the password set for this account in rclone's settings.")
            if not yes and not confirm(tr("Create public link"), question, tr("Create public link")):
                notify(tr("No link was created."), quiet)
                return 1
            url, created, expires = online.public_link(mount, rel, service), None, ""   # new or given back: rclone does not say
    except (nextcloud.SignInError, online.OnlineError, RuntimeError, KeyError, OSError, subprocess.SubprocessError) as e:
        notify(tr("Could not create a share link: {0}").format(e), quiet)
        return 1
    copied = to_clipboard(url)
    if created is None:
        text = (tr("Public link copied to the clipboard: {0}") if copied else tr("Public link: {0}")).format(url)
    elif created:
        text = (tr("New public link copied to the clipboard: {0}") if copied else tr("New public link: {0}")).format(url)
    else:
        text = (tr("Existing public link copied to the clipboard: {0}") if copied else tr("Existing public link: {0}")).format(url)
    notify(text + ("\n" + tr("It stops working on {0}.").format(expires) if expires else ""), quiet)
    return 0


def web_link(per_mount, action, quiet=False):
    """Open the item on the service's website, or put its internal link on the clipboard."""
    mount, rel = _one_item(per_mount, quiet)
    if mount is None:
        return 1
    try:
        url = online.web_link(mount, rel)
    except (online.OnlineError, OSError, subprocess.SubprocessError) as e:
        notify(tr("Could not find it on the service: {0}").format(e), quiet)
        return 1
    if action == online.OPEN:
        if online.open_in_browser(url):
            return 0
        notify(tr("No web browser could be started. The address is: ") + url, quiet)
        return 1
    copied = to_clipboard(url)
    notify((tr("Internal link copied to the clipboard: {0}") if copied else tr("Internal link: {0}")).format(url)
           + "\n" + tr("It opens only for people who already have access."), quiet)
    return 0


def share_options(per_mount, quiet=False):
    """The window that lists and changes the shares of one Nextcloud file or folder."""
    mount, rel = _one_item(per_mount, quiet)
    if mount is None:
        return 1
    try:
        account = online.nextcloud_account(mount, rel)
        service = online.service_of_mount(mount)
    except (online.OnlineError, nextcloud.SignInError, RuntimeError, KeyError, OSError, subprocess.SubprocessError) as e:
        notify(tr("Could not open the share options: {0}").format(e), quiet)
        return 1
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        notify(tr("The share options need a desktop session."), quiet)
        return 1
    from . import sharedialog
    return sharedialog.show(account, os.path.basename(rel) or mount.name, online.is_folder(mount, rel),
                            service.name if service else "Nextcloud", to_clipboard)


def _portal_autostart(enabled):
    """In the sandbox the desktop is asked to start the app at login (the Background portal)."""
    options = ("{'reason': <'Show the state of your rclone mounts in the tray'>, 'autostart': <%s>, "
               "'commandline': <['rclonefox', '--tray']>}" % ("true" if enabled else "false"))
    try:
        p = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
                            "--object-path", "/org/freedesktop/portal/desktop",
                            "--method", "org.freedesktop.portal.Background.RequestBackground", "", options],
                           capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(str(e)) from None
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or "The desktop refused the request.")
    # the sandbox cannot see the desktop's autostart folder, so what was asked for is noted here
    mark = config.CONFIG_DIR / "autostart-requested"
    if enabled:
        config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        mark.write_text("")
    else:
        mark.unlink(missing_ok=True)


def autostart_enabled():
    if host.IN_FLATPAK:
        return (config.CONFIG_DIR / "autostart-requested").exists()
    return os.path.exists(AUTOSTART)


def set_autostart(enabled, launcher):
    if host.IN_FLATPAK:
        return _portal_autostart(enabled)
    if not enabled:
        try:
            os.unlink(AUTOSTART)
        except FileNotFoundError:
            pass
        return
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    with open(AUTOSTART, "w") as f:
        f.write(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nComment=Upload queue monitor for rclone mounts\n"
                f"Exec={_desktop_word(launcher)} --tray\nIcon={APP_ID}\nX-KDE-autostart-phase=2\n")


def _desktop_word(text):
    """A program path as the Exec line of a desktop file needs it."""
    if not any(ch in text for ch in " \t\"'\\$`<>~|&;*?#()"):
        return text.replace("%", "%%")
    return '"' + "".join("\\" + ch if ch in '"`$\\' else ch for ch in text).replace("%", "%%") + '"'


PLUGIN_SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dolphin-plugin")
_PLUGIN_DIR = os.path.expanduser("~/.local/lib/qt6/plugins/kf6")
PLUGIN_FILES = [os.path.join(_PLUGIN_DIR, "overlayicon", "rclonefoxoverlay.so"),
                os.path.join(_PLUGIN_DIR, "kfileitemaction", "rclonefoxmenu.so")]
_PLUGIN_EXTRAS = [os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
                               "plasma-workspace", "env", "rclonefox.sh"),
                  os.path.expanduser("~/.local/bin/rclonefox-overlay-probe"),
                  os.path.expanduser("~/.local/share/kio/servicemenus/rclonefox.desktop")]


# Where distributions keep Qt 6 plugins: Arch and most others, Fedora and openSUSE (lib64),
# Debian and Ubuntu (multiarch folder).
SYSTEM_PLUGIN_ROOTS = ["/usr/lib/qt6/plugins", "/usr/lib64/qt6/plugins",
                       "/usr/lib/x86_64-linux-gnu/qt6/plugins", "/usr/lib/aarch64-linux-gnu/qt6/plugins"]


def _qt_plugin_root():
    """The folder this Qt loads its plugins from, which is where a package puts them."""
    try:
        from PyQt6.QtCore import QLibraryInfo
        return QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath) or None
    except Exception:
        return None


def system_plugin_files():
    """The two plugins as installed system-wide, in the first plugin folder that holds both; else None."""
    roots = [_qt_plugin_root()] + SYSTEM_PLUGIN_ROOTS
    for root in dict.fromkeys(r for r in roots if r):
        files = [p.replace(_PLUGIN_DIR, os.path.join(root, "kf6")) for p in PLUGIN_FILES]
        if all(os.path.exists(p) for p in files):
            return files
    return None


def dolphin_installed():
    """True when both plugins are present, for this user or system-wide (from the package)."""
    return all(os.path.exists(p) for p in PLUGIN_FILES) or system_plugin_files() is not None


def dolphin_from_package():
    """True when the plugins are the system-wide ones, which only the package manager can remove."""
    return dolphin_installed() and not all(os.path.exists(p) for p in PLUGIN_FILES)


def install_dolphin():
    """Build and install the Dolphin plugins (status icons and right-click menu). Returns the build's last lines."""
    script = os.path.join(PLUGIN_SOURCE, "build.sh")
    if not os.path.exists(script):
        raise RuntimeError(tr("The plugin sources were not found in {0}.").format(PLUGIN_SOURCE))
    if not shutil.which("g++"):
        raise RuntimeError(tr("Building the plugins needs g++ (Arch: pacman -S gcc)."))
    try:
        p = subprocess.run(["sh", script], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    except subprocess.SubprocessError as e:
        raise RuntimeError(str(e)) from None
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip()[-1500:] or tr("The build failed."))
    return "\n".join(p.stdout.strip().splitlines()[-4:])


def remove_dolphin():
    for path in PLUGIN_FILES + _PLUGIN_EXTRAS:
        try:
            os.unlink(path)
        except OSError:
            pass
