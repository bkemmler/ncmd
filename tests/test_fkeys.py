"""WP8: F5-F8 wiring. Input/confirm dialogs are replaced; the progress dialog runs for real."""
import os
import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMessageBox, QPushButton

from conftest import wait_until
from ncmd import main
from test_main import QUICK_KEY, key, win  # noqa: F401 (fixture)

# left panel = tree: .., sub, zdir, a.py, archive.tar.gz, b.txt ; right panel = tree/sub
B_TXT, A_PY = 5, 3


@pytest.fixture
def dialogs(monkeypatch):
    """answer['text'] for QInputDialog (None = Cancel), answer['yes'] for confirmations."""
    answer = {"text": None, "yes": True, "asked": [], "warnings": []}

    def get_text(parent, title, label, text=""):
        answer["asked"].append(text)
        return (answer["text"] if answer["text"] is not None else text), answer["text"] is not None

    def confirm(parent, title, msg, buttons=None, default=None):
        answer["asked"].append(msg)
        return QMessageBox.Yes if answer["yes"] else QMessageBox.No

    def warning(parent, title, msg, buttons=None, default=None):
        if buttons:  # Shift+F8 confirmation
            return confirm(parent, title, msg)
        answer["warnings"].append(msg)

    def get_item(parent, title, label, items, current=0, editable=True):
        answer["items"] = items
        return get_text(parent, title, label, items[current])

    monkeypatch.setattr(QInputDialog, "getText", get_text)
    monkeypatch.setattr(QInputDialog, "getItem", get_item)
    monkeypatch.setattr(QMessageBox, "question", confirm)
    monkeypatch.setattr(QMessageBox, "warning", warning)
    return answer


def cursor(win, row):
    win.left.view.setCurrentIndex(win.left.proxy.index(row, 0, win.left.view.rootIndex()))


def test_f5_copies_cursor_item_to_other_panel(win, tree, dialogs):
    cursor(win, B_TXT)
    dialogs["text"] = str(tree / "sub")
    key(win, Qt.Key_F5)
    assert dialogs["asked"] == [str(tree / "sub")]  # prefilled with the other panel
    assert (tree / "sub" / "b.txt").read_text() == "0123456789"
    assert (tree / "b.txt").exists()


def test_f5_copies_marks_and_clears_them(win, tree, dialogs):
    cursor(win, A_PY)
    win.left.toggle_mark(win.left.view.currentIndex())
    cursor(win, B_TXT)
    win.left.toggle_mark(win.left.view.currentIndex())
    dialogs["text"] = "zdir"  # relative to the active panel
    key(win, Qt.Key_F5)
    assert sorted(p.name for p in (tree / "zdir").iterdir()) == ["a.py", "b.txt"]
    assert not win.left.proxy.marked


def test_commands_drop_a_path_typed_without_enter(win, tree, dialogs, monkeypatch):
    """F7 creates in the panel's directory, so that is what the path bar shows while it asks."""
    edit, seen = win.left.path_edit, []

    def ask(*args):
        seen.append(edit.text())
        return "", False
    monkeypatch.setattr(QInputDialog, "getText", ask)
    mkdir = next(b for b in win.findChildren(QPushButton) if b.text() == "F7 MkDir")
    for start in (lambda: QTest.keyClick(edit, Qt.Key_F7), mkdir.click):
        edit.setFocus()
        edit.setText("/tmp/target")
        start()
    assert seen == [str(tree)] * 2
    edit.setFocus()
    edit.setText("/tmp/target")
    win.left.view.setFocus()  # back to the list, e.g. by a click
    assert edit.text() == str(tree)


def test_f5_on_dotdot_does_nothing(win, dialogs):
    cursor(win, 0)
    key(win, Qt.Key_F5)
    assert dialogs["asked"] == []


def test_f5_cancel_and_bad_target(win, tree, dialogs):
    cursor(win, B_TXT)
    key(win, Qt.Key_F5)  # dialog cancelled
    dialogs["text"] = "nowhere"
    key(win, Qt.Key_F5)
    assert dialogs["warnings"] == [f"Not a directory: {tree / 'nowhere'}"]
    assert not (tree / "nowhere").exists()


