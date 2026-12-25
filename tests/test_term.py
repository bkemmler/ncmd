"""WP24: docked terminal (pty + pyte) in place of the other panel."""
import collections
import os
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QClipboard, QGuiApplication, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import wait_until
from ncmd import main, term
from ncmd.term import key_bytes
from test_main import QUICK_KEY, key, win  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(not term.SUPPORTED, reason="no pty on this OS")


@pytest.fixture(autouse=True)
def plain_shell(monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/sh")  # predictable prompt, no user rc files
    monkeypatch.setenv("ENV", "")
    monkeypatch.setenv("PS1", "$ ")  # macOS /bin/sh is bash: "sh-3.2$ " otherwise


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


def test_cmd_letters_never_reach_the_shell_on_macos(monkeypatch):
    monkeypatch.setattr(term, "MAC", True)
    assert key_bytes(Qt.Key_U, Qt.ControlModifier, "u") == b""  # Qt's Control is Cmd on macOS
    assert key_bytes(Qt.Key_Up, Qt.ControlModifier, "") == b"\x1b[A"


def test_ctrl_t_replaces_other_panel_and_starts_in_active_dir(docked, tree):
    w = docked
    assert w.term.isVisible() and not w.right.isVisible() and w.left.isVisible()
    assert w.term_hidden is w.right and w.term.hasFocus()
    run(w.term, "pwd")
    wait_until(lambda: str(tree) in "".join(w.term.text()))  # long macOS temp paths wrap


def test_window_shortcuts_do_not_fire_in_terminal(docked, monkeypatch):
    w = docked
    asked, sent = [], []
    monkeypatch.setattr(main.QMessageBox, "question", lambda *a: asked.append(a) or main.QMessageBox.No)
    monkeypatch.setattr(w.term, "write", sent.append)
    for k, mods in ((Qt.Key_Delete, Qt.NoModifier), (Qt.Key_F8, Qt.NoModifier), (Qt.Key_Q, term.CTRL),
                    (Qt.Key_U, term.CTRL), (Qt.Key_Tab, Qt.NoModifier)):  # term.CTRL: the real Ctrl on macOS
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


def test_shown_again_it_follows_the_panel_but_not_a_running_program(docked, tree):
    w = docked
    t = w.term
    QTest.keyClicks(t, "half typed")  # dropped by the cd
    QTest.keyClick(t, Qt.Key_T, Qt.ControlModifier)
    w.left.navigate(str(tree / "sub"))
    key(w, Qt.Key_T, Qt.ControlModifier)
    assert t.dir == str(tree / "sub")
    run(t, "pwd")
    wait_until(lambda: screen_has(t, "sub"))
    assert not screen_has(t, "not found")
    run(t, "sleep 30")  # a program in the foreground: no cd typed into it
    wait_until(lambda: os.tcgetpgrp(t.fd) != t.proc.pid)
    QTest.keyClick(t, Qt.Key_T, Qt.ControlModifier)
    w.left.navigate(str(tree))
    key(w, Qt.Key_T, Qt.ControlModifier)
    assert t.dir == str(tree / "sub")


def test_panel_follows_cd_in_the_shell(docked, tree):
    """WP57: cd at the prompt moves the visible panel (history, focus stays); cd .. puts the cursor on
    the folder it came from; a nested shell's cd does not count; a path the panel cannot show is kept."""
    w, t, p = docked, docked.term, docked.left
    run(t, "cd sub")
    wait_until(lambda: os.path.basename(p.cwd) == "sub")
    assert t.hasFocus() and os.path.basename(p.back[-1][0]) == os.path.basename(str(tree))
    run(t, "cd ..")
    wait_until(lambda: os.path.basename(p.cwd) != "sub")
    wait_until(lambda: os.path.basename(p.current_path() or "") == "sub")
    run(t, "sh")  # nested shell: it is the foreground job, its cd is not followed
    wait_until(lambda: os.tcgetpgrp(t.fd) != t.proc.pid)
    run(t, "cd sub")
    QTest.qWait(3 * term.FOLLOW_MS)
    assert os.path.basename(p.cwd) != "sub"
    run(t, "exit")
    wait_until(lambda: os.tcgetpgrp(t.fd) == t.proc.pid)
    run(t, "cd /")
    wait_until(lambda: os.path.realpath(p.cwd) == os.path.realpath("/"))


def test_follow_skips_unreadable_cwd_and_symlinks(docked, tree, monkeypatch):
    t = docked.term
    moved = []
    t.moved.connect(moved.append)
    t.dir = str(tree)
    monkeypatch.setattr(term, "shell_cwd", lambda pid: os.path.realpath(str(tree)))
    t._check_dir()
    assert moved == []  # same directory as resolved by the OS: no move
    monkeypatch.setattr(term, "shell_cwd", lambda pid: "/gone")
    t._check_dir()
    t._check_dir()
    assert moved == ["/gone"] and t.dir == "/gone"  # once, also when the panel cannot go there
    monkeypatch.setattr(term, "shell_cwd", lambda pid: (_ for _ in ()).throw(OSError("no")))
    t._check_dir()  # logged, then off for this shell
    monkeypatch.setattr(term, "shell_cwd", lambda pid: "/again")
    t.follow.timeout.emit()
    assert moved == ["/gone"]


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
    QTest.keyClick(w.left.view, QUICK_KEY, Qt.ControlModifier)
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
    key(w, QUICK_KEY, Qt.ControlModifier)
    QTest.qWait(50)
    assert (w.left.width(), w.quick.width()) == even
    key(w, QUICK_KEY, Qt.ControlModifier)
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


# --- WP38: font size, mouse selection, copy -------------------------------------------------
def test_selected_text_both_directions_and_rows():
    lines = ["hello world   ", "second line   ", "third         "]
    assert term.selected_text(lines, (0, 6), (0, 10)) == "world"
    assert term.selected_text(lines, (1, 5), (0, 6)) == "world\nsecond"  # dragged backwards
    assert term.selected_text(lines, (0, 6), (2, 2)) == "world\nsecond line\nthi"


def test_font_size_keys_wheel_limits_and_kept(docked):
    t = docked.term
    size, cols = t.font().pointSize(), t.screen.columns
    QTest.keyClick(t, Qt.Key_Plus, Qt.ControlModifier)
    assert t.font().pointSize() == size + 1 and t.screen.columns <= cols
    QTest.keyClick(t, Qt.Key_Minus, Qt.ControlModifier)
    QTest.keyClick(t, Qt.Key_Minus, Qt.ControlModifier)
    assert t.font().pointSize() == size - 1
    # macOS German layout: Cmd++ may arrive with the command layer's key code; the text decides
    QTest.sendKeyEvent(QTest.KeyAction.Press, t, Qt.Key_BracketRight, "+", Qt.ControlModifier)
    assert t.font().pointSize() == size
    for _ in range(60):
        t.zoom(1)
    assert t.font().pointSize() == term.MAX_FONT
    assert main.settings().value("terminal_font_size", type=int) == term.MAX_FONT
    QTest.keyClick(t, Qt.Key_0, Qt.ControlModifier)
    assert t.font().pointSize() == t.default_size
    t.zoom(3)
    again = term.Terminal(docked.left.cwd)  # a new terminal starts with the kept size
    assert again.font().pointSize() == t.default_size + 3
    again.close_shell()
    for kept, used in ((5000, term.MAX_FONT), (-3, term.MIN_FONT)):  # edited by hand in ncmd.ini
        main.settings().setValue("terminal_font_size", kept)
        again = term.Terminal(docked.left.cwd)
        assert again.font().pointSize() == used
        again.close_shell()


def test_mouse_selection_copy_and_paste(docked, monkeypatch):
    t = docked.term
    run(t, "echo MARKME")
    wait_until(lambda: sum("MARKME" in line for line in t.text()) >= 2)
    row = max(i for i, line in enumerate(t.text()) if line.startswith("MARKME"))
    cw, ch = t._cell()

    def point(col):
        return QPoint(col * cw + 1, row * ch + 1)

    QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, point(0))
    QTest.mouseMove(t, point(5))
    QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, point(5))
    assert t.selection() == "MARKME"
    assert not t.grab().isNull()  # paints the inverted selection
    QTest.keyClick(t, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
    assert QGuiApplication.clipboard().text() == "MARKME"
    t.sel = None
    QTest.mouseDClick(t, Qt.LeftButton, Qt.NoModifier, point(2))
    assert t.selection() == "MARKME"
    sent = []
    monkeypatch.setattr(t, "write", sent.append)
    QTest.mouseClick(t, Qt.MiddleButton, Qt.NoModifier, point(0))
    assert sent == [b"MARKME"]
    QTest.keyClick(t, Qt.Key_A)
    assert t.sel is None  # typing ends the selection


def test_paste_keys_reach_the_shell(docked):
    t = docked.term
    QGuiApplication.clipboard().setText("echo PASTED")
    QTest.keyClick(t, Qt.Key_V, Qt.ControlModifier | Qt.ShiftModifier)
    QTest.keyClick(t, Qt.Key_Return)
    wait_until(lambda: any(line == "PASTED" for line in t.text()))


def test_screen_keeps_scrolled_off_lines():
    s = term.Screen(10, 3)
    stream = term.pyte.Stream(s)
    stream.feed("\r\n".join(f"l{i}" for i in range(6)))
    assert [line[0].data + line[1].data for line in s.history] == ["l0", "l1", "l2"]
    assert s.pushed == 3
    s.resize(2, 10)  # pyte drops the top line: it goes to the history too
    assert [line[1].data for line in s.history][-1] == "3" and s.pushed == 4
    stream.feed("\x1b[2J")
    assert len(s.history) == 4  # plain clear of the screen keeps the scrollback
    stream.feed("\x1b[3J")
    assert not s.history  # `clear` empties it
    for i in range(term.HISTORY + 10):
        stream.feed(f"\r\n{i}")
    assert len(s.history) == term.HISTORY


def test_rows_takes_only_the_visible_history_lines():
    """WP60: scrolled back, rows() picks the visible lines, it never copies the whole history."""
    s = term.Screen(10, 3)
    stream = term.pyte.Stream(s)
    stream.feed("\r\n".join(f"l{i}" for i in range(20)))  # 17 history lines, l17-l19 on screen

    class NoIter(collections.deque):
        def __iter__(self):
            raise AssertionError("whole history copied")

    s.history = NoIter(s.history, maxlen=term.HISTORY)

    def show(scroll):
        rows = term.Terminal.rows(SimpleNamespace(screen=s, scroll=scroll))
        return ["".join(line[x].data for x in range(3)).strip() for line in rows]

    assert show(0) == ["l17", "l18", "l19"]
    assert show(1) == ["l16", "l17", "l18"]  # fewer scrolled lines than rows: the screen fills up
    assert show(17) == ["l0", "l1", "l2"]
    assert show(99) == ["l0", "l1", "l2"]  # beyond the history: its top
    s.history.clear()
    assert show(5) == ["l17", "l18", "l19"]


def test_alternate_screen_for_full_screen_apps():
    s = term.Screen(10, 3)
    stream = term.pyte.Stream(s)
    stream.feed("$ less\r\nx")
    stream.feed("\x1b[?1049h")  # less starts: blank screen
    assert s.display == [" " * 10] * 3
    stream.feed("\r\n".join(f"p{i}" for i in range(8)))
    assert not s.history and s.pushed == 0  # pager lines stay out of the scrollback
    stream.feed("\x1b[?1049l")  # q: the shell screen and its cursor are back
    assert s.display[0].rstrip() == "$ less" and (s.cursor.y, s.cursor.x) == (1, 1)
    stream.feed("\r\n\r\n\r\n")
    assert [line[0].data for line in s.history] == ["$", "x"]  # normal scrolling keeps lines again
    stream.feed("\x1b[?1049h\x1bc")  # `reset` inside: main screen, nothing saved any more
    assert s.saved is None


def test_window_lower_while_full_screen_app_runs():
    s = term.Screen(10, 6)
    stream = term.pyte.Stream(s)
    stream.feed("\r\n".join(f"l{i}" for i in range(5)) + "\r\n$ ")
    stream.feed("\x1b[?1049h")
    s.resize(3, 10)
    stream.feed("\x1b[?1049l")  # the prompt stays visible on the last row, the top went to the history
    assert (s.cursor.y, s.cursor.x) == (2, 2)
    stream.feed("abc")
    assert [line.rstrip() for line in s.display] == ["l3", "l4", "$ abc"]
    assert [line[1].data for line in s.history] == ["0", "1", "2"]


def test_only_1049_restores_the_cursor():
    """WP63: 47/1047 only switch the screen, the app's cursor stays (xterm)."""
    s = term.Screen(10, 3)
    stream = term.pyte.Stream(s)
    for mode in (47, 1047):
        stream.feed(f"\x1b[H$ \x1b[?{mode}h\x1b[3;5H\x1b[?{mode}l")  # app moves the cursor, then switches back
        assert s.display[0].rstrip() == "$" and s.saved is None
        assert (s.cursor.y, s.cursor.x) == (2, 4)


def test_killed_full_screen_app_gives_the_shell_screen_back(docked, monkeypatch):
    """WP63: kill -9 vim leaves the alternate screen up; once the shell is in front again its screen is back.
    A full-screen program of the shell's own (fzf from a key binding) is left alone."""
    t = docked.term
    idle = [False]
    monkeypatch.setattr(t, "_idle", lambda: idle[0])
    t.follow.timeout.disconnect(t._check_dir)  # _check_dir may unhook itself; _shell_back must not depend on it
    for mode in (b"1049", b"1047"):  # 1047: no saved cursor to restore
        idle[0] = False
        t.feed(b"\r\n\x1b[?" + mode + b"hVIM")  # vim in the foreground switches
        t.follow.timeout.emit()
        assert t.screen.saved  # still running: stays
        idle[0] = True  # killed: the shell is in front and draws its prompt on the alternate screen
        t.feed(b"\r\nKilled\r\n$ ")
        t.follow.timeout.emit()
        assert t.screen.saved is None and not screen_has(t, "VIM"), mode
        assert t.text()[t.screen.cursor.y] == "$" and t.screen.cursor.x == 2, mode
    t.feed(b"\x1b[?1049hFZF")  # entered while the shell itself is in front: not ours to end
    t.follow.timeout.emit()
    assert t.screen.saved
    t.feed(b"\x1b[?1049l")


def test_selection_cleared_when_the_screen_switches(docked):
    """WP63: a selection is not carried over to the other screen."""
    t = docked.term
    t.sel = ((0, 0), (0, 1))
    t.feed(b"more")
    assert t.sel  # plain output keeps it
    t.feed(b"\x1b[?1049h")
    assert t.sel is None
    t.sel = ((0, 0), (0, 1))
    t.feed(b"\x1b[?1049l")
    assert t.sel is None


def test_wheel_and_shift_page_go_to_the_full_screen_app(docked, monkeypatch):
    t = docked.term
    sent = []
    monkeypatch.setattr(t, "write", sent.append)
    t.feed(b"\x1b[?1049h\x1b[?1h")  # pager with application cursor keys
    for delta in (-120, 120):
        QApplication.sendEvent(t, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, delta), Qt.NoButton,
                                              Qt.NoModifier, Qt.NoScrollPhase, False))
    QTest.keyClick(t, Qt.Key_PageUp, Qt.ShiftModifier)
    assert sent == [b"\x1bOB" * 3, b"\x1bOA" * 3, b"\x1b[5~"] and t.scroll == 0


