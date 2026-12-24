"""WP9: context menu and drag & drop. Drops are simulated with real QDropEvents."""
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QDragEnterEvent, QDropEvent

from conftest import wait_until
from ncmd.panel import menu_label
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
    assert texts == [menu_label(t) for t in ["View\tF3", "Open", "Open in new tab", "Open with…\tShift+Enter", "Edit\tF4", "Edit (built-in)…\tShift+F4", "Copy path\tCtrl+Shift+C", "Copy to clipboard\tCtrl+C", "Paste\tCtrl+V", "Compare files\tShift+F3", "Keep marks\tCtrl+S", "Restore marks\tCtrl+Shift+S", "Rename\tF2", "Copy\tF5", "Create link…\tCtrl+Shift+F5", "Move / Rename\tF6", "Multi-rename…\tCtrl+M",
                     "Pack…\tShift+F5", "Unpack…\tShift+F9", "Checksum…", "Properties…\t" + ("Cmd+I" if MAC else "Alt+Enter"),
                     "Name to terminal\tCtrl+Enter", "Path to terminal\tCtrl+Shift+Enter",
                     "Delete\tF8", "Delete permanently\tShift+F8"]]
    next(a for a in menu.actions() if a.text() == "Copy\tF5").trigger()
    assert called == ["copy"]


DIR_MENU = ["New directory\tF7", "Find files…\tCtrl+F", "Find duplicate files…\tCtrl+Shift+D",
            "Filter…\tCtrl+Shift+F", "", "Compare directories\tShift+F2", "Synchronize directories…\tCtrl+Shift+F2", "Undo\tCtrl+Z", "", "Terminal\tCtrl+T",
            "External terminal\tCtrl+Shift+T", "User commands…\tF12", "", "Settings…\tCtrl+,"]


def test_dir_menu_by_click_and_f9(win):
    """WP87: the commands without a selected file, on the clicked / the active panel."""
    from PySide6.QtTest import QTest
    for by_key, panel, before in ((False, win.right, win.left), (True, win.right, win.right),
                                  (False, win.left, win.right), (True, win.left, win.left)):
        shown = []
        win.activateWindow()  # the menu before took the focus offscreen; F9 needs an active window (macOS CI)
        assert QTest.qWaitForWindowActive(win)
        win.set_active(before)
        before.view.setFocus()
        QTimer.singleShot(100, popup_closer(shown))
        if by_key:
            QTest.keyClick(before.view, Qt.Key_F9)
        else:
            QTest.mouseClick(panel.menu_button, Qt.LeftButton)
        assert shown, f"no menu: {'F9' if by_key else 'click'}, {'left' if panel is win.left else 'right'}"
        assert shown == [[menu_label(t) for t in DIR_MENU]] and win.active is panel


def test_menu_labels_say_cmd_on_macos(win, monkeypatch):
    """WP54: macOS users press Cmd where the shortcut says Ctrl (Qt maps it)."""
    from ncmd import panel
    monkeypatch.setattr(panel, "MAC", True)
    texts = [a.text() for menu in (win._menu, win._dir_menu) for a in menu(win.left).actions()]
    assert "Copy to clipboard\tCmd+C" in texts and "Settings…\tCmd+," in texts
    assert not [t for t in texts if "Ctrl+" in t]
    assert panel.menu_label("Add current directory to favorites…\tCtrl+D").endswith("\tCmd+D")
    assert panel.menu_label("Undo: move 'Ctrl+C.txt'\tCtrl+Z") == "Undo: move 'Ctrl+C.txt'\tCmd+Z"  # a file name
    assert panel.menu_label("Drives (Ctrl+1 / Ctrl+2)") == "Drives (Cmd+1 / Cmd+2)"  # tooltip, no tab
    monkeypatch.setattr(panel, "MAC", False)
    assert panel.menu_label("Paste\tCtrl+V") == "Paste\tCtrl+V"


def test_names_with_ampersand_in_menus_and_tabs(win, tree, monkeypatch):
    """Qt takes a single & as the mark of a shortcut letter and leaves it out; && shows one."""
    from ncmd import favorites, panel
    folder = tree / "R&D"
    folder.mkdir()
    p = win.left
    assert p.navigate(str(folder)) and p.tab_bar.tabText(0) == "R&&D" and p.path_edit.text() == str(folder)
    p.navigate(str(tree))
    assert p._history_menu(False).actions()[0].text().endswith("R&&D")
    monkeypatch.setattr(p, "_part_at", lambda pos: (str(folder), "x"))
    assert "Copy path to 'R&&D'" in [a.text() for a in p._path_menu(QPoint(0, 0)).actions()]
    favorites.save([{"name": "A&B", "path": str(folder)}, {"name": "C&D", "children": []}])
    monkeypatch.setattr(panel, "drives", lambda: [("E&F", str(folder)), ("G&H", None)])
    texts = [a.text() for a in p._drive_menu().actions()]
    assert {"A&&B", "C&&D", "E&&F", "G&&H"} <= set(texts)
    p.restore_tabs([str(tree), str(folder)], 0)
    assert p.tab_bar.tabText(1) == "R&&D"


def test_menus_drop_a_path_typed_without_enter(win, tree):
    """The commands act on the panel's directory, so the path bar must show it, in search results too."""
    p = win.left
    for shows in (str(tree), f"Search results: {tree}"):
        if shows != str(tree):
            p.show_results([str(tree / "b.txt")])
        for open_menu in (lambda: win.dir_menu(p), p.drive_menu, lambda: win.context_menu(p, QPoint(5, 5))):
            shown = []
            p.path_edit.setText("/tmp/target")
            QTimer.singleShot(100, popup_closer(shown))
            open_menu()
            assert shown and p.path_edit.text() == shows
        p.path_edit.setText("/no/such/dir")
        p._path_entered()
        assert p.path_edit.text() == shows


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
