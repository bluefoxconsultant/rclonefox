# Accounts and mounts

Two words are used on this page:

- An **account** (rclone calls it a *remote*) is the saved description of a storage: which
  service, which server, which credentials. It lives in rclone's configuration file (the command
  `rclone config file` shows where that is; usually `~/.config/rclone/rclone.conf`).
- A **mount** makes an account appear as a folder on this computer. It is a systemd user service
  (see [Getting started](getting-started.md#what-a-mount-is-here)).

The **Mount** menu has three ways to get a mount:

| Entry | Use it when |
| --- | --- |
| **Add storage account…** | You want to connect a service for the first time: OneDrive, Google Drive, S3, SFTP and so on. |
| **Add Nextcloud account…** | The storage is a Nextcloud server. |
| **New mount…** | The account already exists in your rclone configuration and only needs a mount. |

## The "Add storage account" wizard

**Mount > Add storage account…** opens a wizard titled **Add a storage account**, with three
pages. The bottom of the window shows "Step 1 of 3" and the buttons **Back**, **Next** and
**Cancel**.

### Step 1: choose the service

![Choosing the service](../screenshots/wizard-services.png)

The page asks "Where are the files you want as a folder on this computer?" and lists the services
in four groups:

| Group | Services |
| --- | --- |
| **Nextcloud** | Nextcloud |
| **Sign in with the browser** | Microsoft OneDrive, Google Drive, Dropbox, pCloud, Box |
| **Access keys** | Amazon S3, Backblaze B2, Cloudflare R2, Wasabi, Other S3-compatible storage (MinIO, Ceph…) |
| **Your own server** | SFTP (SSH), WebDAV, Windows share (SMB), FTP |

Select a service and press **Next**, or double-click it.

Choosing **Nextcloud** closes the wizard and opens the Nextcloud sign-in, described
[below](#nextcloud-sign-in).

### Step 2: enter the details

![Entering the details](../screenshots/wizard-details.png)

Every service asks for **Name for this account:**. A free name is proposed (for example
`OneDrive`, then `OneDrive2`). The name becomes the name of the mount and of its folder,
`~/rclone_mounts/<Name>`. Use letters, digits and `. _ - + @`, without spaces, starting with a
letter, a digit or `_`. A name already used by an account or a mount service is refused.

The other fields depend on the service.

#### Sign in with the browser

Microsoft OneDrive, Google Drive, Dropbox, pCloud and Box ask for nothing but the name.

1. Press **Sign in with browser**.
2. rclone opens the service's sign-in page in your browser. Sign in there and grant access.
3. The wizard continues by itself to step 3.

If no page opens, press **Copy sign-in link** and paste the link into your browser.

Things to know:

- Where the service asks further questions (for example which OneDrive library), rclone's default
  answer is used. For anything else, set the account up with `rclone config` and then use
  **New mount…**.
- **The account is saved as soon as the sign-in succeeds**, before you press **Finish**. From
  that point **Back** is disabled; cancelling the wizard leaves the account in rclone's
  configuration.
- If the sign-in does not finish, the page says so with rclone's last lines, and you can try
  again.

#### Access keys

| Service | Fields | Notes |
| --- | --- | --- |
| **Amazon S3** | **Access key ID:**, **Secret access key:**, **Region:** (starts as `us-east-1`) | |
| **Backblaze B2** | **Key ID:**, **Application key:** | |
| **Cloudflare R2** | **Account ID:**, **Access key ID:**, **Secret access key:** | The address of the storage is built from the account ID. With a token limited to one bucket, enter that bucket on the next page. |
| **Wasabi** | **Access key ID:**, **Secret access key:**, **Endpoint:** (starts as `s3.wasabisys.com`; for another region, for example `s3.eu-central-1.wasabisys.com`) | |
| **Other S3-compatible storage (MinIO, Ceph…)** | **Endpoint:** (for example `https://minio.example.org:9000`), **Access key ID:**, **Secret access key:**, **Region:** (optional) | |

#### Your own server

| Service | Fields | Notes |
| --- | --- | --- |
| **SFTP (SSH)** | **Server:** (for example `nas.example.org`), **Port:** (22), **User name:**, **Password:** (optional), **Or private key file:** (optional, with **Browse…**; for example `~/.ssh/id_ed25519`) | Leave password and key empty to use the keys held by your SSH agent. See the [server-identity check](#sftp-checking-which-server-answers). |
| **WebDAV** | **Address:** (for example `https://example.org/remote.php/dav/files/alex`), **Server software:** (Other, Nextcloud, ownCloud, SharePoint, Fastmail), **User name:**, **Password:** | See the [https rule](#the-https-rule). |
| **Windows share (SMB)** | **Server:**, **User name:**, **Password:** (optional), **Domain:** (optional, for example `WORKGROUP`) | The share is asked on the next page and is required. |
| **FTP** | **Server:**, **Port:** (21), **User name:**, **Password:**, **Encrypt the connection (FTP over TLS)** (ticked) | Without encryption, FTP sends the password and the files in the clear. |

A field left empty that is needed is reported as "Fill in: …". A port must be a number.

#### Test the connection

For the key and server services, **Test the connection** tries the details without saving
anything: rclone is asked to list the top of the storage, with the details passed in its
environment and no configuration file touched.

| Result | Meaning |
| --- | --- |
| "The storage answered. These details work." | Go on. |
| "It did not work: …" | rclone's message follows. Correct the details and test again. |
| "The storage did not answer within 40 seconds." | Wrong address, or the server is unreachable. |
| "The storage refused to list the buckets. …" | See bucket-limited keys, next. |

The test is optional. Changing any field clears the result.

#### Bucket-limited keys

Access keys can be limited to a single bucket. Such keys are not allowed to list all buckets, so
the test, which does exactly that, is refused. Wrong keys are refused the same way, and the
storage does not say which it is. The wizard therefore says:

> The storage refused to list the buckets. Wrong keys do this, and so do keys limited to one
> bucket: with such keys, go on and enter the bucket on the next page.

If your keys are limited to one bucket, press **Next** and type the bucket's name in
**Bucket (empty: all buckets):** on the last page. If the keys are wrong after all, the mount
will show errors instead of files.

#### SFTP: checking which server answers

By itself, rclone accepts whatever server answers at the address, which would let another
machine on the network receive your password. The wizard does not allow that. When you press
**Test the connection** or **Next** for an SFTP account:

1. If the server is already in your own `~/.ssh/known_hosts` (you have connected to it with `ssh`
   before), that file is used and nothing is asked. rclonefox does not read the file itself: it
   asks OpenSSH's `ssh-keygen -F` whether the server is in it. In the Flatpak build, `ssh-keygen`
   runs on the host, so your own file is found there as well.
2. If it is in rclonefox's own list, `known_hosts` in rclonefox's settings folder
   (`~/.config/rclonefox/known_hosts` in a native install), the same.
3. Otherwise rclonefox asks the server for its keys and shows their fingerprints, before anything
   else is sent:

   > This computer has not connected to nas.example.org before. The server identifies itself
   > with:
   >
   > ED25519  SHA256:…
   >
   > If you can, compare this with the fingerprint its administrator gives you. Continue only if
   > it matches, or if you trust the network you are on.

   Press **Trust this server** to accept, or **Cancel**. After **Cancel** the wizard says
   "Nothing was sent to the server."

Accepted keys are added to rclonefox's own `known_hosts`. The account is saved with the file the
server was found in (your own `known_hosts` or rclonefox's) as its list of known servers, so from
then on the mount refuses any other server that answers under the same name.

If a server's key changes legitimately (it was reinstalled), the mount will refuse it. Remove the
server's lines from rclonefox's `known_hosts`, or update your `~/.ssh/known_hosts`, and add the
account again.

The question, and any error on this page, appears in a box titled **Add a storage account**.

This check needs the OpenSSH tools `ssh-keygen` and `ssh-keyscan`. Without them an SFTP account
cannot be added from the wizard.

#### The https rule

A WebDAV password or an S3 key sent over plain `http://` can be read by anyone on the network
path. The wizard refuses such addresses, except on your own network.

- A **WebDAV** address must start with `https://` or `http://`.
- An **S3 endpoint** may be given without a scheme; it is then used over https.
- `http://` is accepted only for an address that is local: `localhost`, a private, loopback or
  link-local IP address (such as `192.168.1.20`), a name without a dot (`nas`), or a name ending
  in `.local`, `.lan`, `.home`, `.home.arpa` or `.internal`.
- For anything else: "The address must start with https:// so the password is not sent in the
  clear."

The Nextcloud sign-in is stricter: it accepts `http://` only for `localhost`.

### Step 3: choose what to mount

![Choosing what to mount](../screenshots/wizard-mount.png)

The page is titled with the account name, "**Work** as a folder on this computer".

| Field | Meaning |
| --- | --- |
| **Mount it in ~/rclone_mounts/Work now** | Ticked: the mount is created and started when you press **Finish**. Unticked: only the account is saved; create the mount later with **Mount > New mount…**. |
| The folder box | Which part of the storage to mount. Its label depends on the service (see below). |
| **Local cache limit:** | How much disk space the local copies of this storage's files may take, from 1 to 4,000 GiB. Starts at 50 GiB. Files are downloaded when opened and removed again, oldest first, when the limit is reached. |
| **Start this mount when I log in** | Ticked: the service is enabled and starts with your session. Unticked: it is started now only. |

The folder box:

| Service | Label | Empty means |
| --- | --- | --- |
| Browser services | **Folder to mount (empty: everything):** | The whole storage. |
| S3, B2, R2, Wasabi, other S3 | **Bucket (empty: all buckets):** | All buckets, each as a folder. You can also type `bucket/folder`. |
| SFTP | **Folder on the server (empty: your home folder):** | Your home folder. A path starting with `/` is taken from the root of the server; without it, from your home folder. |
| WebDAV, FTP | **Folder on the server (empty: everything):** | Everything the account can see. |
| SMB | **Share, and folder inside it if wanted:** | Not allowed: a share is required, for example `documents` or `documents/2026`. |

Press **Finish**. For the key and server services, **nothing is saved before this moment**: the
account is written to rclone's configuration and the mount is created now.

If the account is saved but the mount cannot be started, the page says why. The account stays;
press **Finish** again to close, and try **Mount > New mount…** once the cause is fixed.

The new mount appears in the sidebar within a few seconds.

## Nextcloud sign-in

**Mount > Add Nextcloud account…** signs in through the server's own web page (Nextcloud's
"Login Flow v2"). You never type your Nextcloud password into rclonefox.

1. Type the **Server address:**, for example `cloud.example.org`. `https://` is added if you
   leave it out. You can also paste the address of the login page or of the files folder; the
   extra parts are removed.
2. Keep or change the **Name for this account:** (`Nextcloud` is proposed).
3. Leave **Mount it in ~/rclone_mounts now and at every login** ticked to get the folder straight
   away.
4. Press **Sign in with browser**.
5. Your browser opens the server's sign-in page. Sign in the way you always do, then grant access
   to the device.
6. The window continues by itself: "Signed in. Saving the account…", then
   "Account saved. Starting the mount…", and closes.

Because the sign-in happens on the server's own page, it works with **two-factor authentication**
and with **single sign-on** (Authentik and others).

What rclonefox receives is an **app password**: a password made by Nextcloud for this device
only. It is saved as an rclone WebDAV account pointing at your files on the server.

- To withdraw access, open Nextcloud in a browser and go to **Settings > Security**, under devices
  and sessions. The entry is named "rclonefox" followed by the computer's name. Revoking it does
  not affect your main password or other devices.
- The sign-in link is valid for 20 minutes. If the browser did not open, press
  **Copy sign-in link** and paste it into a browser.
- **Cancel** stops the sign-in. While the account is being saved, Cancel waits until that is
  done.

Messages you may see:

| Message | Meaning |
| --- | --- |
| "… did not answer like a Nextcloud server (status …). Check the address." | The address is not a Nextcloud server, or is not its base address. |
| "Could not reach the server: …" | Network or name problem. |
| "The server sent the request on to …, so it was not continued. If that is the right server, use its address instead." | The server redirects to another host. rclonefox does not follow that, so that your sign-in cannot be sent elsewhere. |
| "The address must start with https:// so the password is not sent in the clear." | Plain http is accepted only for `localhost`. |
| "The sign-in was not finished within 20 minutes. Start it again." | The link expired. |
| "The account … was saved, but the mount could not be started: …" | The account exists. Try **Mount > New mount…**. |

A Nextcloud mount also gets **Open in Nextcloud**, **Copy internal link**, **Create public link…**
and **Share options…** in the file manager menu. See
[File managers](file-managers.md#actions-of-the-storage-service).

## "New mount…" for an account that already exists

Use this for accounts you made with `rclone config`, or saved in the wizard without mounting.

1. Choose **Mount > New mount…**.
2. **Remote:** pick the account. Only accounts that have no mount service yet are listed, each
   with its type in brackets.
3. **Folder:** optionally a folder on the remote to mount instead of everything.
4. **Mounted at:** shows where the folder will be, `~/rclone_mounts/<Name>`.
5. **Options:** the rclone flags, one per line, filled in with rclonefox's defaults. Change them
   only if you know what they do.
6. **Start this mount when I log in** is ticked.
7. Press **Create**. The mount starts at once; the note in the window says so: "One rclone flag
   per line. The mount starts as soon as you press Create."

A backslash cannot be used in the folder.

If every account already has a mount, rclonefox says so. If rclone's configuration is protected
by a password, the list of accounts cannot be read and rclonefox reports rclone's error.

About the service rclonefox writes:

- It carries a condition on rclone's configuration file: systemd does not start the mount while
  that file is missing. The path is the one `rclone config file` reports when the mount is
  created. If rclone's answer cannot be used (no path, a file that does not exist, or a path with
  spaces, quotes or a backslash), the condition is left out.
- It unmounts the folder with `fusermount3` when it stops, or with `fusermount` on a system that
  does not have `fusermount3`.
- systemd starts it again after ten seconds if rclone fails.

The whole file is described in [Mount services](../reference/mount-units.md).

### The default options

| Flag | Effect |
| --- | --- |
| `--vfs-cache-mode full` | Files are read and written through the local cache. The upload queue exists only in this mode. |
| `--vfs-cache-max-size 50G` | The cache limit. The wizard writes the value you chose in step 3. |
| `--vfs-cache-max-age 1000h` | A cached file is removed once it has not been opened for 1000 hours. |
| `--vfs-write-back 10s` | A changed file is uploaded 10 seconds after it is closed. |
| `--dir-cache-time 1000h` | Folder listings are remembered for 1000 hours. Changes made through the mount show at once. Google Drive, OneDrive and Dropbox announce changes made elsewhere; for the others (Nextcloud and other WebDAV servers, S3, B2, SFTP, FTP, SMB, pCloud and Box), it is `--dir-cache-time 5m`, so a change made elsewhere shows within five minutes. Right-click > **Refresh folder** shows it at once. |
| `--attr-timeout 1m` | The kernel remembers file attributes (size, date) for one minute. |
| `--vfs-fast-fingerprint` | To see whether a file changed on the remote, rclone compares only the attributes that are quick to get there, and skips those that are slow (a checksum on some remotes, the date on others). |
| `--no-modtime` | The mount does not read or write modification times on the remote. |
| `--no-checksum` | Transfers are not verified with a checksum. |
| `--buffer-size 8M` | Memory used per open file for reading ahead. |
| `--vfs-read-ahead 0` | No extra read-ahead on disk beyond the buffer. |
| `--vfs-read-chunk-size 4M` | Files are downloaded in pieces, starting at 4 MiB. |
| `--vfs-disk-space-total-size 1P` | The size the mount reports to programs that ask how big the disk is, when the remote does not say. |
| `--low-level-retries 20` | A failed request is tried up to 20 times. |
| `--umask 077` | Files in the mount are accessible to you only. |
| `--daemon-timeout=5m` | How long the kernel waits for rclone to answer. |
| `--allow-non-empty` | The mount is allowed on a folder that is not empty. |
| `--rc`, `--rc-addr unix://%t/rclonefox/rclone-<name>.sock`, `--rc-no-auth` | The remote control rclonefox talks to, on a socket in a folder only you can open. |
| `--sftp-idle-timeout 5m` | SFTP accounts only: idle connections are closed after five minutes. |

What each flag does in detail is in rclone's own documentation (`rclone mount --help`).

## Mount options

**Mount > Mount options…** edits the selected mount. The window shows:

| Field | Meaning |
| --- | --- |
| **Service:** | The systemd unit, for example `rclone-work.service`. |
| **Mounted at:** | The folder. It cannot be changed here. |
| **Remote path:** | What is mounted: `Work:` for everything, `Work:Projects` for a folder. It must contain a colon and no backslash. It is shown, and saved, as you type it; see below for `%` and `$`. |
| **Options:** | One rclone flag per line. |
| **Start this mount when I log in** | Enables or disables the service. |
| **Its own intervals for reading folders again from the server** | Unticked, the mount follows the [preferences](preferences.md#reading-folders-again-from-the-server). Ticked, its own **Folders in use, every:** and **Whole mount, when it is idle, every:** (0 is **Never**). Saved as soon as you press **OK**, without restarting the mount. |
| **Restart the mount now to apply the changes** | Ticked by default. Unticked, the changes apply at the next restart. When saving would leave the service file exactly as it is, nothing is written and the mount is not restarted; to apply options saved earlier without a restart, use **Mount > Restart mount**. |

Rules for the options:

- Each line must start with a flag, such as `--buffer-size 16M`. Empty lines and lines starting
  with `#` are dropped.
- Quotes must be balanced.
- If you remove `--rc` or `--rc-addr`, rclonefox warns that the mount will no longer appear in it,
  and asks whether to save anyway.

**`%` and `$` in the remote path.** systemd gives these two characters a meaning of its own in a
service file, so a folder named `50% done` or `$archive` has to be written there as `50%% done`
or `$$archive`. rclonefox does this for you: type the folder's real name, and the doubling is
done when the file is written and undone when it is shown. The one exception is a service file
you wrote by hand that uses systemd's own codes in the remote path (for example `%h` for your
home folder). rclonefox then shows the path exactly as it is in the file and saves it exactly as
you leave it.

When you press OK, the service file is rewritten. The previous file is kept next to it with the
ending `.service.bak`. Only the command line changes, with the line that clears the old socket
before a start; anything else you may have added to the unit by hand is preserved.

Restarting interrupts uploads in progress; queued files are kept.

**To change the cache limit**, edit the `--vfs-cache-max-size` line. See
[Cache and local space](cache-and-space.md#the-cache-limit).

## Restart mount

**Mount > Restart mount** restarts the selected mount's service after asking for confirmation.

What a restart does:

- Queued files stay in the cache and are queued again afterwards.
- Uploads in progress start over.
- Holds, custom order and the speed limit are lost in rclone; rclonefox puts them back a few
  seconds later (see
  [what is remembered](upload-queue.md#what-is-remembered-across-a-mount-restart)).
- Programs with files open on the mount lose access to them. Save and close first.

No "not responding" alarm is raised for the restart.

A restart is the usual remedy for a mount that is stalled for no visible reason, or when a cache
check keeps listing files that are not queued.

## Remove mount

**Mount > Remove mount…** removes the selected mount's service after asking for confirmation.

| Removed | Kept |
| --- | --- |
| The mount is stopped and unmounted. | The files on the remote. |
| The service no longer starts at login. | The account in rclone's configuration, with its credentials. |
| The service file `rclone-<name>.service` is deleted. | The local cache, including **files not yet uploaded**. |
| | The (now empty) folder `~/rclone_mounts/<Name>`. |
| | A `.service.bak` copy, if you had edited the options. |
| | Priority rules and "keep on this device" entries for that mount. |

If files are still waiting to upload, the confirmation says how many. They stay in the local
cache and **only upload if you create the mount again** for the same account
(**Mount > New mount…**). Let the queue empty before removing a mount if you can.

To remove the account itself, use `rclone config delete <Name>` in a terminal. To recover the
disk space, delete the mount's folders under `~/.cache/rclone/vfs/` and
`~/.cache/rclone/vfsMeta/` — only after making sure nothing in them is still waiting to upload.

## Where passwords are stored

rclonefox keeps no passwords of its own. Everything is in rclone's configuration file, usually
`~/.config/rclone/rclone.conf` (`rclone config file` prints the path).

- **Passwords** (SFTP, WebDAV, SMB, FTP, the Nextcloud app password) are stored *obscured*. This
  is not encryption: obscuring only keeps the password from being read at a glance. Anyone who
  can read the file can recover it.
- **Access keys** (S3, B2, R2, Wasabi) are stored as they are.
- **Browser services** store the access token the service handed out, not your password.

How the details get there:

- A password is never put on a command line, where other users of the machine could see it in the
  process list. It is handed to rclone through the remote-control socket of a running mount, or
  through a short-lived rclone started for the purpose on a private socket.
- **Test the connection** passes the details to rclone in its environment and touches no file.

What follows from this:

- Protect your home folder and your backups of it accordingly. Disk encryption protects the file
  when the computer is off.
- rclone can encrypt its configuration file with a password (`rclone config`, "Set configuration
  password"). rclonefox and the mount services cannot type that password for you, so mounts made
  here do not work with an encrypted configuration unless you arrange for rclone to obtain the
  password by itself.
- The remote control of a mount has no password of its own. On a socket in your runtime folder,
  which is what rclonefox sets up, only your own programs can reach it. On a port
  (`--rc-addr 127.0.0.1:5572`), every program and every user of the machine can, and remote
  control can read the rclone configuration with its stored passwords. Prefer the socket.
