"""WP85: find duplicate files. The trash is a stand-in (deletes for real, inside tmp_path)."""
import os

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from conftest import posix_only, wait_until
from ncmd import dupes
from ncmd.settingsdlg import settings
from test_main import win # noqa: F401 (fixture)

A, B = b"a" * 3000, b"b" * 3000


def put(path, data, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (mtime, mtime))
    return str(path)


@pytest.fixture
def data(tmp_path):
    """Two groups: 3 × 3000 B (one.bin is the oldest) and 2 × 5000 B; other.bin only has the size of the first."""
    root = tmp_path / "data"
    put(root / "one.bin", A, 1000)
    put(root / "sub" / "two.bin", A, 2000)
    put(root / "sub" / "deep" / "three.bin", A, 3000)
    put(root / "other.bin", B, 1000)
    put(root / "big1.iso", b"c" * 5000, 2000)
    put(root / "big2.iso", b"c" * 5000, 1000)
    return root


def find(*roots, **options):
    scan = dupes.Scan([str(r) for r in roots], **options)
    scan.run()
    assert not scan.error
    return scan


def names(scan):
    return [[os.path.basename(f.path) for f in g.files] for g in scan.groups]


FIRST = ["one.bin", "two.bin", "three.bin"]
SECOND = ["big2.iso", "big1.iso"]


def trash(path):
    os.unlink(path)
    return True


# --- search -----------------------------------------------------------------------------
def test_same_size_and_content_most_wasted_first_oldest_first(data):
    scan = find(data)
    assert names(scan) == [FIRST, SECOND]  # 6000 B before 5000 B
    assert [g.wasted for g in scan.groups] == [6000, 5000] and scan.seen == 6


def test_smallest_size_exclude_and_hidden(data):
    put(data / ".cache" / "four.bin", A, 4000)
    assert names(find(data, smallest=3001)) == [SECOND]
    assert names(find(data, smallest=5000)) == [SECOND]
    assert names(find(data, exclude="DEEP *.iso")) == [["one.bin", "two.bin", "four.bin"]]
    assert names(find(data)) == [FIRST + ["four.bin"], SECOND]
    assert names(find(data, hidden=False)) == [FIRST, SECOND]


def test_empty_files_are_no_duplicates(tmp_path):
    put(tmp_path / "a", b"", 1)
    put(tmp_path / "b", b"", 1)
    assert names(find(tmp_path, smallest=0)) == []


def test_hard_links_are_one_file(data):
    os.link(data / "other.bin", data / "again.bin")
    assert names(find(data)) == [FIRST, SECOND]


@posix_only
def test_symlinks_are_not_followed(data, tmp_path):
    put(tmp_path / "outside" / "x.bin", B, 1)
    os.symlink(data / "other.bin", data / "link.bin")
    os.symlink(tmp_path / "outside", data / "folder")
    assert names(find(data)) == [FIRST, SECOND]


def test_nested_panels_count_each_file_once(data, monkeypatch):
    for roots in ((data, data / "sub"), (data / "sub", data), (data, data)):
        assert names(find(*roots)) == [FIRST, SECOND]
    # no file numbers (some network drives), or new ones each time (FAT stick on Linux)
    look, number = dupes._look, iter(range(1, 1000))
    monkeypatch.setattr(dupes, "_look", lambda p: (look(p)[0], look(p)[1]._replace(key=next(number))))
    assert names(find(data / "sub", data)) == [FIRST, SECOND]


def test_other_panel_takes_part(data, tmp_path):
    put(tmp_path / "right" / "copy.bin", B, 5)
    assert ["copy.bin", "other.bin"] in names(find(data, tmp_path / "right"))


def test_cancel_missing_root_and_changed_while_reading(data, monkeypatch):
    scan = dupes.Scan([str(data)])
    scan.job.cancel.set()
    scan.run()
    assert not scan.groups and not scan.error
    scan = dupes.Scan([str(data / "missing")])
    scan.run()
    assert "Could not search" in scan.error
    compute = dupes.checksum.compute

    def grow(path, *args):
        compute(path, *args)
        if path.endswith("two.bin"):
            with open(path, "ab") as f:
                f.write(b"more")
    monkeypatch.setattr(dupes.checksum, "compute", grow)
    scan = find(data)
    assert names(scan) == [SECOND, ["one.bin", "three.bin"]] and scan.skipped == 1


