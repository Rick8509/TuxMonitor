# SPDX-License-Identifier: GPL-3.0-or-later
"""Sizes and speeds as GNOME writes them, in bytes or (network) in bits."""

import unittest

from tuxmonitor import util


class FormatTest(unittest.TestCase):
    def tearDown(self):
        util.NET_BITS = False

    def test_sizes(self):
        self.assertEqual(util.fmt_bytes(361), "361 B")
        self.assertEqual(util.fmt_bytes(1000), "1.0 kB")
        self.assertEqual(util.fmt_bytes(999_499), "999 kB")
        self.assertEqual(util.fmt_bytes(999_500), "1.0 MB")  # not "1000 kB"
        self.assertEqual(util.fmt_bytes(12_345_678), "12.3 MB")
        self.assertEqual(util.fmt_rate(1500), "1.5 kB/s")

    def test_network_in_bytes(self):
        self.assertEqual(util.fmt_net_rate(1500), "1.5 kB/s")
        self.assertEqual(util.fmt_net_rate(361), "361 B/s")
        self.assertEqual(util.fmt_net_rate(361, short=True), "")
        self.assertEqual(util.fmt_net_rate(11_400, short=True), "11.4kB/s")

    def test_network_in_bits(self):
        util.NET_BITS = True
        self.assertEqual(util.fmt_net_rate(1500), "12.0 kb/s")
        self.assertEqual(util.fmt_net_rate(125_000), "1.0 Mb/s")
        self.assertEqual(util.fmt_net_rate(100), "800 b/s")
        self.assertEqual(util.fmt_net_rate(100, short=True), "")
        self.assertEqual(util.fmt_net_rate(361, short=True), "2.9kb/s")
        # Disk speeds and amounts stay in bytes.
        self.assertEqual(util.fmt_rate(1500), "1.5 kB/s")
        self.assertEqual(util.fmt_bytes(1500), "1.5 kB")


if __name__ == "__main__":
    unittest.main()
