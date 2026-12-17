# Contributing to rclonefox

Thank you for looking. Bug reports, translations, documentation fixes and code are all welcome.

## Reporting a problem

Open an issue at <https://github.com/bluefoxconsultant/rclonefox/issues> with:

- what you did, what you expected, what happened;
- `rclonefox --version`, `rclone version`, your distribution and desktop;
- how rclonefox is installed (from source, Arch package, Flatpak);
- for a mount problem, the relevant lines of `journalctl --user -u rclone-NAME.service`.

**Check what you paste.** Logs and unit files contain file names, server names and user names.
Never paste `rclone.conf`, `rclone config dump` or anything from it: it holds your passwords.

Security problems: please do not open a public issue; see [SECURITY.md](SECURITY.md).

## Translating

The easiest way to help: five of the seven languages were translated by machine. See
[docs/translating.md](docs/translating.md). A language is one JSON file, no tools needed.

## Working on the code

```sh
git clone https://github.com/bluefoxconsultant/rclonefox.git
cd rclonefox
python3 -m rclonefox               # runs from the working copy; needs PyQt6 and rclone
python3 -m unittest discover -s tests -t .
python3 tools/check_catalogue.py   # after adding or changing any text shown to the user
```

The tests need neither an rclone account nor a running mount, and they point the program's
folders at a throwaway directory. [docs/architecture.md](docs/architecture.md) explains how the
parts fit together.

To try a change against real uploads without touching your own data, mount a local folder:

```sh
mkdir -p /tmp/demo/remote /tmp/demo/mnt
rclone mount /tmp/demo/remote /tmp/demo/mnt --vfs-cache-mode full --cache-dir /tmp/demo/cache \
  --bwlimit 500k --rc --rc-addr unix:///tmp/demo/rc.sock --rc-no-auth
```

and add it to `~/.config/rclonefox/config.json`:

```json
{"endpoints": [{"name": "Demo", "url": "unix:///tmp/demo/rc.sock",
                "mountpoint": "/tmp/demo/mnt", "source": "/tmp/demo/remote"}]}
```

### Ground rules

- **Text shown to the user** goes through `tr("…")` in English, and gets an entry in every
  catalogue (the checker tells you which are missing). Say what happened and what to do, in plain words.
- **Secrets never go on a command line**, into a log, or into an error message. Pass them through
  rclone's remote control, through stdin, or through the command's environment (`host.run(extra_env=…)`).
- **Programs on the host** (rclone, systemctl, journalctl, ssh tools) are run through
  `rclonefox/host.py`, never with `subprocess` directly, so that the Flatpak keeps working.
- **Names from outside** (file names, server messages, mount names) are shown as plain text, never
  as rich text, and never reach a shell.
- **An exception that escapes a Qt slot ends the program.** Catch what can fail at the edge.
- **Destructive actions ask first**, name what they will touch, and default to the safe choice.
- Keep to the style of the file you are in; lines up to 130 characters. No new dependencies
  without discussion: the program needs only Python, PyQt6 and rclone.

### Pull requests

One change per pull request, with a note on how you tested it. If behaviour changes, update the
user guide in `docs/` and add a line to `CHANGELOG.md`. By contributing you agree that your work
is released under the project's licence, GPL-3.0-or-later.
