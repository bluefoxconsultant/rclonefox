# File managers

rclonefox can add a right-click menu, and in two cases status emblems, to your file manager, so
that you can act on files where you see them.

| File manager | Right-click menu | Status emblems | How it is added |
| --- | --- | --- | --- |
| Dolphin (KDE) | Yes, only inside mounts | Yes, live | Two small compiled plugins |
| Thunar (Xfce) | Yes, in every folder | No | Custom actions |
| GNOME Files (Nautilus) | Yes, only inside mounts | Yes, when a folder is loaded | A Python extension |

All three are installed and removed in **Settings > Preferences… > File managers**, with an
**Install** / **Remove** button each, or from a terminal:

    rclonefox integrate dolphin        # or: thunar, nautilus; several names can be given
    rclonefox unintegrate thunar

**Flatpak:** these integrations are not available in the Flatpak build, where the
**File managers** tab is greyed out; they need the native install. See [Flatpak](../flatpak.md).

The menus and emblems get their information from rclonefox. For the queue-related parts to be
current, rclonefox must be running (the tray icon is enough).

## Dolphin

### Installing

Press **Install** next to Dolphin in the preferences. This compiles two small plugins on your
machine, which takes about half a minute, and installs them for your user in
`~/.local/lib/qt6/plugins/kf6/`. When it is done a message shows the last lines of the build.

Requirements: `g++`, and the development files of Qt 6 and KDE Frameworks 6 (KIO). If `g++` is
missing, rclonefox says so; if the build fails, it shows the compiler's last lines.

**The plugins are picked up after the next login.** Plasma only looks in your personal plugin
folder if told to, and the installer adds a small file for that,
`~/.config/plasma-workspace/env/rclonefox.sh`, which is read when the session starts. Log out and
back in, then open Dolphin.

If rclonefox was installed from a distribution package that already contains the plugins, they
are installed system-wide and work at once. The button is then disabled: "Installed with the
rclonefox package: remove the package to remove it."

**Remove** deletes the two plugins and the session file.

### Emblems

Inside a mount, files and folders carry a small emblem:

| Emblem | Meaning |
| --- | --- |
| Blue cloud in a white circle | **Only on the remote.** Nothing of it is in the local cache. Opening it downloads it. |
| Green tick in a white circle | **On this device.** The file is in the local cache (and uploaded). |
| White tick on a solid green circle | **Always kept.** The item is marked "always keep on this device", or is inside a folder that is. |
| White arrows on a blue circle | **Waiting to upload.** The file is in the upload queue. A folder carries it when something inside it, at any depth, is waiting; so does the mount's own folder. |
| None | A folder that has some of its content in the cache and nothing waiting. |

Things to know:

- A kept file that has not been downloaded yet shows the cloud until it is in the cache.
- The emblems update by themselves: when the queue changes, and every 15 seconds for files that
  became cached because you opened them.
- A file being downloaded in part (a video you are skipping through) counts as on this device as
  soon as something of it is cached.
- **When rclonefox is not running**, the queue is not known. The plugin then reads rclone's own
  record of each cached file: a file that is cached and not yet uploaded shows the arrows; folders
  do not.
- The plugin never touches the mount itself. It reads only rclonefox's state file and the local
  cache folder, so a slow or stalled remote cannot freeze Dolphin.

### Right-click menu

Right-click one or more files or folders inside a mount: an **rclonefox** submenu appears. It
shows **only when everything selected is inside a mount** rclonefox knows. Outside your mounts,
Dolphin's menu is unchanged.

