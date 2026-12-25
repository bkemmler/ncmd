"""WP36: archives are unpacked to a temporary copy and browsed like directories."""
import gzip
import io
import os
import random
import tarfile
import time
import zipfile

import pytest

from conftest import wait_until
from ncmd import archive, fileops, jobs
from ncmd.panel import Panel
from test_panel import loaded

T = time.mktime((2020, 5, 17, 12, 30, 0, 0, 0, -1))


@pytest.fixture(autouse=True)
def fresh():
    yield
    archive.cleanup()


def make_zip(path):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(zipfile.ZipInfo("top.txt", (2020, 5, 17, 12, 30, 0)), "hello")
        zf.writestr("sub/inner.txt", "inner")
        zf.writestr("../evil.txt", "x")  # zip slip: must stay inside


def add(tf, name, data=b"", **kw):
    info = tarfile.TarInfo(name)
    info.size, info.mtime = len(data), T
    for k, v in kw.items():
        setattr(info, k, v)
    tf.addfile(info, io.BytesIO(data))


def make_tar(path):
    with tarfile.open(path, "w:gz") as tf:
        add(tf, "pkg/readme.md", b"# hi")
        add(tf, "../evil.txt", b"x")
        add(tf, "pkg/link", type=tarfile.SYMTYPE, linkname="/etc/passwd")


def run(path, dest):
    job = fileops.Job()
    archive.extract(str(path), str(dest), job)
    return job


def test_kind():
    names = ["a.zip", "A.ZIP", "b.tar", "c.tar.gz", "d.tgz", "e.tar.bz2", "f.tar.xz", "g.gz", "h.xz", "i.bz2",
             "j.txt", "k.7z", "zip"]
    assert [archive.kind(n) for n in names] == ["zip", "zip", "tar", "tar", "tar", "tar", "tar", "single",
                                                "single", "single", None, None, None]


def test_zip(tmp_path):
    make_zip(tmp_path / "a.zip")
    (tmp_path / "out").mkdir()
    job = run(tmp_path / "a.zip", tmp_path / "out")
    assert (tmp_path / "out" / "top.txt").read_text() == "hello"
    assert (tmp_path / "out" / "sub" / "inner.txt").read_text() == "inner"
    assert os.path.getmtime(tmp_path / "out" / "top.txt") == T  # not 'now'
    assert not (tmp_path / "evil.txt").exists() and (tmp_path / "out" / "evil.txt").exists()
    assert job.done_files == job.total_files == 3 and not job.errors


def test_tar_refuses_escapes(tmp_path):
    make_tar(tmp_path / "a.tar.gz")
    (tmp_path / "out").mkdir()
    job = run(tmp_path / "a.tar.gz", tmp_path / "out")
    assert (tmp_path / "out" / "pkg" / "readme.md").read_text() == "# hi"
    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path / "out" / "pkg" / "link").exists()  # link leaving the copy
    assert sorted(name for name, _ in job.errors) == ["../evil.txt", "pkg/link"]


def test_single_gz(tmp_path):
    (tmp_path / "log.txt.gz").write_bytes(gzip.compress(b"line\n" * 1000))
    os.utime(tmp_path / "log.txt.gz", (T, T))
    (tmp_path / "out").mkdir()
    job = run(tmp_path / "log.txt.gz", tmp_path / "out")
    assert (tmp_path / "out" / "log.txt").read_bytes() == b"line\n" * 1000
    assert os.path.getmtime(tmp_path / "out" / "log.txt") == T and job.done_files == 1


@pytest.mark.parametrize("name", ["bad.zip", "bad.tar.gz", "bad.gz"])
def test_damaged(tmp_path, name):
    (tmp_path / name).write_bytes(b"not an archive")
    (tmp_path / "out").mkdir()
    job = run(tmp_path / name, tmp_path / "out")
    assert job.errors and job.errors[0][0] == str(tmp_path / name)


def damage(path, at):
    data = bytearray(path.read_bytes())
    data[at:at + 20] = b"\xff" * 20
    path.write_bytes(data)


