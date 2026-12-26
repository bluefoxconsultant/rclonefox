# SPDX-License-Identifier: GPL-3.0-or-later
"""Right-click integration for file managers other than Dolphin: Thunar and GNOME Files (Nautilus).

Thunar gets "custom actions" (an XML file it reads itself; nothing to compile). Its custom actions
cannot be limited to certain folders, so they show everywhere; used outside a mount they only say so.
Nautilus gets a small Python extension with the same submenu as Dolphin, shown only inside mounts,
plus the status emblems. It needs the nautilus-python package.
"""
import filecmp
import glob
import os
import shutil
import xml.etree.ElementTree as ET

from .i18n import tr
from .util import write_private

_CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
_DATA = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
THUNAR_FILE = os.path.join(_CONFIG, "Thunar", "uca.xml")
THUNAR_DEFAULTS = "/etc/xdg/Thunar/uca.xml"
NAUTILUS_FILE = os.path.join(_DATA, "nautilus-python", "extensions", "rclonefox_nautilus.py")
_EXTENSION_SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "integrations", "nautilus_extension.py")
_EMBLEM_SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dolphin-plugin", "emblems")
_EMBLEM_DIR = os.path.join(_DATA, "icons", "hicolor", "scalable", "emblems")
_ID = "rclonefox-"      # every action we add carries an id starting with this

# (action, label, icon, works on several items at once)
THUNAR_ACTIONS = [
    ("refresh", tr("Refresh folder"), "view-refresh", True),
    ("keep", tr("Always keep on this device"), "folder-download", True),
    ("free", tr("Free up space"), "edit-clear", True),
    ("first", tr("Upload first"), "go-top", True),
    ("back", tr("Upload last"), "go-bottom", True),
    ("hold", tr("Hold upload"), "media-playback-pause", True),
    ("release", tr("Release upload"), "media-playback-start", True),
    ("always-first", tr("Always upload this first"), "starred", True),
    ("always-hold", tr("Always hold this"), "process-stop", True),
    ("forget", tr("Forget rule for this"), "edit-undo", True),
    ("open-online", tr("Open on the website (Nextcloud, Google Drive, OneDrive)"), "internet-web-browser", False),
    ("copy-link", tr("Copy internal link (Nextcloud, Google Drive, OneDrive)"), "edit-copy", False),
    ("share", tr("Create public link") + "…", "emblem-shared", False),
    ("share-options", tr("Share options… (Nextcloud)"), "configure", False),
]
_KINDS = ("directories", "audio-files", "image-files", "other-files", "text-files", "video-files")


# ------------------------------------------------------------------ Thunar
def thunar_present():
    return bool(shutil.which("thunar") or shutil.which("Thunar"))


def _thunar_tree():
    for path in (THUNAR_FILE, THUNAR_DEFAULTS):     # no file yet: start from Thunar's own defaults
        try:
            tree = ET.parse(path)
        except (OSError, ET.ParseError):
            continue
        if tree.getroot().tag == "actions":
            return tree, path == THUNAR_FILE
    return ET.ElementTree(ET.Element("actions")), os.path.exists(THUNAR_FILE)


def _ours(action):
    return (action.findtext("unique-id") or "").startswith(_ID)


def thunar_installed():
    try:
        return any(_ours(a) for a in ET.parse(THUNAR_FILE).getroot().findall("action"))
    except (OSError, ET.ParseError):
        return False


def _write_thunar(tree, existed):
    if existed and not os.path.exists(THUNAR_FILE + ".before-rclonefox"):
        shutil.copy2(THUNAR_FILE, THUNAR_FILE + ".before-rclonefox")    # the user's own actions, untouched
    ET.indent(tree, space="\t")
    os.makedirs(os.path.dirname(THUNAR_FILE), exist_ok=True)
    write_private(THUNAR_FILE, '<?xml version="1.0" encoding="UTF-8"?>\n'
                  + ET.tostring(tree.getroot(), encoding="unicode") + "\n")


def _thunar_command(launcher, action, many):
    quoted = "'" + launcher.replace("'", "'\\''") + "'"
    # %F: every selected item; %f: the action is offered for a single item only
    return f"{quoted} {action} -- {'%F' if many else '%f'}"


def _thunar_ours():
    """{unique id: (name, command)} of our actions in Thunar's file."""
    try:
        root = ET.parse(THUNAR_FILE).getroot()
    except (OSError, ET.ParseError):
        return {}
    return {a.findtext("unique-id"): (a.findtext("name"), a.findtext("command")) for a in root.findall("action") if _ours(a)}


def thunar_stale(launcher):
    """True when some of our actions are installed but not as this version, in this language, would
    write them. Actions the user took out are not missed: they stay out."""
    have = _thunar_ours()
    wanted = {_ID + action: (label, _thunar_command(launcher, action, many))
              for action, label, _icon, many in THUNAR_ACTIONS}
    return any(wanted.get(uid) != value for uid, value in have.items())


