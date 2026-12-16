"""WP17: packaging/install.sh and the menu entry, run against a fake uv in a temp HOME."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from conftest import posix_only

pytestmark = posix_only

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "packaging" / "install.sh"
DESKTOP = ROOT / "packaging" / "ncmd.desktop"
SYSTEM_PATH = "/usr/bin:/bin"

FAKE_UV = """#!/bin/sh
echo "$*" >> "$FAKE_LOG"
case "$*" in
  "tool dir --bin") echo "$FAKE_BIN" ;;
  "tool install"*) mkdir -p "$FAKE_BIN"; printf '#!/bin/sh\\n' > "$FAKE_BIN/ncmd"; chmod +x "$FAKE_BIN/ncmd" ;;
  "tool uninstall"*) rm -f "$FAKE_BIN/ncmd" ;;
esac
"""


@pytest.fixture
def env(tmp_path):
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "uv").write_text(FAKE_UV)
    (fake / "uv").chmod(stat.S_IRWXU)
    return dict(os.environ, HOME=str(tmp_path / "home"), XDG_DATA_HOME=str(tmp_path / "data"),
                PATH=f"{fake}:{SYSTEM_PATH}", FAKE_LOG=str(tmp_path / "uv.log"),
                FAKE_BIN=str(tmp_path / "home" / ".local" / "bin"))


def run(env, *args):
    return subprocess.run([str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=30)


def test_install_writes_menu_entry_with_absolute_path(env, tmp_path):
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert Path(env["FAKE_LOG"]).read_text().splitlines()[0] == f"tool install --force --reinstall --constraints {ROOT}/constraints.txt {ROOT}"
    entry = (tmp_path / "data" / "applications" / "ncmd.desktop").read_text()
    assert f"Exec={env['FAKE_BIN']}/ncmd\n" in entry
    assert entry.replace(f"Exec={env['FAKE_BIN']}/ncmd", "Exec=ncmd") == DESKTOP.read_text()
    assert "ncmd installed" in r.stdout


def test_uninstall_removes_entry(env, tmp_path):
    assert run(env).returncode == 0
    r = run(env, "--uninstall")
    assert r.returncode == 0, r.stderr
    assert not (tmp_path / "data" / "applications" / "ncmd.desktop").exists()
    assert "tool uninstall ncmd" in Path(env["FAKE_LOG"]).read_text()


@pytest.mark.skipif(shutil.which("uv", path=SYSTEM_PATH) is not None, reason="uv installed system-wide")
def test_missing_uv_fails_clearly(env, tmp_path):
    r = run(dict(env, PATH=SYSTEM_PATH))
    assert r.returncode == 1 and "uv not found" in r.stderr
    assert not (tmp_path / "data").exists()


def test_failed_uv_install_stops(env, tmp_path):
    (Path(env["PATH"].split(":")[0]) / "uv").write_text("#!/bin/sh\nexit 2\n")
    assert run(env).returncode == 2
    assert not (tmp_path / "data" / "applications" / "ncmd.desktop").exists()


@pytest.mark.skipif(shutil.which("desktop-file-validate") is None, reason="desktop-file-utils missing")
def test_desktop_file_is_valid():
    r = subprocess.run(["desktop-file-validate", str(DESKTOP)], capture_output=True, text=True)
    assert r.returncode == 0 and not r.stdout.strip(), r.stdout
