# Command line

The `rclonefox` command opens the window, or applies one action to files and folders inside a
mount. The file-manager menus (Dolphin, Nautilus, Thunar) work by running this same command.

```
rclonefox [--tray] [--quiet] [--yes] [ACTION [PATH...]]
rclonefox --version
rclonefox --help
```

The application ID `io.github.bluefoxconsultant.rclonefox` is used for the desktop entry and the
icon. In a native install the command is always `rclonefox`. With the Flatpak build, write
`flatpak run io.github.bluefoxconsultant.rclonefox` in its place, followed by the same options
and actions.

The help text (`rclonefox --help`) is in English. The one-line results of actions are in the
interface language.

## Options

| Option | Meaning |
|---|---|
| `--tray` | Start hidden in the system tray instead of showing the window. Used by the "start at login" entry. Ignored when an action is given. |
| `--quiet` | Do not send a desktop notification for the action. The result is still printed on standard output. |
| `--yes` | Do not ask before creating a new public link (`share`). Has no effect on other actions. |
| `--version` | Print the program name and version, for example `rclonefox 0.7.0`, and exit. |
| `-h`, `--help` | Show the help and exit. |

Options may be placed before or after the action. `--` ends the options; use it when a path could
start with a dash:

```
rclonefox first -- "/home/alex/rclone_mounts/Work/-draft.odt"
```

## Without an action: the window

`rclonefox` starts the tray app and shows the main window. `rclonefox --tray` starts it without
showing the window.