def test_f6_moves_to_other_panel(win, tree, dialogs):
    cursor(win, B_TXT)
    dialogs["text"] = str(tree / "sub")
    key(win, Qt.Key_F6)
    assert (tree / "sub" / "b.txt").exists() and not (tree / "b.txt").exists()


def test_target_history_kept_capped_newest_first(win, tree, dialogs, monkeypatch):
    monkeypatch.setattr(main, "COPY_RECENT", 3)
    for name in ("x1", "x2", "x3", "x4"):
        (tree / name).mkdir()
    x = [str(tree / n) for n in ("x1", "x2", "x3", "x4")]
    for path in (x[0], x[1], x[2], x[1]):  # x2 twice: moves to the front, kept once
        win._remember_target(path)
    assert win._copy_recent() == [x[1], x[2], x[0]]
    win._remember_target(x[3])  # capped at 3: the oldest goes
    assert win._copy_recent() == [x[3], x[1], x[2]]
    monkeypatch.setattr(main.archive, "archive_of", lambda p: "arc" if p == x[0] else None)
    win._remember_target(x[0])  # inside an unpacked archive: not kept
    assert win._copy_recent() == [x[3], x[1], x[2]]

    sub = str(tree / "sub")
    cursor(win, B_TXT)
    dialogs["text"] = "nowhere"  # a bad target, a rename and a cancel add nothing
    key(win, Qt.Key_F5)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F6)
    dialogs["text"] = None
    key(win, Qt.Key_F5)
    assert dialogs["items"] == [sub, x[3], x[1], x[2]]  # the other panel first, then newest first
    cursor(win, A_PY)
    dialogs["text"] = sub  # the default (other panel) counts too
    key(win, Qt.Key_F5)
    wait_until(lambda: (tree / "sub" / "a.py").exists())
    assert win._copy_recent() == [sub, x[3], x[1]]
    dialogs["text"] = None
    win._ask_target("Move", "to:")
    assert dialogs["items"] == [sub, x[3], x[1]]  # shown only once
    win._ask_target("Unpack", "into:", recent=False)
    assert dialogs["items"] == [sub]  # unpack: no list


def test_target_dialog_keyboard_and_mouse(win, tree):
    """The real dialog: the default is selected (typing replaces it), the list opens and can be picked."""
    (tree / "x1").mkdir()
    main.settings().setValue("copy_recent", [str(tree / "x1")])
    seen = {}

    def answer(tries=100):
        from PySide6.QtWidgets import QComboBox
        dlg = next((d for d in win.findChildren(QInputDialog) if d.isVisible()), None)
        if dlg is None:  # a slow runner (macOS CI) shows it later
            return tries and QTimer.singleShot(50, lambda: answer(tries - 1))
        try:
            combo = dlg.findChild(QComboBox)
            seen["items"] = [combo.itemText(i) for i in range(combo.count())]
            seen["selected"] = combo.lineEdit().selectedText()
            QTest.keyClick(combo, Qt.Key_Down, Qt.AltModifier)  # keyboard opens the list
            seen["popup"] = combo.view().isVisible()
            combo.hidePopup()
            combo.setCurrentIndex(1)  # what a click in the list does
            QTest.keyClick(combo, Qt.Key_Return)
        finally:
            if dlg.isVisible():  # a failed check must not leave the modal dialog waiting forever
                dlg.reject()

    cursor(win, B_TXT)
    QTimer.singleShot(100, answer)
    key(win, Qt.Key_F5)
    assert seen["items"] == [str(tree / "sub"), str(tree / "x1")]
    assert seen["selected"] == str(tree / "sub") and seen["popup"]
    wait_until(lambda: (tree / "x1" / "b.txt").exists())


