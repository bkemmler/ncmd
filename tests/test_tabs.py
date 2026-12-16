"""WP70: tabs per panel - open/close/switch by keyboard and mouse, state per tab, restored after restart."""
import os
import shutil

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTabBar

from conftest import wait_until
from ncmd import main
from ncmd.main import MainWindow
from ncmd.panel import TAB_MOD
from test_main import key, win  # noqa: F401 (fixture)


def name(p):
    return p.name_of(p.view.currentIndex())


def test_keys_open_switch_close(win, tree):
    p = win.left
    p.select("b.txt")
    wait_until(lambda: name(p) == "b.txt")
    key(win, Qt.Key_N, Qt.ControlModifier)  # new tab: same directory and cursor, own empty history
    assert len(p.states) == 2 and p.tab == 1 and p.tab_bar.isVisible() and p.tab_bar.count() == 2
    assert p.cwd == str(tree) and p.back == []
    wait_until(lambda: name(p) == "b.txt")
    p.navigate(str(tree / "sub"))
    assert p.tab_bar.tabText(1) == "sub" and p.tab_bar.tabToolTip(1) == str(tree / "sub")
    key(win, Qt.Key_Tab, TAB_MOD)  # round: back to the first tab
    assert p.tab == 0 and p.cwd == str(tree) and p.back == [] and win.active is p
    wait_until(lambda: name(p) == "b.txt")
    key(win, Qt.Key_Backtab, TAB_MOD | Qt.ShiftModifier)
    assert p.tab == 1 and os.path.basename(p.cwd) == "sub" and [b[0] for b in p.back] == [str(tree)]
    key(win, Qt.Key_W, Qt.ControlModifier)
    assert len(p.states) == 1 and p.tab == 0 and p.cwd == str(tree) and not p.tab_bar.isVisible()
    key(win, Qt.Key_W, Qt.ControlModifier)  # the last tab stays
    assert len(p.states) == 1 and p.cwd == str(tree)


def test_marks_and_filter_stay_with_their_tab(win, tree):
    p = win.left
    p.set_name_filter("*.py")
    p.mark_pattern("*.py")
    marked = set(p.proxy.marked)
    assert marked
    key(win, Qt.Key_N, Qt.ControlModifier)  # same directory, but no marks and no filter
    assert not p.proxy.marked and p.filter_text == ""
    p.switch_tab(0)
    assert p.proxy.marked == marked and p.filter_text == "*.py"


def test_mouse_click_close_button_and_context_menu(win, tree):
    p, bar = win.left, win.left.tab_bar
    p.select("zdir")
    wait_until(lambda: name(p) == "zdir")
    action = next(a for a in win._menu(p).actions() if a.text() == "Open in new tab")
    action.trigger()  # the folder under the cursor in a new tab
    assert p.tab == 1 and os.path.basename(p.cwd) == "zdir"
    QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(0).center())
    assert p.tab == 0 and p.cwd == str(tree)
    close = bar.tabButton(1, QTabBar.RightSide) or bar.tabButton(1, QTabBar.LeftSide)  # macOS: left
    QTest.mouseClick(close, Qt.LeftButton)
    assert len(p.states) == 1 and p.tab == 0 and p.cwd == str(tree) and not bar.isVisible()


def test_closing_the_active_tab_goes_right_then_left(win, tree):
    p = win.left
    for d in ("sub", "zdir"):
        p.new_tab(str(tree / d))
    p.switch_tab(1)
    p.close_tab()
    assert os.path.basename(p.cwd) == "zdir" and p.tab == 1
    p.close_tab()
    assert p.cwd == str(tree) and p.tab == 0
    p.new_tab(str(tree / "sub"))
    p.close_tab(0)  # an inactive one: the active tab stays
    assert os.path.basename(p.cwd) == "sub" and p.tab == 0 and p.tab_paths() == [str(tree / "sub")]


def test_vanished_directory_falls_back_to_home(win, tree):
    p = win.left
    p.new_tab(str(tree / "zdir"))
    p.switch_tab(0)
    shutil.rmtree(tree / "zdir")
    p.switch_tab(1)
    assert p.cwd == os.path.expanduser("~") and p.tab_bar.tabToolTip(1) == p.cwd


def test_tabs_restored_after_restart(qapp, tree):
    w = MainWindow()
    w.left.navigate(str(tree))
    w.left.new_tab(str(tree / "sub"))
    w.left.new_tab(str(tree / "zdir"))
    w.left.switch_tab(1)
    w.close()
    shutil.rmtree(tree / "zdir")  # gone at the next start: dropped
    w = MainWindow()
    assert w.left.tab_paths() == [str(tree), str(tree / "sub")] and w.left.tab == 1
    assert os.path.basename(w.left.cwd) == "sub" and not w.left.tab_bar.isHidden()  # window not shown
    w.close()
    w = MainWindow(str(tree))  # a directory on the command line: just that tab
    assert w.left.tab_paths() == [str(tree)] and w.left.tab_bar.isHidden()
    w.close()
    main.settings().setValue("left/start", str(tree / "sub"))  # fixed start directory: one tab
    w = MainWindow()
    assert w.left.tab_paths() == [str(tree / "sub")]
    w.close()
