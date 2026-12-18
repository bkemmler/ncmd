"""Built-in editor (Shift+F4): a QPlainTextEdit window for small text edits.

Keeps the file's encoding, BOM and line endings, colours like the viewer, Ctrl+F search.
Not a programmer's editor: no undo after closing, no auto-indent, no multiple files.
"""
import contextlib
import logging
import os
import stat
import tempfile

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QVBoxLayout, QWidget

from .settingsdlg import settings
from .viewer import ZOOM_TEXT, _Highlighter, decode, find_text, font_size, highlight_formats, load

log = logging.getLogger(__name__)
# pygments runs again after each typing pause; ~0.15 s at this size (viewer: 2.5 s per MB)
HIGHLIGHT_LIMIT = 64 * 1024


def write(path, data):
    """Write via a temporary file + rename, so a crash never leaves half a file.

    Symlinks: the target is replaced. Files of another owner, with hard links, or in a folder we
    cannot write to are written in place instead (a rename would change owner or break the link).
    """
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
        in_place = st.st_nlink > 1 or (hasattr(os, "getuid") and st.st_uid != os.getuid())
    except FileNotFoundError:
        st, in_place = None, False
    if not in_place:
        try:
            fd, tmp = tempfile.mkstemp(prefix=".ncmd-", dir=os.path.dirname(real))
        except OSError:
            in_place = True
    if in_place:
        with open(real, "wb") as f:
            f.write(data)
        return
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if st:
            os.chmod(tmp, stat.S_IMODE(st.st_mode))
        else:  # mkstemp makes 0600; a new file gets what open() would give (0666 minus umask)
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp, 0o666 & ~umask)
        os.replace(tmp, real)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


def read(path):
    """(text with '\\n' line ends, encoding, bom, eol) of an existing file, a new one: ('', 'utf-8', False, '\\n').

    Raises ValueError for binary or too big files, OSError when unreadable.
    """
    if not os.path.exists(path):
        return "", "utf-8", False, os.linesep
    data, truncated = load(path)
    if truncated:
        raise ValueError("too big for the built-in editor (over 10 MB)")
    decoded = decode(data)
    if decoded is None:
        raise ValueError("binary file, the built-in editor shows text only")
    text, enc = decoded
    eol = "\r\n" if "\r\n" in text else "\n"  # on the text: UTF-16 stores it as b"\r\0\n\0"
    return text.replace("\r\n", "\n"), enc, data.startswith(b"\xef\xbb\xbf"), eol


def encode(text, enc, bom, eol):
    """Bytes as read() found them: same encoding, BOM and line ends (utf-16 writes its own BOM)."""
    data = text.replace("\n", eol).encode(enc)
    return b"\xef\xbb\xbf" + data if bom else data