def test_scrollback_keys_wheel_and_back_to_the_prompt(docked, monkeypatch):
    t = docked.term
    run(t, "seq 1 300")
    wait_until(lambda: any(line == "300" for line in t.text()))
    assert t.view_text() == [line.ljust(t.screen.columns) for line in t.screen.display]
    QTest.keyClick(t, Qt.Key_PageUp, Qt.ShiftModifier)
    assert t.scroll == t.screen.lines - 1
    assert t.view_text()[0].strip() != t.text()[0]  # older lines on top
    assert not t.grab().isNull()  # paints the history and the position label
    QTest.keyClick(t, Qt.Key_PageDown, Qt.ShiftModifier)
    assert t.scroll == 0
    t.scroll_by(-5)
    assert t.scroll == 0  # never below the prompt
    t.scroll_by(10 ** 6)
    assert t.scroll == len(t.screen.history) and t.view_text()[0].startswith("$ seq 1 300")
    wheel = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.NoButton,
                        Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(t, wheel)
    assert t.scroll == len(t.screen.history) - 3  # one notch = 3 lines

    top = t.view_text()[0]
    t.feed(b"\r\nmore\r\nlines\r\n")  # output while scrolled back: the view stays put
    assert t.view_text()[0] == top
    sent = []
    monkeypatch.setattr(t, "write", sent.append)
    QTest.keyClick(t, Qt.Key_A)
    assert t.scroll == 0 and sent == [b"a"]  # typing goes back to the prompt
    t.scroll_by(3)
    QGuiApplication.clipboard().setText("x")
    t.paste(QClipboard.Clipboard)
    assert t.scroll == 0


