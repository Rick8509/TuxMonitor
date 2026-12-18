# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk, Pango

from . import Page
from ..util import COLORS, fmt_bytes, fmt_freq
from ..widgets import (Chart, Ring, SegmentBar, Series, StatGrid, big_value, card, card_header, flow_append,
                       legend_dot, responsive_flow)

FREE = "#9ca3af"


class GpuPage(Page):
    name = "gpu"
    title = "GPU"
    icon = "tuxmonitor-gpu-symbolic"

    def __init__(self, sampler):
        super().__init__(sampler)
        self.gpus = sampler.gpus
        self.views: list[dict | None] = []
        if not self.gpus:
            self.content.append(Adw.StatusPage(
                icon_name=self.icon, title="No graphics chip found",
                description="TuxMonitor looks for graphics chips in /sys/class/drm."))
        for i, g in enumerate(self.gpus):
            if len(self.gpus) > 1:
                self.content.append(self.section_title(g.name))
            self.views.append(self._build(i, g) if g.readable else self._unreadable(g))

    def _unreadable(self, g) -> None:
        hdr, _ = card_header(g.name if len(self.gpus) == 1 else "Usage", self.icon, "gpu")
        if g.vendor == "NVIDIA":
            why = ("NVIDIA's own driver only shares how busy the chip is through NVIDIA's tools, "
                   "which TuxMonitor doesn't use yet.")
        else:
            why = f"Its driver ({g.driver}) doesn't say how busy the chip is."
        text = Gtk.Label(label=f"TuxMonitor can show how busy AMD and Intel graphics are. {why}",
                         xalign=0, wrap=True, natural_wrap_mode=Gtk.NaturalWrapMode.WORD)
        text.add_css_class("dim-label")
        self.content.append(card(hdr, text))
        return None

    def _build(self, i: int, g) -> dict:
        h = self.sampler.history
        v: dict = {}

        # Usage over time. With more than one chip, the name is above.
        hdr, _ = card_header(g.name if len(self.gpus) == 1 else "Usage", self.icon, "gpu")
        v["value"] = big_value("gpu")
        v["sub"] = Gtk.Label(xalign=0, valign=Gtk.Align.END, margin_bottom=8, ellipsize=Pango.EllipsizeMode.END)
        v["sub"].add_css_class("dim-label")
        top = Gtk.Box(spacing=12)
        top.append(v["value"])
        top.append(v["sub"])
        series = [Series(h(f"gpu{i}"), COLORS["gpu"], "Usage")]
        legend = Gtk.Box(spacing=16)
        legend.append(legend_dot(COLORS["gpu"], "Usage"))
        if g.has_video:
            series.append(Series(h(f"gpu{i}_video"), COLORS["system"], "Video", fill=False, width=1.5))
            legend.append(legend_dot(COLORS["system"], "Video (playing and recording)"))
        v["chart"] = Chart(series, maximum=100, points=120, height=200, formatter=lambda x: f"{x:.0f}%")
        self.content.append(card(hdr, top, v["chart"], legend))

        # Details
        details = StatGrid(columns=2 if g.has_memory else 4)
        rows = [("clock", "Clock"), ("clock_max", "Top clock"), ("temp", "Temperature"), ("power", "Power")]
        if g.has_video:
            rows.append(("video", "Video engine"))
        rows.append(("driver", "Driver"))
        for key, title in rows:
            details.add(key, title)
        details.set("driver", g.driver)
        v["details"] = details
        hdr, _ = card_header("Details", "tuxmonitor-system-symbolic", "gpu")
        details_card = card(hdr, details)

        if not g.has_memory:  # Intel's built-in graphics use the computer's memory
            self.content.append(details_card)
            return v

        # Memory: the chip's own, and what it uses of the computer's
        hdr, v["mem_value"] = card_header("Memory", "tuxmonitor-memory-symbolic", "gpu")
        v["ring"] = Ring(COLORS["gpu"], size=120, thickness=11)
        bars = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, valign=Gtk.Align.CENTER)
        for key, title in (("vram", "Video memory"), ("shared", "Shared with the computer")):
            head = Gtk.Box()
            name = Gtk.Label(label=title, xalign=0, hexpand=True)
            name.add_css_class("caption-heading")
            amount = Gtk.Label(xalign=1)
            amount.add_css_class("caption")
            amount.add_css_class("numeric")
            head.append(name)
            head.append(amount)
            bar = SegmentBar(height=10)
            bars.append(head)
            bars.append(bar)
            v[key] = (bar, amount)
        body = Gtk.Box(spacing=24)
        body.append(v["ring"])
        body.append(bars)
        row = responsive_flow(1, 2)
        flow_append(row, card(hdr, body))
        flow_append(row, details_card)
        self.content.append(row)
        return v

    def subtitle(self) -> str:
        return self.gpus[0].name if len(self.gpus) == 1 else f"{len(self.gpus)} graphics chips"

    def update(self, s):
        for view, g in zip(self.views, s.gpus):
            if view is None:
                continue
            if g.asleep:
                view["value"].set_label("Off")
                view["sub"].set_label("switched off to save power")
            else:
                view["value"].set_label("–" if g.busy is None else f"{g.busy:.0f}%")
                parts = [f"video {g.video:.0f}%"] if g.video is not None else []
                if g.clock:
                    parts.append(fmt_freq(g.clock))
                view["sub"].set_label("  ·  ".join(parts))
            view["chart"].queue_draw()

            d = view["details"]
            d.set("clock", fmt_freq(g.clock))
            d.set("clock_max", fmt_freq(g.clock_max))
            d.set("temp", "–" if g.temp is None else f"{g.temp:.0f} °C")
            d.set("power", "–" if g.power is None else f"{g.power:.1f} W")
            d.set("video", "–" if g.video is None else f"{g.video:.0f}%")

            if "ring" in view and g.vram_total:
                share = g.vram_used / g.vram_total
                view["ring"].set_value(share, f"{share * 100:.0f}%", "in use")
                view["mem_value"].set_label(f"{fmt_bytes(g.vram_used)} / {fmt_bytes(g.vram_total)}")
                for key, used, total in (("vram", g.vram_used, g.vram_total),
                                         ("shared", g.shared_used, g.shared_total)):
                    bar, amount = view[key]
                    if used is None or not total:
                        continue
                    bar.set_segments([(used / total, COLORS["gpu"]), ((total - used) / total, FREE)])
                    amount.set_label(f"{fmt_bytes(used)} of {fmt_bytes(total)}")
