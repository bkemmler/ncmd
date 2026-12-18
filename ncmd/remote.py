"""Connect to SSH servers: `gio mount sftp://…` (GVFS, Linux; WP40), else sshfs (macOS with
FUSE-T or macFUSE, Linux without GVFS; WP41) into ~/.ncmd-mounts/<user@host[:port]>. The panel
then goes into the mount, where every panel function works as on local files.

Passwords go to stdin only: never stored, never logged.
"""
import errno
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

from PySide6.QtCore import QStorageInfo

from .settingsdlg import settings

log = logging.getLogger(__name__)
GVFS = f"/run/user/{os.getuid()}/gvfs" if hasattr(os, "getuid") else ""
RECENT = 10
TIMEOUT = 60  # s for gio / sshfs to log in; the panel shows a dialog with Cancel meanwhile
CANCEL = threading.Event()  # set by that Cancel: _run kills its command, no further command starts
WAIT = 1.0  # s a look at a mount may take; longer counts as "not responding" (hung network mount)
_pending = {}  # key -> thread of a look that did not come back yet
UNKNOWN_HOST = ("The server's host key is not known yet. Accept it once in a terminal "
                "(" + ("Cmd" if sys.platform == "darwin" else "Ctrl") + "+T, then: ssh {}) and connect again.")
REFUSED = ("Login refused: wrong password, or the server allows no password login for this user "
           "(root usually needs a key)")
PROMPT = "Password:"  # gio's own prompt (English under C.UTF-8)
QUESTION = re.compile(r"^\[\d+\] ", re.M)  # gio lists a question's choices as "[0] …", "[1] …"
MOUNTS = os.path.expanduser("~/.ncmd-mounts")
SSHFS_OPTIONS = "reconnect,ServerAliveInterval=15,ServerAliveCountMax=3,ConnectTimeout=15"
BREW = "/opt/homebrew/bin:/usr/local/bin"  # an app started from the Finder has a short PATH
INSTALL = {
    "darwin": "Connect to server needs sshfs. Install FUSE-T and its sshfs (https://www.fuse-t.org, "
              "no kernel extension), or macFUSE with sshfs, then open this menu again.",
    "win32": "Connect to server is not built in on Windows yet. Install WinFsp and SSHFS-Win "
             "(winget install WinFsp.WinFsp, winget install SSHFS-Win.SSHFS-Win) and map the server "
             "as a drive: net use X: \\\\sshfs.r\\user@host",
}
INSTALL_LINUX = ("Connect to server needs GVFS with SFTP (package gvfs-backends) or sshfs "
                 "(package sshfs). Install one, then open this menu again.")


def _sshfs():
    return None if sys.platform == "win32" else shutil.which("sshfs") or shutil.which("sshfs", path=BREW)


def backend():
    """'gio' (Linux with GVFS), 'sshfs', or None."""
    if sys.platform.startswith("linux") and shutil.which("gio") and os.path.isdir(GVFS):
        return "gio"  # gio without its daemon (no gvfs-fuse dir) mounts nothing a panel can enter
    return "sshfs" if _sshfs() else None


def available():
    return backend() is not None


def install_hint():
    return INSTALL.get(sys.platform, INSTALL_LINUX)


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
    return f"sftp://{_netloc(parts.hostname, user, port)}/", parts.hostname, user, port, parts.path or "/"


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


def _stale(path):
    """A dead FUSE mount (sshfs gone, network lost): stat fails with ENOTCONN, ismount says False."""
    try:
        os.stat(path)
    except OSError as e:
        return e.errno == errno.ENOTCONN
    return False


def timed(key, fn, *args):
    """(True, fn(*args)), or (False, None) when it takes longer than WAIT s or an earlier look for key
    still hangs: a hung network mount blocks stat/statfs for minutes. The thread then ends on its own."""
    thread = _pending.get(key)
    if thread and thread.is_alive():
        return False, None
    out = []

    def look():
        try:
            out.append((fn(*args), None))
        except Exception as e:  # handed to the caller, as if called directly
            out.append((None, e))

    _pending[key] = thread = threading.Thread(target=look, name=f"look {key}", daemon=True)
    thread.start()
    thread.join(WAIT)
    if not out:
        log.warning("%s does not respond", key)
        return False, None
    if _pending.get(key) is thread:  # only a hanging look is kept, so the dict stays small
        del _pending[key]
    if out[0][1]:
        raise out[0][1]
    return True, out[0][0]


