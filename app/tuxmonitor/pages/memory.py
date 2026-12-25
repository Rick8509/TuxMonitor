# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Gtk, Pango

from . import Page
from ..util import COLORS, fmt_bytes
from ..widgets import (Chart, Ring, SegmentBar, Series, StatGrid, card, card_header, flow_append,
                       full_text_on_hover, legend_dot, responsive_flow)

FREE = "#9ca3af"


class MemoryPage(Page):
    name = "memory"
    title = "Memory"
    icon = "tuxmonitor-memory-symbolic"
    needs_procs = True

    def __init__(self, sampler):
        super().__init__(sampler)
        h = sampler.history

        top = responsive_flow(1, 2)
        # RAM card with ring + composition bar
        hdr, self.ram_value = card_header("Physical memory", "tuxmonitor-memory-symbolic", "memory")
        self.ram_ring = Ring(COLORS["memory"], size=132, thickness=12)
        self.bar = SegmentBar(height=12)
        # The parts of the bar don't overlap and add up to the total. Shared
        # memory is part of "used", so it's listed under Details instead.
        self.leg = {}
        body = self._usage(self.ram_ring, self.bar, self.leg,
                           (("used", COLORS["memory"], "Used"), ("cache", COLORS["cache"], "Cache / buffers"),
                            ("free", FREE, "Free")))
        flow_append(top, card(hdr, body))

        # Swap card, built like the one above
        hdr, self.swap_value = card_header("Swap", "tuxmonitor-memory-symbolic", "swap")
        self.swap_ring = Ring(COLORS["swap"], size=132, thickness=12)
        self.swap_bar = SegmentBar(height=12)
        self.swap_leg = {}
        body = self._usage(self.swap_ring, self.swap_bar, self.swap_leg,
                           (("used", COLORS["swap"], "Used"), ("free", FREE, "Free")))
        flow_append(top, card(hdr, body))
        self.content.append(top)

        # History
        hdr, _ = card_header("History", "tuxmonitor-pulse-symbolic", "memory")
        chart = Chart([Series(h("memory"), COLORS["memory"], "RAM"),
                       Series(h("swap"), COLORS["swap"], "Swap", fill=False, width=1.5)],
                      maximum=100, points=120, height=180, formatter=lambda v: f"{v:.0f}%")
        self.chart = chart
        legend = Gtk.Box(spacing=16)
        legend.append(legend_dot(COLORS["memory"], "RAM"))
        legend.append(legend_dot(COLORS["swap"], "Swap"))
        self.content.append(card(hdr, chart, legend))

        # Details + top consumers
        bottom = responsive_flow(1, 2)
        self.stats = StatGrid(columns=2)
        for key, title in (("total", "Total"), ("used", "Used"), ("available", "Available"), ("free", "Free"),
                           ("cached", "Cached"), ("buffers", "Buffers"), ("shared", "Shared"), ("active", "Active")):
            self.stats.add(key, title)
        hdr, _ = card_header("Details", "tuxmonitor-system-symbolic", "memory")
        flow_append(bottom, card(hdr, self.stats))

        hdr, _ = card_header("Largest processes", "tuxmonitor-processes-symbolic", "memory")
        self.top_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.top_rows = []
        for _ in range(8):
            row = Gtk.Box(spacing=10)
            name = full_text_on_hover(Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            bar = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER)
            bar.set_size_request(90, -1)
            bar.add_css_class("thin-level")
            bar.add_css_class("level-memory")
            val = Gtk.Label(xalign=1, width_chars=9)
            val.add_css_class("numeric")
            for w in (name, bar, val):
                row.append(w)
            self.top_box.append(row)
            self.top_rows.append((row, name, bar, val))
        flow_append(bottom, card(hdr, self.top_box))
        self.content.append(bottom)

    @staticmethod
    def _usage(ring, bar, legend_labels, parts) -> Gtk.Box:
        """A ring, and a bar with a legend for its parts."""
        legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=12)
        for key, color, text in parts:
            dot = legend_dot(color, text)
            legend.append(dot)
            legend_labels[key] = (dot, text, color)
        body = Gtk.Box(spacing=24)
        body.append(ring)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, hexpand=True, valign=Gtk.Align.CENTER)
        right.append(bar)
        right.append(legend)
        body.append(right)
        return body

    @staticmethod
    def _show_parts(bar, legend_labels, total, values) -> None:
        bar.set_segments([(values[key] / total, color) for key, (_, _, color) in legend_labels.items()]
                         if total else [])
        for key, (dot, text, _) in legend_labels.items():
            dot.label.set_label(f"{text}  {fmt_bytes(values[key])}")

    def update(self, s):
        m, sw = s.mem, s.swap
        used = m.total - m.available
        free = min(getattr(m, "free", 0), m.available)
        self.ram_value.set_label(f"{fmt_bytes(used)} / {fmt_bytes(m.total)}")
        self.ram_ring.set_value(m.percent / 100, f"{m.percent:.0f}%", "in use")
        # What isn't used or free is cache Linux gives back when it's needed.
        self._show_parts(self.bar, self.leg, m.total, {"used": used, "cache": m.available - free, "free": free})

        self.swap_value.set_label(f"{fmt_bytes(sw.used)} / {fmt_bytes(sw.total)}")
        if sw.total:
            self.swap_ring.set_value(sw.percent / 100, f"{sw.percent:.0f}%", "in use")
        else:
            self.swap_ring.set_value(0, "Off", "no swap")
        self._show_parts(self.swap_bar, self.swap_leg, sw.total, {"used": sw.used, "free": sw.free})
        self.chart.queue_draw()

        for key in ("total", "available", "free", "cached", "buffers", "shared", "active"):
            self.stats.set(key, fmt_bytes(getattr(m, key, 0)))
        self.stats.set("used", fmt_bytes(used))

        if s.procs is not None:
            top = sorted(s.procs, key=lambda p: p["mem"], reverse=True)[:len(self.top_rows)]
            # The largest one fills its bar: next to all the memory, every
            # bar would be a few pixels long.
            largest = top[0]["mem"] if top and top[0]["mem"] else 1
            for (row, name, bar, val), p in zip(self.top_rows, top + [None] * len(self.top_rows)):
                row.set_visible(p is not None)
                if p:
                    name.set_label(p["name"])
                    bar.set_value(p["mem"] / largest)
                    val.set_label(fmt_bytes(p["mem"]))
