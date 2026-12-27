# Architecture

For contributors: how rclonefox is put together, which rules the code follows, and why some things
are the way they are.

rclonefox is a PyQt6 application of about 7,000 lines of Python, plus two small C++ plugins for
Dolphin and a Python extension for Nautilus. It needs Python 3.11 or newer and has no
dependencies beyond PyQt6 (with QtSvg) and the programs it drives: `rclone` (1.68 or newer),
`systemctl`, `journalctl`, `fusermount3` or `fusermount`, and optionally `ssh-keygen`,
`ssh-keyscan`, `openssl`, `notify-send`, and `wl-copy` and `wl-paste` for links on Wayland
(`ctl.to_clipboard`). The Flatpak build also uses `flatpak-spawn`, `gdbus`
(for the Background portal) and, on the host, `sh` and `find`.

License: GPL-3.0-or-later. Copyright Blue Fox.

## Working on the code

```
# run from the source tree
PYTHONPATH=. python3 -m rclonefox

# run the tests (standard library unittest; nothing to install)
python3 -m unittest discover -s tests -t .

# check the translation catalogues against the code
python3 tools/check_catalogue.py

# install for the current user (copies the program to ~/.local/share/rclonefox)
sh install.sh

# remove that install again
sh uninstall.sh
```

The tests need no rclone account and no running mount. `tests/__init__.py` points
`XDG_CONFIG_HOME`, `XDG_DATA_HOME` and `XDG_CACHE_HOME` at a temporary folder before any module of
the program is imported, so your own settings are neither read nor written. One test runs
`systemd-analyze` on a generated unit and is skipped where that program is missing; another runs
`tools/check_catalogue.py`, so a text added to the code without its translations fails the suite.

The CI workflow (`.github/workflows/ci.yml`) runs, on Python 3.11, 3.12 and 3.13: a compile of all
sources, the tests with `QT_QPA_PLATFORM=offscreen`, the catalogue check, and an import of the
window modules. A second job validates the AppStream metadata and the desktop entry and checks
that the version number is the same in every place it is written; see
[Publishing](publishing.md).

Only one instance runs per user. Quit a running rclonefox (tray menu > Quit) before starting the
one from the source tree, or the new process just raises the old window and exits.

## The one-paragraph picture

Each mount is an `rclone mount` process run by a systemd user unit, with rclone's remote control
(rc) listening on a unix socket. rclonefox finds the mounts by parsing the unit files, starts one
polling thread per mount, and turns each poll result into a per-mount state object. The window
draws from those state objects. User actions become rc calls (or `systemctl` calls) that run on a
thread pool and report back through a Qt signal. A few small JSON files hold what must survive
restarts. File managers never talk to rclonefox or rclone directly: they read one state file and
run the `rclonefox` command.

```
 systemd user units ──parse──► discovery.Mount ──► Poller (1 thread per mount)
                                                        │ rc over unix socket
                                                        ▼
                                                   Snapshot ──signal──► MainWindow._on_snapshot
                                                                              │
                              MountState.update(snapshot) ◄───────────────────┤
                                     │ events                                 │
                                     ▼                                        ▼
                    notifications, rules, conflict     refresh(): model rows, header cards,
                    check, restore after restart       sidebar, tray icon, overlay.json
```

## Module map

All modules are in `rclonefox/`.

### Core: no Qt widgets

