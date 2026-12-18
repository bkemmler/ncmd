# PyInstaller spec for the Linux AppImage (WP48): ncmd folder (--onedir) that .github/workflows/linux.yml
# puts into an AppDir and packs with appimagetool. Built on Linux, after `pip install .`:
#   pyinstaller --noconfirm packaging/ncmd-linux.spec      -> dist/ncmd/ncmd
# The Qt hooks bundle the xcb and Wayland platform plugins; libxcb-cursor0 must be installed on the
# build machine so it is bundled too (many desktops lack it, Qt's xcb plugin needs it).
# ncmd/main.py restore_env() undoes PyInstaller's LD_LIBRARY_PATH for the programs ncmd starts.
import os

from PyInstaller.utils.hooks import copy_metadata

# copy_metadata: applog.version() reads the version from it, else the app reports "dev"
a = Analysis([os.path.join(SPECPATH, "run_ncmd.py")], datas=copy_metadata("ncmd"))
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="ncmd", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="ncmd")
