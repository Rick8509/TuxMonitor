# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import datetime
import getpass
import os
import signal

import psutil
from gi.repository import Adw, Gio, GLib, GObject, Gtk, Pango

from . import Page
from .. import apps
from ..sampler import process_start
from ..util import fmt_bytes, fmt_duration
from ..widgets import full_text_on_hover

VERBS = {signal.SIGTERM: "Ended", signal.SIGKILL: "Killed", signal.SIGSTOP: "Stopped", signal.SIGCONT: "Resumed"}

# How far an open app's processes are indented: past the app's arrow.
GROUP_INDENT = 34

STATUS = {
    "running": "Running", "sleeping": "Sleeping", "idle": "Idle", "disk-sleep": "Waiting",
    "stopped": "Stopped", "tracing-stop": "Traced", "zombie": "Zombie", "dead": "Dead",
}


class ProcItem(GObject.Object):
    """One row of the list. Rows stay in place; each refresh writes the
    process that now belongs at that position into them."""

    __gtype_name__ = "TuxMonitorProcItem"

    pid = GObject.Property(type=int, default=0)
    name = GObject.Property(type=str, default="")
    user = GObject.Property(type=str, default="")
    cpu = GObject.Property(type=float, default=0.0)
    mem = GObject.Property(type=float, default=0.0)
    threads = GObject.Property(type=int, default=0)
    status = GObject.Property(type=str, default="")
    app = GObject.Property(type=str, default="")
    # In the list grouped by app: "app", "background" or "system" on an
    # app's row, "" on a process's row. An open app's processes follow it,
    # with depth 1.
    kind = GObject.Property(type=str, default="")
    group = GObject.Property(type=str, default="")
    depth = GObject.Property(type=int, default=0)
    expanded = GObject.Property(type=bool, default=False)
    count = GObject.Property(type=int, default=0)

    FIELDS = ("pid", "name", "user", "cpu", "mem", "threads", "status", "app",
              "kind", "group", "depth", "expanded", "count")
    _shown: tuple = (None,) * len(FIELDS)
    start = 0
    # Names this row's process for sure, also when its PID is reused later.
    # An app's row has ("group", its key).
    key: tuple = (0, 0)

    def show(self, p: dict) -> None:
        """Show process ``p`` in this row, notifying only what changed.
        A plain copy of the values is compared first, as reading GObject
        properties for every row each second costs real CPU."""
        self.start = p["start"]
        self.key = p.get("key") or (p["pid"], p["start"])
        new = (p["pid"], p["name"], p["user"], round(p["cpu"], 1), float(p["mem"]), p["threads"], p["status"],
               p["app"], p.get("kind", ""), p.get("group", ""), p.get("depth", 0), p.get("expanded", False),
               p.get("count", 0))
        old = self._shown
        if new == old:
            return
        self._shown = new
        for prop, before, value in zip(self.FIELDS, old, new):
            if before != value:
                self.set_property(prop, value)


class IconResolver:
    """Finds the icon for a process: the icon of the app that started it,
    or else one whose program has the process's name."""

    def __init__(self):
        self._map: dict[str, Gio.Icon] = {}
        self._cache: dict[str, Gio.Icon] = {}
        self.fallback = Gio.ThemedIcon.new("application-x-executable-symbolic")
        try:
            for app in Gio.AppInfo.get_all():
                exe = app.get_executable()
                icon = app.get_icon()
                if exe and icon:
                    self._map.setdefault(os.path.basename(exe).lower(), icon)
                    if isinstance(app, Gio.DesktopAppInfo):
                        wm = app.get_startup_wm_class()
                        if wm:
                            self._map.setdefault(wm.lower(), icon)
        except Exception:
            pass

    def lookup(self, name: str, app: str = "") -> Gio.Icon:
        icon = self._cache.get((name, app))
        if icon is None:
            icon = self._app_icon(app) or self._name_icon(name.lower())
            self._cache[(name, app)] = icon
        return icon

    @staticmethod
    def _app_icon(app: str) -> Gio.Icon | None:
        if not app:
            return None
        try:
            info = Gio.DesktopAppInfo.new(f"{app}.desktop")
        except TypeError:  # no such app
            info = None
        return info.get_icon() if info else None

    def _name_icon(self, key: str) -> Gio.Icon:
        icon = self._cache.get(key)
        if icon is None:
            icon = self._map.get(key)
            if icon is None:
                # Strip common suffixes such as "-bin", "_wrapper".
                for sep in ("-", "_", "."):
                    base = key.split(sep)[0]
                    if base in self._map:
                        icon = self._map[base]
                        break
            if icon is None:
                display = Gtk.IconTheme.get_for_display(Gdk_display())
                icon = Gio.ThemedIcon.new(key) if display.has_icon(key) else self.fallback
            self._cache[key] = icon
        return icon


