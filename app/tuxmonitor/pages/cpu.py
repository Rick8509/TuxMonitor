# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import platform

import psutil
from gi.repository import Gtk, Pango

from . import Page
from ..util import COLORS, fmt_duration, fmt_freq, usage_color
from ..widgets import Chart, Series, StatGrid, big_value, card, card_header, flow_append, legend_dot, responsive_flow


def cpu_model() -> str:
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith(("model name", "Hardware")):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "Unknown CPU"


class CorePercentLabel(Gtk.Label):
    pass


class CpuPage(Page):
    name = "cpu"
    title = "CPU"
    icon = "tuxmonitor-cpu-symbolic"

    def __init__(self, sampler):
        super().__init__(sampler)
        h = sampler.history
        self.model = cpu_model()
        self.physical = psutil.cpu_count(logical=False) or sampler.ncpu

        # Hero
        hdr, _ = card_header(self.model, "tuxmonitor-cpu-symbolic", "cpu")
        self.value = big_value("cpu")
        self.chart = Chart([Series(h("cpu"), COLORS["cpu"], "Total"),
                            Series(h("cpu_system"), COLORS["system"], "System", fill=False, width=1.5)],
                           maximum=100, points=120, height=200, formatter=lambda v: f"{v:.0f}%")
        legend = Gtk.Box(spacing=16)
        legend.append(legend_dot(COLORS["cpu"], "Total"))
        legend.append(legend_dot(COLORS["system"], "System / kernel"))
        top = Gtk.Box(spacing=12)
        top.append(self.value)
        self.value_sub = Gtk.Label(xalign=0, valign=Gtk.Align.END, margin_bottom=8, ellipsize=Pango.EllipsizeMode.END)
        self.value_sub.add_css_class("dim-label")
        top.append(self.value_sub)
        self.content.append(card(hdr, top, self.chart, legend))

        # Details
        self.stats = StatGrid(columns=4)
        for key, title in (("cores", "Cores / threads"), ("freq", "Frequency"), ("freqmax", "Max frequency"),
                           ("load", "Load average"), ("ctx", "Context switches"), ("intr", "Interrupts"),
                           ("uptime", "Uptime"), ("arch", "Architecture")):
            self.stats.add(key, title)
        self.stats.set("cores", f"{self.physical} / {sampler.ncpu}")
        self.stats.set("arch", platform.machine())
        hdr, _ = card_header("Details", "tuxmonitor-system-symbolic", "cpu")
        self.content.append(card(hdr, self.stats))

        # One tile per thread: what Linux counts as a CPU. A core runs one or
        # two of them (6 cores and 12 threads, for example).
        self.content.append(self.section_title("Per-thread usage"))
        self.cores_flow = responsive_flow(2, 8, spacing=12)
        self.cores = []
        for i in range(sampler.ncpu):
            title = Gtk.Label(label=f"Thread {i}", xalign=0, hexpand=True)
            title.add_css_class("caption-heading")
            pct = Gtk.Label(xalign=1)
            pct.add_css_class("numeric")
            pct.add_css_class("core-pct")
            head = Gtk.Box()
            head.append(title)
            head.append(pct)
            chart = Chart([Series(h(f"core{i}"), COLORS["cpu"], f"Thread {i}", width=1.5)],
                          maximum=100, points=40, height=46, grid=False, show_scale=False,
                          formatter=lambda v: f"{v:.0f}%")
            freq = Gtk.Label(xalign=0)
            freq.add_css_class("caption")
            freq.add_css_class("dim-label")
            freq.add_css_class("numeric")
            tile = card(head, chart, freq, css="core-tile", spacing=6)
            flow_append(self.cores_flow, tile)
            self.cores.append((pct, chart, freq))
        self.content.append(self.cores_flow)

    def subtitle(self):
        return f"{self.physical} cores · {self.sampler.ncpu} threads"

    def update(self, s):
        self.value.set_label(f"{s.cpu:.0f}%")
        self.value_sub.set_label(f"user {s.cpu_user:.0f}%  ·  system {s.cpu_system:.0f}%  ·  iowait {s.cpu_iowait:.0f}%")
        self.chart.queue_draw()
        self.stats.set("freq", fmt_freq(s.freq.current if s.freq else None))
        self.stats.set("freqmax", fmt_freq(s.freq.max if s.freq and s.freq.max else None))
        self.stats.set("load", "  ".join(f"{v:.2f}" for v in s.load))
        self.stats.set("ctx", f"{s.ctx_rate:,.0f}/s")
        self.stats.set("intr", f"{s.intr_rate:,.0f}/s")
        self.stats.set("uptime", fmt_duration(s.uptime))
        for i, (pct, chart, freq) in enumerate(self.cores):
            v = s.percpu[i] if i < len(s.percpu) else 0
            pct.set_label(f"{v:.0f}%")
            for c in ("hot", "warm"):
                pct.remove_css_class(c)
            if v >= 90:
                pct.add_css_class("hot")
            elif v >= 60:
                pct.add_css_class("warm")
            chart.queue_draw()
            f = s.percpu_freq[i].current if i < len(s.percpu_freq) else None
            freq.set_label(fmt_freq(f))
