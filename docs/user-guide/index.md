# rclonefox user guide

rclonefox is a tray app for the Linux desktop. It shows what your rclone mounts are still
uploading and lets you control it: reorder the queue, hold files, limit or pause uploads, free up
local cache space, keep chosen files on the device, and create, edit or remove the mounts
themselves.

![The main window](../screenshots/main-window.png)

## What rclonefox is

- A front end to **rclone mounts**. Each mount is an `rclone mount` process run as a systemd user
  service. rclonefox talks to that process through rclone's remote control.
- A way to **set up** such mounts without a terminal: a wizard for storage accounts, a browser
  sign-in for Nextcloud, and an editor for the mount options.
- A **monitor**: it tells you when uploads stall, when an upload fails, when a mount stops
  answering, when a file in the cache was never queued for upload, and when an upload would
  overwrite a newer copy on the remote.

## What rclonefox is not

- It is **not a sync program**. rclone does all the work: it downloads a file when you open it,
  keeps a local copy in its cache, and uploads the file after you save it. If rclonefox is not
  running, your mounts keep working and keep uploading.
- It does **not keep a full copy** of your storage on the computer. Files are fetched when they are
  opened. "Always keep on this device" keeps chosen files and folders in the cache, as well as
  rclone allows (see [Cache and local space](cache-and-space.md)).
- It does **not replace rclone**. rclone must be installed, and anything the wizard does not cover
  can still be done with `rclone config`.

A few features only work while rclonefox is running, because rclone has no equivalent of its own:
priority rules, conflict detection, the automatic pause, keeping files on the device, and putting
back holds, upload order and the speed limit after a mount restarts.

## Contents

| Page | What it covers |
| --- | --- |
| [Getting started](getting-started.md) | Requirements, first launch, adding a first account, what a mount is, how existing mounts are found, starting at login. |
| [The main window](main-window.md) | Sidebar, header cards, notes, tabs, toolbar, every menu entry with its shortcut, status bar messages. |
| [The upload queue](upload-queue.md) | Columns, filter, moving and holding files, reordering, speed limit and pause, priority rules, what survives a mount restart. |
| [Cache and local space](cache-and-space.md) | The local cache, the check for files not uploaded, freeing space and the question about copies the storage no longer has, keeping files on the device, the cache limit. |
| [Problems and conflicts](problems-and-conflicts.md) | Mount states, notifications, the Problems tab, upload conflicts, the automatic pause. |
| [Accounts and mounts](accounts.md) | The storage account wizard, every supported service and its fields, Nextcloud sign-in, mount options, restart, remove, where passwords are stored. |
| [Tray icon and compact panel](tray-and-panel.md) | Icon states and badges, the compact panel, the tray menu, appearance settings. |
| [File managers](file-managers.md) | Dolphin, Thunar and GNOME Files integration, the right-click actions, opening items on the service's website, internal and public links, Nextcloud share options, the command line. |
| [Preferences](preferences.md) | Every setting on the three tabs, and languages. |

## Ways to install

rclonefox can be installed natively (the per-user install script or a distribution package) or as
a Flatpak; see [Installing](../install.md). The Flatpak build has some limits: no Dolphin, Thunar
or GNOME Files integration, it only reaches mounts whose remote-control socket is in
`$XDG_RUNTIME_DIR/rclonefox/`, and rclone itself must be installed on the host. See
[Flatpak](../flatpak.md) for details. The rest of this guide applies to both.

## More

- [Troubleshooting](../troubleshooting.md): what to do when something does not work.
- Reference: [command line](../reference/command-line.md),
  [settings file](../reference/configuration.md), [files](../reference/files.md),
  [mount services](../reference/mount-units.md).
- [Security](../security.md): where passwords are kept and what rclonefox trusts.

**Help > User guide** (F1) opens this guide from inside the program.
