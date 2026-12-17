# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests that need no rclone account and no running mount. Run with: python3 -m unittest discover -s tests -t .

The program's folders (configuration, history, cache state) are pointed at a throwaway folder
before any module of the program is imported, so nothing of yours is read or written.
"""
import atexit
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRATCH = tempfile.mkdtemp(prefix="rclonefox-tests-")
atexit.register(shutil.rmtree, SCRATCH, True)
for variable, folder in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache")):
    os.environ[variable] = os.path.join(SCRATCH, folder)
    os.makedirs(os.environ[variable])
os.environ["LANGUAGE"] = "en"
sys.path.insert(0, ROOT)
