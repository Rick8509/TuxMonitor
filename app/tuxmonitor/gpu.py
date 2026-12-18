# SPDX-License-Identifier: GPL-3.0-or-later
"""Graphics chips: how busy they are, their memory, clock, temperature and power.

Everything comes from small files the drivers keep in /sys. AMD's driver
(amdgpu) says how busy the chip is. Intel's drivers (i915 and xe) say how
long it has been idle, and the rest of the time it was busy. Other drivers,
like NVIDIA's, don't say, so their chips are listed without numbers.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

DRM = "/sys/class/drm"
UDEV = "/run/udev/data"
VENDORS = {"0x1002": "AMD", "0x8086": "Intel", "0x10de": "NVIDIA"}

# Where Intel's drivers keep the idle time (ms), the clock and the top clock (MHz).
# Paths are relative to /sys/class/drm/cardN; "device/" ones are for the xe driver.
INTEL_IDLE = ("gt/gt0/rc6_residency_ms", "power/rc6_residency_ms", "device/tile0/gt0/gtidle/idle_residency_ms")
INTEL_CLOCK = ("gt/gt0/rps_act_freq_mhz", "gt_act_freq_mhz", "device/tile0/gt0/freq0/act_freq")
INTEL_CLOCK_MAX = ("gt/gt0/rps_RP0_freq_mhz", "gt_RP0_freq_mhz", "device/tile0/gt0/freq0/rp0_freq")


def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _num(path: str | None) -> float | None:
    text = _read(path) if path else None
    try:
        return float(text.split()[0]) if text else None
    except ValueError:
        return None


def _first(base: str, names: tuple[str, ...]) -> str | None:
    return next((os.path.join(base, n) for n in names if os.path.exists(os.path.join(base, n))), None)


@dataclass
class GpuSample:
    name: str
    readable: bool  # the driver says how busy the chip is
    asleep: bool = False  # switched off to save power; nothing is read then
    busy: float | None = None  # %
    video: float | None = None  # % of the video engine (playing and recording video)
    vram_used: float | None = None  # bytes of the chip's own memory
    vram_total: float | None = None
    shared_used: float | None = None  # bytes of the computer's memory the chip uses
    shared_total: float | None = None
    clock: float | None = None  # MHz
    clock_max: float | None = None
    temp: float | None = None  # °C
    power: float | None = None  # W


class Gpu:
    def __init__(self, card: str, udev: str = UDEV):
        self.card = card
        self.dev = os.path.join(card, "device")
        self.driver = os.path.basename(os.path.realpath(os.path.join(self.dev, "driver")))
        self.vendor = VENDORS.get(_read(os.path.join(self.dev, "vendor")) or "", "")
        self.name = gpu_name(self.dev, self.vendor, udev)
        hwmon = os.path.join(self.dev, "hwmon")
        names = sorted(os.listdir(hwmon)) if os.path.isdir(hwmon) else []
        self.hwmon = os.path.join(hwmon, names[0]) if names else None
        self.amd = os.path.exists(os.path.join(self.dev, "gpu_busy_percent"))
        self.has_video = os.path.exists(os.path.join(self.dev, "vcn_busy_percent"))
        self.has_memory = os.path.exists(os.path.join(self.dev, "mem_info_vram_total"))
        self.idle = None if self.amd else _first(card, INTEL_IDLE)
        self.readable = self.amd or self.idle is not None
        self.clock_path = None if self.amd else _first(card, INTEL_CLOCK)
        self.clock_max = self._amd_clocks()[1] if self.amd else _num(_first(card, INTEL_CLOCK_MAX))
        self._prev: dict[str, tuple[float, float]] = {}

    def _hw(self, name: str) -> float | None:
        return _num(os.path.join(self.hwmon, name)) if self.hwmon else None

    def _amd_clocks(self) -> tuple[float | None, float | None]:
        """The current and the top clock from AMD's list of clock steps."""
        steps = re.findall(r"(\d+)\s*Mhz\s*(\*?)", _read(os.path.join(self.dev, "pp_dpm_sclk")) or "", re.I)
        current = next((float(mhz) for mhz, star in steps if star), None)
        return current, max((float(mhz) for mhz, _ in steps), default=None)

    def _per_second(self, key: str, value: float | None, now: float) -> float | None:
        """How fast a counter grew since the last reading, per second."""
        prev = self._prev.get(key)
        if value is None:
            return None
        self._prev[key] = (value, now)
        if prev is None or now <= prev[1]:
            return None
        return max(0.0, (value - prev[0]) / (now - prev[1]))

    def sample(self, now: float) -> GpuSample:
        s = GpuSample(self.name, self.readable)
        if not self.readable:
            return s
        # Reading a switched-off chip would wake it up and use the battery.
        if _read(os.path.join(self.dev, "power", "runtime_status")) == "suspended":
            s.asleep, s.busy = True, 0.0
            self._prev.clear()
            return s
        d = self.dev
        if self.amd:
            s.busy = _num(os.path.join(d, "gpu_busy_percent"))
            s.video = _num(os.path.join(d, "vcn_busy_percent"))
            s.vram_used = _num(os.path.join(d, "mem_info_vram_used"))
            s.vram_total = _num(os.path.join(d, "mem_info_vram_total"))
            s.shared_used = _num(os.path.join(d, "mem_info_gtt_used"))
            s.shared_total = _num(os.path.join(d, "mem_info_gtt_total"))
            hz = self._hw("freq1_input")
            s.clock = hz / 1e6 if hz else self._amd_clocks()[0]
        else:
            idle = self._per_second("idle", _num(self.idle), now)  # ms idle per second
            if idle is not None:
                s.busy = min(100.0, max(0.0, 100 - idle / 10))
            s.clock = _num(self.clock_path)
        s.clock_max = self.clock_max
        millidegrees = self._hw("temp1_input")
        s.temp = millidegrees / 1000 if millidegrees else None
        microwatts = self._hw("power1_average") or self._hw("power1_input")
        if microwatts is None:  # Intel counts energy instead (µJ)
            microwatts = self._per_second("energy", self._hw("energy1_input"), now)
        s.power = microwatts / 1e6 if microwatts is not None else None
        return s


def gpu_name(dev: str, vendor: str, udev: str = UDEV) -> str:
    """Like "AMD Radeon RX 6600": the model from udev's list of PCI devices,
    preferring the product name in brackets."""
    model = None
    slot = os.path.basename(os.path.realpath(dev))
    for line in (_read(os.path.join(udev, f"+pci:{slot}")) or "").splitlines():
        if line.startswith("E:ID_MODEL_FROM_DATABASE="):
            model = line.split("=", 1)[1]
    if not model:
        return f"{vendor or 'Unknown'} graphics"
    bracket = re.search(r"\[([^\]]+)\]", model)
    model = bracket[1] if bracket else model
    return model if not vendor or model.startswith(vendor) else f"{vendor} {model}"


def find(drm: str = DRM, udev: str = UDEV) -> list[Gpu]:
    """Every graphics chip on a PCI bus, the ones that drive the screen first."""
    try:
        cards = sorted(n for n in os.listdir(drm) if re.fullmatch(r"card\d+", n))
    except OSError:
        return []
    gpus = []
    for name in cards:
        card = os.path.join(drm, name)
        if os.path.exists(os.path.join(card, "device", "vendor")):
            gpus.append(Gpu(card, udev))
    gpus.sort(key=lambda g: _read(os.path.join(g.dev, "boot_vga")) != "1")
    return gpus
