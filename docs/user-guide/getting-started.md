# Getting started

## Requirements

| What | Why |
| --- | --- |
| rclone 1.68 or newer | rclone does the mounting and uploading. rclonefox reads and reorders the upload queue through rclone's remote control, which older versions do not offer. Check with `rclone version`. |
| FUSE (`fusermount3`, or the older `fusermount`) | `rclone mount` needs it to create the folder. The mount services use `fusermount3` when it is installed and `fusermount` otherwise. |
| A systemd user session | Each mount runs as a systemd user service, and rclonefox uses `systemctl --user` and `journalctl --user`. |
| Python 3.11 or newer | rclonefox is written in Python. |
| PyQt6 with QtSvg | The interface. QtSvg draws the tray icon. |
| A system tray that supports StatusNotifier | The tray icon. KDE Plasma has it. GNOME needs an extension such as AppIndicator support. Without a tray, rclonefox still works as a normal window. |

Optional:

- OpenSSH tools (`ssh-keygen`, `ssh-keyscan`): needed to add an SFTP account.
- `openssl`: needed to create public links on a Nextcloud mount.
- `notify-send` (libnotify): notifications for actions started from a file manager or the command
  line.
- `wl-copy` and `wl-paste` (wl-clipboard): on Wayland, needed to put links on the clipboard from
  the file-manager menu.
- NetworkManager and UPower: needed for the automatic pause on a metered connection or on battery.
- g++, Qt 6 and KDE Frameworks 6 headers: to build the Dolphin plugins. The `nautilus-python`
  package: for the GNOME Files extension.

How to install rclonefox and these packages is described in [Installing](../install.md).

With the Flatpak build, rclone itself must be installed on the host, and some features are not
available. See [Flatpak](../flatpak.md).

## Starting rclonefox

Start it from the application menu, or from a terminal:

    rclonefox             # open the window
    rclonefox --tray      # start hidden in the tray
    rclonefox --version   # print the version and exit

With the Flatpak build the command is `flatpak run io.github.bluefoxconsultant.rclonefox`.

The desktop entry and icon are named `io.github.bluefoxconsultant.rclonefox`.

If rclone is not installed, a message says so when rclonefox starts: "rclone was not found on this
computer." Install rclone, then start rclonefox again.

Only one rclonefox runs at a time. Starting it a second time brings the existing window to the
front.

Closing the window does not quit the program: it stays in the tray. To quit, use **File > Quit**
(Ctrl+Q) or **Quit** in the tray menu. On a desktop without a system tray there is nowhere to
stay, so closing the window quits the program.

Your mounts do not depend on rclonefox. They keep running and uploading after you quit it.

## First launch: the welcome box

When the window opens and no mount is found, a box titled **Welcome to rclonefox** says
"No rclone mounts were found yet." and offers four buttons:

| Button | What it does |
| --- | --- |
| **Add Nextcloud account** | Opens the Nextcloud sign-in. |
| **Add another storage account** | Opens the storage account wizard. |
| **Mount an existing remote** | Opens **New mount**, for a remote you already set up with `rclone config`. |
| **Later** | Closes the box. The same choices are in the **Mount** menu. |

The box appears once each time rclonefox is started, when the window is first shown while there
is no mount.

## Adding a first account

The shortest path for a Nextcloud server:

1. Choose **Mount > Add Nextcloud account…**.
2. Type the server address, for example `cloud.example.org`.
3. Keep or change the name for the account, for example `Work`.
4. Press **Sign in with browser** and finish signing in on the page that opens.
5. rclonefox saves the account and, if the box is ticked, mounts it at `~/rclone_mounts/Work`.

For any other service:

1. Choose **Mount > Add storage account…**.
2. Pick the service, press **Next**, and fill in what it asks.
3. On the last page choose what to mount and press **Finish**.

Both are described field by field in [Accounts and mounts](accounts.md).

After a few seconds the new mount appears in the list on the left. Open its folder with
**File > Open mount folder** (Ctrl+O).

## What a "mount" is here

In rclonefox a mount is four things together:

- **A systemd user service** named `rclone-<name>.service`, stored in `~/.config/systemd/user/`.
  `<name>` is the account name in lower case; characters other than letters, digits, `_`, `.` and
  `-` become `_`. An account called `Work` gets `rclone-work.service`.
- **A folder**, `~/rclone_mounts/<Name>`, where the storage appears. For the account `Work` that is
  `~/rclone_mounts/Work`. The folder is created readable by you only.
