# SPDX-License-Identifier: GPL-3.0-or-later
"""Formatting helpers and the shared colour palette."""

from __future__ import annotations

import re
import shlex
import socket

COLORS = {
    "cpu": "#8b7bff",
    "system": "#f472b6",
    "memory": "#2ec4b6",
    "gpu": "#84cc16",
    "swap": "#a78bfa",
    "cache": "#60a5fa",
    "down": "#4cc9f0",
    "up": "#f472b6",
    "read": "#fbbf24",
    "write": "#f97316",
    "temp": "#fb7185",
    "good": "#34d399",
    "warn": "#fb923c",
    "bad": "#f43f5e",
}


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


# Sizes and speeds as GNOME writes them (GLib's g_format_size): decimal
# units, 1 kB = 1000 B, the next unit from 1000 on.
BYTES = ("B", "kB", "MB", "GB", "TB", "PB")
BITS = ("b", "kb", "Mb", "Gb", "Tb", "Pb")
# Memory is counted as it's sold, and as GNOME Settings, Windows and macOS
# show it: 1 GB = 1024 MB = 1024³ bytes (b12). Disks and network stay in 1000s.
MEM = ("B", "KB", "MB", "GB", "TB", "PB")

# Network speeds in bytes (MB/s, the default) or bits (Mb/s): main menu →
# Network Speed.
NET_BITS = False


def _fmt(n: float, units, decimals: int, base: int = 1000) -> str:
    v = float(n)
    i = 0
    # The limits are where rounding would show "1000" or "100.0".
    while v >= 999.5 and i < len(units) - 1:
        v /= base
        i += 1
    return f"{v:.0f} {units[i]}" if i == 0 or v >= 99.95 else f"{v:.{decimals}f} {units[i]}"


def fmt_bytes(n: float, decimals: int = 1) -> str:
    return _fmt(n, BYTES, decimals)


def fmt_mem(n: float, decimals: int = 1) -> str:
    """A memory size, counted in 1024s: 16 GiB of memory is "16.0 GB"."""
    return _fmt(n, MEM, decimals, 1024)


def fmt_installed(n: float) -> str:
    """Installed memory as it's sold: "16 GB", not "16.0 GB"."""
    return fmt_mem(n).replace(".0 ", " ")


_MEM_MODULE = re.compile(r"^E:MEMORY_DEVICE_\d+_SIZE=(\d+)$")


def installed_memory(usable: float, path: str = "/run/udev/data/+dmi:id") -> int | None:
    """The memory installed in the computer, found as GNOME Settings finds
    it: the sizes of the memory modules the firmware lists, which udev keeps
    for /sys/devices/virtual/dmi/id. None where they aren't listed (many
    virtual machines) or don't add up to at least what Linux can use."""
    try:
        with open(path) as f:
            total = sum(int(m.group(1)) for line in f if (m := _MEM_MODULE.match(line.strip())))
    except (OSError, ValueError):
        return None
    return total if total >= usable else None


def fmt_rate(n: float) -> str:
    return f"{fmt_bytes(n)}/s"


def fmt_net_rate(n: float, short: bool = False) -> str:
    """A network speed (n in bytes per second), as the top bar writes it:
    from kilo on (single bytes would change every second), one decimal below
    10, whole numbers above. "0.4 kB/s", "361 kB/s", "1.2 MB/s", or "9.6 Mb/s"
    in bits. ``short`` is for the sidebar: "0.4kB/s"."""
    value, units = (n * 8, BITS) if NET_BITS else (n, BYTES)
    v = value / 1000
    i = 1
    while v >= 999.5 and i < len(units) - 1:
        v /= 1000
        i += 1
    if v >= 9.95:
        text = f"{v:.0f}"
    elif v < 0.05:
        text = "0"
    else:
        text = f"{v:.1f}"
    return f"{text}{units[i]}/s" if short else f"{text} {units[i]}/s"


def fmt_pct(v: float, decimals: int = 0) -> str:
    return f"{v:.{decimals}f}%"


def fmt_duration(seconds: float) -> str:
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d}d {h}h {m}m"
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def fmt_freq(mhz: float | None) -> str:
    if not mhz:
        return "–"
    return f"{mhz / 1000:.2f} GHz" if mhz >= 1000 else f"{mhz:.0f} MHz"


def battery_state(b) -> str:
    """What the battery is doing, as Linux reports it. "Not charging" is
    plugged in without charging, for example at a charge limit."""
    if b.power_plugged is False:
        return "Discharging"
    if b.status in ("Charging", "Discharging", "Not charging", "Full"):
        return b.status
    return "Plugged in" if b.power_plugged else "Unknown"


def temp_color(t: float | None) -> str:
    if t is None:
        return COLORS["good"]
    if t >= 85:
        return COLORS["bad"]
    if t >= 70:
        return COLORS["warn"]
    return COLORS["good"]


def usage_color(pct: float) -> str:
    if pct >= 90:
        return COLORS["bad"]
    if pct >= 75:
        return COLORS["warn"]
    return COLORS["cpu"]


class FanList:
    """Which fan rows to show. Some drivers report one fan twice: the ThinkPad
    driver offers a "second fan" on single-fan models, reading the same
    fan (b8). So the fans of one chip that carry the same label and have
    always shown exactly the same speed are shown as one "Fan". Once their
    speeds differ, they're real, separate fans, and each gets its row."""

    def __init__(self):
        self._separate: set[str] = set()

    def rows(self, fans: dict) -> list[tuple[str, str, str, int]]:
        """(key, chip, title, rpm) per row to show, from psutil's fan list."""
        out = []
        for chip, entries in fans.items():
            if len({e.label for e in entries}) > 1 or len({e.current for e in entries}) > 1:
                self._separate.add(chip)
            if chip in self._separate:
                out += [(f"{chip}:{i}", chip, e.label or f"Fan {i + 1}", e.current) for i, e in enumerate(entries)]
            elif entries:
                out.append((f"{chip}:0", chip, entries[0].label or "Fan", entries[0].current))
        return out


# Chips that measure the processor, the best first.
CPU_CHIPS = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "soc_thermal", "thinkpad", "acpitz")


def cpu_temp_source(temps: dict) -> tuple[str, int] | None:
    """The reading to show as "the" CPU temperature, as (chip, its place in
    temps[chip]): the processor's own sensor if there is one (Package on
    Intel, Tctl or Tdie on AMD), else the first reading found."""
    for chip in CPU_CHIPS:
        entries = temps.get(chip)
        if not entries:
            continue
        for i, e in enumerate(entries):
            if e.label.startswith(("Package", "Tctl", "Tdie")):
                return chip, i
        return chip, 0
    for chip, entries in temps.items():
        if entries:
            return chip, 0
    return None


def device_name(machine_info: str = "/etc/machine-info") -> str:
    """The computer's name as GNOME Settings shows it ("Device Name"): the
    name typed there (kept as PRETTY_HOSTNAME), else the hostname Linux
    makes of it ("Rick's ThinkPad" becomes "Ricks-ThinkPad")."""
    try:
        with open(machine_info) as f:
            for line in f:
                key, _, value = line.strip().partition("=")
                if key == "PRETTY_HOSTNAME":
                    name = " ".join(shlex.split(value)).strip()
                    if name:
                        return name
    except (OSError, ValueError):
        pass
    return socket.gethostname()
