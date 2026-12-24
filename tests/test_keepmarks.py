"""WP82: Ctrl+S keeps a directory's marks, Ctrl+Shift+S marks them again."""
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from conftest import wait_until
from ncmd.panel import Panel, menu_label
from test_fkeys import dialogs  # noqa: F401 (fixture)
from test_main import key, win  # noqa: F401 (fixture)
from test_marking import marked
from test_results import show


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch):
    monkeypatch.setattr(Panel, "kept_marks", {})


def keep(win):
    key(win, Qt.Key_S, Qt.ControlModifier)
    return win.active.status.text()


def restore(win):
    key(win, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
    return win.active.status.text()


def mark(p, *rel):
    p.set_marks({os.path.join(p.cwd, *r.split("/")) for r in rel})


def shown(p):
    return {os.path.basename(path) for _, path in p._items(dirs=True)}


def test_restored_after_copy_as_often_as_wanted(win, tree, dialogs):  # noqa: F811
    p = win.left
    mark(p, "a.py", "b.txt")
    assert keep(win) == "2 marks kept" and marked(p) == ["a.py", "b.txt"]
    dialogs["text"] = str(tree / "zdir")
    key(win, Qt.Key_F5)
    assert sorted(os.listdir(tree / "zdir")) == ["a.py", "b.txt"] and marked(p) == []
    win.activateWindow()  # the F5 progress dialog took the focus offscreen
    QTest.qWaitForWindowActive(win)
    p.view.setFocus()
    assert restore(win) == "2 marks restored" and marked(p) == ["a.py", "b.txt"]
    mark(p, "sub")
    assert restore(win) == "2 marks restored" and marked(p) == ["a.py", "b.txt"]  # replaces, does not add


def test_one_mark_is_singular(win):  # noqa: F811
    mark(win.left, "a.py")
    assert keep(win) == "1 mark kept" and restore(win) == "1 mark restored"


def test_other_directory_and_other_panel(win, tree):  # noqa: F811
    p = win.left
    mark(p, "sub", "b.txt")
    keep(win)
    p.navigate(str(tree / "sub"))
    wait_until(lambda: "inner.txt" in shown(p))
    mark(p, "inner.txt")
    assert restore(win) == "No marks kept for this directory" and marked(p) == ["inner.txt"]
    p.navigate(str(tree))
    wait_until(lambda: "b.txt" in shown(p))
    assert restore(win) == "2 marks restored" and marked(p) == ["b.txt", "sub"]
    win.right.navigate(str(tree))
    wait_until(lambda: "b.txt" in shown(win.right))
    key(win, Qt.Key_Tab)
    assert restore(win) == "2 marks restored" and marked(win.right) == ["b.txt", "sub"]


def test_second_keep_replaces_empty_keep_does_not(win):  # noqa: F811
    p = win.left
    mark(p, "a.py", "b.txt")
    keep(win)
    mark(p, "zdir")
    keep(win)
    p.clear_marks()
    assert keep(win) == "Nothing marked, nothing kept"
    restore(win)
    assert marked(p) == ["zdir"]


def test_missing_hidden_and_subfolders_are_counted(win, tree):  # noqa: F811
    p = win.left
    mark(p, "a.py", "b.txt", "archive.tar.gz", "sub/inner.txt")
    keep(win)
    (tree / "archive.tar.gz").unlink()
    wait_until(lambda: "archive.tar.gz" not in shown(p))
    p.set_name_filter("*.py")
    assert restore(win) == "2 marks restored · 1 missing · 1 hidden · 1 in subfolders"
    assert marked(p) == ["a.py", "inner.txt"]
    p.set_name_filter("")
    assert restore(win) == "3 marks restored · 1 missing · 1 in subfolders"  # the set stayed complete
    assert marked(p) == ["a.py", "b.txt", "inner.txt"]


def test_nothing_left_to_restore_keeps_the_marks(win, tree):  # noqa: F811
    p = win.left
    mark(p, "b.txt")
    keep(win)
    (tree / "b.txt").rename(tree / "c.txt")
    wait_until(lambda: "c.txt" in shown(p))
    mark(p, "a.py")
    assert restore(win) == "No marks restored · 1 missing" and marked(p) == ["a.py"]


def test_refused_in_search_results(win, tree, monkeypatch):  # noqa: F811
    p = win.left
    mark(p, "a.py")
    keep(win)
    show(win, tree, monkeypatch, "sub/inner.txt", "b.txt")
    p.view.setFocus()
    p.cycle_marks()
    assert keep(win) == "Not in search results" and restore(win) == "Not in search results"
    assert marked(p) == ["b.txt", "inner.txt"]
    assert Panel.kept_marks == {str(tree): {str(tree / "a.py")}}
    assert entries(win) == [False, False]


def entries(win):
    menu = {a.text(): a.isEnabled() for a in win._menu(win.active).actions()}
    return [menu[menu_label(t)] for t in ("Keep marks\tCtrl+S", "Restore marks\tCtrl+Shift+S")]


def test_menu(win):  # noqa: F811
    p = win.left
    assert entries(win) == [False, False]
    mark(p, "a.py")
    assert entries(win) == [True, False]
    menu = win._menu(p)
    next(a for a in menu.actions() if a.text().startswith("Keep marks")).trigger()
    p.clear_marks()
    assert entries(win) == [False, True]
    menu = win._menu(p)
    next(a for a in menu.actions() if a.text().startswith("Restore marks")).trigger()
    assert marked(p) == ["a.py"]