def test_selection_in_scrolled_view(docked):
    t = docked.term
    run(t, "seq 1 100")
    wait_until(lambda: any(line == "100" for line in t.text()))
    t.scroll_by(len(t.screen.history))
    row = next(i for i, line in enumerate(t.view_text()) if line.strip() == "5")
    cw, ch = t._cell()
    QTest.mouseDClick(t, Qt.LeftButton, Qt.NoModifier, QPoint(1, row * ch + 1))
    assert t.selection() == "5"


def test_right_click_menu_and_bracketed_paste(docked, monkeypatch):
    t = docked.term
    sent = []
    monkeypatch.setattr(t, "write", sent.append)
    QGuiApplication.clipboard().setText("ls\nrm x")
    menu = t.menu()
    copy, paste = menu.actions()
    assert (copy.text(), paste.text()) == (f"Copy\t{term.MOD}+Shift+C", f"Paste\t{term.MOD}+Shift+V") and not copy.isEnabled()
    paste.trigger()
    assert sent == [b"ls\rrm x"]
    t.screen.set_mode(2004, private=True)  # what bash does at its prompt
    t.paste(QClipboard.Clipboard)
    assert sent[-1] == b"\x1b[200~ls\rrm x\x1b[201~"  # inserted as text, the newline runs nothing


