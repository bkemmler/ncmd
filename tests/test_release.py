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
# auth status: GH_AUTH; run list: GH_RUN ("id status conclusion", empty = no run), args to $GH_LOG.run
FAKE_GH = """#!/bin/sh
case "$1 $2" in
  "auth status") exit "${GH_AUTH:-0}";;
  "run list") printf "%s\\n" "$@" > "$GH_LOG.run"; printf "%s" "${GH_RUN-42 completed success}"; exit 0;;
esac
printf "%s\\n" "$@" > "$GH_LOG"
exit "${GH_EXIT:-0}"
"""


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


def run(work, env, *args):
    return subprocess.run([str(work / "packaging" / "release.sh"), *args], capture_output=True, text=True, env=env)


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


# --- WP77: only with green CI on all three systems and no untested code -----------------------
def test_asks_for_the_tests_run_of_head(rel):
    work, _, env, log = rel
    assert run(work, env).returncode == 0
    args = Path(f"{log}.run").read_text().split("\n")
    assert args[:4] == ["run", "list", "--workflow", "tests.yml"]
    assert args[args.index("--commit") + 1] == git(work, "rev-parse", "HEAD").strip()


@pytest.mark.parametrize("ci, says", [
    ({"GH_RUN": ""}, "push first"),
    ({"GH_RUN": "7 in_progress "}, "still in_progress: wait for it (gh run watch 7)"),
    ({"GH_RUN": "7 completed failure"}, "ended with 'failure'"),
    ({"GH_RUN": "7 completed cancelled"}, "gh run rerun 7 --failed"),
    ({"GH_AUTH": "1"}, "gh auth login"),
])
def test_refuses_without_green_ci(rel, ci, says):
    work, origin, env, log = rel
    r = run(work, {**env, **ci})
    assert r.returncode == 1 and says in r.stderr and "--force overrides" in r.stderr
    assert git(work, "tag") == "" and git(origin, "tag") == "" and not log.exists()


def test_untested_work_packages_need_a_note(rel):
    work, _, env, log = rel
    commit(work, "WORKPACKAGES.md", "| WP | Status |\n|---|---|\n| WP9 x | 🔧 | code done |\n")
    r = run(work, env)
    assert r.returncode == 1 and "🔧 rows" in r.stderr and not log.exists()
    commit(work, "README.md", "## Versions\n\n- **1.2.0**: docked terminal (WP9 untested)\n")
    assert run(work, env).returncode == 0


def test_force_overrides_and_says_so(rel):
    work, origin, env, _ = rel
    r = run(work, {**env, "GH_RUN": "7 completed failure"}, "--force")
    assert r.returncode == 0, r.stderr
    assert "WARNING: --force releases despite: tests run 7 ended with 'failure'" in r.stderr
    assert "v1.2.0" in git(origin, "tag")
    assert "usage" in run(work, env, "--forse").stderr
