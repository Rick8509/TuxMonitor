#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Installs a TuxMonitor package, checks that the app starts and every file is in
# place, then removes it again and checks that nothing is left.
#
# Only run it in a throwaway container, as the checks do:
#   docker run --rm -v "$PWD:/src" -w /src -e VERSION=0.1.0 ubuntu:26.04 \
#     packaging/test-install.sh dist/tuxmonitor_0.1.0_all.deb
set -eu

pkg="$1"
case "$pkg" in /*) ;; *) pkg="./$pkg" ;; esac
UUID="tuxmonitor@rick8509.github.io"
APP_ID="io.github.Rick8509.TuxMonitor"
step() { printf '\n== %s\n' "$*"; }
fail() { echo "FAILED: $*" >&2; exit 1; }

case "$pkg" in
  *.deb)
    export DEBIAN_FRONTEND=noninteractive
    step "Installing $pkg with only what it needs"
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends "$pkg" > /dev/null
    step "Installing a virtual screen for the start test"
    apt-get install -y -qq --no-install-recommends xvfb > /dev/null
    remove() { apt-get remove -y -qq tuxmonitor > /dev/null; }
    ;;
  *.rpm)
    step "Installing $pkg with only what it needs"
    dnf install -y -q --setopt=install_weak_deps=False "$pkg"
    step "Installing a virtual screen for the start test"
    dnf install -y -q --setopt=install_weak_deps=False xorg-x11-server-Xvfb
    remove() { dnf remove -y -q tuxmonitor; }
    ;;
  *) fail "not a .deb or .rpm: $pkg" ;;
esac

step "Version"
got="$(tuxmonitor --version)"
echo "$got"
if [ -n "${VERSION:-}" ] && [ "$got" != "TuxMonitor $VERSION" ]; then
  fail "expected TuxMonitor $VERSION"
fi

step "Files"
for f in /usr/bin/tuxmonitor \
         "/usr/share/applications/$APP_ID.desktop" \
         "/usr/share/icons/hicolor/scalable/apps/$APP_ID.svg" \
         "/usr/share/metainfo/$APP_ID.metainfo.xml" \
         "/usr/share/gnome-shell/extensions/$UUID/metadata.json" \
         "/usr/share/gnome-shell/extensions/$UUID/extension.js"; do
  [ -f "$f" ] || fail "missing $f"
  echo "ok  $f"
done

step "Libraries, every part of the app, and the widget's settings"
# -B: no cache files in /usr/share/tuxmonitor, which would stay behind after removal.
python3 -B - <<'PY'
import importlib, pkgutil, sys
sys.path.insert(0, "/usr/share/tuxmonitor")
import tuxmonitor.application  # picks GTK 4 and libadwaita 1
import tuxmonitor
from gi.repository import Adw, Gio, Gtk
for m in pkgutil.walk_packages(tuxmonitor.__path__, "tuxmonitor."):
    if m.name != "tuxmonitor.__main__":
        importlib.import_module(m.name)
gtk = (Gtk.get_major_version(), Gtk.get_minor_version())
adw = (Adw.get_major_version(), Adw.get_minor_version())
print(f"GTK {gtk[0]}.{gtk[1]}, libadwaita {adw[0]}.{adw[1]}, Python {sys.version.split()[0]}")
assert gtk >= (4, 14) and adw >= (1, 8), "too old"
schema = Gio.SettingsSchemaSource.get_default().lookup("org.gnome.shell.extensions.tuxmonitor", True)
assert schema, "the widget's settings aren't installed"
print("ok")
PY

step "Starting the app on a virtual screen"
export HOME="$(mktemp -d)" GSK_RENDERER=cairo NO_AT_BRIDGE=1
Xvfb :99 -ac -nolisten tcp > /dev/null 2>&1 &
xvfb=$!
sleep 2
DISPLAY=:99 tuxmonitor --page processes > /tmp/app.log 2>&1 &
app=$!
sleep 10
if ! kill -0 "$app" 2> /dev/null; then
  cat /tmp/app.log
  fail "the app stopped by itself"
fi
kill "$app"; wait "$app" 2> /dev/null || true
kill "$xvfb"; wait "$xvfb" 2> /dev/null || true
cat /tmp/app.log
if grep -q -E "Traceback|Error" /tmp/app.log; then
  fail "the app printed an error"
fi
echo "ok: still running after 10 seconds, no errors"

step "Removing the package"
remove
for f in /usr/bin/tuxmonitor /usr/share/tuxmonitor "/usr/share/gnome-shell/extensions/$UUID" \
         "/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.tuxmonitor.gschema.xml"; do
  [ ! -e "$f" ] || { find "$f" | head -20; fail "left behind: $f"; }
done
echo "ok: nothing left behind"

printf '\nAll good: %s\n' "$pkg"
