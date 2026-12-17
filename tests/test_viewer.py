"""WP10: text/hex viewer."""
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import wait_until
from ncmd import viewer
from ncmd.viewer import Viewer, decode, hex_line, highlight_formats, load


@pytest.mark.parametrize("data, expected", [
    ("Grüße".encode(), ("Grüße", "utf-8")),
    (b"\xef\xbb\xbfhi", ("hi", "utf-8")),
    ("hi".encode("utf-16"), ("hi", "utf-16")),
    (b"Gr\xfc\xdfe \x80", ("Grüße €", "cp1252")),
    (b"\x81\x8d", ("\x81\x8d", "latin-1")),  # undefined in cp1252
    (b"ELF\0\1\2", None),
])
def test_decode(data, expected):
    assert decode(data) == expected


def test_decode_utf8_cut_by_limit():
    data = "aä".encode()[:-1]  # second byte of 'ä' cut off
    assert decode(data, truncated=True) == ("a", "utf-8")
    assert decode(data, truncated=False)[1] == "cp1252"  # not cut: really not UTF-8


def test_load_truncates(tmp_path):
    f = tmp_path / "big"
    f.write_bytes(b"x" * 100)
    assert load(f, limit=100) == (b"x" * 100, False)
    assert load(f, limit=40) == (b"x" * 40, True)


def test_hex_line():
    assert hex_line(b"Hello World\n", 0) == (
        "00000000  48 65 6c 6c 6f 20 57 6f  72 6c 64 0a" + " " * 12 + "  |Hello World.|")
    full = hex_line(bytes(range(32)), 16)
    assert full.startswith("00000010  10 11 12 13 14 15 16 17  18 19 1a 1b 1c 1d 1e 1f  |")


def test_highlight_multiline_docstring_and_utf16_columns(qapp):
    text = 'x = "🙂"\n"""doc\nstill doc"""\n'
    lines = highlight_formats(text, "a.py")
    assert 2 in lines  # second line of the docstring is coloured too
    # line 0 tokens: '"' at 4, '🙂' at 5 (2 UTF-16 units), closing '"' at 7, not 6
    assert [(col, n) for col, n, _ in lines[0]][-3:] == [(4, 1), (5, 2), (7, 1)]


def test_highlight_yaml_with_lexer_own_token_types(qapp):
    """pygments' YAML lexer uses Literal.Scalar.Plain, unknown to the styles: parent colour, no crash."""
    assert highlight_formats("name: tests\njobs:\n  - run: echo hi\n", "ci.yml")


def test_highlight_unknown_or_plain_text_is_empty(qapp):
    assert highlight_formats("hello", "notes.txt") == {}
    assert highlight_formats("hello", "file.unknownext") == {}


def test_viewer_text_file(qapp, tmp_path):
    f = tmp_path / "a.py"
    f.write_text("def f():\r\n    return 1\r\n")
    v = Viewer()
    v.open(str(f))
    assert v.stack.currentWidget() is v.text
    assert v.text.toPlainText() == "def f():\n    return 1\n"
    assert "utf-8" in v.info.text() and v._highlighter is not None
    assert v.hex_button.isEnabled()
    v.hex_button.toggle()
    assert v.stack.currentWidget() is v.hex and v.hex_model.rowCount() == 2


def test_markdown_preview_toggles_is_kept_and_only_for_md(qapp, tmp_path):
    md = tmp_path / "notes.md"
    md.write_text("# Title\n\nSome *text* here\n")
    txt = tmp_path / "notes.txt"
    txt.write_text("# Title\n")
    v = Viewer()
    v.open(str(md))  # rendered by default
    assert v.stack.currentWidget() is v.preview and v.md_button.isEnabled()
    v.md_shortcut.activated.emit()  # F5: source
    assert v.stack.currentWidget() is v.text
    v.md_shortcut.activated.emit()  # F5: rendered again
    assert v.stack.currentWidget() is v.preview
    assert "Title" in v.preview.toPlainText() and "#" not in v.preview.toPlainText()
    v.open_find()  # find works in the preview too
    v.find.setText("text")
    v.search()
    assert v.preview.textCursor().selectedText() == "text"
    v.hex_button.toggle()  # F4: hex wins, F5 again leaves hex for the preview
    assert v.stack.currentWidget() is v.hex
    v.md_button.toggle()
    v.md_button.toggle()
    assert v.stack.currentWidget() is v.preview and not v.hex_button.isChecked()
    v.open(str(txt))  # not Markdown: text, button off
    assert v.stack.currentWidget() is v.text and not v.md_button.isEnabled()
    v.md_shortcut.activated.emit()
    assert v.stack.currentWidget() is v.text
    w = Viewer()  # the next viewer starts in the preview
    w.open(str(md))
    assert w.stack.currentWidget() is w.preview
    w.md_button.toggle()  # source is kept too
    u = Viewer()
    u.open(str(md))
    assert u.stack.currentWidget() is u.text


