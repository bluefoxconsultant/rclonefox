# Troubleshooting

Each entry starts from what you see, then gives the cause and what to do. Examples use a mount
called `Work` with the unit `rclone-work.service`.

Start with the logs when in doubt: [Where the logs are](#where-the-logs-are).

## Contents

- [A mount shows "Not responding"](#a-mount-shows-not-responding)
- [A mount does not appear in the list](#a-mount-does-not-appear-in-the-list)
- [The mount does not start after a crash](#the-mount-does-not-start-after-a-crash)
- ["Not uploaded and not in the queue"](#not-uploaded-and-not-in-the-queue)
- [An upload error that clears by itself](#an-upload-error-that-clears-by-itself)
- [Uploads have stalled](#uploads-have-stalled)
- [The cache is full, or kept files were dropped](#the-cache-is-full-or-kept-files-were-dropped)
- [Free up local space frees almost nothing](#free-up-local-space-frees-almost-nothing)
- [Holds, order or the speed limit were lost](#holds-order-or-the-speed-limit-were-lost)
- [The tray icon is missing](#the-tray-icon-is-missing)
- [Dolphin shows no emblems or menu after installing](#dolphin-shows-no-emblems-or-menu-after-installing)
- [Nautilus or Thunar shows nothing](#nautilus-or-thunar-shows-nothing)
- [A public link cannot be created](#a-public-link-cannot-be-created)
- [The Nextcloud sign-in window never finishes](#the-nextcloud-sign-in-window-never-finishes)
- [SFTP: key mismatch](#sftp-key-mismatch)
- [The Flatpak version cannot reach a mount](#the-flatpak-version-cannot-reach-a-mount)
- ["rclone was not found on this computer"](#rclone-was-not-found-on-this-computer)
- [The Problems tab is empty although there were errors](#the-problems-tab-is-empty-although-there-were-errors)
- [A setting changed by hand is ignored or comes back](#a-setting-changed-by-hand-is-ignored-or-comes-back)
- [Where the logs are](#where-the-logs-are)

## A mount shows "Not responding"

**What it means.** rclonefox asks each mount's remote control for its queue every few seconds.
When no call has succeeded for 25 seconds, the mount is shown as not responding and you are
notified once. Select the mount: the line under the cards shows the reason rclonefox got, for
example "No such file or directory" (the socket is not there), "Connection refused" (nothing
listens) or "timed out" (rclone is running but did not answer within 4 seconds).

**Causes and fixes.**

| Cause | Check | Fix |
|---|---|---|
| The service is stopped or failed. | `systemctl --user status rclone-work.service` | Mount > Restart mount, or `systemctl --user start rclone-work.service`. Read the log if it fails again. |
| The service keeps failing at start. | The status shows "activating (auto-restart)". | See [The mount does not start after a crash](#the-mount-does-not-start-after-a-crash) and the log. |
| rclone is running but busy or hung, for example because the remote does not answer. | The status shows "active (running)"; the reason is "timed out". | Wait if the network is down; otherwise restart the mount. |
| The unit's `--rc-addr` was changed, or `--rc` removed. | Open Mount > Mount options and look at the flags. | Restore `--rc` and `--rc-addr`. The default is `--rc-addr unix://%t/rclonefox/rclone-work.sock`. |
| Flatpak build, and the socket is outside the shared folder. | The empty queue page says so. | See [The Flatpak version cannot reach a mount](#the-flatpak-version-cannot-reach-a-mount). |

A restart from rclonefox or from `systemctl` normally takes less than 25 seconds and raises no
alert. When the mount answers again after an alert, you are told it is back.

## A mount does not appear in the list

**Cause.** rclonefox finds mounts by reading the files `~/.config/systemd/user/*.service`. A mount
is listed only if its `ExecStart=` line is an `rclone mount` command with remote control turned
on. The exact rules are in [Mount units](reference/mount-units.md#how-mounts-are-discovered).

**Check, in this order.**

1. The unit file is directly in `~/.config/systemd/user/` and its name ends in `.service`.
2. `ExecStart=` runs a program whose file name is `rclone`, not a wrapper script, and `mount` is
   its first or second argument.
3. The command has `--rc` (and preferably `--rc-addr`).
4. The remote and the mount point come right after `mount`, before any flag.
5. No other unit uses the same `--rc-addr`. Two units with the same address are one mount to
   rclonefox. Units that have `--rc` without `--rc-addr` all share rclone's default address.
6. You restarted rclonefox after adding the unit. The list is read at start and after mount
   actions made in the app, not continuously. Closing the window does not quit: use Quit in the
   tray menu, then start it again.

**If the mount is not a systemd user unit at all**, add its remote control to `endpoints` in the
settings file: [Configuration](reference/configuration.md#endpoints).

A mount created in rclonefox whose service could not be started is not left behind: the unit is
removed again and the error is shown. Fix the cause and create it once more.

## The mount does not start after a crash

**Symptom.** After rclone crashed or was killed (or after an unclean shutdown), the mount will not
come up, or the mount folder gives "Transport endpoint is not connected".

**Causes.** Two leftovers can block a new start:

| Leftover | Effect | Handled in rclonefox's units by |
|---|---|---|
| A dead FUSE mount still attached to the mount point | The folder is unusable and a new mount on it fails. | `ExecStartPre=-/usr/bin/fusermount3 -uz <mount point>` detaches it before each start. The leading `-` makes systemd ignore the error when nothing was mounted. |
| The socket file of the remote control | rclone refuses to start when the file it should listen on already exists. | `ExecStartPre=/usr/bin/rm -f <socket>` removes it before each start. |

The units also have `Restart=on-failure` with `RestartSec=10`, so a crashed mount comes back by
itself after ten seconds, running both lines first.

**Fix for units written by rclonefox.** Nothing should be needed. If the service still fails, read
the log ([Where the logs are](#where-the-logs-are)); the cause is then something else, typically
the remote or its credentials.

**Fix for hand-written units.** Clean up once by hand, then add the lines so that it does not
happen again:

```
systemctl --user stop rclone-work.service
fusermount3 -uz ~/rclone_mounts/Work
rm -f "$XDG_RUNTIME_DIR/rclonefox/rclone-work.sock"
systemctl --user start rclone-work.service
```

Saving the unit once through Mount > Mount options adds the `rm -f` line for a socket address
automatically. The `fusermount3` line has to be added by hand; copy it from
[Mount units](reference/mount-units.md#the-unit-rclonefox-writes).

**A unit that never starts and shows no error.** Units written by rclonefox normally have a
`ConditionPathExists=` line naming rclone's configuration file, at the path `rclone config file`
reported when the mount was created. If that file does not exist (yet), systemd skips the unit
silently. `systemctl --user status rclone-work.service` shows the unmet condition. If you moved
rclone's configuration file since, correct the path in the unit
(`~/.config/systemd/user/rclone-work.service`) and run `systemctl --user daemon-reload`.

The helper in these lines is `fusermount3`, or `fusermount` on a system that had no `fusermount3`
when the mount was created.

## "Not uploaded and not in the queue"

**What it means.** The cache check (Cache > Check for files not uploaded, F5, and automatically)
reads rclone's cache records and compares them with the upload queue. A file is reported when all
of this is true:

- rclone's record marks it as changed locally and not uploaded;
- the record has not been touched for five minutes;
- the file is not in the upload queue, also on a second look a moment later.

So these are files that exist only on this device and that rclone is, at that moment, not going to
upload.

**Causes and fixes.**

| Cause | Fix |
|---|---|
| The file is still open in a program. rclone queues a file when it is closed. | Save and close it. The next check no longer lists it. |
| rclone lost track of the file, for example after a crash while it was being written. | Restart the mount (Mount > Restart mount). rclone rebuilds its queue from the cache when it starts, and the file is queued again. |

Open Cache > Show last check to see the files. Do not use Free up local space as a way to "clean
up" in this situation; it never removes these files anyway, because they are not uploaded.

## An upload error that clears by itself

**Symptom.** A mount briefly shows an error, or Recently finished lists "Started over (saved
again)", and everything uploads fine.

**Cause.** When a file is saved again while it is uploading, rclone cancels the running upload and
starts a new one with the new content. It logs the cancelled upload as an error with the text
"context canceled" and adds one to its error count. Nothing was lost.

**What rclonefox does.** It recognises that message, does not flag the mount, does not notify, and
leaves these lines out of the Problems tab.

Real upload errors also clear without action in one case: rclone retries failed uploads by itself,
and when every file that failed has uploaded on a later try, the error mark on the mount is
removed. "Dismiss" in the note under the cards removes it at once. To see what happened, tick
"Show past errors too" in the Problems tab.

## Uploads have stalled

**What it means.** A mount is "Stalled" when files are due to upload, uploads are not paused, and
for the configured time (5 minutes by default) nothing moved: not the bytes transferred, not the
number of queued files, not the set of files being uploaded.

**Causes and fixes.**

| Cause | Fix |
|---|---|
| The network is down or the remote is unreachable. | Nothing in rclonefox; uploads continue when the connection returns and you are told that they are moving again. |
| The remote rejects the uploads (quota full, credentials revoked, file refused). | Look at the Problems tab and the log. The Remote storage card shows how full the remote is. |
| rclone itself is stuck. | Mount > Restart mount. Queued files stay in the cache and are queued again. |
| Large files on a slow link look stalled because the wait is longer than the threshold. | Raise "Warn when uploads stall for" in Preferences. |

Two things stall detection cannot see: a paused mount is never reported as stalled, and because it
watches the mount's total transferred bytes, a busy download can hide a stalled upload.

After resuming from a long pause, an upload may start over. "Paused" is a limit of one byte per
second, and the remote may have closed the connection in the meantime.

## The cache is full, or kept files were dropped

**Symptoms.** The Local cache card shows "Out of space"; opening files fails or is slow; a file
marked "always keep on this device" shows the cloud emblem again.

**Causes.**

- Each mount has a cache limit (`--vfs-cache-max-size`, 50 GiB by default). rclone removes the
  least recently used uploaded files when it is exceeded. Files waiting to upload cannot be
  removed, so a large backlog can fill the cache, or the disk.
- rclone cannot lock a file in its cache. "Always keep on this device" works by re-opening kept
  files every five minutes so that they count as recently used, and by downloading them again if
  they went missing. When what you keep is close to the cache limit, rclone drops some of it
  between two passes.

**Fixes.**

| Situation | What to do |
|---|---|
| Uploaded files take the space. | Cache > Free up local space. By default it confirms each file with the remote first, and it asks before removing copies of files that are no longer on the remote. |
| The upload backlog takes the space. | Let it upload; check for a pause, a low speed limit, held files or a stall. |
| Kept files are dropped. | Cache > Kept on this device warns when kept files take more than 60% of a mount's cache limit and offers "Raise limit". The new limit applies after the mount restarts. Or keep less. |
| The limit is simply too small. | Mount > Mount options, change `--vfs-cache-max-size`, restart the mount. |

"always keep" needs the rclonefox window (or tray) to be running; nothing refreshes kept files
while it is not.

## Free up local space frees almost nothing

**Symptom.** Cache > Free up local space announces many gigabytes that can be removed, runs, and
the result says that little or nothing was freed, for example "Nothing was removed from Work.
1,204 files could not be confirmed on the remote and were kept." The Local cache card is as full
as before.

**What it means.** The figure in the dialog is everything in the cache that rclone's record marks
as uploaded. With "First confirm with the remote…" ticked (the default), a copy is only removed
when the storage lists the file with the same size. Everything else is kept, and the result
message counts it.

**Causes and fixes.**

| Cause | How to recognise it | What to do |
|---|---|---|
| Most cached copies belong to files that are no longer on the storage: they were deleted, renamed or moved there from another device or the storage's website, and the copies stayed in this cache. You were asked, and "Keep them" (the default, also chosen by Enter or Esc) was the answer. | During the run a question appeared: "… are in the local cache but no longer on Work …". The result counts those files as "could not be confirmed on the remote and were kept". | Run Free up local space again. When the question appears, open its details to see the files. If they were deleted, renamed or moved on purpose, choose "Remove them too". If some were not, choose "Keep them" and copy those files out of `~/.cache/rclone/vfs/` first: they may be the last copy. |
| Folders could not be listed: the storage did not answer or answered with an error. | The result ends with "(N folders could not be listed)". | Check the connection and the mount's state, then run it again. |
| The storage lists the files with another size than the cached copies. | Files are counted as "could not be confirmed" although no question was asked and no folder failed. | Nothing to do from here; these copies differ from what the storage has and are kept. Run Cache > Check for files not uploaded to see whether something is waiting. |
| The mount was left running ("Stop rclone-work.service while removing…" unticked), and the files were open or in the upload queue. | The result says "N files in use or changed meanwhile were left alone." | Close the programs using the files, or leave the stop option ticked. |
| "Only files not opened for:" was set to a number of days. | The dialog's own figure is already small. | Set it to "Any time". |
| The space is taken by files that cannot be removed: files waiting to upload, and files marked "always keep on this device". | The dialog says how many kept files were left in place; the queue is not empty. | Let the uploads finish; stop keeping what you no longer need (Cache > Kept on this device). |
| Cancel was pressed during the confirmation. | The status bar says "Cancelled: nothing was removed." | Run it again and let it finish. |
| "Nothing to free: Work has no uploaded files in its local cache." | The message itself. | The cache holds only files waiting to upload, or nothing. |

Why a cache can be full of copies the storage no longer has, and what the two answers mean, is
explained in
[Cache and local space](user-guide/cache-and-space.md#copies-the-storage-no-longer-has).

**Freeing from a file manager or the command line** (`rclonefox free PATH`) never asks: copies the
storage does not list are always kept there. Use the window to remove them.

## Holds, order or the speed limit were lost

**Cause.** These three exist only inside the running rclone process and are gone when the mount
restarts. rclonefox remembers what you set in the window and puts it back a few seconds after the
mount answers again; the status bar says "Restored on Work after its restart".

They are not restored when:

- rclonefox was not running when the mount restarted and has not been started since;
- the change was made with the command line or a file-manager menu (`rclonefox hold …`): those
  act on the running mount only and are not remembered. Use a priority rule (`always-hold`,
  `always-first`) for something that should persist;
- the file is no longer in the queue.

## The tray icon is missing

**Cause.** rclonefox shows its icon through the desktop's system tray (the StatusNotifierItem
protocol on current desktops). Some desktops do not show such icons by themselves.

| Desktop | What to do |
|---|---|
| KDE Plasma | Works as is. Check that the panel has a System Tray widget and that the icon is not among the hidden entries. |
| GNOME | GNOME Shell has no tray of its own. Install and enable an extension that adds one, such as "AppIndicator and KStatusNotifierItem Support". |
| Other desktops and bare window managers | The panel or bar needs a system tray with StatusNotifier support. |

Without a tray, rclonefox still works as a window, with one difference: closing the window quits
the program, because it has nowhere to stay. The mounts are not affected; they keep running and
uploading, but what only rclonefox does (priority rules, conflict detection, automatic pause,
keeping files on the device) stops until it is started again. If it was started with `--tray` (as
the start-at-login entry does) nothing is visible: run `rclonefox` again, which shows the window
of the running instance.

## Dolphin shows no emblems or menu after installing

Work through these in order.

1. **Log out and in again.** A per-user install (Preferences > File managers, or
   `rclonefox integrate dolphin`) puts the plugins in `~/.local/lib/qt6/plugins/kf6/`. Plasma only
   looks there when `QT_PLUGIN_PATH` says so, which the installer arranges with
   `~/.config/plasma-workspace/env/rclonefox.sh`. That file is read at login. Restarting Dolphin
   is not enough the first time.
2. **Not a Plasma session?** That file is only read by Plasma. Elsewhere, set `QT_PLUGIN_PATH`
   yourself or install system-wide (next point).
3. **System-wide instead.** The distribution package puts the plugins in Qt's own plugin folder:
   `/usr/lib/qt6/plugins/kf6/overlayicon/` and `/usr/lib/qt6/plugins/kf6/kfileitemaction/` on Arch,
   `/usr/lib64/qt6/plugins/kf6/…` on Fedora and openSUSE, where
   Dolphin finds them after being restarted, without logging out. You can copy the two `.so`
   files there yourself; the installer prints the commands.
4. **Test the plugins.** `rclonefox-overlay-probe ~/rclone_mounts/Work` loads both plugins the
   way Dolphin does and prints whether each loaded and what it answers for the path.
5. **Start rclonefox once.** The plugins read `~/.cache/rclonefox/overlay.json`, which rclonefox
   writes. Until that file exists there is nothing to show. The menu appears only when every
   selected item is inside a mount rclonefox knows.
6. **The build failed.** It needs `g++` and the Qt 6 and KDE Frameworks 6 (KIO) development
   files. The error text of the build is shown.

Emblems for "waiting to upload" are exact while rclonefox runs. When it is not running, the
plugins fall back to rclone's cache records.

## Nautilus or Thunar shows nothing

| File manager | Check |
|---|---|
| GNOME Files (Nautilus) | The nautilus-python package must be installed, or Nautilus ignores Python extensions. Restart Files with `nautilus -q`. Emblems are worked out when a folder is loaded; reload it (F5) to see them change. |
| Thunar | Restart it with `thunar -q`. The entries are custom actions and show in every folder; outside a mount they only report that the item is not in an rclone mount. After an update or a change of language, rclonefox rewrites them when it starts (the status bar says so); restart Thunar then. |

The Flatpak build has no file-manager integration.

## A link or the share options do not work

These entries act on the storage service itself, so the service gives most of the answers. See
[Actions of the storage service](user-guide/file-managers.md#actions-of-the-storage-service) for
which service offers what.

| Message | Cause | Fix |
|---|---|---|
| "… cannot make public links." / "… has no web page for its files." / "… is not a Nextcloud account." | The mount's service does not offer that action. The service is recognised from the rclone remote: a WebDAV remote with vendor Nextcloud (or ownCloud) whose address contains `/remote.php/dav/files/`, or a remote of type `drive`, `onedrive`, `dropbox`, `box`, `pcloud` or `s3`. | Use the service's own website. For a Nextcloud server set up by hand as a generic WebDAV remote, set its vendor to `nextcloud` and its address to the `…/remote.php/dav/files/<user>` form. |
| "Choose one file or folder." | Several items were selected. | One item at a time. |
| "… does not have this item yet. Wait until it has finished uploading." | The file is still in the upload queue, so the service does not know it. | Wait for the upload (or move it to the front of the queue). |
| "S3 can make public links to files only, not to folders." | S3 signs an address per file. | Make a link for each file. |
| "This Nextcloud server requires a password on public links. Use Share options… to create one." | The administrator requires a password on links. | Use **Share options… > New public link…**, where the password is asked. |
| "Nextcloud is limiting how many shares can be made in a short time. Try again in a few minutes." | Nextcloud refuses new shares from one account above a limit over a few minutes. | Wait a few minutes. |
| "The OneDrive sign-in has run out. Open a file on the mount, then try again." | The access token rclone keeps had expired; rclone renews it when it next talks to OneDrive. | Open any file on the mount, then try again. |
| "No link was created." | The question was answered with no, or there was neither a terminal nor a graphical session to ask in. | Answer yes, or use `rclonefox --yes share PATH` in scripts. |
| "Could not create a share link: …" / "Could not find it on the service: …" | The service refused, or the stored password could not be read. The text after the colon is the service's message when it sent one, for example link sharing turned off by the administrator, or a OneDrive work account where public links are not permitted. | Check the sharing settings on the service. If the message mentions `openssl`, install it: it is needed to read the stored Nextcloud password. |
| The link is shown but not on the clipboard (the message does not say "copied"). | On Wayland, `wl-copy` and `wl-paste` (the **wl-clipboard** package) are missing, or what they copied could not be read back: a program may set the clipboard there only just after you clicked in one of its own windows, so the rclonefox window cannot do it for a menu entry clicked in the file manager. On X11, the rclonefox window is not running; a command cannot hold the clipboard by itself. | On Wayland, install wl-clipboard (for the Flatpak, on the computer itself). On X11, start rclonefox. Meanwhile, copy the link from the notification or the terminal. |

In Dolphin and GNOME Files the entries are offered only on mounts whose service has them, and only
for one selected item. Thunar offers them everywhere; on another mount they only say so.

## The Nextcloud sign-in window never finishes

**How it works.** rclonefox opens the server's sign-in page in your browser and then asks the
server every two seconds whether you have finished. It waits up to 20 minutes.

| Symptom | Cause | Fix |
|---|---|---|
| No browser page opened. | The desktop could not open the link. | Use "Copy sign-in link" and paste it into a browser. |
| You signed in, but the window keeps waiting. | The last step in the browser is a "Grant access" page. Until it is confirmed the server reports nothing. | Finish that page. If the tab was closed, cancel and start again. |
| "The sign-in was not finished within 20 minutes." | The request expired. | Start again. |
| "The server sent the request on to …, so it was not continued." | The address redirects to another host. rclonefox does not follow such redirects, because it would be sending credentials to a server you did not name. | Enter the address the message names, if that is your server. |
| "The server pointed the sign-in at a different address, so it was not continued." | The server describes itself with another scheme or host name than the one you typed. This is typically a server behind a reverse proxy that is not told its public address. | Use the address the server considers its own, or have the server's administrator correct its configured public address. |
| "… did not answer like a Nextcloud server" | The address is not the base address of a Nextcloud. | Enter only the server address, for example `cloud.example.org` or `cloud.example.org/nextcloud`. |
| "The address must start with https://…" | Plain `http` is refused except for `localhost`. | Use `https`. |
| "Could not reach the server: …" | Network or certificate problem. A few short interruptions while waiting are tolerated; a lasting one ends the sign-in. | Check the connection and the address, then start again. |
| Signed in, but "the mount could not be started". | The account was saved; starting the service failed. | Mount > New mount to try again, and read the log. |

## SFTP: key mismatch

**Symptom.** An SFTP mount that used to work stops connecting, and its log has an error about the
host key (rclone reports a key mismatch or an unknown host key).

**Cause.** SFTP accounts made in the wizard are tied to the server key you accepted: the remote has
`known_hosts_file` set to `~/.ssh/known_hosts` or `~/.config/rclonefox/known_hosts`. rclone then
refuses a server that presents a different key. Either the server's key really changed (it was
reinstalled, or its keys were rotated), or something is answering in its place.

**Fix.** Do not skip the check. First find out from the server's administrator whether the key
changed and what the new fingerprint is.

1. See which file the remote uses: `rclone config show NAME` lists `known_hosts_file`.
2. Fetch the key the server presents now and compare its fingerprint with the one you were given:

   ```
   ssh-keyscan -p 22 files.example.org > /tmp/newkey
   ssh-keygen -lf /tmp/newkey
   ```

3. Only if it matches, replace the old entry in that file:

   ```
   ssh-keygen -R files.example.org -f ~/.config/rclonefox/known_hosts
   cat /tmp/newkey >> ~/.config/rclonefox/known_hosts
   ```

   For a port other than 22, the name in the file is `[files.example.org]:2222`; use that with
   `-R`.
4. Restart the mount.

If the remote uses `~/.ssh/known_hosts`, connecting once with `ssh` and following its instructions
does the same.

If `~/.config/rclonefox/known_hosts` was deleted, the same error appears for every SFTP account
that used it; steps 2 to 4 rebuild it.

In the Flatpak build, rclonefox's own file is
`~/.var/app/io.github.bluefoxconsultant.rclonefox/config/rclonefox/known_hosts`; step 1 shows the
path the remote uses.

## The Flatpak version cannot reach a mount

**Symptom.** In the Flatpak build a mount is listed but stays "Not responding", and the empty
queue page says that the Flatpak version only reaches mounts whose remote control listens in the
rclonefox folder of the runtime directory.

**Cause.** From inside its sandbox the app can open only one folder of the runtime directory:
`$XDG_RUNTIME_DIR/rclonefox/`. Mounts created by current versions put their socket there. Units
from earlier versions, and hand-written ones, often use `$XDG_RUNTIME_DIR/rclone-<name>.sock`
directly, which the sandbox cannot see.

**Fix.** Select the mount, open Mount > Mount options, change the address line to

```
--rc-addr unix://%t/rclonefox/rclone-work.sock
```

and confirm with the restart box ticked. rclonefox adds the `RuntimeDirectory=rclonefox` lines the
unit needs. For units you maintain by hand, see
[Mount units](reference/mount-units.md#moving-an-older-unit-to-the-socket-folder).

Other limits of the Flatpak build (rclone must be installed on the host, no file-manager
integration) are described in [Flatpak](flatpak.md).

## "rclone was not found on this computer"

**Cause.** rclonefox drives the `rclone` program and does not contain it. At start it looks for
`rclone` on the `PATH` (in the Flatpak build: on the host's).

**Fix.** Install rclone 1.68 or newer from your distribution or from rclone.org, then start
rclonefox again. Mounts also need FUSE (`fusermount3`, or the older `fusermount`). See
[Installing](install.md).

## The Problems tab is empty although there were errors

| Cause | Explanation |
|---|---|
| The errors solved themselves. | By default the tab lists only what needs you: conflicts and uploads still waiting to be retried. Tick "Show past errors too". |
| The mount has no systemd unit (an `endpoints` entry without `unit`). | Per-file errors are read from the unit's journal. Without a unit there is nothing to read. |
| rclone logs to a file (`--log-file`) instead of the journal. | Same reason. Remove the flag, or read that file yourself. |
| The errors are older than 48 hours. | Only the last 48 hours are read. |

## A setting changed by hand is ignored or comes back

- Edit `~/.config/rclonefox/config.json` only while rclonefox is not running (Quit in the tray
  menu). A running rclonefox picks up changes to `rules` and `pins` only, and overwrites the other
  keys with its own values the next time Preferences is confirmed.
- A value of the wrong type is replaced by its default when the file is read, and a line naming
  the key is printed. Start `rclonefox` from a terminal to see it.
- A file that is not valid JSON is ignored completely, with a message on the terminal.
- A new language takes effect at the next start.

See [Configuration](reference/configuration.md#how-the-file-is-read-repaired-and-written).

## Where the logs are

**A mount's log** is the journal of its unit. The unit is named `rclone-<name>.service`, with the
remote's name in lower case; Mount > Mount options shows the exact name.

```
# the last hour
journalctl --user -u rclone-work.service --since -1h

# follow it live
journalctl --user -u rclone-work.service -f

# errors only
journalctl --user -u rclone-work.service --since today | grep 'ERROR'

# state of the service and its last lines
systemctl --user status rclone-work.service
```

For more detail, add `-v` (or `--log-level DEBUG`) on a line of its own in Mount > Mount options
and restart the mount. Remove it afterwards; the debug log is large and contains file names.

**rclonefox's own messages** go to its standard output. Start it from a terminal to see them:

```
rclonefox
```

If it is already running, that only raises the window; choose Quit in the tray menu first.

**Inside the app**: the line under the header cards (latest error, with "Details"), the Problems
tab (per-file errors of the last 48 hours), Recently finished (the result of every transfer), and
Cache > Show last check.

When reporting a problem, include the rclonefox version (Help > About, or `rclonefox --version`),
the rclone version (`rclone version`), the desktop, how rclonefox was installed, and the relevant
log lines with private names removed.

## See also

- User guide: [Problems and conflicts](user-guide/problems-and-conflicts.md), [Cache and space](user-guide/cache-and-space.md), [File managers](user-guide/file-managers.md)
- [Mount units](reference/mount-units.md), [rclone remote-control API](reference/rclone-api.md)
- [Security](security.md)
