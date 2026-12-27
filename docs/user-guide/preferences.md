# Preferences

Open the preferences with **Settings > Preferences…** (Ctrl+,) or **Preferences…** in the tray
menu. There are three tabs: **General**, **Tray icon** and **File managers**.

Changes apply when you press **OK**, except the language, which changes the next time rclonefox
starts. The buttons on the **File managers** tab act at once.

The settings are stored in `~/.config/rclonefox/config.json`. The Flatpak build keeps its own
copy in `~/.var/app/io.github.bluefoxconsultant.rclonefox/config/rclonefox/config.json`.
**Help > About rclonefox** shows the path in use.

## General

![General preferences](../screenshots/preferences-general.png)

| Setting | Default | What it does |
| --- | --- | --- |
| **Start rclonefox in the tray when I log in** | Off | Starts rclonefox hidden in the tray with your session. A native install writes the autostart entry `~/.config/autostart/rclonefox.desktop` and removes it when you untick the box. The Flatpak build asks the desktop instead; see below. This is about rclonefox itself; each mount has its own "start at login" setting (see [Accounts and mounts](accounts.md#mount-options)). |
| **Language:** | **Same as the system** | The language of the interface. See [Languages](#languages). |
| **Warn when uploads stall for:** | 5 min | How long files may wait with nothing moving before a mount is shown as Stalled and you are notified. From 1 to 240 minutes. See [Stalled](problems-and-conflicts.md#stalled). |
| **Check each cache for files not uploaded when rclonefox starts** | On | Runs the [cache check](cache-and-space.md#check-for-files-not-uploaded) once for each mount when rclonefox starts. |
| **Repeat the cache check every:** | 30 min | Runs the cache check on all mounts at this interval. From 1 to 1,440 minutes; set it to 0 for **Never**. |
| **Read the folders in use again every:** | 5 min | Reads the [folders in use](#reading-folders-again-from-the-server) again from the server at this interval. From 1 to 1,440 minutes; 0 is **Never**. |
| **Read each whole mount again, when it is idle, every:** | 6 h | Goes through [every folder of each mount](#reading-folders-again-from-the-server), only while the mount is idle. From 1 to 168 hours; 0 is **Never**. |
| **Hold a file when the copy on the remote changed while it waited to upload** | On | [Conflict detection](problems-and-conflicts.md#upload-conflicts). Off: files are uploaded without comparing them with the remote first. |
| **Pause uploads on a metered network connection** | Off | [Automatic pause](problems-and-conflicts.md#automatic-pause) while NetworkManager reports the connection as metered. |
| **Pause uploads while on battery** | Off | Automatic pause while the computer runs on battery. |
| **Limit uploads during set hours** | Off | A speed limit [during set hours](upload-queue.md#slower-during-set-hours): from, to, the limit for each mount, and **Monday to Friday only**. |

Why keep rclonefox running: priority rules, conflict detection, the automatic pause, the limit
during set hours, the end of a pause for a while, keeping files
on the device, reading folders again from the server and the restoring of queue settings after a
mount restart only work while it runs.
Turning on **Start rclonefox in the tray when I log in** takes care of that.

### Reading folders again from the server

A mount keeps the list of what a folder holds for a while (its `--dir-cache-time`) and reads it
again only when something opens the folder after that. Nextcloud and other WebDAV servers, S3,
SFTP and most other services do not tell rclone what changed on them, so a file added on the
website or on another computer may not show, and a file manager already showing the folder is
never told. **Refresh folder** in the file-manager menu does it by hand; rclonefox also does it by
itself, in two ways:

- **A folder you open in Dolphin**, at once: Dolphin announces each folder it opens, and rclonefox
  reads it again from the server right away (not again within 20 seconds). This follows the first
  interval: set to **Never**, it is off too.
- **The folders in use**, at the first interval: the top of each mount, the folders [kept on this
  device](cache-and-space.md#always-keep-on-this-device), and the folders of the files opened or
  transferred in the last 24 hours (at most 30). Few folders, read often.
- **The whole mount**, at the second interval: every folder, one after the other at a gentle pace
  (a few a second), and only while the mount is idle: nothing has been due to upload or moved for
  three minutes (held files, and files waiting to try again later, do not count). It stops as soon
  as uploads start and goes on later from where it was. One pass reads at most 20,000 folders,
  nearest the top first; on a bigger mount the next pass goes on from where this one had no more
  room, and once all is read the following one starts again at the top. The time of the last pass is kept, so restarting rclonefox does not bring
  the next one sooner. The status bar says when it is done, for example "Work: whole mount read
  again from the server, 1,250 folders. Changed: 3.".

A folder whose content changed since it was last read is announced to the file managers: Dolphin
shows the new listing at once. For a folder opened in Dolphin and the folders in use, a change is
an item added, deleted or renamed, or a file changed in place (its size or modification time). The
whole-mount pass compares the names only, which spares a lookup for each file (except in the
folders last read as folders in use, which it compares in full too): a file changed in place
elsewhere shows once its folder is in use, or with Refresh folder. The header of a mount says
when its folders were last read, for example "Read again from the server: folders in use 3 min
ago, whole mount 2 h 05 min ago". None of this runs while uploads are [paused automatically](problems-and-conflicts.md#automatic-pause)
on a metered connection or on battery. Google Drive, OneDrive and Dropbox tell rclone what changed
on them: their folders in use are only compared, without asking the server, and they get no
whole-mount pass. On storage billed for each listing (Amazon S3 and other S3-compatible storage,
Backblaze B2, Google Cloud Storage, Azure Blob, Swift) the whole-mount pass runs only when the
mount has its own interval for it. A folder rclone does not manage to read (a time-out on a very
large folder) is passed over and tried again next time. Each mount can have its own intervals in [Mount options](accounts.md#mount-options).

**Start at login in the Flatpak build.** A Flatpak program cannot write into the desktop's
autostart folder. When you tick the box and press **OK**, rclonefox asks the desktop to start it
at login (through the Background portal), and the desktop may ask you to allow it. The Flatpak
build cannot see the desktop's autostart folder either, so the box shows what was last asked for
from rclonefox. Unticking it asks the desktop to stop starting rclonefox at login. If you change
this in your desktop's own settings instead, the box does not follow.

## Tray icon

![Tray icon preferences](../screenshots/preferences-tray.png)

| Setting | Default | What it does |
| --- | --- | --- |
| **A click on the icon opens:** | **The compact panel** | What a left click on the tray icon does: **The compact panel** or **The full window**. A middle click always opens the full window. |
| **Artwork:** | Empty (built-in fox) | An SVG or PNG file to use instead of the built-in icon. **Browse…** opens a file chooser. |
| **Shuffle the icon's own colours while uploading** | On | Animates the icon while files are uploading: the artwork's colours change places, slowly. |
| **Use extra colours in the shuffle** | Off | Adds colours the artwork defines but does not normally show. Only available when the shuffle is on. |
| **While uploading, show:** | **How many files are waiting** | The label on the icon during uploads: **How many files are waiting**, **How much is left to upload**, or **Nothing**. |
| **Show a tick when everything is uploaded** | On | The green tick badge on the idle icon. |
| **Turn the icon gray when synced or paused** | On | Shows the artwork in gray when nothing is uploading or uploads are paused. |
| **Icon opacity when synced or paused:** | 100 % | Makes the idle or paused icon fainter. From 10 to 100 %. |
| **Badge colours (each can be made partly transparent):** | See below | One colour button for each state: **Synced**, **Uploading**, **Paused**, **Errors**, **Stalled**, **Not responding**. The colour dialog includes opacity. |
| **Reset colours** | | Puts the six default colours back. |

A preview strip at the bottom shows the icon in each state — synced, uploading (two moments of the
animation), paused, errors, stalled, not responding — and updates as you change the settings.

The state colours are also used for the dots in the sidebar and the compact panel, and for the
state name in the window header.

Each of these is explained with examples in
[Tray icon and compact panel](tray-and-panel.md#appearance).

## File managers

One line per file manager, each with an **Install** or **Remove** button:

| Line | What the button does |
| --- | --- |
| **Dolphin** | Builds and installs two small plugins: status emblems on files in your mounts, and an rclonefox right-click menu that only appears inside mounts. The build takes about half a minute and needs a compiler; the plugins are picked up after the next login. When the plugins came with a distribution package, the button is disabled. |
| **Thunar** | Adds the rclonefox entries to Thunar's custom actions. They show in every folder. Restart Thunar afterwards. |
| **GNOME Files (Nautilus)** | Installs a Python extension: right-click menu inside mounts and status emblems. Needs the nautilus-python package. Restart Files afterwards. |

After each install a message tells you what to do next. Details, emblems and the list of actions
are in [File managers](file-managers.md).

In the Flatpak build this tab is greyed out: file managers cannot load anything from a sandbox.
Its tooltip says so. Install rclonefox the ordinary way for the emblems and the right-click menu;
see [Flatpak](../flatpak.md).

## Languages

rclonefox is available in seven languages:

| Language | Code |
| --- | --- |
| English | `en` |
| French (Français) | `fr` |
| Spanish (Español) | `es` |
| German (Deutsch) | `de` |
| Portuguese, Brazil (Português (Brasil)) | `pt` |
| Italian (Italiano) | `it` |
| Simplified Chinese (简体中文) | `zh` |

**By default the language follows your desktop session** (**Same as the system**): rclonefox uses
the session's language if it is one of the seven. A session in a language rclonefox does not have
(Dutch, for example) gives English, even when the session lists a second language that rclonefox
does have. The exact rule is in [Configuration](../reference/configuration.md#language).

**To choose a language yourself:** open **Settings > Preferences… > General**, pick it in
**Language:**, and press **OK**. A message reminds you that **the language changes the next time
rclonefox starts**. Quit rclonefox (**File > Quit**) and start it again.

What follows the language:

- all windows, menus, notifications and status messages;
- number and date formats, and the names of size units;
- the right-click menus in Dolphin and GNOME Files, which take their texts from the running
  rclonefox.

What does not:

- **Thunar's entries** keep the language they were installed in. After changing language, press
  **Remove** and then **Install** for Thunar on the **File managers** tab.
- The **command-line help** (`rclonefox --help`) is in English.
- **Messages from rclone and from servers** (error texts in the Problems tab, for example) are
  shown as they come.

### About the translations

English is the language the program is written in. **Only the French translation was written by a
French speaker together with the app's author.** The Spanish, German, Portuguese, Italian and
Chinese translations are **machine translations that have not yet been reviewed by a native
speaker**. They may contain awkward or wrong wording.

If you speak one of these languages, corrections are welcome. A language is a single file,
`rclonefox/locale/<code>.json`, holding the texts, the plural forms and the number and date
formats. To add a language, copy `fr.json`, translate the values, and it appears in the
**Language:** list.

A text that has no translation is shown in English.

## Settings without a control

Two things can only be set by editing `~/.config/rclonefox/config.json` while rclonefox is not
running:

| Key | Default | Meaning |
| --- | --- | --- |
| `endpoints` | `[]` | Remote-control servers that are not systemd user units. See [Getting started](getting-started.md#how-existing-mounts-are-found). |
| `poll_seconds` | `2` | How often, in seconds, each mount is asked for its state. |

A value of the wrong kind in the file is ignored and replaced by the default.
