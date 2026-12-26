# SPDX-License-Identifier: GPL-3.0-or-later
import os
import unittest
import xml.etree.ElementTree as ET

from . import SCRATCH  # noqa: F401  (points the program's folders at a throwaway place first)
from rclonefox import filemanagers as fm

LAUNCHER = "/usr/bin/rclonefox"
OWN = """<?xml version="1.0" encoding="UTF-8"?>
<actions><action><icon>terminal</icon><name>Open terminal here</name><unique-id>1-mine</unique-id>
<command>xterm</command></action></actions>
"""


class MenusFollowUpdates(unittest.TestCase):
    def setUp(self):
        for path in (fm.THUNAR_FILE, fm.THUNAR_FILE + ".before-rclonefox", fm.NAUTILUS_FILE):
            if os.path.exists(path):
                os.remove(path)
        os.makedirs(os.path.dirname(fm.THUNAR_FILE), exist_ok=True)

    def names(self):
        return [a.findtext("name") for a in ET.parse(fm.THUNAR_FILE).getroot().findall("action")]

    def test_nothing_installed_nothing_added(self):
        self.assertEqual(fm.refresh_installed(LAUNCHER), [])
        self.assertFalse(os.path.exists(fm.THUNAR_FILE))
        self.assertFalse(os.path.exists(fm.NAUTILUS_FILE))

    def test_thunar_with_only_your_own_actions_is_not_touched(self):
        with open(fm.THUNAR_FILE, "w") as f:
            f.write(OWN)
        self.assertEqual(fm.refresh_installed(LAUNCHER), [])
        with open(fm.THUNAR_FILE) as f:
            self.assertEqual(f.read(), OWN)

    def test_up_to_date_is_left_alone(self):
        fm.install_thunar(LAUNCHER)
        fm.install_nautilus()
        before = os.stat(fm.THUNAR_FILE).st_mtime_ns
        self.assertEqual(fm.refresh_installed(LAUNCHER), [])
        self.assertEqual(os.stat(fm.THUNAR_FILE).st_mtime_ns, before)

    def test_thunar_actions_of_an_older_version_or_language_are_rewritten(self):
        with open(fm.THUNAR_FILE, "w") as f:
            f.write(OWN)
        fm.install_thunar(LAUNCHER)
        tree = ET.parse(fm.THUNAR_FILE)
        ours = [a for a in tree.getroot().findall("action") if fm._ours(a)]
        ours[0].find("name").text = "Actualiser le dossier"            # installed in another language
        tree.getroot().remove(ours[-1])                                   # an entry this version added
        tree.write(fm.THUNAR_FILE)
        self.assertEqual(fm.refresh_installed(LAUNCHER), ["Thunar"])
        # the action taken out stays out
        self.assertEqual(self.names(), ["Open terminal here"] + [label for _a, label, _i, _m in fm.THUNAR_ACTIONS[:-1]])
        self.assertEqual(fm.refresh_installed(LAUNCHER), [])

    def test_actions_the_user_took_out_are_not_put_back(self):
        fm.install_thunar(LAUNCHER)
        tree = ET.parse(fm.THUNAR_FILE)
        for a in [a for a in tree.getroot().findall("action") if fm._ours(a)][:2]:
            tree.getroot().remove(a)
        tree.write(fm.THUNAR_FILE)
        self.assertEqual(fm.refresh_installed(LAUNCHER), [])
        self.assertEqual(len(self.names()), len(fm.THUNAR_ACTIONS) - 2)

    def test_a_moved_launcher_is_followed(self):
        fm.install_thunar("/opt/old/rclonefox")
        self.assertEqual(fm.refresh_installed(LAUNCHER), ["Thunar"])
        commands = [a.findtext("command") for a in ET.parse(fm.THUNAR_FILE).getroot().findall("action")]
        self.assertTrue(all(c.startswith("'/usr/bin/rclonefox' ") for c in commands))

    def test_the_gnome_files_extension_of_an_older_version_is_copied_again(self):
        fm.install_nautilus()
        with open(fm.NAUTILUS_FILE, "a") as f:
            f.write("\n# older version\n")
        self.assertEqual(fm.refresh_installed(LAUNCHER), ["GNOME Files"])
        with open(fm.NAUTILUS_FILE, "rb") as a, open(fm._EXTENSION_SOURCE, "rb") as b:
            self.assertEqual(a.read(), b.read())


if __name__ == "__main__":
    unittest.main()
