"""WP26: Windows branches, run on Linux via monkeypatched platform flags (the real check is the
Windows CI build and the manual checklist)."""
import os
import sys

import pytest

from ncmd import fileops as fo
from ncmd import main as main_mod
from ncmd import openwith, search, settingsdlg
from ncmd import panel as panel_mod
from test_main import win  # noqa: F401 (fixture)


@pytest.fixture
def windows(monkeypatch):
    for mod in (main_mod, panel_mod, settingsdlg):
        monkeypatch.setattr(mod, "WIN", True)
    monkeypatch.setattr(main_mod, "MAC", False)  # the macOS branch is checked first


@pytest.mark.parametrize("text, argv", [
    (r'"C:\Program Files\Notepad++\notepad++.exe" -multiInst', [r"C:\Program Files\Notepad++\notepad++.exe", "-multiInst"]),
    (r"C:\Tools\vim\gvim.exe --remote-tab", [r"C:\Tools\vim\gvim.exe", "--remote-tab"]),
    ("code -n", ["code", "-n"]),
    ("", []),
])
def test_editor_command_keeps_backslashes(windows, text, argv):
    assert settingsdlg.split_command(text) == argv


def test_editor_command_errors_and_quote(windows):
    with pytest.raises(ValueError):
        settingsdlg.split_command('"C:\\Program Files\\x.exe')
    assert settingsdlg.check_editor('"C:\\Program Files\\x.exe').startswith("Invalid command")
    assert settingsdlg.quote(r"C:\Program Files\x.exe") == r'"C:\Program Files\x.exe"'
    assert settingsdlg.split_command(settingsdlg.quote(r"C:\Program Files\x.exe")) == [r"C:\Program Files\x.exe"]


def test_terminal_command(windows, monkeypatch):
    monkeypatch.setattr(main_mod.shutil, "which", lambda name: "C:\\wt.exe")
    assert main_mod.terminal_command(r"C:\Users\x") == ("wt.exe", ["-d", r"C:\Users\x"])
    monkeypatch.setattr(main_mod.shutil, "which", lambda name: None)
    assert main_mod.terminal_command(r"C:\Users\x") == ("cmd.exe", ["/k"])


