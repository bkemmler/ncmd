"""packaging/gitpush.sh against a temporary repo with a local bare 'origin' (no network)."""
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import posix_only

pytestmark = posix_only

SCRIPT = Path(__file__).resolve().parent.parent / "packaging" / "gitpush.sh"
KEY = "-----BEGIN " + "OPENSSH PRIVATE KEY-----\nabc\n"  # split: this file must not trip the check itself


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "config", "user.email", "t@example.invalid")
    git(work, "config", "user.name", "t")
    git(work, "remote", "add", "origin", str(origin))
    (work / "packaging").mkdir()
    shutil.copy(SCRIPT, work / "packaging")
    commit(work, "a.py", "print(1)\n")
    return work, origin


def commit(work, name, content):
    (work / name).parent.mkdir(parents=True, exist_ok=True)
    (work / name).write_text(content)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", f"add {name}")


def run(work, *args):
    return subprocess.run([str(work / "packaging" / "gitpush.sh"), *args], capture_output=True, text=True)


def test_pushes_and_then_nothing_to_do(repo):
    work, origin = repo
    r = run(work)
    assert r.returncode == 0, r.stderr
    assert git(origin, "rev-parse", "main") == git(work, "rev-parse", "HEAD")
    commit(work, "b.py", "x\n")
    assert "add b.py" in run(work).stdout
    assert "Nothing to push" in run(work).stdout


@pytest.mark.parametrize("name, content", [
    ("report.xlsx", "x"), ("output/list.csv", "x"), ("sessions/s.md", "x"), (".env", "A=1"),
    ("ncmd", KEY),  # private key without extension, as ssh-keygen writes it
])
def test_refuses_customer_data_and_secrets(repo, name, content):
    work, origin = repo
    commit(work, name, content)
    r = run(work)
    assert r.returncode == 1 and name in r.stderr and "must not go to GitHub" in r.stderr
    assert "main" not in git(origin, "branch")


def test_refuses_uncommitted_changes(repo):
    work, _ = repo
    (work / "a.py").write_text("changed\n")
    r = run(work)
    assert r.returncode == 1 and "uncommitted" in r.stderr


def test_refuses_when_origin_is_ahead(repo, tmp_path):
    work, origin = repo
    assert run(work).returncode == 0
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(origin), str(other))
    git(other, "config", "user.email", "t@example.invalid")
    git(other, "config", "user.name", "t")
    commit(other, "c.py", "y\n")
    git(other, "push", "-q")
    commit(work, "d.py", "z\n")
    r = run(work)
    assert r.returncode == 1 and "pull" in r.stderr


def test_tags_and_bad_option(repo):
    work, origin = repo
    git(work, "tag", "v1.0.0")
    assert run(work, "--tags").returncode == 0
    assert "v1.0.0" in git(origin, "tag")
    assert run(work, "--force").returncode == 1
