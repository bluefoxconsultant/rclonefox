# The Flatpak version

rclonefox as a Flatpak is the same program in a sandbox. Because the mounts are services of your
session, outside any sandbox, the Flatpak is a remote control: it runs `rclone`, `systemctl --user`
and `journalctl --user` **on your system**, not inside itself.

## Installing it

rclonefox is not on Flathub. Each release on the
[releases page](https://github.com/bluefoxconsultant/rclonefox/releases) carries a bundle:

```sh
flatpak install --user rclonefox-0.7.0.flatpak
flatpak run io.github.bluefoxconsultant.rclonefox
```

The bundle names Flathub as the place to get its runtime (KDE Platform 6.11) from, so the Flathub
remote must be set up. A bundle does not update itself: install the next release's bundle over it.
You can also [build it yourself](#building-it-yourself).

## What you need on your system

- **rclone 1.68 or newer** and FUSE 3, installed the ordinary way. The Flatpak does not contain rclone.
- OpenSSH (`ssh-keygen`, `ssh-keyscan`) if you add SFTP accounts; `openssl` for Nextcloud public links.

If rclone is missing, rclonefox says so when it starts.

## What it can reach

| Permission | What it is for |
|---|---|
| Run programs on the host (`org.freedesktop.Flatpak`) | `rclone`, `systemctl --user`, `journalctl --user`, `ssh-keygen`, `ssh-keyscan`, `openssl`, `fusermount3`, and `sh` and `find` as helpers for those. Nothing else is run. |
| `$XDG_RUNTIME_DIR/rclonefox/` | the mounts' remote-control sockets |
| `~/.config/systemd/` | the mount services it writes, reads and removes |
| `~/.cache/rclone/` | rclone's local cache: checked for files not uploaded, emptied by Free up local space |
| `~/rclone_mounts/` | where the mounts appear |
| Network | Nextcloud sign-in and public links |
| Tray (`org.kde.StatusNotifierWatcher`) and notifications | the tray icon and its messages |

Be clear about what this means: a program allowed to run commands on the host is **not confined**
by the sandbox. The Flatpak is a convenient way to install and update rclonefox, not a security
boundary around it. See [security.md](security.md).

## What is different from the ordinary install

- **No file-manager integration.** Dolphin, Thunar and GNOME Files cannot load anything from a
  Flatpak, so there are no emblems and no right-click menu. The File managers tab of Preferences
  is switched off. Use the ordinary install if you want them. The sandbox most likely also keeps
  out Dolphin's announcement of the folders it opens, so those are read again from the server at
  the usual interval rather than at once (not verified).
- **Only mounts with their socket in `$XDG_RUNTIME_DIR/rclonefox/` can be reached.** Mounts made
  by rclonefox 0.7 or newer are there already. For an older mount, or one you wrote by hand, open
  Mount > Mount options… and change the remote-control line to
  `--rc-addr unix://%t/rclonefox/rclone-NAME.sock`, then restart the mount. Until then the mount
  shows as not responding, with this explanation.
- **Mounts outside `~/rclone_mounts`** work, but rclonefox cannot open their files itself: "Always
  keep on this device" and conflict handling need the mount folder to be inside `~/rclone_mounts`.
- **Start at login** is asked of the desktop (the Background portal) rather than written as an
  autostart file; your desktop may ask you to allow it. rclonefox cannot see the desktop's autostart folder from the sandbox, so the tick box in Preferences shows what was last asked for from the app; if you change it in your desktop's own settings, the box does not follow.
- **The settings** live in `~/.var/app/io.github.bluefoxconsultant.rclonefox/config/rclonefox/`
  instead of `~/.config/rclonefox/`. The two installs do not share settings, and should not run at
  the same time.
- **The command line** is `flatpak run io.github.bluefoxconsultant.rclonefox …`.

## Building it yourself

You need `flatpak-builder` (or the `org.flatpak.Builder` Flatpak) and the Flathub remote.

```sh
flatpak install flathub org.kde.Platform//6.11 org.kde.Sdk//6.11 com.riverbankcomputing.PyQt.BaseApp//6.11
flatpak-builder --user --install --force-clean build packaging/flatpak/io.github.bluefoxconsultant.rclonefox.yml
flatpak run io.github.bluefoxconsultant.rclonefox
```

With the Builder Flatpak, replace `flatpak-builder` by `flatpak run org.flatpak.Builder`.

## How it works inside

Everything that touches the host goes through one small module, `rclonefox/host.py`:

- commands are prefixed with `flatpak-spawn --host --watch-bus`;
- when a command needs secrets in its environment (testing an account before saving it), they are
  written to the command's standard input and exported there, never passed as `--env=` arguments,
  which other programs could read from the process list;
- the host's real `~/.config` and `~/.cache` are used for systemd units and rclone's cache
  (`HOST_XDG_CONFIG_HOME`, `HOST_XDG_CACHE_HOME`), since inside the sandbox the usual variables
  point at the app's private folders;
- sockets rclonefox creates for itself go in `$XDG_RUNTIME_DIR/app/<app id>/`, which the host
  sees at the same path.
