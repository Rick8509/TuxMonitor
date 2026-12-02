# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk


class Page(Gtk.Box):
    """Base class for all pages.

    Subclasses add content to ``self.content`` and implement ``update``.
    """

    name = ""
    title = ""
    icon = ""
    needs_procs = False
    scrollable = True

    def __init__(self, sampler):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.sampler = sampler
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.content.add_css_class("page-content")
        if self.scrollable:
            clamp = Adw.Clamp(maximum_size=1280, tightening_threshold=900, child=self.content)
            scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=clamp)
            self.append(scroller)
        else:
            self.content.set_vexpand(True)
            self.append(self.content)

    def section_title(self, text: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text, xalign=0)
        lbl.add_css_class("section-title")
        return lbl

    def subtitle(self) -> str:
        return ""

    def update(self, snap) -> None:  # pragma: no cover - overridden
        pass
