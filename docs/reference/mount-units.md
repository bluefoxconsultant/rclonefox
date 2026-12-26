# Mount units

Each mount is an `rclone mount` process run by a systemd user service. rclonefox writes that
service file when you create a mount, reads the service files to find mounts, and edits or removes
them on request. This page describes the file, the default flags, and how units written by hand
fit in.

All examples use a remote called `Work` for a user whose home is `/home/alex`.

## Where units live and how they are named

| Item | Value |
|---|---|
| Folder | `~/.config/systemd/user/` |
| Unit name | `rclone-<slug>.service` |
| `<slug>` | The remote's name in lower case; every character other than `a-z`, `0-9`, `_`, `.`, `-` becomes `_`. `Work` gives `rclone-work.service`. |
| Mount point | `~/rclone_mounts/<Remote>` (the remote's name as it is), created with mode 0700 |
| Remote-control socket | `$XDG_RUNTIME_DIR/rclonefox/rclone-<slug>.sock` |
| File mode | 0600 |

A remote can have one unit made by rclonefox. New mount refuses to overwrite an existing unit file.

## The unit rclonefox writes

For the remote `Work`, mounted whole, the file is:

```ini
[Unit]
Description=Mount Work via rclone
After=network-online.target
Wants=network-online.target
ConditionPathExists=%h/.config/rclone/rclone.conf

[Service]
Type=exec
ExecStartPre=-/usr/bin/fusermount3 -uz %h/rclone_mounts/Work
ExecStartPre=/usr/bin/mkdir -p %h/rclone_mounts/Work
ExecStartPre=/usr/bin/rm -f %t/rclonefox/rclone-work.sock
ExecStart=/usr/bin/rclone mount Work: %h/rclone_mounts/Work \
  --vfs-cache-mode full \
  --vfs-cache-max-age 1000h \
  --vfs-cache-max-size 50G \
  --dir-cache-time 1000h \
  --attr-timeout 1m \
  --vfs-fast-fingerprint \
  --buffer-size 8M \
  --vfs-read-ahead 0 \
  --vfs-read-chunk-size 4M \
  --vfs-write-back 10s \
  --vfs-disk-space-total-size 1P \
  --no-modtime \
  --no-checksum \
  --low-level-retries 20 \
  --umask 077 \
  --daemon-timeout=5m \
  --allow-non-empty \
  --rc \
  --rc-addr unix://%t/rclonefox/rclone-work.sock \
  --rc-no-auth
ExecStop=/usr/bin/fusermount3 -uz %h/rclone_mounts/Work
Restart=on-failure
RestartSec=10
RuntimeDirectory=rclonefox
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
Environment=PATH=/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=default.target
```

`%h` is systemd's specifier for the home folder and `%t` for the runtime folder
(`$XDG_RUNTIME_DIR`, normally `/run/user/<uid>`).

Three things in the file depend on the machine it was written on: the full paths of `rclone` and
of the unmount helper (`fusermount3`, else `fusermount`) are the ones found when the mount was
created, and the `ConditionPathExists=` line names the configuration file that `rclone config file`
reported at that moment.

### Line by line

| Line | Purpose |
|---|---|
| `Description=` | Shown by `systemctl --user status`. |
| `After=`, `Wants=network-online.target` | Ask for the mount to start once the network is up. A systemd user manager does not always provide this target; where it does not, the lines have no effect, and `Restart=on-failure` covers a start that came too early. |
| `ConditionPathExists=<rclone's configuration file>` | Do not start while rclone's configuration file is not there, for example when an encrypted home folder is not open yet. The unit is then skipped, not marked as failed. A path inside the home folder is written with `%h`. The line is left out when rclone does not report a configuration file, or when the path contains spaces, quotes or backslashes. |
| `Type=exec` | The service counts as started once the rclone program has actually been executed, so a missing binary is reported as a failed start. |
| `ExecStartPre=-<fusermount3> -uz <mount point>` | Detach a mount left behind by an rclone that crashed or was killed. The leading `-` tells systemd to ignore the error when nothing is mounted. `fusermount3` is used when it is installed, `fusermount` otherwise. |
| `ExecStartPre=/usr/bin/mkdir -p <mount point>` | Make sure the mount point exists. |
| `ExecStartPre=/usr/bin/rm -f <socket>` | Remove a socket file left over from a crash. rclone refuses to start when the file it should listen on already exists. This line is written only when `--rc-addr` names a socket file. |
| `ExecStart=` | The mount itself: `rclone mount <source> <mount point>` followed by one flag per line. |
| `ExecStop=<fusermount3> -uz <mount point>` | Stop by detaching the mount, which lets rclone exit in an orderly way. `-z` detaches even while files are open. |
| `Restart=on-failure`, `RestartSec=10` | Start again ten seconds after a crash or a failed start. A normal stop is not followed by a restart. |
| `RuntimeDirectory=rclonefox` | systemd creates `$XDG_RUNTIME_DIR/rclonefox/` before the service starts. All mounts keep their remote-control sockets there. |
| `RuntimeDirectoryMode=0700` | Only the owner can enter that folder, so only the owner's programs can reach the sockets, whatever the mode of the socket files themselves. |
| `RuntimeDirectoryPreserve=yes` | Keep the folder when this service stops. Without it systemd would delete the folder, and with it the sockets of the other mounts that share it. |
| `Environment=PATH=…` | A fixed search path for rclone, which runs the `fusermount` helper to mount. |
| `WantedBy=default.target` | What "start at login" enables: `systemctl --user enable` links the unit into the user's default target. |

### Escaping

Remote names and folders can contain characters that mean something to systemd. When writing the
unit, rclonefox doubles `%` and `$` in the source and the mount point (`%%`, `$$`) and quotes
words that contain spaces or quotes. A remote folder named `50% $x` is written as `50%% $$x`. A
backslash in the remote folder is refused ("A backslash cannot be used in the remote folder."),
because systemd interprets backslash sequences even inside quotes.

Mount options shows the remote path with the doubling undone, and doubles it again when saving:
you type and read the real name. The exception is a unit written by hand whose source uses
systemd specifiers or variables, that is, a `%` or `$` that is not doubled (for example
`Work:%H`). Such a source is shown exactly as it is in the file and saved exactly as typed, so the
specifier keeps working. In that case write `%%` and `$$` yourself for literal characters.

Flags are different: they are written into the unit as you typed them. In a flag value, write
`%%` for a percent sign and `$$` for a dollar sign.

## Default flags

These are the flags a new mount starts with, in the order they are written. They can all be
changed in the New mount dialog and later in Mount options. The table says what each flag does
with the value used here; rclone's documentation (`rclone mount --help` and the pages of
rclone.org) has the full description.