class Editor(QWidget):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.path = path
        self.text, self.enc, self.bom, self.eol = "", "utf-8", False, "\n"
        self.edit = QPlainTextEdit()
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.default_size = mono.pointSize() if mono.pointSize() > 0 else 10  # -1: font set in pixels
        mono.setPointSize(font_size(settings().value("editor_font_size", self.default_size, type=int)))
        self._set_font(mono)
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.edit.installEventFilter(self)  # zoom keys by typed text (macOS German layout), see eventFilter
        self.edit.viewport().installEventFilter(self)  # Ctrl+wheel
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find (Enter / F3: next, Shift+Enter / Shift+F3: previous, Esc: close)")
        self.find.setClearButtonEnabled(True)
        self.find.hide()
        self.find.returnPressed.connect(lambda: self.search())
        self.find.textEdited.connect(lambda: self.search(from_start=True))
        self.status = QLabel()
        bar = QHBoxLayout()
        bar.addWidget(self.find, 1)
        bar.addWidget(self.status)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.edit)
        layout.addLayout(bar)

        self._highlighter = None
        self._recolour = QTimer(self, singleShot=True, interval=500, timeout=self._colour)
        self.edit.textChanged.connect(self._recolour.start)
        self.edit.cursorPositionChanged.connect(self._show_status)
        self.edit.modificationChanged.connect(self._show_status)
        for key, handler in (("Ctrl+S", self.save), ("F2", self.save), ("Ctrl+F", self.open_find),
                             ("F3", self.search), ("Shift+F3", lambda: self.search(backward=True)),
                             ("Esc", self.escape), ("F10", self.close)):
            QShortcut(QKeySequence(key), self, handler)
        QShortcut(QKeySequence("Shift+Return"), self.find, lambda: self.search(backward=True))
        for keys, step in ((("Ctrl++", "Ctrl+="), 1), (("Ctrl+-",), -1), (("Ctrl+0",), 0)):
            for k in keys:
                QShortcut(QKeySequence(k), self, lambda s=step: self.zoom(s))

    def _set_font(self, font):
        self.edit.setFont(font)
        self.edit.setTabStopDistance(4 * self.edit.fontMetrics().horizontalAdvance(" "))

    def zoom(self, step):
        """Ctrl++ / Ctrl+- / Ctrl+0 and Ctrl+wheel: font bigger / smaller / default, kept for the next editor."""
        font = self.edit.font()
        font.setPointSize(font_size(self.default_size if step == 0 else font.pointSize() + step))
        self._set_font(font)
        settings().setValue("editor_font_size", font.pointSize())

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Wheel and e.modifiers() & Qt.ControlModifier and e.angleDelta().y():
            self.zoom(1 if e.angleDelta().y() > 0 else -1)
            return True
        if e.type() == QEvent.KeyPress and e.modifiers() & Qt.ControlModifier and e.text() in ZOOM_TEXT:
            self.zoom(ZOOM_TEXT[e.text()])
            return True
        return super().eventFilter(obj, e)

    def load(self):
        """False (with a message) if the file cannot be edited here."""
        try:
            text, self.enc, self.bom, self.eol = read(self.path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self.parent(), "Edit", f"{self.path}:\n{getattr(e, 'strerror', None) or e}")
            return False
        self.edit.setPlainText(text)
        self.edit.document().setModified(False)
        self._colour()
        self._show_status()
        return True

    def _show_status(self):
        cursor = self.edit.textCursor()
        eol = "CRLF" if self.eol == "\r\n" else "LF"
        bom = " BOM" if self.bom else ""
        self.status.setText(f"{cursor.blockNumber() + 1}:{cursor.positionInBlock() + 1} · {self.enc}{bom} · {eol}")
        star = "*" if self.edit.document().isModified() else ""
        self.setWindowTitle(f"{star}{os.path.basename(self.path)} — ncmd editor")

    def _colour(self):
        text = self.edit.toPlainText()
        lines = {}
        if len(text) <= HIGHLIGHT_LIMIT:
            dark = self.palette().color(QPalette.Base).lightness() < 128
            lines = highlight_formats(text, os.path.basename(self.path), dark)
        if self._highlighter:
            self._highlighter.lines = lines
            self._highlighter.rehighlight()
        elif lines:
            self._highlighter = _Highlighter(self.edit.document(), lines)

    def save(self):
        """True when written. Characters the encoding cannot hold: offer UTF-8 instead."""
        text = self.edit.toPlainText()
        try:
            data = encode(text, self.enc, self.bom, self.eol)
        except UnicodeEncodeError as e:
            answer = QMessageBox.question(self, "Save", f"'{e.object[e.start:e.end]}' does not exist in {self.enc}.\n"
                                          "Save the file as UTF-8?")
            if answer != QMessageBox.Yes:
                return False
            self.enc = "utf-8"
            data = encode(text, self.enc, self.bom, self.eol)
        try:
            write(self.path, data)
        except OSError as e:
            log.error("Could not save %s: %s", self.path, e)
            QMessageBox.warning(self, "Save", f"Could not save {self.path}:\n{e.strerror}")
            return False
        log.info("Saved %s (%s)", self.path, self.enc)
        self.edit.document().setModified(False)
        self._show_status()
        return True

    def open_find(self):
        self.find.show()
        self.find.setFocus()
        self.find.selectAll()

    def search(self, backward=False, from_start=False):
        """Case-insensitive, wraps around at the end (or start)."""
        needle = self.find.text()
        if not needle:
            return self.open_find()
        found = find_text(self.edit, needle, backward, from_start)
        self.find.setStyleSheet("" if found else "background: #f4c7c3; color: black")

    def escape(self):
        if self.find.hasFocus():
            self.find.hide()
            self.edit.setFocus()
        else:
            self.close()

    def closeEvent(self, e):
        if self.edit.document().isModified():
            answer = QMessageBox.question(self, "Edit", f"Save changes to {os.path.basename(self.path)}?",
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                                          QMessageBox.Save)
            if answer == QMessageBox.Cancel or (answer == QMessageBox.Save and not self.save()):
                e.ignore()
                return
        e.accept()


def open_window(path, parent=None):
    """Shift+F4: edit path (created on the first save if missing); None if it cannot be edited."""
    editor = Editor(path, parent)
    if not editor.load():
        editor.deleteLater()
        return None
    if parent:
        editor.setGeometry(parent.geometry())
    else:
        editor.resize(900, 700)
    editor.show()
    editor.activateWindow()
    editor.edit.setFocus()
    return editor