def test_viewer_binary_forces_hex(qapp, tmp_path):
    f = tmp_path / "bin"
    f.write_bytes(bytes(range(256)))
    v = Viewer()
    v.open(str(f))
    assert v.stack.currentWidget() is v.hex and not v.hex_button.isEnabled()
    assert v.hex_model.rowCount() == 16 and "binary" in v.info.text()


def test_viewer_truncated_shows_hint(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(viewer, "LIMIT", 10)
    monkeypatch.setattr(viewer.load, "__defaults__", (10,))
    f = tmp_path / "log.txt"
    f.write_text("0123456789abcdef")
    v = Viewer()
    v.open(str(f))
    assert v.text.toPlainText() == "0123456789"
    assert "first 10 B shown" in v.info.text()


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root reads everything; Windows ignores chmod")
def test_viewer_unreadable_file(qapp, tmp_path):
    f = tmp_path / "secret"
    f.write_text("x")
    f.chmod(0)
    v = Viewer()
    v.open(str(f))
    assert v.info.text() == f"{f}: {os.strerror(13)}" and v.text.toPlainText() == ""  # EACCES, localised


# --- WP11: images, PDF, other formats, F3 window ------------------------------------------
def make_png(path, w=40, h=20):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(0x3366CC)
    assert img.save(str(path))


def make_pdf(path, pages=2):
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A6))
    painter = QPainter(writer)
    for i in range(pages):
        if i:
            writer.newPage()
        painter.drawText(100, 100, f"page {i + 1}")
    painter.end()


def test_classify(qapp, tmp_path):
    make_png(tmp_path / "p.png")
    make_pdf(tmp_path / "d.pdf")
    (tmp_path / "v.mp4").write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 100)
    (tmp_path / "prog").write_bytes(b"\x7fELF\2\1\1" + b"\0" * 100)
    (tmp_path / "t.txt").write_text("hi")
    (tmp_path / "fake.png").write_text("not an image")
    (tmp_path / "x.docx").write_bytes(b"PK\3\4" + b"\0" * 100)
    kinds = {n: viewer.classify(str(tmp_path / n)) for n in
             ("p.png", "d.pdf", "v.mp4", "prog", "t.txt", "fake.png", "x.docx", "missing")}
    assert kinds == {"p.png": "image", "d.pdf": "pdf", "v.mp4": "external", "prog": "text",
                     "t.txt": "text", "fake.png": "text", "x.docx": "external", "missing": "text"}


def test_classify_windows_programs_never_run(qapp, tmp_path):
    """WP26: F3 on Windows programs and installers shows hex instead of starting them."""
    binary = b"\0\1\2\xff" * 100
    for name, data in [("setup.exe", b"MZ\x90\0" + binary), ("old.com", b"MZ" + binary),
                       ("renamed.dat", b"MZ" + binary), ("pack.msi", b"\xd0\xcf\x11\xe0" + binary),
                       ("link.lnk", b"L\0\0\0" + binary), ("app.jar", b"PK\3\4" + binary)]:
        (tmp_path / name).write_bytes(data)
        assert viewer.classify(str(tmp_path / name)) == "text", name