def _sshfs_state(path):
    """'mounted' (also dead: ENOTCONN), 'hung' (no answer within WAIT s), or None for a path that is
    not one of ncmd's sshfs mounts."""
    if os.path.dirname(path) != MOUNTS:
        return None
    ok, there = timed(path, lambda: os.path.ismount(path) or _stale(path))
    return "hung" if not ok else "mounted" if there else None


def _is_sshfs(path):
    return _sshfs_state(path) is not None


def is_mount(path):
    """A server mounted by GVFS or by ncmd's sshfs."""
    return os.path.dirname(path) == GVFS and bool(_spec(os.path.basename(path)).get("host")) or _is_sshfs(path)


def sshfs_mounts():
    """[(label, path)] of the servers mounted below ~/.ncmd-mounts, also by an earlier ncmd run."""
    try:
        names = sorted(os.listdir(MOUNTS))
    except OSError:
        return []
    found = []
    for name in names:
        state = _sshfs_state(os.path.join(MOUNTS, name))
        if state:
            found.append((f"{name} (SSH{', not responding' if state == 'hung' else ''})", os.path.join(MOUNTS, name)))
    return found


def _netloc(host, user, port):
    host = f"[{host}]" if ":" in host else host  # IPv6
    return (f"{user}@" if user else "") + host + (f":{port}" if port else "")


def mount_dir(host, user, port):
    """The directory of a mounted server (GVFS or sshfs), None if not there."""
    try:
        names = os.listdir(GVFS)
    except OSError:
        names = []
    for name in names:
        spec = _spec(name)
        if (spec.get("host", "").lower() == host.lower() and (not user or spec.get("user") == user)
                and spec.get("port", "22") == str(port or 22)):
            return os.path.join(GVFS, name)
    path = os.path.join(MOUNTS, _netloc(host, user, port))
    return path if _sshfs_state(path) == "mounted" else None


def _run(cmd, password=None):
    """(return code, stdout + stderr). Prompts of gio, ssh and fusermount in English (C.UTF-8) so the
    checks below work in every locale; the GVFS daemon's messages stay in the user's language, UTF-8
    keeps them readable. Output goes through a file, not a pipe: sshfs leaves ssh running in the
    background with our stderr, so a pipe would never close. CANCEL or TIMEOUT kill the command."""
    if CANCEL.is_set():
        return -1, "Cancelled"
    try:
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, text=True,
                                 env=dict(os.environ, LC_ALL="C.UTF-8"))
            try:
                p.stdin.write("" if password is None else password + "\n")
                p.stdin.close()
            except OSError:
                pass  # the command ended without reading stdin; its exit code says why
            end = time.monotonic() + TIMEOUT
            while p.poll() is None:
                if CANCEL.wait(0.05) or time.monotonic() > end:
                    p.kill()
                    p.wait()
                    return -1, "Cancelled" if CANCEL.is_set() else f"No answer within {TIMEOUT} s"
            out.seek(0)
            return p.returncode, out.read().strip()
    except OSError as e:
        return -1, f"Could not start {os.path.basename(cmd[0])}: {e.strerror}"


def _gio(args, password=None):
    return _run(["gio", *args], password)


def _last_line(out, code):
    out = out.replace("Password:", "").strip()  # gio's prompt, not part of the error
    return out.splitlines()[-1] if out else f"gio failed ({code})"


def _rmdir(path):
    try:
        os.rmdir(path)  # only if empty: never touches a mount that is still there
    except OSError:
        pass


def _unknown_host(uri):
    """The hint with the command to type: 'ssh -p 2222 bob@host' (ssh takes no host:port)."""
    parts = urlsplit(uri)
    port = f"-p {parts.port} " if parts.port else ""
    return UNKNOWN_HOST.format(port + (f"{parts.username}@" if parts.username else "") + parts.hostname)


