"""WP58: create symlinks (Ctrl+Shift+F5 / context menu Create link…)."""
import errno
import os

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from ncmd import fileops, main
from test_main import key, win  # noqa: F401 (fixture)


def target(link):
    """os.readlink without the \\\\?\\ that Windows puts before absolute targets."""
    return os.readlink(link).removeprefix("\\\\?\\")


def test_relative_absolute_dir_and_existing(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "f.txt").write_text("x")
    (tmp_path / "src" / "d").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "taken").write_text("")
    f, d = str(tmp_path / "src" / "f.txt"), str(tmp_path / "src" / "d")

    job = fileops.Job()
    fileops.link([f], str(tmp_path / "out" / "rel"), True, job)
    assert os.readlink(tmp_path / "out" / "rel") == os.path.join("..", "src", "f.txt")
    assert (tmp_path / "out" / "rel").read_text() == "x"

    fileops.link([f], str(tmp_path / "out" / "abs"), False, job)
    assert target(tmp_path / "out" / "abs") == f

    fileops.link([f, d], str(tmp_path / "out"), True, job)  # marks: one link each, the source's name
    assert os.path.islink(tmp_path / "out" / "f.txt") and os.path.isdir(tmp_path / "out" / "d")
    assert job.errors == []

    fileops.link([f], str(tmp_path / "out" / "taken"), True, job)  # never replaced
    fileops.link([f, d], str(tmp_path / "out"), True, job)  # both exist now: two errors, nothing changed
    assert [os.path.basename(p) for p, _ in job.errors] == ["taken", "f.txt", "d"]
    assert (tmp_path / "out" / "taken").read_text() == "" and not os.path.islink(tmp_path / "out" / "taken")


def test_windows_without_rights_says_why(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        e = OSError(errno.EPERM, "A required privilege is not held by the client")
        e.winerror = fileops.WIN_NO_LINK
        raise e
    monkeypatch.setattr(fileops.os, "symlink", refuse)
    job = fileops.Job()
    fileops.link([str(tmp_path)], str(tmp_path / "x"), True, job)
    assert job.errors == [(str(tmp_path / "x"), "Windows needs developer mode or admin rights for links")]


def test_dialog_enter_creates_esc_cancels(qapp):
    d = main.LinkDialog("Link to 'b.txt':", "/x/b.txt", True)
    d.show()
    QTest.keyClick(d.edit, Qt.Key_Return)
    assert d.result() == QDialog.Accepted
    d = main.LinkDialog("Link to 'b.txt':", "/x/b.txt", False)
    d.show()
    assert not d.relative.isChecked()
    QTest.keyClick(d.edit, Qt.Key_Escape)
    assert d.result() == QDialog.Rejected


def test_key_and_menu_create_link_in_other_panel(win, tree, monkeypatch):
    seen = []

    def accept(dialog):
        seen.append((dialog.edit.text(), dialog.relative.isChecked()))
        return QDialog.Accepted
    monkeypatch.setattr(main.LinkDialog, "exec", accept)
    win.left.select("b.txt")
    key(win, Qt.Key_F5, Qt.ControlModifier | Qt.ShiftModifier)
    link = tree / "sub" / "b.txt"
    assert seen == [(str(link), True)] and os.readlink(link) == os.path.join("..", "b.txt")

    monkeypatch.setattr(main.LinkDialog, "exec", lambda d: (d.relative.setChecked(False), d.edit.setText("abs"))
                        and QDialog.Accepted)
    entry = next(a for a in win._menu(win.left).actions() if a.text().startswith("Create link…"))
    assert entry.isEnabled()
    entry.trigger()  # a relative name counts from the active panel; the choice is kept
    assert target(tree / "abs") == str(tree / "b.txt")
    assert main.settings().value("link_relative", type=bool) is False


def test_menu_grey_inside_an_archive(win, monkeypatch):
    monkeypatch.setattr(main.archive, "inside", lambda path: "x.zip")
    entry = next(a for a in win._menu(win.left).actions() if a.text().startswith("Create link…"))
    assert not entry.isEnabled()
    win.left.select("b.txt")
    win.make_link()
    assert win.left.status.text() == "Not inside an opened archive"
