# SPDX-License-Identifier: GPL-3.0-or-later
"""Which app each process belongs to, for the grouped list on the
Processes page.

Like other system monitors (Resources, Mission Center), a process belongs
to an app when:

1. GNOME, Flatpak or Snap started it in the app's own process group, and
   the app has a .desktop file;
2. its program is an app's program, like ptyxis or nautilus, which D-Bus
   starts without a group of their own;
3. or its parent belongs to an app: the shell in a terminal, a browser's
   helpers.

The rest is Background (your own) or System (other users' and the
system's).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from gi.repository import Gio

BACKGROUND = "background"
SYSTEM = "system"

# Programs that run other programs: their name doesn't say which app they
# belong to, even when some app's program is one of them.
GENERIC = frozenset({
    "sh", "bash", "dash", "zsh", "fish", "env", "sudo", "pkexec", "systemd", "dbus-daemon",
    "python", "python3", "perl", "ruby", "node", "gjs", "java", "mono", "wine",
    "flatpak", "flatpak-spawn", "bwrap", "snap", "xdg-open", "gio",
})


@dataclass(frozen=True)
class App:
    key: str  # what the app's row is known by
    name: str
    icon: Gio.Icon | None = None


BACKGROUND_APP = App(BACKGROUND, "Background", Gio.ThemedIcon.new("emblem-system-symbolic"))
SYSTEM_APP = App(SYSTEM, "System", Gio.ThemedIcon.new("computer-symbolic"))


@dataclass
class Group:
    app: App
    kind: str  # "app", BACKGROUND or SYSTEM
    procs: list[dict] = field(default_factory=list)


class Catalog:
    """The installed apps, found by their ID or their program's name.

    ``entries`` holds (desktop file ID, name, program, icon, window class,
    shown in the app grid) for each app; by default, the installed apps.
    Hidden ones, like portals and Xwayland, are helpers that count as
    Background, unless they share their name with an app in the grid:
    Chrome registers a hidden com.google.Chrome next to google-chrome."""

    def __init__(self, entries=None):
        self._by_id: dict[str, App] = {}
        self._by_program: dict[str, App] = {}
        entries = list(self._installed() if entries is None else entries)
        by_name: dict[str, App] = {}
        for shown in (True, False):
            for desktop_id, name, program, icon, wm_class, *rest in entries:
                if not name or (rest[0] if rest else True) != shown:
                    continue
                key = name.casefold()
                # Apps with the same name are one app.
                app = by_name.setdefault(key, App(key, name, icon)) if shown else by_name.get(key)
                if app is None:
                    continue
                app_id = desktop_id.removesuffix(".desktop")
                self._by_id.setdefault(app_id, app)
                self._by_id.setdefault(app_id.lower(), app)
                if not shown:
                    continue
                for prog in (os.path.basename(program or ""), wm_class or ""):
                    prog = prog.lower()
                    if prog and prog not in GENERIC:
                        self._by_program.setdefault(prog, app)

    @staticmethod
    def _installed():
        try:
            infos = Gio.AppInfo.get_all()
        except Exception:
            return
        for info in infos:
            wm_class = info.get_startup_wm_class() if isinstance(info, Gio.DesktopAppInfo) else None
            yield (info.get_id() or "", info.get_name() or "", info.get_executable() or "", info.get_icon(), wm_class,
                   info.should_show())

    def by_id(self, app_id: str) -> App | None:
        return self._by_id.get(app_id) or self._by_id.get(app_id.lower()) if app_id else None

    def by_program(self, name: str) -> App | None:
        return self._by_program.get(name.lower())


def group(procs: list[dict], catalog: Catalog, me: str) -> list[Group]:
    """The processes sorted into apps, then Background and System. Each
    process needs "pid", "ppid", "name", "user", "kernel" and "app" (the ID
    from its process group, see sampler.app_of)."""
    by_pid = {p["pid"]: p for p in procs}
    found: dict[int, App | None] = {}

    def app_of(start: int) -> App | None:
        # Walks up the parents without recursion: a long chain of shells
        # must not run out of stack.
        pid, chain = start, []
        while pid in by_pid and pid not in found:
            p = by_pid[pid]
            found[pid] = None  # stops a loop in the parent links
            chain.append(pid)
            if p["kernel"]:
                break
            app = catalog.by_id(p["app"]) or catalog.by_program(p["name"])
            if app is not None:
                found[pid] = app
                break
            pid = p.get("ppid", 0)
        app = found.get(pid)
        for c in chain:
            if found[c] is None:
                found[c] = app
        return found.get(start)

    groups: dict[str, Group] = {}
    for p in procs:
        app = app_of(p["pid"])
        if app is not None:
            g = groups.setdefault(app.key, Group(app, "app"))
        elif p["user"] == me and not p["kernel"]:
            g = groups.setdefault(BACKGROUND, Group(BACKGROUND_APP, BACKGROUND))
        else:
            g = groups.setdefault(SYSTEM, Group(SYSTEM_APP, SYSTEM))
        g.procs.append(p)
    order = {"app": 0, BACKGROUND: 1, SYSTEM: 2}
    return sorted(groups.values(), key=lambda g: order[g.kind])
