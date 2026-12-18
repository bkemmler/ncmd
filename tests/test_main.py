"""WP4: main window - smoke test, Tab, active panel, function key bar, shortcuts."""
import os

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from conftest import wait_until
from ncmd import main, settingsdlg
from ncmd.main import MAC, MainWindow
from test_panel import loaded
from conftest import posix_only

# Keys that differ on macOS by design (Qt's Control is Cmd there); see main.py.
QUICK_KEY = Qt.Key_Y if MAC else Qt.Key_Q  # quick view: Cmd+Y like Finder's Quick Look
PROPERTIES = (Qt.Key_I, Qt.ControlModifier) if MAC else (Qt.Key_Return, Qt.AltModifier)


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


def test_restore_env_only_in_packed_app(monkeypatch):
    env = {"LD_LIBRARY_PATH": "/app/_internal", "LD_LIBRARY_PATH_ORIG": "/opt/lib", "PATH": "/bin"}
    main.restore_env(env)  # from source: untouched
    assert env["LD_LIBRARY_PATH"] == "/app/_internal"
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "_MEIPASS", "/app/_internal", raising=False)
    main.restore_env(env)  # the user's value comes back
    assert env == {"LD_LIBRARY_PATH": "/opt/lib", "PATH": "/bin"}
    env = {"LD_LIBRARY_PATH": "/app/_internal", "PATH": "/bin"}
    main.restore_env(env)  # none before PyInstaller: removed
    assert env == {"PATH": "/bin"}
    env = {"LD_LIBRARY_PATH": "/opt/lib"}
    main.restore_env(env)  # set by the user later, not ours: kept
    assert env == {"LD_LIBRARY_PATH": "/opt/lib"}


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
    assert buttons == {"F1 Help": True, "F2 Rename": True, "F3 View": True, "F4 Edit": True, "F5 Copy": True,
                       "F6 Move": True, "F7 MkDir": True, "F8 Delete": True}
    assert all(b.focusPolicy() == Qt.NoFocus for b in win.findChildren(QPushButton))


def test_f4_opens_file_but_not_dir(win, monkeypatch):
    opened = []
    monkeypatch.setattr(win.left, "open_external", opened.append)
    win.left.view.setCurrentIndex(win.left.proxy.index(1, 0, win.left.view.rootIndex()))  # sub
    key(win, Qt.Key_F4)
    win.left.view.setCurrentIndex(win.left.proxy.index(5, 0, win.left.view.rootIndex()))  # b.txt
    key(win, Qt.Key_F4)
    assert [os.path.basename(p) for p in opened] == ["b.txt"]


@posix_only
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


@pytest.mark.parametrize("k, mods", [(Qt.Key_Period, Qt.ControlModifier | Qt.ShiftModifier)] if MAC else
                         [(Qt.Key_H, Qt.ControlModifier), (Qt.Key_Period, Qt.ControlModifier)])
def test_ctrl_h_and_ctrl_period_toggle_hidden_in_both_panels(win, k, mods):
    key(win, k, mods)
    assert win.left.show_hidden and win.right.show_hidden
    key(win, k, mods)
    assert not win.left.show_hidden and not win.right.show_hidden


# --- WP64: file list font size -------------------------------------------------------------
def wheel(view, delta):
    QApplication.sendEvent(view.viewport(), QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, delta),
                                                        Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False))


def test_list_font_keys_wheel_limits_both_lists_and_kept(win, qapp):
    sizes = lambda: (win.left.view.font().pointSize(), win.right.view.font().pointSize())  # noqa: E731
    bars = [w.font().pointSize() for p in (win.left, win.right) for w in (p.path_edit, p.status)]
    key(win, Qt.Key_0, Qt.ControlModifier)
    system = sizes()[0]
    key(win, Qt.Key_Plus, Qt.ControlModifier)
    key(win, Qt.Key_Equal, Qt.ControlModifier)
    assert sizes() == (system + 2, system + 2)
    wheel(win.right.view, -120)  # the other list changes both, too
    assert sizes() == (system + 1, system + 1)
    # macOS German layout: Cmd++ may arrive as Cmd+] (the history key there); the text decides
    QTest.sendKeyEvent(QTest.KeyAction.Press, win.active.view, Qt.Key_BracketRight, "+", Qt.ControlModifier)
    QTest.sendKeyEvent(QTest.KeyAction.Press, win.active.view, Qt.Key_BracketRight, "-", Qt.ControlModifier)
    assert sizes() == (system + 1, system + 1)
    QTest.sendKeyEvent(QTest.KeyAction.Press, win.active.view, Qt.Key_BracketRight, "+", Qt.ControlModifier)
    assert sizes() == (system + 2, system + 2)
    QTest.sendKeyEvent(QTest.KeyAction.Press, win.active.view, Qt.Key_BracketRight, "-", Qt.ControlModifier)
    for _ in range(40):
        key(win, Qt.Key_Plus, Qt.ControlModifier)
    assert sizes() == (settingsdlg.LIST_FONT_SIZES[-1],) * 2
    for _ in range(40):
        key(win, Qt.Key_Minus, Qt.ControlModifier)
    assert sizes() == (settingsdlg.LIST_FONT_SIZES[0],) * 2
    assert main.settings().value("list_font_size", type=int) == settingsdlg.LIST_FONT_SIZES[0]
    assert [w.font().pointSize() for p in (win.left, win.right) for w in (p.path_edit, p.status)] == bars
    win.left.proxy.marked.add(os.path.normpath(os.path.join(win.left.cwd, "b.txt")))
    row = next(r for r in range(win.left.proxy.rowCount(win.left.view.rootIndex()))
               if win.left.proxy.index(r, 0, win.left.view.rootIndex()).data() == "b")
    marked = win.left.proxy.index(row, 0, win.left.view.rootIndex()).data(Qt.FontRole)
    assert marked.bold() and marked.resolve(win.left.view.font()).pointSize() == settingsdlg.LIST_FONT_SIZES[0]
    win.close()
    again = MainWindow(str(win.left.cwd), str(win.right.cwd))  # the next start keeps the size
    assert again.left.view.font().pointSize() == settingsdlg.LIST_FONT_SIZES[0]
    again.close()


def test_list_font_setting_outside_the_limits_is_removed(qapp, tree):
    main.settings().setValue("list_font_size", 99)
    w = MainWindow(str(tree), str(tree))
    assert not main.settings().contains("list_font_size")
    assert w.left.view.font().pointSize() == qapp.font(w.left.view).pointSize()
    w.close()
