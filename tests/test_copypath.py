"""WP33: Ctrl+Shift+C copies the full paths of the marks (else the cursor item) to the clipboard."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from test_main import key, win  # noqa: F401 (fixture)

CTRL_SHIFT = Qt.ControlModifier | Qt.ShiftModifier


def cursor_to(panel, row):
    panel.view.setCurrentIndex(panel.proxy.index(row, 0, panel.view.rootIndex()))


def test_cursor_item(win, tree):  # noqa: F811
    cursor_to(win.left, 5)  # b.txt
    key(win, Qt.Key_C, CTRL_SHIFT)
    assert QApplication.clipboard().text() == str(tree / "b.txt")
    assert win.left.status.text() == "Copied 1 path(s)"


def test_marked_items_one_per_line(win, tree):  # noqa: F811
    cursor_to(win.left, 1)  # sub
    key(win, Qt.Key_Insert)
    key(win, Qt.Key_Insert)  # zdir
    key(win, Qt.Key_C, CTRL_SHIFT)
    assert QApplication.clipboard().text() == f"{tree / 'sub'}\n{tree / 'zdir'}"


def test_dotdot_never_copied(win):  # noqa: F811
    QApplication.clipboard().setText("before")
    cursor_to(win.left, 0)  # ..
    key(win, Qt.Key_C, CTRL_SHIFT)
    assert QApplication.clipboard().text() == "before"


def test_context_menu_entry(win, tree):  # noqa: F811
    cursor_to(win.left, 5)
    next(a for a in win._menu(win.left).actions() if a.text() == "Copy path\tCtrl+Shift+C").trigger()
    assert QApplication.clipboard().text() == str(tree / "b.txt")