def test_programs_never_run_with_other_mime_names(qapp, tmp_path, monkeypatch):
    """macOS's Qt-bundled MIME database names programs differently: content and name decide too."""
    class Unknown:
        def mimeTypeForFile(self, path):
            return type("Mime", (), {"name": lambda self: "application/x-something-else"})()

    monkeypatch.setattr(viewer, "QMimeDatabase", Unknown)
    binary = b"\0\1\2\xff" * 100
    for name, data in [("prog", b"\x7fELF\2\1\1" + binary), ("tool", b"\xcf\xfa\xed\xfe" + binary),
                       ("fat", b"\xca\xfe\xba\xbe" + binary), ("pack.MSI", b"\xd0\xcf\x11\xe0" + binary),
                       ("link.lnk", b"L\0\0\0" + binary), ("app.jar", b"PK\3\4" + binary)]:
        (tmp_path / name).write_bytes(data)
        assert viewer.classify(str(tmp_path / name)) == "text", name
    (tmp_path / "x.docx").write_bytes(b"PK\3\4" + binary)
    assert viewer.classify(str(tmp_path / "x.docx")) == "external"  # documents still go to their app


def test_viewer_image(qapp, tmp_path):
    make_png(tmp_path / "p.png", 400, 200)
    v = Viewer()
    v.resize(200, 300)
    v.show()
    v.open(str(tmp_path / "p.png"))
    assert v.stack.currentWidget() is v.image and not v.hex_button.isEnabled()
    assert "400 × 200 png" in v.info.text()
    assert v.image.scale() * 400 <= v.image.viewport().width()  # scaled down to fit, never up
    v.close()


def test_image_zoom(qapp, tmp_path):
    """WP35: Ctrl++ / Ctrl+- / Ctrl+0 and Ctrl+wheel; zoomed in, the image scrolls."""
    # far bigger than any window: CI's offscreen window came out wider than the 300 px asked for
    make_png(tmp_path / "p.png", 4000, 2000)
    v = Viewer()
    v.resize(300, 300)
    show(v)
    v.open(str(tmp_path / "p.png"))
    fit = v.image.scale()
    assert fit < 1
    QTest.keyClick(v.image.viewport(), Qt.Key_Plus, Qt.ControlModifier)
    assert v.image.scale() == pytest.approx(fit * 1.25)
    for _ in range(4):
        QTest.keyClick(v.image.viewport(), Qt.Key_Equal, Qt.ControlModifier)
    qapp.processEvents()
    h = v.image.horizontalScrollBar()
    assert h.maximum() > 0  # bigger than the window
    assert h.value() == pytest.approx(h.maximum() / 2, rel=0.05)  # zoomed around the middle
    QTest.keyClick(v.image.viewport(), Qt.Key_0, Qt.ControlModifier)
    qapp.processEvents()  # the scroll bars go away
    assert v.image.zoom is None and v.image.scale() == pytest.approx(fit)
    wheel(v.image.viewport(), -120)
    assert v.image.scale() == pytest.approx(fit / 1.25)
    v.image.set_zoom(16)
    QTest.keyClick(v.image.viewport(), Qt.Key_Plus, Qt.ControlModifier)
    assert v.image.zoom == viewer.MAX_ZOOM
    make_png(tmp_path / "small.png", 10, 10)
    v.open(str(tmp_path / "small.png"))  # a new file starts fitted again
    assert v.image.zoom is None and v.image.scale() == 1
    v.close()


def show(v):
    v.show()
    v.activateWindow()
    assert QTest.qWaitForWindowActive(v)  # shortcuts need the active window


def wheel(widget, delta):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    pos = QPointF(widget.rect().center())
    QApplication.sendEvent(widget, QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(),
                                               QPoint(0, delta), Qt.NoButton, Qt.ControlModifier,
                                               Qt.NoScrollPhase, False))


def test_pdf_zoom(qapp, tmp_path):
    make_pdf(tmp_path / "d.pdf")
    v = Viewer()
    v.resize(400, 400)
    show(v)
    v.open(str(tmp_path / "d.pdf"))
    QTest.keyClick(v.pdf.viewport(), Qt.Key_Plus, Qt.ControlModifier)
    assert v.pdf.zoomMode() == QPdfView.ZoomMode.Custom
    first = v.pdf.zoomFactor()
    wheel(v.pdf.viewport(), 120)
    assert v.pdf.zoomFactor() == pytest.approx(first * 1.25)
    QTest.keyClick(v.pdf.viewport(), Qt.Key_Minus, Qt.ControlModifier)
    assert v.pdf.zoomFactor() == pytest.approx(first)
    QTest.keyClick(v.pdf.viewport(), Qt.Key_0, Qt.ControlModifier)
    assert v.pdf.zoomMode() == QPdfView.ZoomMode.FitToWidth
    v.zoom(1)
    v.open(str(tmp_path / "d.pdf"))  # a new file starts fitted again
    assert v.pdf.zoomMode() == QPdfView.ZoomMode.FitToWidth
    v.close()


