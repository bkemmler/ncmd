"""WP53: panel filter (Ctrl+Shift+F) shows only matching files; folders and '..' stay."""
import os

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog

from conftest import wait_until
from ncmd import search
from ncmd.panel import menu_label
from test_main import key, win  # noqa: F401 (fixture)
from test_marking import at, cursor, marked, panel  # noqa: F401 (fixture)


def names(p):
    return [p.name_of(at(p, r)) for r in range(p.proxy.rowCount(p.view.rootIndex()))]


def test_filter_hides_files_drops_their_marks_and_esc_clears(panel):  # noqa: F811
    panel.toggle_mark(at(panel, 3))  # a.py
    panel.toggle_mark(at(panel, 5))  # b.txt
    panel.set_name_filter("*.TXT *.gz")  # case ignored, several patterns
    assert names(panel) == ["..", "sub", "zdir", "archive.tar.gz", "b.txt"]
    assert marked(panel) == ["b.txt"]  # a.py hidden: unmarked
    assert panel.status.text() == "Filter *.TXT *.gz · 1 marked, 10 B"
    panel.clear_marks()
    assert panel.status.text() == "Filter *.TXT *.gz · 4 of 5 items"
    QTest.keyClick(panel.view, Qt.Key_Escape)
    assert names(panel) == ["..", "sub", "zdir", "a.py", "archive.tar.gz", "b.txt"]
    assert panel.filter_text == "" and not panel.status.text().startswith("Filter")


def test_marking_keys_act_on_shown_items_only(panel):  # noqa: F811
    panel.set_name_filter("*.py")
    QTest.keyClicks(panel.view, "*")
    assert marked(panel) == ["a.py"]
    QTest.keyClicks(panel.view, "*")
    assert marked(panel) == ["a.py", "sub", "zdir"]
    panel.mark_pattern("*", mark=False)
    panel.mark_pattern("*")
    assert marked(panel) == ["a.py"]


def test_cursor_on_a_hidden_file_moves_to_a_shown_one(panel):  # noqa: F811
    panel.view.setCurrentIndex(at(panel, 5))  # b.txt
    panel.set_name_filter("*.py")
    assert cursor(panel) == "a.py"


def test_leaving_the_directory_clears_the_filter(panel, tree):  # noqa: F811
    panel.set_name_filter("*.py")
    panel.navigate(str(tree / "sub"))
    assert panel.filter_text == ""
    wait_until(lambda: "inner.txt" in names(panel))
    panel.go_up()
    wait_until(lambda: "b.txt" in names(panel))  # not restored on return


def test_dialog_prefill_and_empty_input_clears(panel, monkeypatch):  # noqa: F811
    seen, answer = [], ["*.py", True]
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, text: (seen.append(text), tuple(answer))[1])
    panel.view.setCurrentIndex(at(panel, 4))  # archive.tar.gz
    panel.ask_filter()
    assert seen == ["*.gz"] and names(panel)[-1] == "a.py"
    answer[0] = "  "
    panel.ask_filter()
    assert seen[-1] == "*.py" and panel.filter_text == "" and "b.txt" in names(panel)
    answer[1] = False
    panel.ask_filter()  # Esc in the dialog: nothing changes
    assert panel.filter_text == ""


def test_window_key_menu_and_find_mark_all(win, tree, monkeypatch):  # noqa: F811
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, text: ("*.py", True))
    p = win.active
    key(win, Qt.Key_F, Qt.ControlModifier | Qt.ShiftModifier)
    assert p.filter_text == "*.py"
    assert menu_label("Filter…\tCtrl+Shift+F") in [a.text() for a in win._dir_menu(p).actions()]
    hit = str(tree / "b.txt")
    monkeypatch.setattr(search, "run", lambda parent, root, hidden: [hit])
    win.find_files()
    assert p.filter_text == "" and p.marked_paths() == [os.path.normpath(hit)]
