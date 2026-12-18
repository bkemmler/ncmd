"""WP39: built-in editor (Shift+F4)."""
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from ncmd import editor, viewer
from test_viewer import wheel
from test_fkeys import B_TXT, cursor, dialogs  # noqa: F401 (fixture)
from test_main import key, win  # noqa: F401 (fixture)
from conftest import posix_only


@pytest.mark.parametrize("data", [b"a\nb\n", b"a\r\nb\r\n", "ä\r\n".encode("cp1252"),
                                  b"\xef\xbb\xbfx\n", "ü\n".encode("utf-16"), "a\r\nb\r\n".encode("utf-16")])
def test_read_encode_roundtrip(tmp_path, data):
    f = tmp_path / "f.txt"
    f.write_bytes(data)
    text, enc, bom, eol = editor.read(str(f))
    assert "\r" not in text
    assert editor.encode(text, enc, bom, eol) == data


def test_read_refuses_binary_and_new_file_is_empty(tmp_path):
    (tmp_path / "bin").write_bytes(b"\0\1\2")
    with pytest.raises(ValueError):
        editor.read(str(tmp_path / "bin"))
    assert editor.read(str(tmp_path / "new.txt"))[0] == ""


@posix_only
def test_write_replaces_safely_keeps_rights_links_and_leaves_no_temp(tmp_path, monkeypatch):
    f = tmp_path / "f.sh"
    f.write_bytes(b"old")
    f.chmod(0o750)
    link = tmp_path / "link"
    link.symlink_to(f)
    editor.write(str(link), b"new")
    assert link.is_symlink() and f.read_bytes() == b"new" and (f.stat().st_mode & 0o777) == 0o750
    hard = tmp_path / "hard"
    hard.hardlink_to(f)
    editor.write(str(f), b"both")  # hard link: in place, the other name sees it too
    assert hard.read_bytes() == b"both"
    editor.write(str(tmp_path / "new.txt"), b"x")
    umask = os.umask(0o022)
    os.umask(umask)
    assert (tmp_path / "new.txt").stat().st_mode & 0o777 == 0o666 & ~umask  # not mkstemp's 0600
    monkeypatch.setattr(editor.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError(28, "full")))
    with pytest.raises(OSError):
        editor.write(str(tmp_path / "new.txt"), b"lost")
    assert (tmp_path / "new.txt").read_bytes() == b"x"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.sh", "hard", "link", "new.txt"]


def test_edit_save_keeps_crlf_and_asks_on_close(qapp, tmp_path, monkeypatch):
    f = tmp_path / "t.py"
    f.write_bytes(b"x = 1\r\n")
    w = editor.open_window(str(f))
    assert w.edit.toPlainText() == "x = 1\n" and w._highlighter  # python colours
    assert "CRLF" in w.status.text()
    w.edit.moveCursor(QTextCursor.End)
    QTest.keyClicks(w.edit, "y = 2")
    assert w.windowTitle().startswith("*")
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a) or QMessageBox.Cancel)
    assert not w.close() and asked  # Cancel keeps the window and the changes
    assert QTest.qWaitForWindowActive(w)
    QTest.keyClick(w.edit, Qt.Key_S, Qt.ControlModifier)
    assert f.read_bytes() == b"x = 1\r\ny = 2"
    assert w.close()  # saved: no question
    assert len(asked) == 1


def test_save_offers_utf8_for_characters_outside_the_encoding(qapp, tmp_path, monkeypatch):
    f = tmp_path / "w.txt"
    f.write_bytes("ä".encode("cp1252"))
    w = editor.open_window(str(f))
    w.edit.insertPlainText("€中")  # euro is in cp1252, the CJK sign is not
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    assert w.save() and w.enc == "utf-8"
    assert f.read_text(encoding="utf-8") == "€中ä"
    w.close()


