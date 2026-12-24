"""WP68: Ctrl+Z in a file list puts the last rename, multi-rename or move back (one step)."""
import errno
import functools
import os

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLineEdit, QMessageBox

from conftest import wait_until
from ncmd import fileops, jobs, multirename
from ncmd.panel import menu_label
from test_fkeys import B_TXT, cursor, dialogs  # noqa: F401 (fixture)
from test_main import key, win  # noqa: F401 (fixture)


# --- fileops: what a move records and how it goes back ------------------------------------
def test_move_records_and_move_back_restores(tree):
    job = fileops.Job()
    fileops.move([str(tree / "b.txt"), str(tree / "sub")], str(tree / "zdir"), job)
    assert job.moved == [(str(tree / "b.txt"), str(tree / "zdir" / "b.txt")),
                         (str(tree / "sub"), str(tree / "zdir" / "sub"))]
    back = fileops.Job()
    assert fileops.move_back(job.moved, job.removed_dirs, back) == [str(tree / "b.txt"), str(tree / "sub")]
    assert (tree / "b.txt").read_text() == "0123456789" and (tree / "sub" / "inner.txt").exists()
    assert not os.listdir(tree / "zdir") and not back.errors


def test_skipped_renamed_and_replaced_targets(tree):
    (tree / "zdir" / "b.txt").write_text("old")
    (tree / "zdir" / "a.py").write_text("old")
    answers = {"b.txt": fileops.RENAME, "a.py": fileops.OVERWRITE}
    job = fileops.Job(on_conflict=lambda src, dst: (answers[os.path.basename(dst)], False))
    (tree / "c.txt").write_text("c")
    (tree / "zdir" / "c.txt").write_text("keep")
    answers["c.txt"] = fileops.SKIP
    fileops.move([str(tree / n) for n in ("b.txt", "a.py", "c.txt")], str(tree / "zdir"), job)
    assert job.moved == [(str(tree / "b.txt"), str(tree / "zdir" / "b (1).txt")),
                         (str(tree / "a.py"), str(tree / "zdir" / "a.py"))]  # skipped c.txt is not there
    assert job.replaced == [str(tree / "zdir" / "a.py")]
    fileops.move_back(job.moved, job.removed_dirs, fileops.Job())
    assert (tree / "b.txt").read_text() == "0123456789" and (tree / "zdir" / "b.txt").read_text() == "old"
    assert (tree / "a.py").stat().st_size == 2000 and not (tree / "zdir" / "a.py").exists()


def test_merged_folder_comes_back(tree):
    (tree / "zdir" / "sub").mkdir()
    (tree / "zdir" / "sub" / "there.txt").write_text("t")
    job = fileops.Job()
    fileops.move([str(tree / "sub")], str(tree / "zdir"), job)
    assert job.removed_dirs == [str(tree / "sub")] and not (tree / "sub").exists()
    fileops.move_back(job.moved, job.removed_dirs, fileops.Job())
    assert os.listdir(tree / "sub") == ["inner.txt"]
    assert os.listdir(tree / "zdir" / "sub") == ["there.txt"]  # the target folder was there before


def test_across_filesystems_both_ways(tree, monkeypatch):
    real = os.replace

    def replace(src, dst):
        if os.path.basename(src) == "b.txt":
            raise OSError(errno.EXDEV, "cross-device")
        return real(src, dst)
    monkeypatch.setattr(os, "replace", replace)
    job = fileops.Job()
    fileops.move([str(tree / "b.txt")], str(tree / "zdir"), job)
    assert job.moved == [(str(tree / "b.txt"), str(tree / "zdir" / "b.txt"))] and not (tree / "b.txt").exists()
    assert fileops.move_back(job.moved, [], fileops.Job()) == [str(tree / "b.txt")]
    assert (tree / "b.txt").read_text() == "0123456789" and not (tree / "zdir" / "b.txt").exists()


