#!/usr/bin/env bash
# Removes TuxMonitor for the current user.  Pass --purge to also delete settings.
set -euo pipefail
UUID="tuxmonitor@rick8509.github.io"
APP_ID="io.github.Rick8509.TuxMonitor"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"

gnome-extensions disable "$UUID" 2>/dev/null || true
python3 - "$UUID" <<'PY' 2>/dev/null || true
import ast, subprocess, sys
uuid = sys.argv[1]
raw = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                     capture_output=True, text=True).stdout.strip()
current = ast.literal_eval(raw.replace("@as ", "")) if raw else []
if uuid in current:
    current.remove(uuid)
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(current)], check=True)
PY
rm -rf "$DATA/gnome-shell/extensions/$UUID" "$DATA/tuxmonitor" "$HOME/.local/bin/tuxmonitor" \
       "$DATA/applications/$APP_ID.desktop" "$DATA/icons/hicolor/scalable/apps/$APP_ID.svg" \
       "$DATA/metainfo/$APP_ID.metainfo.xml"
gtk-update-icon-cache -q -t -f "$DATA/icons/hicolor" 2>/dev/null || true
update-desktop-database -q "$DATA/applications" 2>/dev/null || true

if [ "${1:-}" = "--purge" ]; then
  rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/tuxmonitor"
  dconf reset -f /org/gnome/shell/extensions/tuxmonitor/ 2>/dev/null || true
  echo "Settings removed."
fi
echo "TuxMonitor has been uninstalled."