def test_text_font_size(qapp, tmp_path):
    """Ctrl++ / Ctrl+- / Ctrl+0 and Ctrl+wheel change the text and hex font, limited and kept."""
    (tmp_path / "t.txt").write_text("hello\n")
    v = Viewer()
    show(v)
    v.open(str(tmp_path / "t.txt"))
    size = v.default_size
    QTest.keyClick(v.text, Qt.Key_Plus, Qt.ControlModifier)
    assert v.text.font().pointSize() == v.hex.font().pointSize() == size + 1
    QTest.sendKeyEvent(QTest.KeyAction.Press, v.text, Qt.Key_BracketRight, "+", Qt.ControlModifier)  # German Cmd++
    assert v.text.font().pointSize() == size + 2
    wheel(v.text.viewport(), -120)
    assert v.text.font().pointSize() == size + 1
    v.close()
    w = Viewer()  # kept for the next viewer
    assert w.text.font().pointSize() == size + 1
    show(w)
    w.open(str(tmp_path / "t.txt"))
    w.hex_button.toggle()
    QTest.keyClick(w.hex, Qt.Key_0, Qt.ControlModifier)
    assert w.hex.font().pointSize() == w.text.font().pointSize() == size
    for _ in range(50):
        w.zoom(-1)
    assert w.text.font().pointSize() == viewer.MIN_FONT
    w.close()


def test_viewer_pdf(qapp, tmp_path):
    make_pdf(tmp_path / "d.pdf", pages=3)
    v = Viewer()
    v.open(str(tmp_path / "d.pdf"))
    assert v.stack.currentWidget() is v.pdf and "3 pages" in v.info.text()
    v.open(str(tmp_path / "missing.pdf"))
    assert v.info.text().endswith("missing.pdf: cannot open PDF (FileNotFound)")


def test_open_window_closes_on_escape(qapp, tmp_path):
    (tmp_path / "t.txt").write_text("hi")
    w = viewer.open_window(str(tmp_path / "t.txt"))
    assert w.isWindow() and w.text.toPlainText() == "hi"
    assert QTest.qWaitForWindowActive(w)
    gone = []
    w.destroyed.connect(lambda: gone.append(1))  # WA_DeleteOnClose
    QTest.keyClick(w.text, Qt.Key_Escape)
    wait_until(lambda: gone)


def test_find_in_viewer_window(qapp, tmp_path):
    (tmp_path / "t.txt").write_text("one Two\nthree two\n")
    w = viewer.open_window(str(tmp_path / "t.txt"))
    assert QTest.qWaitForWindowActive(w)
    QTest.keyClick(w.text, Qt.Key_F, Qt.ControlModifier)
    assert w.find.isVisible() and w.find.hasFocus()
    QTest.keyClicks(w.find, "two")  # typing searches, case-insensitive
    sel = lambda: w.text.textCursor().selectionStart()  # noqa: E731
    assert w.text.textCursor().selectedText() == "Two" and sel() == 4
    QTest.keyClick(w.find, Qt.Key_Return)
    assert sel() == 14
    QTest.keyClick(w.find, Qt.Key_Return)  # wraps to the start
    assert sel() == 4
    QTest.keyClick(w.find, Qt.Key_Return, Qt.ShiftModifier)  # previous, wraps to the end
    assert sel() == 14
    QTest.keyClicks(w.find, "x")
    assert w.find.styleSheet()  # not found: red
    QTest.keyClick(w.find, Qt.Key_Escape)  # first Esc closes the field only
    assert not w.find.isVisible() and w.isVisible()
    QTest.keyClick(w.text, Qt.Key_F7)  # F7 like the NC viewer
    assert w.find.isVisible()
    w.hex_button.toggle()  # hex view: no search
    assert not w.find.isVisible()
    QTest.keyClick(w.hex, Qt.Key_F7)
    assert not w.find.isVisible()
    w.close()