def test_taken_gone_and_old_folder_gone_are_skipped(tree):
    (tree / "d").mkdir()
    (tree / "d" / "x.txt").write_text("x")
    job = fileops.Job()
    fileops.move([str(tree / n) for n in ("b.txt", "a.py", "d/x.txt", "archive.tar.gz")], str(tree / "zdir"), job)
    (tree / "b.txt").write_text("new")  # old path taken
    (tree / "zdir" / "a.py").unlink()  # item gone
    (tree / "d").rmdir()  # old folder gone
    back = fileops.Job()
    assert fileops.move_back(job.moved, job.removed_dirs, back) == [str(tree / "archive.tar.gz")]
    assert (tree / "b.txt").read_text() == "new" and (tree / "zdir" / "b.txt").exists()
    assert (tree / "zdir" / "x.txt").exists()
    msgs = [m for _, m in back.errors]
    assert len(msgs) == 3
    assert "taken" in msgs[0] and "gone" in msgs[1] and "old folder is gone" in msgs[2]


def test_cancel_stops_move_back(tree):
    job = fileops.Job()
    fileops.move([str(tree / "b.txt")], str(tree / "zdir"), job)
    back = fileops.Job()
    back.cancel.set()
    with pytest.raises(fileops.Cancelled):
        fileops.move_back(job.moved, [], back)
    assert (tree / "zdir" / "b.txt").exists()


# --- the window: Ctrl+Z, confirmation, menu --------------------------------------------------
@pytest.fixture
def confirm(win, monkeypatch):
    """confirm['key'] answers the Undo box (Return/Escape); its texts land in confirm['seen'];
    the error list is collected instead of shown."""
    state = {"key": Qt.Key_Return, "seen": [], "errors": []}
    monkeypatch.setattr(jobs, "show_errors", lambda parent, title, job: state["errors"].extend(job.errors))

    def answer(tries=50):  # gives up, so a missing box cannot answer the next test's box
        # by text, not title: Qt drops a QMessageBox title on macOS
        box = next((b for b in win.findChildren(QMessageBox) if b.isVisible() and "back?" in b.text()), None)
        if box is None:
            return tries and QTimer.singleShot(20, lambda: answer(tries - 1))
        state["seen"].append(f"{box.text()}\n{box.informativeText()}")
        QTest.keyClick(box, state["key"])

    def undo(by_key=False):
        # by_key only while the window is surely active: offscreen does not reliably hand the
        # activation back after a modal box, so a later Ctrl+Z would not arrive (a real window does)
        QTimer.singleShot(0, answer)
        key(win, Qt.Key_Z, Qt.ControlModifier) if by_key else win.undo()
    state["undo"] = undo
    return state


def test_f2_rename_undone(win, tree, dialogs, confirm):
    cursor(win, B_TXT)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F2)
    assert (tree / "c.txt").exists()
    confirm["undo"](by_key=True)
    assert (tree / "b.txt").exists() and not (tree / "c.txt").exists()
    assert "Rename 1 item(s) back?" in confirm["seen"][0] and f"c.txt → {tree / 'b.txt'}" in confirm["seen"][0]
    assert win.left.status.text() == "Undone: 1 item(s) renamed back"
    wait_until(lambda: win.left.current_path() == str(tree / "b.txt"))
    win.undo()  # one step only
    assert win.left.status.text() == "Nothing to undo" and len(confirm["seen"]) == 1


def test_case_only_rename_undone(win, tree, dialogs, confirm):
    cursor(win, B_TXT)
    dialogs["text"] = "B.txt"
    key(win, Qt.Key_F2)
    confirm["undo"]()
    assert os.listdir(tree).count("b.txt") == 1 and "B.txt" not in os.listdir(tree)
    assert not confirm["errors"]


def test_multi_rename_swap_undone(win, tree, monkeypatch, confirm):
    (tree / "c.txt").write_text("c")
    monkeypatch.setattr(multirename.Dialog, "exec", lambda d: QDialog.Accepted)
    monkeypatch.setattr(multirename.Dialog, "rows", lambda d: [
        (str(tree / "b.txt"), "c.txt", ""), (str(tree / "c.txt"), "b.txt", "")])
    monkeypatch.setattr(multirename.Dialog, "changes", staticmethod(lambda rows: [(p, n) for p, n, _ in rows]))
    cursor(win, B_TXT)
    win.multi_rename()
    assert (tree / "b.txt").read_text() == "c"
    confirm["undo"]()
    assert (tree / "b.txt").read_text() == "0123456789" and (tree / "c.txt").read_text() == "c"
    assert not confirm["errors"]


