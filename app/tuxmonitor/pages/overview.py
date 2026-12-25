# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Gtk, Pango

from . import Page
from ..util import COLORS, battery_state, fmt_bytes, fmt_duration, fmt_net_rate, fmt_rate, temp_color, usage_color
from ..widgets import (Chart, Ring, Series, StatGrid, card, card_header, flow_append, full_text_on_hover, legend_dot,
                       responsive_flow)


class OverviewPage(Page):
    name = "overview"
    title = "Overview"
    icon = "tuxmonitor-overview-symbolic"
    needs_procs = True

    def __init__(self, sampler, navigate):
        super().__init__(sampler)
        self.navigate = navigate
        h = sampler.history

        # ---- hero rings ----
        rings = responsive_flow(2, 4, spacing=16)
        self.rings = {}
        for key, label, color, page in (
            ("cpu", "CPU", COLORS["cpu"], "cpu"),
            ("memory", "Memory", COLORS["memory"], "memory"),
            ("disk", "Disk  /", COLORS["read"], "storage"),
            ("temp", "Temperature", COLORS["good"], "sensors"),
        ):
            ring = Ring(color, size=104)
            title = Gtk.Label(label=label)
            title.add_css_class("ring-title")
            sub = Gtk.Label(label="–", ellipsize=Pango.EllipsizeMode.END)
            sub.add_css_class("ring-sub")
            tile = card(ring, title, sub, css="ring-tile clickable", spacing=6)
            self._clickable(tile, page)
            flow_append(rings, tile)
            self.rings[key] = (ring, sub)
        self.content.append(rings)

        # ---- charts ----
        charts = responsive_flow(1, 2)

        hdr, self.cpu_value = card_header("CPU", "tuxmonitor-cpu-symbolic", "cpu")
        self.cpu_chart = Chart([Series(h("cpu"), COLORS["cpu"], "Total"),
                                Series(h("cpu_system"), COLORS["system"], "System", fill=False, width=1.5)],
                               maximum=100, formatter=lambda v: f"{v:.0f}%")
        legend = Gtk.Box(spacing=16)
        legend.append(legend_dot(COLORS["cpu"], "Total"))
        legend.append(legend_dot(COLORS["system"], "System"))
        self.cpu_detail = Gtk.Label(xalign=1, hexpand=True)
        self.cpu_detail.add_css_class("dim-label")
        self.cpu_detail.add_css_class("caption")
        legend.append(self.cpu_detail)
        c = card(hdr, self.cpu_chart, legend, css="clickable")
        self._clickable(c, "cpu")
        flow_append(charts, c)

        hdr, self.mem_value = card_header("Memory", "tuxmonitor-memory-symbolic", "memory")
        self.mem_chart = Chart([Series(h("memory"), COLORS["memory"], "RAM"),
                                Series(h("swap"), COLORS["swap"], "Swap", fill=False, width=1.5)],
                               maximum=100, formatter=lambda v: f"{v:.0f}%")
        legend = Gtk.Box(spacing=16)
        legend.append(legend_dot(COLORS["memory"], "RAM"))
        legend.append(legend_dot(COLORS["swap"], "Swap"))
        self.mem_detail = Gtk.Label(xalign=1, hexpand=True)
        self.mem_detail.add_css_class("dim-label")
        self.mem_detail.add_css_class("caption")
        legend.append(self.mem_detail)
        c = card(hdr, self.mem_chart, legend, css="clickable")
        self._clickable(c, "memory")
        flow_append(charts, c)

        hdr, self.net_value = card_header("Network", "tuxmonitor-network-symbolic", "down")
        self.net_chart = Chart([Series(h("down"), COLORS["down"], "Down"),
                                Series(h("up"), COLORS["up"], "Up")],
                               min_max=10_000, formatter=fmt_net_rate)
        legend = Gtk.Box(spacing=16)
        self.net_down_legend = legend_dot(COLORS["down"], "Down")
        self.net_up_legend = legend_dot(COLORS["up"], "Up")
        legend.append(self.net_down_legend)
        legend.append(self.net_up_legend)
        c = card(hdr, self.net_chart, legend, css="clickable")
        self._clickable(c, "network")
        flow_append(charts, c)

        hdr, self.disk_value = card_header("Disk I/O", "tuxmonitor-storage-symbolic", "read")
        self.disk_chart = Chart([Series(h("read"), COLORS["read"], "Read"),
                                 Series(h("write"), COLORS["write"], "Write")],
                                min_max=100_000, formatter=fmt_rate)
        legend = Gtk.Box(spacing=16)
        self.disk_read_legend = legend_dot(COLORS["read"], "Read")
        self.disk_write_legend = legend_dot(COLORS["write"], "Write")
        legend.append(self.disk_read_legend)
        legend.append(self.disk_write_legend)
        c = card(hdr, self.disk_chart, legend, css="clickable")
        self._clickable(c, "storage")
        flow_append(charts, c)
        self.content.append(charts)

        # ---- bottom: top processes + quick facts ----
        bottom = responsive_flow(1, 2)

        hdr, self.proc_count = card_header("Top processes", "tuxmonitor-processes-symbolic", "cpu")
        self.proc_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.proc_rows = []
        for _ in range(6):
            row = Gtk.Box(spacing=10)
            # Always asks for 10 letters of room, short name or long: the card
            # then has the same width whatever runs, so a long name can't push
            # it below "At a glance" (b3). A longer name still shows in full
            # when there's room, else it ends in "…" and shows in full on hover.
            name = full_text_on_hover(Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                                                width_chars=10, max_width_chars=10))
            bar = Gtk.LevelBar(min_value=0, max_value=100, valign=Gtk.Align.CENTER)
            bar.set_size_request(80, -1)
            bar.add_css_class("thin-level")
            cpu = Gtk.Label(xalign=1, width_chars=7)
            cpu.add_css_class("numeric")
            mem = Gtk.Label(xalign=1, width_chars=8)
            mem.add_css_class("numeric")
            mem.add_css_class("dim-label")
            for w in (name, bar, cpu, mem):
                row.append(w)
            self.proc_list.append(row)
            self.proc_rows.append((row, name, bar, cpu, mem))
        c = card(hdr, self.proc_list, css="clickable")
        self._clickable(c, "processes")
        flow_append(bottom, c)

        hdr, _ = card_header("At a glance", "tuxmonitor-system-symbolic", "cpu")
        self.facts = StatGrid(columns=2)
        self.fact_values = {}
        for key, title in (
            ("uptime", "Uptime"), ("load", "Load average"),
            ("procs", "Processes"), ("threads", "Threads"),
            ("net_total", "Downloaded since boot"), ("net_total_up", "Uploaded since boot"),
            ("battery", "Battery"), ("freq", "CPU frequency"),
        ):
            self.fact_values[key] = self.facts.add(key, title)
        flow_append(bottom, card(hdr, self.facts))
        self.content.append(bottom)

    def _clickable(self, widget, page):
        g = Gtk.GestureClick()
        g.connect("released", lambda *_: self.navigate(page))
        widget.add_controller(g)
        widget.set_cursor_from_name("pointer")

    def update(self, s):
        ncpu = self.sampler.ncpu
        # rings
        ring, sub = self.rings["cpu"]
        ring.set_color(usage_color(s.cpu))
        ring.set_value(s.cpu / 100, f"{s.cpu:.0f}%")
        sub.set_label(f"{ncpu} threads · load {s.load[0]:.2f}")

        ring, sub = self.rings["memory"]
        ring.set_value(s.mem.percent / 100, f"{s.mem.percent:.0f}%")
        sub.set_label(f"{fmt_bytes(s.mem.total - s.mem.available)} of {fmt_bytes(s.mem.total)}")

        ring, sub = self.rings["disk"]
        root = next((p for p in s.partitions if p["mount"] == "/"), s.partitions[0] if s.partitions else None)
        if root:
            ring.set_value(root["percent"] / 100, f"{root['percent']:.0f}%")
            sub.set_label(f"{fmt_bytes(root['free'])} free")

        ring, sub = self.rings["temp"]
        if s.cpu_temp is not None:
            ring.set_color(temp_color(s.cpu_temp))
            ring.set_value(min(1.0, s.cpu_temp / 100), f"{s.cpu_temp:.0f}°")
            sub.set_label("CPU package")
        else:
            ring.set_value(0, "n/a")
            sub.set_label("No sensor found")

        # charts
        self.cpu_value.set_label(f"{s.cpu:.0f}%")
        freq = s.freq.current if s.freq else None
        self.cpu_detail.set_label(f"user {s.cpu_user:.0f}% · sys {s.cpu_system:.0f}% · iowait {s.cpu_iowait:.0f}%")
        self.mem_value.set_label(f"{s.mem.percent:.0f}%")
        self.mem_detail.set_label(f"swap {fmt_bytes(s.swap.used)} / {fmt_bytes(s.swap.total)}")
        self.net_value.set_label(f"↓ {fmt_net_rate(s.net_down)}  ↑ {fmt_net_rate(s.net_up)}")
        self.net_down_legend.label.set_label(f"Down {fmt_net_rate(s.net_down)}")
        self.net_up_legend.label.set_label(f"Up {fmt_net_rate(s.net_up)}")
        self.disk_value.set_label(f"{fmt_rate(s.disk_read + s.disk_write)}")
        self.disk_read_legend.label.set_label(f"Read {fmt_rate(s.disk_read)}")
        self.disk_write_legend.label.set_label(f"Write {fmt_rate(s.disk_write)}")
        for chart in (self.cpu_chart, self.mem_chart, self.net_chart, self.disk_chart):
            chart.queue_draw()

        # top processes
        if s.procs is not None:
            top = sorted(s.procs, key=lambda p: (p["cpu"], p["mem"]), reverse=True)[:len(self.proc_rows)]
            self.proc_count.set_label(f"{s.nprocs} running")
            for (row, name, bar, cpu, mem), p in zip(self.proc_rows, top + [None] * len(self.proc_rows)):
                row.set_visible(p is not None)
                if p:
                    name.set_label(p["name"])
                    bar.set_value(min(100.0, p["cpu"]))
                    cpu.set_label(f"{p['cpu']:.1f}%")
                    mem.set_label(fmt_bytes(p["mem"]))

        # facts
        fv = self.fact_values
        fv["uptime"].set_label(fmt_duration(s.uptime))
        fv["load"].set_label("  ".join(f"{v:.2f}" for v in s.load))
        fv["procs"].set_label(str(s.nprocs))
        fv["threads"].set_label(str(s.nthreads) if s.nthreads else "–")
        fv["net_total"].set_label(fmt_bytes(s.net_total_down))
        fv["net_total_up"].set_label(fmt_bytes(s.net_total_up))
        b = s.battery
        if b is not None:
            state = battery_state(b).lower() if b.power_plugged else "on battery"
            fv["battery"].set_label(f"{b.percent:.0f}% · {state}")
        else:
            fv["battery"].set_label("None")
        fv["freq"].set_label(f"{freq / 1000:.2f} GHz" if freq else "–")