def test_terminal_gets_its_own_console(windows, win, monkeypatch):
    """QProcess.startDetached would give cmd.exe CREATE_NO_WINDOW (ncmd has no console): invisible."""
    started = []
    monkeypatch.setattr(main_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(main_mod.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)  # missing on Linux
    monkeypatch.setattr(main_mod.subprocess, "Popen", lambda argv, **kw: started.append((argv, kw)) or object())
    win.terminal()
    assert started == [(["cmd.exe", "/k"], {"cwd": win.active.cwd, "creationflags": 16})]

    def missing(argv, **kw):
        raise FileNotFoundError(2, "not found")

    monkeypatch.setattr(main_mod.subprocess, "Popen", missing)
    win.terminal()
    assert win.active.status.text() == "Could not start a terminal (cmd.exe)"


class FakeVolume:
    def __init__(self, root, name, ready=True):
        self.root, self.name, self.ready = root, name, ready

    def rootPath(self):
        return self.root

    def isValid(self):
        return True

    def isReady(self):
        return self.ready

    def displayName(self):
        return self.name

    def bytesAvailable(self):
        return 1024 ** 3

    def bytesTotal(self):
        return 4 * 1024 ** 3

    def fileSystemType(self):
        return b"NTFS"


def test_drives_lists_every_ready_volume(windows, monkeypatch, tmp_path):
    for d in ("c", "z", "cardreader"):
        (tmp_path / d).mkdir()
    vols = [FakeVolume(str(tmp_path / "c") + "/", "System"), FakeVolume(str(tmp_path / "z"), "share"),
            FakeVolume(str(tmp_path / "cardreader"), "empty", ready=False)]
    monkeypatch.setattr(panel_mod.QStorageInfo, "mountedVolumes", staticmethod(lambda: vols))
    monkeypatch.setattr(panel_mod.remote, "GVFS", str(tmp_path / "gvfs"))  # not this machine's mounts
    monkeypatch.setattr(panel_mod.remote, "MOUNTS", str(tmp_path / "mounts"))
    entries = panel_mod.drives()
    assert [label for label, _ in entries] == ["Home", "System  (1.0 GB free of 4.0 GB)", "share  (1.0 GB free of 4.0 GB)"]
    assert entries[1][1] == str(tmp_path / "c")  # normalised, no trailing separator
    assert "/" not in [path for _, path in entries]


def test_trash_opens_recycle_bin(windows, win, monkeypatch):
    started = []
    monkeypatch.setattr(panel_mod.QProcess, "startDetached",
                        staticmethod(lambda prog, args, *a: started.append((prog, args)) or (True, 1)))
    texts = [a.text() for a in win.left._drive_menu().actions()]
    assert "Trash (browse)" not in texts
    win.left.open_trash()
    assert started == [("explorer.exe", ["shell:RecycleBinFolder"])]


def test_open_with_uses_system_dialog(qapp, monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(openwith.QProcess, "startDetached",
                        staticmethod(lambda prog, args, cwd: started.append((prog, args)) or (False, 0)))
    assert openwith.run(None, str(tmp_path / "a.txt"), str(tmp_path)) == "Could not start OpenWith.exe"
    assert started == [("OpenWith.exe", [str(tmp_path / "a.txt")])]


def test_move_overwrite_does_not_use_rename(tmp_path, monkeypatch):
    """Windows' os.rename refuses an existing target; _move must use os.replace."""
    (tmp_path / "a.txt").write_text("new")
    (tmp_path / "dst").mkdir()
    (tmp_path / "dst" / "a.txt").write_text("old")

    def refuse(*args):
        raise FileExistsError(17, "Cannot create a file when that file already exists")

    monkeypatch.setattr(fo.os, "rename", refuse)
    job = fo.Job(on_conflict=lambda src, dst: (fo.OVERWRITE, False))
    fo.move([str(tmp_path / "a.txt")], str(tmp_path / "dst"), job)
    assert not job.errors and (tmp_path / "dst" / "a.txt").read_text() == "new"


def test_junctions_are_not_followed(tmp_path, monkeypatch):
    (tmp_path / "data" / "junction" / "deep").mkdir(parents=True)
    (tmp_path / "data" / "junction" / "deep" / "big.bin").write_bytes(b"x" * 1000)
    (tmp_path / "data" / "f.txt").write_text("hi")
    junction = str(tmp_path / "data" / "junction")
    monkeypatch.setattr(os.path, "isjunction", lambda p: os.fspath(p) == junction)
    assert fo.is_link(junction) and not fo._is_dir(junction)
    assert fo.measure([str(tmp_path / "data")]) == (2, 2)  # f.txt + the junction itself

    class Search:
        hits, skipped = [], 0
        stop = __import__("threading").Event()

    search.find(str(tmp_path / "data"), ["*"], "", True, Search)
    assert Search.hits == [str(tmp_path / "data" / "f.txt")]


def test_portable_ini_next_to_exe(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ncmd.exe"))
    assert settingsdlg.portable_ini() is None  # not frozen: never
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert settingsdlg.portable_ini() is None  # frozen, but no ncmd.ini there
    (tmp_path / "ncmd.ini").write_text("[General]\neditor=gvim\n")
    assert settingsdlg.portable_ini() == str(tmp_path / "ncmd.ini")
    s = settingsdlg.settings()
    assert os.path.normpath(s.fileName()) == str(tmp_path / "ncmd.ini") and s.value("editor") == "gvim"
    assert settingsdlg.config_dir() == str(tmp_path)  # favorites.json goes next to it
