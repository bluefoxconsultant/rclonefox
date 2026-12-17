# Cache and local space

## The local cache

An rclone mount does not hold your files on the computer. It shows the list of what is on the
remote, and works through a local cache (rclone's *VFS cache*):

- **Opening** a file downloads it into the cache. Opening it again is then fast.
- **Saving** a file writes it to the cache first. rclone uploads it a few seconds later. Until
  that upload finishes, the cache holds the only copy of your changes.
- **When the cache reaches its limit**, rclone removes cached copies of files that are already
  uploaded, least recently used first. Files waiting to upload are never removed by rclone.
- **A change made elsewhere can leave a copy behind.** A file deleted, renamed or moved on the
  storage from another device can leave its cached copy on this computer (see
  [Copies the storage no longer has](#copies-the-storage-no-longer-has)).

The cache is in `~/.cache/rclone/` (`vfs/` for the files, `vfsMeta/` for rclone's records about
them), unless you gave the mount another place with rclone's `--cache-dir` flag. The
**Local cache** card in the window shows how much it holds and its limit.

Three features of rclonefox work on this cache: the check for files not uploaded, freeing space,
and keeping files on the device.

## Check for files not uploaded

rclone normally queues every changed file for upload. Rarely a changed file sits in the cache
without being in the queue. Such a file exists only on this computer, and nothing is going to
upload it as things stand. The check finds these.

**To run the check:** choose **Cache > Check for files not uploaded** (F5) or the toolbar button.
It checks the selected mount, or all mounts, and opens the result.

The check also runs by itself:

- once for each mount when rclonefox starts, and
- every 30 minutes.

Both can be changed in [Preferences](preferences.md). Automatic checks do not open a window; they
tell you only when they find something: a note under the header cards with a **Show them** link,
and a notification ("Work: files not uploaded").

**To see the last result again:** choose **Cache > Show last check…**.

### What the categories mean

The check reads rclone's record for every cached file and compares it with the upload queue. The
result window, **Files not uploaded yet**, has a summary line per mount and up to three groups,
each listing **File**, **Size** and **Last changed**:

| Group | Meaning | What to do |
| --- | --- | --- |
| **Not uploaded and not in the queue** | The file was changed locally, is not uploaded, is not queued, and has been like that for more than five minutes. | See below. |
| **Just written, not queued yet** | Changed in the last five minutes and not queued yet. Usually a file a program still has open, or one about to be queued. | Nothing. It should move to the queue by itself. |
| **Waiting in the upload queue** | Changed locally and queued. This is the normal case. | Nothing. |

The summary also says how many uploaded files are in the cache and how much space they could
free.

A file in the first group may simply still be open in a program: rclone queues a file when it is
closed. Save and close it, then check again. If it stays there, restart the mount
(**Mount > Restart mount**): rclone then goes through its cache and queues the file again.

If the check cannot run, the summary shows why: "The cache folder for this mount was not found."
or "Could not read the upload queue: …".

## Free up local space

Cached copies of files that are already uploaded can be removed at any time; the files stay on
the remote and are downloaded again when opened. rclone does this by itself when the cache is
full. **Free up local space…** does it now.

**To free space on a mount:**

1. Select the mount in the list on the left. With **All mounts** selected and several mounts,
   rclonefox asks which one, proposing first the mount with the most in its cache.
2. Choose **Cache > Free up local space…** (also on the toolbar and on the empty-queue page).
3. A small window says "Checking the Work cache…" while rclonefox reads the cache. Then a dialog
   shows how much can be removed. If there is nothing, a message says "Nothing to free: Work has
   no uploaded files in its local cache."
4. Set the options and press **Free up space**.
5. With the confirmation on (the default), a progress window shows "Confirming files on Work:
   folder 3 of 12". **Cancel** stops here, and nothing is removed.
6. If the storage no longer has some of the files, rclonefox asks what to do with their copies
   (see [Copies the storage no longer has](#copies-the-storage-no-longer-has)).
7. A window says "Removing 240 cached files from Work…". This step cannot be cancelled.
8. A message box gives the result, for example "Freed 2.1 GiB by removing 240 cached files from
   Work." The same text appears in the status bar. If the main window is hidden at that moment,
   the result comes as a notification, "Local space freed", instead.

### Options

| Option | Meaning |
| --- | --- |
| **Only files not opened for:** | A number of days. Only cached copies not opened for that long are removed. **Any time** (0) removes all of them. The figure at the top of the dialog updates as you change it. |
| **First confirm with the remote that each file is there with the same size** | On by default. See "Confirmation with the remote". |
| **Stop rclone-work.service while removing, then start it again** | On by default. See "With or without stopping the mount". |

### Confirmation with the remote

rclone's own record says a file is uploaded. With the confirmation ticked, rclonefox does not rely
on that alone: before removing anything it asks the storage to list each folder concerned, and
compares the answer with the cache. Each cached copy then falls into one of four cases:

| What the storage says | What happens to the cached copy |
| --- | --- |
| It lists the file, with the same size. | Removed. |
| It lists the file, with another size. | Kept. |
| It does not list the file, or the whole folder is gone. | You are asked; see the next section. |
| The folder could not be listed (the storage did not answer, or answered with an error). | Kept. |

The confirmation takes one request per folder, and six folders are asked at a time. On a cache
with many folders, or on a slow server, it still takes a while; the progress window counts the
folders. Press **Cancel** to stop: nothing is removed, and the status bar says "Cancelled: nothing
was removed." The few requests already on their way finish by themselves.

Without the confirmation, every cached copy that rclone's record marks as uploaded is removed, and
nothing is asked. Untick it only if you are sure of the state of the storage.

### Copies the storage no longer has

During the confirmation rclonefox may find cached copies of files that the storage does not list
any more. It then stops and asks, giving their total size and number:

> 31.4 GiB in 1,204 files are in the local cache but no longer on Work under that name. None of
> them is waiting to be uploaded: each one was on Work and has been renamed, moved or deleted there
> since, from another device or program.
>
> • 520 files probably renamed: the folder holds a file of the same size under another name
> • 84 files in a folder that was renamed, moved or deleted
> • 600 files deleted or moved to another folder
>
> If that was on purpose, these copies only take up space; if not, they are the last copy.
>
> Remove them as well?

**Renamed files proven by checksum are not in this question.** For each cached copy rclone notes
the checksum (SHA-1 on Nextcloud, for instance) of the file on the storage it matches. When a copy
is missing under its name but the folder holds a file of the same size, rclonefox asks the storage
for the checksums of that folder. A file there with the very same checksum is the same content
under a new name: the copy is then counted as confirmed and removed without asking, and the result
says how many such files there were. Storage that gives no checksums, and copies for which rclone
noted none, fall back to the "probably renamed" line below.

The three lines say what rclonefox could work out from the storage's own listing of each folder:

| Line | What was found | What it usually means |
| --- | --- | --- |
| **probably renamed** | The folder is there and holds a file of exactly the same size under a name this cache does not have, and no checksum was available to settle it. | The file is still on the storage under its new name. |
| **in a folder that was renamed, moved or deleted** | The folder itself is not on the storage any more. | The folder was renamed or moved with its files, or deleted. |
| **deleted or moved to another folder** | The folder is there, without this file and without another of its size. | The file was deleted there, or moved somewhere else, or replaced by a converted version (a RAW photo developed to JPEG, for instance). |

The details button of the box lists the files under each of these headings (up to 2,000 names).

**These files are not uploads that failed.** A copy only appears here when rclone had marked it as
identical to a file on the storage: it was uploaded, or downloaded, in full. That is why the check
for [files not uploaded](#check-for-files-not-uploaded) does not report them: nothing was left to send. What
changed since is on the storage's side.

**Why this happens.** The cache is kept up to date by what you do through the mount on this
computer. When a file is deleted, renamed or moved on the storage from somewhere else (another
computer, a phone, the storage's website, a colleague), the copy in this computer's cache can stay
behind, under the old name. Nothing removes it soon: mounts made by rclonefox keep a cached copy
until it has not been opened for 1000 hours (`--vfs-cache-max-age 1000h`), or until the cache
reaches its size limit. After a large reorganisation done elsewhere (a folder renamed, a year of
photos moved, old projects deleted), most of what the cache holds can be such copies. They take
space and correspond to nothing on the storage.

**What the choice means.**

| Button | Effect | Choose it when |
| --- | --- | --- |
| **Keep them** (the default; Esc and Enter choose it too) | These copies stay in the cache. Only the copies the storage confirmed are removed. | You are not sure. Nothing is lost by keeping them, only disk space. |
| **Remove them too** | These copies are deleted from this computer, together with the confirmed ones. | You know the files were deleted, renamed or moved on purpose. A renamed or moved file is still on the storage under its new name, and a file deleted on purpose is not wanted. In both cases the copy here only takes up space. |

The risk is the other case. If a file disappeared from the storage *without* your wanting it
(deleted by mistake, by someone else, or lost by the service), the copy in this cache may be the
last one that exists. **Remove them too** deletes it for good; it does not go to a wastebasket.
Look at the list first when the number surprises you.

To rescue such a file, choose **Keep them** and copy it out of the cache with your file manager.
The cached files are ordinary files under `~/.cache/rclone/vfs/`, in a folder whose name starts
with the account's name, with the same folders as on the storage. Copy, do not move.

If you choose **Keep them** every time, **Free up local space…** will keep freeing very little on
a cache that is mostly made of such copies. See
[Troubleshooting](../troubleshooting.md#free-up-local-space-frees-almost-nothing).

Without the confirmation, this question is not asked: these copies are removed like the others.

### With or without stopping the mount

- **With the box ticked**, the mount's service is stopped, the files are removed, and the service
  is started again. This is the way rclone documents as safe. The cost is that of a restart:
  uploads in progress start over, programs lose the files they have open on the mount, and holds,
  upload order and speed limit are reset (rclonefox puts them back afterwards).
  The mount's folder is empty from the moment the service stops until rclone has reached the
  storage again, which can take a minute or two on a slow connection. rclonefox waits for the
  folder to be back ("Waiting for Work to be mounted again…", up to five minutes) before it
  reports the result, and says so if the mount has not come back by then.
- **Without it**, the mount keeps running. Files rclone has open at that moment and files in the
  upload queue are skipped. rclone fetches a removed file again the next time it is opened. If
  rclonefox cannot see which files rclone has open, nothing is removed.

The box is not available for a mount that is not a systemd service.

### What is never removed

- Files waiting to upload, or changed and not yet uploaded.
- Files and folders marked "always keep on this device". The dialog says how many were left in
  place.
- With the confirmation on: files the storage lists with another size, files in folders that
  could not be listed, and files the storage no longer lists unless you choose
  **Remove them too**.
- Files that changed between the check and the removal.
- Nothing is ever deleted from the remote.

### Reading the result

The result is one sentence, with additions when they apply:

| Text | Meaning |
| --- | --- |
| "Freed 2.1 GiB by removing 240 cached files from Work." | What was removed. |
| "1,204 files could not be confirmed on the remote and were kept" | Copies that were kept: those listed with another size, those in folders that could not be listed, and those the storage no longer lists when you chose **Keep them**. |
| "(3 folders could not be listed)." | How many folders the storage did not answer for. Try again later for those. |
| "5 files in use or changed meanwhile were left alone." | Copies that were open, queued or changed at the moment of removal. |
| "Nothing was removed from Work." | No copy was confirmed, and you kept the others. |
| "Could not finish on Work: …" | The confirmation or the removal failed; the reason follows. If it failed during the removal with the stop option ticked, check that the mount is running again. |

Afterwards rclonefox checks the cache again, so the **Local cache** card shows the new figures.

Freeing space from a file manager (**Free up space** on a file or folder) works on just that file
or folder. It always confirms with the remote, never stops the mount, never asks: copies the
storage does not confirm, including those it no longer lists, are kept. It also stops keeping the
item if it was marked "always keep on this device". See [File managers](file-managers.md).

## Always keep on this device

Mark a file or a folder "always keep on this device" to have it downloaded and kept in the cache,
so that it opens at once and is available when the remote is slow.

**To keep a file or folder:** in your file manager, right-click it inside a mount and choose
**rclonefox > Always keep on this device**. Or from a terminal:

    rclonefox keep ~/rclone_mounts/Work/Projects

**To stop keeping it:** choose **rclonefox > Free up space** on it in the file manager (this also
removes its cached copy), or remove it in **Cache > Kept on this device…**.

### How files are kept

rclone has no way to lock a file in its cache: when the cache is over its limit, rclone removes
the least recently used files, kept or not. rclonefox therefore does the next best thing. Every
five minutes, while it is running, it goes through everything you keep:

- a file that is fully in the cache is opened briefly, which makes it "recently used" so that
  rclone removes other files first;
- a file that is missing from the cache, or only partly there, is read through the mount, which
  downloads it. The status bar shows "Keeping on this device: …" while this happens.

For a folder, everything in it and below it is kept, including files added later.

Keep in mind:

- This works only while rclonefox is running.
- It is best effort. If what you keep does not fit in the cache limit together with what you are
  working on, rclone will remove some of it, and rclonefox will download it again at the next
  pass. That wastes bandwidth; raise the cache limit instead.
- Keeping a large folder downloads all of it.

### The "Kept on this device…" window

**Cache > Kept on this device…** lists what you keep:

| Column | Contents |
| --- | --- |
| **Mount** | The mount the item is in. |
| **File or folder** | Its path inside the mount. "(everything)" if you kept the whole mount. |
| **Files cached** | How many of its files are in the cache at the moment. |
| **Size on disk** | The space they take. |

The last two columns show "…" while the cache is being read.

**To stop keeping items:** select them and press **Stop keeping selected**, then **Close**. Their
cached copies are not removed; they become ordinary cache entries that rclone may remove later.

### The cache-limit warning

If the kept files of a mount take more than 60% of its cache limit, the window shows a warning:

> **Work**: kept files take 34.0 GiB of a 50.0 GiB cache limit. When the cache fills, rclone may
> drop some of them.

Next to it is a button, **Raise limit to N GiB**. The proposed value is about twice the size of
what you keep, and at least 10 GiB more than the current limit. Pressing it changes the mount's
`--vfs-cache-max-size`. The new limit applies **the next time the mount restarts**; rclonefox does
not restart it for you.

## The cache limit

Each mount has its own limit on the space the cache may take.

- **When adding an account**, set **Local cache limit:** on the last page of the wizard. The
  default is 50 GiB.
- **Later**, choose **Mount > Mount options…** and change the line `--vfs-cache-max-size 50G`,
  for example to `--vfs-cache-max-size 120G`. Leave **Restart the mount now to apply the changes**
  ticked, or restart it later.
- Or use **Raise limit to N GiB** in **Cache > Kept on this device…** when it is offered.

Things to know:

- The limit is not a hard wall. Files waiting to upload and files that are open always stay, so
  the cache can go over its limit for a while, for example when you copy more into the mount than
  the limit allows.
- The limit is per mount. Three mounts at 50 GiB can take 150 GiB.
- If the disk itself fills up, the **Local cache** card shows **Out of space**. Free space on the
  disk, or lower the limits.
- Mounts made by rclonefox keep a cached file until it has not been opened for 1000 hours
  (`--vfs-cache-max-age 1000h`), so in practice it is mostly the size limit that decides when
  files leave the cache.
