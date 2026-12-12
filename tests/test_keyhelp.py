"""F1 key overview: opens, closes, matches the Keys table in README.md."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from ncmd import keyhelp
from test_main import key, win  # noqa: F401 (fixture)

README = Path(__file__).resolve().parent.parent / "README.md"


def readme_keys():
    lines = README.read_text(encoding="utf-8").split("## Keys", 1)[1].splitlines()
    start = lines.index("|---|---|") + 1
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append(tuple(c.strip() for c in line.strip().strip("|").split("|")))
    return rows


def test_help_matches_readme_keys_table():
    assert keyhelp.KEYS == readme_keys()  # edit both: README.md ## Keys and ncmd/keyhelp.py


def test_markdown_to_html():
    assert keyhelp.to_html("pattern `*.jpg *.png` or *No*") == \
        "pattern <code><b>*.jpg *.png</b></code> or <i>No</i>"
    assert keyhelp.to_html("`a<b`") == "<code><b>a&lt;b</b></code>"


def help_windows():
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.windowTitle() == "ncmd keys"
            and w.isVisible()]


def test_f1_opens_and_esc_closes(win):
    key(win, Qt.Key_F1)
    [dialog] = help_windows()
    text = dialog.findChild(keyhelp.QTextBrowser).toPlainText()
    assert "quick view on/off" in text and "Docked terminal" in text and "*.jpg *.png" in text
    QTest.keyClick(dialog.focusWidget(), Qt.Key_Escape)
    assert help_windows() == []


def test_f1_button(win):
    next(b for b in win.findChildren(QPushButton) if b.text() == "F1 Help").click()
    [dialog] = help_windows()
    dialog.close()