def test_f6_plain_name_renames(win, tree, dialogs):
    cursor(win, B_TXT)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F6)
    assert (tree / "c.txt").exists() and not (tree / "b.txt").exists()
    wait_until(lambda: win.left.current_path() == str(tree / "c.txt"))


def test_f6_rename_onto_existing_file_warns(win, tree, dialogs):
    cursor(win, B_TXT)
    dialogs["text"] = "a.py"
    key(win, Qt.Key_F6)
    assert len(dialogs["warnings"]) == 1 and (tree / "b.txt").exists()


def test_f2_renames_in_place_and_marks_go_to_multi_rename(win, tree, dialogs, monkeypatch):
    cursor(win, B_TXT)
    dialogs["text"] = "c.txt"
    key(win, Qt.Key_F2)
    assert dialogs["asked"] == ["b.txt"]  # prefilled with the cursor name
    assert (tree / "c.txt").exists() and not (tree / "b.txt").exists()
    wait_until(lambda: win.left.current_path() == str(tree / "c.txt"))
    multi = []
    monkeypatch.setattr(win, "multi_rename", lambda: multi.append(1))
    win.left.select("a.py")
    win.left.toggle_mark(win.left.view.currentIndex())
    win.left.select("c.txt")
    win.left.toggle_mark(win.left.view.currentIndex())
    key(win, Qt.Key_F2)
    assert multi == [1] and len(dialogs["asked"]) == 1


def test_f2_selects_the_name_without_extension(win, tree):
    seen = []

    def type_name():
        try:
            dialog = next(d for d in win.findChildren(QInputDialog) if d.isVisible())
            edit = dialog.findChild(QLineEdit)
            seen.append(edit.selectedText())
            QTest.keyClicks(edit, "new")  # replaces the selection only
            QTest.keyClick(edit, Qt.Key_Return)
        finally:  # a failure must not leave the modal dialog hanging the test run
            for d in win.findChildren(QInputDialog):
                d.isVisible() and d.reject()

    cursor(win, B_TXT)
    QTimer.singleShot(100, type_name)
    key(win, Qt.Key_F2)
    assert seen == ["b"] and (tree / "new.txt").exists()


def test_f7_creates_dir_and_puts_cursor_on_it(win, tree, dialogs):
    dialogs["text"] = "newdir"
    key(win, Qt.Key_F7)
    assert (tree / "newdir").is_dir()
    wait_until(lambda: win.left.current_path() == str(tree / "newdir"))


def test_f7_invalid_name_warns(win, dialogs):
    dialogs["text"] = "a/b"
    key(win, Qt.Key_F7)
    assert dialogs["warnings"] == ["Invalid name: 'a/b'"]


def test_f8_trash_after_confirmation(win, tree, dialogs, monkeypatch):
    trashed = []
    monkeypatch.setattr(main.QFile, "moveToTrash", lambda p: trashed.append(p) or True)
    cursor(win, B_TXT)
    dialogs["yes"] = False
    key(win, Qt.Key_F8)
    assert trashed == []
    dialogs["yes"] = True
    key(win, Qt.Key_F8)
    assert trashed == [str(tree / "b.txt")]


def test_del_trashes_like_f8_and_shift_del_deletes(win, tree, dialogs, monkeypatch):
    trashed = []
    monkeypatch.setattr(main.QFile, "moveToTrash", lambda p: trashed.append(p) or True)
    cursor(win, B_TXT)
    key(win, Qt.Key_Delete)
    assert trashed == [str(tree / "b.txt")]
    cursor(win, A_PY)
    key(win, Qt.Key_Delete, Qt.ShiftModifier)
    assert not (tree / "a.py").exists() and "cannot be undone" in dialogs["asked"][-1]


def test_del_in_path_bar_edits_text(win, dialogs):
    edit = win.left.path_edit
    edit.setFocus()
    edit.setText("abc")
    edit.setCursorPosition(0)
    QTest.keyClick(edit, Qt.Key_Delete)
    assert edit.text() == "bc" and dialogs["asked"] == []