# --- WP56: file names into the terminal -------------------------------------------------------
def test_ctrl_enter_starts_terminal_inserts_name_and_keeps_panel(win, tree):
    (tree / "my file.txt").write_text("x")
    wait_until(lambda: win.left.select("my file.txt") or os.path.basename(win.left.current_path()) == "my file.txt")
    key(win, Qt.Key_Return, Qt.ControlModifier)
    assert win.term.isVisible() and win.left.view.hasFocus() and win.active is win.left
    wait_until(lambda: screen_has(win.term, "$ 'my file.txt'"))  # text() drops the trailing space
    QTest.qWait(200)
    assert not screen_has(win.term, "not found")  # typed, not run


@pytest.fixture
def inserted(docked, monkeypatch):
    sent = []
    monkeypatch.setattr(docked.term, "insert", sent.append)
    docked.left.view.setFocus()
    return sent


def test_names_paths_marks_and_dotdot(docked, inserted, tree):
    w, p = docked, docked.left
    p.select("b.txt")
    key(w, Qt.Key_Return, Qt.ControlModifier)
    QTest.keyClick(p.view, Qt.Key_Enter, Qt.ControlModifier | Qt.KeypadModifier)
    key(w, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
    assert inserted == ["b.txt ", "b.txt ", f"{tree / 'b.txt'} "]
    p.select("..")
    key(w, Qt.Key_Return, Qt.ControlModifier)
    assert len(inserted) == 3  # '..' has no name worth inserting
    key(w, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
    assert inserted[-1] == f"{tree} "  # the directory itself
    p.set_marks([str(tree / "a.py"), str(tree / "sub" / "inner.txt")])  # Find files' Mark all reaches subfolders
    key(w, Qt.Key_Return, Qt.ControlModifier)
    assert inserted[-1] == f"a.py {os.path.join('sub', 'inner.txt')} " and p.marked_paths()  # marks kept
    assert w.left.view.hasFocus()


def test_hidden_terminal_shown_again_and_menu(docked, inserted):
    w = docked
    QTest.keyClick(w.term, Qt.Key_T, Qt.ControlModifier)  # hide
    w.left.select("b.txt")
    next(a for a in w._menu(w.left).actions() if a.text().startswith("Path to terminal")).trigger()
    assert w.term.isVisible() and inserted[-1].endswith("b.txt ") and w.left.view.hasFocus()


def test_hiding_keeps_width_and_lines(docked):
    """Ctrl+T hides the terminal at width 0: the screen must not shrink to 2 columns and cut every line."""
    w, t = docked, docked.term
    w.resize(1200, 700)
    t.feed(b"\r\nlong line that must survive hiding\r\n")
    cols = t.screen.columns
    key(w, Qt.Key_T, Qt.ControlModifier)  # hide
    assert t.screen.columns == cols
    key(w, Qt.Key_T, Qt.ControlModifier)  # show again
    assert t.screen.columns > 2 and any("long line that must survive hiding" in line for line in t.text())


def test_nothing_inserted_on_windows_or_inside_an_archive(docked, inserted, monkeypatch):
    w = docked
    w.left.select("b.txt")
    monkeypatch.setattr(main.archive, "inside", lambda path: "x.zip")
    key(w, Qt.Key_Return, Qt.ControlModifier)
    assert w.left.status.text() == "Not inside an opened archive"
    monkeypatch.setattr(term, "SUPPORTED", False)
    key(w, Qt.Key_Return, Qt.ControlModifier)
    assert w.left.status.text() == "No docked terminal on Windows" and inserted == []


def test_insert_quotes_nothing_itself_and_is_bracketed(docked, monkeypatch):
    t = docked.term
    sent = []
    monkeypatch.setattr(t, "write", sent.append)
    t.screen.set_mode(2004, private=True)
    t.insert("'a b' ")
    assert sent == [b"\x1b[200~'a b' \x1b[201~"]
