# Publishing a release

For maintainers. The repository is <https://github.com/bluefoxconsultant/rclonefox>; the Flathub
application ID is `io.github.bluefoxconsultant.rclonefox`.

## Before every release

1. Version number in three places: `rclonefox/__init__.py`, `pyproject.toml`, `packaging/PKGBUILD` (CI checks that these, the changelog and the metainfo release agree).
2. `CHANGELOG.md`: a section for the version with today's date.
3. `data/io.github.bluefoxconsultant.rclonefox.metainfo.xml`: a new `<release>` entry at the top
   of `<releases>`, and screenshot URLs pointing at the new tag.
4. Screenshots in `docs/screenshots/` still match the program (retake them if the window changed).
5. Checks, all of which CI also runs:

   ```sh
   python3 -m unittest discover -s tests -t .
   python3 tools/check_catalogue.py
   appstreamcli validate --no-net data/*.metainfo.xml
   desktop-file-validate data/*.desktop
   ```

6. Try it for real: `sh install.sh`, restart rclonefox, add and remove a throwaway mount.

## GitHub

```sh
git tag -a v0.7.0 -m "rclonefox 0.7.0"
git push origin main v0.7.0
gh release create v0.7.0 --title "rclonefox 0.7.0" --notes-file <(sed -n '/^## 0.7.0/,/^## /p' CHANGELOG.md | sed '$d')
```

The tag must exist on GitHub before the Flathub step: the screenshots in the metainfo file and
the Flathub manifest both point at it.

Repository settings worth switching on once: private vulnerability reporting (Settings > Security),
issues, and the topics `rclone`, `qt6`, `linux`, `tray`, `nextcloud`.

## Flathub

### First submission

Flathub's own instructions are at <https://docs.flathub.org/docs/for-app-authors/submission>;
they change from time to time, so read them first. In outline:

1. Put the tag's commit into `packaging/flathub/io.github.bluefoxconsultant.rclonefox.yml`
   (`git rev-parse v0.7.0^{commit}`) in place of the placeholder.
2. Build exactly that manifest locally and run Flathub's linter on it:

   ```sh
   flatpak run org.flatpak.Builder --user --install --force-clean --repo=repo build \
       packaging/flathub/io.github.bluefoxconsultant.rclonefox.yml
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest \
       packaging/flathub/io.github.bluefoxconsultant.rclonefox.yml
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo
   ```

3. Fork <https://github.com/flathub/flathub>, create a branch **from `new-pr`**, add the manifest
   at the top level as `io.github.bluefoxconsultant.rclonefox.yml`, and open a pull request
   against `new-pr`.
4. In the pull request, explain the one permission the linter objects to (see below).

### The permission that needs explaining

The linter reports `finish-args-flatpak-spawn-access` for `--talk-name=org.freedesktop.Flatpak`.
Flathub grants it case by case. The explanation to give:

> rclonefox is a front end for rclone mounts that run as systemd user services on the host. A
> FUSE mount made inside the sandbox would not be visible to the user's other programs, and the
> services must outlive the app, so rclone cannot be bundled and run inside. The app therefore
> runs `rclone`, `systemctl --user`, `journalctl --user`, `ssh-keygen`/`ssh-keyscan`, `openssl`
> and `fusermount3` on the host through `flatpak-spawn --host`, from one module
> (`rclonefox/host.py`). File access is limited to the systemd user unit folder, rclone's cache,
> the mount folder and one runtime folder for the mounts' control sockets.

It may be refused. If it is, the alternatives are to distribute the Flatpak from the project's own
repository or as a `.flatpak` bundle attached to GitHub releases
(`flatpak build-bundle repo rclonefox.flatpak io.github.bluefoxconsultant.rclonefox`).

### Verification and later releases

- The `io.github.bluefoxconsultant.*` ID is verified from the Flathub developer portal by logging
  in with the GitHub account that owns the repository.
- Once accepted, the manifest lives in `github.com/flathub/io.github.bluefoxconsultant.rclonefox`.
  A new release is a pull request there changing `tag` and `commit`.

## Arch User Repository (optional)

`packaging/PKGBUILD` builds from the working copy. For the AUR it needs a `source=` line pointing
at the release tarball (`$url/archive/v$pkgver.tar.gz`) with its checksum, and `$srcdir` in place
of `$startdir/..`.
