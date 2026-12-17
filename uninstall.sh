#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Remove what install.sh put in place for the current user. Your mounts, rclone's configuration
# and rclonefox's settings (~/.config/rclonefox) are left alone; --purge removes the settings too.
set -eu
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
ID=io.github.bluefoxconsultant.rclonefox

if [ -x "$HOME/.local/bin/rclonefox" ]; then
  "$HOME/.local/bin/rclonefox" unintegrate dolphin thunar nautilus >/dev/null 2>&1 || true
fi
rm -rf "$DATA/rclonefox/rclonefox" "$DATA/rclonefox/dolphin-plugin" "$DATA/rclonefox/docs"
rm -f "$DATA/rclonefox/README.md" "$DATA/rclonefox/LICENSE" "$HOME/.local/bin/rclonefox"
rm -f "$DATA/applications/$ID.desktop" "$DATA/applications/rclonefox.desktop" "$DATA/metainfo/$ID.metainfo.xml"
rm -f "$DATA/icons/hicolor/scalable/apps/$ID.svg" "$DATA/icons/hicolor/scalable/apps/rclonefox.svg"
rm -f "$CONFIG/autostart/rclonefox.desktop"
if [ "${1:-}" = "--purge" ]; then
  rm -rf "$CONFIG/rclonefox" "$DATA/rclonefox" "${XDG_CACHE_HOME:-$HOME/.cache}/rclonefox"
fi
echo "Removed. Mount services (~/.config/systemd/user/rclone-*.service) were not touched."
