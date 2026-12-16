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
from PySide6.QtCore import QAbstractListModel, QEvent, QMimeDatabase, QModelIndex, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QImage, QImageReader,
                           QKeySequence, QPainter, QPalette, QPixmap, QShortcut, QSyntaxHighlighter,
                           QTextCharFormat, QTextCursor, QTextDocument)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QPlainTextEdit,
                               QPushButton, QScrollArea, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from .panel import format_size
from .settingsdlg import settings

# shortcut: no streaming for multi-GB files, upgrade if large logs become a real use case
LIMIT = 10 * 1024 * 1024
# pygments + formats take ~2.5 s per MB (measured); bigger texts are shown without colours
HIGHLIGHT_LIMIT = 256 * 1024
ZOOM_STEP, MIN_ZOOM, MAX_ZOOM = 1.25, 0.05, 16
MIN_FONT, MAX_FONT = 6, 40  # text and hex, like the terminal
ZOOM_TEXT = {"+": 1, "=": 1, "-": -1, "0": 0}
BOMS = ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))
# Unknown or program binaries go to hex instead of the default app, so F3 never runs anything.
HEX_MIMES = {"application/octet-stream", "application/x-executable", "application/x-sharedlib",
             "application/x-pie-executable", "application/x-mach-binary", "application/x-object",
             # Windows: programs, installers, shortcuts, packages (the default app would run them)
             "application/x-msdownload", "application/x-ms-dos-executable", "application/x-msi",
             "application/x-ms-shortcut", "application/vnd.microsoft.portable-executable",
             "application/java-archive", "application/appx", "application/msix", "application/x-ms-ne-executable"}
# Same by content and name, because macOS's (Qt-bundled) MIME database names some of these differently.
PROGRAM_MAGIC = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe",
                 b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")  # DOS/Windows, ELF, Mach-O 32/64 both byte orders, universal
PROGRAM_EXTS = {"exe", "com", "scr", "pif", "msi", "msix", "appx", "lnk", "jar"}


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
    program = head.startswith(PROGRAM_MAGIC) or path.rpartition(".")[2].lower() in PROGRAM_EXTS
    if decode(head, truncated=True) is None and mime not in HEX_MIMES and not program:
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
            known = ttype
            while not style.styles_token(known):  # lexer-own types (YAML Literal.Scalar.Plain)
                known = known.parent
            s = style.style_for_token(known)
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


def find_text(edit, needle, backward=False, from_start=False):
    """Select the next (previous) match in a QPlainTextEdit, case-insensitive, wrapping; True if found.
    from_start: search again from where the current match starts (typing in a find field)."""
    flags = QTextDocument.FindBackward if backward else QTextDocument.FindFlag(0)
    if from_start:
        cursor = edit.textCursor()
        cursor.setPosition(cursor.selectionStart())
        edit.setTextCursor(cursor)
    if edit.find(needle, flags):
        return True
    cursor = edit.textCursor()
    cursor.movePosition(QTextCursor.End if backward else QTextCursor.Start)
    edit.setTextCursor(cursor)
    return edit.find(needle, flags)


def font_size(size):
    """Text/hex font size within MIN_FONT..MAX_FONT points."""
    return min(MAX_FONT, max(MIN_FONT, size))


def zoomed(factor, step):
    """Next zoom factor: step +1 in, -1 out, kept within MIN_ZOOM..MAX_ZOOM."""
    return min(MAX_ZOOM, max(MIN_ZOOM, factor * ZOOM_STEP ** step))


class _Canvas(QWidget):
    """Paints the image scaled into its own rect (only the visible part is drawn)."""

    def __init__(self, view):
        super().__init__()
        self.view = view

    def paintEvent(self, e):
        o, s = self.view.original, self.view.scale()
        if o.isNull():
            return
        target = QRectF(0, 0, o.width() * s, o.height() * s)
        target.moveCenter(QRectF(self.rect()).center())
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1)  # zoomed in: show the real pixels
        p.drawPixmap(target, o, QRectF(o.rect()))


