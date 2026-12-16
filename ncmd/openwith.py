"""Open with…: pick an application for the item under the cursor (Shift+Enter, context menu).

Linux lists the .desktop applications that declare the item's MIME type (or a parent type),
macOS lists the installed .app bundles; "Other command…" takes any command line. The last
choices per MIME type come first next time (setting group 'open_with'); the system default
app is left alone.
"""

import configparser
import logging
import os
import re
import shlex
import sys

from PySide6.QtCore import QMimeDatabase, QProcess, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from .settingsdlg import settings

log = logging.getLogger(__name__)
RECENT = 5
OTHER = "Other command…"
FIELD = re.compile(r"%([%fFuU])")


def mime_types(path):
    """The item's MIME type, its aliases and parents (text/x-python -> text/plain ...)."""
    mime = QMimeDatabase().mimeTypeForFile(path)
    return mime.name(), {mime.name(), *mime.aliases(), *mime.allAncestors()}


def desktop_dirs():
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    rest = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [os.path.join(d, "applications") for d in [home, *rest] if d]


def _read_desktop(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # keys are case sensitive (Name, Exec, MimeType)
    try:
        parser.read(path, encoding="utf-8")
        return parser["Desktop Entry"]
    except (configparser.Error, KeyError, UnicodeDecodeError, OSError) as err:
        log.debug("Skipping %s: %s", path, err)
        return None


def linux_apps(types, dirs=None):
    """(key, name, exec template) of applications that open one of `types`, sorted by name."""
    seen, apps = set(), []
    for base in dirs or desktop_dirs():
        for root, _, files in os.walk(base):
            for f in files:
                if not f.endswith(".desktop"):
                    continue
                key = os.path.relpath(os.path.join(root, f), base).replace(os.sep, "-")
                if key in seen:  # the first data dir wins (user entries hide system ones)
                    continue
                seen.add(key)
                e = _read_desktop(os.path.join(root, f))
                if (e is None or e.get("Type") != "Application" or not e.get("Exec")
                        or e.get("Hidden") == "true" or e.get("NoDisplay") == "true"):
                    continue
                if types & {m.strip() for m in e.get("MimeType", "").split(";") if m.strip()}:
                    apps.append((key, e.get("Name", key), e["Exec"]))
    return sorted(apps, key=lambda a: a[1].lower())


def mac_apps(dirs=("/Applications", "/System/Applications", os.path.expanduser("~/Applications"))):
    # shortcut: lists every app, not only those for this type (needs LaunchServices); fine for a picker.
    apps = []
    for base in dirs:
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            if n.endswith(".app"):
                path = os.path.join(base, n)
                apps.append((path, n[:-4], f"open -a {shlex.quote(path)} %f"))
    return sorted(apps, key=lambda a: a[1].lower())


def command(template, path):
    """argv from a desktop Exec line: %f/%F/%u/%U become the path (also inside an argument such as
    --file=%f), other field codes go."""
    argv, used = [], []

    def field(m):
        if m[1] == "%":
            return "%"
        used.append(True)
        return path

    for arg in shlex.split(template):
        if arg not in ("%i", "%c", "%k"):
            argv.append(FIELD.sub(field, arg))  # one pass: a % in the path is not read as a code
    return argv if used else argv + [path]


def _recent_key(mime):
    return "open_with/" + mime.replace("/", "_")


def recent(mime):
    return [str(k) for k in settings().value(_recent_key(mime), [], type=list)]


def remember(mime, key):
    s = settings()
    s.setValue(_recent_key(mime), ([key] + [k for k in recent(mime) if k != key])[:RECENT])


def choices(mime, apps):
    """Recent choices first (still installed apps and own commands), then the rest."""
    by_key = {a[0]: a for a in apps}
    first = []
    for k in recent(mime):
        if k in by_key:
            first.append(by_key.pop(k))
        elif k.startswith("cmd:"):
            first.append((k, k[4:], k[4:]))
    return first + list(by_key.values())


class OpenWithDialog(QDialog):
    def __init__(self, path, apps, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Open with")
        self.list = QListWidget()
        for app in apps:
            item = QListWidgetItem(app[1])
            item.setData(Qt.UserRole, app)
            self.list.addItem(item)
        self.list.addItem(OTHER)
        self.list.setCurrentRow(0)
        self.list.itemActivated.connect(lambda _: self.accept())
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        QShortcut(QKeySequence("Esc"), self, self.reject)  # QDialog's own Esc did not reach it on Cinnamon
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(os.path.basename(path)))
        lay.addWidget(self.list)
        lay.addWidget(buttons)
        self.resize(360, 420)

    def chosen(self):
        """(key, name, template) of the selected row; None for 'Other command…'."""
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None


def ask_command(parent):
    text, ok = QInputDialog.getText(parent, "Open with", "Command (the path is appended, or put %f):")
    text = text.strip()
    return ("cmd:" + text, text, text) if ok and text else None


def run(parent, path, cwd):
    """Show the picker and start the choice; returns a status text or None."""
    if sys.platform == "win32":  # the system's own "How do you want to open this file?" (Windows 10+)
        if not QProcess.startDetached("OpenWith.exe", [path], cwd)[0]:
            log.error("Open with: could not start OpenWith.exe for %s", path)
            return "Could not start OpenWith.exe"
        return None
    mime, types = mime_types(path)
    apps = choices(mime, mac_apps() if sys.platform == "darwin" else linux_apps(types))
    dialog = OpenWithDialog(path, apps, parent)
    if not dialog.exec():
        return None
    app = dialog.chosen() or ask_command(parent)
    if not app:
        return None
    try:
        argv = command(app[2], path)
    except ValueError as err:  # unbalanced quotes in a typed command
        return f"Bad command: {err}"
    if not QProcess.startDetached(argv[0], argv[1:], cwd)[0]:
        log.error("Open with: could not start %s", argv)
        return f"Could not start {argv[0]}"
    log.info("Open with %s: %s", app[1], path)
    remember(mime, app[0])
    return f"Opened with {app[1]}"
