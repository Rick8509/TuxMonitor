#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds TuxMonitor's release files into dist/:
#
#   tuxmonitor_<version>_all.deb                        Ubuntu, Debian, Mint and others
#   tuxmonitor-<version>-1.noarch.rpm                   Fedora
#   tuxmonitor@rick8509.github.io.shell-extension.zip   the top bar widget on its own,
#                                                       for extensions.gnome.org
#
#   packaging/build.sh              all three (the .rpm needs rpmbuild: sudo apt install rpm)
#   packaging/build.sh deb zip      only some of them
#
# The packages install the app and the widget for everyone on the computer.
# VERSION=1.2.3 packaging/build.sh uses another version than the one in the code,
# for the packages and for the app and the widget inside them.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UUID="tuxmonitor@rick8509.github.io"
APP_ID="io.github.Rick8509.TuxMonitor"
SCHEMA="org.gnome.shell.extensions.tuxmonitor"
VERSION="${VERSION:-$(python3 "$ROOT/scripts/release.py" current)}"
OUT="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# The widget's files that go to users.
WIDGET_FILES=(metadata.json extension.js prefs.js stats.js format.js alerts.js stylesheet.css icons)

# Writes VERSION into the copied app ($1) and widget ($1), so they show what was built.
set_app_version() { sed -i "s/^__version__ = .*/__version__ = \"$VERSION\"/" "$1/__init__.py"; }
set_widget_version() { sed -i "s/\"version-name\": \"[^\"]*\"/\"version-name\": \"$VERSION\"/" "$1/metadata.json"; }

# Puts the files every package installs under $1/usr.
stage() {
  local usr="$1/usr"
  install -Dm755 "$ROOT/packaging/tuxmonitor" "$usr/bin/tuxmonitor"
  mkdir -p "$usr/share/tuxmonitor"
  cp -r "$ROOT/app/tuxmonitor" "$usr/share/tuxmonitor/"
  find "$usr/share/tuxmonitor" -name '__pycache__' -type d -prune -exec rm -rf {} +
  install -Dm644 "$ROOT/data/$APP_ID.desktop" "$usr/share/applications/$APP_ID.desktop"
  install -Dm644 "$ROOT/data/icons/$APP_ID.svg" "$usr/share/icons/hicolor/scalable/apps/$APP_ID.svg"
  install -Dm644 "$ROOT/data/$APP_ID.metainfo.xml" "$usr/share/metainfo/$APP_ID.metainfo.xml"
  mkdir -p "$usr/share/gnome-shell/extensions/$UUID"
  (cd "$ROOT/extension" && cp -r "${WIDGET_FILES[@]}" "$usr/share/gnome-shell/extensions/$UUID/")
  set_app_version "$usr/share/tuxmonitor/tuxmonitor"
  set_widget_version "$usr/share/gnome-shell/extensions/$UUID"
  # The system compiles the widget's settings from here (dpkg and rpm do it by themselves).
  install -Dm644 "$ROOT/extension/schemas/$SCHEMA.gschema.xml" "$usr/share/glib-2.0/schemas/$SCHEMA.gschema.xml"
  chmod -R u=rwX,go=rX "$1"
}

build_deb() {
  local root="$WORK/deb"
  stage "$root"
  install -Dm644 "$ROOT/packaging/debian/copyright" "$root/usr/share/doc/tuxmonitor/copyright"
  mkdir -p "$root/DEBIAN"
  local size
  size="$(du -sk "$root/usr" | cut -f1)"
  sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$size/" "$ROOT/packaging/debian/control" > "$root/DEBIAN/control"
  (cd "$root" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
  dpkg-deb --root-owner-group -Zxz --build "$root" "$OUT/tuxmonitor_${VERSION}_all.deb" > /dev/null
  echo "  dist/tuxmonitor_${VERSION}_all.deb"
}

build_rpm() {
  local root="$WORK/rpm"
  stage "$root"
  install -Dm644 "$ROOT/LICENSE" "$root/usr/share/licenses/tuxmonitor/LICENSE"
  rpmbuild -bb --quiet \
    --define "_topdir $WORK/rpmbuild" \
    --define "pkg_version $VERSION" \
    --define "stage $root" \
    "$ROOT/packaging/tuxmonitor.spec" > /dev/null
  cp "$WORK"/rpmbuild/RPMS/noarch/tuxmonitor-*.rpm "$OUT/"
  echo "  dist/$(basename "$WORK"/rpmbuild/RPMS/noarch/tuxmonitor-*.rpm)"
}

build_zip() {
  local dir="$WORK/zip"
  mkdir -p "$dir/schemas"
  (cd "$ROOT/extension" && cp -r "${WIDGET_FILES[@]}" "$dir/")
  set_widget_version "$dir"
  cp "$ROOT/extension/schemas/$SCHEMA.gschema.xml" "$dir/schemas/"
  glib-compile-schemas --strict "$dir/schemas"
  rm -f "$OUT/$UUID.shell-extension.zip"
  (cd "$dir" && zip -qrX "$OUT/$UUID.shell-extension.zip" .)
  echo "  dist/$UUID.shell-extension.zip"
}

targets=("$@")
if [ ${#targets[@]} -eq 0 ]; then
  targets=(deb zip)
  if command -v rpmbuild > /dev/null; then
    targets+=(rpm)
  else
    echo "Skipping the .rpm: rpmbuild is missing (sudo apt install rpm)."
  fi
fi

mkdir -p "$OUT"
echo "Building TuxMonitor $VERSION:"
for target in "${targets[@]}"; do
  case "$target" in
    deb) build_deb ;;
    rpm) build_rpm ;;
    zip) build_zip ;;
    *) echo "Unknown target: $target (use deb, rpm or zip)" >&2; exit 2 ;;
  esac
done
