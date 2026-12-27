# SPDX-License-Identifier: GPL-3.0-or-later
"""Tells Wi-Fi, Ethernet and mobile broadband apart in a made-up /sys/class/net."""

import os
import tempfile
import unittest

from tuxmonitor import netinfo


class FakeNet:
    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def iface(self, name, uevent="", type_="1", device=True, extra=()):
        base = os.path.join(self.root, name)
        os.makedirs(base)
        with open(os.path.join(base, "uevent"), "w") as f:
            f.write(f"INTERFACE={name}\nIFINDEX=2\n{uevent}")
        with open(os.path.join(base, "type"), "w") as f:
            f.write(type_ + "\n")
        if device:
            os.makedirs(os.path.join(self.root, "devices", name))
            os.symlink(os.path.join(self.root, "devices", name), os.path.join(base, "device"))
        for sub in extra:
            os.makedirs(os.path.join(base, sub))

    def cleanup(self):
        self._tmp.cleanup()


class KindTest(unittest.TestCase):
    def setUp(self):
        self.net = FakeNet()
        self.addCleanup(self.net.cleanup)

    def kind(self, name):
        return netinfo.kind(name, root=self.net.root)

    def test_wifi(self):
        self.net.iface("wlp3s0", uevent="DEVTYPE=wlan\n", extra=["wireless", "phy80211"])
        self.assertEqual(self.kind("wlp3s0"), "wifi")

    def test_wifi_without_devtype(self):
        self.net.iface("wlan0", extra=["phy80211"])
        self.assertEqual(self.kind("wlan0"), "wifi")

    def test_ethernet_card_and_usb_adapter(self):
        self.net.iface("enp2s0")
        self.net.iface("enx00e04c680001")
        self.assertEqual(self.kind("enp2s0"), "ethernet")
        self.assertEqual(self.kind("enx00e04c680001"), "ethernet")

    def test_mobile_broadband(self):
        self.net.iface("wwan0", uevent="DEVTYPE=wwan\n", type_="65534")
        self.assertEqual(self.kind("wwan0"), "mobile")

    def test_made_in_software(self):
        self.net.iface("lo", type_="772", device=False)
        self.net.iface("docker0", uevent="DEVTYPE=bridge\n", device=False)
        self.net.iface("veth1a2b", device=False)
        self.net.iface("tun0", type_="65534", device=False)
        for name in ("lo", "docker0", "veth1a2b", "tun0"):
            self.assertIsNone(self.kind(name), name)

    def test_missing(self):
        self.assertIsNone(self.kind("nosuch0"))


class LabelTest(unittest.TestCase):
    def test_plain_names(self):
        self.assertEqual(netinfo.label("wlp3s0", "wifi"), "Wi-Fi")
        self.assertEqual(netinfo.label("enp2s0", "ethernet"), "Ethernet")
        self.assertEqual(netinfo.label("wwan0", "mobile"), "Mobile broadband")
        self.assertEqual(netinfo.label("docker0", None), "docker0")

    def test_ssid_text(self):
        self.assertEqual(netinfo.ssid_text([72, 111, 109, 101]), "Home")
        self.assertEqual(netinfo.ssid_text(list("Café".encode())), "Café")
        self.assertIsNone(netinfo.ssid_text([]))
        self.assertIsNone(netinfo.ssid_text(None))


if __name__ == "__main__":
    unittest.main()
