"""WP16: rotating log - file ops and errors are written, dialogs point to the log."""
import logging
import os
import sys

import pytest

from conftest import wait_until
from ncmd import applog, fileops
from test_main import win  # noqa: F401 (fixture)


@pytest.fixture
def logfile(tmp_path_factory):  # not tmp_path: that is the panels' tree
    hook = sys.excepthook
    path = applog.setup(str(tmp_path_factory.mktemp("logs")))
    yield path
    for h in list(applog.log.handlers):
        applog.log.removeHandler(h)
        h.close()
    sys.excepthook = hook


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


def test_excepthook_logs_crash(logfile, capsys):
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    assert "CRITICAL Unhandled exception" in text(logfile) and "RuntimeError: boom" in text(logfile)


def test_logger_names_reach_the_file(logfile):
    logging.getLogger("ncmd.jobs").warning("from jobs")
    assert "from jobs" in text(logfile)
