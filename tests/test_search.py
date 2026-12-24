"""WP29: Ctrl+F file search (names, text inside, worker thread, jump to the result)."""
import os
import time

import pytest
from PySide6.QtCore import QDate, QEvent, Qt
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


def find(root, patterns, text="", hidden=False, **limits):
    s = search.Search()
    search.find(str(root), patterns, text, hidden, s, **limits)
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
    hits, s = find(files, ["*"], "budget")
    assert hits == [] and s.big == 4 and s.skipped == 0


@pytest.fixture
def sized(tmp_path):
    """a, b, c with 1023, 1024, 1025 bytes, modified at 1000, 2000, 3000 s."""
    for name, size, when in (("a", 1023, 1000), ("b", 1024, 2000), ("c", 1025, 3000)):
        (tmp_path / name).write_bytes(b"x" * size)
        os.utime(tmp_path / name, (when, when))
    return tmp_path


def test_size_limits_included(sized):
    assert find(sized, ["*"], min_size=1024)[0] == ["b", "c"]
    assert find(sized, ["*"], max_size=1024)[0] == ["a", "b"]
    assert find(sized, ["*"], min_size=1024, max_size=1024)[0] == ["b"]
    (sized / "empty").touch()
    assert find(sized, ["*"], max_size=0)[0] == ["empty"]


def test_date_limits_and_combination(sized):
    assert find(sized, ["*"], since=2000)[0] == ["b", "c"]
    assert find(sized, ["*"], before=2000)[0] == ["a"]
    assert find(sized, ["b", "c"], "x", since=1000, before=3000, min_size=1)[0] == ["b"]


def test_limits_look_at_the_link_target_and_drop_broken_links(sized):
    os.symlink(sized / "c", sized / "link")
    os.symlink(sized / "gone", sized / "broken")
    assert find(sized, ["*"])[0] == ["a", "b", "broken", "c", "link"]
    hits, s = find(sized, ["*"], min_size=1025)
    assert hits == ["c", "link"] and s.skipped == 0


def test_parse_size():
    assert [search.parse_size(t, 1024) for t in ("", " 2 ", "1,5", "1.5", ".5", "0")] == [None, 2048, 1536, 1536, 512, 0]
    for bad in ("abc", "-1", "1.5.2", "nan", "10M"):
        with pytest.raises(ValueError):
            search.parse_size(bad, 1)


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
    d.pattern.setFocus()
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
    next(a for a in win._dir_menu(win.left).actions() if a.text().startswith("Find files…")).trigger()
    assert called and called[0][1] == win.active.cwd


def test_dialog_filters_start_empty_and_find_by_size_and_day(qapp, tmp_path):
    first = QDate(2026, 3, 1).startOfDay().toSecsSinceEpoch()
    last = QDate(2026, 3, 3).startOfDay().toSecsSinceEpoch() - 1  # 2 March, 23:59:59
    for name, when in (("before", first - 1), ("first", first), ("last", last), ("after", last + 1)):
        (tmp_path / name).write_bytes(b"x" * 1536)
        os.utime(tmp_path / name, (when, when))
    d = dialog(qapp, tmp_path)
    try:
        assert d.limits() == {"min_size": None, "max_size": None}
        d.since_on.setChecked(True)
        d.until_on.setChecked(True)
        d.since.setDate(QDate(2026, 3, 1))
        d.until.setDate(QDate(2026, 3, 2))
        d.min_size.setText("1,5")
        d.max_size.setText("1.5")
        for unit in (d.min_unit, d.max_unit):
            assert unit.currentText() == "MB"
            unit.setCurrentText("KB")
        for field in (d.pattern, d.min_size, d.min_unit, d.since_on, d.since):  # Enter searches from every field
            d.status.setText("")
            old = d.search
            field.setFocus()
            QTest.keyClick(field, Qt.Key_Return)
            assert d.search is not old, field
            wait_until(lambda: d.status.text() == "2 found")
        assert [d.results.item(i).text() for i in range(2)] == ["first", "last"]
    finally:
        d.done(0)


def test_dialog_refuses_wrong_filters(qapp, files):
    d = dialog(qapp, files)
    try:
        d.max_size.setText("abc")
        d.start()
        assert d.search is None and d.focusWidget() is d.max_size and d.status.text().startswith("Size: a number")
        d.min_size.setText("2")
        d.max_size.setText("1")
        d.start()
        assert d.search is None and d.focusWidget() is d.min_size and "bigger" in d.status.text()
        d.max_unit.setCurrentText("GB")
        d.since_on.setChecked(True)
        d.until_on.setChecked(True)
        d.until.setDate(d.since.date().addDays(-1))
        d.start()
        assert d.search is None and d.focusWidget() is d.since and "after" in d.status.text()
    finally:
        d.done(0)


def test_dialog_names_files_too_big_for_text(qapp, files, monkeypatch):
    monkeypatch.setattr(search, "MAX_SIZE", 5)
    d = dialog(qapp, files)
    try:
        d.text.setText("budget")
        d.start()
        wait_until(lambda: d.status.text() == "0 found, 4 over 0 MB not searched for text")
    finally:
        d.done(0)


def test_down_from_the_fields_goes_to_the_hits(qapp, files):
    """WP78: Down in the name or text field moves into the result list, Enter there chooses."""
    d = dialog(qapp, files)
    try:
        d.pattern.setText("*.odt")
        d.start()
        wait_until(lambda: d.status.text() == "1 found")
        for field in (d.pattern, d.text, d.min_size, d.max_size):
            field.setFocus()
            QTest.keyClick(field, Qt.Key_Down)
            assert d.results.hasFocus()
        QTest.keyClick(d.results, Qt.Key_Return)
        assert d.chosen == str(files / "docs" / "notes.odt")
    finally:
        d.done(0)