def test_find_next_previous_wraps_and_marks_misses(qapp, tmp_path):
    f = tmp_path / "s.txt"
    f.write_text("Alpha beta\nalpha gamma\n")
    w = editor.open_window(str(f))
    assert QTest.qWaitForWindowActive(w)
    QTest.keyClick(w.edit, Qt.Key_F, Qt.ControlModifier)
    assert w.find.isVisible() and w.find.hasFocus()
    QTest.keyClicks(w.find, "alpha")  # case-insensitive, first match
    assert w.edit.textCursor().selectionStart() == 0
    QTest.keyClick(w.find, Qt.Key_Return)
    assert w.edit.textCursor().selectionStart() == 11
    QTest.keyClick(w.find, Qt.Key_Return)  # wraps to the first
    assert w.edit.textCursor().selectionStart() == 0
    QTest.keyClick(w.find, Qt.Key_Return, Qt.ShiftModifier)  # backwards, wraps to the last
    assert w.edit.textCursor().selectionStart() == 11
    QTest.keyClicks(w.find, "zzz")
    assert w.find.styleSheet()
    QTest.keyClick(w.find, Qt.Key_Escape)
    assert not w.find.isVisible() and w.isVisible()  # Esc in the find field only hides it
    w.close()


def test_font_size_keys_wheel_kept(qapp, tmp_path):
    """Ctrl++ / Ctrl+- / Ctrl+0 and Ctrl+wheel change the editor font, limited and kept; nothing is typed."""
    f = tmp_path / "f.txt"
    f.write_text("a\tb\n")
    w = editor.open_window(str(f))
    assert QTest.qWaitForWindowActive(w)
    size = w.default_size
    QTest.keyClick(w.edit, Qt.Key_Plus, Qt.ControlModifier)
    assert w.edit.font().pointSize() == size + 1
    QTest.sendKeyEvent(QTest.KeyAction.Press, w.edit, Qt.Key_BracketRight, "+", Qt.ControlModifier)  # German Cmd++
    assert w.edit.font().pointSize() == size + 2
    assert w.edit.tabStopDistance() == 4 * w.edit.fontMetrics().horizontalAdvance(" ")  # tabs follow the font
    wheel(w.edit.viewport(), -120)
    assert w.edit.font().pointSize() == size + 1
    assert w.edit.toPlainText() == "a\tb\n" and not w.edit.document().isModified()
    w.close()
    w = editor.open_window(str(f))  # kept for the next editor
    assert w.edit.font().pointSize() == size + 1
    QTest.keyClick(w.edit, Qt.Key_0, Qt.ControlModifier)
    assert w.edit.font().pointSize() == size
    for _ in range(50):
        w.zoom(1)
    assert w.edit.font().pointSize() == viewer.MAX_FONT
    w.close()


def test_shift_f4_opens_cursor_file_or_creates_new(win, tree, dialogs, monkeypatch):
    opened = []
    monkeypatch.setattr(editor, "open_window", lambda path, parent: opened.append(path))
    cursor(win, B_TXT)
    key(win, Qt.Key_F4, Qt.ShiftModifier)
    assert dialogs["asked"] == ["b.txt"] and opened == []  # prefilled; Cancel opens nothing
    dialogs["text"] = "b.txt"
    key(win, Qt.Key_F4, Qt.ShiftModifier)
    assert opened == [str(tree / "b.txt")]
    dialogs["text"] = "new.md"
    key(win, Qt.Key_F4, Qt.ShiftModifier)
    assert opened[-1] == str(tree / "new.md")
    dialogs["text"] = "sub"
    key(win, Qt.Key_F4, Qt.ShiftModifier)
    assert len(opened) == 2 and "directory" in win.left.status.text()


def test_unreadable_file_warns_and_opens_nothing(qapp, tmp_path, monkeypatch):
    (tmp_path / "bin").write_bytes(b"\0\1")
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a[2]))
    assert editor.open_window(str(tmp_path / "bin")) is None and "binary" in warned[0]
