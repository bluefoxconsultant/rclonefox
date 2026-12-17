#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Build and install the two Dolphin plugins (status icons, right-click menu) for the current user.
# Needs g++, Qt 6 and KDE Frameworks 6 (kio) with headers; no cmake required.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
BUILD="$(mktemp -d "${TMPDIR:-/tmp}/rclonefox-build.XXXXXXXX")"   # private and not guessable
# A package build sets PLUGINS, DATA and BINDIR to its staging folders and SYSTEM=1.
PLUGINS="${PLUGINS:-$HOME/.local/lib/qt6/plugins}"
DATA="${DATA:-${XDG_DATA_HOME:-$HOME/.local/share}}"
BINDIR="${BINDIR:-$HOME/.local/bin}"
MOC="$(command -v moc6 || echo /usr/lib/qt6/moc)"
QT_INC="${QT_INC:-/usr/include/qt6}"
KF_INC="${KF_INC:-/usr/include/KF6}"
INCLUDES="-I$QT_INC -I$QT_INC/QtCore -I$QT_INC/QtGui -I$QT_INC/QtWidgets -I$KF_INC/KIOCore -I$KF_INC/KIOWidgets -I$KF_INC/KIO -I$KF_INC/KCoreAddons -I${QT_MKSPEC:-/usr/lib/qt6/mkspecs/linux-g++}"
FLAGS="-std=c++17 -fPIC -O2 $INCLUDES"

trap 'rm -rf "$BUILD"' EXIT
mkdir -p "$PLUGINS/kf6/overlayicon" "$PLUGINS/kf6/kfileitemaction" "$DATA/icons/hicolor/scalable/emblems" "$BINDIR"
cp "$SRC"/*.cpp "$SRC"/*.json "$BUILD/"
cd "$BUILD"
"$MOC" $INCLUDES rclonefoxoverlay.cpp -o rclonefoxoverlay.moc
g++ $FLAGS -shared -I. rclonefoxoverlay.cpp -o rclonefoxoverlay.so -lKF6KIOCore -lKF6CoreAddons -lQt6Gui -lQt6Core
"$MOC" $INCLUDES rclonefoxmenu.cpp -o rclonefoxmenu.moc
g++ $FLAGS -shared -I. rclonefoxmenu.cpp -o rclonefoxmenu.so -lKF6KIOWidgets -lKF6KIOCore -lKF6CoreAddons -lQt6Widgets -lQt6Gui -lQt6Core
g++ $FLAGS probe.cpp -o rclonefox-overlay-probe -lKF6KIOWidgets -lKF6KIOCore -lKF6CoreAddons -lQt6Widgets -lQt6Gui -lQt6Core

cp rclonefoxoverlay.so "$PLUGINS/kf6/overlayicon/rclonefoxoverlay.so"
cp rclonefoxmenu.so "$PLUGINS/kf6/kfileitemaction/rclonefoxmenu.so"
cp rclonefox-overlay-probe "$BINDIR/rclonefox-overlay-probe"
cp "$SRC"/emblems/*.svg "$DATA/icons/hicolor/scalable/emblems/"

[ -n "${SYSTEM:-}" ] && exit 0      # system-wide plugin folders need nothing further

# the older menu file showed for every folder; the plugin replaces it
rm -f "$DATA/kio/servicemenus/rclonefox.desktop"

# Plasma only looks in ~/.local/lib/qt6/plugins if told to; this takes effect at the next login.
ENV_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/plasma-workspace/env"
mkdir -p "$ENV_DIR"
cat > "$ENV_DIR/rclonefox.sh" <<'ENV'
# Added by rclonefox so Dolphin finds its status-icon plugin. Delete this file to undo.
export QT_PLUGIN_PATH="$HOME/.local/lib/qt6/plugins${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
ENV

echo "Plugins installed under $PLUGINS/kf6."
echo "Log out and back in, then open Dolphin. To use them without logging out, copy them system-wide instead:"
echo "  sudo cp $PLUGINS/kf6/overlayicon/rclonefoxoverlay.so /usr/lib/qt6/plugins/kf6/overlayicon/"
echo "  sudo cp $PLUGINS/kf6/kfileitemaction/rclonefoxmenu.so /usr/lib/qt6/plugins/kf6/kfileitemaction/"
