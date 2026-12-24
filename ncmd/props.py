"""Properties (Alt+Enter, macOS Cmd+I): what the item is, size, dates, owner; change its rights.

Linux/macOS: read/write/execute for owner, group and others, as boxes or octal (e.g. 755), optionally
for everything inside a folder (fileops.chmod does the work in main.properties). Windows: the
read-only and hidden attributes.
"""
import datetime
import logging
import os
import stat
import sys
import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QLabel, QLineEdit,
                               QVBoxLayout, QWidget)

from . import fileops
from .panel import format_size

log = logging.getLogger(__name__)
WIN = sys.platform == "win32"
HIDDEN = 0x2  # FILE_ATTRIBUTE_HIDDEN
WHO = ("Owner", "Group", "Others")
WHAT = ("read", "write", "execute")


def _when(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


def _owner(st):
    try:
        import grp
        import pwd
        user = pwd.getpwuid(st.st_uid).pw_name
        group = grp.getgrgid(st.st_gid).gr_name
    except (ImportError, KeyError):  # Windows, or an id without a name (e.g. from another system)
        return f"{st.st_uid}:{st.st_gid}"
    return f"{user}:{group}"


def _bytes(n):
    return f"{format_size(n)} ({n:,} bytes)" if n >= 1024 else f"{n} bytes"


def set_attributes(path, readonly, hidden):
    """Windows: read-only via os.chmod (the only bit it maps), hidden via SetFileAttributesW."""
    os.chmod(path, stat.S_IREAD if readonly else stat.S_IREAD | stat.S_IWRITE)
    attrs = getattr(os.lstat(path), "st_file_attributes", 0)
    want = attrs | HIDDEN if hidden else attrs & ~HIDDEN
    if want != attrs:
        import ctypes
        if not ctypes.windll.kernel32.SetFileAttributesW(path, want):
            raise ctypes.WinError()


class PropertiesDialog(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = path
        self.st = st = os.lstat(path)
        self.setWindowTitle(f"Properties – {os.path.basename(path)}")
        form = QFormLayout()
        form.addRow("Name:", QLabel(os.path.basename(path)))
        form.addRow("In:", QLabel(os.path.dirname(path)))
        self.is_link = stat.S_ISLNK(st.st_mode) or os.path.isjunction(path)
        is_dir = stat.S_ISDIR(st.st_mode)
        if self.is_link:
            # Windows puts \\?\ before absolute targets, \\?\UNC\ before network ones
            target = os.readlink(path).replace("\\\\?\\UNC\\", "\\\\", 1).removeprefix("\\\\?\\")
            kind = f"Link to {target}"
        else:
            kind = "Folder" if is_dir else "File" if stat.S_ISREG(st.st_mode) else "Special file"
        form.addRow("Type:", QLabel(kind))
        self.size = QLabel("counting…" if is_dir else _bytes(st.st_size))
        form.addRow("Size:", self.size)
        form.addRow("Modified:", QLabel(_when(st.st_mtime)))
        form.addRow("Accessed:", QLabel(_when(st.st_atime)))
        if not WIN:
            form.addRow("Owner:", QLabel(_owner(st)))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        if WIN:
            self.readonly = QCheckBox("Read-only", checked=not st.st_mode & stat.S_IWRITE)
            self.hidden = QCheckBox("Hidden", checked=bool(getattr(st, "st_file_attributes", 0) & HIDDEN))
            layout.addWidget(self.readonly)
            layout.addWidget(self.hidden)
        else:
            layout.addWidget(self._rights(is_dir))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if is_dir and not self.is_link:
            self._count()

    def _rights(self, is_dir):
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 8, 0, 0)
        grid.addWidget(QLabel("Rights:"), 0, 0)
        self.boxes = []
        for col, what in enumerate(WHAT, 1):
            grid.addWidget(QLabel(what), 0, col)
        for row, who in enumerate(WHO, 1):
            grid.addWidget(QLabel(who), row, 0)
            for col in range(3):
                bit = 1 << (8 - 3 * (row - 1) - col)
                check = QCheckBox(checked=bool(self.st.st_mode & bit))
                check.setProperty("bit", bit)
                check.toggled.connect(self._boxes_changed)
                grid.addWidget(check, row, col + 1)
                self.boxes.append(check)
        self.octal = QLineEdit(f"{stat.S_IMODE(self.st.st_mode):o}")
        self.octal.setMaxLength(4)
        self.octal.setToolTip("e.g. 644 for files, 755 for folders and programs")
        self.octal.textEdited.connect(self._octal_changed)
        grid.addWidget(QLabel("Octal:"), 4, 0)
        grid.addWidget(self.octal, 4, 1, 1, 3)
        self.recursive = QCheckBox("Also for everything inside (execute only for files that already had it)")
        self.recursive.setVisible(is_dir and not self.is_link)
        grid.addWidget(self.recursive, 5, 0, 1, 4)
        if self.is_link:  # chmod would change the link's target
            box.setEnabled(False)
            box.setToolTip("A link has no rights of its own; open its target to change them")
        return box

    def mode(self):
        """The chosen rights incl. the special bits (setuid, setgid, sticky) the file already had."""
        special = stat.S_IMODE(self.st.st_mode) & 0o7000
        try:
            typed = int(self.octal.text() or "x", 8)
        except ValueError:
            typed = None
        if typed is not None and typed <= 0o7777 and len(self.octal.text()) == 4:
            special = typed & 0o7000
        return special | sum(c.property("bit") for c in self.boxes if c.isChecked())

    def _boxes_changed(self):
        if not self.octal.hasFocus():
            self.octal.setText(f"{self.mode():o}")

    def _octal_changed(self, text):
        try:
            value = int(text, 8)
        except ValueError:
            return
        if value > 0o7777:
            return
        for c in self.boxes:
            c.blockSignals(True)
            c.setChecked(bool(value & c.property("bit")))
            c.blockSignals(False)

    def _count(self):
        """Folder size in a thread (no Qt there), shown when done."""
        result = []
        thread = threading.Thread(target=lambda: result.append(fileops.measure([self.path])), daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                return
            timer.stop()
            nbytes, files = result[0] if result else (0, 0)
            self.size.setText(f"{_bytes(nbytes)}, {files:,} files")

        # shortcut: a huge tree keeps counting in the background after the dialog is closed
        timer = QTimer(self, interval=100, timeout=poll)
        timer.start()
