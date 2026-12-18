"""WP18: pieces of the macOS app build that can be checked on Linux (the build itself runs on GitHub)."""
import os
import runpy
import sys
from pathlib import Path

from PySide6.QtGui import QImage

from ncmd import term
from conftest import posix_only

PACKAGING = Path(__file__).parent.parent / "packaging"


def test_icon_is_rendered_from_the_logo(qapp, tmp_path):
    sys.path.insert(0, str(PACKAGING))
    try:
        make_icon = runpy.run_path(str(PACKAGING / "make_icon.py"))
    finally:
        sys.path.remove(str(PACKAGING))
    make_icon["render"](str(tmp_path / "ncmd.png"))
    image = QImage(str(tmp_path / "ncmd.png"))
    assert image.width() == image.height() == 1024
    assert image.pixelColor(512, 512).alpha() == 255  # drawn, not an empty canvas


def test_spec_and_entry_script_compile():
    for name in ("ncmd.spec", "ncmd-windows.spec", "ncmd-linux.spec", "run_ncmd.py"):
        compile((PACKAGING / name).read_text(), name, "exec")


def test_appimage_entry_and_desktop_file():
    """WP48: AppRun starts the folder that linux.yml copies to AppDir/usr/lib/ncmd; desktop file has what it edits."""
    assert "/usr/lib/ncmd/ncmd" in (PACKAGING / "AppRun").read_text()
    workflow = (PACKAGING.parent / ".github/workflows/linux.yml").read_text()
    assert "cp -a dist/ncmd AppDir/usr/lib/ncmd" in workflow
    desktop = (PACKAGING / "ncmd.desktop").read_text()
    assert "\nIcon=" in desktop and "\nExec=ncmd\n" in desktop


@posix_only
def test_terminal_shell_without_env(monkeypatch):
    monkeypatch.delenv("SHELL", raising=False)  # like an app started from the Finder
    shell = term.login_shell()
    assert os.path.isabs(shell) and os.access(shell, os.X_OK)
