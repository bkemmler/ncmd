"""WP10: text/hex viewer."""
import os

import pytest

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
    assert v.hex_button.isEnabled() and not v.open_button.isVisibleTo(v)
    v.hex_button.toggle()
    assert v.stack.currentWidget() is v.hex and v.hex_model.rowCount() == 2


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
    assert "first 10 B shown" in v.info.text() and v.open_button.isVisibleTo(v)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_viewer_unreadable_file(qapp, tmp_path):
    f = tmp_path / "secret"
    f.write_text("x")
    f.chmod(0)
    v = Viewer()
    v.open(str(f))
    assert v.info.text() == f"{f}: {os.strerror(13)}" and v.text.toPlainText() == ""  # EACCES, localised