def _umount_sshfs(path, lazy=False):
    """lazy for a hung mount: detach it now (fusermount -z / umount -f) instead of waiting for it."""
    if lazy:
        _pending.pop(path, None)  # the hung look must not make the next mount look hung too
    if sys.platform.startswith("linux"):
        return _fusermount(path, lazy)
    return _run(["umount", *(["-f"] if lazy else []), path])


def _mount_sshfs(uri, ask_password):
    """sshfs host:/ into MOUNTS/<user@host[:port]>: key / agent first (BatchMode), then the password once."""
    name = uri[len("sftp://"):].rstrip("/")
    target = os.path.join(MOUNTS, name)
    state = _sshfs_state(target)
    if state == "hung" or state and _stale(target):
        _umount_sshfs(target, lazy=state == "hung")  # a dead or hung mount of an earlier connection is in the way
    elif state:
        return None
    parts = urlsplit(uri)
    login = _netloc(parts.hostname, parts.username, None)
    try:
        os.makedirs(target, exist_ok=True)
    except OSError as e:
        return f"Cannot create {target}: {e.strerror}"
    # -p only when given: else ~/.ssh/config's Port applies
    cmd = [_sshfs(), f"{login}:/", target, *(["-p", str(parts.port)] if parts.port else []), "-o", SSHFS_OPTIONS]
    code, out = _run(cmd + ["-o", "BatchMode=yes"])
    refused = False
    if code and "permission denied" in out.lower():  # ssh's own text, never translated
        password = ask_password()
        if password is None:
            _rmdir(target)
            return "Cancelled"
        # no key this time: a key's passphrase prompt would eat the password and hang until TIMEOUT
        code, out = _run(cmd + ["-o", "PubkeyAuthentication=no", "-o", "password_stdin"], password)
        refused = bool(code) and "permission denied" in out.lower()
    if not code:
        log.info("Connected %s with sshfs", uri)
        return None
    log.error("Connect %s failed: %s", uri, out)
    _rmdir(target)
    if "host key verification failed" in out.lower():
        return _unknown_host(uri)
    # ssh's reason comes first ("ssh: Could not resolve hostname …"), sshfs' "read: …" after it
    return REFUSED if refused else out.splitlines()[0] if out else f"sshfs failed ({code})"


def mount(uri, ask_password):
    """None when mounted, else the error text. ask_password() -> str, or None for Cancel.
    gio: decides by gio's own prompts, never by the daemon's (translated) messages."""
    if backend() == "sshfs":
        return _mount_sshfs(uri, ask_password)
    code, out = _gio(["mount", uri])
    if code and "already mounted" in out.lower():
        code = 0
    if code and QUESTION.search(out):  # the only question an sftp mount asks: accept the host key
        return _unknown_host(uri)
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


def _fusermount(path, lazy=False):
    """(return code, output) of fusermount -u: gio cannot release FUSE mounts it did not make."""
    tool = shutil.which("fusermount3") or shutil.which("fusermount")
    if not tool:
        return 1, "fusermount not found (package fuse3)"
    return _run([tool, "-u", *(["-z"] if lazy else []), path])


def unmount(path):
    """None when done, else the error text. ncmd's sshfs mounts with fusermount / umount (then the
    empty directory goes), GVFS servers by URI, own FUSE mounts (gocryptfs, …) with fusermount,
    anything else (USB stick, share) by path. Never forced: a busy mount says so; only a hung sshfs
    mount is detached lazily, it would never answer."""
    uri = path
    state = _sshfs_state(path)
    if state:
        code, out = _umount_sshfs(path, lazy=state == "hung")
        if not code:
            _rmdir(path)
    elif is_mount(path):
        spec = _spec(os.path.basename(path))
        uri = f"sftp://{_netloc(spec['host'], spec.get('user'), spec.get('port'))}/"
        code, out = _gio(["mount", "-u", uri])
    elif bytes(QStorageInfo(path).fileSystemType()).startswith(b"fuse."):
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
