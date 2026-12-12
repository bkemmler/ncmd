"""WP32: marked directories count in the status-line sum, measured in a worker thread."""
import os
import time

import pytest

from conftest import wait_until
from ncmd import fileops
from test_marking import at, panel  # noqa: F401  (fixture)


def done(p, text):
    wait_until(lambda: p.status.text() == text)


def test_file_and_dir_sum(panel):
    panel.toggle_mark(at(panel, 1))  # sub: inner.txt 1 B
    panel.toggle_mark(at(panel, 5))  # b.txt 10 B
    done(panel, "2 marked, 11 B")


def test_symlink_inside_dir_not_followed(panel, tree):
    os.symlink(tree, tree / "sub" / "loop")
    panel.toggle_mark(at(panel, 1))
    done(panel, "1 marked, 1 B")


def test_mark_change_while_measuring_gives_new_sum(panel, tree, monkeypatch):
    real = fileops.measure
    monkeypatch.setattr(fileops, "measure", lambda paths: (time.sleep(0.3), real(paths))[1])
    (tree / "zdir" / "z.bin").write_bytes(b"z" * 100)
    panel.toggle_mark(at(panel, 1))
    assert panel.status.text() == "1 marked, 0 B …"
    panel.toggle_mark(at(panel, 2))  # zdir joins while sub is still being measured
    done(panel, "2 marked, 101 B")
    panel.toggle_mark(at(panel, 1))
    assert panel.status.text() == "1 marked, 100 B"  # already measured, no new run


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root reads everything; Windows ignores chmod")
def test_unreadable_subdir_does_not_stop_measuring(panel, tree):
    locked = tree / "sub" / "locked"
    locked.mkdir()
    (locked / "secret").write_bytes(b"s" * 50)
    locked.chmod(0)
    try:
        panel.toggle_mark(at(panel, 1))
        panel.toggle_mark(at(panel, 5))
        done(panel, "2 marked, 11 B")
    finally:
        locked.chmod(0o755)
