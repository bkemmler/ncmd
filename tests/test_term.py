"""WP24: docked terminal (pty + pyte) in place of the other panel."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from conftest import wait_until
from ncmd import main, term
from ncmd.term import key_bytes
from test_main import key, win  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(not term.SUPPORTED, reason="no pty on this OS")


@pytest.fixture(autouse=True)
def plain_shell(monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/sh")  # predictable prompt, no user rc files
    monkeypatch.setenv("ENV", "")


def screen_has(t, text):
    return any(text in line for line in t.text())


def run(t, command):
    QTest.keyClicks(t, command)
    QTest.keyClick(t, Qt.Key_Return)


@pytest.fixture
def docked(win):
    key(win, Qt.Key_T, Qt.ControlModifier)
    assert win.term is not None
    wait_until(lambda: "$" in "".join(win.term.text()))  # prompt
    return win


def test_key_bytes():
    assert key_bytes(Qt.Key_Up, Qt.NoModifier, "") == b"\x1b[A"
    assert key_bytes(Qt.Key_Up, Qt.NoModifier, "", app_cursor=True) == b"\x1bOA"
    assert key_bytes(Qt.Key_C, term.CTRL, "\x03") == b"\x03"
    assert key_bytes(Qt.Key_BracketLeft, term.CTRL, "") == b"\x1b"
    assert key_bytes(Qt.Key_X, Qt.AltModifier, "x") == b"\x1bx"
    assert key_bytes(Qt.Key_F5, Qt.NoModifier, "") == b"\x1b[15~"
    assert key_bytes(Qt.Key_Return, Qt.NoModifier, "\r") == b"\r"
    assert key_bytes(Qt.Key_Odiaeresis, Qt.NoModifier, "ö") == "ö".encode()
    assert key_bytes(Qt.Key_Shift, Qt.ShiftModifier, "") == b""


def test_ctrl_t_replaces_other_panel_and_starts_in_active_dir(docked, tree):
    w = docked
    assert w.term.isVisible() and not w.right.isVisible() and w.left.isVisible()
    assert w.term_hidden is w.right and w.term.hasFocus()
    run(w.term, "pwd")
    wait_until(lambda: screen_has(w.term, str(tree)))


def test_window_shortcuts_do_not_fire_in_terminal(docked, monkeypatch):
    w = docked
    asked, sent = [], []
    monkeypatch.setattr(main.QMessageBox, "question", lambda *a: asked.append(a) or main.QMessageBox.No)
    monkeypatch.setattr(w.term, "write", sent.append)
    for k, mods in ((Qt.Key_Delete, Qt.NoModifier), (Qt.Key_F8, Qt.NoModifier), (Qt.Key_Q, Qt.ControlModifier),
                    (Qt.Key_U, Qt.ControlModifier), (Qt.Key_Tab, Qt.NoModifier)):
        QTest.keyClick(w.term, k, mods)
    assert asked == [] and not w.quick.isVisible()
    assert sent == [b"\x1b[3~", b"\x1b[19~", b"\x11", b"\x15", b"\t"]
    assert w.term.hasFocus()  # Tab stayed in the shell (completion)


def test_ctrl_tab_and_tab_switch_focus(docked):
    w = docked
    QTest.keyClick(w.term, Qt.Key_Tab, term.CTRL)
    assert w.left.view.hasFocus()
    key(w, Qt.Key_Tab)
    assert w.term.hasFocus()


def test_hide_keeps_shell_and_shows_it_again(docked, tree):
    w = docked
    t, pid = w.term, w.term.proc.pid
    QTest.keyClick(t, Qt.Key_T, Qt.ControlModifier)  # Ctrl+T inside the terminal hides it
    assert not t.isVisible() and w.right.isVisible() and w.left.view.hasFocus()
    assert t.alive and t.proc.poll() is None
    key(w, Qt.Key_T, Qt.ControlModifier)
    assert w.term is t and t.proc.pid == pid and t.isVisible()


def test_exit_closes_terminal_and_brings_panel_back(docked):
    w = docked
    proc = w.term.proc
    run(w.term, "exit")
    wait_until(lambda: w.term is None)
    assert w.right.isVisible() and proc.poll() is not None
    key(w, Qt.Key_T, Qt.ControlModifier)  # a new shell next time
    assert w.term.proc is not proc


def test_quick_view_and_terminal_take_turns(docked):
    w = docked
    key(w, Qt.Key_Tab)  # irrelevant where focus is: Ctrl+Q from the panel
    QTest.keyClick(w.left.view, Qt.Key_Q, Qt.ControlModifier)
    assert w.quick.isVisible() and not w.term.isVisible() and not w.right.isVisible()
    key(w, Qt.Key_T, Qt.ControlModifier)
    assert w.term.isVisible() and not w.quick.isVisible() and w.quick_hidden is None


def test_widths_kept_when_switching(win):
    w = win
    w.resize(1000, 600)
    w.splitter.setSizes([300, 700, 0])
    QTest.qWait(50)
    left, right = w.left.width(), w.right.width()
    assert left < right
    key(w, Qt.Key_T, Qt.ControlModifier)
    QTest.qWait(50)
    assert (w.left.width(), w.term.width()) == (left, right)
    sizes = w.splitter.sizes()  # user evens out the handle while the terminal is shown
    half = (left + right) // 2
    sizes[w.splitter.indexOf(w.left)], sizes[w.splitter.indexOf(w.term)] = half, left + right - half
    w.splitter.setSizes(sizes)
    QTest.qWait(50)
    even = (w.left.width(), w.term.width())
    key(w, Qt.Key_T, Qt.ControlModifier)
    QTest.qWait(50)
    assert (w.left.width(), w.right.width()) == even
    key(w, Qt.Key_Q, Qt.ControlModifier)
    QTest.qWait(50)
    assert (w.left.width(), w.quick.width()) == even
    key(w, Qt.Key_Q, Qt.ControlModifier)
    QTest.qWait(50)
    assert (w.left.width(), w.right.width()) == even


def test_pty_size_follows_widget(docked):
    w = docked
    run(w.term, "stty size")
    wait_until(lambda: screen_has(w.term, f"{w.term.screen.lines} {w.term.screen.columns}"))
    assert w.term.screen.columns > 10


def test_colours_and_paint(docked):
    w = docked
    run(w.term, r"printf '\033[1;31mRED\033[0m \033[38;5;208mORANGE\033[0m\n'")
    wait_until(lambda: screen_has(w.term, "RED ORANGE"))
    row = next(i for i, line in enumerate(w.term.text()) if line.startswith("RED"))
    assert w.term.screen.buffer[row][0].fg == "red" and w.term.screen.buffer[row][0].bold
    assert not w.term.grab().isNull()  # paints colours, cursor, bold without errors


def test_close_window_hangs_up_shell(docked):
    proc = docked.term.proc
    docked.close()
    assert proc.poll() is not None


def test_unsupported_falls_back_to_external(win, monkeypatch):
    started = []
    monkeypatch.setattr(term, "SUPPORTED", False)
    monkeypatch.setattr(win, "terminal", lambda: started.append(1))
    key(win, Qt.Key_T, Qt.ControlModifier)
    assert started == [1] and win.term is None


def test_shell_start_failure_is_reported(win, monkeypatch):
    errors = []
    monkeypatch.setenv("SHELL", "/nonexistent/shell")
    monkeypatch.setattr(win, "_error", lambda title, err: errors.append(err))
    key(win, Qt.Key_T, Qt.ControlModifier)
    assert win.term is None and win.right.isVisible() and "Could not start the shell" in errors[0]
