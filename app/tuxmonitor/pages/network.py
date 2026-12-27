# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk, Pango

from . import Page
from .. import netinfo
from ..util import COLORS, fmt_bytes, fmt_net_rate
from ..widgets import Chart, Series, StatGrid, big_value, card, card_header, legend_dot


class NetworkPage(Page):
    name = "network"
    title = "Network"
    icon = "tuxmonitor-network-symbolic"

    def __init__(self, sampler):
        super().__init__(sampler)
        h = sampler.history
        self.show_virtual = False

        hdr, _ = card_header("Throughput", "tuxmonitor-network-symbolic", "down")
        nums = Gtk.Box(spacing=36)
        for attr, label, accent in (("down", "Download", "down"), ("up", "Upload", "up")):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            t = Gtk.Label(label=label, xalign=0)
            t.add_css_class("stat-title")
            v = big_value(accent)
            box.append(t)
            box.append(v)
            nums.append(box)
            setattr(self, f"{attr}_value", v)
        self.chart = Chart([Series(h("down"), COLORS["down"], "Down"),
                            Series(h("up"), COLORS["up"], "Up")],
                           min_max=10_000, points=120, height=200, formatter=fmt_net_rate)
        legend = Gtk.Box(spacing=16)
        legend.append(legend_dot(COLORS["down"], "Download"))
        legend.append(legend_dot(COLORS["up"], "Upload"))
        self.content.append(card(hdr, nums, self.chart, legend))

        self.stats = StatGrid(columns=4)
        for key, title in (("boot_down", "Received since boot"), ("boot_up", "Sent since boot"),
                           ("sess_down", "Received this session"), ("sess_up", "Sent this session")):
            self.stats.add(key, title)
        hdr, _ = card_header("Totals", "tuxmonitor-pulse-symbolic", "down")
        self.content.append(card(hdr, self.stats))

        head = Gtk.Box()
        head.append(self.section_title("Interfaces"))
        head.get_first_child().set_hexpand(True)
        toggle = Gtk.CheckButton(label="Show virtual interfaces")
        toggle.connect("toggled", self._on_virtual)
        head.append(toggle)
        self.content.append(head)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.add_css_class("boxed-list")
        # Connected first, then not connected, then virtual ones (b5).
        self.list.set_sort_func(lambda a, b: (a.tm_order > b.tm_order) - (a.tm_order < b.tm_order))
        self.content.append(self.list)
        self.rows: dict[str, tuple] = {}

    def _on_virtual(self, btn):
        self.show_virtual = btn.get_active()
        if self.sampler.latest:
            self.update(self.sampler.latest)

    @staticmethod
    def _icon_name(name, kind):
        return netinfo.ICONS.get(kind) or (
            "network-wireless-symbolic" if name.startswith(("wl", "wlan")) else "network-wired-symbolic")

    def _row(self, name, kind, order):
        row = Adw.ExpanderRow(use_markup=False, title=netinfo.label(name, kind))
        row.tm_order = order  # the list sorts as soon as the row is added
        row.tm_icon = Gtk.Image.new_from_icon_name(self._icon_name(name, kind))
        row.add_prefix(row.tm_icon)
        rate = Gtk.Label(xalign=1)
        rate.add_css_class("numeric")
        row.add_suffix(rate)
        details = {}
        for key, title in (("addrs", "Addresses"), ("link", "Link"), ("totals", "Totals")):
            r = Adw.ActionRow(title=title)
            r.add_css_class("property")
            r.set_subtitle_selectable(True)
            row.add_row(r)
            details[key] = r
        self.list.append(row)
        self.rows[name] = (row, rate, details)
        return self.rows[name]

    def update(self, s):
        self.down_value.set_label(fmt_net_rate(s.net_down))
        self.up_value.set_label(fmt_net_rate(s.net_up))
        self.chart.queue_draw()
        sd, su = self.sampler.session_start
        self.stats.set("boot_down", fmt_bytes(s.net_total_down))
        self.stats.set("boot_up", fmt_bytes(s.net_total_up))
        self.stats.set("sess_down", fmt_bytes(max(0, s.net_total_down - sd)))
        self.stats.set("sess_up", fmt_bytes(max(0, s.net_total_up - su)))

        resort = False
        for name, d in s.ifaces.items():
            visible = self.show_virtual or not d["virtual"]
            title = netinfo.label(name, d["kind"])
            order = (d["virtual"], not d["isup"], title.casefold(), name)
            row, rate, details = self.rows.get(name) or self._row(name, d["kind"], order)
            if order != row.tm_order:
                # Connected or disconnected (or its kind just became known).
                row.tm_order = order
                row.set_title(title)
                row.tm_icon.set_from_icon_name(self._icon_name(name, d["kind"]))
                resort = True
            row.set_visible(visible)
            if not visible:
                continue
            # A plain title ("Wi-Fi") with the system name (wlp3s0) after the state.
            if d["isup"]:
                state = f"Connected to {d['wifi']}" if d["wifi"] else "Connected"
            else:
                state = "Not connected"
            extra = "virtual" if d["virtual"] else (name if title != name else "")
            row.set_subtitle(state + (f"  ·  {extra}" if extra else ""))
            rate.set_label(f"↓ {fmt_net_rate(d['down'])}   ↑ {fmt_net_rate(d['up'])}")
            addrs = [a for fam, a in d["addrs"] if fam in ("AF_INET", "AF_INET6")]
            mac = next((a for fam, a in d["addrs"] if fam == "AF_PACKET"), "")
            details["addrs"].set_subtitle("\n".join(addrs + ([f"MAC {mac}"] if mac else [])) or "None")
            speed = f"{d['speed']} Mb/s" if d["speed"] else "Unknown speed"
            details["link"].set_subtitle(f"{speed}  ·  MTU {d['mtu']}")
            details["totals"].set_subtitle(f"Received {fmt_bytes(d['recv'])}  ·  Sent {fmt_bytes(d['sent'])}")
        if resort:
            self.list.invalidate_sort()
