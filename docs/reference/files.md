# Files

Every file and folder rclonefox reads or writes, why, and what can be deleted.

Paths are shown with their usual defaults. Where an XDG variable is set, it replaces the default:

| Shown as | Variable |
|---|---|
| `~/.config` | `XDG_CONFIG_HOME` |
| `~/.local/share` | `XDG_DATA_HOME` |
| `~/.cache` | `XDG_CACHE_HOME` |
| `/run/user/<uid>` | `XDG_RUNTIME_DIR` |

This page describes the native install. What differs in the Flatpak build is listed in
[In the Flatpak build](#in-the-flatpak-build) below and explained in [Flatpak](../flatpak.md).

Help > About rclonefox shows the settings file, the history file and the folder of the mount
services that the running program uses.

## Permissions

rclonefox's own files contain file names, paths and server names. They are created readable and
writable by the owner only:

- Folders rclonefox creates for itself have mode 0700. An existing folder with wider permissions
  is tightened to 0700 when rclonefox next uses it.
- Files are written with mode 0600. They are written to a temporary file in the same folder
  (`<name>.<random>.tmp`, created 0600) and renamed over the old file, so a file is never readable
  by others, not even while it is being written, and never half written.

## Settings

Folder: `~/.config/rclonefox/` (0700)

| File | Mode | Purpose | Safe to delete? |
|---|---|---|---|
| `config.json` | 0600 | All settings. See [Configuration](configuration.md). | Yes, when rclonefox is not running. Settings, rules, pins and endpoints go back to their defaults. Mounts are not affected. |
| `.lock` | 0600 | Empty file used as a lock so that the window and the command line do not write `config.json` at the same time. | Yes. It is created again. |
| `known_hosts` | 0600 | SSH host keys you accepted in the storage account wizard for SFTP servers that were not already in `~/.ssh/known_hosts`. SFTP remotes created that way point at this file (`known_hosts_file`). | No, while such remotes exist: they would refuse to connect. See [Troubleshooting](../troubleshooting.md#sftp-key-mismatch). |
| `rclonefox.conf` | set by Qt | Size and position of the main window, saved by Qt. | Yes. The window then opens at its default size. |

## Data: history and remembered settings

Folder: `~/.local/share/rclonefox/` (0700)

| File | Mode | Purpose | Safe to delete? |
|---|---|---|---|
| `activity.jsonl` | 0600 | History of finished uploads and downloads shown in the Recently finished tab, one JSON object per line: time, mount, path, size, direction, error text. New transfers are appended. When the file holds more than 10,000 entries at start, it is cut back to the newest 5,000. | Yes. The history starts empty. |
| `whole-mount-passes.json` | 0600 | When each mount's last [whole-mount pass](../user-guide/preferences.md#reading-folders-again-from-the-server) ended (mount name → Unix time), so that restarting rclonefox does not bring the next one sooner. | Yes. Each mount then gets a whole-mount pass once it is idle. |
| `wanted.json` | 0600 | What you asked of each mount, kept because rclone forgets it when a mount restarts: the upload speed limit, held files and upload order (by file path), conflicts you settled with "Upload my version", the errors you dismissed, whether rclonefox itself paused or limited the mount (so that can be lifted later), and until
when "Unlimited" chosen by hand wins over the limit during set hours. | Yes. Limits, holds and order are then no longer put back after a mount restarts. Do not delete it while an automatic pause (metered network, battery) or the limit during set hours is in effect, or it will not be lifted for you. |

With the per-user install (`install.sh`), the program itself is copied into the same folder (see
[Program files](#program-files)). Do not delete the whole folder in that case; delete the two
files above.

## Cache: state for the file-manager plugins

Folder: `~/.cache/rclonefox/` (0700)

| File | Mode | Purpose | Safe to delete? |
|---|---|---|---|
| `overlay.json` | 0600 | State shared with the Dolphin and Nautilus integrations. See below. | Yes. Emblems and the submenu disappear until rclonefox writes the file again (it does so at its next refresh after a change, or at start). |
| `keep-both-*/` | 0700 | Temporary folder used while "Keep both" fetches the remote's version of a conflicting file. Removed when the step ends. | Yes, when no "Keep both" is in progress. |
| `run/` | 0700 | Used for the instance socket only when the runtime folder is missing or not private. | Yes, when rclonefox is not running. |

### overlay.json

The window rewrites this file whenever its content changes. The file-manager plugins only read it;
they never talk to rclone and never look into the mount itself, so a slow remote cannot freeze the
file manager.

| Key | Content |
|---|---|
| `pid`, `start` | Process ID of the rclonefox that wrote the file and its start time (clock ticks since boot, from `/proc/<pid>/stat`). The plugins use both to tell whether that rclonefox is still running. |
| `lang` | Interface language code. |
| `labels` | Texts of the right-click menu entries in the interface language (`null` in English, where the plugins use their built-in texts). |
| `mounts` | One object per mount that has a mount point: `name`, `root` (mount point), `data` (rclone's cache folder for the mount), `meta` (its metadata folder), `nextcloud` (whether the mount is a Nextcloud account, kept for plugins of earlier versions), `service` (name of the storage service, shown as the heading of its entries), `actions` (what the service offers for one item: pairs of action and menu text, such as `["open-online", "Open in Nextcloud"]`; the plugins show only the four actions they know), `queued` (paths waiting to upload, relative to the root). |
| `pins` | Absolute paths of the files and folders kept on this device. |

While the rclonefox that wrote the file is running, the "waiting to upload" emblem comes from
`queued`. When it is not, the plugins ignore `queued` and read rclone's own cache record of a file
(its `Dirty` flag) instead.

## Runtime folder: sockets

Folder: `/run/user/<uid>/` (created by the system, mode 0700, emptied at logout or reboot)

| Path | Purpose |
|---|---|
| `rclonefox.sock` | The running window listens here for a second launch and for clipboard requests from `rclonefox share` and `rclonefox copy-link` on X11. See [Command line](command-line.md#how-a-second-launch-talks-to-the-running-instance). The Flatpak build keeps this socket in its own runtime folder, `app/io.github.bluefoxconsultant.rclonefox/`. |
| `rclonefox/` (0700) | Folder for the mounts' remote-control sockets. Created by systemd through `RuntimeDirectory=rclonefox` in the mount units. |
| `rclonefox/rclone-<name>.sock` | Remote-control socket of one mount. Created by rclone when the mount starts. A file left over from a crash is removed by the unit before the next start. |
| `rclone-<name>.sock` | Where older units, written before the `rclonefox/` folder was introduced, keep their socket. They continue to work with the native install. |
| `rclonefox-*/rc.sock` | Private temporary folder and socket of a short-lived `rclone rcd` that rclonefox starts to save a new storage account when no running mount can do it. Removed when the account is saved. |

Nothing here needs cleaning by hand. Deleting the socket of a running mount cuts rclonefox off
from that mount until the mount is restarted.

## systemd user units

Folder: `~/.config/systemd/user/`

| File | Mode | Purpose | Safe to delete? |
|---|---|---|---|
| `rclone-<name>.service` | 0600 | The mount service rclonefox wrote. `<name>` is the remote's name in lower case, with every character other than `a-z`, `0-9`, `_`, `.` and `-` replaced by `_`. See [Mount units](mount-units.md). | Use Mount > Remove mount, which also stops and disables the service. |
| `rclone-<name>.service.bak` | as the file it copies | Copy of the unit as it was before the last change made through Mount options (or through "Raise limit" in Kept on this device). Only the latest previous version is kept. | Yes. Remove mount does not delete it. |
| `default.target.wants/rclone-<name>.service` | symlink | Created by `systemctl --user enable` when the mount starts at login. | Managed by systemd; Remove mount deletes it. |

rclonefox reads every `*.service` file in this folder to find mounts. It does not change units it
did not write unless you use Mount options or Remove mount on them.

## Mount points

| Path | Mode | Purpose |
|---|---|---|
| `~/rclone_mounts/<Remote>/` | 0700 | Where a mount created by rclonefox appears. The folder is created when the mount is created. Remove mount unmounts it and leaves the (then empty) folder in place. |

## rclone's own files

rclonefox does not own these. It reads them, and in the cases named below it changes them.

| Path | What rclonefox does with it |
|---|---|
| rclone's configuration file (usually `~/.config/rclone/rclone.conf`; `rclone config file` prints the path) | Never opened directly. Remote names and settings are read by running `rclone listremotes` and `rclone config dump`. Accounts are added by rclone itself (through remote control `config/create`, or `rclone config create` for browser sign-in). A half-written account left by a failed attempt is removed with `rclone config delete`. When a mount is created, `rclone config file` is run and the path it reports is written into the unit as `ConditionPathExists=`, so that the mount only starts when the file exists; see [Mount units](mount-units.md). |
| `~/.cache/rclone/vfs/<Remote>/…` | rclone's cached file data for a mount. Read to measure how much each cached file takes on disk. Files are deleted here by Free up local space and by `rclonefox free`, and only then. |
| `~/.cache/rclone/vfsMeta/<Remote>/…` | rclone's cache records, one small JSON file per cached file. Read by the cache check, the conflict check, Kept on this device and the file-manager plugins (fields used: `Size`, `Dirty`, `ATime`, `Fingerprint`, `Rs`). The record of a file is deleted together with its data by Free up local space. |

The cache folders are taken from the mount's own answer (`vfs/stats`) when it listens on a socket.
For a mount on a TCP port, folders it reports are accepted only if they lie inside
`~/.cache/rclone`; otherwise, and while the mount does not answer, rclonefox looks for the folder
named after the remote under `~/.cache/rclone/vfsMeta/`.

Deleting rclone's cache by hand while a mount runs is not something rclonefox does or recommends:
files that are not uploaded yet exist only there.

## Other files read

| Path | Why |
|---|---|
| `~/.ssh/known_hosts` | Not opened by rclonefox. `ssh-keygen -F` is run on it to see whether an SFTP server is already known; if so, the new SFTP remote points at this file (`known_hosts_file`). Never written. |
| `/proc/<pid>/fd/` of a mount's rclone process | Free up local space without stopping the mount skips files rclone has open. |
| `/proc/<pid>/stat` | Start time of the rclonefox process, written into `overlay.json`. |
| The journal of each mount's unit | Read with `journalctl --user -u <unit>` for the Problems tab (errors of the last 48 hours). |
| `/etc/xdg/Thunar/uca.xml` | Starting point for Thunar's custom actions when you have none of your own yet. |

## Autostart

| File | Purpose | Safe to delete? |
|---|---|---|
| `~/.config/autostart/rclonefox.desktop` | Written when "Start rclonefox in the tray when I log in" is ticked in Preferences, removed when it is unticked. Runs `rclonefox --tray`. | Yes; it is the same as unticking the box. |

The Flatpak build does not write this file. It asks the desktop, through the Background portal,
to start it at login; any autostart entry is then written and owned by the desktop
(`~/.config/autostart/io.github.bluefoxconsultant.rclonefox.desktop` is the name rclonefox looks
for).

## File-manager integrations

### Dolphin (per-user install from Preferences or `rclonefox integrate dolphin`)

| File | Purpose |
|---|---|
| `~/.local/lib/qt6/plugins/kf6/overlayicon/rclonefoxoverlay.so` | Status emblems. |
| `~/.local/lib/qt6/plugins/kf6/kfileitemaction/rclonefoxmenu.so` | Right-click submenu. |
| `~/.local/bin/rclonefox-overlay-probe` | Test helper that loads both plugins the way KIO does and prints what they answer for the paths given to it. |
| `~/.config/plasma-workspace/env/rclonefox.sh` | Adds `~/.local/lib/qt6/plugins` to `QT_PLUGIN_PATH` at login so that Plasma finds the plugins. |
| `~/.local/share/icons/hicolor/scalable/emblems/rclonefox-*.svg` | The four emblem icons (`cloud`, `local`, `kept`, `syncing`). |

Removing the integration deletes the two plugins, the probe and the environment file. The emblem
icons stay. The build uses a temporary folder under `/tmp` that is removed when it ends.

A distribution package installs the plugins system-wide instead, under Qt's plugin folder
(`/usr/lib/qt6/plugins/kf6/` on Arch, `/usr/lib64/qt6/plugins/kf6/` on Fedora and openSUSE);
those are removed with the package.

### Nautilus

| File | Purpose |
|---|---|
| `~/.local/share/nautilus-python/extensions/rclonefox_nautilus.py` | The extension (menu and emblems). Deleted when the integration is removed. |
| `~/.local/share/icons/hicolor/scalable/emblems/rclonefox-*.svg` | Emblem icons, shared with Dolphin. Not deleted. |

### Thunar

| File | Mode | Purpose |
|---|---|---|
| `~/.config/Thunar/uca.xml` | 0600 | Thunar's custom actions. rclonefox adds entries whose `unique-id` starts with `rclonefox-` and leaves all others as they are. Removing the integration removes exactly those entries. |
| `~/.config/Thunar/uca.xml.before-rclonefox` | as the original | Copy of `uca.xml` as it was before rclonefox first changed it. Written once; never overwritten. Safe to delete once you are satisfied; copy it back over `uca.xml` to undo everything. |

## Program files

Per-user install (`sh install.sh`):

| Path | Content |
|---|---|
| `~/.local/share/rclonefox/rclonefox/` | The Python package. |
| `~/.local/share/rclonefox/dolphin-plugin/` | Sources of the Dolphin plugins and the emblem icons. |
| `~/.local/share/rclonefox/docs/` | The documentation, with the screenshots. Help > User guide opens `docs/user-guide/index.md` from here. |
| `~/.local/share/rclonefox/README.md`, `LICENSE` | Overview and licence. |
| `~/.local/bin/rclonefox` | Launcher script (`python3 -P -m rclonefox`). |
| `~/.local/share/applications/io.github.bluefoxconsultant.rclonefox.desktop` | Menu entry. |
| `~/.local/share/metainfo/io.github.bluefoxconsultant.rclonefox.metainfo.xml` | Description of the app for software centres. |
| `~/.local/share/icons/hicolor/scalable/apps/io.github.bluefoxconsultant.rclonefox.svg` | Application icon. |
| `~/.local/share/icons/hicolor/scalable/apps/rclonefox.svg` | The same icon under the name the file-manager plugins look for. |

The program is copied, not linked, so the installed copy does not depend on the folder it was
installed from. Run `sh install.sh` again after changing the code or downloading a newer version.
The script also removes `~/.local/share/applications/rclonefox.desktop`, the menu entry's name
before version 0.7. With `XDG_DATA_HOME` set, that folder replaces `~/.local/share` in all of
these paths; the launcher is always in `~/.local/bin/`.

Arch package (`packaging/PKGBUILD`): the package and the Dolphin plugin sources under
`/usr/share/rclonefox/`, the launcher at `/usr/bin/rclonefox`, the desktop entry, metainfo and
icons under `/usr/share`, the licence under `/usr/share/licenses/rclonefox/`, and the Dolphin
plugins, probe and emblems system-wide. The documentation is under `/usr/share/doc/rclonefox/`:
`README.md`, the Markdown pages of `docs/`, and the `user-guide/` and `reference/` folders, without
the screenshots. Help > User guide opens `/usr/share/doc/rclonefox/user-guide/index.md`.

Flatpak: the program is inside the Flatpak; it contains the Python package only, without the
documentation and the Dolphin plugin sources. Help > User guide opens the guide on the project's
website.

## In the Flatpak build

The Flatpak build runs in a sandbox with its own XDG folders, so rclonefox's own files are
elsewhere:

| Native install | Flatpak build |
|---|---|
| `~/.config/rclonefox/` | `~/.var/app/io.github.bluefoxconsultant.rclonefox/config/rclonefox/` |
| `~/.local/share/rclonefox/` (`activity.jsonl`, `wanted.json`, `whole-mount-passes.json`) | `~/.var/app/io.github.bluefoxconsultant.rclonefox/data/rclonefox/` |
| `~/.cache/rclonefox/` | `~/.var/app/io.github.bluefoxconsultant.rclonefox/cache/rclonefox/` |
| `/run/user/<uid>/rclonefox.sock` | `/run/user/<uid>/app/io.github.bluefoxconsultant.rclonefox/rclonefox.sock` |

A native install and the Flatpak build on the same computer therefore have separate settings,
history and remembered queue settings. The SFTP `known_hosts` file of the Flatpak build is in its
own configuration folder, and SFTP remotes created there point at that path.

What is shared with the host, because the mounts live there:

| Path | Access from the Flatpak |
|---|---|
| `~/.config/systemd/` | Read and write: the mount units. |
| `~/.cache/rclone/` | Read and write: rclone's cache, for the cache check and Free up local space. |
| `~/rclone_mounts/` | Read and write: the mount points. |
| `/run/user/<uid>/rclonefox/` | The remote-control sockets of the mounts. |

Nothing else in the home folder is visible to the Flatpak build. rclone, `systemctl`,
`journalctl`, the OpenSSH tools and the other helper programs are run on the host, outside the
sandbox. The file-manager integrations and `~/.config/autostart/` are not available to it.

## Removing everything

To remove rclonefox for one user:

1. In the app, remove the mounts you no longer want (Mount > Remove mount). Then quit.
2. Uninstall the program:
   - Per-user install: run `sh uninstall.sh` from the source folder. It removes the file-manager
     integrations (`rclonefox unintegrate dolphin thunar nautilus`), the program files listed
     above, the launcher, the menu entry, the metainfo file, the icons and
     `~/.config/autostart/rclonefox.desktop`. Settings, history and mount services are left in
     place. `sh uninstall.sh --purge` also deletes `~/.config/rclonefox/`,
     `~/.local/share/rclonefox/` and `~/.cache/rclonefox/`.
   - Arch package: remove the file-manager integrations you installed per user and untick start
     at login in Preferences, then remove the package with pacman.
   - Flatpak: `flatpak uninstall --delete-data io.github.bluefoxconsultant.rclonefox` removes the
     program and its folders under `~/.var/app/`.
3. Without `--purge`, delete `~/.config/rclonefox/`, `~/.local/share/rclonefox/` and
   `~/.cache/rclonefox/` yourself if you want the settings and history gone.
4. Delete leftover `~/.config/systemd/user/rclone-*.service.bak` files.

Neither script nor package removal touches the mount services
(`~/.config/systemd/user/rclone-*.service`): mounts you did not remove in step 1 keep running and
keep starting at login. rclone's configuration and cache are not rclonefox's and are left alone.
The emblem icons (`~/.local/share/icons/hicolor/scalable/emblems/rclonefox-*.svg`) are also left.
Before deleting `~/.config/rclonefox/known_hosts`, see the note about SFTP remotes above.
