"""WP9: context menu and drag & drop. Drops are simulated with real QDropEvents."""
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QDragEnterEvent, QDropEvent

from conftest import wait_until
from test_main import MAC, win  # noqa: F401 (fixture)

# left panel = tree: .., sub, zdir, a.py, archive.tar.gz, b.txt ; right panel = tree/sub
ZDIR, A_PY, B_TXT = 2, 3, 5


def row(panel, r):
    return panel.proxy.index(r, 0, panel.view.rootIndex())


def mime(*paths):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return m


def drop(panel, data, pos=None, mods=Qt.NoModifier):
    """Drop at pos (default: empty area below the rows). Returns True if accepted."""
    view = panel.view
    pos = pos or QPointF(10, view.viewport().height() - 5)
    ev = QDropEvent(pos, Qt.CopyAction | Qt.MoveAction, data, Qt.LeftButton, mods)
    view.dropEvent(ev)
    return ev.isAccepted()


def test_drag_paths_cursor_or_marks(win, tree):
    left = win.left
    left.view.setCurrentIndex(row(left, 0))
    assert left.view.drag_paths() == []  # '..'
    left.view.setCurrentIndex(row(left, B_TXT))
    assert left.view.drag_paths() == [str(tree / "b.txt")]
    left.toggle_mark(row(left, A_PY))
    assert left.view.drag_paths() == [str(tree / "b.txt")]  # dragged item is not marked
    left.toggle_mark(row(left, B_TXT))
    assert left.view.drag_paths() == [str(tree / "a.py"), str(tree / "b.txt")]


def test_drop_copies_into_panel_dir_and_unmarks_source(win, tree):
    win.left.toggle_mark(row(win.left, B_TXT))
    assert drop(win.right, mime(tree / "b.txt"))
    wait_until(lambda: (tree / "sub" / "b.txt").exists())
    assert (tree / "b.txt").exists()
    wait_until(lambda: not win.left.proxy.marked)


def test_shift_drop_moves(win, tree):
    assert drop(win.right, mime(tree / "b.txt"), mods=Qt.ShiftModifier)
    wait_until(lambda: not (tree / "b.txt").exists())
    assert (tree / "sub" / "b.txt").exists()


def test_drop_on_directory_row_goes_into_it(win, tree):
    pos = QPointF(win.left.view.visualRect(row(win.left, ZDIR)).center())
    assert drop(win.left, mime(tree / "b.txt"), pos)
    wait_until(lambda: (tree / "zdir" / "b.txt").exists())


def test_drop_into_own_folder_or_onto_itself_is_ignored(win, tree):
    assert not drop(win.left, mime(tree / "b.txt"))
    pos = QPointF(win.left.view.visualRect(row(win.left, ZDIR)).center())
    assert not drop(win.left, mime(tree / "zdir"), pos)


def test_non_local_urls_are_refused(win):
    data = QMimeData()
    data.setUrls([QUrl("https://example.com/x.txt")])
    ev = QDragEnterEvent(QPoint(5, 5), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)  # 6.11 (CI): no QPointF
    win.right.view.dragEnterEvent(ev)
    assert not ev.isAccepted()
    assert not drop(win.right, data)


def test_context_menu_entries_call_handlers(win, monkeypatch):
    called = []
    monkeypatch.setattr(win, "copy_items", lambda: called.append("copy"))
    menu = win._menu(win.left)
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == ["View\tF3", "Open", "Open in new tab", "Open with…\tShift+Enter", "Edit\tF4", "Edit (built-in)…\tShift+F4", "Copy path\tCtrl+Shift+C", "Copy to clipboard\tCtrl+C", "Paste\tCtrl+V", "Compare directories\tShift+F2", "Compare files\tShift+F3", "Find files…\tCtrl+F", "Filter…\tCtrl+Shift+F", "Connect to server (SSH)…", "Rename\tF2", "Copy\tF5", "Move / Rename\tF6", "Multi-rename…\tCtrl+M", "Undo\tCtrl+Z", "New directory\tF7",
                     "Pack…\tShift+F5", "Unpack…\tShift+F9", "Checksum…", "Properties…\t" + ("Ctrl+I" if MAC else "Alt+Enter"), "Terminal\tCtrl+T",
                     "Name to terminal\tCtrl+Enter", "Path to terminal\tCtrl+Shift+Enter", "External terminal\tCtrl+Shift+T",
                     "Delete\tF8", "Delete permanently\tShift+F8", "Settings…\tCtrl+,"]
    next(a for a in menu.actions() if a.text() == "Copy\tF5").trigger()
    assert called == ["copy"]


def popup_closer(shown):
    """Timer slot: note the open popup menu's entries and close it (PySide 6.12 ignores a patched QMenu.exec)."""
    def close():
        menu = QApplication.activePopupWidget()
        if menu:
            shown.append([a.text() for a in menu.actions()])
            menu.close()
    return close


def test_shift_f10_opens_the_context_menu(win):  # noqa: F811
    """WP78: the context menu by keyboard, also without a Menu key."""
    from PySide6.QtTest import QTest
    shown = []
    win.set_active(win.right)
    win.right.view.setFocus()
    QTimer.singleShot(100, popup_closer(shown))
    QTest.keyClick(win.right.view, Qt.Key_F10, Qt.ShiftModifier)
    assert shown and "View\tF3" in shown[0] and win.active is win.right
