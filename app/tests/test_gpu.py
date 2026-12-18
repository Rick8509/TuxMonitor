# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads made-up copies of the files the graphics drivers write."""

import os
import tempfile
import unittest

from tuxmonitor import gpu


class FakeSys:
    """A /sys/class/drm and a udev folder in a temporary folder."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.drm = os.path.join(self.root, "drm")
        self.udev = os.path.join(self.root, "udev")
        os.makedirs(self.drm)
        os.makedirs(self.udev)

    def card(self, n, slot, vendor, driver, files, model=None, boot_vga="0"):
        dev = os.path.join(self.root, "pci", slot)
        os.makedirs(dev)
        os.makedirs(os.path.join(self.root, "drivers", driver), exist_ok=True)
        os.symlink(os.path.join(self.root, "drivers", driver), os.path.join(dev, "driver"))
        card = os.path.join(self.drm, f"card{n}")
        os.makedirs(card)
        os.symlink(dev, os.path.join(card, "device"))
        os.makedirs(os.path.join(self.drm, f"card{n}-HDMI-A-1"))  # a screen connector, not a chip
        self.write(card, {"device/vendor": vendor, "device/boot_vga": boot_vga, **files})
        if model:
            self.write(self.udev, {f"+pci:{slot}": f"E:ID_VENDOR_FROM_DATABASE=x\nE:ID_MODEL_FROM_DATABASE={model}\n"})
        return card

    @staticmethod
    def write(base, files):
        for name, text in files.items():
            path = os.path.join(base, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)

    def close(self):
        self._tmp.cleanup()


AMD = {
    "device/gpu_busy_percent": "37\n",
    "device/vcn_busy_percent": "5\n",
    "device/mem_info_vram_used": "853299200\n",
    "device/mem_info_vram_total": "1073741824\n",
    "device/mem_info_gtt_used": "784506880\n",
    "device/mem_info_gtt_total": "7490772992\n",
    "device/pp_dpm_sclk": "0: 200Mhz \n1: 400Mhz *\n2: 2000Mhz \n",
    "device/power/runtime_status": "active\n",
    "device/hwmon/hwmon5/freq1_input": "400000000\n",
    "device/hwmon/hwmon5/temp1_input": "44000\n",
    "device/hwmon/hwmon5/power1_input": "14000000\n",
}


class GpuTest(unittest.TestCase):
    def setUp(self):
        self.sys = FakeSys()

    def tearDown(self):
        self.sys.close()

    def find(self):
        return gpu.find(self.sys.drm, self.sys.udev)

    def test_amd(self):
        self.sys.card(1, "0000:04:00.0", "0x1002", "amdgpu", AMD, model="Barcelo", boot_vga="1")
        [g] = self.find()
        s = g.sample(10.0)
        self.assertEqual(s.name, "AMD Barcelo")
        self.assertTrue(s.readable)
        self.assertFalse(s.asleep)
        self.assertEqual((s.busy, s.video), (37, 5))
        self.assertEqual((s.vram_used, s.vram_total), (853299200, 1073741824))
        self.assertEqual((s.shared_used, s.shared_total), (784506880, 7490772992))
        self.assertEqual((s.clock, s.clock_max, s.temp, s.power), (400, 2000, 44, 14))

    def test_amd_clock_from_the_list_of_steps(self):
        files = {k: v for k, v in AMD.items() if "freq1" not in k}
        self.sys.card(0, "0000:03:00.0", "0x1002", "amdgpu", files)
        self.assertEqual(self.find()[0].sample(1.0).clock, 400)

    def test_a_switched_off_chip_is_not_read(self):
        card = self.sys.card(1, "0000:01:00.0", "0x1002", "amdgpu", AMD, model="Navi 23 [Radeon RX 6600/6600 XT/6600M]")
        self.sys.write(card, {"device/power/runtime_status": "suspended\n"})
        s = self.find()[0].sample(1.0)
        self.assertEqual(s.name, "AMD Radeon RX 6600/6600 XT/6600M")
        self.assertTrue(s.asleep)
        self.assertEqual(s.busy, 0)
        self.assertIsNone(s.temp)

    def test_intel_i915_from_idle_time(self):
        card = self.sys.card(0, "0000:00:02.0", "0x8086", "i915", {
            "gt/gt0/rc6_residency_ms": "1000\n",
            "gt/gt0/rps_act_freq_mhz": "1100\n",
            "gt/gt0/rps_RP0_freq_mhz": "1450\n",
        }, model="Alder Lake-P GT2 [Iris Xe Graphics]", boot_vga="1")
        [g] = self.find()
        first = g.sample(100.0)
        self.assertEqual(first.name, "Intel Iris Xe Graphics")
        self.assertIsNone(first.busy)  # needs two readings
        self.sys.write(card, {"gt/gt0/rc6_residency_ms": "1750\n"})  # 750 ms idle in 1 s
        s = g.sample(101.0)
        self.assertAlmostEqual(s.busy, 25)
        self.assertEqual((s.clock, s.clock_max), (1100, 1450))
        self.assertIsNone(s.vram_total)

    def test_intel_xe_and_energy(self):
        card = self.sys.card(0, "0000:03:00.0", "0x8086", "xe", {
            "device/tile0/gt0/gtidle/idle_residency_ms": "0\n",
            "device/tile0/gt0/freq0/act_freq": "2000\n",
            "device/tile0/gt0/freq0/rp0_freq": "2400\n",
            "device/hwmon/hwmon3/energy1_input": "0\n",
        })
        [g] = self.find()
        g.sample(0.0)
        self.sys.write(card, {"device/tile0/gt0/gtidle/idle_residency_ms": "1800\n",
                              "device/hwmon/hwmon3/energy1_input": "30000000\n"})
        s = g.sample(2.0)
        self.assertAlmostEqual(s.busy, 10)
        self.assertAlmostEqual(s.power, 15)
        self.assertEqual(s.name, "Intel graphics")

    def test_nvidia_is_listed_without_numbers(self):
        self.sys.card(1, "0000:01:00.0", "0x10de", "nvidia", {}, model="GA107M [GeForce RTX 3050 Mobile]")
        [g] = self.find()
        s = g.sample(1.0)
        self.assertEqual(s.name, "NVIDIA GeForce RTX 3050 Mobile")
        self.assertFalse(s.readable)
        self.assertIsNone(s.busy)

    def test_the_chip_for_the_screen_comes_first(self):
        self.sys.card(0, "0000:01:00.0", "0x10de", "nvidia", {})
        self.sys.card(1, "0000:00:02.0", "0x8086", "i915", {"gt/gt0/rc6_residency_ms": "0\n"}, boot_vga="1")
        self.assertEqual([g.vendor for g in self.find()], ["Intel", "NVIDIA"])

    def test_no_graphics_chip(self):
        self.assertEqual(self.find(), [])
        self.assertEqual(gpu.find(os.path.join(self.sys.root, "missing")), [])


if __name__ == "__main__":
    unittest.main()