def test_f8_trash_failure_is_reported(win, tree, dialogs, monkeypatch):
    shown = []
    monkeypatch.setattr(main.QFile, "moveToTrash", lambda p: False)
    monkeypatch.setattr(main.jobs, "show_errors", lambda parent, title, job: shown.extend(job.errors))
    cursor(win, B_TXT)
    key(win, Qt.Key_F8)
    assert [p for p, _ in shown] == [str(tree / "b.txt")] and (tree / "b.txt").exists()


def test_shift_f8_deletes_permanently_only_when_confirmed(win, tree, dialogs):
    cursor(win, 1)  # sub/
    dialogs["yes"] = False
    key(win, Qt.Key_F8, Qt.ShiftModifier)
    assert (tree / "sub").exists()
    dialogs["yes"] = True
    key(win, Qt.Key_F8, Qt.ShiftModifier)
    assert not (tree / "sub").exists()
    assert "cannot be undone" in dialogs["asked"][-1]


def test_f3_opens_viewer_window_for_files_only(win, monkeypatch):
    opened = []
    monkeypatch.setattr(main.viewer, "open_window", lambda path, parent: opened.append(path))
    cursor(win, B_TXT)
    key(win, Qt.Key_F3)
    assert [os.path.basename(p) for p in opened] == ["b.txt"]


def test_f3_on_directory_enters_it_and_dotdot_goes_back(win, tree, monkeypatch):
    monkeypatch.setattr(main.viewer, "open_window", lambda *a: pytest.fail("viewer opened"))
    cursor(win, 1)  # sub
    key(win, Qt.Key_F3)
    assert win.left.cwd == str(tree / "sub")
    wait_until(lambda: win.left.proxy.rowCount(win.left.view.rootIndex()) > 0)
    cursor(win, 0)  # ..
    key(win, Qt.Key_F3)
    assert win.left.cwd == str(tree)


def test_f3_sends_media_to_default_app(win, tree, monkeypatch):
    (tree / "zz.mp4").write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 100)
    external = []
    monkeypatch.setattr(win.left, "open_external", external.append)
    monkeypatch.setattr(main.viewer, "open_window", lambda *a: pytest.fail("viewer opened"))
    wait_until(lambda: win.left.proxy.rowCount(win.left.view.rootIndex()) == 7)
    cursor(win, 6)
    key(win, Qt.Key_F3)
    assert external == [str(tree / "zz.mp4")]


def test_quick_view_replaces_other_panel_and_follows_cursor(win, tree):
    cursor(win, B_TXT)
    key(win, QUICK_KEY, Qt.ControlModifier)
    assert win.quick.isVisible() and not win.right.isVisible()
    assert win.quick.text.toPlainText() == "0123456789"
    cursor(win, 1)  # sub: directory, nothing to show
    wait_until(lambda: win.quick.info.text() == "sub" and win.quick.text.toPlainText() == "")
    cursor(win, A_PY)
    wait_until(lambda: win.quick.path == str(tree / "a.py"))
    key(win, QUICK_KEY, Qt.ControlModifier)
    assert not win.quick.isVisible() and win.right.isVisible() and win.quick.path is None


def test_quick_view_tab_goes_into_viewer_and_back(win):
    cursor(win, B_TXT)
    key(win, QUICK_KEY, Qt.ControlModifier)
    QTest.keyClick(win.left.view, Qt.Key_Tab)
    assert win.focusWidget() is win.quick.text and win.active is win.left
    QTest.keyClick(win.quick.text, Qt.Key_Tab)
    assert win.focusWidget() is win.left.view


def test_quick_view_does_not_launch_media(win, tree, monkeypatch):
    (tree / "zz.mp4").write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 100)
    monkeypatch.setattr(win.left, "open_external", lambda p: pytest.fail("player started"))
    wait_until(lambda: win.left.proxy.rowCount(win.left.view.rootIndex()) == 7)
    key(win, QUICK_KEY, Qt.ControlModifier)
    cursor(win, 6)
    wait_until(lambda: "no preview" in win.quick.info.text())
