#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check translation catalogues against the texts the program uses.

    python3 tools/check_catalogue.py          every catalogue
    python3 tools/check_catalogue.py de it    only these

For each catalogue it reports texts that are missing, texts the program no longer uses, and
translations whose placeholders, HTML tags, line breaks, surrounding spaces or menu accelerator
differ from the English text. Exit status 1 if anything is wrong.
"""
import ast
import json
import re
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "rclonefox"
DATE_FORMAT = re.compile(r"^%[a-zA-Z]")      # strftime formats may be added per language


def used_texts():
    texts, plurals = set(), set()
    for path in ROOT.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name == "tr" and isinstance(node.args[0].value, str):
                texts.add(node.args[0].value)
            if name == "plural" and len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                plurals.add(node.args[1].value)
    return texts, plurals


def fields(text):
    try:
        return sorted(f"{name}:{spec}" for _, name, spec, _ in string.Formatter().parse(text) if name is not None)
    except ValueError:
        return ["<broken braces>"]


def problems(code, texts, plurals):
    path = ROOT / "locale" / f"{code}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"cannot read {path.name}: {e}"]
    found = []
    table = data.get("texts", {})
    for text in sorted(texts - set(table)):
        found.append(f"missing: {text!r}")
    for text in sorted(set(table) - texts):
        if not DATE_FORMAT.match(text):
            found.append(f"no longer used: {text!r}")
    for english, local in table.items():
        if english not in texts:
            continue
        if not isinstance(local, str) or not local.strip() and english.strip():
            found.append(f"empty: {english!r}")
            continue
        if fields(english) != fields(local):
            found.append(f"placeholders differ: {english!r} -> {local!r}")
        if sorted(re.findall(r"</?[a-z]+", english)) != sorted(re.findall(r"</?[a-z]+", local)):
            found.append(f"HTML tags differ: {english!r}")
        if english.count("\n") != local.count("\n"):
            found.append(f"line breaks differ: {english!r}")
        # a language may add a space of its own (French before a semicolon), never drop one
        if (english[:1] == " " and local[:1] != " ") or (english[-1:] == " " and local[-1:] != " "):
            found.append(f"leading or trailing space differs: {english!r}")
        if english.replace("&&", "").count("&") == 1 and "<" not in english and local.replace("&&", "").count("&") != 1:
            found.append(f"menu accelerator (&) missing or doubled: {english!r}")
    for word in sorted(plurals):
        forms = data.get("plurals", {}).get(word)
        if not (isinstance(forms, list) and len(forms) == 2 and all(isinstance(f, str) and f for f in forms)):
            found.append(f"plural forms missing for {word!r}")
    form = data.get("format", {})
    for key in ("name", "thousands", "decimal", "units", "months"):
        if key not in form:
            found.append(f"format.{key} missing")
    if len(form.get("months", [])) != 12:
        found.append("format.months needs 12 entries")
    return found


def main():
    texts, plurals = used_texts()
    codes = sys.argv[1:] or sorted(p.stem for p in (ROOT / "locale").glob("*.json"))
    bad = 0
    for code in codes:
        found = problems(code, texts, plurals)
        bad += len(found)
        print(f"{code}: " + (f"{len(found)} problems" if found else f"OK ({len(texts)} texts)"))
        for line in found:
            print("  " + line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
