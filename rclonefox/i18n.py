# SPDX-License-Identifier: GPL-3.0-or-later
"""Interface language. English is written in the code; other languages are catalogues in locale/.

A catalogue is locale/<code>.json: "texts" (English text -> translation), "plurals" (English word ->
[singular, plural]) and "format" (the language's own name, number separators, size units, months).
Adding a language is adding one file there.

The language is chosen once, when the program starts: "language" in the settings file ("auto" or a
code), and with "auto" whatever the desktop session uses.
"""
import json
import os
import time

_HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale")


def _read(code):
    try:
        with open(os.path.join(_HERE, code + ".json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _available():
    found = {"en": "English"}
    try:
        names = sorted(os.listdir(_HERE))
    except OSError:
        names = []
    for name in names:
        if name.endswith(".json"):
            fmt = _read(name[:-5]).get("format")
            found[name[:-5]] = str((fmt if isinstance(fmt, dict) else {}).get("name") or name[:-5])
    return found


AVAILABLE = _available()


def _wanted():
    try:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        with open(os.path.join(base, "rclonefox", "config.json")) as f:
            choice = json.load(f).get("language", "auto")
    except (OSError, ValueError, AttributeError):
        choice = "auto"
    if isinstance(choice, str) and choice in AVAILABLE:
        return choice
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for value in (os.environ.get(var) or "").split(":"):
            if value[:2].lower() in AVAILABLE:
                return value[:2].lower()
            if value:
                return "en"     # a language we do not have: English
    return "en"


def _section(data, key):
    return data[key] if isinstance(data.get(key), dict) else {}


LANGUAGE = _wanted()
_data = _read(LANGUAGE) if LANGUAGE != "en" else {}
_texts, _plurals, _format = _section(_data, "texts"), _section(_data, "plurals"), _section(_data, "format")
_units = _format.get("units") if isinstance(_format.get("units"), dict) else {}
_months = _format.get("months") if isinstance(_format.get("months"), list) and len(_format["months"]) == 12 else None


def tr(text):
    """The text in the interface language (the text itself when there is no translation)."""
    found = _texts.get(text)
    return found if isinstance(found, str) and found else text


def plural_word(word, n):
    """'file' -> 'file'/'files', or the catalogue's singular and plural."""
    forms = _plurals.get(word)
    if isinstance(forms, list) and len(forms) == 2:
        if isinstance(_format.get("singular_upto"), (int, float)):          # French: 0 and 1 are singular
            return forms[0] if abs(n) <= _format["singular_upto"] else forms[1]
        return forms[0] if n == 1 else forms[1]
    return word if n == 1 else word + "s"


def number(n):
    """12345 -> '12,345', with the language's own separator."""
    return f"{n:,}".replace(",", str(_format.get("thousands", ",")))


def decimal(text):
    """'3.4' with the language's decimal sign."""
    return text.replace(".", str(_format.get("decimal", ".")))


def unit(name):
    """'GiB' -> the language's name for the unit."""
    return str(_units.get(name, name))


def strftime(fmt, when):
    """time.strftime with the month name (%b) in the interface language."""
    fmt = tr(fmt)
    if _months and "%b" in fmt:
        fmt = fmt.replace("%b", str(_months[when.tm_mon - 1]).replace("%", "%%"))
    return time.strftime(fmt, when)


def install_qt(app):
    """Qt's own texts (OK, Cancel, Yes, No, the file chooser) in the interface language."""
    if LANGUAGE == "en":
        return
    from PyQt6.QtCore import QLibraryInfo, QLocale, QTranslator
    translator = QTranslator(app)
    if translator.load(QLocale(LANGUAGE), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
