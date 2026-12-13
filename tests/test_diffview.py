"""WP44 compare files (Shift+F3) and WP45 multi-rename (Ctrl+M)."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from ncmd import compare, fileops, multirename
from test_main import key, win  # noqa: F401 (fixture)

B_TXT, A_PY = 5, 3


def cursor(win, row):
    win.left.view.setCurrentIndex(win.left.proxy.index(row, 0, win.left.view.rootIndex()))


def windows():
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, compare.CompareWindow) and w.isVisible()]


# --- WP44 --------------------------------------------------------------------------
def test_align_pairs_lines_and_finds_hunks():
    rows = compare.align(["a", "b", "c", "d"], ["a", "B", "c", "d", "e"])
    assert rows == [("a", "a", "equal"), ("b", "B", "replace"), ("c", "c", "equal"), ("d", "d", "equal"),
                    (None, "e", "insert")]
    assert compare.hunks(rows) == [1, 4]
    rows = compare.align(["x", "y", "z"], ["z"])
    assert rows == [("x", None, "delete"), ("y", None, "delete"), ("z", "z", "equal")]
    assert compare.hunks(rows) == [0]


def test_identical_and_binary_files_only_give_a_status(win, tree):
    (tree / "sub" / "b.txt").write_text("0123456789")
    cursor(win, B_TXT)
    key(win, Qt.Key_F3, Qt.ShiftModifier)
    assert win.left.status.text() == "b.txt and b.txt are identical"
    (tree / "sub" / "b.txt").write_bytes(b"\x00\x01\x02")
    win.compare_files()
    assert "differ (binary" in win.left.status.text()
    assert not windows()


def test_text_files_open_window_and_jump(win, tree):
    (tree / "b.txt").write_text("one\ntwo\nthree\nfour\nfive\n")
    (tree / "sub" / "b.txt").write_text("one\nTWO\nthree\nfour\nfive\nsix\n")
    cursor(win, B_TXT)
    win.compare_files()
    [w] = windows()
    try:
        assert w.starts == [1, 5]
        assert w.views[0].textCursor().blockNumber() == 1
        w.jump(1)
        assert w.views[1].textCursor().blockNumber() == 5 and w.status.text().startswith("Difference 2 of 2")
        w.jump(1)  # stays at the last one
        assert w.current == 1
        w.jump(-1)
        assert w.views[0].textCursor().blockNumber() == 1
        assert len(w.views[0].extraSelections()) == 2  # changed line + filler for "six"
    finally:
        w.close()


def test_same_text_other_line_ends(win, tree):
    (tree / "b.txt").write_bytes(b"a\nb\n")
    (tree / "sub" / "b.txt").write_bytes(b"a\r\nb\r\n")
    cursor(win, B_TXT)
    win.compare_files()
    [w] = windows()
    assert w.status.text().startswith("No differences in the text")
    w.close()


def test_two_marks_and_other_cursor(win, tree):
    cursor(win, A_PY)
    win.left.toggle_mark(win.left.view.currentIndex())
    cursor(win, B_TXT)
    win.left.toggle_mark(win.left.view.currentIndex())
    win.compare_files()  # a.py vs b.txt, both text
    [w] = windows()
    assert w.windowTitle().startswith("a.py ↔ b.txt")
    w.close()
    win.left.clear_marks()
    cursor(win, A_PY)  # no a.py on the right: the right cursor item (.. or inner.txt) is taken
    win.right.view.setCurrentIndex(win.right.proxy.index(1, 0, win.right.view.rootIndex()))
    win.compare_files()
    [w] = windows()
    assert w.windowTitle().startswith("a.py ↔ inner.txt")
    w.close()
    cursor(win, 1)  # a folder
    win.compare_files()
    assert win.left.status.text().startswith("Compare: mark two files")


# --- WP45 --------------------------------------------------------------------------
def test_new_name_placeholders(tmp_path):
    f = tmp_path / "IMG_1.jpg"
    f.write_text("")
    assert multirename.new_name(str(f), "Urlaub_{n:03}{ext}", 7) == "Urlaub_007.jpg"
    assert multirename.new_name(str(f), "{name}-{n}{ext}", 2, "IMG", "Bild") == "Bild_1-2.jpg"
    assert multirename.new_name(str(f), "{n:x}{n:?}{other}{name.__class__}", 255) == "ff{n:?}{other}{name.__class__}"
    assert multirename.new_name(str(tmp_path), "{name}{ext}", 1) == tmp_path.name  # folder: no extension


def test_plan_finds_problems(tmp_path):
    for n in ("a.txt", "b.txt", "keep.txt"):
        (tmp_path / n).write_text(n)
    paths = [str(tmp_path / n) for n in ("a.txt", "b.txt")]
    assert [r[2] for r in multirename.plan(paths, "x{ext}")] == ["duplicate", "duplicate"]
    assert [r[2] for r in multirename.plan(paths, "keep{ext}", search="b", replace="b")] == ["duplicate", "duplicate"]
    assert [r[2] for r in multirename.plan(paths[:1], "keep{ext}")] == ["exists"]
    assert [r[2] for r in multirename.plan(paths, "../{name}")] == ["invalid name", "invalid name"]
    # swap: each target is renamed away, so no problem
    assert [r[2] for r in multirename.plan(paths, "{name}{ext}", search="", replace="")] == [None, None]
    swap = multirename.plan(paths, "{name}{ext}", search="a", replace="b")
    assert swap[0][1] == "b.txt" and swap[0][2] == "duplicate"  # b.txt stays b.txt: taken


def test_apply_swaps_and_restores_on_error(tmp_path):
    (tmp_path / "a").write_text("A")
    (tmp_path / "b").write_text("B")
    job = fileops.Job()
    done = multirename.apply([(str(tmp_path / "a"), "b"), (str(tmp_path / "b"), "a")], job)
    assert not job.errors and len(done) == 2
    assert (tmp_path / "a").read_text() == "B" and (tmp_path / "b").read_text() == "A"
    (tmp_path / "c").write_text("C")  # appeared after the preview
    done = multirename.apply([(str(tmp_path / "a"), "c")], job)
    assert done == [] and len(job.errors) == 1
    assert (tmp_path / "a").read_text() == "B" and (tmp_path / "c").read_text() == "C"
    assert sorted(os.listdir(tmp_path)) == ["a", "b", "c"]


def test_ctrl_m_renames_marks(win, tree, monkeypatch):
    seen = {}

    def run(dialog):
        seen["ok"] = dialog.buttons.button(dialog.buttons.StandardButton.Ok).isEnabled()
        dialog.pattern.setText("f_{n:02}{ext}")
        seen["rows"] = [dialog.table.item(i, 1).text() for i in range(dialog.table.rowCount())]
        return QDialog.Accepted
    monkeypatch.setattr(multirename.Dialog, "exec", run)
    cursor(win, A_PY)
    win.left.toggle_mark(win.left.view.currentIndex())
    cursor(win, B_TXT)
    win.left.toggle_mark(win.left.view.currentIndex())
    key(win, Qt.Key_M, Qt.ControlModifier)
    assert seen == {"ok": False, "rows": ["f_01.py", "f_02.txt"]}  # unchanged pattern: OK off
    assert (tree / "f_01.py").exists() and (tree / "f_02.txt").exists()
    assert win.left.marked_paths() == []


def test_ctrl_m_cancel_and_problem_disable_ok(win, tree, monkeypatch):
    def run(dialog):
        dialog.pattern.setText("same")
        assert not dialog.buttons.button(dialog.buttons.StandardButton.Ok).isEnabled()
        assert "problem" in dialog.message.text()
        return QDialog.Rejected
    monkeypatch.setattr(multirename.Dialog, "exec", run)
    cursor(win, A_PY)
    win.left.toggle_mark(win.left.view.currentIndex())
    cursor(win, B_TXT)
    win.left.toggle_mark(win.left.view.currentIndex())
    win.multi_rename()
    assert (tree / "a.py").exists() and (tree / "b.txt").exists()
