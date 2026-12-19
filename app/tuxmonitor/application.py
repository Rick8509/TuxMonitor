# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, __version__, util  # noqa: E402
from .sampler import Sampler  # noqa: E402
from .updates import Checker, is_newer  # noqa: E402

PKG_DIR = Path(__file__).resolve().parent
CONFIG_DIR = Path(GLib.get_user_config_dir()) / "tuxmonitor"
CONFIG_FILE = CONFIG_DIR / "settings.json"
REPO_URL = "https://github.com/Rick8509/TuxMonitor"


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        # Replaces the file in one step, so being ended halfway can't leave half a file.
        GLib.file_set_contents(str(CONFIG_FILE), json.dumps(cfg, indent=2).encode())
    except (OSError, GLib.Error) as e:
        print(f"tuxmonitor: could not save settings: {e}", file=sys.stderr)


class TuxMonitorApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        GLib.set_application_name(APP_NAME)
        self.config = load_config()
        self.sampler: Sampler | None = None
        self.window = None
        self._save_id = 0
        self.updates = Checker(self.config, self.save_soon, self._show_update)
        self.add_main_option("page", ord("p"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING,
                             "Open a page: overview, processes, cpu, memory, gpu, storage, network, sensors, system",
                             "PAGE")
        self.add_main_option("version", ord("v"), GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             "Show version and exit", None)

    # ---------- startup ----------

    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        theme = Gtk.IconTheme.get_for_display(display)
        theme.add_search_path(str(PKG_DIR / "icons"))
        # Running from a source checkout: pick up the app icon from data/.
        dev_icons = PKG_DIR.parent.parent / "data" / "icons"
        if dev_icons.is_dir():
            theme.add_search_path(str(dev_icons))
        Gtk.Window.set_default_icon_name(APP_ID)

        css = Gtk.CssProvider()
        css.load_from_path(str(PKG_DIR / "style.css"))
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self._action("quit", lambda *_: self.quit(), ["<Ctrl>q"])
        self._action("about", self._on_about)
        interval = str(float(self.config.get("interval", 1.0)))
        act = Gio.SimpleAction.new_stateful("interval", GLib.VariantType.new("s"), GLib.Variant("s", interval))
        act.connect("activate", self._on_interval)
        self.add_action(act)
        unit = "bits" if self.config.get("network_unit") == "bits" else "bytes"
        util.NET_BITS = unit == "bits"
        act = Gio.SimpleAction.new_stateful("network-unit", GLib.VariantType.new("s"), GLib.Variant("s", unit))
        act.connect("activate", self._on_network_unit)
        self.add_action(act)
        # A new version is out (updates.py)
        check = Gio.SimpleAction.new_stateful("check-updates", None, GLib.Variant("b", self.updates.enabled))
        check.connect("change-state", self._on_check_updates)
        self.add_action(check)
        self._action("check-now", lambda *_: self.updates.check(report=self._report_update))
        self.updates.start()

        self.sampler = Sampler(interval=float(interval))
        self.sampler.start()

    def _action(self, name, callback, accels=None):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)
        if accels:
            self.set_accels_for_action(f"app.{name}", accels)

    # ---------- command line ----------

    def do_handle_local_options(self, options):
        if options.contains("version"):
            print(f"{APP_NAME} {__version__}")
            return 0
        return -1

    def do_command_line(self, command_line):
        opts = command_line.get_options_dict().end().unpack()
        self.present_page(opts.get("page"))
        return 0

    def present_page(self, page: str | None):
        from .window import TuxMonitorWindow

        if self.window is None:
            self.window = TuxMonitorWindow(self, self.sampler, self.config)
            self._show_update()
        if page:
            self.window.show_page(page)
        self.window.present()

    def do_activate(self):
        self.present_page(None)

    def do_shutdown(self):
        if self.window is not None:
            self.window.remember_size()
        if self.sampler:
            self.sampler.stop()
        save_config(self.config)
        Adw.Application.do_shutdown(self)

    # ---------- settings ----------

    def save_soon(self):
        """Save the settings within a second of a change. Logging out or
        shutting down ends the app without calling do_shutdown."""
        if not self._save_id:
            self._save_id = GLib.timeout_add(1000, self._save_now)

    def _save_now(self):
        self._save_id = 0
        save_config(self.config)
        return GLib.SOURCE_REMOVE

    # ---------- actions ----------

    def _on_interval(self, action, value):
        action.set_state(value)
        seconds = float(value.get_string())
        self.config["interval"] = seconds
        self.save_soon()
        self.sampler.set_interval(seconds)

    def _on_network_unit(self, action, value):
        """Network speeds in bytes (MB/s) or bits (Mb/s)."""
        action.set_state(value)
        self.config["network_unit"] = value.get_string()
        self.save_soon()
        util.NET_BITS = value.get_string() == "bits"
        if self.window is not None:
            self.window.redraw()

    def _on_check_updates(self, action, value):
        action.set_state(value)
        self.updates.set_enabled(value.get_boolean())

    def _show_update(self):
        if self.window is not None:
            self.window.show_update(self.updates.notice())

    def _report_update(self, release, error):
        """The answer to Check Now."""
        if self.window is None:
            return
        if error:
            self.window.toast(error)
        elif is_newer(release.version, __version__):
            self.window.toast(f"{APP_NAME} {release.version} is out", "Get It", lambda: self.open_release(release))
        else:
            self.window.toast(f"You're up to date: {APP_NAME} {__version__} is the newest version")

    def open_release(self, release):
        """Its release page, with what's new and the downloads, in the web browser."""
        Gtk.UriLauncher.new(release.url).launch(self.window, None, None, None)

    def _on_about(self, *_):
        about = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=__version__,
            developer_name="TuxMonitor contributors",
            comments="A modern, real-time system monitor for Linux with a GNOME top bar companion.",
            license_type=Gtk.License.GPL_3_0,
            website=REPO_URL,
            issue_url=f"{REPO_URL}/issues",
        )
        about.present(self.window)


def _set_process_name(name: str) -> None:
    """Show up as "tuxmonitor" (not "python3") in process lists."""
    try:
        import ctypes
        libc = ctypes.CDLL(None)
        libc.prctl(15, name.encode(), 0, 0, 0)  # PR_SET_NAME
    except Exception:
        pass


def main() -> int:
    _set_process_name("tuxmonitor")
    app = TuxMonitorApplication()
    return app.run(sys.argv)
