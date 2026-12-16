"""Rotating log file: every file operation and every error (5 files of 1 MB).

Linux ~/.local/share/ncmd/ncmd.log, macOS ~/Library/Application Support/ncmd/ncmd.log.
"""
import logging
import os
import sys
import threading
import traceback
from importlib import metadata
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QStandardPaths, QThread, qVersion
from PySide6.QtWidgets import QApplication, QMessageBox

log = logging.getLogger("ncmd")


def default_dir():
    return QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)


_shown = set()  # (type, file, line) of errors that had their box in this run
_box_open = False


def _excepthook(exc_type, exc, tb):
    """Crashes in Qt slots: log, stderr, and one box per error place (a key seemed to do nothing)."""
    global _box_open
    log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
    sys.__excepthook__(exc_type, exc, tb)
    app = QApplication.instance()
    last = traceback.extract_tb(tb)[-1] if tb else None
    key = (exc_type, last and last.filename, last and last.lineno)
    # repeats (a timer, a paint event) and errors while the box is open only go to the log
    if _box_open or key in _shown or app is None or QThread.currentThread() is not app.thread():
        return
    _shown.add(key)
    _box_open = True
    try:
        box = QMessageBox(QMessageBox.Critical, "Unexpected error", f"{exc_type.__name__}: {str(exc)[:300]}",
                          QMessageBox.Ok, QApplication.activeWindow())
        box.setInformativeText("ncmd keeps running, the action may not have finished."
                               + (hint() or "\n\nNo log file (see stderr)."))
        box.exec()
    finally:
        _box_open = False


def _thread_excepthook(args):
    """Worker threads (directory sizes, properties): only the log, a box from there would need the GUI thread."""
    if args.exc_type is not SystemExit:
        log.error("Unhandled exception in thread %s", getattr(args.thread, "name", "?"),
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.__excepthook__(args)


def setup(directory=None):
    """Attach the log file to the 'ncmd' logger; returns its path, None if it cannot be written.
    The crash hooks are set in both cases."""
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook
    directory = directory or default_dir()
    path = os.path.join(directory, "ncmd.log")
    try:
        os.makedirs(directory, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=1024 * 1024, backupCount=4, encoding="utf-8")
    except OSError as e:  # ncmd still works without a log; say so once on stderr
        print(f"ncmd: cannot write log {path}: {e}", file=sys.stderr)
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    for old in [h for h in log.handlers if isinstance(h, RotatingFileHandler)]:
        log.removeHandler(old)
        old.close()
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.info("ncmd %s started (Python %s, Qt %s, %s)", version(), sys.version.split()[0], qVersion(), sys.platform)
    return path


def version():
    """ncmd's version from pyproject.toml (installed metadata); 'dev' when run from a bare checkout."""
    try:
        return metadata.version("ncmd")
    except metadata.PackageNotFoundError:
        return "dev"


def path():
    """Current log file, or None if logging is not set up."""
    return next((h.baseFilename for h in log.handlers if isinstance(h, RotatingFileHandler)), None)


def hint():
    """Line for error dialogs that points to the log."""
    p = path()
    return f"\n\nDetails are in the log: {p}" if p else ""