Only one instance runs per user. A second `rclonefox` connects to the running one, which shows and
raises its window, and then the second process exits with status 0. See
[How a second launch talks to the running instance](#how-a-second-launch-talks-to-the-running-instance).

Closing the window hides it to the tray; the app keeps running until you choose Quit. On a
desktop without a system tray, closing the window quits the app.

If rclone is not found when the app starts, a warning box says so; the app still starts.

## Actions on files and folders

Every action below needs at least one path. Without one, the command prints a usage error and
exits with status 2.

How paths are resolved:

- A path is matched against the mount points of the mounts rclonefox knows (see
  [Mount units](mount-units.md) for how they are found). It is tried as given, made absolute, and
  again with symbolic links resolved.
- When mounts are nested, the one with the longest mount point wins.
- A folder stands for everything below it. A mount's root folder stands for the whole mount.
- Paths that are not inside any mount are ignored as long as at least one path is. If none is, the
  command prints "That is not inside an rclone mount." and exits with status 1.

Every action prints one line with its result and, unless `--quiet` is given, also shows it as a
desktop notification (through `notify-send`, when that program is installed).

### Queue actions

These talk directly to the mount's remote control, so they work whether or not the rclonefox
window is running.

| Action | Effect |
|---|---|
| `first PATH...` | Move the matching queued files to the front of the upload queue. |
| `back PATH...` | Move them to the back of the queue. |
| `hold PATH...` | Hold them: they stay in the queue but do not upload until released. |
| `release PATH...` | Release held files so that they upload again. |

A file that is already uploading cannot be moved and is left alone. How these map to rclone is
described in [rclone remote-control API](rclone-api.md#reordering-the-queue).

Exit status: 0 when the request went through, also when nothing under the paths was waiting
("Nothing there is waiting to upload." or "Nothing there is held."); 1 when a mount's remote
control could not be reached or refused.

Queue changes made from the command line are applied to the running mount only. Unlike changes
made in the window, they are not written to the list of remembered settings, so they are not put
back after the mount restarts.

### Priority rules

These edit the `rules` list in the [settings file](configuration.md#rules). The running window
notices the change and applies the rules. Rules have an effect only while the window is running.

| Action | Effect |
|---|---|
| `always-first PATH...` | Add a rule: this file, or everything in this folder, always uploads first. |
| `always-hold PATH...` | Add a rule: this file, or everything in this folder, is always held. |
| `forget PATH...` | Remove the rule that was made for exactly this file or folder. |

For a file the rule's pattern is the file's path inside the mount, with `*`, `?` and `[` taken
literally. For a folder it is that path followed by `/*`, and for the mount's root it is `*`. A new
rule is placed at the top of the list and replaces an existing rule with the same mount and
pattern. `forget` only removes rules whose pattern is exactly the one these actions would create;
rules written by hand with wildcards are edited in Queue > Priority rules.

Exit status: 0.

### Local cache

| Action | Effect |
|---|---|
| `keep PATH...` | Mark the files or folders as "always keep on this device". The entry is added to the `pins` list in the settings file; the running window downloads the files and keeps them in the cache. |
| `free PATH...` | Remove the local cached copies under the paths and stop keeping them. |

`free` works as follows, per mount:

1. Pins whose path is exactly one of the given paths are removed.
2. The cache records under the paths are read. Files still waiting to upload are skipped, and so
   are files still covered by another pin.
3. For the rest, the remote is asked to list each folder. Only files the remote lists with the
   same size are removed. Files the remote does not list are kept, and no question is asked; the
   question about such copies exists only in the window (Cache > Free up local space).
4. The cached copies are deleted while the mount keeps running. Files the rclone process has open,
   and files in the upload queue, are skipped.

The result line says how much was freed and how many files were kept back and why. Exit status: 0,
or 1 when a mount's cache folder was not found or a step failed for a mount.

`keep` exits with status 0.

### Public link

```
rclonefox share PATH
rclonefox --yes share PATH
```

Creates a read-only public link for one file or folder in a Nextcloud mount and hands it to the
running rclonefox window, which puts it on the clipboard. If the window is not running, the link
is only printed (and shown in the notification).

- Exactly one path must be given.
- The mount's remote must be a WebDAV remote of vendor `nextcloud` or `owncloud` whose address
  contains `/remote.php/dav/files/`. Otherwise the command reports that the mount cannot make
  share links.
- If the file or folder already has a public link, that link is reused and nothing is asked.
- Creating a new link publishes the file, or the folder with everything in it, so rclonefox asks
  first: in the terminal when standard input is one (answer `y` or `yes`), otherwise in a small
  window. With neither a terminal nor a graphical session, no link is created. `--yes` skips the
  question.

The link has no password and no expiry date. It can be removed in Nextcloud.

Exit status: 0 when a link was found or created; 1 otherwise (several paths, not a Nextcloud
mount, the question was declined, or the server refused).

## File-manager integration

```
rclonefox integrate MANAGER...
rclonefox unintegrate MANAGER...
```

`MANAGER` is one or more of `dolphin`, `thunar`, `nautilus`.

| Manager | `integrate` | `unintegrate` |
|---|---|---|
| `dolphin` | Builds the two Dolphin plugins with `g++` and installs them for the current user (status emblems and the right-click submenu). Takes about half a minute. | Removes the per-user plugin files. Plugins installed system-wide by a distribution package are not touched. |
| `thunar` | Adds the rclonefox entries to Thunar's custom actions, keeping your own actions. | Removes the rclonefox entries, keeping your own actions. |
| `nautilus` | Installs the Python extension and the emblem icons for the current user. Needs the nautilus-python package to be loaded by Nautilus. | Removes the extension file. |

One line is printed per manager. Exit status: 0 on success; 1 as soon as one manager fails (the
remaining ones are not attempted); 2 when no manager, or an unknown one, is named.

Restart the file manager afterwards. For Dolphin plugins installed per user, log out and in again.
The files each integration writes are listed in [Files](files.md#file-manager-integrations).

The Flatpak build has no file-manager integration: there, both commands print an explanation and
exit with status 1. See [Flatpak](../flatpak.md).

## Exit status summary

| Status | Meaning |
|---|---|
| 0 | The action was carried out, or (without an action) the window was closed normally or a running instance was raised. |
| 1 | The action could not be carried out; the printed line says why. |
| 2 | Wrong usage: unknown action or option, an action without a path, `integrate` without a valid manager. |

## How a second launch talks to the running instance

The running window listens on a unix socket named `rclonefox.sock` in the user's runtime folder
(`$XDG_RUNTIME_DIR`, normally `/run/user/<uid>`). If that folder is missing or is not private to
the user, `~/.cache/rclonefox/run/` is used instead. The socket accepts connections from the same
user only. The Flatpak build's socket is in its own part of the runtime folder,
`$XDG_RUNTIME_DIR/app/io.github.bluefoxconsultant.rclonefox/`.

The protocol is one message per connection:

| What the client sends | What the window does |
|---|---|
| Nothing; it connects and disconnects | Shows and raises the main window. |
| `copy:<text>` followed by a newline | Puts `<text>` on the clipboard. Used by `share`, because a short-lived command cannot keep a clipboard. |

When `rclonefox` is started without an action it first tries to connect to this socket (waiting up
to 0.3 s). If something answers, it disconnects and exits. If nothing answers, a stale socket file
is removed and the new process becomes the instance. The window stops listening as soon as it
begins to quit, so a launch made at that moment starts a fresh instance.

## Examples

```
# open the window, or raise it if it is already running
rclonefox

# upload one folder before everything else
rclonefox first ~/rclone_mounts/Work/Reports

# hold large files for now, release them later
rclonefox hold ~/rclone_mounts/Work/Videos
rclonefox release ~/rclone_mounts/Work/Videos

# always upload PDF invoices in this folder first
rclonefox always-first ~/rclone_mounts/Work/Invoices

# keep a folder on this device, then let it go again
rclonefox keep ~/rclone_mounts/Work/Handbook
rclonefox free ~/rclone_mounts/Work/Handbook

# public link from a script, without a question or a notification
rclonefox --yes --quiet share ~/rclone_mounts/Work/Reports/summary.pdf

# right-click menu and emblems in GNOME Files
rclonefox integrate nautilus
```

## Environment

| Variable | Use |
|---|---|
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME` | Where settings, history and state files live. See [Files](files.md). |
| `XDG_RUNTIME_DIR` | Where the instance socket and the mounts' remote-control sockets live. |
| `LANGUAGE`, `LC_ALL`, `LC_MESSAGES`, `LANG` | Interface language, when `language` in the settings file is `auto`. The first of them that is set decides; a language rclonefox does not have gives English. See [Configuration](configuration.md#language). |
| `WAYLAND_DISPLAY`, `DISPLAY` | Decide whether `share` can ask its question in a window. |

## See also

- User guide: [File managers](../user-guide/file-managers.md), [The upload queue](../user-guide/upload-queue.md)
- [Configuration](configuration.md), [Files](files.md)
