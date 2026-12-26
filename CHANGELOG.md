# Changelog

Notable changes in each release. The format follows [Keep a Changelog](https://keepachangelog.com/).

## 0.10.0 – 2026-12-26

### Added
- **Upload everything now**, in the tray menu, the Queue menu and the compact panel (Upload now):
  files waiting their write-back delay leave at once, in the order they had; held files stay held.
  A notification says when everything is on the server, so you know you can shut down. On GNOME,
  while files upload, the desktop also warns before logging out (Plasma does not offer this to
  applications yet).
- **Pause for a while**: Pause all uploads for 1 hour, 8 hours or 24 hours, in the tray menu.
  Uploads resume by themselves, each mount at the limit it had; the end time survives a restart of
  rclonefox.
- **Slower during set hours**: an upload limit for part of the day (Preferences > General), past
  midnight if needed and on weekdays only if wanted. A limit chosen by hand wins, and so does
  Unlimited chosen by hand until the period ends.
- **A folder opened in Dolphin is read again from the server at once**, so a file added on the
  website shows as soon as you look, without waiting for the next pass.
- The header of a mount says when its folders were last read again from the server.

### Changed
- The folders in use now also notice a file changed in place under the same name (its size or
  modification time), not only items added, deleted or renamed.
- On a mount with more than 20,000 folders, each whole-mount pass goes on from where the last one
  had no more room, instead of reading the same first 20,000 every time.
- The README gives the install commands of the Blue Fox package repository for each distribution.

## 0.9.0 – 2026-12-26

### Added
- **Folders read again from the server by themselves**, while rclonefox runs. Files added,
  deleted or renamed on the website or on another computer now show without Refresh folder:
  - the folders in use (the top of each mount, the folders kept on this device, and those of the
    files opened or transferred in the last 24 hours) are read again every 5 minutes;
  - each whole mount is read again every 6 hours, one folder after the other at a gentle pace and
    only while nothing is due to upload or moving on it: it stops when uploads start and goes on
    later from where it was. When each pass ended is kept, so restarting rclonefox does not bring
    the next one sooner.
  - A folder whose items changed is announced to the file managers; Dolphin shows it at once.
  - Two settings under Preferences > General, and each mount can have its own in Mount options.
    Neither runs during the automatic pause on battery or metered connections. Google Drive,
    OneDrive and Dropbox, which report their changes, are not asked again; storage billed per
    listing (S3, B2, Google Cloud Storage, Azure Blob, Swift) gets a whole-mount pass only when the
    mount has its own interval for it.

### Changed
- Thunar's actions and the GNOME Files extension are rewritten when rclonefox starts if an update
  or a change of language left them behind, instead of waiting for Remove and Install by hand.
  Actions you took out of Thunar stay out.
- Mount options: OK no longer rewrites the service and restarts the mount (interrupting its
  uploads) when the file would stay exactly the same. A mount's own intervals and "start when I
  log in" are saved without a restart.

## 0.8.0 – 2026-12-25

### Added
- **Refresh folder** at the top of the file-manager menus, and the command `refresh`: reads a folder
  again from the remote, for files added or deleted elsewhere. Mounts keep folder listings for
  1000 hours, and most remotes (Nextcloud and other WebDAV servers, S3, SFTP…) do not report their
  changes, so until now those never showed up. The notification says what appeared and disappeared, and when a folder is no
  longer on the server; Dolphin lists the folder again by itself.
- File-manager menus (Dolphin, GNOME Files, Thunar) end with what the storage service offers for
  one selected item, under the service's name:
  - **Open in Nextcloud / Google Drive / OneDrive**: the item's page on the website.
  - **Copy internal link**: the address of that page, which opens only for people who already
    have access.
  - **Create public link…** now also on Google Drive, OneDrive, Dropbox, Box, pCloud and S3 (a
    signed link valid for 7 days), through rclone, after a confirmation.
  - **Share options…** for Nextcloud: list, create, change and remove public links (rights,
    password, expiry date, file drop) and shares with people and groups of the server.
- Commands `open-online`, `copy-link` and `share-options`.
- Nextcloud's rules for links are read from the server before anything is asked: a required
  password sends the menu entry to Share options… and cannot be unticked there; a default or
  maximum link life is said in the question, given as a date in the notification, and set (or
  capped) in Share options….
- Nextcloud's limit on new shares is explained ("Try again in a few minutes") instead of "status 429".

### Changed
- In Dolphin and GNOME Files the four upload-queue entries are greyed out when nothing under the
  selection is waiting to upload, which is most of the time. They stay available while rclonefox
  is not running, as the queue is then unknown.
- New mounts keep folder listings for 5 minutes (rclone's default) instead of 1000 hours, except on
  Google Drive, OneDrive and Dropbox, which announce their changes to rclone. On the others
  (Nextcloud and other WebDAV servers, S3, B2, SFTP, FTP, SMB, pCloud and Box) files added or deleted elsewhere never showed. Existing mounts keep their flags.
- Messages with a link are whole sentences in every language ("Internal link copied to the
  clipboard: …"), and the public link of Dropbox, Box, pCloud, OneDrive and Google Drive is no
  longer called "new" when the service may have given back an existing one.
- `overlay.json` lists, for each mount, its service and the actions offered with their menu text;
  the Dolphin plugin and the GNOME Files extension build those entries from it. State written by an
  earlier version still gives the Nextcloud public link.

### Fixed
- Dolphin plugins installed by a distribution package are found in Qt's own plugin folder, not
  only in `/usr/lib/qt6/plugins` (Arch). On Fedora and openSUSE (`/usr/lib64`) and Debian
  (multiarch folder), rclonefox took them for missing and offered to build them again.
- On Wayland, links from the file-manager menu (**Copy internal link**, **Create public link…**)
  were said to be copied but never reached the clipboard: KWin refuses the copy to a program the
  user has not just clicked in, and the rclonefox window in the tray is one. They are now copied by
  `wl-copy` (wl-clipboard), which needs no window, and read back before the notification says
  "copied". Without wl-clipboard the link is shown, and no longer claimed to be copied.

## 0.7.0 – 2026-12-17

First public release.

### Added
- "Add storage account" assistant: Nextcloud; OneDrive, Google Drive, Dropbox, pCloud and Box
  (sign-in in the browser); Amazon S3, Backblaze B2, Cloudflare R2, Wasabi and other S3-compatible
  storage; SFTP, WebDAV, SMB and FTP. The connection can be tested before anything is saved.
- SFTP: the server's key fingerprint is shown for confirmation before a password is sent, and the
  mount then refuses any other server under that name.
- Interface in French, Spanish, German, Brazilian Portuguese, Italian and Simplified Chinese.
- Flatpak build, which runs rclone and the mount services on the host.
- Compact panel from the tray icon, header cards, Problems tab, empty-state pages.
- Unit tests (`python3 -m unittest discover -s tests -t .`) and a catalogue checker for translators.

### Changed
- Free up local space confirms files with the storage several folders at a time and with one
  request per folder instead of two; it shows its progress, can be cancelled, and reports what it did.
- Free up local space now asks what to do with cached copies the storage no longer has (deleted,
  renamed or moved there) instead of silently keeping them. The question says how many were
  probably renamed, how many are in a folder that is gone and how many were deleted or moved, and
  that none of them is an upload that failed.
- Free up local space recognises files renamed on the storage by their checksum: a cached copy
  whose content is in the same folder under another name is removed as confirmed, without asking.
- Free up local space stays available when all mounts are shown, and asks which mount to free.
- Free up local space waits for a mount it restarted to be mounted again before reporting, and
  says so when the storage has not answered yet.
- New mounts put their remote-control socket in `$XDG_RUNTIME_DIR/rclonefox/`. Existing mounts
  keep working where they are.
- The application ID is `io.github.bluefoxconsultant.rclonefox` (desktop file, icon). The command
  is still `rclonefox`.
- Python 3.11 or newer is required.
- Mount services use `fusermount3` when present and take the path of rclone's configuration from
  rclone itself.

### Fixed
- A file saved again while it was uploading was shown as an upload error that could not be dismissed.
- Dismissing an error is remembered across restarts of rclonefox.
- Pause and resume give each mount its earlier speed limit back.
- A mount that restarts quickly, or misses a single poll, is no longer reported as not responding.
- Closing the window on a desktop without a tray now ends the program.
- A session language rclonefox does not have now gives English rather than the next language found.
- Editing a mount whose remote folder contains `%` or `$` keeps the name intact.
