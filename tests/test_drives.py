"""WP13: drive menu."""
import os

import pytest
from PySide6.QtCore import Qt

from ncmd import panel as panel_mod
from ncmd.panel import is_drive
from test_main import key, win  # noqa: F401 (fixture)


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
])
def test_is_drive(root, fstype, expected):
    assert is_drive(root, fstype) is expected


def test_drives_start_with_home_and_root(qapp):
    entries = panel_mod.drives()
    assert entries[:2] == [("Home", os.path.expanduser("~")), ("/", "/")]
    assert all(os.path.isdir(p) for _, p in entries)


def test_drive_menu_navigates(win, tree, monkeypatch):
    monkeypatch.setattr(panel_mod, "drives", lambda: [("Home", str(tree)), ("Stick", str(tree / "zdir"))])
    menu = win.right._drive_menu()
    assert [a.text() for a in menu.actions()] == ["Home", "Stick"]
    menu.actions()[1].trigger()
    assert win.right.cwd == str(tree / "zdir")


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
