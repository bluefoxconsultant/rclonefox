# rclonefox

**See and steer what your rclone mounts are uploading.** A tray app for Linux that brings the
comforts of a desktop sync client (a queue you can see, pause and reorder; "free up space"; "always
keep on this device"; status in the tray and in the file manager) to any storage
[rclone](https://rclone.org) can mount.

![The main window: three mounts, the upload queue, what is uploading now](docs/screenshots/main-window.png)

rclonefox does not sync anything itself. rclone does the work, as one service of your session per
mount; rclonefox talks to those services, shows what they are doing, and lets you change it.

## What it does

- **Upload queue**: every file waiting or uploading, per mount or all together, with progress,
  speed and time left. Move files to the front or the back, hold them, release them, or reorder the
  whole queue (smallest first, by type, …).
- **Priority rules**: "PDFs always first", "videos always held": patterns applied automatically.
- **Speed limit and pause**: by hand, for an hour, eight hours or a day, slower during set hours
  (the working day, for example), or automatically on battery and on metered connections.
- **Upload everything now**: what waits its turn leaves at once, and a notification says when
  everything is on the server, so you know you can shut down.
- **Free up local space**: removes cached copies only after the storage confirms it has each file.
- **Always keep on this device**: chosen files and folders stay in the local cache.
- **Check for files not uploaded**: looks through rclone's cache for anything left behind.
- **Changes made elsewhere show up**: a folder you open in Dolphin is read again from the server at
  once, the folders in use every few minutes, and each whole mount while it is idle; Dolphin is
  told what changed.
- **Problems tab**: upload errors, stalled uploads and conflicting versions, with what to do.
- **Add storage account**: an assistant for Nextcloud (sign-in in the browser, works with SSO and
  two-factor), OneDrive, Google Drive, Dropbox, pCloud, Box, Amazon S3, Backblaze B2, Cloudflare R2,
  Wasabi, any S3-compatible storage, SFTP, WebDAV, SMB and FTP.
- **Tray icon and compact panel** showing the state at a glance; colours and behaviour are yours to set.
- **File managers**: status emblems and a right-click menu in Dolphin; right-click menus in Thunar
  and GNOME Files: refresh a folder from the server, keep or free files, steer uploads, links and
  sharing.
- **Seven languages**: English, French, Spanish, German, Brazilian Portuguese, Italian, Simplified Chinese.

| | |
|---|---|
| ![One mount's queue](docs/screenshots/queue.png) | ![Adding a storage account](docs/screenshots/wizard-services.png) |
| ![The compact panel](docs/screenshots/compact-panel.png) | ![Tray icon preferences](docs/screenshots/preferences-tray.png) |

## Install

rclonefox needs Linux with a systemd user session, **rclone 1.68 or newer**, FUSE 3,
Python 3.11 or newer and PyQt6. The packages below bring all of it. Full details:
[docs/install.md](docs/install.md).

### From the Blue Fox package repository (recommended)

A signed repository for pacman, apt and dnf: import the key once, then rclonefox installs and
updates like any other package, with the Dolphin plugins system-wide.

- Repository: `https://nextcloud.bluefox.quebec/public.php/dav/files/pTRfqq6YeNSMfNB`
- Signing key "Blue Fox - paquets Linux", fingerprint
  `546C 47E9 6057 A946 0682  11C8 FA8D E51B 53A8 37AD`. Check it when the key is imported.

#### Arch Linux, Manjaro, Garuda, EndeavourOS

```sh
U=https://nextcloud.bluefox.quebec/public.php/dav/files/pTRfqq6YeNSMfNB
curl -fsSL $U/bluefox-paquets.asc | sudo pacman-key --add -
sudo pacman-key --lsign-key 546C47E96057A946068211C8FA8DE51B53A837AD
printf '\n[bluefox]\nSigLevel = Required DatabaseRequired\nServer = %s/arch/$arch\n' "$U" | sudo tee -a /etc/pacman.conf
sudo pacman -Syu rclonefox
```

#### Debian 13, Ubuntu 26.04

```sh
U=https://nextcloud.bluefox.quebec/public.php/dav/files/pTRfqq6YeNSMfNB
D=debian-13          # or: ubuntu-26.04
sudo install -d /etc/apt/keyrings
sudo curl -fsSL $U/bluefox-paquets.gpg -o /etc/apt/keyrings/bluefox-paquets.gpg
echo "deb [signed-by=/etc/apt/keyrings/bluefox-paquets.gpg] $U/apt/$D ./" | sudo tee /etc/apt/sources.list.d/bluefox.list
sudo apt update && sudo apt install rclonefox
```

Debian 13 and Ubuntu 26.04 ship rclone 1.60. The repository also carries the official rclone.org
package (checked against its signed sums), which apt picks by itself.

#### Fedora 44, 45

```sh
U=https://nextcloud.bluefox.quebec/public.php/dav/files/pTRfqq6YeNSMfNB
sudo tee /etc/yum.repos.d/bluefox.repo <<EOF
[bluefox]
name=Blue Fox
baseurl=$U/rpm/fedora\$releasever/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=$U/bluefox-paquets.asc
EOF
sudo dnf install rclonefox
```

#### Then

Start **rclonefox** from the application menu, and open Dolphin again to get the emblems and the
right-click menu. Updates come with the system's own (`pacman -Syu`, `apt upgrade`, `dnf upgrade`).

### Other ways

**From source** (any distribution; installs for your user only, no root):

```sh
git clone https://github.com/bluefoxconsultant/rclonefox.git
cd rclonefox
sh install.sh
rclonefox
```

**Arch Linux, from this repository**: `cd packaging && makepkg -si` builds and installs a package.

**Flatpak**: download the `.flatpak` file of the latest release from the
[releases page](https://github.com/bluefoxconsultant/rclonefox/releases) and run
`flatpak install --user rclonefox-<version>.flatpak`. rclonefox is not on Flathub. See
[docs/flatpak.md](docs/flatpak.md). The Flatpak drives rclone on your system from
inside its sandbox; it has no file-manager integration.

## Documentation

- **[User guide](docs/user-guide/index.md)**: getting started, the window, the queue, cache and
  space, problems and conflicts, accounts, tray, file managers, preferences.
- **Reference**: [command line](docs/reference/command-line.md),
  [settings file](docs/reference/configuration.md), [files it uses](docs/reference/files.md),
  [mount services](docs/reference/mount-units.md), [rclone API calls](docs/reference/rclone-api.md).
- [Troubleshooting](docs/troubleshooting.md) · [Security](docs/security.md) ·
  [Flatpak](docs/flatpak.md) · [Roadmap](docs/ROADMAP.md)
- For contributors: [architecture](docs/architecture.md), [translating](docs/translating.md),
  [CONTRIBUTING](CONTRIBUTING.md), [changelog](CHANGELOG.md).

## Good to know

- **Your existing mounts work as they are.** Any `rclone mount` service of your session that has
  remote control switched on (`--rc` with `--rc-addr`) is found automatically.
- **Passwords** are kept by rclone in its own configuration file, obscured but not encrypted, as
  rclone does. rclonefox never puts a password on a command line.
- **Remote control stays private**: mounts made by rclonefox listen on a socket only your user can
  open, not on a network port.
- **The translations** other than French were made by machine and are waiting for native
  speakers. Corrections are very welcome: see [docs/translating.md](docs/translating.md).
- Tested on KDE Plasma 6 (Wayland). The tray icon needs a desktop that shows StatusNotifier icons;
  on GNOME that takes an extension. The Thunar and GNOME Files integrations have had little
  testing in the real file managers.

## Licence

rclonefox is free software under the [GNU General Public License, version 3 or later](LICENSE).
It is an independent project, not affiliated with rclone or with any storage provider named above.
