"""WP31: directory history per panel, Alt+← / Alt+→ like a browser."""
import sys

from PySide6.QtCore import Qt

from conftest import wait_until
from ncmd import panel as panel_mod
from test_main import key, win  # noqa: F401 (fixture)

MAC = sys.platform == "darwin"
MOD = Qt.ControlModifier if MAC else Qt.AltModifier


def back(w):
    key(w, Qt.Key_BracketLeft if MAC else Qt.Key_Left, MOD)


def fwd(w):
    key(w, Qt.Key_BracketRight if MAC else Qt.Key_Right, MOD)


def cursor_name(p):
    return p.name_of(p.view.currentIndex())


def at(p, path, name):
    wait_until(lambda: p.cwd == str(path) and cursor_name(p) == name)


def test_back_and_forward_with_cursor(win, tree):  # noqa: F811
    p = win.left
    p.select("zdir")
    at(p, tree, "zdir")
    p.navigate(str(tree / "sub"))
    p.navigate(str(tree / "zdir"))
    back(win)
    at(p, tree / "sub", "..")
    back(win)
    at(p, tree, "zdir")  # cursor where it was when you left
    back(win)  # nothing further back: stays
    assert p.cwd == str(tree)
    fwd(win)
    at(p, tree / "sub", "..")
    fwd(win)
    assert p.cwd == str(tree / "zdir")


def test_new_jump_drops_forward(win, tree):  # noqa: F811
    p = win.left
    p.navigate(str(tree / "sub"))
    back(win)
    assert p.forward
    p.navigate(str(tree / "zdir"))
    assert p.forward == []
    fwd(win)
    assert p.cwd == str(tree / "zdir")


def test_backspace_counts(win, tree):  # noqa: F811
    p = win.right  # starts in tree/sub
    win.set_active(p)
    key(win, Qt.Key_Backspace)
    wait_until(lambda: p.cwd == str(tree))
    back(win)
    assert p.cwd == str(tree / "sub")


def test_vanished_directory_skipped(win, tree):  # noqa: F811
    p = win.left
    gone = tree / "gone"
    gone.mkdir()
    p.navigate(str(gone))
    p.navigate(str(tree / "sub"))
    gone.rmdir()
    back(win)
    assert p.cwd == str(tree)


def test_limit_and_same_dir_not_recorded(win, tree, monkeypatch):  # noqa: F811
    monkeypatch.setattr(panel_mod, "HISTORY", 3)
    p = win.left
    p.navigate(str(tree))  # same directory: no entry
    assert p.back == []
    for _ in range(3):
        p.navigate(str(tree / "sub"))
        p.navigate(str(tree / "zdir"))
    assert len(p.back) == 3


def test_each_panel_own_history(win, tree):  # noqa: F811
    win.left.navigate(str(tree / "zdir"))
    assert win.right.back == []
    win.set_active(win.right)
    back(win)
    assert win.right.cwd == str(tree / "sub") and win.left.cwd == str(tree / "zdir")


def test_failed_navigate_not_recorded(win):  # noqa: F811
    win.left.navigate("/no/such/dir")
    assert win.left.back == []


def test_buttons_menu_jump_and_mouse_thumb_buttons(win, tree):  # noqa: F811
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    p = win.left
    back_b, fwd_b = p.nav_buttons
    assert not back_b.isEnabled() and not fwd_b.isEnabled()
    p.navigate(str(tree / "sub"))
    p.navigate(str(tree / "zdir"))
    assert back_b.isEnabled() and not fwd_b.isEnabled() and str(tree / "sub") in back_b.toolTip()
    labels = [a.text() for a in p._history_menu(False).actions()]
    assert labels == [str(tree / "sub"), str(tree)]  # newest first
    p._history_menu(False).actions()[1].trigger()  # two steps back at once
    assert p.cwd == str(tree) and p.back == []
    assert [e[0] for e in p.forward] == [str(tree / "zdir"), str(tree / "sub")]
    fwd_b.click()
    assert p.cwd == str(tree / "sub") and back_b.isEnabled()

    def thumb(button):
        pos = QPointF(5, 5)
        p.view.mousePressEvent(QMouseEvent(QMouseEvent.MouseButtonPress, pos, pos, button, button, Qt.NoModifier))
    thumb(Qt.ForwardButton)
    assert p.cwd == str(tree / "zdir") and not fwd_b.isEnabled()
    thumb(Qt.BackButton)
    assert p.cwd == str(tree / "sub")


def test_alt_down_lists_back_and_forward(win, tree):  # noqa: F811
    """WP78: the history list by keyboard (by mouse: right click on ◀ / ▶)."""
    from PySide6.QtCore import QTimer
    from test_dnd import popup_closer
    p = win.left
    p.navigate(str(tree / "sub"))
    p.navigate(str(tree / "zdir"))
    back(win)  # in sub: back = tree, forward = zdir
    shown = []
    QTimer.singleShot(100, popup_closer(shown))
    key(win, Qt.Key_Down, Qt.AltModifier)
    assert shown == [[str(tree), "Forward", str(tree / "zdir")]]
    [x for x in p._history_menu(False, True).actions() if not x.isSeparator()][-1].trigger()
    assert p.cwd == str(tree / "zdir")
    win.set_active(win.right)  # no history there yet: no empty menu, a word in the status line
    key(win, Qt.Key_Down, Qt.AltModifier)
    assert len(shown) == 1 and win.right.status.text() == "No history yet"