def Gdk_display():
    from gi.repository import Gdk
    return Gdk.Display.get_default()


class ProcessesPage(Page):
    name = "processes"
    title = "Processes"
    icon = "tuxmonitor-processes-symbolic"
    needs_procs = True
    scrollable = False

    def __init__(self, sampler, toast, config):
        super().__init__(sampler)
        self.toast = toast
        self.config = config
        self.me = getpass.getuser()
        self.icons = IconResolver()
        self.catalog = apps.Catalog()
        self._expanded: set[str] = set()  # apps whose processes are shown
        self._members: dict[str, list[dict]] = {}  # each app's processes, at the last refresh
        self._group_icons: dict[str, Gio.Icon] = {}
        self._summary = ""
        self._procs: list[dict] = []
        self._sel_key: tuple[int, int] | None = None
        self._sort_keys: dict[Gtk.ColumnViewColumn, tuple[str, bool]] = {}

        # ---- toolbar ----
        # Narrow windows put the search on a row of its own (set_narrow).
        self.bar = bar = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.view_mode = Adw.ToggleGroup(halign=Gtk.Align.START)
        self.view_mode.add(Adw.Toggle(label="Apps", name="apps", tooltip="One row per app; open it to see its processes"))
        self.view_mode.add(Adw.Toggle(label="Processes", name="processes", tooltip="One row per process"))
        self.view_mode.set_active_name("processes" if config.get("process_view") == "processes" else "apps")
        self.view_mode.connect("notify::active-name", lambda *_: self._on_view_mode())
        self.search = Gtk.SearchEntry(placeholder_text="Search by name, PID or user", hexpand=True)
        self.search.connect("search-changed", lambda *_: self._refresh())

        self.scope = Adw.ToggleGroup(halign=Gtk.Align.END)
        self.scope.add(Adw.Toggle(label="All", name="all"))
        self.scope.add(Adw.Toggle(label="Mine", name="mine"))
        self.scope.set_active_name("all")
        self.scope.connect("notify::active-name", lambda *_: self._refresh())
        for column, widget in enumerate((self.view_mode, self.search, self.scope)):
            bar.attach(widget, column, 0, 1, 1)
        # Typing while the list or a button on this page has the keyboard
        # searches, as in GNOME's own apps.
        self.search.set_key_capture_widget(self)
        self.content.append(bar)

        # ---- model ----
        # Filtering and sorting happen in _refresh(). The list itself never
        # reorders, so it can't scroll by itself when the order changes.
        self.store = Gio.ListStore(item_type=ProcItem)
        self.view = Gtk.ColumnView(show_row_separators=False, show_column_separators=False, reorderable=False)
        self.view.add_css_class("data-table")
        self.view.add_css_class("proc-table")
        self.selection = Gtk.SingleSelection(model=self.store, autoselect=False, can_unselect=True)
        self.selection.connect("notify::selected-item", self._on_selection)
        self.view.set_model(self.selection)
        self.view.connect("activate", lambda _v, pos: self._on_activate(pos))
        self.view.get_sorter().connect("changed", lambda *_: self._refresh())

        name_col = self._name_column()
        self._column("PID", "pid", lambda v: str(v) if v else "", numeric=True, width=80)
        self._column("User", "user", str, width=110)
        cpu_col = self._column("CPU", "cpu", lambda v: f"{v:.1f} %", numeric=True, width=90)
        self._column("Memory", "mem", lambda v: fmt_bytes(v), numeric=True, width=100)
        self._column("Threads", "threads", str, numeric=True, width=80)
        self._column("Status", "status", lambda v: STATUS.get(v, v.title()), width=100)
        self.view.sort_by_column(cpu_col, Gtk.SortType.DESCENDING)
        name_col.set_expand(True)
        self._titles_over_numbers({"PID", "CPU", "Memory", "Threads"})

        scroller = Gtk.ScrolledWindow(vexpand=True, child=self.view)
        frame = Gtk.Frame(child=scroller)
        frame.add_css_class("proc-frame")
        self.content.append(frame)

        # ---- action bar ----
        # The window stacks it into two rows when narrow (see window.py).
        self.actions = actions = Gtk.Box(spacing=10)
        actions.add_css_class("proc-actions")
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.sel_title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.sel_title.add_css_class("heading")
        self.sel_sub = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.sel_sub.add_css_class("dim-label")
        self.sel_sub.add_css_class("caption")
        info.append(self.sel_title)
        info.append(self.sel_sub)
        actions.append(info)

        self.btn_details = Gtk.Button(icon_name="dialog-information-symbolic", tooltip_text="Details (Enter)")
        self.btn_details.connect("clicked", lambda *_: self._show_details())
        self.btn_pause = Gtk.Button(icon_name="media-playback-pause-symbolic", tooltip_text="Stop / continue process")
        self.btn_pause.connect("clicked", lambda *_: self._toggle_pause())
        # Kill is the red one: it can't be refused and loses unsaved work.
        # End Process only asks, so it looks like the other buttons.
        self.btn_kill = Gtk.Button(label="Kill", tooltip_text="Force quit immediately (SIGKILL)")
        self.btn_kill.add_css_class("destructive-action")
        self.btn_kill.connect("clicked", lambda *_: self._confirm(signal.SIGKILL))
        self.btn_end = Gtk.Button(label="End Process", tooltip_text="Ask the process to quit (Delete)")
        self.btn_end.connect("clicked", lambda *_: self._confirm(signal.SIGTERM))
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.END)
        for b in (self.btn_details, self.btn_pause, self.btn_kill, self.btn_end):
            b.set_valign(Gtk.Align.CENTER)
            buttons.append(b)
        actions.append(buttons)
        self.content.append(actions)
        self._on_selection()

        keys = Gtk.ShortcutController(scope=Gtk.ShortcutScope.MANAGED)
        keys.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("Delete"),
            Gtk.CallbackAction.new(lambda *_: (self._confirm(signal.SIGTERM), True)[1])))
        self.view.add_controller(keys)

    # ---------- columns ----------

    def _titles_over_numbers(self, titles: set[str]) -> None:
        """Puts the titles of the number columns on the right, over their
        numbers. GTK has no setting for this, so the titles are looked up in
        the header."""
        header = self.view.get_first_child()
        button = header.get_first_child() if header else None
        while button is not None:
            box = button.get_first_child()
            label = box.get_first_child() if isinstance(box, Gtk.Box) else None
            if isinstance(label, Gtk.Label) and label.get_label() in titles:
                box.set_halign(Gtk.Align.END)
                arrow = label.get_next_sibling()  # the sort arrow goes on the left
                if arrow is not None:
                    box.reorder_child_after(arrow, None)
            button = button.get_next_sibling()

    def _sorter_for(self, prop: str, numeric: bool):
        expr = Gtk.PropertyExpression.new(ProcItem.__gtype__, None, prop)
        if numeric:
            return Gtk.NumericSorter.new(expr)
        s = Gtk.StringSorter.new(expr)
        s.set_ignore_case(True)
        return s

    def _column(self, title, prop, fmt, numeric=False, width=-1):
        factory = Gtk.SignalListItemFactory()

        def setup(_f, li):
            lbl = full_text_on_hover(Gtk.Label(xalign=1 if numeric else 0, ellipsize=Pango.EllipsizeMode.END))
            if numeric:
                lbl.add_css_class("numeric")
            li.set_child(lbl)

        def bind(_f, li):
            lbl, item = li.get_child(), li.get_item()

            def refresh(*_):
                lbl.set_label(fmt(item.get_property(prop)))
            refresh()
            lbl._item = item
            lbl._hid = item.connect(f"notify::{prop}", refresh)

        def unbind(_f, li):
            lbl = li.get_child()
            if getattr(lbl, "_item", None) is not None:
                lbl._item.disconnect(lbl._hid)
                lbl._item = None

        factory.connect("setup", setup)
        factory.connect("bind", bind)
        factory.connect("unbind", unbind)
        col = Gtk.ColumnViewColumn(title=title, factory=factory, resizable=True)
        col.set_sorter(self._sorter_for(prop, numeric))
        self._sort_keys[col] = (prop, numeric)
        if width > 0:
            col.set_fixed_width(width)
        self.view.append_column(col)
        return col

    def _name_column(self):
        factory = Gtk.SignalListItemFactory()

        def setup(_f, li):
            box = Gtk.Box(spacing=10)
            box._item = None
            # Opens and closes an app's row
            arrow = Gtk.Button(icon_name="pan-end-symbolic", valign=Gtk.Align.CENTER)
            arrow.add_css_class("flat")
            arrow.add_css_class("proc-expander")
            arrow.connect("clicked", lambda *_: box._item is not None and self._toggle_group(box._item.props.group))
            img = Gtk.Image(pixel_size=18)
            # Keeps the name readable on narrow windows; the table scrolls sideways.
            lbl = full_text_on_hover(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, width_chars=14))
            count = Gtk.Label(xalign=0)
            count.add_css_class("dim-label")
            count.add_css_class("numeric")
            for widget in (arrow, img, lbl, count):
                box.append(widget)
            box._parts = arrow, img, lbl, count
            li.set_child(box)

        def bind(_f, li):
            box, item = li.get_child(), li.get_item()
            arrow, img, lbl, count = box._parts

            def refresh(*_):
                kind = item.props.kind
                arrow.set_visible(bool(kind))
                arrow.set_icon_name("pan-down-symbolic" if item.props.expanded else "pan-end-symbolic")
                arrow.set_tooltip_text("Hide its processes" if item.props.expanded else "Show its processes")
                # An app's processes line up under the app's icon.
                box.set_margin_start(GROUP_INDENT if item.props.depth else 0)
                lbl.set_label(item.props.name)
                lbl.set_css_classes(["proc-group-name"] if kind else [])
                count.set_visible(bool(kind))
                count.set_label(f"({item.props.count})")
                img.set_from_gicon(self._group_icons.get(item.props.group, self.icons.fallback) if kind
                                   else self.icons.lookup(item.props.name, item.props.app))
            refresh()
            box._item = item
            box._hids = [item.connect(f"notify::{prop}", refresh)
                         for prop in ("name", "app", "kind", "group", "depth", "expanded", "count")]

        def unbind(_f, li):
            box = li.get_child()
            if getattr(box, "_item", None) is not None:
                for hid in box._hids:
                    box._item.disconnect(hid)
                box._item = None

        factory.connect("setup", setup)
        factory.connect("bind", bind)
        factory.connect("unbind", unbind)
        col = Gtk.ColumnViewColumn(title="Name", factory=factory, resizable=True)
        col.set_sorter(self._sorter_for("name", False))
        self._sort_keys[col] = ("name", False)
        self.view.append_column(col)
        return col

    # ---------- filtering & selection ----------

    def set_narrow(self, narrow: bool) -> None:
        """Wide: Apps|Processes, search, All|Mine in one row. Narrow: the
        search above the two switches, so each has room for its words.

        The widgets move within the grid instead of being taken out: taking
        out the search while you type in it would send the keyboard focus to
        the sidebar, which then opens another page."""
        spots = ({self.search: (0, 0, 2), self.view_mode: (0, 1, 1), self.scope: (1, 1, 1)} if narrow else
                 {self.view_mode: (0, 0, 1), self.search: (1, 0, 1), self.scope: (2, 0, 1)})
        layout = self.bar.get_layout_manager()
        for widget, (column, row, span) in spots.items():
            child = layout.get_layout_child(widget)
            child.set_column(column)
            child.set_row(row)
            child.set_column_span(span)

    @property
    def grouped(self) -> bool:
        return self.view_mode.get_active_name() == "apps"

    def _sorted(self, rows: list[dict]) -> list[dict]:
        """``rows`` in the order of the sorted column."""
        sorter = self.view.get_sorter()
        key = self._sort_keys.get(sorter.get_primary_sort_column())
        if not key:
            return rows
        prop, numeric = key
        return sorted(rows, key=(lambda p: p[prop]) if numeric else (lambda p: p[prop].casefold()),
                      reverse=sorter.get_primary_sort_order() == Gtk.SortType.DESCENDING)

    def _shown(self) -> list[dict]:
        """The rows to list, filtered and in the order of the sorted column."""
        procs = self._procs
        if self.scope.get_active_name() == "mine":
            procs = [p for p in procs if p["user"] == self.me]
        q = self.search.get_text().strip().lower()

        def matches(p):
            return q in p["name"].lower() or q in str(p["pid"]) or q in p["user"].lower()

        # Kernel threads (kworker and others) are most of the list. A
        # search still finds them.
        procs = procs if q else [p for p in procs if not p["kernel"]]
        if not self.grouped:
            return self._sorted([p for p in procs if matches(p)] if q else procs)

        groups = {g.app.key: g for g in apps.group(procs, self.catalog, self.me)}
        heads = [self._group_row(g) for g in groups.values()]
        # Apps in the order of the sorted column, then Background and System.
        heads = self._sorted([h for h in heads if h["kind"] == "app"]) + [h for h in heads if h["kind"] != "app"]
        self._members = {}
        rows = []
        for head in heads:
            g = groups[head["group"]]
            shown = g.procs if not q or q in g.app.name.lower() else [p for p in g.procs if matches(p)]
            if not shown:
                continue
            self._members[g.app.key] = g.procs
            # While searching, every app with a match is open.
            head["expanded"] = bool(q) or g.app.key in self._expanded
            rows.append(head)
            if head["expanded"]:
                rows.extend({**p, "depth": 1, "group": g.app.key} for p in self._sorted(shown))
        return rows

    def _group_row(self, g: apps.Group) -> dict:
        """An app's row: its processes added up."""
        self._group_icons[g.app.key] = g.app.icon or self.icons.fallback
        users = {p["user"] for p in g.procs}
        states = {p["status"] for p in g.procs}
        return {
            "key": ("group", g.app.key), "pid": 0, "start": 0, "name": g.app.name,
            "user": users.pop() if len(users) == 1 else "",
            "cpu": sum(p["cpu"] for p in g.procs), "mem": sum(p["mem"] for p in g.procs),
            "threads": sum(p["threads"] for p in g.procs),
            "status": "stopped" if states == {"stopped"} else "running" if "running" in states else "sleeping",
            "app": "", "kind": g.kind, "group": g.app.key, "count": len(g.procs),
        }

    def _on_view_mode(self):
        mode = self.view_mode.get_active_name()
        if self.config.get("process_view") != mode:
            self.config["process_view"] = mode
            root = self.get_root()
            if root is not None:
                root.get_application().save_soon()
        self._refresh()

    def _toggle_group(self, key: str):
        if key in self._expanded:
            self._expanded.discard(key)
            # One of its processes was selected: select the app instead.
            if any((p["pid"], p["start"]) == self._sel_key for p in self._members.get(key, ())):
                self._sel_key = ("group", key)
        else:
            self._expanded.add(key)
        self._refresh()

    def _on_activate(self, pos: int):
        item = self.store.get_item(pos)
        if item is not None and item.props.kind:
            self._toggle_group(item.props.group)
        else:
            self._show_details()

    def _refresh(self):
        """Write the processes into the rows, then move the selection to
        wherever the selected process is now."""
        procs = self._shown()
        have, need = self.store.get_n_items(), len(procs)
        if need > have:
            self.store.splice(have, 0, [ProcItem() for _ in range(need - have)])
        selected = Gtk.INVALID_LIST_POSITION
        for i, p in enumerate(procs):
            self.store.get_item(i).show(p)
            if (p.get("key") or (p["pid"], p["start"])) == self._sel_key:
                selected = i
        if self.selection.get_selected() != selected:
            self.selection.set_selected(selected)
        if need < have:
            self.store.splice(need, have - need, [])

    def _selected(self) -> ProcItem | None:
        return self.selection.get_selected_item()

    def _on_selection(self, *_):
        item = self._selected()
        has = item is not None
        self._sel_key = item.key if has else None
        kind = item.props.kind if has else ""
        # Like Resources and Mission Center: an app's row ends, stops or
        # kills the whole app. Background and System are many unrelated
        # processes, so only one at a time.
        self.btn_details.set_sensitive(has and not kind)
        for b in (self.btn_pause, self.btn_kill, self.btn_end):
            b.set_sensitive(has and kind in ("", "app"))
        whole = kind == "app"
        self.btn_end.set_label("End App" if whole else "End Process")
        self.btn_end.set_tooltip_text("Ask all its processes to quit (Delete)" if whole else "Ask the process to quit (Delete)")
        self.btn_kill.set_tooltip_text("Force all its processes to quit now (SIGKILL)" if whole
                                       else "Force quit immediately (SIGKILL)")
        self.btn_pause.set_tooltip_text("Stop / continue the whole app" if whole else "Stop / continue process")
        if not has:
            self.sel_title.set_label("No process selected")
            self.sel_sub.set_label("Select a process to manage it · double-click for details")
            return
        if kind:
            n = item.props.count
            self.sel_title.set_label(f"{item.props.name}  ·  {n} process{'' if n == 1 else 'es'}")
            self.sel_sub.set_label("The buttons act on all its processes · double-click to show them" if whole
                                   else "Open it to manage one of its processes")
            self._update_pause_button()
            return
        self.sel_title.set_label(f"{item.props.name}  ·  PID {item.props.pid}")
        try:
            cmd = " ".join(psutil.Process(item.props.pid).cmdline()) or item.props.name
        except (psutil.Error, OSError):
            cmd = item.props.name
        self.sel_sub.set_label(cmd)
        self._update_pause_button()

    def _update_pause_button(self):
        item = self._selected()
        stopped = item is not None and item.props.status == "stopped"
        self.btn_pause.set_icon_name("media-playback-start-symbolic" if stopped else "media-playback-pause-symbolic")

    def subtitle(self) -> str:
        return self._summary

    # ---------- updates ----------

    def update(self, s):
        if s.procs is None:
            return
        self._procs = s.procs
        self._refresh()
        self._update_pause_button()
        self._summary = f"{s.nprocs} processes · {s.nthreads:,} threads"

    # ---------- actions ----------

    def _targets(self, item: ProcItem) -> list[tuple[int, int]]:
        """The processes of an app's row, as they were at the last refresh."""
        return [(p["pid"], p["start"]) for p in self._members.get(item.props.group, ())]

    def _toggle_pause(self):
        item = self._selected()
        if item is None or item.props.kind not in ("", "app"):
            return
        sig = signal.SIGCONT if item.props.status == "stopped" else signal.SIGSTOP
        if item.props.kind == "app":
            self._send_app(item.props.name, self._targets(item), sig)
        else:
            self._send(item.key, item.props.name, sig)

    def _confirm(self, sig):
        item = self._selected()
        if item is None or item.props.kind not in ("", "app"):
            return
        # The row may show another process by the time you answer, so keep
        # the one you picked.
        name = item.props.name
        force = sig == signal.SIGKILL
        if item.props.kind == "app":
            targets = self._targets(item)
            its = "Its process" if len(targets) == 1 else f"Its {len(targets)} processes"
            body = (f"{its} will be stopped immediately. Unsaved work will be lost." if force else
                    f"{its} will be asked to quit. Unsaved work might be lost.")
            label = "Kill App" if force else "End App"
            def act():
                self._send_app(name, targets, sig)
        else:
            key = item.key
            body = ("The process will be stopped immediately. Unsaved data will be lost." if force else
                    "The process will be asked to quit. Unsaved data may be lost.")
            label = "Kill Process" if force else "End Process"
            def act():
                self._send(key, name, sig)
        dialog = Adw.AlertDialog(heading=f"{'Kill' if force else 'End'} “{name}”?", body=body)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", label)
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, r: r == "ok" and act())
        dialog.present(self.get_root())

    @staticmethod
    def _signal(key: tuple[int, int], sig) -> None:
        """Sends ``sig`` to the process ``key`` names. Raises
        ProcessLookupError if it's gone, PermissionError if it isn't yours."""
        pid, start = key
        if sig == signal.SIGSTOP and pid == os.getpid():
            raise PermissionError("TuxMonitor can't stop itself: nothing could continue it")
        # The handle stays with this process, so the signal can't reach
        # another one that gets the same PID in the meantime.
        handle = os.pidfd_open(pid)
        try:
            if process_start(pid) != start:
                raise ProcessLookupError
            signal.pidfd_send_signal(handle, sig)
        finally:
            os.close(handle)

    def _send(self, key, name, sig):
        if sig == signal.SIGSTOP and key[0] == os.getpid():
            self.toast("TuxMonitor can't stop itself")
            return
        try:
            self._signal(key, sig)
            self.toast(f"{VERBS[sig]} {name} ({key[0]})")
            self.sampler.refresh_procs()
        except ProcessLookupError:
            self.toast(f"{name} has already exited")
        except PermissionError:
            self._offer_admin(key, name, sig)

    def _send_app(self, name: str, targets: list[tuple[int, int]], sig):
        """Sends ``sig`` to every process of an app."""
        done = refused = 0
        for key in targets:
            try:
                self._signal(key, sig)
                done += 1
            except ProcessLookupError:
                pass
            except PermissionError:
                refused += 1
        if done:
            message = f"{VERBS[sig]} {name} ({done} process{'' if done == 1 else 'es'})"
        else:
            message = f"{name} has already exited" if not refused else f"Couldn't reach {name}"
        if refused:
            message += f" · {refused} left alone: another user's, or TuxMonitor itself"
        self.toast(message)
        self.sampler.refresh_procs()

    def _offer_admin(self, key, name, sig):
        pid, start = key
        dialog = Adw.AlertDialog(
            heading="Permission Required",
            body=f"“{name}” belongs to another user. Retry with administrator rights?",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("admin", "Authenticate…")
        dialog.set_response_appearance("admin", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("cancel")

        def on_response(_d, response):
            if response != "admin":
                return
            if process_start(pid) != start:
                self.toast(f"{name} has already exited")
                return
            try:
                kill = Gio.Subprocess.new(["pkexec", "kill", f"-{int(sig)}", str(pid)], Gio.SubprocessFlags.NONE)
            except GLib.Error as e:
                self.toast(f"Could not run pkexec: {e.message}")
                return
            kill.wait_async(None, lambda *_: self.sampler.refresh_procs())

        dialog.connect("response", on_response)
        dialog.present(self.get_root())

    def _show_details(self):
        item = self._selected()
        if item is None or item.props.kind:
            return
        pid, start = item.key
        try:
            if process_start(pid) != start:
                raise psutil.NoSuchProcess(pid)
            proc = psutil.Process(pid)
            with proc.oneshot():
                rows = self._details(proc)
        except psutil.NoSuchProcess:
            self.toast(f"{item.props.name} has exited")
            return
        dialog = Adw.Dialog(title=item.props.name, content_width=520, content_height=620)
        page = Adw.PreferencesPage()
        for group_title, entries in rows:
            group = Adw.PreferencesGroup(title=group_title)
            for title, value in entries:
                row = Adw.ActionRow(use_markup=False, title=title, subtitle=str(value) or "–")
                row.add_css_class("property")
                row.set_subtitle_selectable(True)
                group.add(row)
            page.add(group)
        tv = Adw.ToolbarView(content=page)
        tv.add_top_bar(Adw.HeaderBar())
        dialog.set_child(tv)
        dialog.present(self.get_root())

    @staticmethod
    def _safe(fn, default="–"):
        try:
            v = fn()
            return default if v in (None, "") else v
        except (psutil.Error, OSError):
            return "Access denied"

    def _details(self, p):
        safe = self._safe
        started = safe(lambda: datetime.datetime.fromtimestamp(p.create_time()).strftime("%Y-%m-%d %H:%M:%S"))
        running = safe(lambda: fmt_duration(datetime.datetime.now().timestamp() - p.create_time()))
        mem = safe(p.memory_full_info, None) if hasattr(p, "memory_full_info") else None
        mi = safe(p.memory_info, None)
        parent = safe(lambda: f"{p.parent().name()} ({p.ppid()})" if p.parent() else str(p.ppid()))
        return [
            ("Process", [
                ("PID", p.pid),
                ("Parent", parent),
                ("User", safe(p.username)),
                ("Status", STATUS.get(safe(p.status), safe(p.status))),
                ("Started", f"{started}  ({running} ago)"),
                ("Nice", safe(p.nice)),
                ("Threads", safe(p.num_threads)),
            ]),
            ("Command", [
                ("Executable", safe(p.exe)),
                ("Command line", safe(lambda: " ".join(p.cmdline()))),
                ("Working directory", safe(p.cwd)),
            ]),
            ("Resources", [
                ("Resident memory", fmt_bytes(mi.rss) if hasattr(mi, "rss") else mi),
                ("Virtual memory", fmt_bytes(mi.vms) if hasattr(mi, "vms") else "–"),
                ("Unique memory (USS)", fmt_bytes(mem.uss) if hasattr(mem, "uss") else "Access denied"),
                ("Open files", safe(lambda: len(p.open_files()))),
                ("Network connections", safe(lambda: len(p.net_connections()))),
                ("CPU time", safe(lambda: fmt_duration(sum(p.cpu_times()[:2])))),
            ]),
        ]
