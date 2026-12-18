# SPDX-License-Identifier: GPL-3.0-or-later
"""Sorting processes into apps, with made-up apps and processes."""

import unittest

from tuxmonitor import apps

ME = "alex"
CATALOG = apps.Catalog([
    ("google-chrome.desktop", "Google Chrome", "/usr/bin/google-chrome-stable", None, "Google-chrome"),
    # Hidden from the app grid: the same app under another ID, and helpers
    ("com.google.Chrome.desktop", "Google Chrome", "chrome", None, None, False),
    ("org.freedesktop.Xwayland.desktop", "Xwayland", "Xwayland", None, None, False),
    ("xdg-desktop-portal-gnome.desktop", "Portal", "xdg-desktop-portal-gnome", None, None, False),
    ("org.gnome.Ptyxis.desktop", "Terminal", "ptyxis", None, None),
    ("org.gnome.Nautilus.desktop", "Files", "nautilus", None, None),
    ("code.desktop", "Visual Studio Code", "/usr/share/code/code", None, "Code"),
    ("firefox_firefox.desktop", "Firefox", "firefox", None, None),
    ("some-tool.desktop", "Some Tool", "python3", None, None),  # a program that runs other programs
])


def proc(pid, name, ppid=1000, user=ME, app="", kernel=False):
    return {"pid": pid, "ppid": ppid, "name": name, "user": user, "app": app, "kernel": kernel}


def sort(procs):
    return {g.app.name: sorted(p["pid"] for p in g.procs) for g in apps.group(procs, CATALOG, ME)}


class GroupTest(unittest.TestCase):
    def test_desktop(self):
        procs = [
            proc(1, "systemd", ppid=0, user="root"),
            proc(1000, "systemd", ppid=1),
            # Chrome from its process group, under two IDs with one name
            proc(10, "chrome", app="google-chrome"), proc(11, "chrome", ppid=10, app="google-chrome"),
            proc(12, "chrome", app="com.google.Chrome"),
            # The terminal and Files are started by D-Bus, without a group of their own
            proc(20, "ptyxis"), proc(21, "ptyxis-agent", ppid=20),
            proc(22, "bash", ppid=21), proc(23, "claude", ppid=22), proc(24, "python3", ppid=23),
            proc(30, "nautilus"), proc(31, "bwrap", ppid=30), proc(32, "glycin-image-rs", ppid=31),
            # An app started from the terminal is its own app
            proc(40, "code", ppid=22), proc(41, "code", ppid=40),
            proc(50, "firefox", app="firefox_firefox"),
            # A group ID without a .desktop file, and helpers
            proc(60, "gnome-shell", app="org.gnome.Shell"), proc(61, "Xwayland", ppid=60),
            proc(62, "pipewire"), proc(63, "python3"),
            proc(64, "xdg-desktop-portal-gnome", app="xdg-desktop-portal-gnome"),
            proc(70, "NetworkManager", ppid=1, user="root"), proc(71, "kworker/0:1", ppid=2, user="root", kernel=True),
            # The root user's process in a terminal stays with the terminal
            proc(80, "sudo", ppid=22), proc(81, "apt", ppid=80, user="root"),
        ]
        self.assertEqual(sort(procs), {
            "Google Chrome": [10, 11, 12],
            "Terminal": [20, 21, 22, 23, 24, 80, 81],
            "Files": [30, 31, 32],
            "Visual Studio Code": [40, 41],
            "Firefox": [50],
            "Background": [60, 61, 62, 63, 64, 1000],
            "System": [1, 70, 71],
        })

    def test_order_apps_then_background_then_system(self):
        groups = apps.group([proc(5, "root-thing", user="root"), proc(6, "pipewire"), proc(7, "nautilus")], CATALOG, ME)
        self.assertEqual([g.kind for g in groups], ["app", apps.BACKGROUND, apps.SYSTEM])

    def test_order_of_processes_doesnt_matter(self):
        procs = [proc(24, "python3", ppid=23), proc(23, "claude", ppid=22), proc(22, "bash", ppid=21),
                 proc(21, "ptyxis-agent", ppid=20), proc(20, "ptyxis")]
        self.assertEqual(sort(procs), {"Terminal": [20, 21, 22, 23, 24]})
        self.assertEqual(sort(list(reversed(procs))), {"Terminal": [20, 21, 22, 23, 24]})

    def test_parent_loop_and_long_chain(self):
        # Linux never makes a loop, but a list read over time could seem to.
        self.assertEqual(sort([proc(50, "a", ppid=51), proc(51, "b", ppid=50)]), {"Background": [50, 51]})
        chain = [proc(20, "ptyxis")] + [proc(100 + i, "sh", ppid=(99 + i) if i else 20) for i in range(5000)]
        self.assertEqual(len(sort(chain)["Terminal"]), 5001)

    def test_no_apps(self):
        self.assertEqual(apps.group([], CATALOG, ME), [])
        self.assertIsNone(CATALOG.by_id(""))
        self.assertIsNone(CATALOG.by_program("python3"))


if __name__ == "__main__":
    unittest.main()
