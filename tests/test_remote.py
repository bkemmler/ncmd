"""WP40: connect to SSH servers via gio (GVFS). gio is faked: no network in tests."""
import os
import shutil
import sys
import threading
import time

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QProgressDialog, QPushButton

from ncmd import panel, remote
from test_main import win  # noqa: F401 (fixture)
from conftest import posix_only


@pytest.mark.parametrize("text, expected", [
    ("pi@raspi", ("sftp://pi@raspi/", "raspi", "pi", None, "/")),
    ("bob@example.com:2222/srv/www", ("sftp://bob@example.com:2222/", "example.com", "bob", 2222, "/srv/www")),
    ("  sftp://host/tmp ", ("sftp://host/", "host", "", None, "/tmp")),
])
def test_parse(text, expected):
    assert remote.parse(text) == expected


@pytest.mark.parametrize("text, hint", [
    ("", "user@host"), ("bob@", "user@host"), ("bob@host:abc", "port"), ("smb://host/x", "Only SSH"),
    ("bob:secret@host", "password"), ("bob@my host", "user@host"),
])
def test_parse_refuses_with_a_hint(text, hint):
    with pytest.raises(ValueError, match=hint):
        remote.parse(text)


@posix_only
def test_label_mount_dir_and_is_mount(tmp_path, monkeypatch):
    monkeypatch.setattr(remote, "GVFS", str(tmp_path))
    for name in ("sftp:host=raspi,user=pi", "sftp:host=example.com,port=2222,user=bob", "smb-share:server=nas,share=x"):
        (tmp_path / name).mkdir()
    assert remote.label("sftp:host=example.com,port=2222,user=bob") == "bob@example.com:2222 (SSH)"
    assert remote.label("smb-share:server=nas,share=x") == "smb-share:server=nas,share=x"
    assert remote.mount_dir("raspi", "pi", None) == str(tmp_path / "sftp:host=raspi,user=pi")
    assert remote.mount_dir("EXAMPLE.com", "bob", 2222).endswith("port=2222,user=bob")
    assert remote.mount_dir("example.com", "bob", None) is None  # other port
    assert remote.is_mount(str(tmp_path / "sftp:host=raspi,user=pi"))
    assert not remote.is_mount(str(tmp_path / "smb-share:server=nas,share=x"))