@pytest.mark.parametrize("percent", [30, 50, 90])
def test_tar_gz_damaged_inside_is_reported(tmp_path, percent):
    path = tmp_path / "a.tar.gz"
    noise = random.Random(1)
    with tarfile.open(path, "w:gz") as tf:
        for i in range(5):
            add(tf, f"{i}.bin", noise.randbytes(50_000))
    damage(path, path.stat().st_size * percent // 100)
    (tmp_path / "out").mkdir()
    job = run(path, tmp_path / "out")
    assert str(path) in [name for name, _ in job.errors]


def test_zip_with_a_damaged_file_keeps_the_others(tmp_path):
    path = tmp_path / "a.zip"
    text = " ".join(map(str, range(20_000)))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in ("one.txt", "two.txt", "three.txt"):
            zf.writestr(name, text)
        middle = zf.getinfo("two.txt")
    damage(path, middle.header_offset + middle.compress_size // 2)
    (tmp_path / "out").mkdir()
    job = run(path, tmp_path / "out")
    assert [name for name, _ in job.errors] == ["two.txt"]
    assert (tmp_path / "out" / "one.txt").read_text() == (tmp_path / "out" / "three.txt").read_text() == text


def test_cancel(tmp_path):
    make_zip(tmp_path / "a.zip")
    job = fileops.Job()
    job.cancel.set()
    with pytest.raises(fileops.Cancelled):
        archive.extract(str(tmp_path / "a.zip"), str(tmp_path), job)


@pytest.fixture
def panel(qapp, tree, monkeypatch):
    errors = []
    monkeypatch.setattr(jobs, "show_errors", lambda parent, title, job: errors.append(job.errors) if job.errors else None)
    make_zip(tree / "pack.zip")
    p = loaded(Panel(str(tree)), 7)
    p.errors = errors
    p.show()
    yield p
    p.close()


def cursor_on(p, name):
    p.select(name)
    wait_until(lambda: p.name_of(p.view.currentIndex()) == name)


def test_enter_browse_and_leave(panel, tree):
    cursor_on(panel, "pack.zip")
    panel.open_current()
    root = panel.cwd
    assert os.path.basename(root) == "pack.zip" and not root.startswith(str(tree))
    assert archive.archive_of(root) == str(tree / "pack.zip")
    wait_until(lambda: "in pack.zip (temporary copy" in panel.status.text())
    cursor_on(panel, "sub")
    panel.open_current()
    assert panel.cwd == os.path.join(root, "sub")
    assert archive.inside(panel.cwd) == str(tree / "pack.zip")
    panel.go_up()
    panel.go_up()  # top of the copy: back to the archive file
    assert panel.cwd == str(tree)
    wait_until(lambda: panel.name_of(panel.view.currentIndex()) == "pack.zip")
    panel.open_current()  # unchanged archive: same copy, no second unpacking
    assert panel.cwd == root


def test_changed_archive_is_unpacked_again(panel, tree):
    cursor_on(panel, "pack.zip")
    panel.open_current()
    first = panel.cwd
    panel.go_up()
    os.utime(tree / "pack.zip", (T, T))
    wait_until(lambda: panel.name_of(panel.view.currentIndex()) == "pack.zip")
    panel.open_current()
    assert panel.cwd != first and os.path.isdir(panel.cwd)


def test_damaged_archive_stays_put(panel, tree):
    cursor_on(panel, "archive.tar.gz")  # empty file from the tree fixture
    panel.open_current()
    assert panel.cwd == str(tree) and panel.errors
    assert not archive._copies


def test_cancelled_unpacking_is_removed(panel, tree, monkeypatch):
    seen = []

    def cancelled(parent, title, fn, *args):
        seen.append(args[1])
        job = fileops.Job()
        job.cancelled = True
        return job

    monkeypatch.setattr(jobs, "run_job", cancelled)
    cursor_on(panel, "pack.zip")
    panel.open_current()
    assert panel.cwd == str(tree) and not os.path.exists(seen[0]) and not panel.errors


def test_cleanup_removes_copies(panel):
    cursor_on(panel, "pack.zip")
    panel.open_current()
    root = panel.cwd
    archive.cleanup()
    assert not os.path.exists(root) and archive.archive_of(root) is None
