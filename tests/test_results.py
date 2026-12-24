"""WP71: Find files hits as a list in the panel - relative paths, F3/F5/F8 on them, Backspace back."""
import os

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from conftest import wait_until
from ncmd import main, search
from test_fkeys import dialogs  # noqa: F401 (fixture)
from test_history import back  # Alt+← / Cmd+[ on macOS
from test_main import key, win  # noqa: F401 (fixture)


def names(p):
    return [p.name_of(p.proxy.index(r, 0)) for r in range(p.proxy.rowCount())]


def show(win, tree, monkeypatch, *rel):
    hits = tuple(str(tree.joinpath(*r.split("/"))) for r in rel)
    monkeypatch.setattr(search, "run", lambda parent, root, hidden: hits)
    win.find_files()
    return win.left


def test_dialog_button_returns_a_tuple(qapp, tree):
    d = search.SearchDialog(str(tree), False)
    d.show()
    assert not d.in_panel.isEnabled()
    d.pattern.setText("*.txt")
    d.start()
    wait_until(lambda: d.status.text() == "2 found")
    d.in_panel.click()
    assert isinstance(d.chosen, tuple) and len(d.chosen) == 2 and not d.isVisible()


def test_list_shows_relative_paths_and_backspace_returns(win, tree, monkeypatch):
    p = show(win, tree, monkeypatch, "sub/inner.txt", "b.txt")
    assert p.results and p.cwd == str(tree) and p.path_edit.text() == f"Search results: {tree}"
    assert names(p) == ["b.txt", os.path.join("sub", "inner.txt")]  # sorted by the relative path, no '..'
    assert p.proxy.index(1, 1).data() == "txt" and p.proxy.index(0, 2).data() == "10 B"
    assert p.status.text().startswith("2 search results")
    p.view.setCurrentIndex(p.proxy.index(0, 0))
    key(win, Qt.Key_Backspace)  # back to the search root, cursor on the file lying right there
    assert p.results is None and p.cwd == str(tree) and p.back == []
    wait_until(lambda: p.name_of(p.view.currentIndex()) == "b.txt")


def test_f3_f5_f8_and_marks(win, tree, monkeypatch, dialogs):  # noqa: F811
    p = show(win, tree, monkeypatch, "sub/inner.txt", "b.txt")
    opened = []
    monkeypatch.setattr(main.viewer, "open_window", lambda path, parent: opened.append(path))
    p.view.setCurrentIndex(p.proxy.index(1, 0))
    key(win, Qt.Key_F3)
    assert opened == [str(tree / "sub" / "inner.txt")]
    p.cycle_marks()  # `*`: every hit
    assert len(p.proxy.marked) == 2 and "in subfolders" in p.status.text()
    dialogs["text"] = str(tree / "zdir")
    key(win, Qt.Key_F5)  # flat into the target, the list stays
    assert sorted(os.listdir(tree / "zdir")) == ["b.txt", "inner.txt"] and len(names(p)) == 2
    trashed = []
    monkeypatch.setattr(main.QFile, "moveToTrash", lambda path: trashed.append(path) or os.remove(path) or True)
    p.view.setCurrentIndex(p.proxy.index(0, 0))
    win.activateWindow()  # the F5 progress dialog took the focus offscreen
    QTest.qWaitForWindowActive(win)
    p.view.setFocus()
    key(win, Qt.Key_F8)  # the deleted hit leaves the list
    assert trashed == [str(tree / "b.txt")] and names(p) == [os.path.join("sub", "inner.txt")]


def test_blocked_commands_and_navigation_leaves(win, tree, monkeypatch, dialogs):  # noqa: F811
    p = show(win, tree, monkeypatch, "sub/inner.txt")
    menu = {a.text().split("\t")[0]: a.isEnabled()
            for m in (win._menu, win._dir_menu) for a in m(p).actions()}
    assert not any(menu[k] for k in ("Rename", "Multi-rename…", "New directory", "Pack…", "Paste", "Filter…"))
    assert menu["Copy"] and menu["Delete"] and menu["Properties…"]
    key(win, Qt.Key_F7)
    key(win, Qt.Key_F2)
    assert dialogs["asked"] == [] and p.results
    p.view.setCurrentIndex(p.proxy.index(0, 0))
    back(win)  # history back = back to the search root too
    assert p.results is None and p.cwd == str(tree)
    show(win, tree, monkeypatch, "sub/inner.txt")
    p.navigate(str(tree / "zdir"))  # any navigation leaves the list; the history holds the root, not the list
    assert p.results is None and p.back[-1] == (str(tree), "..")


def test_compare_dirs_refused_in_results(win, tree, monkeypatch):
    p = show(win, tree, monkeypatch, "sub/inner.txt")
    win.right.navigate(str(tree / "zdir"))
    win.set_active(p)
    win.compare_dirs()  # would mark cwd files the list does not show
    assert not p.proxy.marked and not win.right.proxy.marked and "not in search results" in p.status.text()


def test_tab_keeps_the_root_not_the_list(win, tree, monkeypatch):
    p = show(win, tree, monkeypatch, "sub/inner.txt")
    p.cycle_marks()
    key(win, Qt.Key_N, Qt.ControlModifier)
    assert p.tab == 1 and p.results is None and p.cwd == str(tree) and not p.proxy.marked
    p.switch_tab(0)
    assert p.results is None and p.cwd == str(tree) and not p.proxy.marked
