# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads made-up copies of the files Linux keeps for batteries."""

import os
import tempfile
import unittest

from tuxmonitor import battery


class BatteryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def supply(self, name, **files):
        path = os.path.join(self.root, name)
        os.makedirs(path)
        for key, value in files.items():
            with open(os.path.join(path, key), "w") as f:
                f.write(f"{value}\n")
        return path

    def details(self, path, plugged=None):
        return battery.details(path, battery.Battery(80, 3600, plugged, ""))

    def test_energy(self):
        path = self.supply("BAT0", type="Battery", status="Charging", energy_full=36240000,
                           energy_full_design=47000000, cycle_count=786, power_now=7621000,
                           charge_control_end_threshold=80, manufacturer="SMP", model_name="L22M3PG4")
        b = self.details(path)
        self.assertEqual(b.status, "Charging")
        self.assertTrue(b.power_plugged)
        self.assertAlmostEqual(b.health, 77.1, places=1)
        self.assertEqual((b.full, b.design, b.unit), (36.24, 47.0, "Wh"))
        self.assertEqual((b.cycles, b.limit, b.model), (786, 80, "SMP L22M3PG4"))
        self.assertAlmostEqual(b.power, 7.621)

    def test_charge_and_current(self):
        path = self.supply("BAT1", type="Battery", status="Discharging", charge_full=3450000,
                           charge_full_design=4000000, cycle_count=0, current_now=-1500000,
                           voltage_now=11400000)
        b = self.details(path, plugged=False)
        self.assertFalse(b.power_plugged)
        self.assertAlmostEqual(b.health, 86.25)
        self.assertEqual((b.full, b.design, b.unit), (3450, 4000, "mAh"))
        self.assertIsNone(b.cycles)  # 0: the battery doesn't count
        self.assertAlmostEqual(b.power, 17.1)
        self.assertIsNone(b.limit)
        self.assertEqual(b.model, "")

    def test_little_information(self):
        b = self.details(self.supply("BAT0", type="Battery", status="Full"))
        self.assertTrue(b.power_plugged)
        self.assertIsNone(b.health)
        self.assertIsNone(b.power)

    def test_find_skips_mice_and_chargers(self):
        self.supply("AC", type="Mains")
        self.supply("hidpp_battery_0", type="Battery", scope="Device")
        self.assertIsNone(battery.find(self.root))
        laptop = self.supply("CMB0", type="Battery", scope="System")
        self.assertEqual(battery.find(self.root), laptop)
        self.assertIsNone(battery.find(os.path.join(self.root, "missing")))


if __name__ == "__main__":
    unittest.main()
