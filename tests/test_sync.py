"""WP83: synchronize directories. The trash is always a stand-in here, never the real one."""
import os
import shutil
import stat
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QFile, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from conftest import posix_only, wait_until
from ncmd import compare, fileops, sync, syncdlg
from ncmd.settingsdlg import settings
from ncmd.sync import BOTH, DELETE, LEFT, MIRROR, ONEWAY, RIGHT, SKIP
from test_fkeys import dialogs  # noqa: F401 (fixture)
from test_main import key, win  # noqa: F401 (fixture)
from test_results import show

T = 1_700_000_000


def put(root, rel, text="x", when=T):
    path = root.joinpath(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (when, when))
    return path


@pytest.fixture
def two(tmp_path):
    """left/ and right/: same.txt equal, l.txt / r.txt one-sided, new.txt newer left, old.txt newer right,
    clash.txt same time but another size, folder/ (2 files) only left"""
    left, right = tmp_path / "left", tmp_path / "right"
    for root in (left, right):
        put(root, "same.txt")
    put(left, "l.txt")
    put(right, "r.txt")
    put(left, "new.txt", "newer", T + 100)
    put(right, "new.txt", "old")
    put(left, "old.txt", "old")
    put(right, "old.txt", "newer", T + 100)
    put(left, "clash.txt", "aa")
    put(right, "clash.txt", "bbb")
    put(left, "folder/a.txt", "12345")
    put(left, "folder/deep/b.txt", "12345")
    return left, right


def scan(two, **options):
    s = sync.Scan(str(two[0]), str(two[1]), **options)
    s.run()
    assert not s.error
    return s.diffs


def rows(two, mode=BOTH, active=LEFT, **options):
    return sync.plan(scan(two, **options), mode, active)[0]


def actions(two, mode=BOTH, active=LEFT, **options):
    return {r.diff.rel.replace(os.sep, "/"): r.action for r in rows(two, mode, active, **options)}


def trash(path):
    (shutil.rmtree if os.path.isdir(path) else os.unlink)(path)
    return True


def run(two, todo, trash=trash, job=None):
    job = job or fileops.Job()
    sync.apply(todo, str(two[0]), str(two[1]), trash, job)
    return job


def content(root):
    return {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()}


# --- plan -------------------------------------------------------------------------------
def test_plan_both(two):
    assert actions(two) == {"l.txt": RIGHT, "r.txt": LEFT, "new.txt": RIGHT, "old.txt": LEFT, "clash.txt": SKIP,
                            "folder": RIGHT}
    choices = {r.diff.rel: r.choices for r in rows(two)}
    assert choices["l.txt"] == (RIGHT, SKIP) and set(choices["clash.txt"]) == {LEFT, RIGHT, SKIP}


def test_plan_oneway_never_deletes_and_counts_what_is_only_there(two):
    found, only_there = sync.plan(scan(two), ONEWAY, LEFT)
    assert {r.diff.rel: r.action for r in found} == {"l.txt": RIGHT, "new.txt": RIGHT, "old.txt": SKIP,
                                                     "clash.txt": RIGHT, "folder": RIGHT}
    assert only_there == 1
    assert {r.diff.rel: r.note for r in found}["old.txt"] == "newer there"
    assert not any(DELETE in r.choices for r in found)
    # from the right panel the two files of folder/ and l.txt are the ones only in the target
    found, only_there = sync.plan(scan(two), ONEWAY, RIGHT)
    assert only_there == 3 and {r.action for r in found} == {LEFT, SKIP}


def test_plan_mirror(two):
    assert actions(two, MIRROR) == {"l.txt": RIGHT, "r.txt": DELETE, "new.txt": RIGHT, "old.txt": RIGHT,
                                    "clash.txt": RIGHT, "folder": RIGHT}
    t = sync.totals(rows(two, MIRROR))
    assert (t["new"], t["replaced"], t["newer"], t["deleted"], t["skipped"]) == (3, 3, 1, 1, 0)
    assert t["need"] == {LEFT: 0, RIGHT: 1 + 10 + (5 - 3) + (3 - 5) + (2 - 3)}


def test_two_seconds_are_the_same_time(two):
    put(two[0], "fat.txt", "x", T + 2)
    put(two[1], "fat.txt", "x", T)
    assert "fat.txt" not in actions(two)
    put(two[0], "fat.txt", "x", T + 3)
    assert actions(two)["fat.txt"] == RIGHT


