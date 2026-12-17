# Security

This page describes what rclonefox trusts, where secrets are kept and how they move, and which
risks remain. It is written for users who want to judge the app and for people reviewing the code.

## Summary

- rclonefox runs as you and protects against **other users of the machine** and against **remote
  servers that misbehave**. It does not protect against other programs running under your own
  account: they can already read your files and your rclone configuration.
- It talks to rclone over unix sockets in a folder only you can enter. rclone's remote control is
  used without a password, so where that socket lives is the whole access control.
- Passwords never appear on a command line. They go to rclone through its remote control, through
  standard input or through the environment of a single process.
- rclone stores passwords *obscured*, not encrypted. Anyone who can read rclone's configuration
  file (usually `~/.config/rclone/rclone.conf`; `rclone config file` prints the path) can recover
  them. rclonefox does not change that.
- The Flatpak build runs its commands on the host. Its sandbox is not a security boundary.

## Trust boundaries

### Same user only

Everything rclonefox creates is private to the user:

| Item | Protection |
|---|---|
| Settings, history, state files | Folders 0700, files 0600, written to a private temporary file and renamed into place. See [Files](reference/files.md). |
| Mount units | 0600. |
| Mount points | Created 0700; the default flag `--umask 077` makes the files in the mount owner-only. |
| Remote-control sockets | In `$XDG_RUNTIME_DIR/rclonefox/`, which systemd creates with mode 0700. |
| Instance socket | In the runtime folder (itself 0700), accepting the owner only. If the runtime folder is missing, not owned by you or open to others, a private folder under `~/.cache/rclonefox/` is used instead. |

There is no separation between rclonefox and other programs you run. A program running as you can
call the mounts' remote control, read the state files and send text to the instance socket (which
can raise the window or set the clipboard, nothing else).

### Remote control: socket or TCP port

rclone's remote control can read and change the rclone configuration, list and copy files, and
change the mount's behaviour. The units rclonefox writes start it with `--rc-no-auth`, that is,
without a password.

| Where rc listens | Who can call it |
|---|---|
| A socket file in `$XDG_RUNTIME_DIR/rclonefox/` (what rclonefox sets up) | Programs running as you. |
| A TCP port, for example `--rc-addr 127.0.0.1:5572` | Every program and every user on the machine, including sandboxed apps that have network access. With `--rc-no-auth` they can read your storage credentials. |

rclonefox can monitor a mount on a TCP port (a hand-written unit or an `endpoints` entry), but it
trusts such a mount less, because it cannot know that the program answering on the port is the
mount:

- A new account's password is never sent to a TCP address. It is sent to a mount that listens on
  a socket, or to a short-lived `rclone rcd` that rclonefox starts on a socket in a private
  temporary folder.
- Free up local space deletes files in the cache folders the mount reports. From a TCP endpoint,
  reported folders are accepted only if they lie inside rclone's own cache folder
  (`~/.cache/rclone`).
- Answers from any mount are checked for shape before use, and anything that does not look like
  rclone's answer is treated as "not responding".

rclonefox treats every `unix://` address as the mount itself and does not check where the socket
file is. If you add your own socket under `endpoints`, keep it in a folder only you can write to.

If a unit uses `--rc-user` and `--rc-pass`, rclonefox reads them from the unit and sends HTTP
basic authentication. Those values are then on rclone's command line, which other users can see;
a socket is the better choice.

Calls to the remote control never go through a proxy, whatever the proxy settings of the session.

### Remote servers

