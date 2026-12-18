# SPDX-License-Identifier: GPL-3.0-or-later
"""The laptop's battery: what it's doing, and how worn it is.

Read from the files Linux keeps in /sys/class/power_supply. Batteries
report either energy (µWh) or charge (µAh); both give the health: what the
battery holds when full now, compared with when it was new.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

POWER_SUPPLY = "/sys/class/power_supply"


@dataclass
class Battery:
    percent: float
    secsleft: int
    power_plugged: bool | None
    status: str  # "Charging", "Discharging", "Not charging", "Full" or "Unknown"
    health: float | None = None  # % of what it held when new
    cycles: int | None = None
    full: float | None = None  # what it holds when full now, in `unit`
    design: float | None = None  # what it held when new, in `unit`
    unit: str = "Wh"
    power: float | None = None  # W going in or out
    limit: int | None = None  # % where charging stops, on laptops that can set it
    model: str = ""


def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _num(path: str) -> float | None:
    try:
        return float(_read(path) or "")
    except ValueError:
        return None


def find(power_supply: str = POWER_SUPPLY) -> str | None:
    """The laptop's own battery. Wireless mice and keyboards are batteries
    too, but they say they belong to a device."""
    try:
        names = sorted(os.listdir(power_supply))
    except OSError:
        return None
    for name in names:
        path = os.path.join(power_supply, name)
        if _read(os.path.join(path, "type")) == "Battery" and _read(os.path.join(path, "scope")) != "Device":
            return path
    return None


def details(path: str, b: Battery) -> Battery:
    """Adds what the battery at ``path`` says about itself to ``b``."""
    def num(name):
        return _num(os.path.join(path, name))

    b.status = _read(os.path.join(path, "status")) or "Unknown"
    if b.power_plugged is None and b.status in ("Charging", "Not charging", "Full"):
        b.power_plugged = True
    for kind, unit, scale in (("energy", "Wh", 1e6), ("charge", "mAh", 1e3)):
        full, design = num(f"{kind}_full"), num(f"{kind}_full_design")
        if full and design:
            b.full, b.design, b.unit = full / scale, design / scale, unit
            b.health = full / design * 100
            break
    cycles = num("cycle_count")
    b.cycles = int(cycles) if cycles else None  # 0 means the battery doesn't count
    power = num("power_now")
    if power is None:
        current, volts = num("current_now"), num("voltage_now")
        power = current * volts / 1e6 if current is not None and volts else None
    b.power = abs(power) / 1e6 if power is not None else None
    limit = num("charge_control_end_threshold") or num("charge_stop_threshold")
    b.limit = int(limit) if limit else None
    b.model = " ".join(t for t in (_read(os.path.join(path, n)) for n in ("manufacturer", "model_name")) if t)
    return b
