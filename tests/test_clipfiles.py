"""WP66: Ctrl+C / Ctrl+V copy files through the clipboard (to and from other file managers)."""
from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtWidgets import QApplication

from conftest import wait_until
from test_main import key, win  # noqa: F401 (fixture)

from ncmd.panel import GNOME_FILES


def cursor_to(panel, row):
    panel.view.setCurrentIndex(panel.proxy.index(row, 0, panel.view.rootIndex()))


def test_copy_puts_urls_and_gnome_format(win, tree):  # noqa: F811
    cursor_to(win.left, 5)  # b.txt
    key(win, Qt.Key_C, Qt.ControlModifier)
    mime = QApplication.clipboard().mimeData()
    url = QUrl.fromLocalFile(str(tree / "b.txt"))
    assert mime.urls() == [url]
    assert bytes(mime.data(GNOME_FILES)).decode() == "copy\n" + url.toString()
    assert win.left.status.text() == "Copied 1 item(s) to the clipboard"


def test_paste_in_other_panel_copies(win, tree):  # noqa: F811
    cursor_to(win.left, 5)
    key(win, Qt.Key_C, Qt.ControlModifier)
    key(win, Qt.Key_Tab)  # right panel = tree/sub
    key(win, Qt.Key_V, Qt.ControlModifier)
    wait_until(lambda: (tree / "sub" / "b.txt").exists())
    assert (tree / "b.txt").exists()


def test_paste_into_same_dir_duplicates(win, tree):  # noqa: F811
    before = set(tree.iterdir())
    cursor_to(win.left, 5)
    key(win, Qt.Key_C, Qt.ControlModifier)
    key(win, Qt.Key_V, Qt.ControlModifier)
    wait_until(lambda: len(set(tree.iterdir()) - before) == 1)
    assert (tree / "b.txt").exists()


def test_paste_gnome_format_only(win, tree):  # noqa: F811
    mime = QMimeData()  # a cut in Nemo: copied, the original stays
    mime.setData(GNOME_FILES, ("cut\n" + QUrl.fromLocalFile(str(tree / "a.py")).toString()).encode())
    QApplication.clipboard().setMimeData(mime)
    key(win, Qt.Key_Tab)
    key(win, Qt.Key_V, Qt.ControlModifier)
    wait_until(lambda: (tree / "sub" / "a.py").exists())
    assert (tree / "a.py").exists()


def test_paste_without_files_says_so(win):  # noqa: F811
    QApplication.clipboard().setText("just text")
    key(win, Qt.Key_V, Qt.ControlModifier)
    assert win.left.status.text() == "The clipboard holds no files"


def test_dotdot_copies_nothing(win):  # noqa: F811
    QApplication.clipboard().setText("before")
    cursor_to(win.left, 0)
    key(win, Qt.Key_C, Qt.ControlModifier)
    assert QApplication.clipboard().text() == "before"
