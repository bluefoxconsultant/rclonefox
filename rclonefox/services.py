# SPDX-License-Identifier: GPL-3.0-or-later
"""The storage services the account wizard knows, described as data.

Adding a service is adding an entry to SERVICES: no screen is written per service.

  kind      rclone backend name
  label     what the user sees
  base      suggested account (remote) name
  family    "browser" (rclone signs in through the browser), "keys" (access keys) or "server"
  fixed     parameters always set, not asked
  fields    what to ask: Field(param, label, ...)
  folder    label of the "which part of the storage to mount" box on the last page
  need_folder  the storage cannot be mounted without one (for example an SMB share)
"""
from dataclasses import dataclass, field as _field

from .i18n import tr


@dataclass
class Field:
    param: str                  # rclone option name; "" with `into` for a value that is only used in a template
    label: str
    kind: str = "text"          # text, secret, number, choice, check, file
    default: str = ""
    hint: str = ""              # shown inside the empty box
    required: bool = True
    choices: tuple = ()         # (label, value) pairs for kind "choice"
    into: tuple = ()            # (param, template with {value}) for a box that fills another option


@dataclass
class Service:
    kind: str
    label: str
    base: str
    family: str
    icon: str = "folder-cloud"
    fixed: dict = _field(default_factory=dict)
    fields: tuple = ()
    folder: str = ""
    need_folder: bool = False
    note: str = ""


FAMILIES = [("nextcloud", "Nextcloud"), ("browser", tr("Sign in with the browser")),
            ("keys", tr("Access keys")), ("server", tr("Your own server"))]

_KEY = Field("access_key_id", tr("Access key ID:"))
_SECRET = Field("secret_access_key", tr("Secret access key:"), "secret")
_BUCKET = tr("Bucket (empty: all buckets):")
_HOST = Field("host", tr("Server:"), hint="nas.example.org")
_USER = Field("user", tr("User name:"))
_PASS = Field("pass", tr("Password:"), "secret")

SERVICES = [
    Service("nextcloud", "Nextcloud", "Nextcloud", "nextcloud"),
    Service("onedrive", "Microsoft OneDrive", "OneDrive", "browser"),
    Service("drive", "Google Drive", "GoogleDrive", "browser"),
    Service("dropbox", "Dropbox", "Dropbox", "browser"),
    Service("pcloud", "pCloud", "pCloud", "browser"),
    Service("box", "Box", "Box", "browser"),
    Service("s3", "Amazon S3", "S3", "keys", "network-server-database", {"provider": "AWS"},
            (_KEY, _SECRET, Field("region", tr("Region:"), default="us-east-1", hint="eu-west-1")), _BUCKET),
    Service("b2", "Backblaze B2", "B2", "keys", "network-server-database", {},
            (Field("account", tr("Key ID:")), Field("key", tr("Application key:"), "secret")), _BUCKET),
    Service("s3", "Cloudflare R2", "R2", "keys", "network-server-database", {"provider": "Cloudflare", "region": "auto"},
            (Field("", tr("Account ID:"), hint="0123456789abcdef0123456789abcdef",
                   into=("endpoint", "https://{value}.r2.cloudflarestorage.com")), _KEY, _SECRET), _BUCKET,
            note=tr("With a token limited to one bucket, enter that bucket on the next page.")),
    Service("s3", "Wasabi", "Wasabi", "keys", "network-server-database", {"provider": "Wasabi"},
            (_KEY, _SECRET, Field("endpoint", tr("Endpoint:"), default="s3.wasabisys.com", hint="s3.eu-central-1.wasabisys.com")),
            _BUCKET),
    Service("s3", tr("Other S3-compatible storage (MinIO, Ceph…)"), "S3", "keys", "network-server-database", {"provider": "Other"},
            (Field("endpoint", tr("Endpoint:"), hint="https://minio.example.org:9000"), _KEY, _SECRET,
             Field("region", tr("Region:"), required=False)), _BUCKET),
    Service("sftp", tr("SFTP (SSH)"), "SFTP", "server", "network-server", {},
            (_HOST, Field("port", tr("Port:"), "number", "22"), _USER,
             Field("pass", tr("Password:"), "secret", required=False),
             Field("key_file", tr("Or private key file:"), "file", required=False, hint="~/.ssh/id_ed25519")),
            tr("Folder on the server (empty: your home folder):"),
            note=tr("Leave password and key empty to use the keys held by your SSH agent.")),
    Service("webdav", "WebDAV", "WebDAV", "server", "network-server", {},
            (Field("url", tr("Address:"), hint="https://example.org/remote.php/dav/files/me"),
             Field("vendor", tr("Server software:"), "choice", "other",
                   choices=((tr("Other"), "other"), ("Nextcloud", "nextcloud"), ("ownCloud", "owncloud"),
                            ("SharePoint", "sharepoint"), ("Fastmail", "fastmail"))), _USER, _PASS),
            tr("Folder on the server (empty: everything):")),
    Service("smb", tr("Windows share (SMB)"), "SMB", "server", "network-server", {},
            (_HOST, _USER, Field("pass", tr("Password:"), "secret", required=False),
             Field("domain", tr("Domain:"), required=False, hint="WORKGROUP")),
            tr("Share, and folder inside it if wanted:"), need_folder=True),
    Service("ftp", "FTP", "FTP", "server", "network-server", {},
            (_HOST, Field("port", tr("Port:"), "number", "21"), _USER, _PASS,
             Field("explicit_tls", tr("Encrypt the connection (FTP over TLS)"), "check", "true")),
            tr("Folder on the server (empty: everything):"),
            note=tr("Without encryption, FTP sends the password and the files in the clear.")),
]


def parameters(service, values):
    """rclone parameters for a service from what was typed: {field index: text}. Raises ValueError."""
    params = dict(service.fixed)
    for i, f in enumerate(service.fields):
        value = str(values.get(i, "")).strip() if f.kind != "secret" else str(values.get(i, ""))
        if f.kind == "check":
            params[f.param] = "true" if value == "true" else "false"
            continue
        if not value:
            if f.required:
                raise ValueError(tr("Fill in: {0}").format(f.label.rstrip(":： ")))
            continue
        if f.kind == "number" and not value.isdigit():
            raise ValueError(tr("{0} must be a number.").format(f.label.rstrip(":： ")))
        if f.into:
            params[f.into[0]] = f.into[1].format(value=value)
        else:
            params[f.param] = value
    if service.kind == "webdav":
        _check_address(params["url"], must_have_scheme=True)
    if service.kind == "s3" and params.get("endpoint"):
        _check_address(params["endpoint"], must_have_scheme=False)
    return params


def _check_address(address, must_have_scheme):
    """Refuse an address that would send the password in the clear over a network that is not the user's own."""
    import ipaddress
    import urllib.parse
    low = address.lower()
    if "://" not in low:
        if must_have_scheme:
            raise ValueError(tr("The address must start with https:// (or http:// on a network you trust)."))
        return                      # an S3 endpoint without a scheme is used over https
    u = urllib.parse.urlsplit(address)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(tr("The address must start with https:// (or http:// on a network you trust)."))
    if u.scheme == "https":
        return
    host = u.hostname
    try:
        ip = ipaddress.ip_address(host)
        local = ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        local = host == "localhost" or "." not in host or host.endswith((".local", ".lan", ".home", ".home.arpa", ".internal"))
    if not local:
        raise ValueError(tr("The address must start with https:// so the password is not sent in the clear."))


def secret_params(service):
    """Names of the parameters rclone stores obscured (real passwords, not API keys)."""
    return {f.param for f in service.fields if f.kind == "secret" and f.param in ("pass", "password")}
