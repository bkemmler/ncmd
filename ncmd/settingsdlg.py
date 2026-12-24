"""Settings dialog (Ctrl+,) and the checks shared with the start-up check of ncmd.ini."""
import json
import logging
import os
import shlex
import shutil
import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QLabel,
                               QLineEdit, QPushButton)

from . import about

log = logging.getLogger(__name__)
WIN = sys.platform == "win32"


def portable_ini():
    """ncmd.ini next to the packaged ncmd.exe/app if the user put one there (USB stick), else None."""
    if not getattr(sys, "frozen", False):
        return None
    path = os.path.join(os.path.dirname(sys.executable), "ncmd.ini")
    return path if os.path.isfile(path) else None


def settings():
    """INI file on every OS (~/.config/ncmd/ncmd.ini on Linux, %APPDATA%\\ncmd\\ncmd.ini on Windows):
    readable, editable, redirectable in tests."""
    portable = portable_ini()
    if portable:
        return QSettings(portable, QSettings.IniFormat)
    return QSettings(QSettings.IniFormat, QSettings.UserScope, "ncmd", "ncmd")


def config_dir():
    """Directory of ncmd.ini; other config files (favorites.json) live next to it."""
    return os.path.dirname(os.path.normpath(settings().fileName()))  # Qt gives "/" on Windows too


def load_list(path, check):
    """JSON list of a config file -> (list, problem). check raises ValueError on wrong content.
    Missing file = empty; a broken one is kept as <path>.bak."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        check(data)
        return data, None
    except FileNotFoundError:
        return [], None
    except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
        backup = path + ".bak"
        try:
            os.replace(path, backup)
        except OSError as e2:
            backup = f"not possible ({e2})"
        log.warning("%s unreadable (%s); backup: %s", path, e, backup)
        return [], f"{os.path.basename(path)} was unreadable ({e}), backup: {backup}"


def save_list(path, data):
    """Write atomically (temp file + rename) so a crash never leaves half a file. Raises OSError."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def split_command(text):
    """Command line -> argv. Windows: no POSIX escapes (C:\\Program Files\\… keeps its backslashes),
    surrounding quotes removed. Raises ValueError on unbalanced quotes."""
    if not WIN:
        return shlex.split(text)
    if text.count('"') % 2:
        raise ValueError("No closing quotation")
    return [a[1:-1] if len(a) > 1 and a[0] == a[-1] == '"' else a for a in shlex.split(text, posix=False)]


def quote(path):
    """A path as one argument for split_command."""
    return (f'"{path}"' if " " in path else path) if WIN else shlex.quote(path)


def check_editor(text):
    """'' if ok (empty = default app), else the message shown at the field."""
    try:
        argv = split_command(text)
    except ValueError as e:  # unbalanced quotes
        return f"Invalid command: {e}"
    if not argv:
        return ""
    prog = os.path.expanduser(argv[0])
    if os.path.dirname(prog):
        return "" if os.path.isfile(prog) and os.access(prog, os.X_OK) else f"Not an executable file: {prog}"
    return "" if shutil.which(prog) else f"Command not found: {prog}"


def check_dir(text):
    """'' if ok (empty = last used directory), else the message shown at the field."""
    if not text.strip():
        return ""
    path = os.path.expanduser(text.strip())
    if not os.path.isabs(path):
        return "Use an absolute path"
    if not os.path.isdir(path):
        return f"Not a directory: {path}"
    if not os.access(path, os.R_OK | os.X_OK):
        return f"Permission denied: {path}"
    return ""


def _int_in(values):
    def check(text):
        return "" if text in values else f"Must be one of {', '.join(values)}"
    return check


LIST_FONT_SIZES = range(7, 25)  # points; outside, rows get unreadable or the columns too narrow

# key -> check; values that fail are removed at start, so the default is used instead.
CHECKS = {"editor": check_editor, "left/start": check_dir, "right/start": check_dir,
          "list_font_size": _int_in(tuple(map(str, LIST_FONT_SIZES))),
          "left/sort_column": _int_in(("0", "1", "2", "3")), "right/sort_column": _int_in(("0", "1", "2", "3")),
          "left/sort_order": _int_in(("0", "1")), "right/sort_order": _int_in(("0", "1"))}


