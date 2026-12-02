# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk

from . import Page
from ..util import COLORS, fmt_duration, temp_color
from ..widgets import Chart, Ring, SegmentBar, Series, card, card_header, flow_append, responsive_flow

CHIP_NAMES = {
    "coretemp": "CPU (Intel)", "k10temp": "CPU (AMD)", "zenpower": "CPU (AMD)",
    "cpu_thermal": "CPU", "soc_thermal": "SoC", "acpitz": "ACPI thermal zone",
    "nvme": "NVMe drive", "amdgpu": "AMD graphics", "nouveau": "NVIDIA graphics", "radeon": "AMD graphics",
    "i915": "Intel graphics", "thinkpad": "ThinkPad", "pch_skylake": "Chipset", "pch_cannonlake": "Chipset",
    "iwlwifi_1": "Wi-Fi", "drivetemp": "SATA drive", "spd5118": "Memory module",
}


def chip_title(chip: str) -> str:
    if chip in CHIP_NAMES:
        return CHIP_NAMES[chip]
    for key, value in CHIP_NAMES.items():
        if chip.startswith(key):
            return value
    return chip


class SensorsPage(Page):
    name = "sensors"
    title = "Sensors"
    icon = "tuxmonitor-sensors-symbolic"

    def __init__(self, sampler):
        super().__init__(sampler)
        h = sampler.history

        top = responsive_flow(1, 2)
        hdr, self.temp_value = card_header("CPU temperature", "tuxmonitor-sensors-symbolic", "temp")
        self.temp_chart = Chart([Series(h("temp"), COLORS["temp"], "CPU")],
                                min_max=60, points=120, height=150, formatter=lambda v: f"{v:.0f} °C")
        flow_append(top, card(hdr, self.temp_chart))

        hdr, self.batt_value = card_header("Battery", "battery-symbolic", "good")
        self.batt_ring = Ring(COLORS["good"], size=120, thickness=11)
        self.batt_info = Gtk.Label(xalign=0, valign=Gtk.Align.CENTER, wrap=True)
        self.batt_info.add_css_class("dim-label")
        body = Gtk.Box(spacing=24)
        body.append(self.batt_ring)
        body.append(self.batt_info)
        self.batt_card = card(hdr, body)
        flow_append(top, self.batt_card)
        self.content.append(top)

        self.content.append(self.section_title("Temperatures"))
        # Two-column masonry so cards keep their natural height.
        self.chips = Gtk.Box(spacing=16, homogeneous=True)
        self.columns = [Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, valign=Gtk.Align.START)
                        for _ in range(2)]
        for col in self.columns:
            self.chips.append(col)
        self.content.append(self.chips)
        self._rows: dict[tuple[str, int], tuple] = {}
        self._sig = None

        self.fans_title = self.section_title("Fans")
        self.content.append(self.fans_title)
        self.fans = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.fans.add_css_class("boxed-list")
        self.content.append(self.fans)
        self._fan_rows: dict[str, Adw.ActionRow] = {}

        self.empty = Adw.StatusPage(icon_name="tuxmonitor-sensors-symbolic", title="No temperature sensors found",
                                    description="Install lm-sensors and run “sudo sensors-detect” to enable more sensors.")
        self.empty.set_visible(False)
        self.content.append(self.empty)

    def _rebuild(self, temps):
        for col in self.columns:
            while (child := col.get_first_child()) is not None:
                col.remove(child)
        self._rows.clear()
        weights = [0, 0]
        for chip, entries in temps.items():
            hdr, _ = card_header(chip_title(chip), "tuxmonitor-sensors-symbolic", "temp")
            sub = Gtk.Label(label=chip, xalign=0)
            sub.add_css_class("caption")
            sub.add_css_class("dim-label")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            for i, e in enumerate(entries):
                name = Gtk.Label(label=e.label or f"Sensor {i + 1}", xalign=0, width_chars=14)
                bar = SegmentBar(height=8)
                val = Gtk.Label(xalign=1, width_chars=8)
                val.add_css_class("numeric")
                row = Gtk.Box(spacing=12)
                row.append(name)
                row.append(bar)
                row.append(val)
                box.append(row)
                self._rows[(chip, i)] = (bar, val)
            target = 0 if weights[0] <= weights[1] else 1
            weights[target] += len(entries) + 3
            self.columns[target].append(card(hdr, sub, box, spacing=8))

    def update(self, s):
        # Drop unpopulated sensors that report 0 °C.
        temps = {chip: [e for e in entries if e.current and e.current > 0]
                 for chip, entries in (s.temps or {}).items()}
        temps = {chip: entries for chip, entries in temps.items() if entries}
        if s.cpu_temp is not None:
            self.temp_value.set_label(f"{s.cpu_temp:.0f} °C")
            self.temp_chart.queue_draw()

        sig = tuple((chip, len(v)) for chip, v in temps.items())
        if sig != self._sig:
            self._sig = sig
            self._rebuild(temps)
        for chip, entries in temps.items():
            for i, e in enumerate(entries):
                bar, val = self._rows[(chip, i)]
                crit = e.critical or e.high or 100
                color = temp_color(e.current)
                bar.set_segments([(e.current / crit if crit else 0, color)])
                val.set_label(f"{e.current:.0f} °C")
        self.empty.set_visible(not temps)

        b = s.battery
        holder = self.batt_card.get_parent() or self.batt_card
        holder.set_visible(b is not None)
        if b is not None:
            color = COLORS["bad"] if b.percent < 15 else COLORS["warn"] if b.percent < 30 else COLORS["good"]
            self.batt_ring.set_color(color)
            state = "Charging" if b.power_plugged else "Discharging"
            self.batt_ring.set_value(b.percent / 100, f"{b.percent:.0f}%", state.lower())
            self.batt_value.set_label(state)
            if b.power_plugged:
                info = "Plugged in"
            elif b.secsleft and b.secsleft > 0:
                info = f"{fmt_duration(b.secsleft)} remaining"
            else:
                info = "Estimating time remaining…"
            self.batt_info.set_label(info)

        fans = s.fans or {}
        self.fans_title.set_visible(bool(fans))
        self.fans.set_visible(bool(fans))
        for chip, entries in fans.items():
            for i, f in enumerate(entries):
                key = f"{chip}:{i}"
                row = self._fan_rows.get(key)
                if row is None:
                    row = Adw.ActionRow(title=f.label or f"Fan {i + 1}", subtitle=chip_title(chip))
                    row.add_prefix(Gtk.Image.new_from_icon_name("weather-windy-symbolic"))
                    lbl = Gtk.Label()
                    lbl.add_css_class("numeric")
                    row.add_suffix(lbl)
                    row.value = lbl
                    self.fans.append(row)
                    self._fan_rows[key] = row
                row.value.set_label(f"{f.current} RPM")
