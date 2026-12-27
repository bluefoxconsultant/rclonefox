# The upload queue

![The queue](../screenshots/queue.png)

The **Queue** tab lists every file the selected mount (or all mounts) still has to upload, and any
file rclone is downloading at the moment.

## How rclone's queue works

Knowing this makes the rest of the page easier to follow.

- When you save a file in a mount, rclone writes it to the local cache and puts it in the upload
  queue with a short delay, 10 seconds for mounts made by rclonefox (`--vfs-write-back 10s`).
  During the delay the file shows as "Starts in 10 s".
- The queue is a list of times. Each file has an *expiry*: the file with the lowest expiry uploads
  next. rclone uploads a few files at once.
- Every change you make in rclonefox — upload first, move to back, hold, reorder — is done by
  setting those times. A held file simply has an expiry far in the future.
- **A file that is already uploading cannot be moved or held.** Only files still waiting can.
- These times live in the running rclone process. rclone forgets them when the mount restarts;
  rclonefox puts them back (see [below](#what-is-remembered-across-a-mount-restart)).

## Columns

| Column | Contents |
| --- | --- |
| **Name** | File name. Hover a row to see the mount and the full path. |
| **Type** | File extension. |
| **Folder** | Folder inside the mount. |
| **Size** | Size of the file. |
| **Progress** | For a file being transferred: percentage and speed, as a bar. |
| **Status** | See below. |
| **Tries** | How many times rclone has tried to upload the file. |
| **Mount** | Shown when **All mounts** is selected. |

Status values:

| Status | Meaning |
| --- | --- |
| **Uploading** | The upload is running. |
| **Waiting** | Due to upload; rclone starts it when a transfer slot is free. |
| **Starts in 8 s** | Still inside the write-back delay, or moved behind other files. |
| **Held** | Kept out of the upload until you release it. |
| **Downloading** | A file rclone is fetching. It is shown for information and is not part of the queue: it cannot be selected for queue actions. |

Click a column header to sort. The table starts sorted by **Status**, which is the real upload
order: uploading files first (then any downloads), then waiting files in the order rclone will take
them, held files last.

## Filter box

Type in the box above the table to show only matching files. The words are looked for in the path
(folder, name and extension), in any order, ignoring case. `invoices pdf` shows files whose path
contains both "invoices" and "pdf".

The filter also decides what **Reorder > As the table is sorted now** works on.

## Moving and holding files

Select one or more rows (Ctrl+click and Shift+click work), then use the toolbar, the **Queue**
menu, the right-click menu or the shortcut.

**To upload files before everything else:** select them and choose **Upload first** (Ctrl+Up).

**To send files to the end of the queue:** select them and choose **Move to back** (Ctrl+Down).

**To hold a file:** select it and choose **Hold** (Ctrl+H). The status becomes **Held**. The file
stays in the local cache and is not uploaded until you release it.

**To release a held file:** select it and choose **Release** (Ctrl+R). It goes back to the queue
and uploads in its turn. **Upload first** and **Move to back** also release a held file.

Buttons are grayed out when they would do nothing: **Hold** when everything selected is already
held, **Release** when nothing selected is held, all four when only uploading files are selected.

A held file is still "not uploaded": it exists only on this computer until it is released and
uploaded.

## Reordering a whole queue

The **Reorder** button and the **Queue > Reorder** menu sort the queue of the selected mount, or of
each mount when **All mounts** is selected:

| Entry | Result |
| --- | --- |
| **Smallest files first** | Small files upload first, so many files are safe quickly. |
| **Largest files first** | The biggest files go first. |
| **Grouped by file type** | Files are ordered by extension, then folder, then name. |
| **As the table is sorted now** | The rows you see, in the order you see them, go to the front of the queue. |

**To upload in an order of your own:**

1. Click a column header to sort the table, for example **Folder**.
2. Optionally type a filter to keep only some files.
3. Choose **Reorder > As the table is sorted now**.

The visible rows now upload in that order. With a filter, rows that are hidden keep their place
behind the visible ones.

Held files stay held through every reorder, and uploading files are not touched.

## Right-click menu

Right-click a row in the queue:

| Entry | What it does |
| --- | --- |
| **Upload first**, **Move to back** | As above, for the selected rows. |
| **Upload this folder first** | Moves every queued file in the same folder (and its subfolders) to the front. One row must be selected. |
| **Upload all .pdf files first** | Moves every queued file with the same extension to the front. The entry names the extension of the selected file. |
| **Hold**, **Release** | As above. |
| **Always upload this folder first** | Adds a priority rule for the folder. |
| **Always upload .pdf files first** | Adds a priority rule for the extension. |
| **Priority rules…** | Opens the list of rules. |
| **Open folder** | Opens the file's folder in the file manager. |
| **Copy path** (Ctrl+Shift+C) | Copies the full local path of the selected rows, one per line. |

## Speed limit and "Paused"

The **Limit:** button on the toolbar and **Queue > Upload speed limit** set how fast a mount may
upload. Downloads are not limited.

| Entry | Effect |
| --- | --- |
| **Paused** | Uploads all but stop. |
| **256 KiB/s**, **1 MiB/s**, **5 MiB/s**, **20 MiB/s** | Uploads are limited to that speed. |
| **Unlimited** | No limit. |
| **Custom…** | Type a limit, for example `500k` or `2.5M`. |

The limit applies to the selected mount. With **All mounts** selected it is set on every mount,
and each mount gets the full value: the limit is per mount, not shared.

The button shows the current value: `Limit: unlimited`, `Limit: paused`, a speed, or
`Limit: mixed` when the selected mounts have different limits.

### What "Paused" really is

rclone has no pause command. **Paused** sets the upload limit to 1 byte per second, which is as
close as it gets. Consequences:

- Any limit below 1 KiB/s is shown as paused.
- An upload that was running when you paused is not cancelled; it is slowed to almost nothing.
  The server may time it out, and it then starts again from the beginning when you resume.
- Files saved while paused still enter the queue; they wait.

To pause or resume every mount at once, use **Pause all uploads** and
**Resume all at full speed** in the tray menu, or the **Pause uploads** button of the compact
panel. See [Tray icon and compact panel](tray-and-panel.md). The panel's **Resume uploads** gives
each mount back the limit it had before the pause; **Resume all at full speed** removes all limits.

### Pause for a while

**Pause all uploads for** in the tray menu pauses every mount for **1 hour**, **8 hours** or
**24 hours**. When the time is up, each mount goes back to the limit it had before and you get
"Uploads resumed: The pause you set has ended." Until then "Paused until 18:30" (or "tomorrow
18:30") shows in the tray tooltip and under the header cards.

- A mount you had already paused by hand stays paused afterwards.
- Any limit you choose for a mount meanwhile, including a pause with no end, takes it out of the
  pause for a while: it keeps your choice.
- The end time is kept in the settings: if rclonefox was not running when the time came, uploads
  resume as soon as it starts again, and a mount that does not answer yet is resumed once it does.
- If uploads are paused automatically (metered connection, battery) when the time comes, they stay
  paused for that reason and resume when it ends; during set hours, at the limit of the period.

### Slower during set hours

**Settings > Preferences… > General > Limit uploads during set hours** sets a speed limit for a
part of the day, for example 1M from 08:00 to 18:00, so that uploads leave the connection to you
during the working day and go at full speed at night. The period may run past midnight (22:00 to
06:00); with **Monday to Friday only**, only the periods that start on a weekday count.

- The limit is for each mount, like any limit, and it is checked every 20 seconds.
- A limit you chose for a mount wins over it, and so does a lower limit the mount has of its own
  (`--bwlimit` in its options). Choosing **Unlimited** (or **Resume all at full speed**) during the
  period also wins, until the period ends.
- An automatic pause (metered connection, battery) and a pause for a while win over it too.
- At the end of the period each mount goes back to its own limit, and the status bar says
  "Upload schedule: its period has ended". While it applies, "Upload schedule: limit of 1M until
  18:00" shows in the tray tooltip and under the header cards.

## Upload everything now

rclone holds each file saved in a mount for a short while before uploading it (`--vfs-write-back`,
usually 5 to 30 seconds), in case it is saved again. **Upload everything now**, in the tray menu
and in the **Queue** menu, sends every file waiting its turn at once, in the order it had. Held
files stay held. The compact panel has an **Upload now** button for the same while files wait.

When nothing of what was waiting is left to upload, you get "Everything is on the server: You can
shut down." (with the number of held files, if any). A file still being copied into the mount
enters the queue only once the copy ends, and rclone does not tell about it before: wait for the
copy to finish before choosing **Upload everything now**. Files being read from the mount (a download, a video playing) do
not count. A paused mount sends nothing until it resumes, and the limit during set hours still
applies; the status bar says when a mount is paused.

On GNOME, while files upload, rclonefox also asks the desktop to warn before logging out or
shutting down, with the reason "Files are still uploading to the cloud." and a choice to go on
anyway. KDE Plasma does not offer this to applications yet, so there is no warning
there; nothing is lost either way, as rclone sends what was left the next time the mount starts.

## Priority rules

Rules are standing instructions such as "PDF files always upload first" or "everything under
`Videos/Raw` is always held". Open them with **Queue > Priority rules…**.

Each rule has three parts:

| Column | Contents |
| --- | --- |
| **Mount** | One mount, or **Any mount**. |
| **Files matching** | A pattern, matched against the path inside the mount. |
| **Action** | **Upload first** or **Hold**. |

Buttons: **Add rule** adds a line (starting as `*.jpg`, **Upload first**) for you to edit,
**Remove selected** deletes the current line, **Move up** raises it. A rule with an empty pattern
is dropped when you press OK.

### Patterns

- Patterns ignore case.
- `*` matches any run of characters, including `/`. `?` matches one character.
- `*.heic` matches a file type anywhere in the mount.
- `Documents/Invoices/*` matches a folder and everything in it.
- `Projects/*/final.*` matches `final.pdf`, `final.odt`… in any folder under `Projects`.

### Order

When several rules match a file, **the one highest in the list applies**. Put specific rules above
general ones: to upload everything in `Documents` first except drafts, put
`Documents/Drafts/*` → **Hold** above `Documents/*` → **Upload first**.

### What the actions do

- **Upload first** ("always first"): when a matching file enters the queue, it is moved to the
  front, as if you had pressed **Upload first** on it.
- **Hold** ("always hold"): when a matching file enters the queue, it is held. It stays in the
  local cache and is **not uploaded** until you release it by hand. Use this for files you do not
  want sent yet, and remember that they are not on the remote.

### When rules apply

Rules are applied by rclonefox, not by rclone. They work **only while rclonefox is running**:

- A file is checked once, when rclonefox first sees it in the queue.
- When you change the rules, they are applied again to everything queued.
- When a mount restarts, they are applied again to everything queued in it.
- Files queued while rclonefox was closed are checked when it next starts, if they are still
  waiting. With the usual 10-second write-back, a file saved while rclonefox is closed has
  normally uploaded long before.
- A file that is already uploading is left alone.

To make sure rules are in force, let rclonefox start with your session
(see [Preferences](preferences.md)).

### Other ways to add a rule

- Right-click a queued file: **Always upload this folder first** or
  **Always upload .pdf files first**. The rule is added at the top of the list, for that mount.
- From a file manager: **Always upload this first**, **Always hold this**,
  **Forget rule for this**. See [File managers](file-managers.md).

## What is remembered across a mount restart

When a mount restarts (from rclonefox, with `systemctl`, or after a reboot), rclone rebuilds its
queue from the cache but forgets everything you set. rclonefox keeps a note per mount, by file
path, and applies it again a few seconds after the mount is back:

| Remembered | Notes |
| --- | --- |
| The speed limit | Including **Paused**. A mount you paused is paused again after a restart. |
| Held files | Files you held, or that were held because of a conflict, are held again. |
| The upload order | The order after your last **Upload first**, **Move to back** or **Reorder**, for up to 5,000 files. |
| Conflicts settled with "Upload my version" | The file is not flagged again. |

The status bar then says, for example,
"Restored on Work after its restart: speed limit 1M, 2 held files, upload order".

The queued files themselves need no help: they are safe in the cache and rclone queues them again.
Uploads that were in progress start over.

This also needs rclonefox to be running. If a mount restarts while rclonefox is closed, the
settings are put back when rclonefox next starts and notices that the mount is a new process.
