"""WP40: connect to SSH servers via gio (GVFS). gio is faked: no network in tests."""
import os
import sys

import pytest
from PySide6.QtWidgets import QInputDialog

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
    assert "ssh pi@raspi" in remote.mount("sftp://pi@raspi/", lambda: pytest.fail("asked"))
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
    monkeypatch.setattr(remote, "available", lambda: True)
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


def test_connect_disabled_without_gvfs(win, monkeypatch):
    monkeypatch.setattr(remote, "available", lambda: False)
    action = next(a for a in win.left._drive_menu().actions() if a.text() == "Connect to server (SSH)…")
    assert not action.isEnabled() and "Linux only" in action.toolTip()
    win.left.connect_server()
    assert "Linux only" in win.left.status.text()
