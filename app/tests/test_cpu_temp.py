# SPDX-License-Identifier: GPL-3.0-or-later
"""Which sensor reading is "the" CPU temperature, so the Sensors page can show it once."""

import unittest
from collections import namedtuple

from tuxmonitor.sampler import cpu_temp_source

T = namedtuple("T", "label current high critical")


def t(label, current=45.0):
    return T(label, current, None, None)


class CpuTempSourceTest(unittest.TestCase):
    def test_amd_laptop(self):
        temps = {"acpitz": [t(""), t("")], "nvme": [t("Composite", 34)], "k10temp": [t("Tctl")],
                 "thinkpad": [t("CPU"), t("GPU", 0)], "amdgpu": [t("edge")]}
        self.assertEqual(cpu_temp_source(temps), ("k10temp", 0))

    def test_amd_with_core_groups(self):
        self.assertEqual(cpu_temp_source({"k10temp": [t("Tccd1"), t("Tctl"), t("Tccd2")]}), ("k10temp", 1))

    def test_intel_package(self):
        self.assertEqual(cpu_temp_source({"coretemp": [t("Core 0"), t("Package id 0"), t("Core 1")]}),
                         ("coretemp", 1))

    def test_no_cpu_chip(self):
        self.assertEqual(cpu_temp_source({"acpitz": [t(""), t("")]}), ("acpitz", 0))
        self.assertIsNone(cpu_temp_source({}))


if __name__ == "__main__":
    unittest.main()
