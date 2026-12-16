"""WP34: Open with… lists matching applications, remembers the last choices per MIME type."""
import sys
from unittest import mock

import pytest
from PySide6.QtCore import Qt

from ncmd import openwith
from test_main import key, win  # noqa: F401 (fixture)
from conftest import posix_only

own_picker = pytest.mark.skipif(sys.platform == "win32", reason="Windows uses its own OpenWith.exe dialog")


def desktop(d, name, mime, exec_="app %F", extra=""):
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName={name.title()}\nName[de]=X\nExec={exec_}\nMimeType={mime}\n{extra}")


def test_linux_apps(tmp_path):
    user, system = tmp_path / "user", tmp_path / "sys"
    desktop(system, "gedit", "text/plain;")
    desktop(system, "mousepad", "text/plain;", exec_="mousepad")
    desktop(user, "mousepad", "image/png;")  # user entry hides the system one
    desktop(system, "hidden", "text/plain;", extra="NoDisplay=true")
    desktop(system / "kde", "kate", "text/x-python;")  # sub dir -> id kde-kate.desktop
    (system / "broken.desktop").write_text("no section")
    _, types = openwith.mime_types(str(tmp_path / "x.py"))  # text/x-python, parent text/plain
    apps = openwith.linux_apps(types, [str(user), str(system)])
    assert [(a[0], a[1]) for a in apps] == [("gedit.desktop", "Gedit"), ("kde-kate.desktop", "Kate")]


def test_command():
    assert openwith.command("gimp-2.10 %U", "/a b.png") == ["gimp-2.10", "/a b.png"]
    assert openwith.command("code --new-window", "/f") == ["code", "--new-window", "/f"]
    assert openwith.command('x %i "%k" 100%%', "/f") == ["x", "100%", "/f"]
    assert openwith.command("open -a '/Applications/Visual Studio Code.app' %f", "/f") == \
        ["open", "-a", "/Applications/Visual Studio Code.app", "/f"]
    assert openwith.command("meld --diff=%f %%x", "/a%F") == ["meld", "--diff=/a%F", "%x"]  # inside an argument


@posix_only
def test_mac_apps(tmp_path):
    (tmp_path / "Preview.app").mkdir()
    (tmp_path / "notes.txt").write_text("")
    assert openwith.mac_apps([str(tmp_path), str(tmp_path / "missing")]) == \
        [(str(tmp_path / "Preview.app"), "Preview", f"open -a {tmp_path}/Preview.app %f")]


def test_recent_first():
    apps = [("a.desktop", "A", "a"), ("b.desktop", "B", "b")]
    for k in ("b.desktop", "cmd:vim -R", "gone.desktop", "b.desktop"):
        openwith.remember("text/plain", k)
    assert openwith.recent("text/plain") == ["b.desktop", "gone.desktop", "cmd:vim -R"]
    assert openwith.choices("text/plain", apps) == [("b.desktop", "B", "b"), ("cmd:vim -R", "vim -R", "vim -R"),
                                                    ("a.desktop", "A", "a")]
    assert openwith.choices("image/png", apps) == apps  # per MIME type
    for i in range(10):
        openwith.remember("text/plain", f"cmd:{i}")
    assert len(openwith.recent("text/plain")) == openwith.RECENT


def on_b_txt(win):
    win.left.view.setCurrentIndex(win.left.proxy.index(5, 0, win.left.view.rootIndex()))
    assert win.left.current_path().endswith("b.txt")


@own_picker
def test_shift_enter_runs_choice(win, tree):  # noqa: F811
    on_b_txt(win)
    app = ("ed.desktop", "Ed", "ed --x %f")
    with mock.patch.object(openwith, "linux_apps", return_value=[app]), \
            mock.patch.object(openwith, "mac_apps", return_value=[app]), \
            mock.patch.object(openwith.OpenWithDialog, "exec", return_value=1), \
            mock.patch.object(openwith.QProcess, "startDetached", return_value=(True, 1)) as start:
        key(win, Qt.Key_Return, Qt.ShiftModifier)
    start.assert_called_once_with("ed", ["--x", str(tree / "b.txt")], str(tree))
    assert win.left.status.text() == "Opened with Ed"
    assert openwith.recent("text/plain") == ["ed.desktop"]


def test_escape_closes_dialog(win):  # noqa: F811
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    d = openwith.OpenWithDialog("/x/a.txt", [("a", "A", "a")], win)

    def esc():
        d.activateWindow()
        QTest.qWaitForWindowActive(d)
        QTest.keyClick(d.list, Qt.Key_Escape)

    QTimer.singleShot(0, esc)
    QTimer.singleShot(3000, lambda: d.done(5))  # safety net: 5 = still open
    assert d.exec() == 0


@own_picker
def test_other_command_and_failure(win):  # noqa: F811
    on_b_txt(win)
    with mock.patch.object(openwith, "linux_apps", return_value=[]), \
            mock.patch.object(openwith, "mac_apps", return_value=[]), \
            mock.patch.object(openwith.OpenWithDialog, "exec", return_value=1), \
            mock.patch.object(openwith.QInputDialog, "getText", return_value=("nope -x", True)), \
            mock.patch.object(openwith.QProcess, "startDetached", return_value=(False, 0)):
        win.open_with()
    assert win.left.status.text() == "Could not start nope"
    assert openwith.recent("text/plain") == []  # failures are not remembered