| Module | Responsibility |
|---|---|
| `__init__.py` | `APP_NAME`, `APP_ID` (desktop file and icon name), `COMMAND`, `__version__`, `HOME_URL` and `GUIDE_URL` (the online user guide that Help > User guide falls back to). |
| `__main__.py` | Argument parsing; dispatch to the GUI, to `ctl.run` or to `filemanagers.command`; the single-instance socket; orderly exit. |
| `host.py` | Runs the programs rclonefox drives. A plain subprocess normally; through `flatpak-spawn --host` in the Flatpak build. Also names the host's config and cache folders and reads a host process's open files. Every external command that concerns the mounts goes through here. |
| `discovery.py` | The `Mount` record (name, rc address, unit, mount point, source, optional rc credentials) and the parser that builds it from unit files and from `endpoints`. |
| `rc.py` | The rc client (`call`), tolerant readers (`queue`, `folder_exists`), `set_expiries`, and `plan`, the pure function that turns a queue action into new expiry values. |
| `state.py` | `MountState`: everything derived from successive snapshots of one mount (rate, paused, stalled, errors, down) and the events it raises. Pure logic, no I/O. |
| `config.py` | The settings file: defaults, repair of bad values, locked read-change-write, rule and pin matching. |
| `store.py` | The other persistent files: `Activity` (history), `Wanted` (remembered settings), `write_overlay_state` (state for file managers), and `read_errors` (per-file errors from the journal). |
| `cachescan.py` | Reads rclone's cache records: the cache check (`scan`), confirmation against the remote (`check_on_remote`, which sorts cached copies into confirmed and no longer listed; `verify_on_remote` for the command line) and deletion of cached copies (`free_space`). |
| `conflicts.py` | Detects queued uploads whose remote copy changed underneath them (`check`) and implements "Keep both". |
| `autorefresh.py` | Reading folders again from the server by itself: which folders are in use (`folders_in_use`), and a `Tracker` per mount that remembers what each folder held, reads the folders in use (`in_use_pass`) and goes through the whole mount a step at a time (`sweep_step`), returning the folders that changed. No Qt. |
| `pins.py` | "Always keep on this device": reads pinned files through the mount to cache them and keep them recently used. |
| `mounts.py` | Writing, editing and removing mount units; `systemctl`; listing remotes; creating and testing remotes; obscuring and revealing passwords; SFTP host keys. |
| `nextcloud.py` | Nextcloud Login Flow v2 with its redirect and host checks; an item's file id (WebDAV `PROPFIND`); shares through the OCS API: links, people and groups, their rights, password and expiry; the people search. |
| `online.py` | Which service a remote is on and what it offers for one item (open on the website, internal link, public link, share options); the addresses for Google Drive and OneDrive (rclone `operations/stat`, Microsoft Graph); public links through rclone's `operations/publiclink`. |
| `sharedialog.py` | The share options window of one Nextcloud item, opened by `rclonefox share-options`. |
| `services.py` | The storage services the wizard offers, as a table of `Service` and `Field` records, and the address checks. Adding a service is adding an entry. |
| `power.py` | Metered network and battery state from NetworkManager and UPower over D-Bus; asking the desktop to warn before logging out while files upload (the Inhibit portal; not on Plasma, whose portal ignores it). |
| `schedule.py` | Limits that follow the clock: reading rclone rates (`rate_bytes`), the period of the limit during set hours (`window_end`, past midnight and weekdays included), the stored pause for a while (`timed_pause`). No Qt. |
| `ctl.py` | The command-line actions; start at login (an autostart file natively, the Background portal in the Flatpak build); building, installing and removing the Dolphin plugins. |
| `filemanagers.py` | Thunar custom actions and the Nautilus extension: install, remove, detect. |
| `i18n.py` | Language choice and the `tr`, `plural_word`, `number`, `decimal`, `unit`, `strftime` helpers. Imports nothing from the package. |
| `util.py` | Human-readable sizes and durations, private files and folders, the runtime folder, HTML escaping. |

### User interface

| Module | Responsibility |
|---|---|
| `poller.py` | `Poller`, a `QThread` per mount, and `Snapshot`, the plain object it emits. |
| `model.py` | `make_rows` (merges the queue with transfer progress), `QueueModel` (filter and sort that keep the selection), `ProgressDelegate`. |
| `window.py` | `MainWindow`: builds the window and the tray, owns all state, receives snapshots, applies rules, runs background tasks, and implements every action. The largest module. |
| `panels.py` | Passive widgets: the header cards, the empty-queue page, the compact tray panel (`Flyout`). They hold no logic; the window fills them. |
| `dialogs.py` | Mount editor, Preferences, rule editor, cache-check results, Free up space, Nextcloud sign-in, Kept on this device. |
| `wizard.py` | The three-page storage account wizard, driven by `services.py`. |
| `icons.py` | Draws the tray icon: state badges, count or size badge, colour shuffle and cross-fade from the SVG artwork. |