Text that comes from outside (file names, folder names, server error messages, the remote's
answers) is treated as data: see [Displaying names safely](#displaying-names-safely). Addresses
are checked before a password is sent to them: see the sections on Nextcloud, SFTP and plain-text
protocols below.

## Secrets

### Where they are stored

| Secret | Stored in | Form |
|---|---|---|
| Account passwords (Nextcloud app password, WebDAV, SFTP, SMB, FTP) | rclone's configuration file (`rclone.conf`), by rclone | Obscured: reversible by anyone who can read the file. It keeps a password from being read over your shoulder, not more. |
| Access keys (S3 secret key, Backblaze application key) | `rclone.conf`, by rclone | As they are. |
| OAuth tokens (OneDrive, Google Drive, Dropbox, pCloud, Box) | `rclone.conf`, by rclone | As they are. |
| Remote-control credentials of an `endpoints` entry | `~/.config/rclonefox/config.json` (0600) | As they are. |

rclonefox keeps no password store of its own. It runs rclone without a terminal, so rclone cannot
ask for the password of an encrypted configuration file; with such a file, listing the remotes
fails at once instead of waiting for input.

### How they travel

| Step | Channel |
|---|---|
| Nextcloud sign-in | The app password arrives from the server over HTTPS and is held in memory only. |
| Saving an account (Nextcloud or the wizard) | Sent as JSON to rclone's `config/create` over a unix socket, with the instruction to obscure passwords. Never to a TCP address. |
| Testing an account before saving | The settings are given to one `rclone lsd` process in its environment, with the password already obscured. No configuration file is touched (`RCLONE_CONFIG` points at `/dev/null`). A process's environment is readable only by its owner. |
| Obscuring a password | `rclone obscure -`, password on standard input. |
| Browser sign-in for OneDrive, Google Drive and the like | Done entirely by rclone (`rclone config create NAME TYPE`). rclonefox only starts it. rclone prints the saved settings, token included, when it ends; rclonefox never shows lines of the form `key = value` from that output. |
| Creating a public link | The stored password is read from `rclone config dump` through a pipe, decoded in memory, and sent to the Nextcloud server as HTTP basic authentication. Decoding uses `openssl` with the obscured text on standard input; `rclone reveal` is avoided because it takes the text as an argument. |

No secret is passed as a command-line argument, because the arguments of running programs are
visible to every user of the machine.

In the Flatpak build, commands run on the host through `flatpak-spawn --host`. Environment
variables for such a command are not passed with `--env=`, which would put them on a command line.
They are written to the command's standard input and exported by a small shell wrapper before the
command starts.

The Nextcloud app password is never logged or displayed.

## Nextcloud sign-in

Mount > Add Nextcloud account uses Nextcloud's Login Flow v2. You sign in on the server's own page
in your browser, so rclonefox never sees your account password, and two-factor or single sign-on
work as usual. The server then issues an app password for this device, which you can revoke in
Nextcloud under Settings > Security. The device shows up there as `rclonefox (<host name>)`.

Checks made on the way:

| Rule | Detail |
|---|---|
| HTTPS | The address must be `https://`. Plain `http://` is accepted only for `localhost`, `127.0.0.1` and `::1`. An address typed without a scheme gets `https://`. |
| Same-host redirects | A redirect is followed only to the same host on the same scheme and port, or from `http` to `https` on the same host. Any other redirect stops the sign-in with a message naming the target, because the request would otherwise carry credentials to another server. |
| Same-host flow addresses | The sign-in page and the polling address the server returns must have the same scheme and host as the address you typed. Otherwise the sign-in stops. |
| Final server address | If the server names a different host in its final answer, the address you typed is kept. |
| Time limit | The flow ends after 20 minutes. Up to five consecutive network failures while waiting are tolerated. |

The account is saved as a WebDAV remote (vendor `nextcloud`) pointing at
`<server>/remote.php/dav/files/<user id>`.

## Other protocols in the wizard

| Service | Rule |
|---|---|
| WebDAV | The address must start with `https://`. `http://` is accepted only for private, loopback and link-local IP addresses, `localhost`, host names without a dot, and names ending in `.local`, `.lan`, `.home`, `.home.arpa` or `.internal`. |
| S3-compatible endpoint | The same rule when a scheme is given. An endpoint without a scheme is used over HTTPS by rclone. |
| FTP | "Encrypt the connection (FTP over TLS)" is ticked by default. The wizard states that without it the password and the files travel in the clear. |
| Account names | Letters, digits and `. _ - + @` only, so that a name cannot carry characters with a meaning for the shell, systemd or rclone. |

## SFTP host keys

By itself, rclone's SFTP backend accepts whatever server answers unless it is given a known-hosts
file. The wizard does not send a password before the server is identified:

1. The host name is checked against a strict pattern (it cannot start with a dash), the port must
   be a number.
2. `ssh-keygen -F` looks for the server in `~/.ssh/known_hosts`, then in rclonefox's own
   `known_hosts` (`~/.config/rclonefox/known_hosts` in a native install). If it is known, that
   file is used. rclonefox does not open or test either file itself; it only reads
   `ssh-keygen`'s exit status. In the Flatpak build `ssh-keygen` runs on the host, where your
   `~/.ssh` is visible to it although the sandbox cannot see it.
3. Otherwise `ssh-keyscan` fetches the server's keys and their fingerprints are shown. No user
   name or password has been sent to the server at this point. The default button is Cancel.
4. If you choose "Trust this server", the keys are appended to rclonefox's own `known_hosts`
   (0600). Your own `~/.ssh/known_hosts` is never written.
5. The remote is saved with `known_hosts_file` set, so from then on rclone refuses any server that
   presents a different key under that name.

This is trust on first use: the fingerprint shown is only as good as your comparison with one
obtained from the server's administrator. It applies to SFTP accounts created in the wizard;
remotes created with `rclone config` keep whatever host-key setting they have.

The OpenSSH tools (`ssh-keygen`, `ssh-keyscan`) must be installed for SFTP accounts.

## Public links

`rclonefox share` and "Create public link…" in the file managers publish a file or folder to
anyone who has the link. Therefore:

- An existing public link is reused without a question; nothing changes on the server.
- Before a new link is created, rclonefox asks, naming the item and saying that a folder is
  published with everything in it, that the link has no password and does not expire. The default
  answer is no.
- Without a terminal and without a graphical session, no link is created.
- `--yes` skips the question; it is meant for scripts.
- New links are read-only.

The menu entry is offered only for mounts that are Nextcloud accounts.

## Displaying names safely

File names, mount names and error messages can contain anything, including text that looks like
markup or like an option.

| Place | Measure |
|---|---|
| Desktop notifications, rich-text labels in the window | Outside text is HTML-escaped before it is shown. |
| Tooltips | Escaped and wrapped so that the text shows literally, whatever it contains. |
| Message boxes with errors or file names, the detail pane of the Problems tab, the compact panel | Forced to plain text. |
| Tray menu of recent uploads | `&` is doubled so that a file name cannot define a keyboard shortcut. |
| `notify-send`, and the commands run by the Thunar and Nautilus entries | `--` is placed before the text or paths, so a name starting with `-` is not read as an option. Dolphin passes absolute paths. |
| systemd units | `%` and `$` in remote names and folders are doubled, words with spaces or quotes are quoted, and a backslash in the remote folder is refused. |
| Desktop entries | The launcher path is quoted as the desktop-entry format requires. |
| Thunar custom actions | The launcher path is single-quoted for the shell. |
| Priority rules made from a file name | `*`, `?` and `[` in the name are made literal. |
| Cache paths and queue items from rclone | Used only after checking their type; a damaged history or state file is repaired or ignored entry by entry. |

## The `python3 -P` launcher

The `rclonefox` command is a small shell script that runs

```
python3 -P -m rclonefox
```

Without `-P`, Python puts the current folder at the front of its module search path when started
with `-m`. The file-manager menus start `rclonefox` from whatever folder you are browsing, which
can be a shared or downloaded folder. A file named like a standard module (`json.py`, for example)
in that folder would then be imported and run. `-P` turns that behaviour off.

## Flatpak

The Flatpak build exists for convenience of installation. It is **not** a confinement of
rclonefox:

- The mounts are services of your session outside the sandbox. To manage them, rclonefox runs
  programs on the host through `flatpak-spawn --host`: `rclone`, `systemctl`, `journalctl`,
  `ssh-keygen` and `ssh-keyscan`, `openssl`, `fusermount3` or `fusermount`, and `sh` and `find`
  as helpers. An app that may do that can run any command as you.
- rclone itself is the host's rclone, with the host's configuration and cache.

What the sandbox does change:

- Direct file access is limited to four places: `~/.config/systemd` (the mount units),
  `~/.cache/rclone` (rclone's cache), `~/rclone_mounts` (the mount points) and
  `$XDG_RUNTIME_DIR/rclonefox` (the remote-control sockets). That last one is why the Flatpak
  build can only reach mounts whose socket is in that folder.
- The app's own settings and state live in its per-app folders under
  `~/.var/app/io.github.bluefoxconsultant.rclonefox/` rather than in your `~/.config`,
  `~/.local/share` and `~/.cache`.
- Your `~/.ssh` is not visible to the app. Looking a server up in `~/.ssh/known_hosts` is done by
  `ssh-keygen` on the host.
- File managers cannot load plugins from a sandbox, so there is no file-manager integration, and
  the File managers tab of Preferences is disabled.
- The app cannot write an autostart file. Start at login is requested from the desktop through
  the Background portal.

Treat the Flatpak build as having the same access as the native install. Details and the exact
permissions are in [Flatpak](flatpak.md).

## Residual risks

Things the design does not solve and that are worth knowing:

- **Obscured is not encrypted.** Protecting `rclone.conf` is protecting your accounts. Full-disk
  or home-folder encryption is the effective measure.
- **Other programs under your account** can use the remote-control sockets, and through them read
  the rclone configuration.
- **TCP remote control with `--rc-no-auth`** is open to the whole machine. rclonefox warns about
  nothing here; it is your unit. Prefer the socket.
- **Trust on first use** for SFTP host keys, as described above.
- **Public links** have no password and no expiry date. Options for those are not offered.
- **Free up local space while the mount runs** (the file-manager action, or the window with the
  stop option unticked) removes cache files under a running rclone. Files rclone has open or
  queued are skipped, but rclone documents only the stopped-mount way as safe.
- **Free up local space can remove a last copy if you tell it to.** Files are confirmed on the
  remote first (always from the file managers and the command line; in the window unless you
  untick that option). When the remote no longer lists a file, the window asks before removing
  its cached copy, giving the size and the list of such files; the default answer is "Keep them".
  "Remove them too" deletes copies that may be the only ones left. The file managers and the
  command line never remove such a copy. With the confirmation unticked nothing is asked and
  every copy that rclone's record marks as uploaded is removed.
- **Conflict detection can lose the race.** A file is compared with the remote when it enters the
  queue; with a short write-back delay rclone may upload before the comparison finishes.
- **"Always keep on this device" is best effort.** rclone can still evict a kept file when the
  cache is over its limit; rclonefox downloads it again later.
- **File names leave traces**: in rclonefox's history and state files (0600), in the journal of
  the mount units, and in desktop notifications, which the desktop may keep in its own history.
- **Your host name is disclosed** to the Nextcloud server (as the device name) and is put into the
  names of "Keep both" conflict copies, which are uploaded.
- **Building the Dolphin plugins** compiles C++ sources from the install folder on your machine
  and loads the result into the file manager's process. Install from a source you trust.

## Reporting a vulnerability

Please report security problems privately, not in a public issue. Use the repository's private
security advisories:

<https://github.com/bluefoxconsultant/rclonefox/security/advisories/new>

Include the rclonefox version (Help > About), how it was installed (package, `install.sh` or
Flatpak), your rclone version, and the steps that show the problem. Please leave out real
passwords, tokens and server names.