def test_compare_content(two):
    put(two[0], "touched.txt", "x", T + 100)
    put(two[1], "touched.txt", "x")
    put(two[0], "sneaky.txt", "a")
    put(two[1], "sneaky.txt", "b")
    found = actions(two)
    assert "touched.txt" in found and "sneaky.txt" not in found
    found = actions(two, content=True)
    assert "touched.txt" not in found and found["sneaky.txt"] == SKIP


def test_excluded_and_hidden_are_never_touched(two):
    put(two[1], "Cache/x.TMP")
    put(two[1], "keep/y.txt")
    put(two[1], "keep/z.tmp")
    put(two[1], ".secret")
    assert {"Cache", "keep", ".secret"} <= set(actions(two, MIRROR))
    found = actions(two, MIRROR, hidden=False, exclude="cache *.tmp")
    assert "keep/y.txt" in found  # no longer the folder as a whole: z.tmp must stay
    assert not {"Cache", "keep", "keep/z.tmp", ".secret"} & set(found)
    run(two, rows(two, MIRROR, hidden=False, exclude="cache *.tmp"))
    assert {"Cache/x.TMP", "keep/z.tmp", ".secret"} <= set(content(two[1])) and not (two[1] / "keep" / "y.txt").exists()


def test_exclude_takes_names_with_spaces_in_quotes(two):
    put(two[1], "My Backup/x.txt")
    put(two[1], "backup/x.txt")
    put(two[1], "z.tmp")
    found = actions(two, MIRROR, exclude='"my backup" *.tmp')
    assert "backup" in found and not {"My Backup", "z.tmp"} & set(found)
    assert sync.Scan("", "", exclude='a\\b "half typed').exclude[:3] == ["a\\b", '"half', "typed"]


@pytest.mark.parametrize("hidden_side", [0, 1])
def test_windows_hidden_attribute_on_one_side_leaves_both_alone(two, monkeypatch, hidden_side):
    for root in two:
        put(root, "desktop.ini", root.name)
    put(two[hidden_side], "Thumbs.db")
    real = os.lstat

    def lstat(path, **kw):
        if os.path.dirname(path) == str(two[hidden_side]) and os.path.basename(path) in ("desktop.ini", "Thumbs.db"):
            return SimpleNamespace(st_file_attributes=2)  # as Windows reports it
        return real(path, **kw)
    monkeypatch.setattr(os, "lstat", lstat)
    assert not {"desktop.ini", "Thumbs.db"} & set(actions(two, MIRROR, hidden=False))


def test_system_folders_and_unfinished_copies_are_left_out(two):
    put(two[1], ".Trash-1000/files/a")
    put(two[1], ".Trash/a")
    put(two[1], "$RECYCLE.BIN/a")
    put(two[1], "big.iso" + fileops.PART)
    assert set(actions(two, MIRROR)) == set(actions(two)) == {"l.txt", "r.txt", "new.txt", "old.txt", "clash.txt",
                                                              "folder"}


def test_file_against_folder_can_only_be_skipped(two):
    put(two[0], "thing")
    put(two[1], "thing/inside")
    row = next(r for r in rows(two, MIRROR) if r.diff.rel == "thing")
    assert (row.action, row.choices, row.note) == (SKIP, (SKIP,), "file against folder")


@pytest.mark.parametrize("a, b", [("Photo.jpg", "photo.JPG"), ("\u00e4.txt", "a\u0308.txt")])
def test_almost_the_same_name_can_only_be_skipped(two, a, b):
    put(two[0], a)
    put(two[1], b)
    # what the disk made of the names counts (macOS may change them)
    found = {r.diff.rel: r for r in rows(two, MIRROR)}
    for name in (a, b):
        assert found[name].choices == (SKIP,) and found[name].note == "name differs"


@posix_only
def test_links_are_compared_by_target_and_not_followed(two):
    outside = put(two[0].parent, "outside/o.txt").parent
    for root in two:
        (root / "same_link").symlink_to(outside)
    (two[0] / "link").symlink_to(outside)
    found = actions(two)
    assert "same_link" not in found and found["link"] == RIGHT
    run(two, rows(two))
    assert (two[1] / "link").is_symlink() and os.readlink(two[1] / "link") == str(outside)


@posix_only
@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0, reason="root reads everything")
def test_unreadable_folder_is_not_missing(two):
    for root in two:
        put(root, "locked/x.txt")
    put(two[1], "only/locked/x.txt")
    put(two[1], "only/open.txt")
    locked = [two[0] / "locked", two[1] / "only" / "locked"]
    for d in locked:
        d.chmod(0)
    try:
        found = {r.diff.rel: r for r in rows(two, MIRROR)}
        assert found["locked"].choices == found["only/locked"].choices == (SKIP,)
        assert found["locked"].note == "not readable" and found["only/open.txt"].action == DELETE
    finally:
        for d in locked:
            d.chmod(0o755)


