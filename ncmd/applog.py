"""Rotating log file: every file operation and every error (5 files of 1 MB).

Linux ~/.local/share/ncmd/ncmd.log, macOS ~/Library/Application Support/ncmd/ncmd.log.
"""
import logging
import os
import sys
from importlib import metadata
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QStandardPaths, qVersion

log = logging.getLogger("ncmd")


def default_dir():
    return QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)


def setup(directory=None):
    """Attach the log file to the 'ncmd' logger; returns its path, None if it cannot be written."""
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
    # Crashes in Qt slots end up here instead of only on a terminal nobody watches.
    def excepthook(*exc):
        log.critical("Unhandled exception", exc_info=exc)
        sys.__excepthook__(*exc)

    sys.excepthook = excepthook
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