@posix_only
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads everything")
def test_unreadable_parts_are_counted(data):
    os.chmod(data / "sub" / "deep", 0)
    os.chmod(data / "big1.iso", 0)
    try:
        scan = find(data)
    finally:
        os.chmod(data / "sub" / "deep", 0o700)
    assert names(scan) == [["one.bin", "two.bin"]] and scan.skipped == 2


# --- trash ------------------------------------------------------------------------------
def test_trash_checks_both_copies_again(data):
    first, second = find(data).groups
    job = dupes.fileops.Job()
    put(data / "sub" / "two.bin", A + b"new", 2000)  # the marked one changed
    os.unlink(data / "big2.iso")  # the kept one is gone
    dupes.trash_marked([(first.files[1:], first.files[:1]), (second.files[1:], second.files[:1])], trash, job)
    assert [os.path.basename(p) for p in job.deleted] == ["three.bin"]
    assert [os.path.basename(p) for p, _ in job.errors] == ["two.bin", "big1.iso"]
    assert (data / "one.bin").exists() and (data / "sub" / "two.bin").exists() and (data / "big1.iso").exists()


def test_trash_refuses_what_became_one_file(data):
    second = find(data).groups[1]
    os.unlink(data / "big1.iso")
    os.link(data / "big2.iso", data / "big1.iso")
    os.utime(data / "big1.iso", (1000, 1000))
    kept, marked = second.files
    job = dupes.fileops.Job()
    dupes.trash_marked([([marked._replace(mtime=kept.mtime)], [kept])], trash, job)
    assert not job.deleted and len(job.errors) == 1 and (data / "big1.iso").exists()


def test_trash_failure_and_a_copy_that_vanishes_too(data):
    kept, marked = find(data).groups[1].files
    job = dupes.fileops.Job()
    dupes.trash_marked([([marked], [kept])], lambda path: False, job)
    assert not job.deleted and "trash" in job.errors[0][1]
    job = dupes.fileops.Job()
    dupes.trash_marked([([marked], [kept])], lambda path: trash(path) and trash(kept.path), job)
    assert job.deleted == [marked.path] and "restore" in job.errors[0][1]


# --- window -----------------------------------------------------------------------------
@pytest.fixture
def window(qapp, data, tmp_path, monkeypatch):
    monkeypatch.setattr(dupes.QFile, "moveToTrash", trash)
    (tmp_path / "right").mkdir()
    w = dupes.DupesDialog(str(data), str(tmp_path / "right"))
    w.setAttribute(Qt.WA_DeleteOnClose, False)  # the tests look at it afterwards
    w.show()
    w.activateWindow()
    assert QTest.qWaitForWindowActive(w)
    w.unit.setCurrentText("KB")
    yield w
    w.close()


def searched(w):
    w.smallest.setFocus()
    QTest.keyClick(w.smallest, Qt.Key_Return)
    wait_until(lambda: not w.running())


def item(w, g, n):
    return w.tree.topLevelItem(g).child(n)


def marks(w):
    return [[item(w, g, n).checkState(0) == Qt.Checked for n in range(w.tree.topLevelItem(g).childCount())]
            for g in range(w.tree.topLevelItemCount())]


def test_window_starts_with_1_mb_and_marks_nothing(window):
    assert window.smallest.text() == "1" and window.hidden.isChecked() and not window.both.isChecked()
    assert window.focusWidget() is window.smallest and not window.trash_button.isEnabled()
    searched(window)
    assert marks(window) == [[False] * 3, [False] * 2]
    assert window.message.text().startswith("2 group(s), 5 files,") and not window.trash_button.isEnabled()
    assert window.tree.hasFocus() and window.tree.currentItem() is item(window, 0, 0)