def test_missing_root_is_an_error(two):
    s = sync.Scan(str(two[0]), str(two[1] / "gone"))
    s.run()
    assert s.error.startswith("Could not compare") and not s.diffs


# --- apply ------------------------------------------------------------------------------
def test_apply_both_makes_the_sides_equal(two):
    job = run(two, rows(two))
    assert not job.errors and (job.new, job.over, job.deleted) == (4, 2, [])
    assert set(actions(two)) == {"clash.txt"}
    assert content(two[0])["old.txt"] == content(two[1])["new.txt"] == "newer"


def test_apply_mirror(two):
    (two[0] / "empty").mkdir()
    put(two[1], "gone/deep/x.txt")
    job = run(two, rows(two, MIRROR))
    assert not job.errors and content(two[0]) == content(two[1]) and (two[1] / "empty").is_dir()
    assert sorted(map(os.path.basename, job.deleted)) == ["gone", "r.txt"] and not (two[1] / "gone").exists()
    assert not rows(two, MIRROR) and job.kept == 0


def test_changed_after_the_preview_is_skipped_and_nothing_deleted(two):
    todo = rows(two, MIRROR)
    put(two[1], "new.txt", "edited meanwhile", T + 500)
    put(two[1], "l.txt", "appeared")
    job = run(two, todo)
    assert sorted(p for p, _ in job.errors) == ["l.txt", "new.txt"]
    assert content(two[1])["new.txt"] == "edited meanwhile" and content(two[1])["l.txt"] == "appeared"
    assert (two[1] / "r.txt").exists() and job.kept == 1  # copying had errors
    assert (two[1] / "folder" / "deep" / "b.txt").exists()  # the others were copied


def test_changed_folder_is_not_deleted_at_all(two):
    put(two[1], "gone/deep/x.txt")
    todo = [r for r in rows(two, MIRROR) if r.action == DELETE]
    put(two[1], "gone/deep/new.txt")
    job = run(two, todo)
    assert [p for p, _ in job.errors] == ["gone"] and (two[1] / "gone" / "deep" / "x.txt").exists()
    assert not (two[1] / "r.txt").exists()


def test_without_a_trash_the_file_stays_and_is_listed(two):
    job = run(two, rows(two, MIRROR), trash=lambda path: False)
    assert (two[1] / "r.txt").exists() and job.deleted == [] and "trash" in str(job.errors[0][1])


def test_cancel_while_copying_deletes_nothing(two):
    job = fileops.Job()
    job.cancel.set()
    with pytest.raises(fileops.Cancelled):
        run(two, rows(two, MIRROR), job=job)
    assert (two[1] / "r.txt").exists() and job.kept == 1


@posix_only
@pytest.mark.parametrize("cancel", [False, True])
def test_folder_copied_in_parts_keeps_its_rights(two, cancel):
    put(two[0], "private/deep/notes.txt")
    put(two[0], "private/deep/x.tmp")
    (two[0] / "private").chmod(0o700)
    (two[0] / "private" / "deep").chmod(0o500)
    todo = [r for r in rows(two, exclude="*.tmp") if "notes" in r.diff.rel or r.diff.rel == "r.txt"]
    job = fileops.Job()
    try:
        if cancel:
            job.on_progress = lambda j: j.done_files and j.cancel.set()
            with pytest.raises(fileops.Cancelled):
                run(two, todo, job=job)
        else:
            run(two, todo, job=job)
        assert not job.errors and (two[1] / "private" / "deep" / "notes.txt").exists()
        assert [stat.S_IMODE((two[1] / p).stat().st_mode) for p in ("private", "private/deep")] == [0o700, 0o500]
    finally:
        for root in two:
            (root / "private" / "deep").chmod(0o700)  # pytest cleans up


def test_missing_root_is_not_created_again(two):
    put(two[0], "part/a.txt")
    put(two[0], "part/x.tmp")
    todo = [r for r in rows(two, exclude="*.tmp") if "a.txt" in r.diff.rel and "part" in r.diff.rel]
    shutil.rmtree(two[1])  # the stick is unplugged
    assert run(two, todo).errors and not two[1].exists()