The entries are described under [The right-click actions](#the-right-click-actions).

## Thunar

Press **Install** next to Thunar. rclonefox adds its entries to Thunar's *custom actions*, in an
**rclonefox** submenu. Nothing is compiled.

- The actions are written to `~/.config/Thunar/uca.xml`. Your own custom actions are kept. The
  file as it was before is saved once next to it as `uca.xml.before-rclonefox`.
- **Restart Thunar** to see them: `thunar -q`, then open it again.
- Thunar cannot limit custom actions to certain folders, so **the entries show in every folder**.
  Used outside a mount they do nothing except say "That is not inside an rclone mount."
- There are no status emblems in Thunar.
- After an update of rclonefox or a change of its language, rclonefox rewrites the entries when it
  starts, and the status bar says so. Restart Thunar to see them.
- The entries of the storage service (website, internal link, public link, share options) name
  the services they work with and are offered for a single item. On a mount whose service does
  not offer one, it only says so. See [Actions of the storage service](#actions-of-the-storage-service).

**Remove** takes out the rclonefox actions and leaves the others.

## GNOME Files (Nautilus)

Press **Install** next to GNOME Files. rclonefox copies a Python extension to
`~/.local/share/nautilus-python/extensions/` and the emblem pictures to your icon folder.

- The extension needs the **nautilus-python** package (on Arch: `python-nautilus`). Without it
  Nautilus ignores Python extensions; rclonefox tells you when the package seems to be missing.
- **Restart Files** to load it: `nautilus -q`, then open it again.
- After an update of rclonefox, the extension is copied again when rclonefox starts (the status
  bar says so). Restart Files to load the new one.
- The **rclonefox** submenu shows only inside mounts, for the selected items or, with a
  right-click on the empty part of a folder, for that folder.
- The emblems are the same as in Dolphin and follow the same rules, but they are worked out when
  a folder is loaded. **Reload the folder (F5)** to see them change.

**Remove** deletes the extension file.

## The right-click actions

The submenu is the same everywhere. Each action applies to the selected files; **on a folder it
applies to everything inside it**, at any depth. The result is shown as a desktop notification.

| Entry | What it does |
| --- | --- |
| **Refresh folder** | Reads the folder again from the storage service, to show files added, changed or deleted elsewhere (on the website, another computer). A selected file refreshes the folder it is in. Needed on Nextcloud, WebDAV, S3 and SFTP, which do not report their changes. See below. |
| **Always keep on this device** | Marks the items to be downloaded and kept in the local cache. rclonefox downloads them while it is running. See [Always keep on this device](cache-and-space.md#always-keep-on-this-device). |
| **Free up space** | Removes the local cached copies of the items, once the remote confirms it has each file with the same size. Also stops keeping an item that was marked "always keep". |
| **Upload first** | Moves the items' queued files to the front of the upload queue. |
| **Upload last** | Moves them to the back of the queue. |
| **Hold upload** | Holds them: they are not uploaded until released. |
| **Release upload** | Releases held files. |
| **Always upload this first** | Adds a priority rule: this file, or everything in this folder, always uploads first. |
| **Always hold this** | Adds a priority rule: this file, or everything in this folder, is always held. |
| **Forget rule for this** | Removes the rule made for exactly this file or folder. |
| **Open in …**, **Copy internal link**, **Create public link…**, **Share options…** | One item at a time, on mounts whose service offers them. See [Actions of the storage service](#actions-of-the-storage-service). |

Notes:

- **Refresh folder** reads only the folder itself, not the folders inside it: refresh a subfolder
  from inside it. Dolphin shows the new listing at once; in GNOME Files and Thunar, press F5
  afterwards (the notification reminds you). It says what changed, for example "\"Docs\" read
  again from the server. New: 2. Gone: 1.", and says so when a folder was deleted on the server.
  rclonefox also reads folders again by itself while it runs: see
  [Reading folders again from the server](preferences.md#reading-folders-again-from-the-server).
- **Free up space** from a file manager works while the mount runs. Files rclone has open, files
  waiting to upload and files kept on the device (inside a kept folder) are skipped. The
  notification says what was freed and what was kept, for example "Freed 1.2 GiB from 85 files.
  2 files still waiting to upload were kept."
- In Dolphin and GNOME Files, **Upload first**, **Upload last**, **Hold upload** and **Release
  upload** are greyed out when nothing under the selection is waiting to upload (they act only on
  waiting files). They stay available when rclonefox is not running, since the queue is then not
  known, and always in Thunar; there they answer "Nothing there is waiting to upload." or "Nothing
  there is held." when there is nothing to act on. Files that are already uploading cannot be moved.
- The "always" entries create ordinary [priority rules](upload-queue.md#priority-rules), added at
  the top of the list for that mount. You can see and edit them in **Queue > Priority rules…**.
  They apply while rclonefox is running.
- **Always hold this** means the files are not uploaded until you release them by hand. They
  exist only on this computer meanwhile.

In Dolphin and GNOME Files the menu texts follow the language rclonefox is running in.

## Actions of the storage service

When **one** file or folder is selected, the submenu ends with what the storage service behind the
mount offers for it, under the service's name. These entries are not shown for several items at
once, nor on mounts whose service offers nothing more (SFTP, SMB, FTP, plain WebDAV, encrypted
remotes).

| Entry | Nextcloud, ownCloud | Google Drive | OneDrive | Dropbox, Box, pCloud | S3 |
| --- | --- | --- | --- | --- | --- |
| **Open in …** | Yes | Yes | Yes | | |
| **Copy internal link** | Yes | Yes | Yes | | |
| **Create public link…** | Yes | Yes | Yes | Yes | Yes, for 7 days |
| **Share options…** | Yes | | | | |

The service is recognised from the rclone remote: a WebDAV remote of vendor Nextcloud or ownCloud
with the server's files address, or a remote of type `drive`, `onedrive`, `dropbox`, `box`,
`pcloud` or `s3`.

**The item must be on the service.** A file that is still waiting to upload is not there yet;
these entries then say "… does not have this item yet. Wait until it has finished uploading."

### Open in … and Copy internal link

**Open in Nextcloud** (or Google Drive, OneDrive) opens the item's page on the service's website
in your browser. **Copy internal link** puts the address of that page on the clipboard instead,
ready to paste into a message.

An internal link opens **only for people who already have access** to the item: it publishes
nothing, so nothing is asked. It is the same link the service's own "Copy internal link" (or
"Copy link" for people with access) gives:

- Nextcloud: `https://SERVER/index.php/f/NUMBER`, the file's number on the server. It keeps
  working when the file is renamed or moved.
- Google Drive: the file's or folder's page (`drive.google.com/file/d/…` or `…/drive/folders/…`).
- OneDrive: the page Microsoft gives for the item. rclonefox asks Microsoft Graph for it, with
  the sign-in rclone keeps for the account. If that sign-in has run out, rclonefox says so; open
  any file on the mount (rclone then renews it) and try again. OneDrive accounts configured with a
  `tenant_url` are not supported for this yet.

### Create public link…

**Create public link…** makes a link that **anyone** who gets it can open without signing in, and
puts it on the clipboard.

1. Right-click the item inside the mount and choose **rclonefox > Create public link…**.
2. Confirm (see below).
3. A notification shows the link, and it is on the clipboard.

On **Nextcloud**, rclonefox first asks the server whether the item already has a public link. If
it has a view-only link without a password, **that link is reused as it is**: nothing changes on
the server, so nothing is asked, and
the notification reads "Existing public link copied to the clipboard: …". A new link is
read-only and has no password; **Share options…** changes that. Links with edit rights, file drop
or a password, made in **Share options…**, are not handed out by this entry: it makes a view-only
link next to them.

Your server's administrator may require more of public links, and rclonefox reads those rules
from the server before asking:

- **A password is required**: the menu entry cannot make a link without one, so it says "This
  Nextcloud server requires a password on public links. Use Share options… to create one."
  In **Share options…**, **Protect with a password** is then ticked and cannot be unticked.
- **Links expire**: the question says after how many days, the notification gives the date, and
  in **Share options…** the date is set from the start; when it is a maximum, no later date can
  be chosen.

On the **other services** the link is made by rclone. Making it publishes the item, so rclonefox
asks every time; if the item already has a public link, the service usually gives that one back.

- Google Drive: anyone with the link can view.
- OneDrive: by default an anonymous view link. rclone makes it as the account's rclone settings
  say: with `link_scope = organization` only people of your organization can open it, with
  `link_type = edit` they can also change the item, and with `link_password` it asks for that
  password; the question says so in each case. For a single file, rclone turns the link into a
  direct download address. Some work accounts do not allow public links; the message then says so.
- Dropbox, Box, pCloud: the service's shared link.
- S3: a signed address that **stops working after 7 days**, the longest S3 allows. It cannot be
  removed earlier, except by changing the storage's access keys.

The question names what it will publish:

> Make "Report.pdf" public?
>
> Anyone who gets the link will be able to open this file without signing in. The link has no
> password and does not expire. You can remove it later in Nextcloud.

(On a server where links expire, the third sentence reads "The link has no password and stops
working after 7 days.", with the server's number of days.)

For a folder the text says "this folder and everything in it". Press **Create public link** to go
on, or **Cancel**. After **Cancel**: "No link was created."

To remove a link made on Google Drive, OneDrive, Dropbox, Box or pCloud, use the service's own
sharing settings on its website (**Open in …** takes you there for the first two).

### Share options… (Nextcloud)

**Share options…** opens a window that lists every share of the item made by your account, and
changes them on the server at once:

| Column | Shows |
| --- | --- |
| **Shared with** | "Public link", a person's name, or "Group: …" |
| **Rights** | **View only**, **Can edit**, or for a folder link **File drop (upload only)** |
| **Password** | Whether a public link asks for a password |
| **Expires** | The date the share stops working, or "Never" |

The buttons:

- **New public link…**: choose the rights, optionally a password and an expiry date, then
  **Create link**. The new link is put on the clipboard.
- **Share with someone…**: type part of a name, user name or group (at least two letters), pick
  it in the list, then choose the rights and an optional expiry date. The person sees the item in
  their own Nextcloud, under "Shared with you".
- **Change…** (or double-click): rights, password and expiry date of the selected share. For a
  link that has a password, leave the field empty to keep it, or untick **Protect with a password**
  to remove it.
- **Copy link**: the selected public link, to the clipboard.
- **Remove**: stops the selected share after a confirmation. Whoever used it loses access.

The server's own rules apply. A required password or expiry date on links is shown in the window
before you choose (see above). Anything else the server does not allow, such as sharing with
groups, is refused when you confirm, and its message is shown.

### Things to know

- On Wayland the link is put on the clipboard by `wl-copy` (the wl-clipboard package); on X11, by
  the running rclonefox. When that cannot be done, the link is still created and shown in the
  notification, but not copied, and the notification does not say "copied" (the
  **Share options…** window copies it itself while it is open).
- The `openssl` program must be installed for Nextcloud: rclonefox uses it to read the account's
  stored password without exposing it on a command line.
- In Thunar, which cannot tell one folder from another, the four entries are always offered:
  **Open on the website (Nextcloud, Google Drive, OneDrive)**, **Copy internal link (…)**,
  **Create public link…** and **Share options… (Nextcloud)**. On a mount whose service does not
  offer one, it only says so.

## The same actions from the command line

Every menu entry runs the `rclonefox` command, which you can also use in a terminal or a script.
Paths are files or folders inside a mount.

| Command | Same as |
| --- | --- |
| `rclonefox keep PATH...` | Always keep on this device |
| `rclonefox free PATH...` | Free up space |
| `rclonefox first PATH...` | Upload first |
| `rclonefox back PATH...` | Upload last |
| `rclonefox hold PATH...` | Hold upload |
| `rclonefox release PATH...` | Release upload |
| `rclonefox always-first PATH...` | Always upload this first |
| `rclonefox always-hold PATH...` | Always hold this |
| `rclonefox forget PATH...` | Forget rule for this |
| `rclonefox share PATH` | Create public link… |

Options:

| Option | Effect |
| --- | --- |
| `--quiet` | No desktop notification; the result is only printed. |
| `--yes` | With `share`: do not ask before creating a public link. |
| `--tray` | With no action: start the window hidden in the tray. |

Examples:

    rclonefox first ~/rclone_mounts/Work/Projects/offer.pdf
    rclonefox hold ~/rclone_mounts/Work/Videos
    rclonefox --quiet keep ~/rclone_mounts/Work/Handbook
    rclonefox --yes share ~/rclone_mounts/Work/Public/price-list.pdf

Details:

- The result is printed and, unless `--quiet` is given, also sent as a notification (this needs
  `notify-send`).
- The command exits with 0 on success and 1 when nothing could be done (the path is not inside a
  mount, the queue could not be changed, a link was not created).
- In a terminal, `share` asks its question there (`[y/N]`); started from a file manager, it asks
  in a small window.
- The queue actions talk to the mount directly and work without the rclonefox window. `keep` and
  the "always" rules are written to the settings file; the running rclonefox picks them up at
  once, and otherwise at its next start.
- `rclonefox --help` lists everything. The command-line help is in English.
- `rclonefox --version` prints the version, for example `rclonefox 0.7.0`.
- `free` from the command line or a file manager never asks about cached copies the storage no
  longer lists: they are kept. The question is only asked by **Cache > Free up local space…** in
  the window.

The full description is in [Command line](../reference/command-line.md).
