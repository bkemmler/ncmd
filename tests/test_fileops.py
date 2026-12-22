import errno
import os

import pytest

from ncmd import fileops as fo
from conftest import posix_only


def write(path, data="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    return path


def answers(*decisions):
    """on_conflict callback returning the given (decision, for_all) pairs; records calls."""
    calls = []

    def cb(src, dst):
        calls.append((src, dst))
        return decisions[len(calls) - 1]
    cb.calls = calls
    return cb


@pytest.fixture
def src(tmp_path):
    d = tmp_path / "src"
    write(d / "a.txt", "aaa")
    write(d / "tree" / "inner.txt", "inner")
    write(d / "tree" / "deep" / "x.bin", "0" * 5000)
    os.symlink("inner.txt", d / "tree" / "link")
    os.symlink(str(d / "tree" / "deep"), d / "tree" / "dirlink")
    (tmp_path / "dst").mkdir()
    return d


# --- copy ---------------------------------------------------------------------------
def test_copy_file_keeps_content_and_mtime(src, tmp_path):
    os.utime(src / "a.txt", (1_000_000, 1_000_000))
    job = fo.Job()
    fo.copy([str(src / "a.txt")], str(tmp_path / "dst"), job)
    out = tmp_path / "dst" / "a.txt"
    assert out.read_text() == "aaa" and out.stat().st_mtime == 1_000_000
    assert job.errors == [] and job.done_files == job.total_files == 1


def test_copy_tree_copies_symlinks_as_links(src, tmp_path):
    job = fo.Job()
    fo.copy([str(src / "tree")], str(tmp_path / "dst"), job)
    out = tmp_path / "dst" / "tree"
    assert (out / "deep" / "x.bin").read_text() == "0" * 5000
    assert os.readlink(out / "link") == "inner.txt"
    assert os.path.islink(out / "dirlink")  # not followed
    assert job.errors == [] and job.done_files == job.total_files == 4
    assert job.done_bytes == job.total_bytes == 5005


@pytest.mark.parametrize("decision,expect_a,expect_new", [
    (fo.SKIP, "old", None), (fo.OVERWRITE, "aaa", None), (fo.RENAME, "old", "a (1).txt")])
def test_copy_conflict_decisions(src, tmp_path, decision, expect_a, expect_new):
    write(tmp_path / "dst" / "a.txt", "old")
    fo.copy([str(src / "a.txt")], str(tmp_path / "dst"), fo.Job(on_conflict=answers((decision, False))))
    assert (tmp_path / "dst" / "a.txt").read_text() == expect_a
    if expect_new:
        assert (tmp_path / "dst" / expect_new).read_text() == "aaa"


def test_conflict_for_all_asks_once(src, tmp_path):
    fo.copy([str(src / "tree")], str(tmp_path / "dst"), fo.Job())
    cb = answers((fo.OVERWRITE, True))
    write(src / "tree" / "inner.txt", "new")
    fo.copy([str(src / "tree")], str(tmp_path / "dst"), fo.Job(on_conflict=cb))
    assert len(cb.calls) == 1  # inner.txt asked, link/x.bin/dirlink reuse the answer
    assert (tmp_path / "dst" / "tree" / "inner.txt").read_text() == "new"


def test_conflict_cancel_raises(src, tmp_path):
    write(tmp_path / "dst" / "a.txt", "old")
    with pytest.raises(fo.Cancelled):
        fo.copy([str(src / "a.txt")], str(tmp_path / "dst"), fo.Job(on_conflict=answers((fo.CANCEL, False))))
    assert (tmp_path / "dst" / "a.txt").read_text() == "old"


def test_copy_into_same_dir_duplicates(src):
    fo.copy([str(src / "a.txt")], str(src), fo.Job())
    assert (src / "a (1).txt").read_text() == "aaa"


def test_copy_dir_into_itself_fails(src):
    job = fo.Job()
    fo.copy([str(src / "tree")], str(src / "tree" / "deep"), job)
    assert "into itself" in job.errors[0][1]
    assert not (src / "tree" / "deep" / "tree").exists()


def test_overwrite_dir_with_file_fails(src, tmp_path):
    (tmp_path / "dst" / "a.txt").mkdir()
    job = fo.Job(on_conflict=answers((fo.OVERWRITE, False)))
    fo.copy([str(src / "a.txt")], str(tmp_path / "dst"), job)
    assert "Cannot overwrite a directory" in job.errors[0][1]
    assert (tmp_path / "dst" / "a.txt").is_dir()


def test_copy_merges_directories(src, tmp_path):
    write(tmp_path / "dst" / "tree" / "own.txt", "mine")
    fo.copy([str(src / "tree")], str(tmp_path / "dst"), fo.Job())
    assert (tmp_path / "dst" / "tree" / "own.txt").read_text() == "mine"
    assert (tmp_path / "dst" / "tree" / "inner.txt").read_text() == "inner"


def test_cancel_mid_file_keeps_old_target(src, tmp_path, monkeypatch):
    monkeypatch.setattr(fo, "CHUNK", 1000)
    write(tmp_path / "dst" / "x.bin", "old")
    job = fo.Job(on_conflict=answers((fo.OVERWRITE, False)))
    job.on_progress = lambda j: j.done_bytes >= 2000 and j.cancel.set()
    with pytest.raises(fo.Cancelled):
        fo.copy([str(src / "tree" / "deep" / "x.bin")], str(tmp_path / "dst"), job)
    assert os.listdir(tmp_path / "dst") == ["x.bin"]  # no .ncmd-part left
    assert (tmp_path / "dst" / "x.bin").read_text() == "old"


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root reads everything; Windows ignores chmod")
def test_unreadable_source_is_reported_others_copied(src, tmp_path):
    bad = write(src / "bad.txt")
    bad.chmod(0)
    job = fo.Job()
    fo.copy([str(bad), str(src / "a.txt")], str(tmp_path / "dst"), job)
    assert job.errors[0][0] == str(bad)
    assert sorted(os.listdir(tmp_path / "dst")) == ["a.txt"]


@posix_only
def test_fifo_is_rejected_without_hanging(src, tmp_path):
    os.mkfifo(src / "pipe")
    job = fo.Job()
    fo.copy([str(src / "pipe")], str(tmp_path / "dst"), job)
    assert "Not a regular file" in job.errors[0][1]


# --- move ---------------------------------------------------------------------------
def test_move_same_filesystem(src, tmp_path):
    job = fo.Job()
    fo.move([str(src / "tree")], str(tmp_path / "dst"), job)
    assert not (src / "tree").exists()
    assert os.readlink(tmp_path / "dst" / "tree" / "link") == "inner.txt"
    assert job.errors == [] and job.done_files == job.total_files


def exdev(monkeypatch):
    def fail(a, b):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    real = fo.os.replace
    # _move renames with os.replace; .ncmd-part files (dst/...) must still be renamed for real
    monkeypatch.setattr(fo.os, "replace", lambda a, b: fail(a, b) if ".ncmd-part" not in a else real(a, b))


def test_move_across_devices_copies_then_deletes(src, tmp_path, monkeypatch):
    exdev(monkeypatch)
    job = fo.Job()
    fo.move([str(src / "tree")], str(tmp_path / "dst"), job)
    assert job.errors == []
    assert not (src / "tree").exists()
    assert (tmp_path / "dst" / "tree" / "deep" / "x.bin").stat().st_size == 5000


@posix_only
def test_move_across_devices_keeps_source_on_error(src, tmp_path, monkeypatch):
    exdev(monkeypatch)
    os.mkfifo(src / "tree" / "pipe")
    job = fo.Job()
    fo.move([str(src / "tree")], str(tmp_path / "dst"), job)
    assert any("source kept" in msg for _, msg in job.errors)
    assert (src / "tree" / "inner.txt").exists()


def test_move_merge_removes_source_dir(src, tmp_path):
    write(tmp_path / "dst" / "tree" / "own.txt", "mine")
    fo.move([str(src / "tree")], str(tmp_path / "dst"), fo.Job())
    assert not (src / "tree").exists()
    assert {"own.txt", "inner.txt", "deep", "link", "dirlink"} <= set(os.listdir(tmp_path / "dst" / "tree"))


def test_move_merge_keeps_source_with_skipped_entry(src, tmp_path):
    write(tmp_path / "dst" / "tree" / "inner.txt", "theirs")
    fo.move([str(src / "tree")], str(tmp_path / "dst"), fo.Job())  # default: skip all
    assert (src / "tree" / "inner.txt").read_text() == "inner"
    assert (tmp_path / "dst" / "tree" / "inner.txt").read_text() == "theirs"


def test_move_onto_itself_is_noop(src):
    job = fo.Job()
    fo.move([str(src / "a.txt")], str(src), job)
    assert (src / "a.txt").read_text() == "aaa" and job.errors == []


# --- verify (WP81) --------------------------------------------------------------------
def corrupt(monkeypatch):
    """The disk 'stores' another byte than was written: same size, other content."""
    real = fo._verify

    def bad(src, part, job):
        with open(part, "r+b") as f:
            f.write(b"#")
        real(src, part, job)
    monkeypatch.setattr(fo, "_verify", bad)


def test_verify_passes_and_progress_adds_up(src, tmp_path, monkeypatch):
    monkeypatch.setattr(fo, "CHUNK", 999)  # odd sizes: the two halves must still add up
    monkeypatch.setattr(fo, "SYNC_EVERY", 1998)
    seen = []
    job = fo.Job(verify=True, on_progress=lambda j: seen.append((j.verifying, j.done_bytes)))
    os.utime(src / "a.txt", (1_000_000, 1_000_000))
    write(src / "empty", "")
    fo.copy([str(src / "tree"), str(src / "a.txt"), str(src / "empty")], str(tmp_path / "dst"), job)
    assert job.errors == [] and job.verified == 4 and not job.verifying  # links are not counted
    assert job.done_bytes == job.total_bytes == 5008 and job.done_files == job.total_files
    assert {v for v, _ in seen} == {True, False}
    assert [n for _, n in seen] == sorted(n for _, n in seen)
    assert (tmp_path / "dst" / "a.txt").stat().st_mtime == 1_000_000


def test_verify_difference_keeps_old_target_and_goes_on(src, tmp_path, monkeypatch):
    corrupt(monkeypatch)
    write(tmp_path / "dst" / "a.txt", "old")
    job = fo.Job(verify=True, on_conflict=answers((fo.OVERWRITE, True)))
    os.symlink("a.txt", src / "z")
    fo.copy([str(src / "a.txt"), str(src / "z")], str(tmp_path / "dst"), job)
    assert job.errors == [(str(src / "a.txt"), "Verification failed: the copy differs from the source")]
    assert (tmp_path / "dst" / "a.txt").read_text() == "old" and (src / "a.txt").read_text() == "aaa"
    assert sorted(os.listdir(tmp_path / "dst")) == ["a.txt", "z"]  # no part file, the next item was copied
    assert job.verified == 0 and not job.verifying


def test_verify_difference_keeps_source_of_move_across_devices(src, tmp_path, monkeypatch):
    exdev(monkeypatch)
    corrupt(monkeypatch)
    job = fo.Job(verify=True)
    fo.move([str(src / "a.txt")], str(tmp_path / "dst"), job)
    assert (src / "a.txt").read_text() == "aaa" and os.listdir(tmp_path / "dst") == []
    assert "Verification failed" in job.errors[0][1] and "source kept" in job.errors[1][1]
    assert job.moved == []


def test_verify_off_reads_nothing_back(src, tmp_path, monkeypatch):
    corrupt(monkeypatch)  # would fail if it were called
    monkeypatch.setattr(fo, "_sync", lambda f: pytest.fail("flushed without verify"))
    job = fo.Job()
    fo.copy([str(src / "a.txt")], str(tmp_path / "dst"), job)
    assert job.errors == [] and job.verified == 0


def test_cancel_while_verifying_keeps_old_target(src, tmp_path, monkeypatch):
    monkeypatch.setattr(fo, "CHUNK", 1000)
    write(tmp_path / "dst" / "x.bin", "old")
    job = fo.Job(verify=True, on_conflict=answers((fo.OVERWRITE, False)))
    job.on_progress = lambda j: j.verifying and j.cancel.set()
    with pytest.raises(fo.Cancelled):
        fo.copy([str(src / "tree" / "deep" / "x.bin")], str(tmp_path / "dst"), job)
    assert os.listdir(tmp_path / "dst") == ["x.bin"]
    assert (tmp_path / "dst" / "x.bin").read_text() == "old" and not job.verifying


# --- delete, mkdir, rename ----------------------------------------------------------
def test_delete_permanently_does_not_follow_links(src):
    job = fo.Job()
    os.symlink(str(src / "tree"), src / "treelink")
    fo.delete_permanently([str(src / "treelink"), str(src / "a.txt")], job)
    assert not os.path.lexists(src / "treelink") and not (src / "a.txt").exists()
    assert (src / "tree" / "inner.txt").exists()
    fo.delete_permanently([str(src / "tree")], job)
    assert not (src / "tree").exists() and job.errors == []


@pytest.mark.parametrize("name", ["", ".", "..", "a/b"])
def test_invalid_names(tmp_path, name):
    with pytest.raises(ValueError):
        fo.mkdir(str(tmp_path), name)
    with pytest.raises(ValueError):
        fo.rename(str(write(tmp_path / "f")), name)


def test_mkdir_and_rename(tmp_path):
    d = fo.mkdir(str(tmp_path), "new")
    assert os.path.isdir(d)
    with pytest.raises(FileExistsError):
        fo.mkdir(str(tmp_path), "new")
    f = write(tmp_path / "f.txt")
    write(tmp_path / "g.txt")
    with pytest.raises(FileExistsError):
        fo.rename(str(f), "g.txt")
    assert fo.rename(str(f), "F.TXT") == str(tmp_path / "F.TXT")  # case-only rename
    assert (tmp_path / "F.TXT").exists()


def test_unique_name(tmp_path):
    write(tmp_path / "b.txt")
    write(tmp_path / "b (1).txt")
    (tmp_path / "dir.d").mkdir()
    write(tmp_path / ".hidden")
    assert fo.unique_name(str(tmp_path / "b.txt")) == str(tmp_path / "b (2).txt")
    assert fo.unique_name(str(tmp_path / "dir.d")) == str(tmp_path / "dir.d (1)")
    assert fo.unique_name(str(tmp_path / ".hidden")) == str(tmp_path / ".hidden (1)")