def test_cancel_while_a_folder_is_checked_again(two):
    todo = [r for r in rows(two) if r.diff.rel == "folder"]
    job = fileops.Job()
    job.cancel.set()
    with pytest.raises(fileops.Cancelled):
        sync._unchanged(str(two[0] / "folder"), "folder", todo[0].diff.left, job)
    job.cancel.clear()
    assert sync._unchanged(str(two[0] / "folder"), "folder", todo[0].diff.left, job)
    assert job.current.startswith(str(two[0] / "folder"))


# --- window -----------------------------------------------------------------------------
@pytest.fixture
def dialog(qapp, two):
    d = syncdlg.SyncDialog(str(two[0]), str(two[1]), LEFT)
    d.show()
    d.activateWindow()
    QTest.qWaitForWindowActive(d)
    ready(d)
    yield d
    d.close()


def ready(d):
    wait_until(lambda: not d.scanning())


def go(d, name):
    n = next(i for i, r in enumerate(d.model.rows) if r.diff.rel == name)
    d.table.setCurrentIndex(d.model.index(n, 0))
    return d.model.rows[n]


def mode(d, wanted):
    d.mode.setCurrentIndex(d.mode.findData(wanted))


def test_dialog_starts_with_both_sides_and_the_list(dialog):
    assert dialog.mode.currentData() == BOTH and dialog.hidden.isChecked() and not dialog.content.isChecked()
    assert dialog.focusWidget() is dialog.table
    assert dialog.message.text() == "4 new, 2 replaced, 0 deleted, 1 skipped"


