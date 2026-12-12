# PyInstaller spec for the macOS app (WP18): unsigned ncmd.app for Apple Silicon.
# Built on a Mac only (no cross-build), normally by .github/workflows/macos.yml, after
# `pip install .` (the version comes from the installed package metadata):
#   python packaging/make_icon.py build/ncmd.png
#   pyinstaller --noconfirm packaging/ncmd.spec      -> dist/ncmd.app
import os
from importlib.metadata import version

from PyInstaller.utils.hooks import copy_metadata

root = os.path.dirname(SPECPATH)
icon = os.path.join(root, "build", "ncmd.png")

# copy_metadata: applog.version() reads the version from it, else the app reports "dev"
a = Analysis([os.path.join(SPECPATH, "run_ncmd.py")], datas=copy_metadata("ncmd"))
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="ncmd", console=False, target_arch="arm64")
coll = COLLECT(exe, a.binaries, a.datas, name="ncmd")
app = BUNDLE(
    coll,
    name="ncmd.app",
    icon=icon if os.path.exists(icon) else None,
    bundle_identifier="io.github.bkemmler.ncmd",
    version=version("ncmd"),
    info_plist={
        "CFBundleDisplayName": "NiceCMD",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