| Flag | What it does |
|---|---|
| `--vfs-cache-mode full` | Files are read and written through a local disk cache. A saved file is complete in the cache first and uploaded afterwards: that is the upload queue. Everything rclonefox shows and controls depends on it. |
| `--vfs-cache-max-age 1000h` | A cached file that has not been opened for 1000 hours (about six weeks) is removed from the cache. |
| `--vfs-cache-max-size 50G` | Upper limit for the cache. When it is exceeded rclone removes the least recently used files that are already uploaded. Files waiting to upload are not removed, so the cache can exceed the limit for a while. The storage account wizard sets this from its "Local cache limit" field, and Kept on this device can raise it. |
| `--dir-cache-time 1000h` | Folder listings are remembered for 1000 hours. Changes made through the mount itself are seen at once, and Google Drive, OneDrive and Dropbox announce the changes made elsewhere. The others (WebDAV and Nextcloud, S3, B2, SFTP, FTP, SMB, pCloud, Box…) do not, so their mounts get `--dir-cache-time 5m` instead, rclone's own default: a folder is listed again when it is opened more than five minutes after its last listing. To see a change sooner, use **Refresh folder** (`rclonefox refresh`). Mounts made before this rule keep the flag they were made with. |
| `--attr-timeout 1m` | The kernel may reuse a file's attributes (size, times) for one minute before asking rclone again. |
| `--vfs-fast-fingerprint` | To recognise a changed remote file, the cache compares only the attributes that are quick to get on that remote, leaving out those that are slow there. |
| `--buffer-size 8M` | Memory used to read ahead for each open file: 8 MiB. |
| `--vfs-read-ahead 0` | No additional read-ahead to disk beyond the memory buffer. |
| `--vfs-read-chunk-size 4M` | Size of the first range requested from the remote when a file is read: 4 MiB. |
| `--vfs-write-back 10s` | A file is uploaded ten seconds after it was last closed. A file saved again within that time is uploaded once. |
| `--vfs-disk-space-total-size 1P` | The total size the mount reports as a disk when the remote does not report one: 1 PiB. |
| `--no-modtime` | Modification times are not read from or written to the remote. Files in the mount therefore do not carry the remote's modification times. |
| `--no-checksum` | Checksums are not compared after uploads and downloads. |
| `--low-level-retries 20` | A failed low-level operation is retried up to 20 times before it counts as an error. |
| `--umask 077` | Files and folders in the mount are accessible to their owner only. |
| `--daemon-timeout=5m` | Time limit for rclone to answer the kernel: five minutes. |
| `--allow-non-empty` | Mount even if the mount point folder is not empty. |
| `--rc` | Turn on rclone's remote control, which rclonefox talks to. |
| `--rc-addr unix://%t/rclonefox/rclone-<slug>.sock` | Listen on a socket file in a folder only the owner can enter, instead of a TCP port. |
| `--rc-no-auth` | No password on the remote control. This is acceptable only because of where it listens; see [Security](../security.md#trust-boundaries). |

One more flag is added for SFTP remotes:

| Flag | What it does |
|---|---|
| `--sftp-idle-timeout 5m` | Idle SSH connections are closed after five minutes. |

If you remove `--rc` or `--rc-addr`, the mount still works but rclonefox can no longer see it. The
dialogs ask for confirmation before saving such a unit.

## How mounts are discovered

rclonefox reads the unit files directly; it does not ask systemd. At start, and again after every
mount action in the app, it does the following:

1. Every file matching `~/.config/systemd/user/*.service` is read. Other unit folders, drop-in
   folders and system units are not looked at.
2. Lines ending in a backslash are joined. The first `ExecStart=` line whose program is called
   `rclone` and whose first or second argument is `mount` is taken. Prefix characters systemd
   allows before the program (`-`, `@`, `+`, `!`) are ignored.
3. If that command has neither `--rc` nor an `--rc-addr` flag, the unit is not a mount rclonefox
   can use and is skipped.
4. In each word, `%h`, `%t`, `%%` and `$$` are replaced as systemd would. Other specifiers and
   environment variables are not expanded.
5. The words between `mount` and the first flag are the positional arguments: the first is the
   source (`Work:` or `Work:folder`), the second the mount point.
6. The mount's name is the part of the source before the colon. Without a source, it is the unit's
   file name without `.service`.
7. The remote-control address comes from `--rc-addr` (`--rc-addr VALUE` or `--rc-addr=VALUE`):

   | Value | Address used |
   |---|---|
   | `unix:///path` | that socket |
   | `/path` | that socket |
   | `host:port` | `http://host:port` |
   | `:port` | `http://127.0.0.1:port` |
   | missing | `http://127.0.0.1:5572`, rclone's default |

8. `--rc-user` and `--rc-pass`, when present, are used for HTTP basic authentication.

Afterwards the entries of `endpoints` in the settings file are added
([Configuration](configuration.md#endpoints)).

Two rules settle clashes:

- Mounts are told apart by their remote-control address. When two units name the same address,
  only one of them is listed (the one whose file name sorts last), and an endpoint with that
  address replaces both.
- When two mounts have the same name, for example two folders of one remote, each is shown as
  `Name (folder)`, using the last part of its mount point.

The Flatpak build finds the same units, but can only reach mounts whose socket is in
`$XDG_RUNTIME_DIR/rclonefox/`. Others are listed and shown as not responding, with a hint to
change `--rc-addr`; see [Flatpak](../flatpak.md).

## Making a hand-written unit visible

A unit you wrote yourself appears in rclonefox when:

- it is a file named `*.service` directly in `~/.config/systemd/user/`;
- its `ExecStart=` runs a program named `rclone` with `mount` as the first or second argument (a
  wrapper script is not recognised);
- the source and the mount point come directly after `mount`, before any flag;
- it has `--rc`, and preferably `--rc-addr` with a socket;
- paths use only `%h` and `%t` as specifiers.

A minimal example:

```ini
[Unit]
Description=Mount Work via rclone

[Service]
Type=exec
RuntimeDirectory=rclonefox
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
ExecStartPre=/usr/bin/rm -f %t/rclonefox/rclone-work.sock
ExecStart=/usr/bin/rclone mount Work: %h/cloud/work \
  --vfs-cache-mode full \
  --rc --rc-addr unix://%t/rclonefox/rclone-work.sock --rc-no-auth
ExecStop=/usr/bin/fusermount3 -uz %h/cloud/work
Restart=on-failure

[Install]
WantedBy=default.target
```

```
systemctl --user daemon-reload
systemctl --user enable --now rclone-work.service
```

Then quit rclonefox from the tray menu and start it again; the list of mounts is not refreshed
while it runs unless a mount action is performed in the app.

Without `--vfs-cache-mode full` (or at least `writes`) the mount has no upload queue for rclonefox
to show.

If rclone runs somewhere rclonefox cannot parse (a wrapper script, another unit folder, no systemd
at all), list its remote control under `endpoints` in the settings file instead.

### Moving an older unit to the socket folder

Units written by earlier versions listen on `$XDG_RUNTIME_DIR/rclone-<slug>.sock`. They keep
working with the native install. To move one to the shared folder, which the Flatpak build
requires:

1. Select the mount and open Mount > Mount options.
2. Change the `--rc-addr` line to `--rc-addr unix://%t/rclonefox/rclone-<slug>.sock`.
3. Leave "Restart the mount now" ticked and confirm.

rclonefox adds the `RuntimeDirectory…` lines and updates the `ExecStartPre=/usr/bin/rm -f` line
itself. In a unit you maintain by hand, make the same three changes and run
`systemctl --user daemon-reload` before restarting it.

## What Mount options does

Mount > Mount options opens the unit of the selected mount. It shows:

- the service name and the mount point (not editable);
- the remote path, for example `Work:` or `Work:Projects`, with `%%` and `$$` shown as `%` and `$`
  (see [Escaping](#escaping));
- the flags, one per line;
- "Start this mount when I log in";
- "Restart the mount now to apply the changes" (ticked by default).

The flags are shown the way they are grouped in the unit: each word that starts with `-` begins a
line, and the words that follow it (its value) stay on that line. Empty lines and lines starting
with `#` are dropped when you confirm. Every remaining line must start with `-` and have balanced
quotes; the remote path must contain a colon.

On OK:

1. The current file is copied to `rclone-<slug>.service.bak`, replacing an earlier copy.
2. Only the `ExecStart=` command is rewritten, with the same rclone binary and mount point, the
   new remote path and the new flags. The `ExecStartPre=/usr/bin/rm -f … .sock` line is
   regenerated to match `--rc-addr` (and dropped if `--rc-addr` is no longer a socket). If a flag
   places the socket in `%t/rclonefox/` and the unit has no `RuntimeDirectory=` line yet, the
   three `RuntimeDirectory…` lines are added to `[Service]`. All other lines of the unit stay as
   they were.
3. `systemctl --user daemon-reload` is run.
4. With the restart box ticked, the unit is restarted. Otherwise the change applies the next time
   the mount starts.
5. If the login box changed, the unit is enabled or disabled.

When the file written in step 2 would be exactly the file already there (the remote path and the
flags unchanged, and no socket or `RuntimeDirectory` line to bring up to date), steps 1 to 4 are
skipped: nothing is written and the mount is not restarted, even with the restart box ticked.
To apply flags saved earlier with the box unticked, use Mount > Restart mount. The mount's own
intervals for reading folders again are kept in rclonefox's settings, not in the unit.

A restart interrupts uploads in progress (they start over) and programs lose files they have open
on the mount. Queued files stay in the cache and are queued again. Holds, upload order and the
speed limit are put back by rclonefox; see
[Architecture](../architecture.md#restoring-remembered-settings).

If the `ExecStart=` line cannot be understood (it is not an `rclone mount` with source and mount
point), the dialog reports that and changes nothing.

To undo a change, copy the `.bak` file back over the unit, run
`systemctl --user daemon-reload` and restart the unit.

"Raise limit" in Cache > Kept on this device uses the same mechanism: it replaces
`--vfs-cache-max-size` in the unit, keeps a `.bak` copy, and does not restart the mount. The new
limit applies at the next restart.

## What Restart mount does

It runs `systemctl --user restart <unit>` after asking for confirmation. A mount is only reported
as "not responding" after 25 seconds of silence, which covers a normal restart; stall and error
alerts for the mount are also held back for 30 seconds.

## What Remove mount does

After confirmation, in this order:

1. `systemctl --user stop <unit>`
2. `systemctl --user disable <unit>`
3. The mount point is detached with `fusermount3 -uz` (or `fusermount -uz`), in case it is still
   mounted.
4. The unit file and its link in `default.target.wants/` are deleted.
5. `systemctl --user daemon-reload`

What is left alone:

- the remote in rclone's configuration (the account and its password);
- rclone's local cache for the remote, including files that were still waiting to upload: they
  upload only if you create the mount again;
- the mount point folder;
- a `.service.bak` copy, if there is one;
- rules, pins and remembered settings that name the mount.

## What creating a mount does

New mount, the Nextcloud sign-in and the storage account wizard all end the same way:

1. The mount point `~/rclone_mounts/<Remote>` is created with mode 0700.
2. The unit file is written with mode 0600.
3. `systemctl --user daemon-reload`
4. `systemctl --user enable --now <unit>` when the mount should start at login, otherwise
   `systemctl --user start <unit>`.

If the service cannot be started, the unit is disabled and deleted again, so that the same name
can be tried once more.

## See also

- User guide: [Accounts](../user-guide/accounts.md), [Cache and space](../user-guide/cache-and-space.md)
- [Troubleshooting](../troubleshooting.md#the-mount-does-not-start-after-a-crash)
- [rclone remote-control API](rclone-api.md)
