import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from ncmd import fileops, jobs
from ncmd.settingsdlg import settings


def _visible(cls):
    return next(w for w in QApplication.topLevelWidgets() if isinstance(w, cls) and w.isVisible())


def _wait_for_cancel(job):
    job.total_files = 1
    while not job.cancel.is_set():
        time.sleep(0.01)
    job.check()


def test_copy_conflicts_answered_by_gui_thread(qapp, tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    for name in ("a.txt", "b.txt"):
        (src / name).write_text("new")
        (dst / name).write_text("old")
    asked = []

    def ask(parent, s, d):
        asked.append(d)
        return fileops.RENAME, True

    job = jobs.run_job(None, "Copy", fileops.copy, [str(src / "a.txt"), str(src / "b.txt")],
                       str(dst), ask=ask)
    assert len(asked) == 1 and not job.cancelled and not job.errors
    assert (dst / "a (1).txt").read_text() == "new" and (dst / "a.txt").read_text() == "old"
    assert (dst / "b (1).txt").exists()
    assert job.done_files == 2


def test_verify_setting_reaches_the_job(qapp, tmp_path, caplog):
    """WP81: off by default; on, the job verifies, logs the count and the label says so."""
    caplog.set_level("INFO")
    (tmp_path / "dst").mkdir()
    (tmp_path / "a.txt").write_text("a")
    args = (None, "Copy", fileops.copy, [str(tmp_path / "a.txt")], str(tmp_path / "dst"))
    ask = {"ask": lambda *_: (fileops.OVERWRITE, True)}
    assert jobs.run_job(*args, **ask).verified == 0
    settings().setValue("verify_copy", True)
    job = jobs.run_job(*args, **ask)
    assert job.verified == 1 and "Copy: 1 file(s) verified" in caplog.text
    assert jobs._label(job).startswith("a.txt\n")
    job.verifying = True
    assert jobs._label(job).startswith("Verifying a.txt\n")


def test_cancel_button_stops_worker(qapp):
    QTimer.singleShot(200, lambda: _visible(QProgressDialog).cancel())
    job = jobs.run_job(None, "Wait", _wait_for_cancel)
    assert job.cancelled


def test_closing_dialog_stops_worker(qapp):
    QTimer.singleShot(200, lambda: _visible(QProgressDialog).reject())
    job = jobs.run_job(None, "Wait", _wait_for_cancel)
    assert job.cancelled and job.cancel.is_set()


def test_closing_dialog_while_worker_asks_does_not_hang(qapp, tmp_path):
    def ask_forever(job):
        job.decide("a", "b")  # the GUI answers CANCEL after the dialog was closed
        raise AssertionError("not reached")

    QTimer.singleShot(0, lambda: _visible(QProgressDialog).reject())
    job = jobs.run_job(None, "Ask", ask_forever, ask=lambda *a: (fileops.SKIP, False))
    # either the tick answered SKIP first (assertion error collected) or the close cancelled it
    assert job.cancelled or job.errors


def test_unexpected_exception_is_collected(qapp):
    def boom(job):
        raise RuntimeError("bug")

    job = jobs.run_job(None, "Boom", boom)
    assert job.errors == [("", "bug")] and not job.cancelled


def test_ask_conflict_dialog(qapp, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("1")
    b.write_text("22")

    def answer():
        box = _visible(QMessageBox)
        assert str(a) in box.text() and str(b) in box.text()
        box.checkBox().setChecked(True)
        next(x for x in box.buttons() if x.text() == "&Rename").click()

    QTimer.singleShot(100, answer)
    assert jobs.ask_conflict(None, str(a), str(b)) == (fileops.RENAME, True)


def test_ask_conflict_by_keyboard(qapp, tmp_path):
    """Plain letters (macOS has no Alt mnemonics), also while the checkbox has the focus; Tab reaches buttons."""
    def keys(*sequence):
        def press():
            box = _visible(QMessageBox)
            assert all(b.focusPolicy() == Qt.StrongFocus for b in box.buttons())
            box.checkBox().setFocus()
            for key in sequence:
                QTest.keyClick(QApplication.focusWidget() or box, key)
        QTimer.singleShot(100, press)

    keys(Qt.Key_A, Qt.Key_S)
    assert jobs.ask_conflict(None, str(tmp_path), str(tmp_path)) == (fileops.SKIP, True)
    keys(Qt.Key_O)
    assert jobs.ask_conflict(None, str(tmp_path), str(tmp_path)) == (fileops.OVERWRITE, False)
    keys(Qt.Key_R)
    assert jobs.ask_conflict(None, str(tmp_path), str(tmp_path))[0] == fileops.RENAME


def test_ask_conflict_escape_cancels(qapp, tmp_path):
    QTimer.singleShot(100, lambda: _visible(QMessageBox).reject())
    assert jobs.ask_conflict(None, str(tmp_path), str(tmp_path))[0] == fileops.CANCEL


def test_ask_conflict_enter_skips(qapp, tmp_path):
    """WP78: Enter must never overwrite; the default button is Skip."""
    def press():
        box = _visible(QMessageBox)
        assert box.defaultButton().text() == "&Skip"
        QTest.keyClick(QApplication.focusWidget() or box, Qt.Key_Return)

    def leftover():  # a failing press must not leave the modal box hanging
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                w.reject()

    QTimer.singleShot(100, press)
    QTimer.singleShot(3000, leftover)
    assert jobs.ask_conflict(None, str(tmp_path), str(tmp_path)) == (fileops.SKIP, False)
