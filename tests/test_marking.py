"""WP3: marking (Insert, Space, Ctrl/Shift-click, +/- pattern) and quick search."""
import os
import unicodedata

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem

from conftest import wait_until
from ncmd.panel import MARK_COLOR, MARK_CURSOR_COLOR, Panel
from test_panel import loaded


@pytest.fixture
def panel(qapp, tree):
    p = loaded(Panel(str(tree)), 6)  # .., sub, zdir, a.py, archive.tar.gz, b.txt
    p.resize(600, 400)
    p.show()
    wait_until(lambda: p.name_of(p.view.currentIndex()) == "..")
    yield p
    p.close()


def at(p, row):
    return p.proxy.index(row, 0, p.view.rootIndex())


def cursor(p):
    return p.name_of(p.view.currentIndex())


def marked(p):
    return sorted(os.path.basename(path) for path in p.marked_paths())


def test_insert_marks_and_moves_down_but_skips_dotdot(panel):
    QTest.keyClick(panel.view, Qt.Key_Insert)  # on '..': no mark, cursor moves
    assert marked(panel) == [] and cursor(panel) == "sub"
    QTest.keyClick(panel.view, Qt.Key_Insert)
    QTest.keyClick(panel.view, Qt.Key_Insert)
    assert marked(panel) == ["sub", "zdir"] and cursor(panel) == "a.py"
    QTest.keyClick(panel.view, Qt.Key_Up)  # moving the cursor keeps marks
    QTest.keyClick(panel.view, Qt.Key_Insert)  # toggles zdir off again
    assert marked(panel) == ["sub"]


def test_space_marks_and_cursor_stays(panel):
    panel.view.setCurrentIndex(at(panel, 5))  # b.txt
    QTest.keyClick(panel.view, Qt.Key_Space)
    assert marked(panel) == ["b.txt"] and cursor(panel) == "b.txt"
    QTest.keyClick(panel.view, Qt.Key_Space)
    assert marked(panel) == []


def test_marked_rows_are_highlighted(panel):
    panel.toggle_mark(at(panel, 3))
    assert at(panel, 3).data(Qt.ForegroundRole) == MARK_COLOR
    assert at(panel, 3).data(Qt.FontRole).bold()
    assert at(panel, 4).data(Qt.ForegroundRole) != MARK_COLOR

    def text_colour(row):  # what the delegate paints the name in
        option = QStyleOptionViewItem()
        option.initFrom(panel.view)
        if panel.view.selectionModel().isSelected(at(panel, row)):  # the view sets this before painting
            option.state |= QStyle.State_Selected
        panel.view.itemDelegate().initStyleOption(option, at(panel, row))
        role = QPalette.HighlightedText if option.state & QStyle.State_Selected else QPalette.Text
        return option.palette.color(role)
    panel.view.setCurrentIndex(at(panel, 3))  # the cursor on the marked row: light red, not the theme's white
    assert text_colour(3) == MARK_CURSOR_COLOR
    panel.view.setCurrentIndex(at(panel, 4))  # unmarked row under the cursor keeps the theme colour
    assert text_colour(4) != MARK_CURSOR_COLOR


def test_status_shows_count_and_size(panel):
    panel.toggle_mark(at(panel, 3))  # a.py 2000 B
    panel.toggle_mark(at(panel, 5))  # b.txt 10 B
    assert panel.status.text() == "2 marked, 2.0 KB"
    panel.toggle_mark(at(panel, 3))
    assert panel.status.text() == "1 marked, 10 B"


def test_pattern_marks_files_only_and_unmarks(panel):
    panel.mark_pattern("*")
    assert marked(panel) == ["a.py", "archive.tar.gz", "b.txt"]
    panel.mark_pattern("*.txt *.py", mark=False)
    assert marked(panel) == ["archive.tar.gz"]
    panel.mark_pattern("*.TXT B*")  # case does not matter, on Linux too
    assert marked(panel) == ["archive.tar.gz", "b.txt"]


def test_unmark_pattern_reaches_dirs(panel):
    panel.toggle_mark(at(panel, 1))  # sub
    panel.mark_pattern("*")
    panel.mark_pattern("s*", mark=False)
    assert marked(panel) == ["a.py", "archive.tar.gz", "b.txt"]
    panel.toggle_mark(at(panel, 2))  # zdir
    panel.mark_pattern("*", mark=False)  # `-` Enter
    assert marked(panel) == []


