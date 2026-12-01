#!/bin/sh
# Installs meredsp206 from this folder (the Linux release tarball, built by
# tools/release/package_linux.py).
#
#   sudo ./install.sh               install into /usr/local
#   sudo ./install.sh --uninstall   remove it again
#
# PREFIX (default /usr/local) and DESTDIR change where the files go. UDEV_DIR
# (default /etc/udev/rules.d) receives the rule that opens the USB unit to the
# logged-in user.
set -eu

PREFIX=${PREFIX:-/usr/local}
DESTDIR=${DESTDIR:-}
UDEV_DIR=${UDEV_DIR:-/etc/udev/rules.d}
APP_ID=org.meredsp206.Editor
RULE=70-meredsp206.rules
HERE=$(cd "$(dirname "$0")" && pwd)

# File in this folder, mode, destination.
FILES="bin/meredsp206 755 $PREFIX/bin/meredsp206
bin/dsp206 755 $PREFIX/bin/dsp206
share/applications/$APP_ID.desktop 644 $PREFIX/share/applications/$APP_ID.desktop
share/icons/hicolor/scalable/apps/$APP_ID.svg 644 $PREFIX/share/icons/hicolor/scalable/apps/$APP_ID.svg
udev/$RULE 644 $UDEV_DIR/$RULE"

# Apply the udev rule to a plugged unit and show the app in the menus.
refresh() {
    [ -z "$DESTDIR" ] || return 0
    if command -v udevadm >/dev/null 2>&1; then
        udevadm control --reload-rules || true
        udevadm trigger --subsystem-match=hidraw --action=change || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t "$PREFIX/share/icons/hicolor" || true
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q "$PREFIX/share/applications" || true
    fi
}

case "${1:-}" in
"")
    echo "$FILES" | while read -r src mode dest; do
        install -Dm"$mode" "$HERE/$src" "$DESTDIR$dest"
        echo "installed $dest"
    done
    refresh
    ;;
--uninstall)
    echo "$FILES" | while read -r src mode dest; do
        rm -f "$DESTDIR$dest"
        echo "removed $dest"
    done
    refresh
    ;;
*)
    echo "usage: $0 [--uninstall]" >&2
    exit 2
    ;;
esac
