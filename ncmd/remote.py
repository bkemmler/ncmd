"""Connect to SSH servers (WP40): `gio mount sftp://…` (GVFS, Linux), then the panel goes into
the mount below /run/user/<uid>/gvfs, where every panel function works as on local files.

Passwords go to gio's stdin only: never stored, never logged.
"""
import logging
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

from PySide6.QtCore import QStorageInfo

from .settingsdlg import settings

log = logging.getLogger(__name__)
GVFS = f"/run/user/{os.getuid()}/gvfs" if hasattr(os, "getuid") else ""
RECENT = 10
TIMEOUT = 60  # s for gio to log in; the window waits (busy cursor) meanwhile
UNKNOWN_HOST = ("The server's host key is not known yet. Accept it once in a terminal "
                "(Ctrl+T, then: ssh {}) and connect again.")
REFUSED = ("Login refused: wrong password, or the server allows no password login for this user "
           "(root usually needs a key)")
PROMPT = "Password:"  # gio's own prompt (English under C.UTF-8)
QUESTION = re.compile(r"^\[\d+\] ", re.M)  # gio lists a question's choices as "[0] …", "[1] …"


def available():
    return sys.platform.startswith("linux") and shutil.which("gio") is not None


def parse(text):
    """'[sftp://][user@]host[:port][/path]' -> (uri, host, user, port, path); ValueError with a hint."""
    text = text.strip()
    if "://" in text:
        scheme, _, text = text.partition("://")
        if scheme.lower() != "sftp":
            raise ValueError("Only SSH addresses (sftp://)")
    parts = urlsplit("sftp://" + text)
    try:
        port = parts.port
    except ValueError:
        raise ValueError("The port must be a number from 1 to 65535") from None
    if parts.password:
        raise ValueError("Do not put the password into the address, ncmd asks for it")
    if not parts.hostname or any(c.isspace() for c in text):
        raise ValueError("Enter user@host, e.g. pi@raspberrypi or bob@example.com:2222/srv")
    user = parts.username or ""
    netloc = (f"{user}@" if user else "") + parts.hostname + (f":{port}" if port else "")
    return f"sftp://{netloc}/", parts.hostname, user, port, parts.path or "/"


def _spec(name):
    """'sftp:host=x,port=2222,user=bob' -> {'host': 'x', 'port': '2222', 'user': 'bob'}; {} if not sftp."""
    if not name.startswith("sftp:"):
        return {}
    return dict(kv.split("=", 1) for kv in name[5:].split(",") if "=" in kv)


def label(name):
    """Drive menu text for a gvfs directory name: 'bob@x:2222 (SSH)'; other names unchanged."""
    spec = _spec(name)
    if not spec.get("host"):
        return name
    user = f"{spec['user']}@" if spec.get("user") else ""
    port = f":{spec['port']}" if spec.get("port") else ""
    return f"{user}{spec['host']}{port} (SSH)"


def is_mount(path):
    return os.path.dirname(path) == GVFS and bool(_spec(os.path.basename(path)).get("host"))


def mount_dir(host, user, port):
    """The gvfs directory of a mounted server, None if not there."""
    try:
        names = os.listdir(GVFS)
    except OSError:
        return None
    for name in names:
        spec = _spec(name)
        if (spec.get("host", "").lower() == host.lower() and (not user or spec.get("user") == user)
                and spec.get("port", "22") == str(port or 22)):
            return os.path.join(GVFS, name)
    return None


def _gio(args, password=None):
    """(return code, stdout + stderr). gio's own prompts are English (C.UTF-8) so the checks below
    work in every locale; the GVFS daemon's messages stay in the user's language, UTF-8 keeps them readable."""
    try:
        r = subprocess.run(["gio", *args], input="" if password is None else password + "\n",
                           capture_output=True, text=True, timeout=TIMEOUT,
                           env=dict(os.environ, LC_ALL="C.UTF-8"))
    except subprocess.TimeoutExpired:
        return -1, f"No answer within {TIMEOUT} s"
    except OSError as e:
        return -1, f"Could not start gio: {e.strerror}"
    return r.returncode, (r.stdout + r.stderr).strip()


def _last_line(out, code):
    out = out.replace("Password:", "").strip()  # gio's prompt, not part of the error
    return out.splitlines()[-1] if out else f"gio failed ({code})"


def mount(uri, ask_password):
    """None when mounted, else the error text. ask_password() -> str, or None for Cancel.
    Decides by gio's own prompts, never by the daemon's (translated) messages."""
    code, out = _gio(["mount", uri])
    if code and "already mounted" in out.lower():
        code = 0
    if code and QUESTION.search(out):  # the only question an sftp mount asks: accept the host key
        return UNKNOWN_HOST.format(uri[len("sftp://"):].rstrip("/"))
    # key/agent did not do it (gio prompted "Password:" and got no answer): ask once
    if code and (PROMPT in out or not out):
        password = ask_password()
        if password is None:
            return "Cancelled"
        code, out = _gio(["mount", uri], password)
        if code and out.count(PROMPT) > 1:  # the daemon asked again: password refused
            log.error("Connect %s failed: %s", uri, out)
            return REFUSED
    if code:
        log.error("Connect %s failed: %s", uri, out)
        return _last_line(out, code)
    log.info("Connected %s", uri)
    return None


def _fusermount(path):
    """(return code, output) of fusermount -u: gio cannot release FUSE mounts it did not make."""
    tool = shutil.which("fusermount3") or shutil.which("fusermount")
    if not tool:
        return 1, "fusermount not found (package fuse3)"
    try:
        r = subprocess.run([tool, "-u", path], capture_output=True, text=True, timeout=TIMEOUT,
                           env=dict(os.environ, LC_ALL="C.UTF-8"))
    except subprocess.TimeoutExpired:
        return -1, f"No answer within {TIMEOUT} s"
    return r.returncode, (r.stdout + r.stderr).strip()


def unmount(path):
    """None when done, else the error text. SSH servers by URI, own FUSE mounts (gocryptfs, …) with
    fusermount, anything else (USB stick, share) by path."""
    uri = path
    if is_mount(path):
        spec = _spec(os.path.basename(path))
        user = f"{spec['user']}@" if spec.get("user") else ""
        port = f":{spec['port']}" if spec.get("port") else ""
        uri = f"sftp://{user}{spec['host']}{port}/"
    if uri == path and bytes(QStorageInfo(path).fileSystemType()).startswith(b"fuse."):
        code, out = _fusermount(path)
    else:
        code, out = _gio(["mount", "-u", uri])
    if code:
        log.error("Unmount %s failed: %s", uri, out)
        return _last_line(out, code)
    log.info("Unmounted %s", uri)
    return None


def recent():
    return [s for s in settings().value("ssh_recent", [], type=list) if s][:RECENT]


def remember(text):
    settings().setValue("ssh_recent", [text] + [s for s in recent() if s != text][:RECENT - 1])
