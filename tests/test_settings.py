"""WP15: settings - panel paths, geometry, hidden toggle, sort order, F4 editor."""
import os

from PySide6.QtCore import Qt

from ncmd import main
from ncmd.main import MainWindow
from test_main import key, win  # noqa: F401 (fixture)
from test_panel import loaded


def shown(*dirs):
    """Qt sends no closeEvent to a window that was never shown, so tests show it first."""
    w = MainWindow(*dirs)
    w.show()
    return w


def test_saved_on_close_and_restored(qapp, tree, settings_dir):
    w = shown(str(tree / "sub"), str(tree / "zdir"))
    w.resize(780, 450)  # restoreGeometry clamps to the screen (offscreen 800 wide)
    size = (w.width(), w.height())  # Windows: the F-key bar's minimum width may be more than 780
    w.left.view.sortByColumn(2, Qt.DescendingOrder)
    w.toggle_hidden()
    w.close()
    assert os.path.isfile(settings_dir / "ncmd" / "ncmd.ini")

    w = MainWindow()  # no command-line dirs: the saved ones
    try:
        assert (w.left.cwd, w.right.cwd) == (str(tree / "sub"), str(tree / "zdir"))
        screen = w.screen().availableGeometry().width()  # restoreGeometry clamps to it
        if size[0] < screen:
            assert (w.width(), w.height()) == size
        else:  # clamped to the screen; Windows subtracts its frame, a few pixels
            assert screen - 10 <= w.width() <= screen and w.height() == size[1]
        header = w.left.view.header()
        assert (header.sortIndicatorSection(), header.sortIndicatorOrder()) == (2, Qt.DescendingOrder)
        assert w.right.view.header().sortIndicatorSection() == 0
        assert w.left.show_hidden and w.right.show_hidden
    finally:
        w.close()


def test_command_line_wins_and_missing_dir_falls_back_home(qapp, tree):
    shown(str(tree / "sub"), str(tree / "zdir")).close()
    os.rmdir(tree / "zdir")
    w = MainWindow(str(tree))
    try:
        assert w.left.cwd == str(tree)
        assert w.right.cwd == os.path.expanduser("~")
    finally:
        w.close()


def test_f4_uses_editor_setting(win, monkeypatch):
    started = []
    monkeypatch.setattr(main.QProcess, "startDetached", lambda *a: (started.append(a), (ok, 1))[1])
    main.settings().setValue("editor", "my-edit --new")
    win.left.view.setCurrentIndex(win.left.proxy.index(5, 0, win.left.view.rootIndex()))  # b.txt
    ok = True
    key(win, Qt.Key_F4)
    assert started == [("my-edit", ["--new", os.path.join(win.left.cwd, "b.txt")], win.left.cwd)]
    ok = False
    key(win, Qt.Key_F4)
    assert win.left.status.text() == "Could not start the editor (my-edit)"


def test_loaded_panels_after_restore(qapp, tree):
    shown(str(tree), str(tree / "sub")).close()
    w = MainWindow()
    try:
        loaded(w.left, 6)  # restored panel actually lists its directory
    finally:
        w.close()
