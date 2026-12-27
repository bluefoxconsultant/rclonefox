# The main window

![The main window](../screenshots/main-window.png)

The window has a list of mounts on the left, three summary cards and notes at the top right, and
three tabs below them. A toolbar and a menu bar sit above, a status bar below.

## Sidebar

The list on the left has **All mounts** first, then one entry per mount in alphabetical order. What
you select here is the *scope*: the tabs, the cards, the speed limit and the Reorder menu all work
on the selected mount, or on all of them.

Each entry has a coloured dot for its state (see
[Problems and conflicts](problems-and-conflicts.md#mount-states)) and one or two lines of text:

| Text | Meaning |
| --- | --- |
| `Connecting…` | No answer from the mount yet. |
| `Up to date` | Nothing is waiting. `· cache 3.2 GiB` is added when the cache holds something. |
| `Up to date · only 1.4 GiB free` | Nothing is waiting, and the remote has less than 5% free space. |
| `12 files · 340.0 MiB` | What is waiting to upload, with the current speed on the next line. |
| `Stalled for 6 min` | Files are waiting but nothing has moved for that long. |
| `Paused` | Files are waiting and the mount is paused. |
| `Recent errors` | Nothing is waiting, but an upload error happened in the last minutes. |
| `Not responding` | The mount's remote control does not answer. |

**All mounts** shows the total (`All mounts`, `14 files queued`) or `Up to date`, and its dot takes
the colour of the most serious state among the mounts.

Some actions need a single mount selected: **Open mount folder**, **Mount options…**,
**Restart mount**, **Remove mount…** and **Free up local space…**.

## Header cards

A title line shows what is selected. For one mount it is the name and its state, for example
**Work — Uploading**.

| Card | Shows |
| --- | --- |
| **Upload queue** | Number of files and total size waiting, how many are uploading, the speed and an estimate of the time left. When nothing waits: "Everything is uploaded" and the time of the last upload. |
| **Local cache** | Space used by the cache and its limit, with a bar. Below: how much can be freed (after a cache check), "Checking the cache…" while a check runs, or **Out of space** when rclone reports the cache disk is full. |
| **Remote storage** (one mount selected) | Space used and free on the remote, with a bar, where the service reports it. The free figure is highlighted below 5%. "Not available" when the mount does not answer. |
| **Mounts** (All mounts selected) | How many mounts are connected, and "All running normally" or the list of mounts that are not responding, stalled or in error. |

The remote's figures are refreshed every 15 minutes.

## Notes under the cards

Lines appear under the cards only when there is something to tell:

- "Waiting for the first answer…" or "The mount does not answer: …".
- "2 downloads in progress".
- "Paused automatically: metered connection" (see
  [automatic pause](problems-and-conflicts.md#automatic-pause)), "Paused until 18:30" (a
  [pause for a while](upload-queue.md#pause-for-a-while)), or "Upload schedule: limit of 1M until
  18:00" ([slower during set hours](upload-queue.md#slower-during-set-hours)).
- "Read again from the server: folders in use 3 min ago, whole mount 2 h 05 min ago" (see
  [reading folders again](preferences.md#reading-folders-again-from-the-server)).
- "3 files in the cache could not be uploaded and are being retried".
- "**5 files not uploaded and not in the queue**" with a **Show them** link, after a cache check
  found some. The link opens the result of the last check.
- "Cache check at 14:05 failed: …" when the last check could not run.
- The **error note**, described next.

### The error note

When rclone has counted upload errors on the selected mount, a note says how many, and quotes the
last message, for example:

> 2 errors in the last minutes, the last one: … · Details · Dismiss

- **Details** opens the **Problems** tab.
- **Dismiss** hides the note and clears the error state of the mount. It comes back only when a
  new error happens.

The note is in normal text while the errors are fresh, and gray with "earlier" once ten minutes
have passed without a new one. It also goes away by itself when every file that failed has since
uploaded. What you dismissed stays dismissed after restarting rclonefox, as long as the mount
itself was not restarted.

## Tabs

### Queue

The files waiting to upload, and any downloads in progress. A filter box sits above the table.
See [The upload queue](upload-queue.md).

![The queue](../screenshots/queue.png)

### The empty-queue page

When the queue is empty, the table is replaced by a short message:

![The empty-queue page](../screenshots/empty-queue.png)

| Message | When |
| --- | --- |
| **Everything is uploaded** | Nothing is waiting. Below: the last uploaded file and when, mounts that are not responding, and how much uploaded data is still kept in the local cache. |
| **No mounts yet** | No mount exists. "Add an account from the Mount menu to get started." |
| **Connecting…** | No mount has answered yet. |
| **Work is not responding** / **The mounts are not responding** | The selected mount, or all of them, do not answer. The queue shows again when they do. In the Flatpak build, the text below explains instead how to change `--rc-addr` when the mount's socket is outside the folder the Flatpak can reach. |

Two buttons may appear: **Show recently finished** (opens that tab) and **Free up local space…**
(when one answering mount is selected).

### Recently finished

Every upload and download rclone completed, newest first, kept across restarts of rclonefox.

| Column | Contents |
| --- | --- |
| **When** | Date and time it finished. |
| **File**, **Folder** | Name and folder inside the mount. |
| **Size** | Size of the file. |
| **Result** | **Uploaded**, **Downloaded**, **Failed**, or **Started over (saved again)** when the file was saved again while it was uploading. Hover a failed row to read the error. |
| **Mount** | Shown when **All mounts** is selected. |

The tab shows the 2,000 most recent entries for the selected scope.

### Problems

Files that need you, and on request past errors. The tab title shows a count, **Problems (2)**,
when something is waiting. See [Problems and conflicts](problems-and-conflicts.md).

## Toolbar

| Button | What it does |
| --- | --- |
| **Upload first** | Moves the selected files to the front of the queue. |
| **Move to back** | Moves the selected files to the end of the queue. |
| **Hold** | Keeps the selected files out of the upload until released. |
| **Release** | Lets held files upload again. |
| **Reorder** | A menu to sort the whole queue. See [Reorder](upload-queue.md#reordering-a-whole-queue). |
| **Limit: …** | Shows the current upload limit (`unlimited`, `paused`, a speed, or `mixed` when the mounts differ) and opens the speed-limit menu. |
| **Check for files not uploaded** | Runs the cache check and shows the result. |
| **Free up local space…** | Removes cached copies of uploaded files from the selected mount. |

## Menus

### File

| Entry | Shortcut | What it does |
| --- | --- | --- |
| **Open mount folder** | Ctrl+O | Opens the selected mount in the file manager. |
| **Compact panel** | Ctrl+P | Opens the small panel that also opens from the tray icon. |
| **Quit** | Ctrl+Q | Quits rclonefox. The mounts keep running. |

### Queue

| Entry | Shortcut | What it does |
| --- | --- | --- |
| **Upload first** | Ctrl+Up | Moves the selected files to the front of the queue. |
| **Move to back** | Ctrl+Down | Moves the selected files to the end of the queue. |
| **Hold** | Ctrl+H | Keeps the selected files out of the upload until released. |
| **Release** | Ctrl+R | Lets held files upload again. |
| **Reorder** | | **Smallest files first**, **Largest files first**, **Grouped by file type**, **As the table is sorted now**. |
| **Priority rules…** | | Opens the list of standing rules. |
| **Upload speed limit** | | **Paused**, **256 KiB/s**, **1 MiB/s**, **5 MiB/s**, **20 MiB/s**, **Unlimited**, **Custom…**. |
| **Upload everything now** | | Sends every file waiting its turn at once. |

All of these are explained in [The upload queue](upload-queue.md).

### Mount

| Entry | What it does |
| --- | --- |
| **Open mount folder** (Ctrl+O) | Opens the selected mount in the file manager. |
| **Add storage account…** | Opens the wizard for OneDrive, Google Drive, S3, SFTP and the other services. |
| **Add Nextcloud account…** | Opens the Nextcloud browser sign-in. |
| **New mount…** | Creates a mount for a remote that already exists in your rclone configuration. |
| **Mount options…** | Edits the remote path and rclone flags of the selected mount. |
| **Restart mount** | Restarts the selected mount's service, after asking. |
| **Remove mount…** | Stops and removes the selected mount's service, after asking. |

See [Accounts and mounts](accounts.md).

### Cache

| Entry | Shortcut | What it does |
| --- | --- | --- |
| **Check for files not uploaded** | F5 | Runs the cache check on the selected mount, or on all, and shows the result. |
| **Show last check…** | | Shows the result of the last check again. |
| **Free up local space…** | | Removes cached copies of uploaded files from the selected mount. |
| **Kept on this device…** | | Lists what is marked "always keep on this device". |

See [Cache and local space](cache-and-space.md).

### Settings

| Entry | Shortcut | What it does |
| --- | --- | --- |
| **Preferences…** | Ctrl+, | Opens the preferences. See [Preferences](preferences.md). |

### Help

| Entry | Shortcut | What it does |
| --- | --- | --- |
| **User guide** | F1 | Opens this guide. If a copy was installed with the program (`install.sh` and the Arch package install one), that copy is opened: it is a Markdown file, shown by whatever program your desktop uses for such files. Otherwise, and always in the Flatpak build, the guide on the project's website is opened in the browser. |
| **About rclonefox** | | Shows the version and where the settings, the history and the mount services are stored. |

## Other shortcuts

| Shortcut | What it does |
| --- | --- |
| Ctrl+Shift+C | **Copy path**: copies the full path of the selected queue rows. |

## Status bar

Short messages appear at the bottom of the window for ten seconds. The most common ones:

| Message | Meaning |
| --- | --- |
| "Updating the queue…" then "3 files moved to the front" (or "moved to the back", "held", "released", "reordered") | A queue change was sent to rclone. "; 1 had already uploaded" is added when a file finished in the meantime. |
| "Nothing to change: files that are already uploading cannot be moved." | The selection held only files that are uploading. |
| "Could not change the queue: …" | rclone refused or did not answer. |
| "Upload limit for Work: 1 MiB/s" | A speed limit was set. |
| "Priority rules on Work: 4 to the front, 1 held" | Rules were applied to files that entered the queue. |
| "Rule added: on Work, files matching *.pdf always upload first" | A rule was added from the right-click menu. |
| "Priority rules updated" | Rules were changed from a file manager or the command line. |
| "Restored on Work after its restart: speed limit 1M, 2 held files, upload order" | What rclone forgot in a restart was put back. |
| "Freed 2.1 GiB by removing 240 cached files from Work." | Result of **Free up local space…**, also shown in a message box. The progress of that action is shown in a small window of its own, not here. |
| "Cancelled: nothing was removed." | **Cancel** was pressed while **Free up local space…** was confirming files with the storage. |
| "Keeping on this device: Projects/plan.odt" | A file marked "always keep" is being downloaded. |
| "Kept on this device: downloaded 3 files (48.0 MiB)" | A pass over the kept files finished. |
| "Uploading now: 3 files." | **Upload everything now** sent the files waiting their turn. |
| "All uploads paused until 18:30" | A pause for a while started. |
| "Upload schedule: limit of 1M until 18:00", "Upload schedule: its period has ended" | The limit during set hours started or ended. |
| "Work: changes on the server in 1 folder" | A folder read again from the server had changed; the file managers were told. |
| "Select a mount in the list on the left first." | The action needs one mount selected. |
| "Creating the mount for Work…", "Restarting rclone-work.service…", "rclone-work.service restarted", "rclone-work.service removed" | Progress and result of the Mount menu actions. |

## Window behaviour

- Closing the window hides it; rclonefox stays in the tray. A click on the tray icon, or starting
  rclonefox again, brings it back.
- On a desktop without a system tray, closing the window quits rclonefox. The mounts keep running.
- The window size and position are remembered.
