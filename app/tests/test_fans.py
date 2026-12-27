# SPDX-License-Identifier: GPL-3.0-or-later
"""One fan reported twice shows once; real separate fans show each."""

import unittest
from collections import namedtuple

from tuxmonitor.util import FanList

Fan = namedtuple("Fan", "label current")


class FanListTest(unittest.TestCase):
    def test_one_fan_reported_twice_shows_once(self):
        fans = FanList()
        for rpm in (0, 3000, 2800, 0):
            self.assertEqual(fans.rows({"thinkpad": [Fan("", rpm), Fan("", rpm)]}),
                             [("thinkpad:0", "thinkpad", "Fan", rpm)])

    def test_two_real_fans_show_both_once_they_differ(self):
        fans = FanList()
        self.assertEqual(len(fans.rows({"thinkpad": [Fan("", 0), Fan("", 0)]})), 1)
        rows = fans.rows({"thinkpad": [Fan("", 2900), Fan("", 3100)]})
        self.assertEqual([r[2:] for r in rows], [("Fan 1", 2900), ("Fan 2", 3100)])
        # and they stay separate, even when they happen to match again
        self.assertEqual(len(fans.rows({"thinkpad": [Fan("", 0), Fan("", 0)]})), 2)

    def test_fans_with_their_own_labels_are_never_merged(self):
        rows = FanList().rows({"asus": [Fan("cpu_fan", 0), Fan("gpu_fan", 0)]})
        self.assertEqual([r[2] for r in rows], ["cpu_fan", "gpu_fan"])

    def test_single_fan_and_other_chips(self):
        rows = FanList().rows({"dell_smm": [Fan("", 2000)], "thinkpad": [Fan("", 0), Fan("", 0)]})
        self.assertEqual(rows, [("dell_smm:0", "dell_smm", "Fan", 2000), ("thinkpad:0", "thinkpad", "Fan", 0)])


if __name__ == "__main__":
    unittest.main()
