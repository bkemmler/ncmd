"""WP2: panel list, columns, sort order, navigation, hidden files, status line."""
import os
import shutil

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import wait_until
from ncmd.panel import Panel, format_size, split_name


def rows(panel, col=None):
    """Visible rows as file names (col=None) or display texts of one column."""
    root = panel.view.rootIndex()
    out = []
    for r in range(panel.proxy.rowCount(root)):
        idx = panel.proxy.index(r, col or 0, root)
        out.append(panel.name_of(idx) if col is None else idx.data())
    return out


def loaded(panel, n):
    wait_until(lambda: len(rows(panel)) == n)
    return panel


def test_split_name():
    assert split_name("archive.tar.gz", False) == ("archive.tar", "gz")
    assert split_name(".bashrc", False) == (".bashrc", "")
    assert split_name("README", False) == ("README", "")
    assert split_name("my.dir", True) == ("my.dir", "")


def test_format_size():
    assert format_size(10) == "10 B"
    assert format_size(2000) == "2.0 KB"
    assert format_size(5 * 1024**3) == "5.0 GB"


def test_columns_and_default_sort(qapp, tree):
    p = loaded(Panel(str(tree)), 6)  # .., sub, zdir, a.py, archive.tar.gz, b.txt
    assert rows(p) == ["..", "sub", "zdir", "a.py", "archive.tar.gz", "b.txt"]
    assert rows(p, 0)[3:] == ["a", "archive.tar", "b"]
    assert rows(p, 1)[3:] == ["py", "gz", "txt"]
    assert rows(p, 2)[1] == "<DIR>"
    assert rows(p, 2)[5] == "10 B"
    assert p.proxy.headerData(1, Qt.Horizontal) == "Ext"


def test_sort_by_ext_size_and_descending_keeps_dirs_on_top(qapp, tree):
    p = loaded(Panel(str(tree)), 6)
    p.view.sortByColumn(1, Qt.AscendingOrder)
    assert rows(p)[3:] == ["archive.tar.gz", "a.py", "b.txt"]
    p.view.sortByColumn(2, Qt.DescendingOrder)
    assert rows(p)[0] == ".."
    assert set(rows(p)[1:3]) == {"sub", "zdir"}
    assert rows(p)[3:] == ["a.py", "b.txt", "archive.tar.gz"]


def test_sort_follows_changed_and_renamed_files(qapp, tree):
    """The sort keys are kept per file: a change must not leave an old one behind."""
    p = loaded(Panel(str(tree)), 6)
    p.view.sortByColumn(2, Qt.AscendingOrder)
    assert rows(p)[3:] == ["archive.tar.gz", "b.txt", "a.py"]
    (tree / "archive.tar.gz").write_bytes(b"x" * 5000)
    (tree / "new").touch()  # Qt reads the sizes again when the directory changes
    wait_until(lambda: rows(p)[3:] == ["new", "b.txt", "a.py", "archive.tar.gz"])
    p.view.sortByColumn(0, Qt.AscendingOrder)
    assert rows(p)[3:] == ["a.py", "archive.tar.gz", "b.txt", "new"]
    os.rename(tree / "a.py", tree / "z.py")
    wait_until(lambda: rows(p)[3:] == ["archive.tar.gz", "b.txt", "new", "z.py"])


def test_each_hit_list_is_sorted_by_its_own_names(qapp, tmp_path):
    """The sort keys of an earlier list must not order the next one, nor what is left after deleting."""
    for name in "abcdef":
        (tmp_path / name).touch()
    p = loaded(Panel(str(tmp_path)), 7)

    def hits(names):
        p.show_results([str(tmp_path / name) for name in names])
        return "".join(rows(p))

    assert hits("abc") == "abc"
    p.go_up()
    loaded(p, 7)
    assert hits("fed") == "def"
    assert hits("bca") == "abc"  # one list directly after the other
    (tmp_path / "b").unlink()
    p.results.prune()
    p.proxy.invalidate()
    assert "".join(rows(p)) == "ac"


def test_cursor_starts_on_dotdot(qapp, tree):
    p = loaded(Panel(str(tree)), 6)
    wait_until(lambda: p.name_of(p.view.currentIndex()) == "..")


