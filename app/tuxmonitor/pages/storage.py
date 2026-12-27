# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Gtk, Pango

from . import Page
from ..util import COLORS, fmt_bytes, fmt_rate
from ..widgets import Chart, SegmentBar, Series, card, card_header, legend_dot


class StoragePage(Page):
    name = "storage"
    title = "Storage"
    icon = "tuxmonitor-storage-symbolic"

    def __init__(self, sampler):
        super().__init__(sampler)
        h = sampler.history

        hdr, self.io_value = card_header("Disk activity", "tuxmonitor-storage-symbolic", "read")
        self.chart = Chart([Series(h("read"), COLORS["read"], "Read"),
                            Series(h("write"), COLORS["write"], "Write")],
                           min_max=100_000, points=120, height=180, formatter=fmt_rate)
        legend = Gtk.Box(spacing=16)
        self.read_leg = legend_dot(COLORS["read"], "Read")
        self.write_leg = legend_dot(COLORS["write"], "Write")
        legend.append(self.read_leg)
        legend.append(self.write_leg)
        self.content.append(card(hdr, self.chart, legend))

        self.content.append(self.section_title("Volumes"))
        self.volumes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.content.append(self.volumes)
        self._vol_rows: dict[str, tuple] = {}
        self._vol_sig = None

        self.content.append(self.section_title("Physical disks"))
        self.disks = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.disks.add_css_class("boxed-list")
        self.content.append(self.disks)
        self._disk_rows: dict[str, tuple] = {}

    def _build_volumes(self, parts):
        while (child := self.volumes.get_first_child()) is not None:
            self.volumes.remove(child)
        self._vol_rows.clear()
        for p in parts:
            icon = Gtk.Image.new_from_icon_name("tuxmonitor-storage-symbolic")
            icon.add_css_class("card-icon")
            icon.add_css_class("accent-read")
            title = Gtk.Label(label=p["mount"], xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            title.add_css_class("heading")
            sub = Gtk.Label(label=f"{p['device']}  ·  {p['fstype']}", xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            sub.add_css_class("dim-label")
            sub.add_css_class("caption")
            names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            names.append(title)
            names.append(sub)
            pct = Gtk.Label(xalign=1)
            pct.add_css_class("title-3")
            pct.add_css_class("numeric")
            head = Gtk.Box(spacing=12)
            head.append(icon)
            head.append(names)
            head.append(pct)
            bar = SegmentBar(height=10)
            detail = Gtk.Label(xalign=0)
            detail.add_css_class("caption")
            detail.add_css_class("numeric")
            self.volumes.append(card(head, bar, detail, spacing=10))
            self._vol_rows[p["mount"]] = (pct, bar, detail)

    def _disk_row(self, name):
        row = Adw_ActionRow(name)
        rate = Gtk.Label(xalign=1)
        rate.add_css_class("numeric")
        row.add_suffix(rate)
        self.disks.append(row)
        self._disk_rows[name] = (row, rate)
        return self._disk_rows[name]

    def update(self, s):
        self.io_value.set_label(fmt_rate(s.disk_read + s.disk_write))
        self.read_leg.label.set_label(f"Read {fmt_rate(s.disk_read)}")
        self.write_leg.label.set_label(f"Write {fmt_rate(s.disk_write)}")
        self.chart.queue_draw()

        sig = tuple(p["mount"] for p in s.partitions)
        if sig != self._vol_sig:
            self._vol_sig = sig
            self._build_volumes(s.partitions)
        for p in s.partitions:
            pct, bar, detail = self._vol_rows[p["mount"]]
            pct.set_label(f"{p['percent']:.0f}%")
            color = COLORS["bad"] if p["percent"] >= 90 else COLORS["warn"] if p["percent"] >= 75 else COLORS["read"]
            bar.set_segments([(p["percent"] / 100, color)])
            detail.set_label(f"{fmt_bytes(p['used'])} used  ·  {fmt_bytes(p['free'])} free  ·  {fmt_bytes(p['total'])} total")

        for name, d in sorted(s.disks.items()):
            row, rate = self._disk_rows.get(name) or self._disk_row(name)
            # The drive's own name first, the system name after its size (b6).
            row.set_title(d["model"] or f"/dev/{name}")
            parts = [fmt_bytes(d["size"]) if d["size"] else "", f"/dev/{name}" if d["model"] else "",
                     f"read {fmt_bytes(d['read_total'])}, written {fmt_bytes(d['write_total'])} since startup"]
            row.set_subtitle("  ·  ".join(p for p in parts if p))
            rate.set_label(f"R {fmt_rate(d['read'])}   W {fmt_rate(d['write'])}")


def Adw_ActionRow(name):
    from gi.repository import Adw
    row = Adw.ActionRow(title=f"/dev/{name}", use_markup=False)  # a drive's name may hold "&"
    icon = Gtk.Image.new_from_icon_name("drive-harddisk-symbolic")
    row.add_prefix(icon)
    return row
