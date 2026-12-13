"""packaging/release.sh against a temporary repo, local bare 'origin' and a fake gh (no network)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from test_gitpush import commit, git, repo  # noqa: F401 (fixture)
from conftest import posix_only

pytestmark = posix_only

SCRIPT = Path(__file__).resolve().parent.parent / "packaging" / "release.sh"
FAKE_GH = '#!/bin/sh\nprintf "%s\\n" "$@" > "$GH_LOG"\nexit "${GH_EXIT:-0}"\n'


@pytest.fixture
def rel(repo, tmp_path):
    work, origin = repo
    shutil.copy(SCRIPT, work / "packaging")
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "gh").write_text(FAKE_GH)
    (fake / "gh").chmod(0o755)
    commit(work, "pyproject.toml", '[project]\nname = "ncmd"\nversion = "1.2.0"\n')
    commit(work, "README.md", "## Versions\n\n- **1.2.0**: docked terminal\n- **1.0.0**: first\n")
    env = {**os.environ, "PATH": f"{fake}:/usr/bin:/bin", "GH_LOG": str(tmp_path / "gh.log")}
    return work, origin, env, tmp_path / "gh.log"


def run(work, env):
    return subprocess.run([str(work / "packaging" / "release.sh")], capture_output=True, text=True, env=env)


def test_release_tags_pushes_and_creates_github_release(rel):
    work, origin, env, log = rel
    r = run(work, env)
    assert r.returncode == 0, r.stderr
    assert "v1.2.0" in git(origin, "tag")
    assert git(origin, "rev-parse", "main") == git(work, "rev-parse", "HEAD")
    assert git(work, "tag", "-n1", "v1.2.0").split(None, 1)[1].strip() == "ncmd 1.2.0: docked terminal"
    assert log.read_text().split("\n")[:8] == ["release", "create", "v1.2.0", "--verify-tag",
                                                "--title", "ncmd 1.2.0", "--notes", "docked terminal"]
    r = run(work, env)  # same version again
    assert r.returncode == 1 and "exists already" in r.stderr


def test_refuses_without_readme_line(rel):
    work, origin, env, log = rel
    commit(work, "pyproject.toml", '[project]\nname = "ncmd"\nversion = "1.3.0"\n')
    r = run(work, env)
    assert r.returncode == 1 and "- **1.3.0**" in r.stderr
    assert git(work, "tag") == "" and not log.exists()


def test_refuses_version_below_last_tag(rel):
    work, _, env, log = rel
    git(work, "tag", "v1.10.0")  # version order, not text order: 1.10.0 > 1.2.0
    r = run(work, env)
    assert r.returncode == 1 and "below the last release v1.10.0" in r.stderr
    assert not log.exists()


def test_refuses_outside_main_and_uncommitted(rel):
    work, _, env, _ = rel
    (work / "README.md").write_text("changed\n")
    assert "uncommitted" in run(work, env).stderr
    git(work, "checkout", "-q", "--", "README.md")
    git(work, "switch", "-q", "-c", "feature")
    assert "from main" in run(work, env).stderr


def test_failed_push_removes_local_tag(rel):
    work, _, env, log = rel
    git(work, "remote", "set-url", "origin", "/nonexistent/origin.git")
    r = run(work, env)
    assert r.returncode == 1 and "tag v1.2.0 removed" in r.stderr
    assert git(work, "tag") == "" and not log.exists()


def test_gh_failure_points_to_browser(rel):
    work, origin, env, _ = rel
    r = run(work, {**env, "GH_EXIT": "1"})
    assert r.returncode == 1 and "releases/new?tag=v1.2.0" in r.stderr
    assert "v1.2.0" in git(origin, "tag")  # the tag itself is out
