#!/usr/bin/env bash
# TuxMonitor installer — installs for the current user only (no root needed).
#
#   ./install.sh                  install app + GNOME Shell extension
#   ./install.sh --app-only       install only the desktop app
#   ./install.sh --extension-only install only the top bar extension
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UUID="tuxmonitor@rick8509.github.io"
APP_ID="io.github.Rick8509.TuxMonitor"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN="$HOME/.local/bin"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

do_app=1; do_ext=1
case "${1:-}" in
  --app-only) do_ext=0 ;;
  --extension-only) do_app=0 ;;
  "") ;;
  *) die "Unknown option: $1 (use --app-only or --extension-only)" ;;
esac

check_deps() {
  bold "Checking dependencies"
  command -v python3 >/dev/null || die "python3 is required"
  if [ "$do_app" = 0 ]; then
    ok "Python found (the widget needs nothing else)"
    return
  fi
  local missing=0
  python3 - <<'PY' || missing=1
import sys
try:
    import gi
    gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
    from gi.repository import Gtk, Adw
    assert (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 14), "GTK 4.14+ required"
    assert (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 8), "libadwaita 1.8+ required"
    import psutil
except Exception as e:
    print(f"    missing: {e}", file=sys.stderr)
    sys.exit(1)
PY
  if [ "$missing" = 1 ]; then
    warn "Install the dependencies for your distro, then run this script again:"
    echo "      Ubuntu/Debian: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-psutil"
    echo "      Fedora:        sudo dnf install python3-gobject gtk4 libadwaita python3-psutil"
    echo "      Arch:          sudo pacman -S python-gobject gtk4 libadwaita python-psutil"
    echo "    If your Linux only has older versions, you can still install the widget: ./install.sh --extension-only"
    exit 1
  fi
  ok "Python, GTK 4, libadwaita and psutil found"
}

install_app() {
  bold "Installing the TuxMonitor app"
  rm -rf "$DATA/tuxmonitor"
  mkdir -p "$DATA/tuxmonitor" "$BIN" "$DATA/applications" "$DATA/icons/hicolor/scalable/apps" "$DATA/metainfo"
  cp -r "$ROOT/app/tuxmonitor" "$DATA/tuxmonitor/"
  find "$DATA/tuxmonitor" -name '__pycache__' -type d -prune -exec rm -rf {} +

  cat > "$BIN/tuxmonitor" <<LAUNCHER
#!/bin/sh
export PYTHONPATH="$DATA/tuxmonitor\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m tuxmonitor "\$@"
LAUNCHER
  chmod +x "$BIN/tuxmonitor"

  sed "s|^Exec=tuxmonitor|Exec=$BIN/tuxmonitor|" "$ROOT/data/$APP_ID.desktop" > "$DATA/applications/$APP_ID.desktop"
  cp "$ROOT/data/icons/$APP_ID.svg" "$DATA/icons/hicolor/scalable/apps/"
  cp "$ROOT/data/$APP_ID.metainfo.xml" "$DATA/metainfo/"
  gtk-update-icon-cache -q -t -f "$DATA/icons/hicolor" 2>/dev/null || true
  update-desktop-database -q "$DATA/applications" 2>/dev/null || true
  ok "App installed  →  $BIN/tuxmonitor"
  case ":$PATH:" in *":$BIN:"*) ;; *) warn "$BIN is not in your PATH; launch TuxMonitor from the app grid instead." ;; esac
}

install_extension() {
  bold "Installing the top bar extension"
  if ! command -v gnome-shell >/dev/null; then
    warn "GNOME Shell not found — skipping the top bar extension (the app works on its own)."
    return
  fi
  local dest="$DATA/gnome-shell/extensions/$UUID"
  rm -rf "$dest"
  mkdir -p "$dest"
  cp -r "$ROOT/extension/." "$dest/"
  glib-compile-schemas "$dest/schemas"
  ok "Extension installed  →  $dest"

  if gnome-extensions enable "$UUID" 2>/dev/null; then
    ok "Extension enabled — look at your top bar!"
  else
    # GNOME Shell only discovers new extensions at login, so pre-enable it.
    python3 - "$UUID" <<'PY'
import ast, subprocess, sys
uuid = sys.argv[1]
raw = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                     capture_output=True, text=True).stdout.strip()
current = ast.literal_eval(raw.replace("@as ", "")) if raw else []
if uuid not in current:
    current.append(uuid)
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(current)], check=True)
PY
    warn "Log out and back in to load the extension (required on Wayland)."
  fi
}

check_deps
[ "$do_app" = 1 ] && install_app
[ "$do_ext" = 1 ] && install_extension
echo
bold "Done!  Left-click the top bar widget for the dashboard, right-click it to open TuxMonitor."
