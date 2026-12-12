"""Built-in viewer: text (encoding detection, syntax highlighting via pygments) and hex.

Images, PDF and the F3 window follow in WP11, quick view in WP12.
Try it alone: python -m ncmd.viewer FILE
"""
import os
import sys

from pygments.lexers import get_lexer_for_filename
from pygments.lexers.special import TextLexer
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound
from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QKeySequence, QPalette,
                           QShortcut, QSyntaxHighlighter, QTextCharFormat)
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListView, QPlainTextEdit,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .panel import format_size

# shortcut: no streaming for multi-GB files, upgrade if large logs become a real use case
LIMIT = 10 * 1024 * 1024
# pygments + formats take ~2.5 s per MB (measured); bigger texts are shown without colours
HIGHLIGHT_LIMIT = 256 * 1024
BOMS = ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))


def load(path, limit=LIMIT):
    """(first limit bytes, truncated)."""
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    return data[:limit], len(data) > limit


def decode(data, truncated=False):
    """(text, encoding) or None for binary data.

    BOM first, then UTF-8, then Windows-1252, then Latin-1 (which never fails).
    A UTF-8 character cut in half by the size limit is dropped instead of failing.
    """
    for bom, enc in BOMS:
        if data.startswith(bom):
            return data.decode(enc, errors="replace"), enc.removesuffix("-sig")
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError as e:
        if truncated and e.start >= len(data) - 3 and e.reason == "unexpected end of data":
            return data[:e.start].decode("utf-8"), "utf-8"
    for enc in ("cp1252", "latin-1"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            pass


def hex_line(data, offset):
    """'00000010  48 65 6c 6c 6f 20 57 6f  72 6c 64 0a           |Hello World.|'"""
    chunk = data[offset:offset + 16]
    hexpart = f"{chunk[:8].hex(' ')}  {chunk[8:].hex(' ')}"
    text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
    return f"{offset:08x}  {hexpart:<48}  |{text}|"


class HexModel(QAbstractListModel):
    """16 bytes per row, formatted only when a row is painted; millions of rows stay fast."""

    def __init__(self, data=b""):
        super().__init__()
        self.raw = data

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else (len(self.raw) + 15) // 16

    def data(self, index, role=Qt.DisplayRole):
        return hex_line(self.raw, index.row() * 16) if role == Qt.DisplayRole else None


def _utf16_len(s):
    return len(s.encode("utf-16-le")) // 2  # Qt positions count UTF-16 units, not code points


def highlight_formats(text, filename, dark=False):
    """{line number: [(column, length, QTextCharFormat)]}, empty if no lexer fits."""
    try:
        lexer = get_lexer_for_filename(filename, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return {}
    if isinstance(lexer, TextLexer):
        return {}
    style = get_style_by_name("native" if dark else "default")
    cache, lines, line, col = {}, {}, 0, 0
    for _, ttype, value in lexer.get_tokens_unprocessed(text):
        if ttype not in cache:
            s = style.style_for_token(ttype)
            fmt = None
            if s["color"] or s["bold"] or s["italic"]:
                fmt = QTextCharFormat()
                if s["color"]:
                    fmt.setForeground(QColor("#" + s["color"]))
                if s["bold"]:
                    fmt.setFontWeight(QFont.Bold)
                fmt.setFontItalic(bool(s["italic"]))
            cache[ttype] = fmt
        fmt = cache[ttype]
        for i, part in enumerate(value.split("\n")):
            if i:
                line, col = line + 1, 0
            n = _utf16_len(part)
            if fmt and n:
                lines.setdefault(line, []).append((col, n, fmt))
            col += n
    return lines


class _Highlighter(QSyntaxHighlighter):
    """Applies formats computed once by pygments over the whole text, so multi-line tokens
    (docstrings, block comments) are right, which per-line lexing would get wrong."""

    def __init__(self, document, lines):
        self.lines = lines  # before super(): attaching the document highlights at once
        super().__init__(document)

    def highlightBlock(self, text):
        for col, n, fmt in self.lines.get(self.currentBlock().blockNumber(), ()):
            self.setFormat(col, n, fmt)


class Viewer(QWidget):
    """Text or hex view of one file. F4 (or the Hex button) toggles hex for text files."""

    def __init__(self, parent=None):
        super().__init__(parent)
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.path = None
        self.info = QLabel()
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.open_button = QPushButton("Open with default app")
        self.open_button.setFocusPolicy(Qt.NoFocus)
        self.open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.path)))
        self.hex_button = QPushButton("Hex (F4)")
        self.hex_button.setCheckable(True)
        self.hex_button.setFocusPolicy(Qt.NoFocus)
        self.hex_button.toggled.connect(self._show_hex)
        QShortcut(QKeySequence("F4"), self, self.hex_button.toggle,
                  context=Qt.WidgetWithChildrenShortcut)

        self.text = QPlainTextEdit(readOnly=True, lineWrapMode=QPlainTextEdit.NoWrap)
        self.text.setFont(mono)
        self.hex_model = HexModel()
        self.hex = QListView(uniformItemSizes=True)
        self.hex.setFont(mono)
        self.hex.setModel(self.hex_model)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.text)
        self.stack.addWidget(self.hex)
        self._highlighter = None

        top = QHBoxLayout()
        top.addWidget(self.info, 1)
        top.addWidget(self.open_button)
        top.addWidget(self.hex_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.stack)

    def open(self, path):
        self.path = path
        try:
            data, truncated = load(path)
            size = os.path.getsize(path)
            error = None
        except OSError as e:
            data, truncated, size, error = b"", False, 0, e.strerror
        decoded = decode(data, truncated)
        self.hex_model.beginResetModel()
        self.hex_model.raw = data
        self.hex_model.endResetModel()
        self._set_text(*(decoded or ("", None)))
        enc = decoded[1] if decoded else "binary"
        note = f" · first {format_size(LIMIT)} shown" if truncated else ""
        self.info.setText(f"{path}: {error}" if error else
                          f"{os.path.basename(path)} · {format_size(size)} · {enc}{note}")
        self.open_button.setVisible(truncated)
        self.hex_button.setEnabled(decoded is not None)
        self.hex_button.setChecked(decoded is None)
        self._show_hex(decoded is None)

    def _set_text(self, text, encoding):
        if self._highlighter:
            self._highlighter.setDocument(None)
            self._highlighter = None
        text = text.replace("\r\n", "\n")
        self.text.setPlainText(text)
        if encoding and len(text) <= HIGHLIGHT_LIMIT:
            dark = self.palette().color(QPalette.Base).lightness() < 128
            lines = highlight_formats(text, os.path.basename(self.path), dark)
            if lines:
                self._highlighter = _Highlighter(self.text.document(), lines)

    def _show_hex(self, on):
        self.stack.setCurrentWidget(self.hex if on else self.text)


def main():
    app = QApplication(sys.argv)
    viewer = Viewer()
    viewer.resize(900, 700)
    viewer.open(sys.argv[1])
    viewer.setWindowTitle(f"ncmd viewer — {sys.argv[1]}")
    viewer.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
