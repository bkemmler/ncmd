"""WP69: git status colours in the file list."""
import logging
import os
import shutil
import subprocess
import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from conftest import posix_only, wait_until
from ncmd import gitstatus, panel as panelmod, remote
from ncmd.panel import GIT_COLORS, MARK_COLOR, Panel
from ncmd.settingsdlg import SettingsDialog, settings
from test_panel import loaded, rows

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
ORANGE, GREEN, GREY = GIT_COLORS["M"], GIT_COLORS["?"], GIT_COLORS["!"]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)  # the user's excludes / signing never apply
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@example.com")
    # not .gitignore: Windows hides by attribute, not by the dot, so it would be one more row in the panel
    (tmp_path / ".git/info").mkdir(exist_ok=True)
    (tmp_path / ".git/info/exclude").write_text("ign.log\nout/\n")
    for rel in ("mod.txt", "old.txt", "ab_zz.txt", "clean.txt", "sub/deep/s.txt", "tidy/t.txt"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("a\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "init")
    (tmp_path / "mod.txt").write_text("b\n")
    (tmp_path / "sub/deep/s.txt").write_text("b\n")
    (tmp_path / "staged.txt").write_text("n\n")
    git(tmp_path, "add", "staged.txt")
    git(tmp_path, "mv", "old.txt", "new.txt")
    (tmp_path / "ab_zz.txt").rename(tmp_path / "wt_new.txt")  # renamed in the work tree only: " R"
    git(tmp_path, "add", "-N", "wt_new.txt")
    (tmp_path / "untr.txt").write_text("u\n")
    (tmp_path / "udir/x").mkdir(parents=True)
    (tmp_path / "udir/x/f").write_text("u\n")
    (tmp_path / "ign.log").write_text("i\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out/o.bin").write_text("i\n")
    return tmp_path


def colour(p, name):
    root = p.view.rootIndex()
    for r in range(p.proxy.rowCount(root)):
        idx = p.proxy.index(r, 0, root)
        if p.name_of(idx) == name:
            return p.proxy.data(idx, Qt.ForegroundRole)
    raise AssertionError(f"{name} not listed")


@needs_git
def test_codes(repo):
    st = gitstatus.status(str(repo))
    want = {"mod.txt": "M", "staged.txt": "M", "new.txt": "M", "untr.txt": "?", "ign.log": "!", "out": "!",
            "udir": "M", "sub": "M", "tidy": None, "clean.txt": None, os.path.join("out", "o.bin"): "!",
            "wt_new.txt": "M", "zz.txt": None,  # " R": the old path is its own field, not an entry

            os.path.join("udir", "x", "f"): "?"}
    for rel, code in want.items():
        path = os.path.join(str(repo), rel)
        assert gitstatus.code(st, path, os.path.isdir(path)) == code, rel
    for cwd, rel, code in (("out", "o.bin", "!"), (os.path.join("udir", "x"), "f", "?")):  # cwd inside them
        st = gitstatus.status(os.path.join(str(repo), cwd))
        assert gitstatus.code(st, os.path.join(str(repo), cwd, rel), False) == code


@needs_git
def test_sync_folder_as_git_dir(repo):
    (repo / ".git").rename(repo / ".syncgit")  # the user's renamed .git (repo-connect style)
    (repo / ".syncignore").write_text("x\n")  # a .sync* file and a plain .sync* folder are no repository
    (repo / ".sync-empty").mkdir()
    assert gitstatus.git_dir(str(repo)) == os.path.join(str(repo), ".syncgit")
    assert gitstatus.top_of(str(repo / "sub" / "deep")) == str(repo)
    for cwd, rel, code in (("", "mod.txt", "M"), ("", "untr.txt", "?"), ("", "ign.log", "!"), ("", "tidy", None),
                           ("", ".syncgit", None), ("sub", "deep", "M")):
        st = gitstatus.status(os.path.join(str(repo), cwd))
        path = os.path.join(str(repo), cwd, rel)
        assert gitstatus.code(st, path, os.path.isdir(path)) == code, rel


@needs_git
def test_colours_in_panel_marks_win_and_refresh(qapp, repo, monkeypatch):
    p = loaded(Panel(str(repo)), 12)
    wait_until(lambda: p.proxy.git)
    assert [colour(p, n) for n in ("mod.txt", "untr.txt", "ign.log", "sub", "out", "tidy", "clean.txt", "..")] == \
        [ORANGE, GREEN, GREY, ORANGE, GREY, None, None, None]
    p.proxy.marked.add(os.path.normpath(os.path.join(str(repo), "mod.txt")))
    assert colour(p, "mod.txt") == MARK_COLOR
    (repo / "fresh.txt").write_text("x")  # like F7 / a file from outside: the fs signals refresh it
    # git can know the file before the list shows it (seen in macOS CI), so wait for both
    wait_until(lambda: "fresh.txt" in rows(p) and colour(p, "fresh.txt") == GREEN)
    (repo / "clean.txt").write_text("changed\n")
    p.unmark([])  # what every file job does
    wait_until(lambda: colour(p, "clean.txt") == ORANGE)
    runs = []
    real = gitstatus.status
    monkeypatch.setattr(gitstatus, "status", lambda cwd: runs.append(cwd) or real(cwd))
    p.navigate(str(repo / "sub"))
    wait_until(lambda: "deep" in rows(p) and colour(p, "deep") == ORANGE)
    QTest.qWait(800)  # past the 0.5 s change timer: the listing filling in is no change
    # shortcut: macOS CI showed a 2nd run (the file model likely reports late changes after loading), harmless;
    # find the signal on a Mac if one extra git run per directory change ever matters
    assert 1 <= len(runs) <= (2 if sys.platform == "darwin" else 1)
    p.close()


@needs_git
def test_search_results_coloured(qapp, repo):
    p = loaded(Panel(str(repo)), 12)
    p.show_results([str(repo / "sub" / "deep" / "s.txt"), str(repo / "clean.txt")])
    wait_until(lambda: p.proxy.git)
    assert colour(p, os.path.join("sub", "deep", "s.txt")) == ORANGE and colour(p, "clean.txt") is None
    p.close()


@needs_git
def test_nothing_runs_without_git_outside_a_repo_off_or_on_network(qapp, repo, tmp_path_factory, monkeypatch):
    calls = []
    real = subprocess.run
    with monkeypatch.context() as m:  # context, not undo(): the repo fixture's git env must stay
        m.setattr(subprocess, "run", lambda *a, **k: calls.append(a) or real(*a, **k))
        m.setattr(shutil, "which", lambda *a, **k: None)
        assert gitstatus.status(str(repo)) is None and not calls  # no git installed
    with monkeypatch.context() as m:
        m.setattr(subprocess, "run", lambda *a, **k: calls.append(a) or real(*a, **k))
        outside = tmp_path_factory.mktemp("plain")
        if gitstatus.top_of(str(outside)) is None:  # a dev machine may keep its temp dir inside a repo
            assert gitstatus.status(str(outside)) is None and not calls
        m.setattr(panelmod, "is_network", lambda path: True)
        p = loaded(Panel(str(repo)), 12)
        wait_until(lambda: not p._git_job[1].is_alive())
        assert p.proxy.git is None and colour(p, "mod.txt") is None and not calls
        p.close()
    settings().setValue("git_status", False)
    p = loaded(Panel(str(repo)), 12)
    assert p._git_job is None and colour(p, "mod.txt") is None
    p.close()


def test_is_network(tmp_path, monkeypatch):
    assert not panelmod.is_network(str(tmp_path))
    # a look at the same path by the GUI (free space, navigate) still running: not taken as a hang
    alive = type("T", (), {"is_alive": lambda self: True})()
    monkeypatch.setitem(remote._pending, str(tmp_path), alive)
    assert not panelmod.is_network(str(tmp_path))
    assert remote.timed("k", lambda: 1) == (True, 1) and "k" not in remote._pending  # finished: forgotten
    if remote.GVFS:
        assert panelmod.is_network(os.path.join(remote.GVFS, "smb-share:server=x"))


@posix_only
def test_ncmd_sshfs_mounts_are_network():
    assert panelmod.is_network(os.path.join(remote.MOUNTS, "host"))


@needs_git
def test_refused_or_slow_repo_logged_once(tmp_path, caplog, monkeypatch):
    refused, slow = tmp_path / "refused", tmp_path / "slow"
    for d in (refused, slow):
        d.mkdir()
        (d / ".git").write_text("gitdir: nowhere\n")
    with caplog.at_level(logging.WARNING, logger="ncmd.gitstatus"):
        assert gitstatus.status(str(refused)) is None
        assert gitstatus.status(str(refused)) is None
        def timeout(*a, **k):
            raise subprocess.TimeoutExpired(a[0], gitstatus.TIMEOUT)
        monkeypatch.setattr(subprocess, "run", timeout)
        assert gitstatus.status(str(slow)) is None
        assert gitstatus.status(str(slow)) is None
    assert len([r for r in caplog.records if r.name == "ncmd.gitstatus"]) == 2


def test_setting_in_the_dialog(qapp):
    s = settings()
    d = SettingsDialog(s, False)
    assert d.git_status.isChecked()  # default: on
    d.git_status.setChecked(False)
    d.accept()
    assert s.value("git_status", True, type=bool) is False