def test_pattern_matches_decomposed_umlauts(qapp, tree):
    (tree / "Müller.pdf").write_text("")  # NFD, as macOS often stores names
    p = loaded(Panel(str(tree)), 7)
    p.mark_pattern("mü*")  # typed: NFC, lower case
    assert [unicodedata.normalize("NFC", n) for n in marked(p)] == ["Müller.pdf"]  # Qt on macOS gives NFC names
    p.close()


def test_plus_minus_keys_open_pattern_dialog(panel, monkeypatch):
    calls = []
    monkeypatch.setattr(panel, "ask_pattern", calls.append)
    QTest.keyClicks(panel.view, "+")
    QTest.keyClicks(panel.view, "-")
    assert calls == [True, False]


def test_star_cycles_files_then_everything(panel):
    files, everything = ["a.py", "archive.tar.gz", "b.txt"], ["a.py", "archive.tar.gz", "b.txt", "sub", "zdir"]
    panel.toggle_mark(at(panel, 1))  # sub
    panel.toggle_mark(at(panel, 3))  # a.py
    for want in (files, everything, files, everything):  # '..' never
        QTest.keyClicks(panel.view, "*")
        assert marked(panel) == want
    assert panel.status.text().startswith("5 marked")
    panel.toggle_mark(at(panel, 3))  # not all files any more: back to all files
    QTest.keyClicks(panel.view, "*")
    assert marked(panel) == files


def test_plus_suggests_the_cursor_files_type(panel):
    for row, pattern in ((0, "*"), (1, "*"), (3, "*.py"), (4, "*.gz")):  # .., sub, a.py, archive.tar.gz
        panel.view.setCurrentIndex(at(panel, row))
        assert panel.cursor_pattern() == pattern


def test_plus_suggestion_escapes_odd_extensions(qapp, tree):
    """WP62: `[` in a type is escaped, a type with a space gets `*`."""
    for name in ("a.draft 2", "2", "b.draft", "x.[1]", "x.1"):
        (tree / name).write_text("")
    p = loaded(Panel(str(tree)), 11)
    rows = {p.name_of(at(p, r)): r for r in range(p.proxy.rowCount(p.view.rootIndex()))}
    p.view.setCurrentIndex(at(p, rows["a.draft 2"]))
    assert p.cursor_pattern() == "*"
    p.view.setCurrentIndex(at(p, rows["x.[1]"]))
    assert p.cursor_pattern() == "*.[[]1]"
    p.mark_pattern(p.cursor_pattern())  # what `+` Enter does
    assert marked(p) == ["x.[1]"]
    p.close()


def test_marks_cleared_on_navigate(panel, tree):
    panel.toggle_mark(at(panel, 3))
    panel.navigate(str(tree / "sub"))
    assert marked(panel) == []


def click(p, row, mods):
    QTest.mouseClick(p.view.viewport(), Qt.LeftButton, mods, p.view.visualRect(at(p, row)).center())


def test_ctrl_click_toggles_shift_click_marks_range(panel):
    click(panel, 3, Qt.ControlModifier)
    assert marked(panel) == ["a.py"] and cursor(panel) == "a.py"
    click(panel, 3, Qt.ControlModifier)
    assert marked(panel) == []
    panel.view.setCurrentIndex(at(panel, 0))
    click(panel, 2, Qt.ShiftModifier)  # '..' to zdir: '..' is never marked
    assert marked(panel) == ["sub", "zdir"]
    click(panel, 5, Qt.NoModifier)  # plain click only moves the cursor
    assert marked(panel) == ["sub", "zdir"] and cursor(panel) == "b.txt"


def test_quick_search_jumps_without_marking(panel):
    QTest.keyClicks(panel.view, "b")
    assert cursor(panel) == "b.txt"
    QTest.qWait(QApplication.keyboardInputInterval() + 50)  # start a new search, not "b" + "ar"
    QTest.keyClicks(panel.view, "ar")
    assert cursor(panel) == "archive.tar.gz"
    assert marked(panel) == []
