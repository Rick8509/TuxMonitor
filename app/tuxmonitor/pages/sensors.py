# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk

from . import Page
from ..util import COLORS, FanList, battery_state, fmt_duration, temp_color
from ..widgets import (Chart, MasonryLayout, Ring, SegmentBar, Series, StatGrid, card, card_header, flow_append,
                       responsive_flow)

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


def limit(entry) -> float:
    """The temperature at which a sensor's bar is full. Some drives report
    a made-up limit (65,261.85 °C) when they have none; 100 °C stands in."""
    for value in (entry.critical, entry.high):
        if value and 0 < value <= 200:
            return value
    return 100.0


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
        self.temp_chart.set_vexpand(True)  # as tall as the battery card next to it
        flow_append(top, card(hdr, self.temp_chart))

        hdr, self.batt_value = card_header("Battery", "battery-symbolic", "good")
        self.batt_ring = Ring(COLORS["good"], size=120, thickness=11)
        # Takes the free width, so it only wraps when the card is narrow.
        self.batt_info = Gtk.Label(xalign=0, valign=Gtk.Align.CENTER, wrap=True, hexpand=True)
        self.batt_info.add_css_class("dim-label")
        # How worn the battery is, and what it's doing
        self.batt_stats = StatGrid(columns=2)
        for key, title in (("health", "Health"), ("cycles", "Charge cycles"), ("holds", "Holds now / new"),
                           ("power", "Power"), ("limit", "Charges up to"), ("model", "Model")):
            self.batt_stats.add(key, title)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, hexpand=True, valign=Gtk.Align.CENTER)
        right.append(self.batt_info)
        right.append(self.batt_stats)
        body = Gtk.Box(spacing=24)
        body.append(self.batt_ring)
        body.append(right)
        self.batt_card = card(hdr, body)
        flow_append(top, self.batt_card)
        # The chart stretches within its row, but the row doesn't take the
        # page's spare height when the page is shorter than the window.
        top.set_vexpand(False)
        self.content.append(top)

        self.temps_title = self.section_title("Temperatures")
        self.content.append(self.temps_title)
        # Two columns where they fit, one on narrow windows; cards keep
        # their natural height.
        self.chips = Gtk.Box(layout_manager=MasonryLayout(columns=2, spacing=16))
        self.content.append(self.chips)
        self._rows: dict[tuple[str, int], tuple] = {}
        self._sig = None

        self.fans_title = self.section_title("Fans")
        self.content.append(self.fans_title)
        self.fans = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.fans.add_css_class("boxed-list")
        self.content.append(self.fans)
        self._fan_rows: dict[str, Adw.ActionRow] = {}
        self._fan_list = FanList()

        self.empty = Adw.StatusPage(icon_name="tuxmonitor-sensors-symbolic", title="No temperature sensors found",
                                    description="Install lm-sensors and run “sudo sensors-detect” to enable more sensors.")
        self.empty.set_visible(False)
        self.content.append(self.empty)

    def _rebuild(self, temps):
        while (child := self.chips.get_first_child()) is not None:
            self.chips.remove(child)
        self._rows.clear()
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
            self.chips.append(card(hdr, sub, box, spacing=8))

    def update(self, s):
        # Drop unpopulated sensors that report 0 °C, and the reading the
        # CPU temperature card above already shows (b7).
        temps = {chip: [e for i, e in enumerate(entries)
                        if e.current and e.current > 0 and (chip, i) != s.cpu_temp_from]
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
                bar.set_segments([(e.current / limit(e), temp_color(e.current))])
                val.set_label(f"{e.current:.0f} °C")
        # A computer whose only sensor is the one in the card above has an
        # empty list here, but it does have a sensor.
        no_sensor = not temps and s.cpu_temp is None
        self.temps_title.set_visible(bool(temps) or no_sensor)
        self.chips.set_visible(bool(temps))
        self.empty.set_visible(no_sensor)

        b = s.battery
        holder = self.batt_card.get_parent() or self.batt_card
        holder.set_visible(b is not None)
        if b is not None:
            color = COLORS["bad"] if b.percent < 15 else COLORS["warn"] if b.percent < 30 else COLORS["good"]
            self.batt_ring.set_color(color)
            state = battery_state(b)
            self.batt_ring.set_value(b.percent / 100, f"{b.percent:.0f}%", state.lower())
            self.batt_value.set_label(state)
            if b.power_plugged:
                info = "Plugged in"
            elif b.secsleft and b.secsleft > 0:
                info = f"{fmt_duration(b.secsleft)} remaining"
            else:
                info = "Estimating time remaining…"
            self.batt_info.set_label(info)
            st = self.batt_stats
            st.set("health", "–" if b.health is None else f"{b.health:.0f}% of new")
            st.set("cycles", "–" if b.cycles is None else f"{b.cycles:,}")
            if b.full and b.design:
                decimals = 1 if b.unit == "Wh" else 0
                st.set("holds", f"{b.full:,.{decimals}f} / {b.design:,.{decimals}f} {b.unit}")
            else:
                st.set("holds", "–")
            st.set("power", "–" if b.power is None else f"{b.power:.1f} W")
            st.show("limit", b.limit is not None)
            st.set("limit", f"{b.limit}%" if b.limit is not None else "")
            st.show("model", bool(b.model))
            st.set("model", b.model)

        fans = s.fans or {}
        self.fans_title.set_visible(bool(fans))
        self.fans.set_visible(bool(fans))
        for key, chip, title, rpm in self._fan_list.rows(fans):
            row = self._fan_rows.get(key)
            if row is None:
                row = Adw.ActionRow(use_markup=False, subtitle=chip_title(chip))
                row.add_prefix(Gtk.Image.new_from_icon_name("weather-windy-symbolic"))
                lbl = Gtk.Label()
                lbl.add_css_class("numeric")
                row.add_suffix(lbl)
                row.value = lbl
                self.fans.append(row)
                self._fan_rows[key] = row
            row.set_title(title)  # "Fan" becomes "Fan 1" if a second fan turns out real
            row.value.set_label(f"{rpm} RPM")
