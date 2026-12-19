# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gio, GLib, Gtk

from . import APP_ID, APP_NAME
from .pages.cpu import CpuPage
from .pages.gpu import GpuPage
from .pages.memory import MemoryPage
from .pages.network import NetworkPage
from .pages.overview import OverviewPage
from .pages.processes import ProcessesPage
from .pages.sensors import SensorsPage
from .pages.storage import StoragePage
from .pages.system import SystemPage
from .util import fmt_net_rate
from .widgets import Chart

PAGE_ORDER = ["overview", "processes", "cpu", "memory", "gpu", "storage", "network", "sensors", "system"]


class TuxMonitorWindow(Adw.ApplicationWindow):
    def __init__(self, app, sampler, config):
        super().__init__(application=app, title=APP_NAME)
        self.sampler = sampler
        self.config = config
        self.set_default_size(config.get("width", 1180), config.get("height", 800))
        self.set_size_request(360, 480)
        if config.get("maximized"):
            self.maximize()

        self.toasts = Adw.ToastOverlay()
        self.split = Adw.NavigationSplitView(min_sidebar_width=210, max_sidebar_width=250, sidebar_width_fraction=0.22)
        self.toasts.set_child(self.split)
        self.set_content(self.toasts)

        # ---- pages ----
        self.pages = {
            "overview": OverviewPage(sampler, self.show_page),
            "processes": ProcessesPage(sampler, self.toast, config),
            "cpu": CpuPage(sampler),
            "memory": MemoryPage(sampler),
            "gpu": GpuPage(sampler),
            "storage": StoragePage(sampler),
            "network": NetworkPage(sampler),
            "sensors": SensorsPage(sampler),
            "system": SystemPage(sampler, self.toast),
        }

        # ---- sidebar ----
        self.sidebar_list = Gtk.ListBox()
        self.sidebar_list.add_css_class("navigation-sidebar")
        self.sidebar_values: dict[str, Gtk.Label] = {}
        self._rows: dict[str, Gtk.ListBoxRow] = {}
        self._snap = None  # the last readings, for redraw()
        for i, key in enumerate(PAGE_ORDER):
            page = self.pages[key]
            box = Gtk.Box(spacing=12)
            img = Gtk.Image.new_from_icon_name(page.icon)
            label = Gtk.Label(label=page.title, xalign=0, hexpand=True)
            value = Gtk.Label(xalign=1)
            value.add_css_class("sidebar-value")
            box.append(img)
            box.append(label)
            box.append(value)
            row = Gtk.ListBoxRow(child=box)
            row.page_name = key
            row.set_tooltip_text(f"{page.title}  (Ctrl+{i + 1})")
            self.sidebar_list.append(row)
            self.sidebar_values[key] = value
            self._rows[key] = row
        self.sidebar_list.connect("row-selected", self._on_row_selected)
        self.sidebar_list.connect("row-activated", lambda *_: self.split.set_show_content(True))

        brand = Gtk.Box(spacing=8)
        logo = Gtk.Image.new_from_icon_name(APP_ID)
        logo.set_pixel_size(22)
        brand_label = Gtk.Label(label=APP_NAME)
        brand_label.add_css_class("heading")
        brand.append(logo)
        brand.append(brand_label)
        sidebar_header = Adw.HeaderBar(title_widget=brand)

        sidebar_view = Adw.ToolbarView()
        sidebar_view.add_top_bar(sidebar_header)
        sidebar_view.set_content(Gtk.ScrolledWindow(child=self.sidebar_list, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.live_label = Gtk.Label(xalign=0)
        self.live_label.add_css_class("live-footer")
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bottom.append(self._update_card())
        bottom.append(self.live_label)
        sidebar_view.add_bottom_bar(bottom)
        self.split.set_sidebar(Adw.NavigationPage(title=APP_NAME, child=sidebar_view))

        # ---- content ----
        # Not homogeneous: only the page on screen has to fit the window.
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=150,
                               hhomogeneous=False, vhomogeneous=False)
        for key in PAGE_ORDER:
            self.stack.add_named(self.pages[key], key)

        self.window_title = Adw.WindowTitle()
        header = Adw.HeaderBar(title_widget=self.window_title)

        self.pause_btn = Gtk.ToggleButton(icon_name="media-playback-pause-symbolic",
                                          tooltip_text="Pause live updates (Ctrl+P)")
        self.pause_btn.connect("toggled", self._on_pause)
        header.pack_start(self.pause_btn)

        menu = Gio.Menu()
        rate = Gio.Menu()
        for label, value in (("0.5 seconds", "0.5"), ("1 second", "1.0"), ("2 seconds", "2.0"), ("5 seconds", "5.0")):
            rate.append(label, f"app.interval::{value}")
        menu.append_submenu("Refresh Rate", rate)
        units = Gio.Menu()
        units.append("Bytes (MB/s)", "app.network-unit::bytes")
        units.append("Bits (Mb/s)", "app.network-unit::bits")
        menu.append_submenu("Network Speed", units)
        versions = Gio.Menu()
        versions.append("Check Once a Day", "app.check-updates")
        versions.append("Check Now", "app.check-now")
        menu.append_section("New Versions", versions)
        section = Gio.Menu()
        section.append("Keyboard Shortcuts", "win.shortcuts")
        section.append(f"About {APP_NAME}", "app.about")
        section.append("Quit", "app.quit")
        menu.append_section(None, section)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                       tooltip_text="Main menu"))

        content_view = Adw.ToolbarView()
        content_view.add_top_bar(header)
        content_view.set_content(self.stack)
        self.content_page = Adw.NavigationPage(title="Overview", child=content_view)
        self.split.set_content(self.content_page)

        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 760sp"))
        bp.add_setter(self.split, "collapsed", True)
        self.add_breakpoint(bp)
        # Smaller margins and padding, so pages fit down to the 360 px minimum.
        # Only one breakpoint applies at a time, so this one folds the sidebar too.
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 500sp"))
        narrow.add_setter(self.split, "collapsed", True)
        narrow.add_setter(self.pages["processes"].actions, "orientation", Gtk.Orientation.VERTICAL)
        narrow.connect("apply", lambda *_: self._set_narrow(True))
        narrow.connect("unapply", lambda *_: self._set_narrow(False))
        self.add_breakpoint(narrow)

        self._install_actions()
        for prop in ("default-width", "default-height", "maximized"):
            self.connect(f"notify::{prop}", self.remember_size)
        # Minimized or otherwise out of sight: GNOME suspends the window.
        self.connect("notify::suspended", self._on_suspended)
        sampler.connect("updated", self._on_update)
        self.show_page(config.get("page", "overview"))

    def _set_narrow(self, narrow: bool) -> None:
        if narrow:
            self.add_css_class("narrow")
        else:
            self.remove_css_class("narrow")
        self.pages["processes"].set_narrow(narrow)

    # ---------- actions ----------

    def _install_actions(self):
        page_action = Gio.SimpleAction.new("page", GLib.VariantType.new("s"))
        page_action.connect("activate", lambda _a, v: self.show_page(v.get_string()))
        self.add_action(page_action)
        app = self.get_application()
        for i, key in enumerate(PAGE_ORDER):
            app.set_accels_for_action(f"win.page::{key}", [f"<Ctrl>{i + 1}"])

        search = Gio.SimpleAction.new("search", None)
        search.connect("activate", self._on_search)
        self.add_action(search)
        app.set_accels_for_action("win.search", ["<Ctrl>f"])

        pause = Gio.SimpleAction.new("pause", None)
        pause.connect("activate", lambda *_: self.pause_btn.set_active(not self.pause_btn.get_active()))
        self.add_action(pause)
        app.set_accels_for_action("win.pause", ["<Ctrl>p"])

        shortcuts = Gio.SimpleAction.new("shortcuts", None)
        shortcuts.connect("activate", lambda *_: self._shortcuts_dialog().present(self))
        self.add_action(shortcuts)
        app.set_accels_for_action("win.shortcuts", ["<Ctrl>question"])

    def _shortcuts_dialog(self):
        dialog = Adw.ShortcutsDialog()
        nav = Adw.ShortcutsSection(title="Navigation")
        for i, key in enumerate(PAGE_ORDER):
            nav.add(Adw.ShortcutsItem.new(self.pages[key].title, f"<Ctrl>{i + 1}"))
        general = Adw.ShortcutsSection(title="General")
        for title, accel in (("Search processes", "<Ctrl>f"), ("Pause / resume updates", "<Ctrl>p"),
                             ("End selected process", "Delete"), ("Process details", "Return"),
                             ("Keyboard shortcuts", "<Ctrl>question"), ("Quit", "<Ctrl>q")):
            general.add(Adw.ShortcutsItem.new(title, accel))
        dialog.add(nav)
        dialog.add(general)
        return dialog

    def _on_search(self, *_):
        self.show_page("processes")
        self.pages["processes"].search.grab_focus()

    def _on_pause(self, btn):
        paused = btn.get_active()
        self.sampler.set_paused(paused)
        btn.set_icon_name("media-playback-start-symbolic" if paused else "media-playback-pause-symbolic")
        self._update_title()
        self._update_footer()
        if paused:
            self.toast("Live updates paused — hover the charts to inspect them")

    def toast(self, text: str, button: str | None = None, callback=None):
        toast = Adw.Toast(use_markup=False, title=text, timeout=3 if button is None else 6)
        if button:
            toast.set_button_label(button)
            toast.connect("button-clicked", lambda *_: callback())
        self.toasts.add_toast(toast)

    # ---------- a new version is out ----------

    def _update_card(self) -> Gtk.Box:
        """A card at the bottom of the sidebar, like TuxNotes': hidden until
        there's a newer version (show_update)."""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)
        card.add_css_class("update-card")
        top = Gtk.Box(spacing=6)
        self.update_title = Gtk.Label(xalign=0, hexpand=True, wrap=True)
        self.update_title.add_css_class("heading")
        close = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.START,
                           tooltip_text="Hide until the next version")
        close.add_css_class("flat")
        close.add_css_class("circular")
        close.connect("clicked", lambda *_: self.get_application().updates.dismiss())
        top.append(self.update_title)
        top.append(close)
        text = Gtk.Label(label="See what's new and download it.", xalign=0, wrap=True)
        text.add_css_class("caption")
        text.add_css_class("dim-label")
        get = Gtk.Button(label="Get It", halign=Gtk.Align.START)
        get.add_css_class("suggested-action")
        get.add_css_class("pill")
        get.connect("clicked", lambda *_: self._release and self.get_application().open_release(self._release))
        for widget in (top, text, get):
            card.append(widget)
        self.update_card = card
        self._release = None
        return card

    def show_update(self, release) -> None:
        """Show the card for ``release``, or hide it (None)."""
        self._release = release
        if release is not None:
            self.update_title.set_label(f"{APP_NAME} {release.version} is out")
        self.update_card.set_visible(release is not None)

    # ---------- navigation ----------

    def show_page(self, name: str | None):
        if name not in self.pages:
            name = "overview"
        row = self._rows[name]
        if self.sidebar_list.get_selected_row() is not row:
            self.sidebar_list.select_row(row)
        else:
            self._activate(name)
        self.split.set_show_content(True)

    def _on_row_selected(self, _lb, row):
        if row is not None:
            self._activate(row.page_name)

    def _activate(self, name: str):
        page = self.pages[name]
        self.stack.set_visible_child_name(name)
        self.content_page.set_title(page.title)
        if self.config.get("page") != name:
            self.config["page"] = name
            self.get_application().save_soon()
        self._sync_procs()
        if self.sampler.latest:
            page.update(self.sampler.latest)
        self._update_title()

    def _sync_procs(self):
        """List processes (the costly part of each refresh) only while a
        page that shows them is on screen."""
        page = self.pages[self.stack.get_visible_child_name()]
        want = page.needs_procs and not self.is_suspended()
        if want and not self.sampler.want_procs:
            self.sampler.want_procs = True
            self.sampler.request_now()
        self.sampler.want_procs = want
        latest = self.sampler.latest
        if want and self.sampler.paused and latest and latest.procs is None:
            self.sampler.refresh_procs()

    def _on_suspended(self, *_):
        self._sync_procs()
        if not self.is_suspended():
            self.sampler.request_now()  # show fresh values right away

    def _update_title(self):
        page = self.pages[self.stack.get_visible_child_name()]
        self.window_title.set_title(page.title)
        sub = "Paused" if self.sampler.paused else page.subtitle()
        self.window_title.set_subtitle(sub)

    def _update_footer(self):
        self.live_label.set_label("○ Paused" if self.sampler.paused
                                  else f"● Live · every {self.sampler.interval:g}s")

    # ---------- updates ----------

    def redraw(self):
        """Shows the last readings again, e.g. in other units (also while paused)."""
        if self._snap is not None:
            self._on_update(None, self._snap)

    def _on_update(self, _sampler, snap):
        self._snap = snap
        Chart.interval = self.sampler.interval
        v = self.sidebar_values
        v["processes"].set_label(str(snap.nprocs))
        v["cpu"].set_label(f"{snap.cpu:.0f}%")
        v["memory"].set_label(f"{snap.mem.percent:.0f}%")
        v["gpu"].set_label(f"{snap.gpu:.0f}%" if snap.gpu is not None else "")
        root = next((p for p in snap.partitions if p["mount"] == "/"), None)
        v["storage"].set_label(f"{root['percent']:.0f}%" if root else "")
        down = fmt_net_rate(snap.net_down, short=True)
        v["network"].set_label(f"↓{down}" if down else "")
        v["sensors"].set_label(f"{snap.cpu_temp:.0f}°" if snap.cpu_temp is not None else "")
        self._update_footer()

        if not self.get_visible() or self.is_suspended():
            return
        page = self.pages[self.stack.get_visible_child_name()]
        page.update(snap)
        self._update_title()

    def remember_size(self, *_):
        size = {"maximized": self.is_maximized()}
        if not self.is_maximized():
            size["width"], size["height"] = self.get_default_size()
        if any(self.config.get(k) != v for k, v in size.items()):
            self.config.update(size)
            # While the app shuts down, the window has left it already. The
            # app saves everything then anyway.
            app = self.get_application()
            if app is not None:
                app.save_soon()
