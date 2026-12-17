#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Install rclonefox for the current user. Run again after changing the code.
# The program is copied to local disk so that it still starts when a mount is down.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DEST="$DATA/rclonefox"
BIN="$HOME/.local/bin"

python3 -c "import sys; sys.exit(sys.version_info < (3, 11))" || { echo "Python 3.11 or newer is required"; exit 1; }
python3 -c "import PyQt6.QtSvg" 2>/dev/null || {
  echo "PyQt6 with its SVG module is required."
  echo "  Arch: pacman -S python-pyqt6 qt6-svg    Debian/Ubuntu: apt install python3-pyqt6 python3-pyqt6.qtsvg"
  echo "  Fedora: dnf install python3-pyqt6       openSUSE: zypper install python3-PyQt6"
  exit 1
}
command -v rclone >/dev/null || echo "Note: rclone is not installed yet; rclonefox needs it to do anything."

mkdir -p "$DEST" "$BIN" "$DATA/applications" "$DATA/icons/hicolor/scalable/apps"
rm -rf "$DEST/rclonefox"
cp -r "$SRC/rclonefox" "$DEST/rclonefox"
rm -rf "$DEST/dolphin-plugin"
cp -r "$SRC/dolphin-plugin" "$DEST/dolphin-plugin"
cp "$SRC/README.md" "$SRC/LICENSE" "$DEST/"
rm -rf "$DEST/docs"
cp -r "$SRC/docs" "$DEST/docs"
find "$DEST/rclonefox" -name __pycache__ -type d -prune -exec rm -rf {} +

cat > "$BIN/rclonefox" <<LAUNCHER
#!/bin/sh
# -P: never import Python files from the folder the command is run in
PYTHONPATH="$DEST\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -P -m rclonefox "\$@"
LAUNCHER
chmod +x "$BIN/rclonefox"

ID=io.github.bluefoxconsultant.rclonefox
ICONS="$DATA/icons/hicolor/scalable/apps"
cp "$SRC/rclonefox/assets/rclonefox.svg" "$ICONS/$ID.svg"
cp "$SRC/rclonefox/assets/rclonefox.svg" "$ICONS/rclonefox.svg"      # the name the file-manager plugins use
# the launcher's full path: ~/.local/bin is not on every desktop's PATH
sed "s|^Exec=rclonefox\$|Exec=\"$BIN/rclonefox\"|" "$SRC/data/$ID.desktop" > "$DATA/applications/$ID.desktop"
rm -f "$DATA/applications/rclonefox.desktop"                         # its name before 0.7
if [ -d "$DATA/metainfo" ] || mkdir -p "$DATA/metainfo" 2>/dev/null; then
  cp "$SRC/data/$ID.metainfo.xml" "$DATA/metainfo/$ID.metainfo.xml"
fi

echo "Installed. Start it with: rclonefox"
