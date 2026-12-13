"""WP13: drive menu."""
import os
import sys

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices

from ncmd import panel as panel_mod
from ncmd.panel import is_drive
from test_main import key, win  # noqa: F401 (fixture)
from conftest import posix_only


@pytest.mark.parametrize("root, fstype, expected", [
    ("/media/bernd/STICK/", "vfat", True),
    ("/run/media/bernd/STICK/", "exfat", True),
    ("/Volumes/Backup/", "apfs", True),
    ("/mnt/nas/", "nfs4", True),
    ("/srv/share/", "cifs", True),  # network share outside the usual roots
    ("/", "ext4", False),  # always in the menu anyway
    ("/boot/efi/", "vfat", False),
    ("/run/user/1000/", "tmpfs", False),
    ("/snap/core/123/", "squashfs", False),
    ("/home/bernd/backup/Handy2/", "fuse.gocryptfs", True),  # the user's own FUSE mount
    ("/run/user/1000/gvfs/", "fuse.gvfsd-fuse", False),
    ("/tmp/.mount_ncmdAb12/", "fuse.ncmd", False),  # a running AppImage
])
def test_is_drive(root, fstype, expected):
    assert is_drive(root, fstype) is expected


@posix_only
def test_drives_start_with_home_and_root(qapp):
    entries = panel_mod.drives()
    assert entries[:2] == [("Home", os.path.expanduser("~")), ("/", "/")]
    assert all(os.path.isdir(p) for _, p in entries)


def test_drive_menu_navigates(win, tree, monkeypatch):
    monkeypatch.setattr(panel_mod, "drives", lambda: [("Home", str(tree)), ("Stick", str(tree / "zdir"))])
    menu = win.right._drive_menu()
    assert [a.text() for a in menu.actions()][:2] == ["Home", "Stick"]
    menu.actions()[1].trigger()
    assert win.right.cwd == str(tree / "zdir")


# --- WP20: trash --------------------------------------------------------------------------
@posix_only
@pytest.mark.skipif(sys.platform == "darwin", reason="Linux trash layout")
def test_trash_dir_follows_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert panel_mod.trash_dir() == str(tmp_path / "Trash" / "files")
    monkeypatch.delenv("XDG_DATA_HOME")
    assert panel_mod.trash_dir() == os.path.expanduser("~/.local/share/Trash/files")


def trash_actions(panel):
    acts = {a.text(): a for a in panel._drive_menu().actions() if not a.isSeparator()}
    return acts["Trash (browse)"], acts["Open trash in file manager (restore, empty)"]


def test_trash_entry_browses_trash_folder(win, tree, monkeypatch):
    monkeypatch.setattr(panel_mod, "trash_dir", lambda: str(tree / "zdir"))
    browse, _ = trash_actions(win.left)
    assert browse.isEnabled()
    browse.trigger()
    assert win.left.cwd == str(tree / "zdir")


def test_trash_entry_disabled_before_first_trash(win, tree, monkeypatch):
    monkeypatch.setattr(panel_mod, "trash_dir", lambda: str(tree / "never-created"))
    browse, _ = trash_actions(win.left)
    assert not browse.isEnabled()


@posix_only
def test_open_trash_in_file_manager(win, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or False)
    _, open_fm = trash_actions(win.left)
    open_fm.trigger()
    expected = QUrl.fromLocalFile(panel_mod.trash_dir()).toString() if sys.platform == "darwin" else "trash:///"
    assert opened == [expected]
    assert win.left.status.text() == "No file manager to open the trash"


def test_ctrl_2_opens_right_drive_menu_and_activates_it(win, monkeypatch):
    shown = []

    class FakeMenu:  # a real QMenu.exec would block the test
        def __init__(self, panel):
            self.exec = lambda pos: shown.append(panel)

    for p in (win.left, win.right):
        monkeypatch.setattr(p, "_drive_menu", lambda p=p: FakeMenu(p))
    key(win, Qt.Key_2, Qt.ControlModifier)
    assert shown == [win.right] and win.active is win.right
    key(win, Qt.Key_1, Qt.ControlModifier)
    assert shown == [win.right, win.left] and win.active is win.left


def test_drive_button_has_no_focus(win):
    assert win.left.drive_button.focusPolicy() == Qt.NoFocus