def test_the_last_copy_cannot_be_marked(window):
    searched(window)
    for n in range(3):
        window.tree.setCurrentItem(item(window, 0, n))
        QTest.keyClick(window.tree, Qt.Key_Space)
    assert marks(window)[0] == [True, True, False] and "has to stay" in window.message.text()
    rect = window.tree.visualItemRect(item(window, 0, 2))  # by mouse on the box
    QTest.mouseClick(window.tree.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    window.mark_button.click()
    item(window, 0, 2).setCheckState(0, Qt.Checked)
    assert marks(window)[0] == [True, True, False] and window.count == 2
    window.tree.selectAll()  # all at once: the oldest of each group stays
    window.tree.setCurrentItem(item(window, 1, 0), 0, QItemSelectionModel.NoUpdate)
    QTest.keyClick(window.tree, Qt.Key_Space)
    assert marks(window) == [[True, True, False], [False, True]] and window.count == 3


def test_mark_all_but_the_oldest_and_trash(window, data, monkeypatch):
    searched(window)
    item(window, 0, 0).setCheckState(0, Qt.Checked)
    window.all_button.click()
    assert marks(window) == [[False, True, True], [False, True]]
    answers, gone = [QMessageBox.No, QMessageBox.Yes], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: answers.pop(0))
    window.trashed.connect(gone.extend)
    QTest.keyClick(window.tree, Qt.Key_F8)
    assert (data / "sub" / "two.bin").exists() and window.count == 3
    QTest.keyClick(window.tree, Qt.Key_F8)
    assert not answers and len(gone) == 3 and window.tree.topLevelItemCount() == 0
    assert sorted(p.name for p in data.rglob("*.*")) == ["big2.iso", "one.bin", "other.bin"]
    assert window.message.text().startswith("3 moved to the trash")


def test_partly_trashed_group_stays_in_the_list(window, monkeypatch):
    searched(window)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    item(window, 0, 0).setCheckState(0, Qt.Checked)
    window.trash_button.click()
    assert marks(window) == [[False, False], [False, False]] and window.count == 0


def test_wrong_size_exclude_kept_and_escape_stops_first(window, monkeypatch):
    window.smallest.setText("x")
    window.search_button.click()
    assert not window.running() and "Smallest size" in window.message.text()
    window.smallest.setText("")
    window.exclude.setText("*.iso")
    go_on = dupes.threading.Event()
    walk = dupes.Scan._walk

    def slow(self, *args):
        go_on.wait(10)
        walk(self, *args)
    monkeypatch.setattr(dupes.Scan, "_walk", slow)
    window.search_button.click()
    QTest.keyClick(window.tree, Qt.Key_Escape)
    go_on.set()
    wait_until(lambda: not window.running())
    assert window.isVisible() and "stopped" in window.message.text()
    searched(window)
    assert window.tree.topLevelItemCount() == 1
    QTest.keyClick(window.tree, Qt.Key_Escape)
    assert not window.isVisible() and settings().value("dupes_exclude") == "*.iso"


# --- main window ------------------------------------------------------------------------
def test_key_enter_goes_to_the_file_and_trash_unmarks(win, tree):  # noqa: F811
    put(tree / "sub" / "copy.txt", (tree / "b.txt").read_bytes(), 5)
    win.activateWindow()
    assert QTest.qWaitForWindowActive(win)
    QTest.keyClick(win.left.view, Qt.Key_D, Qt.ControlModifier | Qt.ShiftModifier)
    window, = win.findChildren(dupes.DupesDialog)
    assert QTest.qWaitForWindowActive(window)
    assert window.both.isEnabled()
    window.smallest.clear()
    searched(window)
    assert [os.path.basename(f.path) for f in window.groups[0].files] == ["copy.txt", "b.txt"]
    window.tree.setCurrentItem(item(window, 0, 0))
    QTest.keyClick(window.tree, Qt.Key_Return)
    wait_until(lambda: os.path.basename(win.left.current_path() or "") == "copy.txt")
    assert os.path.basename(win.left.cwd) == "sub" and window.isVisible()  # the list stays
    win.left.set_marks({window.groups[0].files[0].path})
    window.trashed.emit([window.groups[0].files[0].path])
    assert not win.left.marked_paths()
    window.close()
    wait_until(lambda: not win.findChildren(dupes.DupesDialog))


def test_hidden_file_becomes_visible_and_archives_are_refused(win, tree, monkeypatch):  # noqa: F811
    shown = win.left.show_hidden
    path = put(tree / "sub" / ".secret", b"s", 5)
    win._go_to(path)
    wait_until(lambda: os.path.basename(win.left.current_path() or "") == ".secret")
    assert win.left.show_hidden and not shown
    win._go_to(str(tree / "gone.txt"))
    assert "No longer there" in win.left.status.text()
    monkeypatch.setattr("ncmd.archive.inside", lambda path: True)
    win.find_duplicates()
    assert "archive" in win.left.status.text() and not win.findChildren(dupes.DupesDialog)