class _ImageView(QScrollArea):
    """Fits the image into the window (never scales it up) until zoomed; then it scrolls."""

    def __init__(self):
        super().__init__(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.original = QPixmap()
        self.zoom = None  # None = fit to the window
        self._centre = None  # spot to keep in the middle while a zoom step is laid out
        self.setWidget(_Canvas(self))

    def set_image(self, image):
        self.original = QPixmap.fromImage(image)
        self.set_zoom(None)

    def scale(self):
        o, vp = self.original, self.viewport()
        if self.zoom is not None or o.isNull():
            return self.zoom or 1.0
        return min(1.0, vp.width() / o.width(), vp.height() / o.height())

    def set_zoom(self, zoom):
        bars = (self.horizontalScrollBar(), self.verticalScrollBar())
        if self._centre is None:  # else steps came faster than the layout: keep the first spot
            self._centre = [(b.value() + b.pageStep() / 2) / (b.maximum() + b.pageStep()) if b.maximum()
                            else 0.5 for b in bars]
            QTimer.singleShot(0, self._recentre)  # the scroll range follows only after the layout pass
        self.zoom = zoom
        size = self.original.size() * zoom if zoom else QSize(0, 0)
        self.widget().setMinimumSize(size)  # bigger than the window: the scroll bars appear
        self.widget().update()

    def _recentre(self):
        for b, c in zip((self.horizontalScrollBar(), self.verticalScrollBar()), self._centre):
            b.setValue(round(c * (b.maximum() + b.pageStep()) - b.pageStep() / 2))
        self._centre = None

    def step(self, step):
        self.set_zoom(None if step == 0 else zoomed(self.scale(), step))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.widget().update()


class Viewer(QWidget):
    """Text, hex, image or PDF view of one file. F4 (or the Hex button) toggles hex for text,
    F5 (or the Preview button) rendered Markdown for .md files."""

    def __init__(self, parent=None):
        super().__init__(parent)
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.default_size = mono.pointSize() if mono.pointSize() > 0 else 10  # -1: font set in pixels
        mono.setPointSize(font_size(settings().value("viewer_font_size", self.default_size, type=int)))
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
        self.md_button = QPushButton("Preview (F5)")  # Markdown rendered; on/off is kept
        self.md_button.setCheckable(True)
        self.md_button.setChecked(settings().value("viewer_markdown_preview", False, type=bool))
        self.md_button.setFocusPolicy(Qt.NoFocus)
        self.md_button.toggled.connect(self._show_markdown)
        self.md_shortcut = QShortcut(QKeySequence("F5"), self,
                                     lambda: self.md_button.isEnabled() and self.md_button.toggle())
        self.md_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        for keys, step in ((("Ctrl++", "Ctrl+="), 1), (("Ctrl+-",), -1), (("Ctrl+0",), 0)):
            for k in keys:
                QShortcut(QKeySequence(k), self, lambda s=step: self.zoom(s)).setContext(
                    Qt.WidgetWithChildrenShortcut)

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
        self.preview = QTextBrowser(openExternalLinks=True)
        views = (self.text, self.hex, self.image, self.pdf, self.preview)
        for w in views:
            w.viewport().installEventFilter(self)  # Ctrl+wheel zooms (text: ours, so the size is kept)
            w.installEventFilter(self)  # zoom keys by typed text, see eventFilter
        self.stack = QStackedWidget()
        for w in views:
            self.stack.addWidget(w)
        self._highlighter = None
        self.find = QLineEdit()  # only the viewer window opens it (Ctrl+F is Find files in the main window)
        self.find.setPlaceholderText("Find (Enter: next, Shift+Enter: previous, Esc: close)")
        self.find.setClearButtonEnabled(True)
        self.find.hide()
        self.find.returnPressed.connect(lambda: self.search())
        self.find.textEdited.connect(lambda: self.search(from_start=True))
        QShortcut(QKeySequence("Shift+Return"), self.find, lambda: self.search(backward=True))

        top = QHBoxLayout()
        top.addWidget(self.info, 1)
        top.addWidget(self.open_button)
        top.addWidget(self.md_button)
        top.addWidget(self.hex_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.stack)
        layout.addWidget(self.find)

    def open_find(self):
        """Ctrl+F / F7 in the viewer window; text and Markdown preview only (hex, images and PDFs have no search)."""
        if self.stack.currentWidget() in (self.text, self.preview):
            self.find.show()
            self.find.setFocus()
            self.find.selectAll()

    def search(self, backward=False, from_start=False):
        if not self.find.text():
            return
        found = find_text(self.stack.currentWidget(), self.find.text(), backward, from_start)
        self.find.setStyleSheet("" if found else "background: #f4c7c3; color: black")

    def escape(self):
        """Esc: closes the find field first, then the viewer window."""
        if self.find.isVisible():
            self.find.hide()
            self.stack.currentWidget().setFocus()
        else:
            self.close()

    def zoom(self, step):
        """Ctrl++ / Ctrl+- / Ctrl+0 and Ctrl+wheel: font size of text and hex (kept), zoom of images and PDFs (fit)."""
        if self.stack.currentWidget() in (self.text, self.hex):
            font = self.text.font()
            font.setPointSize(font_size(self.default_size if step == 0 else font.pointSize() + step))
            self.text.setFont(font)
            self.hex.setFont(font)
            settings().setValue("viewer_font_size", font.pointSize())
        elif self.stack.currentWidget() is self.preview:
            self.preview.zoomIn(step)  # not kept; Ctrl+0 does nothing here
        elif self.stack.currentWidget() is self.image:
            self.image.step(step)
        elif self.stack.currentWidget() is self.pdf and self.pdf_doc.pageCount():
            if step == 0:
                self.pdf.setZoomMode(QPdfView.ZoomMode.FitToWidth)
                return
            factor = self.pdf.zoomFactor()
            if self.pdf.zoomMode() != QPdfView.ZoomMode.Custom:
                # shortcut: estimates the fit factor from page 1 at screen DPI, exact enough as a start.
                page = self.pdf_doc.pagePointSize(0).width() * self.pdf.logicalDpiX() / 72
                factor = self.pdf.viewport().width() / page if page > 0 else 1.0
            self.pdf.setZoomMode(QPdfView.ZoomMode.Custom)
            self.pdf.setZoomFactor(zoomed(factor, step))

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Wheel and e.modifiers() & Qt.ControlModifier and e.angleDelta().y():
            self.zoom(1 if e.angleDelta().y() > 0 else -1)
            return True
        # macOS, German layout: Cmd++ may arrive as Cmd+] and miss the shortcut; the typed text stays "+"
        if e.type() == QEvent.KeyPress and e.modifiers() & Qt.ControlModifier and e.text() in ZOOM_TEXT:
            self.zoom(ZOOM_TEXT[e.text()])
            return True
        return super().eventFilter(obj, e)

    def clear(self, message=""):
        self.path = None
        self.pdf_doc.close()
        self.pdf.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.image.set_image(QImage())
        self.hex_button.setChecked(False)
        self.hex_button.setEnabled(False)
        self.md_button.setEnabled(False)
        self.preview.clear()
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
        if decoded and path.lower().endswith((".md", ".markdown")):
            self.preview.document().setBaseUrl(QUrl.fromLocalFile(path))  # relative images and links
            self.preview.setMarkdown(decoded[0])
            self.md_button.setEnabled(True)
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
        if on:
            self.find.hide()
        md = self.md_button.isEnabled() and self.md_button.isChecked()
        self.stack.setCurrentWidget(self.hex if on else self.preview if md else self.text)

    def _show_markdown(self, on):
        settings().setValue("viewer_markdown_preview", on)
        if self.hex_button.isChecked():
            self.hex_button.setChecked(False)  # calls _show_hex
        else:
            self._show_hex(False)


def open_window(path, parent=None):
    """F3: the viewer in its own window (so its F4 does not clash with the main window's F4).
    Esc (after the find field), F3 or F10 close it; Ctrl+F or F7 search the text."""
    viewer = Viewer(parent)
    viewer.setWindowFlag(Qt.Window)
    viewer.setAttribute(Qt.WA_DeleteOnClose)
    for key, handler in (("Esc", viewer.escape), ("F3", viewer.close), ("F10", viewer.close),
                         ("Ctrl+F", viewer.open_find), ("F7", viewer.open_find)):
        QShortcut(QKeySequence(key), viewer, handler)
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