### Outside the package

| Path | Content |
|---|---|
| `rclonefox/locale/*.json` | Translation catalogues. See [Translating](translating.md). |
| `rclonefox/integrations/nautilus_extension.py` | The Nautilus extension. It is copied into Nautilus's extension folder and runs inside Nautilus, so it imports nothing from rclonefox. |
| `dolphin-plugin/` | `rclonefoxoverlay.cpp` (emblems), `rclonefoxmenu.cpp` (submenu), `probe.cpp` (test helper), the emblem SVGs and `build.sh`, which compiles with `g++` and `moc` directly, without CMake. |
| `data/` | Desktop entry and AppStream metadata, named after the application ID. |
| `packaging/` | Arch `PKGBUILD`; `flatpak/` (manifest that builds from the working copy, and the launcher) and `flathub/` (manifest for Flathub). See [Flatpak](flatpak.md) and [Publishing](publishing.md). |
| `tests/` | The test suite (`python3 -m unittest discover -s tests -t .`): `test_state.py`, `test_units.py`, `test_other.py`. |
| `tools/check_catalogue.py` | Checks every translation catalogue against the texts used in the code. See [Translating](translating.md#with-the-checker). |
| `docs/` | This documentation. `install.sh` installs it next to the program; Help > User guide opens `docs/user-guide/index.md` from there. |
| `install.sh`, `uninstall.sh` | Per-user install and its removal. |
| `.github/workflows/ci.yml` | The checks run on every push and pull request. |

## Threads

There are three kinds of execution context. Knowing which one a piece of code runs in is the most
important thing when changing `window.py`.

### The GUI thread

Runs the Qt event loop, all widgets, all timers and every slot. `MainWindow` and all its
dictionaries (`mounts`, `states`, `scans`, `conflicts`, `wanted`, …) are only ever touched from
here. There are no locks in the window because nothing else reads or writes its state.

Rules:

1. **Never block.** No rc call, no `systemctl`, no walk over the cache, no reading through a mount
   on the GUI thread. Use `self.run(fn, done)`.
2. **Never let an exception escape a slot.** PyQt6 aborts the whole process when a Python
   exception propagates out of a slot or an overridden Qt method. Everything that handles data
   from outside (rc answers, files, the journal) must either validate it first or catch what can
   go wrong. `_on_snapshot` shows the pattern: an answer of an unexpected shape is converted into
   a "not answering" snapshot instead of raising.
3. **Do not touch a mount's files from here.** A path inside a mount can block for as long as the
   remote takes. This is also why the file-manager plugins never stat anything in the mount.

A few short operations still run on the GUI thread behind a wait cursor (listing remotes before a
dialog opens, the SFTP host-key lookup, saving an account at the end of the wizard, building the
Dolphin plugins). New code should not add to them.

### Poller threads

One `Poller` (`QThread`) per mount. Its loop:

1. `vfs/queue`, `core/stats`, `core/bwlimit`: the basic three. If any fails, the snapshot is
   marked not-ok with the error text.
2. `vfs/stats`, at most every 10 s, with a 3 s timeout and a 60 s back-off after a failure,
   because it can block on a struggling mount.
3. `core/transferred`, at most every 10 s.
4. Emit `snapshot(name, Snapshot)`. Qt queues the signal to the GUI thread.
5. Wait `poll_seconds`, or until `poke()` is called.

A poller owns nothing but its `Mount` (an immutable dataclass) and local variables. The
`Snapshot` it emits is never touched again by the poller. Every exception is caught inside the
loop; an uncaught one would end the program.

Because each mount has its own thread, a mount that hangs for the full timeout on every call
delays nobody else.

`poke()` is called after every action that changes a mount, so the result shows at once.

When the set of mounts changes (`reload_mounts`), pollers of mounts that are gone or changed are
told to stop and parked in `_retired` until their thread has ended; a `QThread` object must not be
destroyed while its thread is inside a request.

### Background tasks

`MainWindow.run(fn, done)` runs `fn` on a `QThreadPool` and delivers `done(result, error)` on the
GUI thread through the `task_done` signal. Exactly one of `result` and `error` is meaningful;
`error` is the exception `fn` raised.

- `fn` must not touch widgets or window state. Capture what it needs in local variables before
  calling `run` (see how `_set_limit` builds `targets` first).
- `done` runs on the GUI thread and may do anything, but must cope with the world having changed:
  the mount may have been removed meanwhile (`if name not in self.mounts: return`).
- Progress from a task goes through a signal, never directly to a widget: `progress` for a
  status-bar text, `job_progress` for the progress window of a long job.
- Long loops check `self._stop_work` so that quitting does not wait for them.

Reading folders again from the server (`_auto_refresh`, every minute) runs on a second pool,
`_auto_pool`, of at most two threads: a whole-mount step lasts up to 45 s and must not hold up what
the user asked for. One pass per mount at a time (`_auto_busy`); a tracker is used by that one task
only. The task asks `_idle(name)` between folders, which reads `_last_busy` (set in
`_on_snapshot` whenever the queue is not empty or something transfers), `_auto_paused` and
`_stop_work`. Dolphin's `org.kde.KDirNotify.enteredDirectory` signal on the session bus
(`_folder_opened`) queues the folder in `_opened` and starts `_auto_refresh` for that mount at
once; a folder opened while a pass runs there is read as soon as it ends.

Some dialogs start their own daemon `threading.Thread` and report back through a signal of the
dialog (the Nextcloud sign-in, the wizard's connection test, measuring kept files). Emitting on a
dialog that has been closed raises `RuntimeError`, which these threads catch. rclone's browser
sign-in runs as a `QProcess`.

### Quitting

`shutdown()` first closes the instance socket (so that a launch made during shutdown starts a new
instance), sets `_stop_work`, lifts any automatic pause, drops queued tasks, and stops the pollers,
waiting up to 6 s for each. After the event loop ends, `__main__` waits 3 s for running tasks and
otherwise calls `os._exit`: a long download for a kept file or a slow remote listing must not keep
the program from quitting.

## Data flow: from a poll to the screen

1. **Snapshot** (`poller.Snapshot`): `ok`, `error`, `queue`, `stats`, `bw`, `vfs`, `vfs_hung`,
   `transferred`, and `t`, a monotonic timestamp. Plain data.
2. **State** (`state.MountState.update(snapshot)`): stores the snapshot, updates the derived
   values and returns a list of events. Properties such as `state`, `paused`, `errors`,
   `cache_used`, `queued_bytes` are computed from the stored snapshot on demand.
3. **Reactions** (`MainWindow._on_snapshot`): handles the events (notifications, restore after a
   restart), records finished transfers in the history, applies priority rules and the conflict
   check to files new in the queue, starts the first cache check, and schedules a refresh.
4. **Refresh** (`MainWindow.refresh`): a single-shot 120 ms timer coalesces bursts of snapshots.
   `refresh` rebuilds the rows with `model.make_rows` and hands them to `QueueModel.set_rows`,
   updates the sidebar, the header cards, the tray icon and tooltip, the enabled state of the
   actions, and writes `overlay.json` if its content changed.
5. **Model** (`QueueModel`): keeps all rows, applies the text filter and the sort, and maps Qt's
   persistent indexes from old rows to new rows by a stable key (`(mount, queue id)`), so the
   selection survives a refresh.
6. **View**: a `QTreeView` on the model with a delegate that draws the progress bar.

The window never asks rclone anything in order to draw. It draws what the last snapshot said.

## State and events

`MountState` (in `state.py`) is deliberately free of Qt and I/O, which makes it the easiest part
to test: feed it snapshots, assert on events and properties.

### Displayed state

`state` is one of the keys of `STATES`, chosen in this order:

| State | Condition |
|---|---|
| `idle` | No snapshot yet. |
| `down` | The last snapshot failed and the grace period has passed (or the mount has never answered). During the grace period a failing mount stays `idle`. |
| `stalled` | Stall detected (below). |
| `errors` | A real error was seen in the last 600 s (`ERROR_WINDOW`). |
| `paused` | Upload limit between 0 and 1 KiB/s (`PAUSED_BELOW`). |
| `active` | The queue is not empty. |
| `idle` | Otherwise. |

`SEVERITY` orders the states for the "all mounts" summary and the tray icon, which show the worst.

### Events

`update()` returns zero or more of:

| Event | Raised when | Reaction in the window |
|---|---|---|
| `first` | The first good answer from this mount. | Decide whether to restore remembered settings; lift a stale automatic pause; fetch storage figures. |
| `restarted` | The mount's own clock (`elapsedTime`) went back, or its computed start time jumped forward. | As `first`, and reset dismissed errors, failed-upload tracking, and the "already seen" sets for rules and conflicts. |
| `down` | No good answer for 25 s (`DOWN_GRACE`). Raised once. | Notification. |
| `up` | A good answer after `down` was raised. | Notification. |
| `stalled` | Work is pending, not paused, and the signature (total bytes, queue length, ids uploading) has not changed for `stall_seconds`. | Notification. |
| `recovered` | The signature changed while stalled. | Notification. |
| `error` | The error count rose and `lastError` is a real error. | Notification, at most one per mount per 10 minutes; the mount shows `errors`. |
| `superseded` | The error count rose but `lastError` is "context canceled" (a file was saved again while uploading). | The increase is added to the dismissed count; nothing is shown. |

The transfer rate is an exponential moving average of the byte counter (0.6 old, 0.4 new).

While a mount is in `_quiet` (the app itself is restarting or changing it), `stalled`,
`recovered` and `error` are not notified. `down` is not suppressed: its 25 s grace already covers a
restart, and a mount that stays away should be reported.

## Restoring remembered settings

rclone keeps holds, upload order and the bandwidth limit only in the running process. `Wanted`
(`store.py`, file `wanted.json`) keeps them per mount name:

| Key | Content |
|---|---|
| `limit` | The upload limit set in the window, as an rclone rate string, or null for unlimited. |
| `before_pause` | The limit a manual pause replaced, so that Resume returns to it. |
| `held` | Paths of files the user (or a conflict) put on hold. |
| `order` | Paths of the waiting files in upload order, up to 5,000, recorded after a reorder. |
| `mine` | Paths of conflicts settled with "Upload my version", so that they are not flagged again. |
| `started` | When the rclone process started (wall clock), to recognise the same process later. |
| `errors_ack` | The error count the user dismissed. |
| `auto_paused`, `auto_prev` | rclonefox paused or limited this mount itself (metered network, battery, the limit during set hours), and the limit to return to. |
| `schedule_off_until` | Until when "Unlimited" chosen by hand wins over the limit during set hours (Unix time; 0 for no such choice). |

Everything is keyed by file path, because queue ids do not carry over to a new rclone process.

**Recording.** `_remember` runs with every queue change made in the window: holds are added to or
removed from `held`; for moves, the resulting order is captured two snapshots later
(`_capture_order`), once the queue reflects it. `_set_limit` records the limit.

**Restoring.** On `first` or `restarted`, `_mount_started` compares the process start time with
the stored one. If it is the same process as before (rclonefox restarted, the mount did not),
nothing is restored and dismissed errors stay dismissed. If it is a new process, `_restore` runs
after a delay (8 s after a restart, 2 s after a first answer) to give rclone time to rebuild its
queue from the cache. It then:

1. maps the remembered paths to the current queue ids;
2. plans an `order` for the remembered order and a `hold` for the remembered holds;
3. sets the limit with `core/bwlimit` and applies the expiries on a background task;
4. reports "Restored on NAME after its restart: …" in the status bar.

After a restart the priority rules are also applied again to everything queued.

**Automatic limits.** `_check_power`, every 20 seconds and after the Preferences, works out what
rclonefox sets by itself: a pause on a metered network or on battery for every mount, else the
limit during set hours for the mounts with no `limit` set here, no `schedule_off_until` still
running, and no lower limit of their own (`auto_prev`, or rclone's figure before the first
automatic limit). `_apply_auto_limits` then compares each answering mount with that target: before
the first automatic limit, `auto_paused` and `auto_prev` are written to disk; a mount whose rclone
limit differs (it restarted) gets the target again; a flagged mount with no target any more is sent
back to `_limit_after_auto_pause`, and keeps its flag until rclone shows that limit (a call that
fails is sent again at the next check). If rclonefox is killed meanwhile, the next start sees the flag
and does the same when the mount first answers (`_lift_stale_pause`). A clean quit lifts every
automatic limit in `_end_auto_pause`.

**Pause for a while.** `_pause_for` is an ordinary pause (`limit` = `1B`, remembered) plus
`pause_until` in the settings: the end time and the mounts it paused. When the time is up,
`_end_timed_pause` first writes each mount's `before_pause` back as its `limit` (so `_restore`
puts that back after a mount restart), then sends it, unless an automatic pause or the schedule
takes over; a mount stays on the list until rclone shows the limit, so one that
does not answer yet is resumed once it does. Any other limit chosen by
hand takes its mounts out of the list (`_leave_timed_pause`).

**Upload everything now.** `_upload_now` plans a `first` over every waiting file that is not held
(so their order is kept and every expiry is at or below 0), and notes the mounts concerned in
`_send_wait`. `_watch_sending`, called by `refresh`, notifies once none of them has anything left
in `vfs/queue` but held files (rclone's list of transfers is not used: it holds downloads too;
and a file still being written is not in the queue yet, which rclone gives no way to see), and, on desktops whose portal honours it, holds a logout inhibition
(`power.hold_logout`) while any mount that is not paused has files to send.

## Rules, conflicts and cache checks

All three are driven by snapshots and run in the window.

- **Rules** (`_apply_rules`): for queue items not seen before and not uploading, the first matching
  rule decides `first` or `hold`. `_rules_seen` holds the ids already processed; it is cleared
  when the rules change or the mount restarts.
- **Conflicts** (`_check_conflicts`): for items not seen before, a background task compares each
  file's base version with the remote's listing (`conflicts.check`). The base version is the
  `Fingerprint` in rclone's cache record, or, for programs that save by replacing the file, the
  fingerprint rclonefox noted during an earlier cache check while the file sat unchanged in the
  cache (`_bases`). Files that conflict are held and listed in the Problems tab. With no known
  base, nothing is claimed.
- **Cache check** (`start_scan`): a background task walks the cache metadata and sorts files into
  pending, settling, unqueued and clean. It runs once per mount after the first answer, on a
  timer, and on request.

**Free up local space** (`_free_space`, `_do_free`, `_remove_cached`) is a chain of three
background tasks, each with a progress window (`_busy`) updated through `job_progress`:

1. Scan the cache; the dialog then shows what can be removed.
2. `cachescan.check_on_remote`: one `operations/list` per folder, six at a time on a
   `ThreadPoolExecutor`, returning the copies the remote confirms, those it no longer lists, and
   the number of folders that could not be listed. This is the only step with a Cancel button: it
   sets a `threading.Event` that the loop checks between answers, and `Cancelled` is raised
   before anything has been deleted. The listings carry `_group: "rclonefox-check"`, and that
   statistics group is deleted when a listing fails, so that asking about a folder that is gone
   does not show up as an error of the mount.
3. Back on the GUI thread, copies the remote no longer lists are put to the user ("Remove them
   too" or "Keep them", the default). Then `cachescan.free_space` deletes what was chosen, with
   the unit stopped or, on a running mount, skipping what rclone has open or queued.

The command line (`ctl.free`) uses `verify_on_remote` and never deletes a copy the remote does not
list.

## The single-instance socket

`__main__.gui` uses a `QLocalServer` on `rclonefox.sock` in the runtime folder
(`util.instance_socket`), restricted to the owner.

| Client | Sends | Server does |
|---|---|---|
| A second `rclonefox` without an action | Connects (300 ms timeout), disconnects, exits 0. | Shows and raises the window. |
| `rclonefox share`, `copy-link`, `share-options`, on X11 | `copy:<url>\n`, then closes. | Puts the text on the clipboard. |

The server reads when the client disconnects. An empty message means "show the window". The server
is closed at the very start of shutdown.

The command-line actions otherwise do not use this socket. They are independent processes that
talk to rclone's rc themselves, or change `config.json`, which the window watches with a
`QFileSystemWatcher`.

## The i18n layer

English is written in the code. Other languages are JSON catalogues in `rclonefox/locale/`,
loaded by `i18n.py`. There is no gettext and no Qt Linguist.

- The language is decided **at import time** of `i18n` and never changes during a run. This is
  what allows module-level constants such as `STATES = {"down": tr("Not responding"), …}`.
  `i18n` therefore reads `language` from the settings file itself and must not import `config`.
- `tr(text)` returns the catalogue's translation or the text itself.
- Counted nouns go through `util.plural(n, "file")`, which formats the number and picks the word
  form from the catalogue's `plurals`.
- Numbers, sizes and dates go through `number`, `decimal`, `unit` and `strftime`.
- Qt's own texts (OK, Cancel, the file dialog) come from Qt's `qtbase` translation, installed by
  `i18n.install_qt`.

Rules for code:

- Pass a **string literal** to `tr()`, so that `tools/check_catalogue.py` can find it. Build
  sentences with `tr("… {0} …").format(value)`, not with f-strings inside `tr()`.
- Prefer one complete sentence with placeholders over fragments glued together. Existing glued
  fragments are documented in [Translating](translating.md#how-fragments-are-glued).
- A new counted noun needs an entry in every catalogue's `plurals`.
- After adding or changing a text, run `python3 tools/check_catalogue.py`. It checks every
  catalogue, and the test suite and CI run it too, so a new text needs an entry in each of them.

The command-line help is not translated. The file-manager menus get their texts from the running
rclonefox through `overlay.json` (`labels`, and each mount's `actions` with their text), except
Thunar, whose entries are written once at install time.

## File-manager integrations

The three integrations share one design: the file manager shows state and starts commands, and
does nothing else.

```
 MainWindow.refresh() ──► ~/.cache/rclonefox/overlay.json ──► Dolphin overlay plugin (emblems)
                                                         ├──► Dolphin menu plugin (submenu)
                                                         └──► Nautilus extension (both)

 menu entry clicked ──► `rclonefox ACTION PATH…` ──► ctl.run ──► rc call or config.json change
```

**The shared state file.** `store.write_overlay_state` writes the mounts (root, cache data and
metadata folders, queued paths, whether they are Nextcloud), the pinned paths, the menu labels,
and the writer's pid and start time. It is written atomically, and only when its content changed.
The format is described in [Files](reference/files.md#overlayjson).

**Emblems.** For a path inside a mount, in this order: queued (or a folder containing something
queued) gives "syncing"; no file in rclone's cache folder gives "cloud"; pinned gives "kept";
a cached file gives "local"; a cached folder gets none. The answer is computed from the state file
and from the *cache* folder, never from the mount, so a slow remote cannot freeze the file
manager. The queue information is trusted only while the process that wrote the file is alive,
which is checked by pid and start time; otherwise the plugins read the `Dirty` flag of rclone's
cache record.

**Dolphin.** `rclonefoxoverlay.cpp` is a `KOverlayIconPlugin`. It watches the state file's folder
(the file is replaced atomically) and re-checks the paths it was asked about every 15 s, since a
file becomes cached without the state file changing. `rclonefoxmenu.cpp` is a
`KAbstractFileItemActionPlugin` that shows the submenu only when every selected item is inside a
known mount.

**Nautilus.** `nautilus_extension.py` implements the same emblem rules and menu in Python
(`Nautilus.InfoProvider`, `Nautilus.MenuProvider`). If you change the rules in one, change the
other.

**Thunar.** No plugin: entries in `uca.xml` that run the `rclonefox` command. Thunar cannot limit
custom actions to certain folders and has no emblem interface.

The plugins run inside another program's process. They must stay small, must never block, and
must tolerate a missing or damaged state file.

## Design decisions

### Unix sockets for remote control

rc is started with `--rc-no-auth`. On a TCP port that would let every program and user on the
machine drive the mount and read the rclone configuration. A socket file in a folder with mode
0700 limits it to the owner with no password to store or pass around. The sockets live in
`$XDG_RUNTIME_DIR/rclonefox/`, created by systemd (`RuntimeDirectory=`), which is also the one
folder the Flatpak build can be given. TCP endpoints are still supported for monitoring, with less
trust (see [Security](security.md#trust-boundaries)).

### No real pause in rclone

rc has no pause call. Stopping the mount would unmount the folder. The bandwidth limiter is the
only handle, so "Paused" is `core/bwlimit` with `1B:off`: uploads at one byte per second,
downloads untouched. The cost is that a paused upload may time out and restart later; the benefit
is that the mount stays usable.

### Reordering through expiry times

rclone's queue is ordered by each item's expiry. All queue features (first, back, hold, release,
sort, rules, conflict holds, restore) reduce to `rc.plan`, a pure function from an action and the
current queue to `(id, expiry)` pairs. Keeping it pure keeps it testable. "Held" is simply an
expiry far in the future.

### Rules run in the app, not in rclone

rclone has no notion of upload priority rules, and no hook when a file enters the queue. The only
place they can run is a program that watches the queue, so they run in the window, on files first
seen in a snapshot. The consequences are documented rather than hidden: rules do nothing while
rclonefox is not running, and a file can start uploading before a rule reaches it if the
write-back delay is shorter than a poll.

### systemd user units, parsed as files

The unit file is the single source of truth for a mount: what is mounted, where, with which flags
and on which rc address. rclonefox reads it directly instead of keeping its own list of mounts
that could drift from reality. Units written by hand or by other tools are found the same way, as
long as they follow the same shape.

### Polling, one thread per mount

rc has no subscriptions. Polling three cheap calls every two seconds per mount is simple and
robust; separate threads keep one slow mount from affecting the others; and all complexity of
"what changed" is concentrated in `MountState`.

### State by file path

Anything that must survive a mount restart is stored by path inside the mount: holds, order,
settled conflicts, rules, pins. Queue ids are only ever used within one snapshot's lifetime.

### Small private files instead of a database

`config.json`, `wanted.json`, `activity.jsonl` and `overlay.json` are each written whole and
atomically (the history is appended). Every reader repairs or skips damaged content instead of
failing, because a file that cannot be read must not keep the app from starting.

### Reading rclone's cache directly

rc reports cache totals but not per-file state. The cache check, conflict detection, kept files
and the emblems all need per-file state, so they read rclone's metadata files (`vfsMeta`). This
depends on a format rclone does not promise to keep. The fields used are few (`Size`, `Dirty`,
`ATime`, `Fingerprint`, `Rs`) and every reader treats a record it cannot understand as absent.

### Host commands in one place

Everything that must run on the host goes through `host.py`, so that the Flatpak build differs
from the native one in a single module. Secrets for such commands travel on standard input in the
sandbox, never in `flatpak-spawn --env=`. Two things are deliberately done on the host instead of
from the app because the sandbox cannot see the files: looking a server up in `~/.ssh/known_hosts`
(`ssh-keygen -F` is run on the file without checking first that it exists) and reading which
files an rclone process has open (`find` on `/proc/<pid>/fd`).

## Where to add things

| To add | Touch |
|---|---|
| A storage service in the wizard | An entry in `services.SERVICES`. No UI code. |
| A language | A file in `rclonefox/locale/`. See [Translating](translating.md). |
| A queue action | A branch in `rc.plan`, an entry in `ctl.ACTIONS` (command line), an action in `MainWindow._build_ui`, and the menu tables in the Dolphin plugin, the Nautilus extension and `filemanagers.THUNAR_ACTIONS`. |
| A setting | `config.DEFAULTS` (type and default decide how it is validated), a control in `dialogs.SettingsDialog`, and [Configuration](reference/configuration.md). |
| A new rc call | Through `rc.call` from a poller or a background task, never from the GUI thread; add it to [rclone remote-control API](reference/rclone-api.md). |
| A host program | Through `host.run`, `host.popen` or `host.which`. |

## See also

- [rclone remote-control API](reference/rclone-api.md)
- [Mount units](reference/mount-units.md)
- [Files](reference/files.md)
- [Security](security.md)
