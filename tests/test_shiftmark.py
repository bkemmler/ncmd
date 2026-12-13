"""WP21: Shift+arrow marking."""
import os

from PySide6.QtCore import Qt

from test_fkeys import cursor
from test_main import key, win  # noqa: F401 (fixture)

# left panel = tree: .. (0), sub (1), zdir (2), a.py (3), archive.tar.gz (4), b.txt (5)
S = Qt.ShiftModifier


def names(panel):
    return sorted(os.path.basename(p) for p in panel.proxy.marked)


def test_shift_down_marks_current_and_next(win):
    cursor(win, 1)
    for _ in range(3):
        key(win, Qt.Key_Down, S)
    assert names(win.left) == ["a.py", "archive.tar.gz", "sub", "zdir"]
    assert win.left.view.currentIndex().row() == 4
    assert win.left.status.text().startswith("4 marked")


def test_dotdot_never_marked(win):
    cursor(win, 2)
    key(win, Qt.Key_Up, S)
    key(win, Qt.Key_Up, S)
    assert names(win.left) == ["sub", "zdir"]


def test_going_back_unmarks_but_keeps_earlier_marks(win):
    cursor(win, 5)
    key(win, Qt.Key_Space)  # b.txt marked before the run
    cursor(win, 1)
    for _ in range(3):
        key(win, Qt.Key_Down, S)
    key(win, Qt.Key_Up, S)
    key(win, Qt.Key_Up, S)
    assert names(win.left) == ["b.txt", "sub", "zdir"]


def test_plain_move_starts_new_run(win):
    cursor(win, 1)
    key(win, Qt.Key_Down, S)  # sub, zdir
    key(win, Qt.Key_Down)  # cursor on a.py, run ends
    key(win, Qt.Key_Down, S)  # a.py, archive
    key(win, Qt.Key_Up, S)  # back: archive unmarked, earlier run stays
    assert names(win.left) == ["a.py", "sub", "zdir"]


def test_shift_end_and_home(win):
    cursor(win, 3)
    key(win, Qt.Key_End, S)
    assert names(win.left) == ["a.py", "archive.tar.gz", "b.txt"]
    win.left.clear_marks()
    cursor(win, 3)
    key(win, Qt.Key_Home, S)
    assert names(win.left) == ["a.py", "sub", "zdir"]
