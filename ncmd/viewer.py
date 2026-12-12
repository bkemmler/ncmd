"""Built-in viewer: text (encoding detection, syntax highlighting via pygments), hex,
images and PDF. F3 opens it in its own window (open_window); quick view follows in WP12.
Try it alone: python -m ncmd.viewer FILE
"""
import os
import sys

from pygments.lexers import get_lexer_for_filename
from pygments.lexers.special import TextLexer
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound
from PySide6.QtCore import QAbstractListModel, QMimeDatabase, QModelIndex, Qt, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QImage, QImageReader,
                           QKeySequence, QPalette, QPixmap, QShortcut, QSyntaxHighlighter,
                           QTextCharFormat)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListView, QPlainTextEdit,
                               QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from .panel import format_size

# shortcut: no streaming for multi-GB files, upgrade if large logs become a real use case
LIMIT = 10 * 1024 * 1024
# pygments + formats take ~2.5 s per MB (measured); bigger texts are shown without colours
HIGHLIGHT_LIMIT = 256 * 1024
BOMS = ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))
# Unknown or program binaries go to hex instead of the default app, so F3 never runs anything.
HEX_MIMES = {"application/octet-stream", "application/x-executable", "application/x-sharedlib",
             "application/x-pie-executable", "application/x-mach-binary", "application/x-object"}


def classify(path):
    """'image', 'pdf', 'text' (text or hex, decided by decode) or 'external' (default app)."""
    mime = QMimeDatabase().mimeTypeForFile(path).name()
    if mime.startswith(("audio/", "video/")):
        return "external"
    if mime.startswith("image/") and QImageReader(path).canRead():
        return "image"
    if mime == "application/pdf":
        return "pdf"
    try:
        with open(path, "rb") as f:
            head = f.read(8192)
    except OSError:
        return "text"  # the viewer shows the error
    if decode(head, truncated=True) is None and mime not in HEX_MIMES:
        return "external"
    return "text"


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


class _ImageView(QLabel):
    """Fits the image into the window, never scales it up."""

    def __init__(self):
        super().__init__(alignment=Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)  # else the pixmap pins the size
        self.original = QPixmap()

    def set_image(self, image):
        self.original = QPixmap.fromImage(image)
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        o = self.original
        if o.isNull() or (o.width() <= self.width() and o.height() <= self.height()):
            self.setPixmap(o)
        else:
            self.setPixmap(o.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))


class Viewer(QWidget):
    """Text, hex, image or PDF view of one file. F4 (or the Hex button) toggles hex for text."""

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
        self.hex_shortcut = QShortcut(QKeySequence("F4"), self, self.hex_button.toggle)
        self.hex_shortcut.setContext(Qt.WidgetWithChildrenShortcut)  # PySide ignores context= here

        self.text = QPlainTextEdit(readOnly=True, lineWrapMode=QPlainTextEdit.NoWrap)
        self.text.setFont(mono)
        self.hex_model = HexModel()
        self.hex = QListView(uniformItemSizes=True)
        self.hex.setFont(mono)
        self.hex.setModel(self.hex_model)
        self.image = _ImageView()
        self.pdf_doc = QPdfDocument(self)
        self.pdf = QPdfView()
        self.pdf.setDocument(self.pdf_doc)
        self.pdf.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdf.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.stack = QStackedWidget()
        for w in (self.text, self.hex, self.image, self.pdf):
            self.stack.addWidget(w)
        self._highlighter = None

        top = QHBoxLayout()
        top.addWidget(self.info, 1)
        top.addWidget(self.open_button)
        top.addWidget(self.hex_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.stack)

    def clear(self, message=""):
        self.path = None
        self.pdf_doc.close()
        self.image.set_image(QImage())
        self.hex_button.setChecked(False)
        self.hex_button.setEnabled(False)
        self.open_button.setEnabled(False)
        self._set_text("", None)
        self.info.setText(message)

    def open(self, path, kind=None):
        """kind: result of classify() if the caller already has it."""
        self.clear()
        self.path = path
        self.open_button.setEnabled(True)
        kind = kind or classify(path)
        if kind == "image":
            self._open_image()
        elif kind == "pdf":
            self._open_pdf()
        else:
            self._open_text()

    def _info(self, details):
        self.info.setText(f"{os.path.basename(self.path)} · {format_size(os.path.getsize(self.path))}"
                          f" · {details}")

    def _open_image(self):
        reader = QImageReader(self.path)
        reader.setAutoTransform(True)  # honour EXIF rotation
        fmt = bytes(reader.format()).decode()  # empty once read() is done
        image = reader.read()
        if image.isNull():
            self.info.setText(f"{self.path}: {reader.errorString()}")
        else:
            self.image.set_image(image)
            self._info(f"{image.width()} × {image.height()} {fmt}")
        self.stack.setCurrentWidget(self.image)

    def _open_pdf(self):
        err = self.pdf_doc.load(self.path)
        if err == QPdfDocument.Error.None_:
            self._info(f"PDF · {self.pdf_doc.pageCount()} pages")
        else:
            self.info.setText(f"{self.path}: cannot open PDF ({err.name})")
        self.stack.setCurrentWidget(self.pdf)

    def _open_text(self):
        path = self.path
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


def open_window(path, parent=None):
    """F3: the viewer in its own window (so its F4 does not clash with the main window's F4).
    Esc, F3 or F10 close it."""
    viewer = Viewer(parent)
    viewer.setWindowFlag(Qt.Window)
    viewer.setAttribute(Qt.WA_DeleteOnClose)
    for key in ("Esc", "F3", "F10"):
        QShortcut(QKeySequence(key), viewer, viewer.close)
    viewer.setWindowTitle(f"{os.path.basename(path)} — ncmd viewer")
    if parent:
        viewer.setGeometry(parent.geometry())
    else:
        viewer.resize(900, 700)
    viewer.open(path)
    viewer.show()
    viewer.activateWindow()
    return viewer


def main():
    app = QApplication(sys.argv)
    open_window(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
