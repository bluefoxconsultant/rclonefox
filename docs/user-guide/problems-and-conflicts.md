# Problems and conflicts

## Mount states

Every mount is in one of six states. The state decides the colour of its dot in the sidebar, the
word next to its name in the header, and the tray icon.

| State | When it appears |
| --- | --- |
| **Idle** | The mount answers and nothing is waiting to upload. Also shown before the first answer, and during the first 25 seconds of a mount going silent. |
| **Uploading** | The mount answers and at least one file is in the queue. |
| **Paused** | The upload limit is below 1 KiB/s (see [Speed limit and "Paused"](upload-queue.md#speed-limit-and-paused)), by your choice or by the automatic pause. |
| **Errors** | rclone counted a new error in the last ten minutes. |
| **Stalled** | Files are due to upload, but nothing has moved for the time set in Preferences (5 minutes unless changed). |
| **Not responding** | The mount's remote control has not answered for 25 seconds, or has never answered since rclonefox started. |

When several apply, the more serious one is shown: Not responding, then Stalled, Errors, Paused,
Uploading, Idle. **All mounts** and the tray icon show the most serious state among the mounts.

The colours can be changed in [Preferences](preferences.md#tray-icon).

On a desktop without a system tray there is no icon to show the state; the sidebar and the header
show it while the window is open.

### Uploading

Nothing to do. The **Upload queue** card shows the speed and an estimate of the time left.

### Paused

Files stay in the queue. Resume with the speed-limit menu, the tray menu or the compact panel.
When the pause is automatic, a note says "Paused automatically:" and the reason.

### Errors

An error means rclone failed to upload or download something and logged it. rclone tries uploads
again by itself, so most errors solve themselves. The state lasts ten minutes after the last
error; the [error note](main-window.md#the-error-note) under the header cards stays until the
failed files have uploaded or you press **Dismiss**.

**A file saved again while it is uploading is not an error.** rclone stops the running upload and
starts a new one with the newer content, and logs the stopped one as an error ("context
canceled"). rclonefox recognises this: it does not flag the mount, does not notify you, and does
not list it under Problems. The **Recently finished** tab shows such an upload as
**Started over (saved again)**.

### Stalled

A mount is stalled when all of this is true for the whole delay:

- at least one file is due to upload (uploading, or waiting with its delay over, and not held);
- the mount is not paused;
- the total number of bytes transferred has not changed, the queue has the same number of files,
  and the same files are uploading.

Typical causes are a lost network connection or a remote that stopped answering. The state ends
by itself as soon as something moves. If it does not, check the network, look at the **Problems**
tab, and as a last resort restart the mount (**Mount > Restart mount**).

One limit: the check looks at the mount's total traffic, uploads and downloads together. A busy
download can hide a stalled upload.

### Not responding

rclonefox asks each mount for its state every two seconds. If the answers stop, it waits
**25 seconds** before saying so. A restart of the mount — from rclonefox, with `systemctl`, or
because systemd restarted it — takes less than that, so it does not raise an alarm followed by
"is back".

During those 25 seconds the mount's state stays Idle and no notification is sent. The window is
not hiding anything, though: with that mount selected, the queue page says it is not responding
and a note under the cards gives the reason. If the mount is still silent afterwards, the state
becomes Not responding and a notification is sent. When it answers again you get "Work is back".

A mount that has not answered at all since rclonefox started shows as Not responding in the list
right away; the notification still waits 25 seconds.

What to check: is the service running (`systemctl --user status rclone-work.service`)? Does its
journal show why it stopped? **Mount > Restart mount** starts it afresh.

## Notifications

rclonefox sends desktop notifications for these events:

| Notification | When |
| --- | --- |
| "Work is not responding" | The mount has been silent for 25 seconds. |
| "Work is back" | It answers again. |
| "Work uploads have stalled" | Files are waiting and nothing has moved for the set delay. |
| "Work uploads are moving again" | A stalled mount recovered. |
| "Work reported an upload error" | rclone counted a new error. At most one such notification per mount every ten minutes. It quotes rclone's message and reminds you that rclone tries again by itself. |
| "Work: upload held because of a conflict" | See [Upload conflicts](#upload-conflicts). |
| "Work: files not uploaded" | A cache check found files that are not uploaded and not queued. Sent again only when the number changes. |
| "Work is almost full" | Less than 2% of the remote's space is free. Sent once, and again only after free space has been back above 5%. |
| "Uploads paused" / "Uploads resumed" | The automatic pause started or ended. |
| "Local space freed" | **Free up local space…** finished while the main window was hidden. With the window open, the result is shown in a message box instead. |

While you restart, edit or remove a mount from rclonefox, or free space with the mount stopped,
notifications about that mount stalling or erroring are held back for a short time.

Actions started from a file manager or the command line send their own notification with the
result, through `notify-send`.

The stall delay is the only notification setting: **Warn when uploads stall for:** in
[Preferences](preferences.md).

## The Problems tab

The tab shows what needs you. It reads the journal of each selected mount's service for the last
48 hours and combines it with the current queue. Opening the tab reads the logs; press
**Read the logs again** to refresh.

A line at the top sums it up: "2 files need your attention or are waiting to be tried again." or
"Nothing needs your attention.", followed by how many past errors are hidden or listed.

By default the list holds only:

- **conflicts** waiting for your choice, and
- **uploads that failed and are still in the queue**, waiting to be tried again.

| Column | Contents |
| --- | --- |
| **File**, **Folder** | The file concerned. |
| **What failed** | **Upload**, **Download** or **Conflict**. |
| **Times** | How many times it failed in the last 48 hours. |
| **Last** | When it last failed. |
| **Now** | **Waiting to retry**: still queued, rclone will try again. **No longer queued**: it has since uploaded, or was removed or renamed. **Retries when opened**: a failed download; rclone tries again when the file is next opened. **Held until you choose**: a conflict. |
| **Last message** | rclone's message. Select a row to read it in full below the list. |
| **Mount** | Shown when **All mounts** is selected. |

Buttons, shown when something is waiting:

| Button | What it does |
| --- | --- |
| **Retry upload now** | Moves the selected files that are still waiting to the front of the queue. Downloads cannot be retried this way: they retry when the file is opened. |
| **Upload my version**, **Keep both** | Settle the selected conflicts. See below. |
| **Read the logs again** | Reads the journals again. |

### Show past errors too

Tick **Show past errors too** to also list errors that need nothing from you: files that
uploaded on a later try (**No longer queued**) and failed downloads (**Retries when opened**).
The box appears only when there are such errors.

Not listed at all: uploads that started over because the file was saved again, and failures to
list a folder, which lose nothing.

The tab needs the mount to be a systemd user service, since it reads that service's journal.

## Upload conflicts

A conflict is when you edited a file and, before your version was uploaded, someone else (or
another of your devices) changed the same file on the remote. Uploading yours would silently
replace theirs.

### How conflicts are detected

rclone's cache record for a file holds the size and modification time of the remote copy your
edit started from. When a file enters the upload queue, rclonefox asks the remote for the file's
current size and time. If the remote copy exists and no longer matches what you started from,
the remote changed in the meantime.

rclonefox then:

1. holds the upload, so nothing is overwritten;
2. sends the notification "Work: upload held because of a conflict";
3. lists the file in the **Problems** tab with **Conflict** / **Held until you choose** and the
   reason "It was changed on the remote after you opened it".

The tray tooltip and the compact panel also say how many conflicts are waiting.

Limits you should know:

- **It works only while rclonefox is running.**
- **It can only judge files whose starting version it knows.** That is the case for files edited
  in place, and for files that sat unchanged in the cache during an earlier cache check (many
  programs save by writing a new file over the old one; for those rclonefox uses the version it
  noted during the check). With no known starting version, nothing is claimed.
- **It can lose the race.** A file is compared when it enters the queue. With the usual
  10-second write-back delay, the upload may start before the comparison is back; a file that is
  already uploading is not stopped.
- A file that is new on the remote side of things — a new folder, or a name that does not exist
  there — is never a conflict.

Detection can be turned off: **Hold a file when the copy on the remote changed while it waited to
upload** in [Preferences](preferences.md).

### Settling a conflict

Open the **Problems** tab, select one or more rows marked **Conflict**, and choose:

**Upload my version.** Your file is uploaded and replaces what is on the remote. The other
version is lost, unless the service keeps old versions of files. The file moves to the front of
the queue. rclonefox remembers the choice, so the file is not flagged again if the mount restarts
before the upload finishes.

**Keep both.** Nothing is lost:

- the remote's version keeps the original name;
- your version is saved next to it under a new name with "conflict", the computer's name, the
  date and the time in it, for example
  `report (conflict from laptop 2026-01-31 1405).odt`, and is uploaded as a new file.

In detail, rclonefox copies your version to the new name, downloads the remote's version and puts
it back under the original name, then releases the held upload. If the new name already exists, a
number is added.

Afterwards, open both files and merge the changes by hand if needed.

If a conflict row disappears without your doing anything, the file has left the queue in the
meantime (uploaded, renamed or removed).

## Automatic pause

rclonefox can pause uploads by itself in two situations. Both are off by default; turn them on in
**Settings > Preferences… > General**:

- **Pause uploads on a metered network connection** — for example a phone hotspot. The
  information comes from NetworkManager, including connections it only guesses to be metered.
- **Pause uploads while on battery** — the information comes from UPower.

How it behaves:

- The situation is checked every 20 seconds. When a reason appears, every mount is paused and you
  get the notification "Uploads paused" with the reason ("metered connection" or "running on
  battery").
- While it lasts, "Paused automatically:" and the reason show under the header cards, in the tray
  tooltip and in the compact panel. A mount that restarts meanwhile is paused again.
- When the reason ends, every mount goes back to the limit it had before — the one you set in
  rclonefox, or else the one the mount had of its own — and you get "Uploads resumed".
- The automatic pause does not replace your own setting. If you had paused a mount by hand, it
  stays paused afterwards.
- When you quit rclonefox, the automatic pause is lifted, so that uploads are not left paused
  with nothing to resume them. If that could not be done (a mount did not answer), it is lifted
  the next time rclonefox starts.

Like any pause, this is a limit of 1 byte per second: an upload that was running may time out and
start again from the beginning when resumed.

If NetworkManager or UPower is not available, the corresponding option does nothing.

The automatic pause wins over the [limit during set hours](upload-queue.md#slower-during-set-hours):
when the pause ends during the period, the mounts go straight to that limit.
