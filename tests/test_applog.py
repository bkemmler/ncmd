"""WP16: rotating log - file ops and errors are written, dialogs point to the log."""
import logging
import os
import sys
import threading

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from conftest import wait_until
from ncmd import applog, fileops
from test_main import win  # noqa: F401 (fixture)


@pytest.fixture(autouse=True)
def hooks(monkeypatch):
    """Crash hooks restored after each test; boxes recorded instead of shown (offscreen exec blocks)."""
    shown = []
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(applog, "_shown", set())
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box) or QMessageBox.Ok)
    return shown


@pytest.fixture
def logfile(tmp_path_factory):  # not tmp_path: that is the panels' tree
    path = applog.setup(str(tmp_path_factory.mktemp("logs")))
    yield path
    for h in list(applog.log.handlers):
        applog.log.removeHandler(h)
        h.close()


def crash(message="boom"):
    try:
        raise RuntimeError(message)
    except RuntimeError:
        sys.excepthook(*sys.exc_info())


def text(path):
    for h in applog.log.handlers:
        h.flush()
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_setup_writes_start_line_and_hint(logfile):
    assert os.path.basename(logfile) == "ncmd.log"
    assert applog.path() == logfile
    assert logfile in applog.hint()
    assert f"INFO    ncmd {applog.version()} started (Python " in text(logfile)


def test_no_log_no_hint():
    assert applog.path() is None and applog.hint() == ""


def test_unwritable_dir_returns_none(tmp_path, capsys):
    (tmp_path / "file").write_text("")
    assert applog.setup(str(tmp_path / "file" / "logs")) is None
    assert "cannot write log" in capsys.readouterr().err


def test_rotates_at_1mb_keeps_5_files(logfile):
    for _ in range(6000):  # ~6 MB
        applog.log.info("x" * 1000)
    files = sorted(os.listdir(os.path.dirname(logfile)))
    assert files == ["ncmd.log", "ncmd.log.1", "ncmd.log.2", "ncmd.log.3", "ncmd.log.4"]
    assert all(os.path.getsize(os.path.join(os.path.dirname(logfile), f)) <= 1024 * 1024 + 2000 for f in files)


def test_job_errors_and_decisions_logged(logfile, tmp_path):
    job = fileops.Job(on_conflict=lambda s, d: (fileops.OVERWRITE, True))
    job.fail("/x/y", OSError("Permission denied"))
    job.decide("/a", "/b")
    log = text(logfile)
    assert "ERROR   Failed: /x/y: Permission denied" in log
    assert "Target exists: /b -> overwrite (for all)" in log


def test_window_copy_is_logged(logfile, win, tree):
    win.drop([str(tree / "b.txt")], str(tree / "sub"), False)
    wait_until(lambda: (tree / "sub" / "b.txt").exists())
    log = text(logfile)
    assert f"Copy: {tree / 'b.txt'} -> {tree / 'sub'}" in log
    assert "Copy: finished, 0 error(s)" in log


def test_excepthook_logs_crash(logfile, capsys, hooks):
    crash()
    assert "CRITICAL Unhandled exception" in text(logfile) and "RuntimeError: boom" in text(logfile)
    assert len(hooks) == 1


def test_crash_in_a_slot_shows_one_box_with_the_log(logfile, capsys, hooks, qapp):
    def slot():
        raise ValueError("bad value")
    for n in range(1, 4):  # a repeating error (timer, paint) gets one box only
        QTimer.singleShot(0, slot)
        wait_until(lambda: text(logfile).count("ValueError: bad value") == n)  # one processEvents is not enough on macOS CI
    assert len(hooks) == 1
    box = hooks[0]
    # Qt drops a QMessageBox title on macOS
    assert box.windowTitle() == ("" if sys.platform == "darwin" else "Unexpected error")
    assert box.text() == "ValueError: bad value"
    assert "ncmd keeps running" in box.informativeText() and logfile in box.informativeText()
    assert box.standardButtons() == QMessageBox.Ok  # one button: Enter and Esc both close it
    crash()  # another place: its own box
    assert len(hooks) == 2


def test_no_second_box_while_one_is_open(logfile, capsys, hooks, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda box: hooks.append(box) or crash("inner"))
    crash("outer")
    assert [b.text() for b in hooks] == ["RuntimeError: outer"]
    assert "RuntimeError: inner" in text(logfile)


def test_box_without_log_file(tmp_path, capsys, hooks):
    (tmp_path / "file").write_text("")
    assert applog.setup(str(tmp_path / "file" / "logs")) is None
    crash()  # hook set although the log could not be written
    assert "No log file (see stderr)" in hooks[0].informativeText()


def test_thread_errors_only_logged(logfile, capsys, hooks):
    def work():
        raise OSError("disk gone")
    t = threading.Thread(target=work, name="measure")
    t.start()
    t.join()
    assert "ERROR   Unhandled exception in thread measure" in text(logfile) and "OSError: disk gone" in text(logfile)
    assert hooks == []


def test_logger_names_reach_the_file(logfile):
    logging.getLogger("ncmd.jobs").warning("from jobs")
    assert "from jobs" in text(logfile)