def test_space_and_click_cycle_the_action(dialog):
    row = go(dialog, "clash.txt")
    seen = []
    for _ in range(3):
        QTest.keyClick(dialog.table, Qt.Key_Space)
        seen.append(row.action)
    assert seen == [RIGHT, LEFT, SKIP]
    rect = dialog.table.visualRect(dialog.model.index(dialog.table.currentIndex().row(), syncdlg.ACTION))
    QTest.mouseClick(dialog.table.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    assert row.action == RIGHT
    dialog.change_button.click()
    assert row.action == LEFT


@pytest.mark.parametrize("modifier", [Qt.ControlModifier, Qt.ShiftModifier])
def test_click_with_a_modifier_only_selects(dialog, monkeypatch, modifier):
    before = [r.action for r in dialog.model.rows]
    dialog.table.selectRow(0)

    def click(row):
        rect = dialog.table.visualRect(dialog.model.index(row, syncdlg.ACTION))
        QTest.mouseClick(dialog.table.viewport(), Qt.LeftButton, modifier, rect.center())
    # a click sent straight to the widget does not reach the application's modifier state
    monkeypatch.setattr(syncdlg.QApplication, "keyboardModifiers", lambda: modifier)
    click(1)
    click(1)  # with Ctrl: out again, one row is left
    assert [r.action for r in dialog.model.rows] == before


def test_several_rows_get_only_what_fits(dialog):
    go(dialog, "l.txt")
    dialog.table.selectAll()
    QTest.keyClick(dialog.table, Qt.Key_Space)
    assert {r.action for r in dialog.model.rows} == {SKIP}
    assert not dialog.start_button.isEnabled()  # nothing to do
    QTest.keyClick(dialog.table, Qt.Key_Space)
    assert {r.diff.rel: r.action for r in dialog.model.rows}["r.txt"] == SKIP  # cannot go to the right


def test_mode_replans(dialog):
    mode(dialog, ONEWAY)
    assert dialog.message.text().endswith("1 skipped · 1 only there")
    mode(dialog, MIRROR)
    assert dialog.message.text() == "3 new, 3 replaced (1 newer there), 1 deleted, 0 skipped"


def test_enter_starts_and_escape_cancels(dialog):
    QTest.keyClick(dialog.table, Qt.Key_Return)
    assert dialog.result() == QDialog.Accepted
    dialog.show()
    QTest.keyClick(dialog.table, Qt.Key_Escape)
    assert dialog.result() == QDialog.Rejected and not dialog.isVisible()


def test_delete_question_no_returns_to_the_preview(dialog, dialogs):  # noqa: F811
    mode(dialog, MIRROR)
    dialogs["yes"] = False
    QTest.keyClick(dialog.table, Qt.Key_Return)
    assert dialog.isVisible() and "Move 1 file(s)" in dialogs["asked"][0]
    dialogs["yes"] = True
    dialog.start_button.click()
    assert dialog.result() == QDialog.Accepted


def test_delete_question_defaults_to_no(dialog, monkeypatch):
    asked = []
    monkeypatch.setattr(syncdlg.QMessageBox, "question",
                        lambda *a: asked.append(a[-1]) or syncdlg.QMessageBox.No)
    mode(dialog, MIRROR)
    dialog.start()
    assert asked == [syncdlg.QMessageBox.No]


def test_exclude_enter_compares_again_and_never_starts(dialog):
    dialog.exclude.setFocus()
    QTest.keyClicks(dialog.exclude, "folder")
    assert not dialog.start_button.isEnabled()
    QTest.keyClick(dialog.exclude, Qt.Key_Return)
    ready(dialog)
    assert dialog.isVisible() and "folder" not in {r.diff.rel for r in dialog.model.rows}
    dialog.reject()
    assert settings().value("sync_exclude") == "folder"


def test_too_little_space_is_a_warning_only(dialog):
    dialog.scan.free[RIGHT] = 1
    dialog.replan()
    assert "right needs" in dialog.message.text() and syncdlg.RED in dialog.message.styleSheet()
    assert dialog.start_button.isEnabled()


def test_both_sides_on_one_drive_share_the_free_space(dialog):
    assert dialog.scan.one_drive  # left needs 3 bytes, right 13
    dialog.scan.free = {LEFT: 14, RIGHT: 14}
    dialog.replan()
    assert "both sides together need" in dialog.message.text() and syncdlg.RED in dialog.message.styleSheet()
    dialog.scan.one_drive = False
    dialog.replan()
    assert "need" not in dialog.message.text() and not dialog.message.styleSheet()


def test_no_differences(qapp, two):
    d = syncdlg.SyncDialog(str(two[0]), str(two[0]), LEFT)
    d.show()
    ready(d)
    assert d.message.text() == "No differences" and d.start_button.text() == "Close"
    QTest.keyClick(d.table, Qt.Key_Return)
    assert not d.isVisible() and d.result() == QDialog.Rejected


def test_compare_the_files_of_a_row(dialog, two, monkeypatch):
    calls = []
    monkeypatch.setattr(compare, "run", lambda parent, a, b: calls.append((a, b)) or "identical")
    go(dialog, "l.txt")
    assert not dialog.compare_button.isEnabled()
    go(dialog, "clash.txt")
    QTest.keyClick(dialog.table, Qt.Key_F3, Qt.ShiftModifier)
    dialog.compare_button.click()
    assert calls == [(str(two[0] / "clash.txt"), str(two[1] / "clash.txt"))] * 2
    assert dialog.message.text() == "identical"


# --- main window ------------------------------------------------------------------------
def panels(win, two):  # noqa: F811
    win.left.navigate(str(two[0]))
    win.right.navigate(str(two[1]))
    wait_until(lambda: win.left.cwd == str(two[0]) and win.right.cwd == str(two[1]))


def answer(monkeypatch, wanted):
    def fake_exec(d):
        ready(d)
        mode(d, wanted)
        d.start()
        return d.result()
    monkeypatch.setattr(syncdlg.SyncDialog, "exec", fake_exec)


def test_key_mirrors_with_the_trash_and_keeps_the_undo_step(win, two, dialogs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(QFile, "moveToTrash", trash)
    answer(monkeypatch, MIRROR)
    panels(win, two)
    win._undo = before = ("rename", [("a", "b")], [], [])
    key(win, Qt.Key_F2, Qt.ControlModifier | Qt.ShiftModifier)
    assert content(two[0]) == content(two[1]) and win._undo is before
    assert win.left.status.text() == "Synchronized: 3 new, 3 replaced, 1 moved to the trash"


def test_everything_lies_inside_a_root(tmp_path):
    root = os.path.realpath(tmp_path)
    while os.path.dirname(root) != root:
        root = os.path.dirname(root)
    assert fileops._inside(str(tmp_path), root) and not fileops._inside(root, str(tmp_path))
    assert not fileops._inside(str(tmp_path) + "2", str(tmp_path))


def test_refused_places(win, two, tree, monkeypatch):  # noqa: F811
    monkeypatch.setattr(syncdlg.SyncDialog, "exec", lambda d: pytest.fail("opened"))
    win.sync_dirs()  # sub/ lies inside the left directory
    assert "inside the other" in win.left.status.text()
    win.right.navigate(str(tree))
    win.sync_dirs()
    assert "same directory" in win.left.status.text()
    show(win, tree, monkeypatch, "b.txt")
    win.sync_dirs()
    assert "search results" in win.left.status.text()