def test_f6_move_undone_with_warning_and_escape_keeps_it(win, tree, dialogs, confirm, monkeypatch):
    (tree / "sub" / "b.txt").write_text("replaced")
    monkeypatch.setattr(jobs, "run_job", functools.partial(
        jobs.run_job, ask=lambda parent, src, dst: (fileops.OVERWRITE, False)))
    cursor(win, B_TXT)
    dialogs["text"] = str(tree / "sub")
    key(win, Qt.Key_F6)
    assert (tree / "sub" / "b.txt").read_text() == "0123456789"
    confirm["key"] = Qt.Key_Escape
    confirm["undo"]()
    assert (tree / "sub" / "b.txt").exists() and "cannot come back" in confirm["seen"][0]
    confirm["key"] = Qt.Key_Return
    confirm["undo"]()  # Escape left the step in place
    assert (tree / "b.txt").read_text() == "0123456789" and not (tree / "sub" / "b.txt").exists()
    assert win.left.status.text() == "Undone: 1 item(s) moved back"


def test_move_of_nothing_keeps_the_previous_step(win, tree, dialogs, monkeypatch):
    cursor(win, B_TXT)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F2)
    (tree / "sub" / "c.txt").write_text("there")
    monkeypatch.setattr(jobs, "run_job", functools.partial(
        jobs.run_job, ask=lambda parent, src, dst: (fileops.SKIP, False)))
    win.drop([str(tree / "c.txt")], str(tree / "sub"), True)  # skipped: nothing moved
    assert win._undo[0] == "rename" and win._undo_label().startswith("Undo: rename")


def test_undo_reports_taken_old_path(win, tree, dialogs, confirm):
    cursor(win, B_TXT)
    dialogs["text"] = str(tree / "sub")
    key(win, Qt.Key_F6)
    (tree / "b.txt").write_text("new")
    confirm["undo"]()
    assert len(confirm["errors"]) == 1 and "taken" in confirm["errors"][0][1]
    assert win.left.status.text() == "Undone: 0 item(s) moved back"
    win.undo()  # the step is used up
    assert win.left.status.text() == "Nothing to undo"


def test_long_list_is_shortened(win, tree, dialogs, confirm):
    for i in range(12):
        (tree / f"f{i:02}").write_text("")
    job = fileops.Job()
    fileops.move([str(tree / f"f{i:02}") for i in range(12)], str(tree / "zdir"), job)
    win._undo = ("move", job.moved, job.removed_dirs, job.replaced)
    confirm["key"] = Qt.Key_Escape
    confirm["undo"]()
    assert "… and 2 more" in confirm["seen"][0] and confirm["seen"][0].count("→") == 10


def test_ctrl_z_only_in_the_file_list(win, tree, dialogs, confirm):
    cursor(win, B_TXT)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F2)
    edit = win.findChild(QLineEdit)  # path bar
    edit.setFocus()
    QTest.keyClick(edit, Qt.Key_Z, Qt.ControlModifier)
    assert (tree / "c.txt").exists() and not confirm["seen"]


def test_menu_entry_names_the_step(win, tree, dialogs):
    def label():
        menu = win._dir_menu(win.left)
        action = next(a for a in menu.actions() if a.text().startswith("Undo"))
        text, enabled = action.text(), action.isEnabled()
        menu.close()
        return text, enabled
    assert label() == (menu_label("Undo\tCtrl+Z"), False)
    cursor(win, B_TXT)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F2)
    assert label() == (menu_label("Undo: rename 'b.txt' → 'c.txt'\tCtrl+Z"), True)
    win._undo = ("rename", [("/x/R&D.txt", "/x/Ctrl+C.txt")], [], [])  # && is how Qt shows one &
    assert label() == (menu_label("Undo: rename 'R&&D.txt' → 'Ctrl+C.txt'\tCtrl+Z"), True)