class FakeGio:
    """Scripted answers per call; records args and whether a password went in."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, args, password=None):
        self.calls.append((args, password))
        return self.answers.pop(0)


def test_mount_key_password_unknown_host_and_errors(monkeypatch):
    monkeypatch.setattr(remote, "backend", lambda: "gio")  # also on macOS / Linux without GVFS
    gio = FakeGio((0, ""))
    monkeypatch.setattr(remote, "_gio", gio)
    assert remote.mount("sftp://pi@raspi/", lambda: pytest.fail("asked")) is None  # key / agent
    gio = FakeGio((2, "Password:gio: sftp://pi@raspi/: Password dialog cancelled"), (0, ""))
    monkeypatch.setattr(remote, "_gio", gio)
    assert remote.mount("sftp://pi@raspi/", lambda: "s3cret") is None
    assert gio.calls[1] == (["mount", "sftp://pi@raspi/"], "s3cret")
    monkeypatch.setattr(remote, "_gio", FakeGio((2, "")))
    assert remote.mount("sftp://pi@raspi/", lambda: None) == "Cancelled"
    # host key question in the user's language: recognised by gio's numbered choices
    monkeypatch.setattr(remote, "_gio", FakeGio((2, "Die Identität von »raspi« konnte nicht überprüft werden.\n"
                                                    "[0] Trotzdem anmelden\n[1] Abbrechen\nChoice: gio: abgebrochen")))
    assert "ssh pi@raspi)" in remote.mount("sftp://pi@raspi/", lambda: pytest.fail("asked"))
    monkeypatch.setattr(remote, "_gio", FakeGio((2, "[0] Log In Anyway\n[1] Cancel")))
    assert "ssh -p 2222 pi@raspi)" in remote.mount("sftp://pi@raspi:2222/", lambda: pytest.fail("asked"))
    monkeypatch.setattr(remote, "_gio", FakeGio((2, ""), (2, "Password:\ngio: sftp://pi@raspi/: Permission denied")))
    assert remote.mount("sftp://pi@raspi/", lambda: "wrong") == "gio: sftp://pi@raspi/: Permission denied"
    # German daemon text, gio prompted: asks; the daemon asks again after the password: refused
    gio = FakeGio((2, "Password:gio: sftp://root@h/: Anmeldedialog abgebrochen"),
                  (2, "Password:Password:gio: sftp://root@h/: Anmeldedialog abgebrochen"))
    monkeypatch.setattr(remote, "_gio", gio)
    assert remote.mount("sftp://root@h/", lambda: "pw") == remote.REFUSED and len(gio.calls) == 2
    monkeypatch.setattr(remote, "_gio", FakeGio((2, "gio: sftp://x/: Location is already mounted")))
    assert remote.mount("sftp://x/", lambda: pytest.fail("asked")) is None


def test_unmount_builds_the_uri(monkeypatch):
    gio = FakeGio((0, ""), (1, "gio: busy"))
    monkeypatch.setattr(remote, "_gio", gio)
    monkeypatch.setattr(remote, "GVFS", "/run/user/1/gvfs")
    assert remote.unmount("/run/user/1/gvfs/sftp:host=example.com,port=2222,user=bob") is None
    assert gio.calls[0][0] == ["mount", "-u", "sftp://bob@example.com:2222/"]
    assert remote.unmount("/run/user/1/gvfs/sftp:host=x") == "gio: busy"


@pytest.mark.skipif(sys.platform == "win32", reason="shell script as fake fusermount")
def test_unmount_fuse_mount_uses_fusermount(tmp_path, monkeypatch):
    fake = tmp_path / "bin" / "fusermount3"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\necho "$*" > "$(dirname "$0")/called"\n[ "$2" = /busy ] && echo "Device or resource busy" >&2 && exit 1\nexit 0\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")

    class Fuse:
        def __init__(self, path):
            pass

        def fileSystemType(self):
            return b"fuse.gocryptfs"
    monkeypatch.setattr(remote, "QStorageInfo", Fuse)
    monkeypatch.setattr(remote, "_gio", lambda *a: pytest.fail("gio cannot unmount gocryptfs"))
    assert remote.unmount("/home/u/backup/Handy2") is None
    assert (fake.parent / "called").read_text() == "-u /home/u/backup/Handy2\n"
    assert remote.unmount("/busy") == "Device or resource busy"


@pytest.mark.skipif(sys.platform == "win32", reason="shell script as fake gio")
def test_gio_runs_in_english_with_password_on_stdin_only(tmp_path, monkeypatch):
    fake = tmp_path / "gio"
    fake.write_text('#!/bin/sh\nprintf "Password:"\nread pw\necho "$LC_ALL $* [$pw]" >&2\nexit 3\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    assert remote._gio(["mount", "sftp://h/"], "pw") == (3, "Password:C.UTF-8 mount sftp://h/ [pw]")
    assert remote._gio(["mount", "sftp://h/"]) == (3, "Password:C.UTF-8 mount sftp://h/ []")


def test_recent_keeps_ten_newest_first():
    for i in range(12):
        remote.remember(f"u@h{i}")
    remote.remember("u@h5")
    assert remote.recent()[:3] == ["u@h5", "u@h11", "u@h10"] and len(remote.recent()) == 10


# --- panel wiring --------------------------------------------------------------------------
@pytest.fixture
def gvfs(tmp_path, monkeypatch):
    """Fake GVFS dir; a successful fake mount creates the server's directory with /home/pi."""
    root = tmp_path / "gvfs"
    root.mkdir()
    monkeypatch.setattr(remote, "GVFS", str(root))
    monkeypatch.setattr(remote, "available", lambda: True)

    def mount(uri, ask_password):
        (root / "sftp:host=raspi,user=pi" / "home" / "pi").mkdir(parents=True)
        return None

    monkeypatch.setattr(remote, "mount", mount)
    return root


