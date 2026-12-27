# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads disk names and sizes from a made-up /sys/block."""

import os
import tempfile
import unittest

from tuxmonitor import diskinfo


class DiskInfoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def disk(self, disk, sectors, **device):
        base = os.path.join(self.root, disk)
        os.makedirs(os.path.join(base, "device"))
        with open(os.path.join(base, "size"), "w") as f:
            f.write(f"{sectors}\n")
        for key, text in device.items():
            with open(os.path.join(base, "device", key), "w") as f:
                f.write(text)

    def test_nvme(self):
        self.disk("nvme0n1", 1000215216, model="KBG5AZNT512G LA KIOXIA                  \n")
        self.assertEqual(diskinfo.model("nvme0n1", self.root), "KBG5AZNT512G LA KIOXIA")
        self.assertEqual(diskinfo.size("nvme0n1", self.root), 512110190592)

    def test_sata_drive_skips_the_ata_vendor(self):
        self.disk("sda", 976773168, vendor="ATA     \n", model="Samsung SSD 870 EVO 500GB\n")
        self.assertEqual(diskinfo.model("sda", self.root), "Samsung SSD 870 EVO 500GB")

    def test_usb_stick_adds_its_maker(self):
        self.disk("sdb", 60062500, vendor="SanDisk \n", model="Ultra           \n")
        self.assertEqual(diskinfo.model("sdb", self.root), "SanDisk Ultra")

    def test_maker_already_in_the_name(self):
        self.disk("sdc", 100, vendor="Samsung\n", model="Samsung Flash Drive\n")
        self.assertEqual(diskinfo.model("sdc", self.root), "Samsung Flash Drive")

    def test_sd_card(self):
        self.disk("mmcblk0", 124735488, name="SD64G\n")
        self.assertEqual(diskinfo.model("mmcblk0", self.root), "SD64G")

    def test_no_name(self):
        self.disk("vda", 41943040)
        self.assertIsNone(diskinfo.model("vda", self.root))
        self.assertEqual(diskinfo.size("vda", self.root), 21474836480)

    def test_missing_disk(self):
        self.assertIsNone(diskinfo.model("sdz", self.root))
        self.assertEqual(diskinfo.size("sdz", self.root), 0)


if __name__ == "__main__":
    unittest.main()