- **A local cache** (rclone's VFS cache, in `~/.cache/rclone/`). Files you open are downloaded into
  it; files you save are written to it first and uploaded a few seconds later. It has a size limit,
  50 GiB unless you choose otherwise.
- **A remote-control socket**, through which rclonefox reads the queue and gives orders. For new
  mounts it is the file `$XDG_RUNTIME_DIR/rclonefox/rclone-<name>.sock`. Only your own programs can
  reach it.

The service starts when you log in, if you left that box ticked, and systemd starts it again ten
seconds after rclone fails. You can inspect it like any other user service:

    systemctl --user status rclone-work.service
    journalctl --user -u rclone-work.service

rclonefox reads that same journal for the **Problems** tab.

## How existing mounts are found

If you already run rclone mounts as systemd user services, rclonefox picks them up by itself. Each
time the list is loaded it reads every `*.service` file in `~/.config/systemd/user/` and keeps those
that meet all of these:

- The `ExecStart=` line runs a program called `rclone` with the `mount` command.
- The line has `--rc`, an `--rc-addr`, or both. A unit with neither is ignored. With `--rc` but no
  `--rc-addr`, rclone's default address `127.0.0.1:5572` is assumed.

`--rc-addr` can be a socket file (`unix:///path` or a plain absolute path) or a host and port
(`127.0.0.1:5573`, or `:5573`). `%h` and `%t` in the line are understood. If the unit sets
`--rc-user` and `--rc-pass`, rclonefox uses them.

From the same line rclonefox takes:

- the **name** shown in the list: the remote's name, the part before the colon in `Remote:folder`;
- the **remote path** that is mounted (`Remote:` or `Remote:folder`);
- the **folder** it is mounted at.

Two mounts of the same remote get the mount folder's name added in brackets, so they can be told
apart.

A minimal unit that rclonefox will find:

    [Service]
    ExecStart=/usr/bin/rclone mount Work: %h/rclone_mounts/Work \
      --vfs-cache-mode full \
      --rc --rc-addr unix://%t/rclonefox/rclone-work.sock --rc-no-auth

Things to know about mounts you made yourself:

- Use `--vfs-cache-mode full`. The queue, the cache check and "free up space" all work on rclone's
  VFS cache.
- Prefer a socket file to a port. Remote control without a password on a port can be used by every
  program and every user on the machine. A socket in your runtime folder can only be reached by
  you.
- Older units with the socket directly in `$XDG_RUNTIME_DIR` (for example
  `unix://%t/rclone-work.sock`) keep working in the native install. The Flatpak build only reaches
  sockets inside `$XDG_RUNTIME_DIR/rclonefox/`; see [Flatpak](../flatpak.md).
- The list of mounts is read when rclonefox starts and after it adds, changes or removes a mount.
  After adding a unit by hand, quit rclonefox and start it again.

A remote-control server that is not a systemd user unit can be added by hand to the settings file,
`~/.config/rclonefox/config.json` (see [Configuration](../reference/configuration.md#endpoints)):

    {"endpoints": [{"name": "NAS", "url": "http://127.0.0.1:5572", "mountpoint": "/mnt/nas", "source": "NAS:"}]}

`url` can also be a socket, such as `"unix:///run/user/1000/rclonefox/rclone-nas.sock"`. For such an
entry the actions that need a service (**Mount options…**, **Restart mount**, **Remove mount…**, the
Problems tab's log reading) are not available, unless the entry also names the service with
`"unit"`.

## Starting at login

There are two separate settings:

- **The mounts.** Each mount has its own tick box, **Start this mount when I log in**, in the wizard
  and in **Mount > Mount options…**. It enables or disables the systemd service.
- **rclonefox itself.** Tick **Start rclonefox in the tray when I log in** in
  **Settings > Preferences… > General**. This writes the autostart entry
  `~/.config/autostart/rclonefox.desktop`, which runs rclonefox with `--tray`. The Flatpak build
  does not write that file: it asks the desktop to start it at login (the Background portal), and
  the desktop may ask you to allow it.

Mounts start at login whether or not rclonefox does.

## Where rclonefox keeps its own files

| File | Contents |
| --- | --- |
| `~/.config/rclonefox/config.json` | Settings, priority rules, the list of files kept on the device. |
| `~/.config/rclonefox/known_hosts` | Keys of SFTP servers you chose to trust. |
| `~/.local/share/rclonefox/activity.jsonl` | History of finished uploads and downloads. |
| `~/.local/share/rclonefox/wanted.json` | Speed limits, held files and upload order to put back after a restart. |
| `~/.cache/rclonefox/overlay.json` | State for the file manager plugins. |

All of them are readable by you only. Where `XDG_CONFIG_HOME`, `XDG_DATA_HOME` or
`XDG_CACHE_HOME` is set, it replaces `~/.config`, `~/.local/share` or `~/.cache`.

The Flatpak build keeps the same files in its own folders, under
`~/.var/app/io.github.bluefoxconsultant.rclonefox/` (`config/rclonefox/`, `data/rclonefox/` and
`cache/rclonefox/`). The two kinds of install do not share settings.

**Help > About rclonefox** shows the paths in use on your machine. The complete list is in
[Files](../reference/files.md).

Next: [The main window](main-window.md).
