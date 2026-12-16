import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # before any Qt import

import pytest
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QDialog

# shell scripts, POSIX rights, symlinks, FIFOs, XDG/GVFS paths; Windows has its own tests in test_windows.py
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Linux/macOS only")


@pytest.fixture(autouse=True)
def settings_dir(tmp_path_factory):
    """Each test gets its own empty settings; never read or write the user's real ncmd.ini."""
    path = tmp_path_factory.mktemp("settings")
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(path))
    return path


@pytest.fixture(autouse=True)
def no_dialog_left_waiting():
    """A modal dialog or menu nobody answers blocks exec() forever and the CI only stops at its time limit
    (macOS runs #41-#47): closed after 20 s, and the test fails with its title."""
    app = QApplication.instance()
    if app is None:  # the very first test creates it
        yield
        return
    closed = []

    def close():
        w = app.activeModalWidget() or app.activePopupWidget()
        if w:
            closed.append(w.windowTitle() or type(w).__name__)
            w.reject() if isinstance(w, QDialog) else w.close()

    timer = QTimer(interval=20000, timeout=close)
    timer.start()
    yield
    timer.stop()
    assert not closed, f"left waiting and closed after 20 s: {closed}"


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def wait_until(predicate, timeout=3.0):
    """Process Qt events until predicate() is true; QFileSystemModel loads asynchronously."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition not met within timeout")


@pytest.fixture
def tree(tmp_path):
    """tmp dir with: sub/, zdir/, b.txt (10 B), a.py (2000 B), archive.tar.gz, .hidden"""
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "inner.txt").write_text("x")
    (tmp_path / "zdir").mkdir()
    (tmp_path / "b.txt").write_text("0123456789")
    (tmp_path / "a.py").write_text("x" * 2000)
    (tmp_path / "archive.tar.gz").write_text("")
    (tmp_path / ".hidden").write_text("")
    if os.name == "nt":  # Windows hides by attribute, not by the leading dot
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(tmp_path / ".hidden"), 2)  # FILE_ATTRIBUTE_HIDDEN
    return tmp_path
