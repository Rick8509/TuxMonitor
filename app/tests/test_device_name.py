# SPDX-License-Identifier: GPL-3.0-or-later
"""The computer's name as GNOME Settings shows it."""

import os
import socket
import tempfile
import unittest

from tuxmonitor.util import device_name


class DeviceNameTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "machine-info")

    def tearDown(self):
        self.dir.cleanup()

    def info(self, text):
        with open(self.path, "w") as f:
            f.write(text)
        return device_name(self.path)

    def test_name_typed_in_settings(self):
        self.assertEqual(self.info("PRETTY_HOSTNAME=Pixer\n"), "Pixer")
        self.assertEqual(self.info('CHASSIS=laptop\nPRETTY_HOSTNAME="Rick\'s ThinkPad"\n'), "Rick's ThinkPad")

    def test_falls_back_to_the_hostname(self):
        self.assertEqual(device_name(os.path.join(self.dir.name, "missing")), socket.gethostname())
        self.assertEqual(self.info("CHASSIS=laptop\n"), socket.gethostname())
        self.assertEqual(self.info('PRETTY_HOSTNAME=""\n'), socket.gethostname())
        self.assertEqual(self.info('PRETTY_HOSTNAME="unclosed\n'), socket.gethostname())


if __name__ == "__main__":
    unittest.main()
