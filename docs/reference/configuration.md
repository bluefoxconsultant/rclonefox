# Configuration

rclonefox keeps its settings in one JSON file:

```
~/.config/rclonefox/config.json
```

(`$XDG_CONFIG_HOME/rclonefox/config.json` when `XDG_CONFIG_HOME` is set.) The folder is created
with mode 0700 and the file with mode 0600.

In the Flatpak build the file is in the app's own configuration folder instead,
`~/.var/app/io.github.bluefoxconsultant.rclonefox/config/rclonefox/config.json`; see
[Flatpak](../flatpak.md). Help > About rclonefox shows the path in use.

Most keys are set from Preferences, Queue > Priority rules and the file-manager menus. Two keys
have no control in the app and can only be set by editing the file: `endpoints` and
`poll_seconds`.

A missing file, or a missing key, means the default.

## Keys

### General

| Key | Type | Default | Meaning |
|---|---|---|---|
| `language` | string | `"auto"` | Interface language: `"auto"` follows the desktop session, otherwise a language code for which a catalogue exists (`"en"`, `"fr"`, `"es"`, `"de"`, `"pt"`, `"it"`, `"zh"`). Read once at start. See [Language](#language). |
| `poll_seconds` | number | `2` | Seconds to wait between two polls of each mount. Limited to 1–3600. Read when a mount's polling thread is created, so a change needs a restart of rclonefox. |
| `stall_minutes` | integer | `5` | Minutes without any upload progress before a mount is reported as stalled. Limited to 1–240. |
| `scan_on_launch` | boolean | `true` | Run the cache check for each mount once it first answers. |
| `scan_every_minutes` | integer | `30` | Repeat the cache check this often. `0` turns the repeat off. Limited to 0–1440. |
| `pause_on_metered` | boolean | `false` | Pause uploads while NetworkManager reports the connection as metered. |
| `pause_on_battery` | boolean | `false` | Pause uploads while UPower reports the machine is on battery. |
| `check_conflicts` | boolean | `true` | When a file enters the queue, compare it with the remote and hold it if the remote copy changed in the meantime. |
| `refresh_minutes` | integer | `5` | Read the folders in use again from the server this often. `0` turns it off. Limited to 0–1440. See [Reading folders again](../user-guide/preferences.md#reading-folders-again-from-the-server). |
| `sweep_hours` | integer | `6` | Read every folder of each mount again, while the mount is idle, this often. `0` turns it off. Limited to 0–168. Not applied to storage billed per request (S3, B2, Google Cloud Storage, Azure Blob, Swift): only a mount's own `sweep_hours` in `mount_refresh` turns it on there. When each mount's last pass ended is kept in `~/.local/share/rclonefox/whole-mount-passes.json`. |
| `mount_refresh` | object | `{}` | A mount's own intervals: mount name → `{"refresh_minutes": …, "sweep_hours": …}`. A key left out follows the setting above. |
| `upload_schedule` | object | see below | A speed limit during set hours: `{"on": false, "from": "08:00", "to": "18:00", "rate": "1M", "weekdays": false}`. `from` and `to` are times of day (`to` before `from` runs past midnight); `rate` is an rclone limit of at least 1k (`500k`, `2.5M`); `weekdays` keeps only the periods that start Monday to Friday. See [Slower during set hours](../user-guide/upload-queue.md#slower-during-set-hours). |
| `pause_until` | object | `{}` | Written by **Pause all uploads for** in the tray menu: `{"until": <Unix time>, "mounts": [names it paused]}`. Emptied when the pause ends; the Preferences dialog leaves it alone. |
| `endpoints` | list of objects | `[]` | Remote-control servers that are not found from systemd units. See [Endpoints](#endpoints). |
| `rules` | list of objects | `[]` | Priority rules. See [Rules](#rules). |
| `pins` | list of objects | `[]` | Files and folders marked "always keep on this device". See [Pins](#pins). |
| `tray` | object | see below | Tray icon settings. See [Tray](#tray). |

### Tray

Keys inside the `tray` object:

| Key | Type | Default | Meaning |
|---|---|---|---|
| `icon` | string | `""` | Path of an SVG or PNG file to use as artwork instead of the built-in icon. `~` is expanded. Empty, or a file that cannot be read, means the built-in icon. |
| `animate` | boolean | `true` | While uploading, rotate the fill colours of the artwork's shapes among themselves. Only has an effect on SVG artwork with at least two differently coloured shapes. |
| `vivid` | boolean | `false` | Also use gradients that are defined in the SVG but not used by any shape. Only with `animate`. |
| `click` | string | `"panel"` | What a click on the tray icon opens: `"panel"` (the compact panel) or `"window"` (the full window). A middle click always opens the window. |
| `badge` | string | `"count"` | Badge shown while uploading: `"count"` (files waiting), `"size"` (amount left to upload) or `"none"`. |
| `synced_check` | boolean | `true` | Show a tick badge when everything is uploaded. |
| `gray_when_synced` | boolean | `true` | Draw the icon in gray when everything is uploaded or uploads are paused. |
| `opacity` | integer | `100` | Opacity of the icon, in percent, when everything is uploaded or uploads are paused. Values outside 10–100 are brought into that range. |
| `colors` | object | `{}` | Badge colour per state, as `"#AARRGGBB"`. Only states that differ from the default need an entry. |

States and their default colours for `colors`:

| State | Meaning | Default |
|---|---|---|
| `idle` | Everything is uploaded | `#ff27ae60` |
| `active` | Uploading | `#ff3daee9` |
| `paused` | Paused | `#ff7f8c8d` |
| `errors` | Recent errors | `#ffc9a100` |
| `stalled` | Stalled | `#fff67400` |
| `down` | Not responding | `#ffda4453` |

The same colours are used for the state dots in the mount list. An entry that is not a valid
colour is ignored.

### Endpoints

Mounts are normally found from systemd user units ([Mount units](mount-units.md#how-mounts-are-discovered)).
`endpoints` adds remote-control servers that are not: an rclone started by hand, by another service
manager, or by a unit rclonefox cannot parse.

Each entry is an object:

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Name shown in the mount list. Must be a non-empty string. |
| `url` | yes | Address of the remote control. Accepted forms: `unix:///path/to/socket`, an absolute socket path (`/path/to/socket`), `http://host:port`, `host:port`, or `:port` (meaning `127.0.0.1`). |
| `mountpoint` | no | Local folder where the remote is mounted. Needed for everything that works on local paths: the command-line actions, the file-manager menus and emblems, Open folder, "always keep on this device". |
| `source` | no | What is mounted, as rclone writes it: `Remote:` or `Remote:folder`. Needed for the remote storage figures, conflict checks, Free up local space and public links. |
| `unit` | no | Name of the systemd user unit that runs this rclone, for example `rclone-work.service`. Enables Restart mount, the per-file error list in the Problems tab (read from the unit's journal), and stopping the mount during Free up local space. Mount options and Remove mount also become available and work on the file of that name in `~/.config/systemd/user/`. |
| `user`, `password` | no | Credentials for a remote control that uses HTTP basic authentication (`--rc-user`, `--rc-pass`). |

Entries that are not objects, or that lack `name` or `url`, are skipped. An endpoint with the same
address as a discovered unit replaces it.

Prefer a socket address. A remote control on a TCP port can be reached by every program and user
on the machine; see [Security](../security.md#trust-boundaries).

```json
{
  "endpoints": [
    {
      "name": "Archive",
      "url": "unix:///run/user/1000/rclonefox/rclone-archive.sock",
      "mountpoint": "/home/alex/archive",
      "source": "Archive:"
    }
  ]
}
```

The mount list is built when rclonefox starts, so a change to `endpoints` needs a restart of
rclonefox (Quit from the tray menu, then start it again).

### Rules

Each rule is an object:

| Key | Meaning |
|---|---|
| `mount` | Name of the mount the rule applies to, as shown in the mount list, or `"*"` for every mount. Missing means `"*"`. |
| `pattern` | Shell-style pattern matched against the file's path inside the mount, for example `*.pdf` or `Videos/Raw/*`. Matching ignores case. `*` also matches across `/`. `?` matches one character, `[abc]` one of a set. |
| `action` | `"first"` (move to the front of the queue) or `"hold"` (hold the upload). |

The rules are tried from the top of the list; the first rule that matches a file applies. Rules
are applied by the rclonefox window, to each file when it first appears in a queue, and again to
everything queued after the rules change or the mount restarts. They do nothing while rclonefox is
not running.

To match a name that itself contains `*`, `?` or `[`, put the character in brackets: `[*]`. The
command-line actions `always-first` and `always-hold` do this for you.

### Pins

Each pin is an object:

| Key | Meaning |
|---|---|
| `mount` | Name of the mount. |
| `path` | File or folder inside the mount, relative to its root, without a leading slash. An empty string means the whole mount. |

A pinned folder covers everything below it. Pinned files are downloaded into the local cache by the
running window and opened again every five minutes so that rclone treats them as recently used.
See [Cache and space](../user-guide/cache-and-space.md).

## Language

With `"language": "auto"` the language is taken from the environment. The variables `LANGUAGE`,
`LC_ALL`, `LC_MESSAGES` and `LANG` are looked at in that order, and the first one that is set and
not empty decides:

- Only the first two letters of the value are compared with the available catalogues, so `pt_PT`
  and `pt_BR` both select `pt`. For `LANGUAGE`, which can hold a list such as `pt_BR:en`, the
  first entry of the list is the one compared.
- If those two letters are a language rclonefox has, that language is used.
- If they are not, the interface is in English. rclonefox does not go on to the next entry of the
  list or to the next variable: with `LANGUAGE=nl` and `LANG=fr_FR.UTF-8` the interface is in
  English, not French.
- If none of the variables is set, the interface is in English.

A specific code in the settings file takes precedence over the environment. A code for which no
catalogue exists is treated as `"auto"`.

The language is fixed when the program starts. After changing it in Preferences, quit and start
rclonefox again. Adding a language is described in [Translating](../translating.md).

## How the file is read, repaired and written

**Reading.** The file's keys are laid over the defaults. Keys that rclonefox does not know are
kept and written back unchanged.

**Repair.** After reading, values of the wrong kind are replaced by their default:

- A top-level key whose value is of the wrong type (for example a string where a number is
  expected) gets its default back, and a line naming the key is printed on standard output. The
  same is done, without a message, for keys inside `tray`.
- In `tray.colors`, entries whose value is not a string are dropped.
- In `endpoints`, `rules` and `pins`, items that are not objects are dropped; pins whose `path` is
  not a string are dropped.
- `poll_seconds`, `stall_minutes`, `scan_every_minutes`, `refresh_minutes` and `sweep_hours` are
  brought into their ranges (the last two, and those in `mount_refresh`, to 0 when not a number).
  In `mount_refresh`, entries that are not objects and keys that are not numbers are dropped.
- In `upload_schedule`, each key that is missing or unusable (a time that is not one, a `rate`
  rclone would not take or below 1k) gets its default back. A `pause_until` without a number
  `until` and a list `mounts` is emptied.
- An older `tray.show_count: false` is converted to `tray.badge: "none"`.

A file that cannot be read or is not valid JSON is ignored as a whole (a line saying so is
printed) and the defaults are used. The broken file is left in place until the next time a setting
is saved, when it is replaced.

**Writing.** The window and the command line (and so the file-manager menus) can both change the
file. To keep them from overwriting each other:

- Writers take an exclusive lock on `~/.config/rclonefox/.lock` for the read-change-write step.
- A writer re-reads the file under the lock and changes only the keys it owns. Preferences writes
  everything except `rules` and `pins`; the rule editor writes only `rules`; the pins dialog writes
  only `pins`; `always-first`, `always-hold`, `forget`, `keep` and `free` change only their list.
- The file is written to a temporary file in the same folder and renamed over the old one, so a
  reader never sees half a file.

**Picking up changes.** The running window watches the folder and reloads `rules` and `pins` when
the file changes. Other keys are read at start.

**Editing by hand.** Quit rclonefox first (tray menu > Quit). If it is running when you edit,
`rules` and `pins` are picked up at once, but changes to other keys are not, and they are
overwritten with the values the running program holds the next time Preferences is confirmed.

## Annotated example

JSON has no comments; the notes below the example explain each part.

```json
{
  "language": "auto",
  "poll_seconds": 2,
  "stall_minutes": 10,
  "scan_on_launch": true,
  "scan_every_minutes": 60,
  "pause_on_metered": true,
  "pause_on_battery": false,
  "check_conflicts": true,
  "endpoints": [
    {
      "name": "Archive",
      "url": "unix:///run/user/1000/rclonefox/rclone-archive.sock",
      "unit": "rclone-archive.service",
      "mountpoint": "/home/alex/archive",
      "source": "Archive:documents"
    }
  ],
  "rules": [
    {"mount": "Work", "pattern": "Invoices/*", "action": "first"},
    {"mount": "*", "pattern": "*.pdf", "action": "first"},
    {"mount": "Work", "pattern": "Videos/Raw/*", "action": "hold"}
  ],
  "pins": [
    {"mount": "Work", "path": "Handbook"},
    {"mount": "Work", "path": "Reports/summary.pdf"}
  ],
  "tray": {
    "icon": "",
    "animate": true,
    "vivid": false,
    "click": "panel",
    "badge": "size",
    "synced_check": true,
    "gray_when_synced": true,
    "opacity": 80,
    "colors": {
      "active": "#ff1d99f3",
      "paused": "#807f8c8d"
    }
  }
}
```

- `language`: follow the desktop session.
- `poll_seconds`: ask each mount for its queue every 2 seconds.
- `stall_minutes`: report a stall after 10 minutes without progress.
- `scan_on_launch`, `scan_every_minutes`: check the caches at start and then every hour.
- `pause_on_metered`: pause on a metered connection; do not pause on battery.
- `check_conflicts`: hold uploads that would overwrite a changed remote copy.
- `endpoints`: one extra rclone that runs as `rclone-archive.service` outside the folder rclonefox
  searches, mounted at `/home/alex/archive`, listening on a socket.
- `rules`: on the mount "Work", everything in `Invoices` uploads first; PDF files upload first on
  every mount; everything in `Videos/Raw` on "Work" is held. The order matters: a PDF in
  `Videos/Raw` matches the second rule before the third, so it uploads first and is not held.
- `pins`: keep the folder `Handbook` and one file on this device.
- `tray`: built-in artwork, animated; the badge shows the amount left to upload; the icon is gray
  and 80% opaque when idle or paused; two badge colours are changed, the paused one half
  transparent (`80` is the alpha part).

## Settings not in this file

- Start at login is a desktop autostart entry (in the Flatpak build, a request to the desktop),
  not a key. See [Files](files.md#autostart).
- The size and position of the main window are saved by Qt in its own settings file.
- The upload speed limit, held files and upload order of each mount are remembered in
  `wanted.json`, not here. See [Files](files.md#data-history-and-remembered-settings).
- The options of each mount (cache size, flags) are in its systemd unit. See
  [Mount units](mount-units.md).

## See also

- User guide: [Preferences](../user-guide/preferences.md), [Tray and panel](../user-guide/tray-and-panel.md)
