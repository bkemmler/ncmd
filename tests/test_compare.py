"""WP30: Shift+F2 marks in both panels what is only on that side or newer there."""
import os

import pytest
from PySide6.QtCore import Qt

from test_main import key, win  # noqa: F401 (fixture)

T = 1_700_000_000  # some fixed mtime


def put(path, data=b"x", mtime=T):
    path.write_bytes(data)
    os.utime(path, (mtime, mtime))


@pytest.fixture
def sides(win, tmp_path):  # noqa: F811
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    put(a / "only_left")
    put(b / "only_right")
    put(a / "same"), put(b / "same")
    put(a / "newer_left", mtime=T + 60), put(b / "newer_left")
    put(a / "newer_right"), put(b / "newer_right", mtime=T + 60)
    put(a / "fat", mtime=T + 2), put(b / "fat")  # within the 2 s FAT slack
    put(a / "size", b"long"), put(b / "size")  # same time, other content: both
    (a / "dir_left").mkdir()
    (a / "dir_both").mkdir(), (b / "dir_both").mkdir()
    put(a / "dir_both" / "deep", mtime=T + 60)  # not recursive
    put(a / ".hidden")
    win.left.navigate(str(a))
    win.right.navigate(str(b))
    return a, b


def names(panel):
    return sorted(os.path.basename(p) for p in panel.marked_paths())


def test_marks_both_sides(win, sides):  # noqa: F811
    key(win, Qt.Key_F2, Qt.ShiftModifier)
    assert names(win.left) == ["dir_left", "newer_left", "only_left", "size"]
    assert names(win.right) == ["newer_right", "only_right", "size"]
    assert win.left.status.text() == "4 newer/only here"
    assert win.right.status.text() == "3 newer/only here"


def test_hidden_files_only_when_shown(win, sides):  # noqa: F811
    win.left.show_hidden = True
    win.compare_dirs()
    assert ".hidden" in names(win.left)


def test_replaces_existing_marks(win, sides):  # noqa: F811
    a, b = sides
    win.right.set_marks({str(b / "same")})
    win.compare_dirs()
    assert "same" not in names(win.right)


def test_same_directory_and_errors(win, sides, monkeypatch):  # noqa: F811
    a, b = sides
    win.right.navigate(str(a))
    win.compare_dirs()
    assert win.active.status.text() == "Both panels show the same directory"
    assert win.left.marked_paths() == []
    win.right.navigate(str(b))
    real = os.scandir

    def gone(path):  # Windows cannot rename a directory a panel shows, so fake its disappearance
        if path == str(b):
            raise FileNotFoundError(2, "No such file or directory", path)
        return real(path)

    monkeypatch.setattr("ncmd.main.os.scandir", gone)
    win.compare_dirs()
    assert win.active.status.text().startswith("Could not compare:")


def test_context_menu_entry(win, sides):  # noqa: F811
    next(a for a in win._menu(win.left).actions() if a.text() == "Compare directories\tShift+F2").trigger()
    assert "only_left" in names(win.left)
