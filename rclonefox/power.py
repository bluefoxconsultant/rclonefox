# SPDX-License-Identifier: GPL-3.0-or-later
"""Is the network metered, is the machine on battery? Asked from NetworkManager and UPower over D-Bus.

Also asks the desktop to hold back logging out while files upload (the Inhibit portal).
"""
import os

from PyQt6.QtCore import QMetaType
from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusInterface, QDBusObjectPath
from .i18n import tr

PORTAL = "org.freedesktop.portal.Desktop"
INHIBIT_LOGOUT = 1          # the portal's flag for logging out (and so for shutting down from the session)


def _property(service, path, interface, name):
    bus = QDBusConnection.systemBus()
    if not bus.isConnected():
        return None
    reply = QDBusInterface(service, path, "org.freedesktop.DBus.Properties", bus).call("Get", interface, name)
    args = reply.arguments()
    return args[0] if args and not reply.errorName() else None


def metered():
    """True on a metered connection (or one NetworkManager guesses is metered); None if unknown."""
    value = _property("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
                      "org.freedesktop.NetworkManager", "Metered")
    return None if value is None else int(value) in (1, 3)


def on_battery():
    value = _property("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower", "OnBattery")
    return None if value is None else bool(value)


def pause_reason(cfg):
    """Why uploads should be paused right now, or None."""
    if cfg.get("pause_on_metered") and metered():
        return tr("metered connection")
    if cfg.get("pause_on_battery") and on_battery():
        return tr("running on battery")
    return None


def logout_guard_works():
    """False on Plasma: its portal only notes a request to hold back logging out, and a systemd lock
    would leave a black screen at shutdown (KDE bugs 496282, 469801). GNOME honours the portal."""
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    return "KDE" not in desktops


def hold_logout(reason):
    """Ask the desktop to warn before logging out. Returns a handle for let_logout(), or "" if refused."""
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return ""
    portal = QDBusInterface(PORTAL, "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Inhibit", bus)
    portal.setTimeout(1000)         # asked from the window's thread
    reply = portal.call("Inhibit", "", QDBusArgument(INHIBIT_LOGOUT, QMetaType.Type.UInt.value), {"reason": reason})
    args = reply.arguments()
    if reply.errorName() or not args:
        return ""
    handle = args[0]
    return handle.path() if isinstance(handle, QDBusObjectPath) else str(handle)


def let_logout(handle):
    if handle:
        request = QDBusInterface(PORTAL, handle, "org.freedesktop.portal.Request", QDBusConnection.sessionBus())
        request.setTimeout(3000)
        request.call("Close")