@posix_only
def test_connect_goes_into_home_and_disconnect_leaves(win, gvfs, monkeypatch):
    offered = []

    def get_item(parent, title, label, items, current, editable):
        offered.append(items)
        return "pi@raspi", True

    monkeypatch.setattr(QInputDialog, "getItem", get_item)
    win.right.connect_server()
    server = gvfs / "sftp:host=raspi,user=pi"
    assert win.right.cwd == str(server / "home" / "pi")
    assert offered == [[""]] and remote.recent() == ["pi@raspi"]
    texts = [a.text() for a in win.left._drive_menu().actions()]
    assert "pi@raspi (SSH)" in texts and "Disconnect pi@raspi (SSH)" in texts
    unmounted = []
    monkeypatch.setattr(remote, "unmount", lambda path: unmounted.append(path))
    next(a for a in win.left._drive_menu().actions() if a.text() == "Disconnect pi@raspi (SSH)").trigger()
    assert unmounted == [str(server)] and win.right.cwd == os.path.expanduser("~")  # left the mount first
    assert win.left.status.text() == "Disconnected pi@raspi (SSH)"


def test_unmount_local_volume_but_never_home_or_root(win, tmp_path, monkeypatch):
    stick = tmp_path / "STICK"
    stick.mkdir()
    home = os.path.expanduser("~")
    monkeypatch.setattr(remote, "backend", lambda: "gio")
    monkeypatch.setattr(panel, "drives", lambda: [("Home", home), ("/", "/"),
                                                  ("STICK  (1 GB free of 8 GB)", str(stick))])
    gio = FakeGio((0, ""), (1, "gio: Device or resource busy"))
    monkeypatch.setattr(remote, "_gio", gio)
    win.left.navigate(str(stick))
    texts = [a.text() for a in win.left._drive_menu().actions()]
    assert [t for t in texts if t.startswith(("Unmount", "Disconnect"))] == ["Unmount STICK"]
    action = next(a for a in win.left._drive_menu().actions() if a.text() == "Unmount STICK")
    action.trigger()
    assert gio.calls[0][0] == ["mount", "-u", str(stick)] and win.left.cwd == home
    assert win.left.status.text() == "Unmounted STICK"
    action = next(a for a in win.left._drive_menu().actions() if a.text() == "Unmount STICK")
    action.trigger()
    assert win.left.status.text() == f"{stick}: gio: Device or resource busy"


def test_connect_bad_address_and_failed_mount_show_status(win, gvfs, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("bob@host:abc", True))
    win.left.connect_server()
    assert "port" in win.left.status.text()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("bob@host", True))
    monkeypatch.setattr(remote, "mount", lambda uri, ask: "Permission denied")
    cwd = win.left.cwd
    win.left.connect_server()
    assert win.left.status.text() == "sftp://bob@host/: Permission denied" and win.left.cwd == cwd
    assert remote.recent() == []  # only working addresses are remembered


def test_connect_without_tools_shows_what_to_install(win, monkeypatch):
    monkeypatch.setattr(remote, "backend", lambda: None)
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: shown.append(text))
    action = next(a for a in win.left._drive_menu().actions() if a.text() == "Connect to server (SSH)…")
    assert action.isEnabled() and "install" in action.toolTip()
    action.trigger()
    assert shown == [remote.install_hint()]
    monkeypatch.setattr(remote.sys, "platform", "darwin")
    assert "FUSE-T" in remote.install_hint()


# --- sshfs (WP41: macOS, Linux without GVFS) -------------------------------------------------
SSHFS = """#!/bin/sh
# fake sshfs: logs its arguments and stdin; BatchMode -> key refused unless KEY_OK exists
d="$(dirname "$0")"
echo "$*" >> "$d/args"
case "$*" in *password_stdin*) read pw; echo "$pw" > "$d/stdin";; esac
[ -e "$d/HOSTKEY" ] && echo "Host key verification failed." >&2 && exit 1
[ -e "$d/SLOW" ] && exec sleep 30  # a server that does not answer
case "$*" in *BatchMode*) [ -e "$d/KEY_OK" ] && exit 0
  echo "root@h: Permission denied (publickey,password)." >&2; echo "read: Connection reset by peer" >&2; exit 1;; esac
[ "$pw" = right ] && { sleep 30 & exit 0; }  # like sshfs: ssh stays in the background with our stderr
echo "root@h: Permission denied (publickey,password)." >&2
exit 1
"""


