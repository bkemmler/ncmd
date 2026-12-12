# PyInstaller spec for Windows (WP26): portable ncmd folder with ncmd.exe (--onedir, unsigned).
# Built on Windows only (no cross-build), normally by .github/workflows/windows.yml, after `pip install .`:
#   python packaging/make_icon.py build/ncmd.png
#   pyinstaller --noconfirm packaging/ncmd-windows.spec      -> dist/ncmd/ncmd.exe
# --onedir, not --onefile: onefile unpacks ~100 MB to %TEMP% on every start (slow, more antivirus alarms).
import os

from PyInstaller.utils.hooks import copy_metadata

root = os.path.dirname(SPECPATH)
icon = os.path.join(root, "build", "ncmd.png")  # PyInstaller converts it to .ico (needs Pillow)

# copy_metadata: applog.version() reads the version from it, else the app reports "dev"
a = Analysis([os.path.join(SPECPATH, "run_ncmd.py")], datas=copy_metadata("ncmd"))
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="ncmd", console=False,
          icon=icon if os.path.exists(icon) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="ncmd")
