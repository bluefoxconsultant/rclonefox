# Roadmap: closing the gap with OneDrive on Windows

## Where rclonefox already matches

| OneDrive | rclonefox |
|---|---|
| Tray icon with sync state | Yes: uploading, synced, paused, errors, stalled, offline |
| Pause syncing, bandwidth limit | Yes (pause is a 1 B/s limit), also for 1, 8 or 24 hours |
| Free up space | Yes, with confirmation against the remote |
| Always keep on this device | Yes, as far as rclone allows (see the user guide) |
| Status icons on files | Yes, Dolphin plugin |
| Recent activity | Yes |
| Start at sign-in | Yes |
| Explorer context menu | Dolphin menu |
| Upload problems surfaced | Notifications, cache check, Problems tab |
| Conflict copies | Yes, "Keep both" |
| Share a link | Yes: Nextcloud, Google Drive, OneDrive, Dropbox, Box, pCloud, S3 |
| View online, copy link | Yes: Nextcloud, Google Drive, OneDrive |
| Manage access | Yes, for Nextcloud: password, expiry, edit rights, people and groups |
| Storage quota | Yes |
| Pause on metered network or battery | Yes, and a slower limit during set hours |

## Done

Upload queue with reordering, holds and priority rules; speed limit and pause; status emblems and a
mount-only right-click menu in Dolphin; menus in Thunar and GNOME Files; the activity list; the
Problems tab; settings that survive mount restarts; "keep on this device"; download progress;
remote storage figures; conflict detection with "keep both"; automatic pause on metered networks
and battery; Nextcloud share links and share options; opening items on the service's website and
copying their internal link (Nextcloud, Google Drive, OneDrive); public links through rclone;
reading folders again from the server, by hand and by itself (a folder opened in Dolphin at once,
folders in use, whole mount when idle); a pause for a while and a limit during set hours; "Upload
everything now" with a notice once all is on the server; the storage account assistant (Nextcloud, browser sign-in
services, S3 family, SFTP, WebDAV, SMB, FTP); seven languages; the compact tray panel; an Arch
package; a Flatpak build; unit tests and CI.

## Still open

1. **Native review of the translations.** Spanish, German, Brazilian Portuguese, Italian and
   Simplified Chinese were translated by machine.
2. **Try the less-travelled paths for real**: browser sign-in for OneDrive, Google Drive, Dropbox,
   pCloud and Box end to end; real Amazon S3, B2, R2 and Wasabi accounts; SMB; the Thunar and GNOME
   Files menus; GNOME, Xfce and other desktops.
3. **Conflicts before the upload starts.** The check runs when a file enters the queue; with a short
   write-back delay rclone can upload first. A longer `--vfs-write-back`, or holding every changed
   file until it is checked, would close that gap at the cost of slower uploads.
4. **Share options on other services**: built for Nextcloud; Google Drive, OneDrive and the others
   still only make a public link, managed on their website. OneDrive accounts with a `tenant_url`
   cannot open items on the website yet.
5. **Real pinning** still depends on rclone gaining a way to protect cache entries.
6. **More services in the assistant**: Mega, Proton Drive, and rclone's encryption layer (crypt).
7. **Queue actions from file managers are not remembered** across a mount restart, unlike the same
   actions in the window.
8. **Packaging**: an AUR entry. Arch, Debian, Ubuntu and Fedora packages are in the Blue Fox
   package repository (see the README).
9. **File-manager integration for the Flatpak**, which would need a small helper installed on the
   host.
10. **A warning before logging out on KDE Plasma** while files upload. GNOME shows one; Plasma's
    portal does not act on the request yet (KDE bug 496282), and a systemd lock would leave a black
    screen at shutdown there (KDE bug 469801).

## Authentik and Nextcloud

- **WebDAV: built.** When Nextcloud signs users in through Authentik (OIDC or SAML), WebDAV clients
  cannot use the SSO password. They use a Nextcloud *app password*. Nextcloud's Login Flow v2 issues
  one after a normal browser sign-in, Authentik included: rclonefox POSTs to
  `/index.php/login/v2`, opens the returned URL, polls until the user has signed in, and receives the
  server, login name and app password. It then asks Nextcloud for the account's internal id (with
  single sign-on this often differs from the login name) and saves a WebDAV remote pointing at
  `…/remote.php/dav/files/ID`. No Authentik-specific code is needed, and it works for any identity
  provider. 
- **SFTP: not through Nextcloud.** Nextcloud does not serve SFTP; an SFTP remote talks to the
  server's SSH daemon. Authentik only comes into it if that server takes its users from Authentik
  (for example through the LDAP outpost), and then it is an ordinary rclone SFTP remote with a
  password or key.
