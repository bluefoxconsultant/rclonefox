# Installing rclonefox

## What it needs

| Needed | Why | Notes |
|---|---|---|
| Linux with a **systemd user session** | each mount runs as a service of your session | every mainstream desktop distribution |
| **rclone 1.68 or newer** | rclonefox reads and reorders the upload queue through rclone's remote control, which older versions do not offer | `rclone version` |
| **FUSE 3** (`fusermount3`) | mounting | usually installed with rclone |
| **Python 3.11 or newer** | the program | |
| **PyQt6** with the SVG module | the interface | see below |
| A tray that shows **StatusNotifier** icons | the tray icon | KDE Plasma, Xfce, LXQt, Cinnamon, Budgie do; GNOME needs an extension such as "AppIndicator and KStatusNotifierItem Support" |

Optional: **OpenSSH** (`ssh-keygen`, `ssh-keyscan`) to add SFTP accounts; **openssl** to create
Nextcloud public links; **libnotify** (`notify-send`) for notifications from file-manager actions;
**wl-clipboard** (`wl-copy`, `wl-paste`) to put links on the clipboard from the file-manager menu
on Wayland (for the Flatpak, installed on the computer itself);
**g++, Qt 6 and KDE Frameworks 6 development files** to build the Dolphin plugins;
**nautilus-python** for GNOME Files.

Packages for the required parts:

| Distribution | Command |
|---|---|
| Arch, Manjaro, Garuda, EndeavourOS | `sudo pacman -S rclone fuse3 python-pyqt6 qt6-svg` |
| Debian 13, Ubuntu 24.04 and newer | `sudo apt install rclone fuse3 python3-pyqt6 python3-pyqt6.qtsvg` |
| Fedora | `sudo dnf install rclone fuse3 python3-pyqt6` |
| openSUSE Tumbleweed | `sudo zypper install rclone fuse3 python3-PyQt6` |

If your distribution's rclone is older than 1.68, install the current one from
<https://rclone.org/downloads/>.

## From the Blue Fox package repository

The simplest way on Arch and its derivatives, Debian 13, Ubuntu 26.04 and Fedora 44 and 45: a
signed pacman, apt and dnf repository that brings rclonefox with everything it needs (on Debian
and Ubuntu, a current rclone too) and the Dolphin plugins, and updates it with the system. The
commands for each distribution are in the
[README](../README.md#from-the-blue-fox-package-repository-recommended).

## From source, for your user

```sh
git clone https://github.com/bluefoxconsultant/rclonefox.git
cd rclonefox
sh install.sh
```

Nothing needs root. The script copies the program to `~/.local/share/rclonefox`, writes the
launcher `~/.local/bin/rclonefox`, and adds a menu entry and the icon. Start it from the
application menu or with `rclonefox`. If the command is not found, `~/.local/bin` is not on your
`PATH`: add it, or start the app from the menu.

To **update**: `git pull`, then `sh install.sh` again, then quit and restart rclonefox.

To **remove**: `sh uninstall.sh` (add `--purge` to delete rclonefox's own settings and history as
well). Your mounts and rclone's configuration are never touched; to remove a mount use
Mount > Remove mount in the app first.

## Arch Linux package

```sh
cd packaging
makepkg -si
```

This builds a package from the working copy and installs it system-wide, including the Dolphin
plugins (which then work without logging out and in).

## Flatpak

See [flatpak.md](flatpak.md) for how to build and install it, what it can reach, and what it
cannot do.

## With pip

`pip install .` works and gives a `rclonefox` command, but it installs neither the menu entry,
the icon nor the file-manager plugins, and the command is started without Python's `-P` safety
switch. Prefer `install.sh`.

## After installing

1. Start rclonefox. With no mounts yet, it offers to add an account.
2. Mount > Add storage account… and follow the three steps
   ([user guide](user-guide/accounts.md)).
3. Settings > Preferences: start at login, language, tray behaviour, and File managers to add the
   emblems and right-click menu ([user guide](user-guide/file-managers.md)).

If you already run `rclone mount` services with remote control switched on, they appear by
themselves ([how they are found](reference/mount-units.md)).
