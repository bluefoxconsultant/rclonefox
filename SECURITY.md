# Security

## Reporting a vulnerability

Please report it privately through GitHub:
<https://github.com/bluefoxconsultant/rclonefox/security/advisories/new>

Do not open a public issue for a security problem, and do not include real passwords, tokens or
`rclone.conf` in a report. You will get an answer as soon as the report has been read; a fix and
a release follow once the problem is confirmed. Only the latest release is supported.

## What rclonefox protects, and how

The full description is in [docs/security.md](docs/security.md). In short: rclonefox acts only for
the user who runs it; it reaches mounts through sockets that only that user can open; passwords
are handed to rclone through its remote control, stdin or a private environment, never on a
command line; and anything it deletes from the local cache is first confirmed with the storage.
