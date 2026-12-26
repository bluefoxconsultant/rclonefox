# rclone remote-control API

rclonefox does not transfer files. It observes and steers `rclone mount` processes through
rclone's remote-control (rc) API. This page lists the calls it makes, when, and how the app's
features map onto what rclone offers.

rclone 1.68 or newer is required.

## Transport

Every call is an HTTP `POST` to `/<method>` with a JSON object as body, and expects a JSON object
back. The client is `rclonefox/rc.py`.

| Aspect | Behaviour |
|---|---|
| Address | A unix socket (`unix:///path`) or `http://host:port`, taken from the unit's `--rc-addr` or from `endpoints`. |
| Authentication | None by default (`--rc-no-auth`). When the unit has `--rc-user`/`--rc-pass`, or the endpoint has `user`/`password`, HTTP basic authentication is sent. |
| Proxies | Never used, also for TCP addresses. |
| Timeout | 4 seconds unless stated otherwise below. |
| Errors | An HTTP status of 400 or more, a timeout, a refused connection or an answer that is not a JSON object all become one error with a short text (rclone's own `error` field when there is one). |
| Target | No `fs` parameter is sent with the `vfs/` calls, so each rc server is expected to serve one mount. |

Answers are checked before use. Queue items without a string `name`, an `id` and a numeric
`expiry` are dropped; an answer of an unexpected shape counts as "not answering".

## Calls

### Polling (every mount, all the time)

| Method | Parameters | Used for |
|---|---|---|
| `vfs/queue` | none | The upload queue. Per item: `id`, `name` (path inside the mount), `size`, `expiry`, `tries`, `uploading`. |
| `core/stats` | none | `bytes` (total transferred, for the rate and stall detection), `elapsedTime` (to notice a restart), `errors` and `lastError`, and `transferring` (per transfer `name`, `srcFs`, `size`, `percentage`, `speed`) for the progress column and the list of downloads. |
| `core/bwlimit` | none | The current limit. `bytesPerSecondTx` is the upload limit; a negative value means unlimited. |
| `vfs/stats` | none; timeout 3 s | `diskCache.bytesUsed`, `diskCache.outOfSpace`, `diskCache.erroredFiles`, the cache folders `diskCache.path` and `diskCache.pathMeta`, and `opt.CacheMaxSize`. |
| `core/transferred` | none | Finished transfers: `name`, `size`, `completed_at`, `error`, `srcFs`, `checked`. Feeds the Recently finished tab and the settling of errors. Entries marked `checked` are ignored. |

### On request or on events

| Method | Parameters | Timeout | Used for |
|---|---|---|---|
| `vfs/queue-set-expiry` | `id`, `expiry` | 4 s | Every queue change: first, back, hold, release, reorder, rules, conflict holds, restore after restart. One call per file. |
| `core/bwlimit` | `rate` | 4 s | Set the upload limit, pause and resume. |
| `vfs/refresh` | `dir`, or nothing for the top of the mount (`dir` set to an empty text answers "file does not exist") | 120 s | Refresh folder (`rclonefox refresh`), and reading folders again by itself (one folder per call, never `recursive`). The answer has `result`, one entry per folder: `OK` or the reason. A folder removed on the remote can answer `OK` and is then listed as empty (measured with rclone 1.74); rclone 1.76.1 answers `file does not exist`, and `invalid argument` for a file. |
| `operations/about` | `fs` | 45 s | Space used and free on the remote. Asked when a mount first answers, after it restarts, and every 15 minutes. |
| `operations/stat` | `fs`, `remote`, `opt` | 60 s | Conflict check: does the folder exist on the remote? Asked before listing it, because listing a missing folder makes rclone count and log an error of its own. |
| `operations/list` | `fs`, `remote`, `opt` | 90 s | Conflict check: sizes and modification times of the files in one folder on the remote. |
| `operations/list` | `fs`, `remote`, `opt`, `_group` | 120 s | Free up local space: sizes of the files in one folder on the remote, to confirm that cached copies are there. One listing per folder, up to six folders at a time. An answer of "directory not found" means the folder is no longer on the remote. |
| `core/stats-delete` | `group` | 10 s | After a failed confirmation listing: delete the statistics group those listings are counted in (see below). |
| `operations/copyfile` | `srcFs`, `srcRemote`, `dstFs`, `dstRemote` | 600 s | "Keep both": fetch the remote's version of a file into a temporary local folder. |
| `core/pid` | none | 4 s | Process ID of the mount's rclone, to see which cache files it has open before deleting cached copies while the mount runs. |
| `config/create` | `name`, `type`, `parameters`, `opt` | 20–30 s | Save a new storage account, with `opt.obscure` so that rclone obscures the password and `opt.nonInteractive` so that it asks nothing. Sent only to a socket, never to a TCP address. |

`fs` is always the mount's own source (`Work:` or `Work:folder`), so the calls go through the same
remote configuration as the mount.

Not done through rc: listing remotes and reading their settings (`rclone listremotes --long`,
`rclone config dump`), testing an account before saving it (`rclone lsd` on a remote described
only by its settings, with no configuration file), browser sign-in (`rclone config create`),
obscuring a password (`rclone obscure -`), and starting, stopping and restarting mounts
(`systemctl --user`).

## Polling cadence

Each mount has its own polling thread.

| What | How often |
|---|---|
| `vfs/queue`, `core/stats`, `core/bwlimit` | Every cycle. The thread waits `poll_seconds` (default 2) between cycles. |
| `vfs/stats` | At most every 10 seconds. After a failure or timeout, the next try is 60 seconds later. |
| `core/transferred` | At most every 10 seconds. |

`vfs/stats` is asked rarely and with a short timeout because it can block for a long time on a
struggling mount; the three basic calls must not wait for it. While it does not answer, the cache
card shows "Cache details are not answering" and the rest keeps working.

After any action that changes a mount (a queue change, a new limit, a restart), the thread is
woken at once so that the window shows the result without waiting for the next cycle.

The window itself redraws at most once per 120 ms however many answers arrive, and at least every
15 seconds.

## Reordering the queue

rclone's upload queue is not an ordered list. Each item has an `expiry`: the number of seconds
until it becomes eligible for upload. The value counts down and goes negative for items that are
due. The item with the lowest expiry is uploaded next. The only way to influence the order is
`vfs/queue-set-expiry`, so every reordering feature is a calculation of new expiry values
(`rc.plan`):

| Action | New expiry |
|---|---|
| Upload first | Lower than every other waiting item: starting from `min(other expiries, 0) − n − 1` for `n` selected files, increasing by 1 per file so that the selected files keep their order among themselves. |
| Move to back | Higher than every other waiting item: starting from `max(other expiries, 0) + 1`, increasing by 1 per file. |
| Hold | `1e9` seconds (about 31 years). |
| Release | `0`, for items that were held. |
| Reorder (by size, by type, "as the table is sorted now") | The files of the queue are placed in front in exactly the given order, with consecutive values below every current expiry. |

Rules that follow from this:

- An item with `uploading: true` cannot be moved. It is left out of every plan.
- Any item whose expiry is above `1e8` is treated as held. rclone has no "held" flag; a held file
  is a file whose turn lies decades away. Held items are ignored when working out "lower than
  every other", and a reorder leaves them held.
- Since all expiries count down together, relative order is stable once set.
- If the file has uploaded in the meantime, rclone answers "not found" for its id. That is counted
  as "already uploaded", not as a failure.
- "Upload this folder first", "Upload all .xyz files first", "Retry upload now" and the priority
  rule action `first` are all "Upload first" applied to a computed set of ids.

## Pause and speed limit

rclone has no call to pause uploads. rclonefox uses the bandwidth limiter:

| In the app | `core/bwlimit` `rate` |
|---|---|
| A limit, for example 5 MiB/s | `5M:off` (upload limited, download unlimited) |
| Custom limit `500k` | `500k:off` |
| Paused | `1B:off` (one byte per second) |
| Unlimited | `off` |

A mount whose upload limit is below 1 KiB/s is shown as paused, whoever set that limit.

Consequences:

- The limit applies to the whole rclone process of that mount. Downloads are left unlimited on
  purpose.
- A "paused" upload is not stopped; it crawls. The remote may time it out, in which case rclone
  retries it from the start after resuming.
- The limit lives in the running process. rclonefox remembers the limit you set and applies it
  again after the mount restarts.
- An automatic pause (metered network, battery) is the same call. The limit to return to is
  written down before pausing, so that the pause can be lifted even if rclonefox is killed and
  started again later.

## How errors are counted

rclone offers no per-file error list over rc. rclonefox combines three sources.

**The error counter.** `core/stats` has `errors`, a count since the process started, and
`lastError`, the latest message. When the count rises between two polls:

- If `lastError` contains "context canceled", nothing failed: a file was saved again while it was
  uploading, and rclone stopped that upload to start a new one. The increase is set aside and not
  shown.
- Otherwise the mount is flagged "Errors" for 10 minutes, a notification is shown (at most one per
  mount per 10 minutes), and the header shows the number of errors since you last dismissed them.

The count you dismissed is stored, so it stays dismissed when rclonefox restarts. When the rclone
process restarts, its counter starts at zero and so does the stored value.

**Finished transfers.** From `core/transferred`, rclonefox keeps the set of paths whose last
upload attempt failed. When every one of them has since uploaded, the error flag is cleared
without your doing anything.

**The journal.** The Problems tab reads the mount unit's journal for the last 48 hours
(`journalctl --user -u <unit>`) and collects lines of the form `ERROR : <path>: <message>`,
grouped per file. Lines about folders that could not be listed, failed rc requests and "context
canceled" are left out. A message that mentions a failed download or open is classed as a
download error, everything else as an upload error. This needs a systemd unit and rclone logging
to the journal (the default; not with `--log-file`).

`vfs/stats` also reports `erroredFiles`, the number of cached files whose upload failed and is
being retried; it is shown as a note for a single mount.

**Keeping rclonefox's own questions out of the count.** Listing a folder that no longer exists on
the remote makes rclone count an error. When rclonefox confirms cached files before freeing space,
such a folder is an expected answer, not a fault of the mount. Those listings are therefore sent
with `_group: "rclonefox-check"`, which makes rclone count them in a statistics group of their
own, and that group is deleted with `core/stats-delete` when a listing fails. The conflict check
avoids the same effect by asking `operations/stat` first.

## Detecting restarts, silence and stalls

| Condition | How it is detected |
|---|---|
| Not responding | The three basic calls fail for 25 seconds in a row. Shorter gaps, such as a restart, are not reported. |
| Restarted | `elapsedTime` went back by more than 5 seconds, or the start time worked out from it moved forward by more than 10 seconds (4 seconds if the mount had just been silent). |
| Stalled | Something is due to upload, the mount is not paused, and for `stall_minutes` none of these changed: total bytes transferred, the number of queued items, the set of items uploading. |

The stall test uses the process-wide byte counter, which includes downloads. A busy download can
therefore hide a stalled upload.

## Limits of the API that shape the app

| Limit in rclone | Consequence in rclonefox |
|---|---|
| No pause call. | Pause is a 1 B/s limit; paused uploads can time out. |
| The queue is ordered only by per-item expiry times. | All reordering is expiry arithmetic; one rc call per file moved. |
| An upload in progress cannot be reordered or held. | Such rows are skipped; the conflict check can lose the race against a short write-back delay. |
| Holds, order and the bandwidth limit exist only in the running process. | rclonefox stores them by file path and re-applies them after a restart (`wanted.json`). Queue ids belong to the running process, so file paths are used as the key. |
| No events or subscriptions; state must be polled. | One polling thread per mount; rules and conflict checks react to what a poll shows, never before the file is queued. |
| No per-file error list. | Errors come from a counter, from finished transfers and from the journal. |
| The byte counter covers uploads and downloads together. | Stall detection can be masked by downloads. |
| No way to protect a cache entry from eviction. | "Always keep on this device" is best effort: files are re-opened every five minutes to stay most recently used, and downloaded again if they went missing. |
| Removing cached files is only documented as safe while the mount is stopped. | Free up local space deletes cache files directly, by default after confirming them with the remote and with the mount stopped. The variant that leaves the mount running skips everything rclone has open or queued. |
| A failed call counts as an error of the mount, even when the failure is an expected answer. | Confirmation listings use a statistics group of their own; the conflict check asks whether a folder exists before listing it. |
| `vfs/stats` can block on a struggling mount. | It is polled separately with a short timeout and a back-off. |
| `--rc-no-auth` gives full access to whoever can connect, including the stored configuration. | Mounts listen on a socket in a private folder; answers from TCP endpoints are trusted less. See [Security](../security.md). |

## See also

- [Mount units](mount-units.md) for the flags that turn remote control on
- [Architecture](../architecture.md) for how answers flow through the app
- User guide: [The upload queue](../user-guide/upload-queue.md), [Problems and conflicts](../user-guide/problems-and-conflicts.md)