def install_thunar(launcher, only=None):
    """Add (or refresh) the rclonefox actions, keeping every other custom action as it is.

    only: the unique ids to write (the ones the user kept), instead of all of them."""
    tree, existed = _thunar_tree()
    root = tree.getroot()
    for old in [a for a in root.findall("action") if _ours(a)]:
        root.remove(old)
    for action, label, icon, many in THUNAR_ACTIONS:
        if only is not None and _ID + action not in only:
            continue
        el = ET.SubElement(root, "action")
        fields = [("icon", icon), ("name", label), ("submenu", "rclonefox"), ("unique-id", _ID + action),
                  ("command", _thunar_command(launcher, action, many)),
                  ("description", "rclonefox: " + label), ("range", "*"), ("patterns", "*")]
        for tag, text in fields:
            ET.SubElement(el, tag).text = text
        for kind in _KINDS:
            ET.SubElement(el, kind)
    _write_thunar(tree, existed)
    return (tr("Added to Thunar's custom actions. Restart Thunar (thunar -q) to see the rclonefox entries in the right-click menu. They show for every folder; outside an rclone mount they do nothing."))


def remove_thunar():
    try:
        tree = ET.parse(THUNAR_FILE)
    except (OSError, ET.ParseError):
        return
    root = tree.getroot()
    for old in [a for a in root.findall("action") if _ours(a)]:
        root.remove(old)
    _write_thunar(tree, True)


# ---------------------------------------------------------------- Nautilus
def nautilus_present():
    return bool(shutil.which("nautilus"))


def nautilus_python_present():
    """Is the nautilus-python package there? Without it Nautilus ignores Python extensions."""
    return bool(glob.glob("/usr/lib*/nautilus/extensions-*/libnautilus-python.so")
                or glob.glob("/usr/lib/*/nautilus/extensions-*/libnautilus-python.so"))


def nautilus_installed():
    return os.path.exists(NAUTILUS_FILE)


def install_nautilus():
    os.makedirs(os.path.dirname(NAUTILUS_FILE), exist_ok=True)
    shutil.copyfile(_EXTENSION_SOURCE, NAUTILUS_FILE)
    if os.path.isdir(_EMBLEM_SOURCE):           # the emblems are shared with the Dolphin plugin
        os.makedirs(_EMBLEM_DIR, exist_ok=True)
        for name in os.listdir(_EMBLEM_SOURCE):
            if name.endswith(".svg"):
                shutil.copyfile(os.path.join(_EMBLEM_SOURCE, name), os.path.join(_EMBLEM_DIR, name))
    note = tr("Extension installed. Restart Files (nautilus -q) to load it.")
    if not nautilus_python_present():
        note += (tr(" Nautilus only loads it once the nautilus-python package is installed (Arch: pacman -S python-nautilus)."))
    return note


def nautilus_stale():
    """True when the installed extension is a copy from another version of rclonefox."""
    try:
        return nautilus_installed() and not filecmp.cmp(_EXTENSION_SOURCE, NAUTILUS_FILE, shallow=False)
    except OSError:
        return False


def refresh_installed(launcher):
    """Bring the installed menus up to date after an update or a change of language. Returns what was redone.

    Thunar keeps the action names it was given, and GNOME Files a copy of the extension: both would
    stay as the version and the language that installed them. Nothing is added that was not there.
    """
    done = []
    if thunar_stale(launcher):
        install_thunar(launcher, only=set(_thunar_ours()))
        done.append("Thunar")
    if nautilus_stale():
        install_nautilus()
        done.append("GNOME Files")
    return done


def remove_nautilus():
    try:
        os.unlink(NAUTILUS_FILE)
    except OSError:
        pass


# ------------------------------------------------------------ command line
MANAGERS = ("dolphin", "thunar", "nautilus")


SANDBOXED = ("File managers cannot load anything from a Flatpak. For the emblems and the right-click menu, "
             "install rclonefox the ordinary way (see docs/flatpak.md).")


def command(verb, names, launcher):
    """rclonefox integrate|unintegrate dolphin|thunar|nautilus ..."""
    from . import ctl, host
    if host.IN_FLATPAK:
        print(SANDBOXED)
        return 1
    wrong = [n for n in names if n not in MANAGERS]
    if wrong or not names:
        print("Name one or more of: " + ", ".join(MANAGERS))
        return 2
    for name in names:
        try:
            if verb == "integrate":
                note = {"dolphin": ctl.install_dolphin, "thunar": lambda: install_thunar(launcher),
                        "nautilus": install_nautilus}[name]()
                print(f"{name}: {note}")
            else:
                {"dolphin": ctl.remove_dolphin, "thunar": remove_thunar, "nautilus": remove_nautilus}[name]()
                print(f"{name}: removed")
        except (RuntimeError, OSError) as e:
            print(f"{name}: failed: {e}")
            return 1
    return 0
