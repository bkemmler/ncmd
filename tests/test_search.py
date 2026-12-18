"""WP29: Ctrl+F file search (names, text inside, worker thread, jump to the result)."""
import os
import time

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest

from conftest import wait_until
from ncmd import search
from test_main import win  # noqa: F401 (fixture)


@pytest.fixture
def files(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "Report.PDF").write_text("budget 2026")
    (tmp_path / "docs" / "notes.odt").write_text("nothing")
    (tmp_path / "a.txt").write_text("the Budget is here")
    (tmp_path / "bin.dat").write_bytes(b"\0budget")
    (tmp_path / ".secret.txt").write_text("budget")
    return tmp_path


def find(root, patterns, text="", hidden=False):
    s = search.Search()
    search.find(str(root), patterns, text, hidden, s)
    return sorted(os.path.relpath(p, root).replace(os.sep, "/") for p in s.hits), s


def test_name_patterns_case_insensitive(files):
    assert find(files, ["*.pdf", "*.odt"])[0] == ["docs/Report.PDF", "docs/notes.odt"]
    assert find(files, ["report*"])[0] == ["docs/Report.PDF"]


def test_hidden_only_when_shown(files):
    assert ".secret.txt" not in find(files, ["*"])[0]
    assert ".secret.txt" in find(files, ["*"], hidden=True)[0]


def test_content_case_insensitive_binary_skipped(files):
    assert find(files, ["*"], "BUDGET")[0] == ["a.txt", "docs/Report.PDF"]


def test_content_across_chunk_border(files, monkeypatch):
    monkeypatch.setattr(search, "CHUNK", 4)
    assert find(files, ["a.txt"], "budget")[0] == ["a.txt"]


def test_content_umlauts_any_case_utf8_split_and_cp1252(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "CHUNK", 3)  # splits the two-byte UTF-8 "Ä"
    (tmp_path / "u.txt").write_text("rote ÄPFEL", encoding="utf-8")
    (tmp_path / "w.txt").write_bytes("grüne Äpfel".encode("cp1252"))
    (tmp_path / "n.txt").write_text("Birnen", encoding="utf-8")
    assert find(tmp_path, ["*"], "äpfel")[0] == ["u.txt", "w.txt"]


def test_too_big_skipped(files, monkeypatch):
    monkeypatch.setattr(search, "MAX_SIZE", 5)
    assert find(files, ["*"], "budget")[0] == []


def test_symlink_loop_not_followed(files):
    os.symlink(files, files / "docs" / "loop")
    assert find(files, ["*.odt"])[0] == ["docs/notes.odt"]


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root reads everything; Windows ignores chmod")
def test_unreadable_dir_counted(files):
    locked = files / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        hits, s = find(files, ["*.odt"])
        assert hits == ["docs/notes.odt"] and s.skipped == 1
    finally:
        locked.chmod(0o755)


def dialog(qapp, root):
    d = search.SearchDialog(str(root), False)
    d.show()
    return d


def test_dialog_shows_results_and_enter_chooses(qapp, files):
    d = dialog(qapp, files)
    d.pattern.setText("*.odt")
    QTest.keyClick(d.pattern, Qt.Key_Return)
    wait_until(lambda: d.status.text() == "1 found")
    d.results.setFocus()
    QTest.keyClick(d.results, Qt.Key_Return)
    assert d.chosen == str(files / "docs" / "notes.odt") and not d.isVisible()


def test_return_reaching_the_dialog_chooses(qapp, files):
    """macOS lists ignore Return, so the dialog itself must choose the current result."""
    d = dialog(qapp, files)
    d.pattern.setText("*.odt")
    d.start()
    wait_until(lambda: d.status.text() == "1 found")
    d.results.setFocus()
    d.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    assert d.chosen == str(files / "docs" / "notes.odt") and not d.isVisible()


def test_mark_all_returns_every_result(qapp, files):
    d = dialog(qapp, files)
    assert not d.mark_all.isEnabled()  # nothing found yet
    d.pattern.setText("*.odt *.txt")
    d.start()
    wait_until(lambda: d.status.text() == "2 found")
    d.mark_all.click()
    assert sorted(d.chosen) == [str(files / "a.txt"), str(files / "docs" / "notes.odt")] and not d.isVisible()


def test_mark_all_marks_results_in_the_panel(win, files, monkeypatch):  # noqa: F811
    win.active.navigate(str(files))
    hits = [str(files / "a.txt"), str(files / "docs" / "notes.odt")]
    monkeypatch.setattr(search, "run", lambda parent, root, hidden: hits)
    win.find_files()
    assert win.active.cwd == str(files) and win.active.selection() == sorted(hits)
    assert win.active.status.text().endswith("· 1 in subfolders")


def test_esc_stops_running_search_then_closes(qapp, files, monkeypatch):
    real = search._contains
    monkeypatch.setattr(search, "_contains", lambda p, n: (time.sleep(0.3), real(p, n))[1])
    d = dialog(qapp, files)
    d.text.setText("budget")
    d.start()
    assert d.running()
    QTest.keyClick(d.results, Qt.Key_Escape)
    assert d.isVisible()  # first Esc only stops
    wait_until(lambda: d.status.text().endswith("(stopped)"))
    QTest.keyClick(d.results, Qt.Key_Escape)
    assert not d.isVisible() and d.chosen is None


def test_chosen_file_shown_in_active_panel(win, files, monkeypatch):  # noqa: F811
    target = files / "docs" / "notes.odt"
    monkeypatch.setattr(search, "run", lambda parent, root, hidden: str(target))
    win.find_files()
    assert win.active.cwd == str(files / "docs")
    wait_until(lambda: win.active.name_of(win.active.view.currentIndex()) == "notes.odt")


def test_menu_entry(win, monkeypatch):  # noqa: F811
    called = []
    monkeypatch.setattr(search, "run", lambda *a: called.append(a))
    next(a for a in win._menu(win.left).actions() if a.text().startswith("Find files…")).trigger()
    assert called and called[0][1] == win.active.cwd


def test_down_from_the_fields_goes_to_the_hits(qapp, files):
    """WP78: Down in the name or text field moves into the result list, Enter there chooses."""
    d = dialog(qapp, files)
    try:
        d.pattern.setText("*.odt")
        d.start()
        wait_until(lambda: d.status.text() == "1 found")
        for field in (d.pattern, d.text):
            field.setFocus()
            QTest.keyClick(field, Qt.Key_Down)
            assert d.results.hasFocus()
        QTest.keyClick(d.results, Qt.Key_Return)
        assert d.chosen == str(files / "docs" / "notes.odt")
    finally:
        d.done(0)
