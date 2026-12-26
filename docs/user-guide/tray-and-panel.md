# Tray icon and compact panel

rclonefox lives in the system tray. The icon tells you at a glance how the mounts are doing, a
click opens a small panel, and a right-click opens a menu.

The tray needs StatusNotifier support in your desktop (see
[Installing](../install.md#what-it-needs)). If there is no tray, rclonefox works as an ordinary
window, and closing the window quits the program: there is nowhere for it to stay. The mounts
keep running either way.

## Icon states and badges

The icon is a fox. It shows the most serious state among all your mounts (see
[Mount states](problems-and-conflicts.md#mount-states)).

| State | Icon | Badge |
| --- | --- | --- |
| Everything is uploaded (Idle) | Gray | A green disc with a tick |
| Uploading | In colour; the fox's colours slowly change places | A blue label with the number of files waiting, or the amount left to upload |
| Paused | Gray | A gray disc with a pause sign |
| Errors | In colour | A yellow disc with an exclamation mark |
| Stalled | In colour | An orange disc with an exclamation mark |
| Not responding | In colour | A red disc with a cross |

These are the defaults; each part can be changed (see [Appearance](#appearance)).

The label shown while uploading:

- as a **number of files**: the count up to 999, then `1k`, `2k`… and `99k+` from 100,000;
- as an **amount**: at most four characters, such as `640K`, `82M`, `8.3G`, `120G`.

### Tooltip

Hover the icon to read a summary:

- the total, "14 files, 340.0 MiB left to upload", or "Everything is uploaded";
- one line for each mount that is not idle, with its state;
- "5 files not uploaded and not queued", after a cache check found some;
- "1 conflict held: see the Problems tab";
- "Paused automatically: metered connection".

## Clicking the icon

| Click | What happens |
| --- | --- |
| Left click | Opens the compact panel, or closes it if it is open. This can be changed to open the full window instead (see [Click behaviour](#click-behaviour)). |
| Middle click | Always opens the full window. |
| Right click | Opens the tray menu. |

## The compact panel

![The compact panel](../screenshots/compact-panel.png)

The panel is a small window with the essentials:

- **The overall state**: the icon, a heading ("Everything is uploaded", "Uploading", "Paused",
  "Stalled", "Errors", "Not responding") and below it what is left, for example
  "14 files · 340.0 MiB left · about 12 min". Further lines appear for an automatic pause and for
  conflicts waiting for your choice.
- **One line per mount**, with its coloured dot and the same summary as the sidebar.
  **Click a mount** to open the full window with that mount selected.
- **Recently uploaded**: the last six uploaded files with the time. **Click a file** to open its
  folder in the file manager.
- **Pause uploads** / **Resume uploads**: pauses every mount, or resumes them. Resuming gives each
  mount back the limit it had before the pause, not necessarily full speed. The button reads
  **Resume uploads** when every answering mount is paused.
- **Upload now**, while files wait: [sends them at once](upload-queue.md#upload-everything-now)
  and tells you when everything is on the server.
- **Open rclonefox**: opens the full window.

The panel closes when you click anywhere else or press Esc. It also opens from
**File > Compact panel** (Ctrl+P) in the main window.

The panel is a small window of its own, and the desktop decides where it appears; it may not be
next to the tray icon.

## Click behaviour

**Settings > Preferences… > Tray icon > A click on the icon opens:**

| Choice | A left click… |
| --- | --- |
| **The compact panel** (default) | opens or closes the panel. |
| **The full window** | shows the main window, or hides it if it is visible. |

A middle click opens the full window in both cases.

## The tray menu

Right-click the icon:

| Entry | What it does |
| --- | --- |
| **Show window** | Opens the main window. |
| **Compact panel** | Opens the compact panel. |
| **Recently uploaded** | A submenu with the last ten uploaded files: name, time and mount. Click one to open its folder. "Nothing yet" when the history is empty. |
| **Upload everything now** | Sends every file waiting its turn at once and tells you when all is on the server. See [Upload everything now](upload-queue.md#upload-everything-now). |
| **Pause all uploads** | Pauses every mount (see [what "Paused" really is](upload-queue.md#what-paused-really-is)). |
| **Pause all uploads for** | **1 hour**, **8 hours** or **24 hours**: uploads resume by themselves afterwards. See [Pause for a while](upload-queue.md#pause-for-a-while). |
| **Resume all at full speed** | Removes the upload limit on every mount. Note the difference with the panel's **Resume uploads**, which restores earlier limits. |
| **Preferences…** | Opens the preferences. |
| **Quit** | Quits rclonefox. The mounts keep running. |

## Appearance

All of this is in **Settings > Preferences… > Tray icon**. A strip at the bottom of the tab
previews the icon in each state as you change things.

![Tray icon preferences](../screenshots/preferences-tray.png)

### Artwork

**Artwork:** replaces the built-in fox with a picture of your own. Type the path of an SVG or PNG
file or press **Browse…**. Leave the box empty for the built-in fox.

- An **SVG** can take part in the colour shuffle, if it has at least two coloured shapes.
- A **PNG** is shown as it is and is not animated.

The same picture is used as the window icon.

### Animation

- **Shuffle the icon's own colours while uploading** — while files are uploading, the coloured
  parts of the artwork exchange their colours, each change melting slowly into the next. Untick
  it for a still icon.
- **Use extra colours in the shuffle** — also brings in colours that the artwork defines but does
  not normally use. Available when the shuffle is on.

### While uploading, show

**While uploading, show:** chooses the label on the icon during uploads:

| Choice | Label |
| --- | --- |
| **How many files are waiting** (default) | The number of files in all queues, for example `14`. |
| **How much is left to upload** | The total size left, for example `340M`. |
| **Nothing** | No label; only the animation shows that uploads are running. |

### When everything is uploaded

- **Show a tick when everything is uploaded** — the green tick badge. Untick it for a plain icon
  when idle.
- **Turn the icon gray when synced or paused** — untick it to keep the artwork in colour at all
  times.
- **Icon opacity when synced or paused:** — from 10% to 100%. A lower value makes the idle icon
  fainter, so that it draws the eye only when something is happening.

### Colours and transparency

**Badge colours (each can be made partly transparent):** has one button per state: **Synced**,
**Uploading**, **Paused**, **Errors**, **Stalled**, **Not responding**. Press a button to choose
the colour; the colour dialog has an opacity (alpha) setting. Hover a button to read its colour
and opacity.

These colours are used for the badges on the tray icon and also for the state dots in the sidebar
and the compact panel, and for the state name in the window header.

**Reset colours** puts the six defaults back.

| State | Default colour |
| --- | --- |
| Synced | Green |
| Uploading | Blue |
| Paused | Gray |
| Errors | Yellow |
| Stalled | Orange |
| Not responding | Red |
