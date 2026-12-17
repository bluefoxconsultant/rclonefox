# SPDX-License-Identifier: GPL-3.0-or-later
"""Is the network metered, is the machine on battery? Asked from NetworkManager and UPower over D-Bus."""
from PyQt6.QtDBus import QDBusConnection, QDBusInterface
from .i18n import tr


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
