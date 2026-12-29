# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import datetime
import glob
import os
import platform
import re
import shlex
import shutil
import subprocess

import psutil
from gi.repository import Adw, Gdk, Gtk

from . import Page
from .cpu import cpu_model
from .. import __version__
from ..util import device_name, fmt_bytes, fmt_duration, fmt_installed, fmt_mem, installed_memory

PCI_VENDORS = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD", "0x1af4": "Virtio", "0x15ad": "VMware",
               "0x80ee": "VirtualBox", "0x1234": "QEMU"}


def os_release() -> dict[str, str]:
    data = {}
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            with open(path) as f:
                for line in f:
                    if "=" in line:
                        k, v = line.rstrip().split("=", 1)
                        data[k] = v.strip('"')
            break
        except OSError:
            continue
    return data


def gpus() -> list[str]:
    if shutil.which("lspci"):
        try:
            out = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=2).stdout
            found = []
            for line in out.splitlines():
                try:
                    f = [t for t in shlex.split(line) if not t.startswith("-")]
                except ValueError:
                    continue
                if len(f) >= 4 and any(k in f[1] for k in ("VGA", "3D controller", "Display")):
                    found.append(f"{_pretty_vendor(f[2])} {_bracketed(f[3])}".strip())
            if found:
                return found
        except (OSError, subprocess.SubprocessError):
            pass
    found = []
    for vendor_file in sorted(glob.glob("/sys/class/drm/card[0-9]/device/vendor")):
        try:
            with open(vendor_file) as f:
                found.append(PCI_VENDORS.get(f.read().strip(), "Unknown") + " graphics")
        except OSError:
            pass
    return found or ["Unknown"]


def _bracketed(text: str) -> str:
    """Prefer the marketing name in brackets: 'GA107M [GeForce RTX 3050]' -> 'GeForce RTX 3050'."""
    m = re.search(r"\[([^\]]+)\]", text)
    return m.group(1) if m else text


def _pretty_vendor(vendor: str) -> str:
    v = _bracketed(vendor).replace("AMD/ATI", "AMD")
    return re.sub(r"\s*(Corporation|Corp\.|, Inc\.|Inc\.)\s*", "", v).strip()


class SystemPage(Page):
    name = "system"
    title = "System"
    icon = "tuxmonitor-system-symbolic"

    def __init__(self, sampler, toast):
        super().__init__(sampler)
        self.toast = toast
        rel = os_release()

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
        hero.add_css_class("system-hero")
        logo_name = rel.get("LOGO", "")
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        logo = Gtk.Image.new_from_icon_name(logo_name if logo_name and theme.has_icon(logo_name) else "io.github.Rick8509.TuxMonitor")
        logo.set_pixel_size(96)
        name = Gtk.Label(label=rel.get("PRETTY_NAME", platform.system()))
        name.add_css_class("title-1")
        host = Gtk.Label(label=device_name())
        host.add_css_class("dim-label")
        hero.append(logo)
        hero.append(name)
        hero.append(host)
        copy = Gtk.Button(label="Copy system info", halign=Gtk.Align.CENTER, margin_top=8)
        copy.add_css_class("pill")
        copy.connect("clicked", self._copy)
        hero.append(copy)
        self.content.append(hero)

        vm = psutil.virtual_memory()
        root = psutil.disk_usage("/")
        boot = datetime.datetime.fromtimestamp(psutil.boot_time())
        installed = installed_memory(vm.total)
        memory = (f"{fmt_installed(installed)} installed, {fmt_mem(vm.total)} usable" if installed
                  else fmt_mem(vm.total))
        self.info = [
            ("Software", [
                ("Operating system", rel.get("PRETTY_NAME", platform.system())),
                ("Kernel", f"{platform.system()} {platform.release()}"),
                ("Desktop", f"{os.environ.get('XDG_CURRENT_DESKTOP', 'Unknown').replace(':', ' / ')}"),
                ("Display system", os.environ.get("XDG_SESSION_TYPE", "Unknown").title()),
                ("Device name", device_name()),
            ]),
            ("Hardware", [
                ("Processor", f"{cpu_model()}  ×  {sampler.ncpu}"),
                ("Graphics", "\n".join(gpus())),
                ("Memory", memory),
                ("System disk", fmt_bytes(root.total)),
                ("Architecture", platform.machine()),
            ]),
            ("Status", [
                ("Booted", boot.strftime("%Y-%m-%d %H:%M")),
                ("Uptime", ""),
                ("Logged-in users", ", ".join(sorted({u.name for u in psutil.users()})) or "–"),
            ]),
            ("TuxMonitor", [
                ("Version", __version__),
            ]),
        ]
        self.rows = {}
        for group_title, entries in self.info:
            group = Adw.PreferencesGroup(title=group_title)
            for title, value in entries:
                row = Adw.ActionRow(use_markup=False, title=title, subtitle=value or "–")
                row.add_css_class("property")
                row.set_subtitle_selectable(True)
                group.add(row)
                self.rows[title] = row
            self.content.append(group)

    def _text(self) -> str:
        lines = []
        for group_title, entries in self.info:
            lines.append(f"## {group_title}")
            for title, _ in entries:
                lines.append(f"{title}: {self.rows[title].get_subtitle()}")
            lines.append("")
        return "\n".join(lines).strip()

    def _copy(self, _btn):
        self.get_clipboard().set(self._text())
        self.toast("System info copied to clipboard")

    def update(self, s):
        self.rows["Uptime"].set_subtitle(fmt_duration(s.uptime))
