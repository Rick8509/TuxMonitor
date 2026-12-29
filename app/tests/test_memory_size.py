# SPDX-License-Identifier: GPL-3.0-or-later
"""Memory counted as it's sold (in 1024s), and how much is installed."""

import os
import tempfile
import unittest

from tuxmonitor.util import fmt_bytes, fmt_installed, fmt_mem, installed_memory

GB = 1024 ** 3
# What udev keeps for /sys/devices/virtual/dmi/id on a laptop with two 8 GB modules
UDEV = """S:dmi/id
E:MEMORY_ARRAY_NUM_DEVICES=2
E:MEMORY_DEVICE_0_SIZE=8589934592
E:MEMORY_DEVICE_0_FORM_FACTOR=SODIMM
E:MEMORY_DEVICE_1_SIZE=8589934592
E:MEMORY_DEVICE_1_TYPE=DDR4
"""
USABLE = 14_981_513_216  # MemTotal on that laptop


class MemorySizeTest(unittest.TestCase):
    def test_counted_in_1024s(self):
        self.assertEqual(fmt_mem(361), "361 B")
        self.assertEqual(fmt_mem(1024), "1.0 KB")
        self.assertEqual(fmt_mem(16 * GB), "16.0 GB")
        self.assertEqual(fmt_mem(USABLE), "14.0 GB")
        self.assertEqual(fmt_mem(2_642_505_728), "2.5 GB")
        self.assertEqual(fmt_mem(1000 * 1024 ** 2), "1.0 GB")
        # disks stay in 1000s
        self.assertEqual(fmt_bytes(USABLE), "15.0 GB")

    def test_installed_as_sold(self):
        self.assertEqual(fmt_installed(16 * GB), "16 GB")
        self.assertEqual(fmt_installed(int(1.5 * GB)), "1.5 GB")

    def test_installed_from_udev(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "+dmi:id")
            with open(path, "w") as f:
                f.write(UDEV)
            self.assertEqual(installed_memory(USABLE, path), 16 * GB)
            # modules that don't add up to what Linux can use aren't believed
            self.assertIsNone(installed_memory(17 * GB, path))
            with open(path, "w") as f:
                f.write("S:dmi/id\nE:MEMORY_ARRAY_NUM_DEVICES=0\n")
            self.assertIsNone(installed_memory(USABLE, path))
            self.assertIsNone(installed_memory(USABLE, os.path.join(d, "missing")))


if __name__ == "__main__":
    unittest.main()
