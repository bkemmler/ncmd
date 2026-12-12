"""WP4: main window - smoke test, Tab, active panel, function key bar, shortcuts."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from conftest import wait_until
from ncmd import main
from ncmd.main import MainWindow
from test_panel import loaded


@pytest.fixture
def win(qapp, tree):
    w = MainWindow(str(tree), str(tree / "sub"))
    w.show()
    w.activateWindow()
    QTest.qWaitForWindowActive(w)
    loaded(w.left, 6)
    loaded(w.right, 2)
    w.left.view.setFocus()
    yield w
    w.close()


def key(w, k, mods=Qt.NoModifier):
    """Send to the focused view so Qt's real shortcut handling decides who gets the key."""
    QTest.keyClick(w.active.view, k, mods)


def test_smoke_both_panels_load(win, tree):
    assert win.windowTitle() == "ncmd"
    assert win.left.cwd == str(tree) and win.right.cwd == str(tree / "sub")
    assert win.active is win.left


def test_tab_switches_panel_and_highlight(win):
    key(win, Qt.Key_Tab)
    assert win.active is win.right
    assert "highlight" in win.right.path_edit.styleSheet()
    assert win.left.path_edit.styleSheet() == ""
    key(win, Qt.Key_Tab)
    assert win.active is win.left


def test_focus_by_click_sets_active(win):
    QTest.mouseClick(win.right.view.viewport(), Qt.LeftButton)
    wait_until(lambda: win.active is win.right)


def test_function_key_bar(win):
    buttons = {b.text(): b.isEnabled() for b in win.findChildren(QPushButton)
               if not win.quick.isAncestorOf(b)}
    assert buttons == {"F1 Help": True, "F3 View": True, "F4 Edit": True, "F5 Copy": True,
                       "F6 Move": True, "F7 MkDir": True, "F8 Delete": True}
    assert all(b.focusPolicy() == Qt.NoFocus for b in win.findChildren(QPushButton))


def test_f4_opens_file_but_not_dir(win, monkeypatch):
    opened = []
    monkeypatch.setattr(win.left, "open_external", opened.append)
    win.left.view.setCurrentIndex(win.left.proxy.index(1, 0, win.left.view.rootIndex()))  # sub
    key(win, Qt.Key_F4)
    win.left.view.setCurrentIndex(win.left.proxy.index(5, 0, win.left.view.rootIndex()))  # b.txt
    key(win, Qt.Key_F4)
    assert [p.rsplit("/", 1)[1] for p in opened] == ["b.txt"]


def test_ctrl_shift_t_starts_external_terminal_in_active_dir(win, tree, monkeypatch):
    started = []

    def fake(program, args, cwd):
        started.append((program, args, cwd))
        return ok, 0

    monkeypatch.setattr(main.QProcess, "startDetached", fake)
    ok = True
    key(win, Qt.Key_Tab)  # right panel = tree/sub
    key(win, Qt.Key_T, Qt.ControlModifier | Qt.ShiftModifier)
    expected = ("open", ["-a", "Terminal", str(tree / "sub")]) if main.MAC else ("x-terminal-emulator", [])
    assert started == [(*expected, str(tree / "sub"))]
    ok = False
    key(win, Qt.Key_T, Qt.ControlModifier | Qt.ShiftModifier)
    assert win.right.status.text().startswith("Could not start a terminal")


def test_ctrl_u_swaps_panels(win, tree):
    key(win, Qt.Key_U, Qt.ControlModifier)
    assert win.left.cwd == str(tree / "sub") and win.right.cwd == str(tree)


def test_ctrl_right_opens_cursor_dir_in_right_panel(win, tree):
    win.left.view.setCurrentIndex(win.left.proxy.index(2, 0, win.left.view.rootIndex()))  # zdir
    key(win, Qt.Key_Right, Qt.ControlModifier)
    assert win.right.cwd == str(tree / "zdir")
    assert win.left.cwd == str(tree)


def test_ctrl_left_takes_path_when_cursor_on_file(win, tree):
    win.left.navigate(str(tree / "zdir"))
    key(win, Qt.Key_Tab)  # right panel (sub) active, cursor on '..'
    assert win.active is win.right
    key(win, Qt.Key_Left, Qt.ControlModifier)
    assert win.left.cwd == str(tree / "sub")


@pytest.mark.parametrize("k", [Qt.Key_H, Qt.Key_Period])
def test_ctrl_h_and_ctrl_period_toggle_hidden_in_both_panels(win, k):
    key(win, k, Qt.ControlModifier)
    assert win.left.show_hidden and win.right.show_hidden
    key(win, k, Qt.ControlModifier)
    assert not win.left.show_hidden and not win.right.show_hidden