@pytest.fixture
def sshfs(tmp_path, monkeypatch):
    """Fake sshfs on PATH, mounts below tmp/mounts, sshfs as the backend."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "sshfs").write_text(SSHFS)
    (bin_ / "sshfs").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(remote, "MOUNTS", str(tmp_path / "mounts"))
    monkeypatch.setattr(remote, "backend", lambda: "sshfs")
    return bin_


@posix_only
def test_sshfs_key_password_refused_cancel_and_host_key(sshfs, tmp_path):
    target = tmp_path / "mounts" / "root@h:2222"
    (sshfs / "KEY_OK").touch()
    assert remote.mount("sftp://root@h:2222/", lambda: pytest.fail("asked")) is None
    assert (sshfs / "args").read_text().split() == [
        "root@h:/", str(target), "-p", "2222", "-o", remote.SSHFS_OPTIONS, "-o", "BatchMode=yes"]
    (sshfs / "KEY_OK").unlink()
    (sshfs / "args").unlink()
    start = time.monotonic()
    assert remote.mount("sftp://root@h:2222/", lambda: "right") is None
    assert time.monotonic() - start < 10  # did not wait for the background ssh
    assert (sshfs / "stdin").read_text() == "right\n" and "right" not in (sshfs / "args").read_text()
    assert "PubkeyAuthentication=no" in (sshfs / "args").read_text().splitlines()[1]  # no passphrase prompt
    assert remote.mount("sftp://root@h:2222/", lambda: "wrong") == remote.REFUSED
    assert not target.exists()  # empty mount point removed after a failure
    assert remote.mount("sftp://root@h:2222/", lambda: None) == "Cancelled" and not target.exists()
    (sshfs / "HOSTKEY").touch()
    assert "ssh -p 2222 root@h)" in remote.mount("sftp://root@h:2222/", lambda: pytest.fail("asked"))


@posix_only
def test_sshfs_no_port_option_and_dead_mount(sshfs, tmp_path, monkeypatch):
    (sshfs / "KEY_OK").touch()
    target = tmp_path / "mounts" / "pi@raspi"
    target.mkdir(parents=True)
    stale = {str(target)}  # dead mount: listed (Disconnect offered), cleared before reconnecting
    monkeypatch.setattr(remote, "_stale", lambda p: str(p) in stale)
    assert remote.sshfs_mounts() == [("pi@raspi (SSH)", str(target))]
    released = []
    monkeypatch.setattr(remote, "_umount_sshfs", lambda p, lazy: released.append(p) or stale.clear() or (0, ""))
    assert remote.mount("sftp://pi@raspi/", lambda: pytest.fail("asked")) is None
    assert released == [str(target)]
    assert "-p" not in (sshfs / "args").read_text().split()  # ~/.ssh/config's Port applies


@posix_only
def test_sshfs_unmount_and_drive_menu(win, sshfs, tmp_path, monkeypatch):
    server = tmp_path / "mounts" / "pi@raspi"
    (server / "home" / "pi").mkdir(parents=True)
    real = os.path.ismount
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) == str(server) or real(p))
    assert remote.mount_dir("raspi", "pi", None) == str(server) and remote.is_mount(str(server))
    texts = [a.text() for a in win.left._drive_menu().actions()]
    assert "pi@raspi (SSH)" in texts and "Disconnect pi@raspi (SSH)" in texts
    assert not [t for t in texts if t.startswith("Unmount")]  # volumes need gio
    calls = []
    monkeypatch.setattr(remote, "_fusermount", lambda p, lazy: calls.append(("fusermount", p)) or (0, ""))
    monkeypatch.setattr(remote, "_run", lambda cmd, pw=None: calls.append(tuple(cmd)) or (0, ""))
    win.right.navigate(str(server / "home" / "pi"))
    (server / "home" / "pi").rmdir()
    (server / "home").rmdir()
    win.quick.path = str(server / "doc.pdf")  # an open PDF would keep the mount busy
    next(a for a in win.left._drive_menu().actions() if a.text() == "Disconnect pi@raspi (SSH)").trigger()
    expected = ("fusermount", str(server)) if sys.platform.startswith("linux") else ("umount", str(server))
    assert calls == [expected] and not server.exists() and win.right.cwd == os.path.expanduser("~")
    assert win.quick.path is None


@posix_only
def test_sshfs_found_in_homebrew_folders(tmp_path, monkeypatch):
    (tmp_path / "sshfs").write_text("#!/bin/sh\n")
    (tmp_path / "sshfs").chmod(0o755)
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setattr(remote, "BREW", str(tmp_path))
    monkeypatch.setattr(remote.sys, "platform", "darwin")
    assert remote.backend() == "sshfs" and remote._sshfs() == str(tmp_path / "sshfs")


# --- WP76: no frozen window while a server answers or a mount hangs --------------------------
def busy_dialog():
    return next(w for w in QApplication.topLevelWidgets() if isinstance(w, QProgressDialog) and w.isVisible())


@posix_only
@pytest.mark.parametrize("how", ["button", "escape"])
def test_connect_runs_behind_a_dialog_and_cancel_kills_it(win, sshfs, tmp_path, monkeypatch, how):
    (sshfs / "SLOW").touch()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("pi@raspi", True))
    seen = []

    def cancel():
        dialog = busy_dialog()
        seen.append(dialog.labelText())
        if how == "button":
            dialog.findChild(QPushButton).click()
        else:
            QTest.keyClick(dialog, Qt.Key_Escape)

    QTimer.singleShot(300, cancel)  # runs only if the event loop keeps going during the connect
    start = time.monotonic()
    win.left.connect_server()
    assert seen == ["Connecting to sftp://pi@raspi/ …"] and time.monotonic() - start < 5
    assert win.left.status.text() == "sftp://pi@raspi/: Cancelled"
    assert not (tmp_path / "mounts" / "pi@raspi").exists()  # the empty mount folder went too


def test_password_is_asked_in_the_gui_thread(win, gvfs, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("pi@raspi", True))
    asked = []

    def get_text(parent, title, label, mode):
        asked.append((threading.current_thread() is threading.main_thread(), isinstance(parent, QProgressDialog)))
        return "", False

    monkeypatch.setattr(QInputDialog, "getText", get_text)
    monkeypatch.setattr(remote, "mount", lambda uri, ask: "Cancelled" if ask() is None else None)
    win.left.connect_server()
    assert asked == [(True, True)] and win.left.status.text() == "sftp://pi@raspi/: Cancelled"


@pytest.fixture
def hang(monkeypatch):
    """hang(fn): a version of fn that blocks until the test ends; looks give up after 0.2 s."""
    monkeypatch.setattr(remote, "WAIT", 0.2)
    monkeypatch.setattr(remote, "_pending", {})
    release = threading.Event()
    yield lambda fn: lambda *a: release.wait() and fn(*a)
    release.set()


@posix_only
def test_hung_mount_answers_within_a_second(win, sshfs, tmp_path, monkeypatch, hang):
    server = tmp_path / "mounts" / "pi@raspi"
    server.mkdir(parents=True)
    real_ismount = os.path.ismount
    monkeypatch.setattr(os.path, "ismount", lambda p: hang(real_ismount)(p) if str(p) == str(server) else real_ismount(p))
    start = time.monotonic()
    assert remote.sshfs_mounts() == [("pi@raspi (SSH, not responding)", str(server))]
    texts = [a.text() for a in win.left._drive_menu().actions()]  # the earlier look still hangs: no new wait
    assert "Disconnect pi@raspi (SSH, not responding)" in texts and time.monotonic() - start < 1
    real_isdir = os.path.isdir
    monkeypatch.setattr(os.path, "isdir", lambda p: hang(real_isdir)(p) if str(server) in str(p) else real_isdir(p))
    cwd = win.left.cwd
    assert not win.left.navigate(str(server / "home")) and win.left.cwd == cwd
    assert win.left.status.text().startswith(f"Not responding: {server / 'home'}")
    calls = []
    monkeypatch.setattr(remote, "_fusermount", lambda p, lazy: calls.append(("fusermount", lazy)) or (0, ""))
    monkeypatch.setattr(remote, "_run", lambda cmd, pw=None: calls.append(tuple(cmd)) or (0, ""))
    assert remote.unmount(str(server)) is None
    lazy = ("fusermount", True) if sys.platform.startswith("linux") else ("umount", "-f", str(server))
    assert calls == [lazy] and str(server) not in remote._pending  # the next mount gets a fresh look


def test_hung_volume_and_free_space(win, tmp_path, monkeypatch, hang):
    monkeypatch.setattr(panel, "_volumes", hang(lambda: []))
    hung = next(a for a in win.left._drive_menu().actions() if a.text().startswith("Volumes not responding"))
    assert not hung.isEnabled()
    win.left.navigate(str(tmp_path))
    real = shutil.disk_usage
    monkeypatch.setattr(shutil, "disk_usage", lambda p: hang(real)(p) if str(p) == str(tmp_path) else real(p))
    assert win.left._free() == " · free: ?"