def test_missing_start_dir_falls_back_to_home(qapp, tree):
    p = Panel(str(tree / "gone"))  # command line typo, fixed start dir on an unplugged stick
    assert p.cwd == os.path.expanduser("~")
    p.go_up()  # used to fail with cwd None


def test_enter_and_backspace(qapp, tree):
    p = loaded(Panel(str(tree)), 6)
    p.view.setCurrentIndex(p.proxy.index(1, 0, p.view.rootIndex()))  # sub
    QTest.keyClick(p.view, Qt.Key_Return)
    assert p.cwd == str(tree / "sub")
    loaded(p, 2)  # .., inner.txt
    QTest.keyClick(p.view, Qt.Key_Backspace)
    assert p.cwd == str(tree)
    wait_until(lambda: p.name_of(p.view.currentIndex()) == "sub")  # cursor back on the dir we left


def test_enter_on_dotdot_goes_up(qapp, tree):
    p = loaded(Panel(str(tree / "sub")), 2)
    wait_until(lambda: p.name_of(p.view.currentIndex()) == "..")
    QTest.keyClick(p.view, Qt.Key_Return)
    assert p.cwd == str(tree)


def test_hidden_toggle(qapp, tree):
    p = loaded(Panel(str(tree)), 6)
    p.toggle_hidden()
    wait_until(lambda: ".hidden" in rows(p))
    p.toggle_hidden()
    wait_until(lambda: ".hidden" not in rows(p))


def test_status_counts_items_without_dotdot_and_shows_free_space(qapp, tree, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda path: shutil._ntuple_diskusage(100, 50, 5 * 1024 ** 3))
    p = loaded(Panel(str(tree)), 6)
    wait_until(lambda: p.status.text() == "5 items · 5.0 GB free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: (_ for _ in ()).throw(OSError("gone")))
    p.update_status()
    assert p.status.text() == "5 items"


def test_path_bar(qapp, tree):
    p = loaded(Panel(str(tree)), 6)
    p.path_edit.setText(str(tree / "sub"))
    p._path_entered()
    assert p.cwd == str(tree / "sub")
    p.path_edit.setText(str(tree / "missing"))
    p._path_entered()
    assert p.cwd == str(tree / "sub")
    assert p.path_edit.text() == str(tree / "sub")
    assert "Not a directory" in p.status.text()


def point_at(edit, index):
    """A point in the line edit whose text cursor position is index."""
    y = edit.height() // 2
    return next(QPoint(x, y) for x in range(edit.width()) if edit.cursorPositionAt(QPoint(x, y)) == index)


def test_click_on_a_path_part_goes_there_right_click_copies(qapp, tree):
    p = loaded(Panel(str(tree / "sub")), 2)
    p.resize(3000, 300)  # the whole path visible
    p.show()
    edit = p.path_edit
    text = edit.text()
    inside_tree = text.rindex(os.sep) - 1  # last letter of the tree folder's name
    assert p._part_at(point_at(edit, 0))[0] == os.path.splitdrive(text)[0] + os.sep  # root: "/" or "C:\"

    menu = p._path_menu(point_at(edit, inside_tree))
    labels = [a.text() for a in menu.actions()]
    assert labels[:2] == ["Copy path", f"Copy path to '{tree.name}'"]
    menu.actions()[1].trigger()
    assert QApplication.clipboard().text() == str(tree)
    menu.actions()[0].trigger()
    assert QApplication.clipboard().text() == str(tree / "sub")
    assert "Copy path to" not in [a.text() for a in p._path_menu(point_at(edit, len(text) - 1)).actions()]

    QTest.mouseClick(edit, Qt.LeftButton, pos=point_at(edit, len(text) - 1))  # last part: edit, stay
    assert p.cwd == str(tree / "sub")
    p.view.setFocus()
    QTest.mouseClick(edit, Qt.LeftButton, pos=point_at(edit, inside_tree))
    assert p.cwd == str(tree)
    wait_until(lambda: p.name_of(p.view.currentIndex()) == "sub")  # cursor on the folder we came from


def test_new_file_appears(qapp, tree):
    p = loaded(Panel(str(tree)), 6)
    (tree / "new.md").write_text("")
    wait_until(lambda: "new.md" in rows(p), timeout=5)