def repair(settings):
    """Remove invalid values from a (hand-edited) ncmd.ini; returns ['key: message', ...]."""
    problems = []
    for key, check in CHECKS.items():
        if settings.contains(key):
            msg = check(str(settings.value(key)))
            if msg:
                problems.append(f"{key}: {msg}")
                settings.remove(key)
    return problems


class SettingsDialog(QDialog):
    def __init__(self, settings, show_hidden, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.settings = settings
        grid = QGridLayout(self)
        self.fields = {}  # key -> (line edit, check, error label)
        rows = (("editor", "F4 editor command\n(empty: default app)", check_editor, self._browse_file),
                ("left/start", "Left panel start directory\n(empty: last used)", check_dir, self._browse_dir),
                ("right/start", "Right panel start directory\n(empty: last used)", check_dir, self._browse_dir))
        for row, (key, label, check, browse) in enumerate(rows):
            edit = QLineEdit(str(settings.value(key, "") or ""))
            error = QLabel(styleSheet="color: #e53935")  # mid red: readable on light and dark themes
            error.setWordWrap(True)
            button = QPushButton("Browse…")
            button.clicked.connect(lambda _=False, e=edit, b=browse: b(e))
            edit.textChanged.connect(self._validate)
            grid.addWidget(QLabel(label), 2 * row, 0)
            grid.addWidget(edit, 2 * row, 1)
            grid.addWidget(button, 2 * row, 2)
            grid.addWidget(error, 2 * row + 1, 1, 1, 2)
            self.fields[key] = (edit, check, error)
        self.hidden = QCheckBox("Show hidden files", checked=show_hidden)
        grid.addWidget(self.hidden, 2 * len(rows), 1, 1, 2)
        self.about_at_start = QCheckBox(f"Show About {about.NAME} at start (5 s)",
                                        checked=settings.value("about_at_start", True, type=bool))
        grid.addWidget(self.about_at_start, 2 * len(rows) + 1, 1, 1, 2)
        self.git_status = QCheckBox("Git status in file lists (changed, new, ignored files coloured)",
                                    checked=settings.value("git_status", True, type=bool))
        grid.addWidget(self.git_status, 2 * len(rows) + 2, 1, 1, 2)
        self.verify_copy = QCheckBox("Verify copies (read back and compare, slower)",
                                     checked=settings.value("verify_copy", False, type=bool))
        grid.addWidget(self.verify_copy, 2 * len(rows) + 3, 1, 1, 2)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        about_button = self.buttons.addButton(f"About {about.NAME}…", QDialogButtonBox.ActionRole)
        about_button.clicked.connect(lambda: about.show(self))
        grid.addWidget(self.buttons, 2 * len(rows) + 4, 0, 1, 3)
        self._validate()
        self.setMinimumWidth(max(560, self.minimumSizeHint().width()))  # a fixed 560 alone cuts long texts off

    def _browse_file(self, edit):
        start = os.environ.get("ProgramFiles", "C:\\") if WIN else "/usr/bin"
        path, _ = QFileDialog.getOpenFileName(self, "Editor program", start)
        if path:
            edit.setText(quote(os.path.normpath(path)))

    def _browse_dir(self, edit):
        path = QFileDialog.getExistingDirectory(self, "Start directory", edit.text() or os.path.expanduser("~"))
        if path:
            edit.setText(path)

    def _validate(self):
        ok = True
        for edit, check, error in self.fields.values():
            msg = check(edit.text())
            error.setText(msg)
            error.setVisible(bool(msg))
            ok = ok and not msg
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(ok)
        return ok

    def accept(self):
        if not self._validate():  # OK is disabled then, but Enter must not slip through either
            return
        for key, (edit, _, _) in self.fields.items():
            text = edit.text().strip()
            if text:
                self.settings.setValue(key, os.path.expanduser(text) if key.endswith("/start") else text)
            else:
                self.settings.remove(key)
        self.settings.setValue("show_hidden", self.hidden.isChecked())
        self.settings.setValue("about_at_start", self.about_at_start.isChecked())
        self.settings.setValue("git_status", self.git_status.isChecked())
        self.settings.setValue("verify_copy", self.verify_copy.isChecked())
        self.settings.sync()
        super().accept()
