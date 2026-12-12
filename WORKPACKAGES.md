# ncmd — Work packages

Work packages (WP) derived from `CONCEPT.md`. Each WP is small enough for one session,
ends with its own tests (where testable) and one git commit. Work them in order;
dependencies are listed where the order matters.

Status: ✅ done · 🔧 code written, not tested · ⬜ open

## Stage 1 — Prototype (v0.1.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP1 Setup | ✅ | git repo, `pyproject.toml`, `.venv`, PySide6 6.12.1, `QtPdf` import verified (Linux) | `pip install -e ".[dev]"` works |
| WP2 Panel list | ✅ | `QFileSystemModel` + proxy: Name \| Ext \| Size \| Date, `..` and dirs first, sort by header, `Enter`, `Backspace` (cursor back on the left dir), path bar, status line, hidden files toggle | pytest: columns, sort order, navigate down/up, hidden toggle |
| WP3 Marking & quick search | ✅ | `Insert`, `Space`, `Ctrl`/`Shift`-click, `+`/`-` pattern, marks highlighted, status shows count + size; quick search by typing | pytest via `QTest`: marking keys, pattern, typing jumps, no key conflict |
| WP4 Window | ✅ | two panels, `Tab`, active panel highlight, function key bar (F3, F5–F8 disabled), F4 = default app, `Ctrl+U` swap, `Ctrl+←/→` other panel takes path | pytest: Tab, swap, other-panel path; offscreen smoke test |
| WP5 Stage 1 acceptance | ✅ | README with run instructions + manual checklist; you test on Debian; fixes | your OK → tag `v0.1.0` |

## Stage 2 — File operations (v0.2.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP6 `fileops.py` core | ✅ | copy (chunked to `.ncmd-part` + atomic rename, recursive, symlinks as links), move (rename / cross-device copy+verify+delete), mkdir, permanent delete; conflict callback, cancel flag, error list; **no Qt** | pytest: conflicts incl. "for all", symlinks, cross-device (via mocked `os.rename` error), cancel, permission errors |
| WP7 Worker & dialogs | ✅ | `ncmd/jobs.py`: worker thread polled by the GUI (no Qt in the worker), modal progress dialog (bytes, files, Cancel), conflict dialog (Overwrite / Skip / Rename / Cancel + "apply to all"), error list dialog | pytest (conflict bridge, cancel, close while asking, crash in worker); manual large-copy test moves to WP8 (needs F5) |
| WP8 F5–F8 | ✅ | F5 copy, F6 move/rename (single item: plain name renames), F7 mkdir, F8/`Del` trash (`QFile.moveToTrash`, short confirmation), `Shift+F8`/`Shift+Del` permanent (strong warning); acts on marks or cursor item | pytest for wiring; manual test incl. trash on Cinnamon |
| WP9 Context menu & drag & drop | 🔧 | right-click menu (F4–F8 actions; View and Terminal are added in WP11/WP14), drag between panels (copy, `Shift` = move), drag to/from other apps (drag out offers copy only; only local files accepted) | pytest: drag paths, drops (copy, move, into dir row, ignored cases), menu; manual test: drag into mail/browser, from Nemo |

## Stage 3 — Viewer (v0.3.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP10 Text & hex | 🔧 | `viewer.py`: text with encoding detection (BOM, UTF-8, cp1252, Latin-1), hex view (lazy model), 10 MB limit + hint; syntax highlighting with `pygments` (decided: yes) up to 256 KB | pytest: encoding, truncation, hex format, highlighting; manual look via `python -m ncmd.viewer FILE` |
| WP11 Image & PDF, F3 | 🔧 | images (`QImageReader`, fit to window, EXIF rotation), PDF (`QtPdf`, multi-page, fit width), F3 = own viewer window (`Esc`/`F3`/`F10` close), "View" in context menu; audio/video/other binary documents → default app; unknown binaries/programs → hex (never executed) | pytest: classify, image, PDF, window close, F3 wiring; manual test with jpg/png/pdf/mp4 |
| WP12 Quick view | 🔧 | `Ctrl+Q` (macOS `Cmd+Y`): other panel shows viewer, follows the cursor (100 ms debounce); `Tab` into the view and back; media never launched; hex via button only (F4 stays Edit) | pytest: replace/restore, follow, Tab, media; manual test |

## Stage 4 — Comfort (v0.4.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP13 Drive menu | 🔧 | `Ctrl+1`/`Ctrl+2` + `▾` button left of the path bar; Home, `/`, `QStorageInfo` volumes under `/media`, `/run/media`, `/mnt`, `/Volumes` or with a network filesystem (free space shown), Nemo's gvfs shares; system mounts hidden | pytest: mount filter, menu navigates, Ctrl+1/2; manual test with USB stick |
| WP20 Trash access | 🔧 | "Trash (browse)" entry in the drive menu: panel jumps to the trash folder (Linux `$XDG_DATA_HOME/Trash/files`, default `~/.local/share/Trash/files`; macOS `~/.Trash`; greyed out while missing); drive-menu entry "open trash in file manager" (`trash:///` in Nemo, Finder) for restore and empty. Restore stays with the OS, because moving back by hand leaves stale `.trashinfo` entries (Linux) and Finder's "Put Back" data (macOS). Trash folders on USB sticks (`.Trash-<uid>`) are shown by Nemo/Finder, not by ncmd | pytest: trash path (XDG), browse entry, disabled when missing, open URL; manual test: F8, open trash, restore in Nemo |
| WP23 Favorites | ⬜ | (after WP13; storage with WP15) favourite directories in the drive menu (`▾`, `Ctrl+1`/`Ctrl+2`) as a **tree**: groups and sub-groups become submenus, any depth, many entries. "Add current directory to favorites" (shortcut, e.g. `Ctrl+D`, + menu entry; asks for name and group, prefilled with the folder name). "Manage favorites…" dialog: tree view with drag & drop to move, new group, rename, delete. Stored as a JSON file in the config dir (`QStandardPaths.AppConfigLocation`, e.g. `~/.config/ncmd/favorites.json`), human-editable, survives updates. A favourite whose folder no longer exists (unplugged stick) is shown greyed out, not removed. To decide when starting: shortcut, whether favourites also go into the context menu, import of Nemo/GTK bookmarks (`~/.config/gtk-3.0/bookmarks`) yes/no | pytest: JSON load/save (incl. broken file → empty + backup), nested menu built from the tree, add/rename/move/delete, missing folder greyed out; manual test |
| WP14 Terminal | 🔧 | `Ctrl+T` + "Terminal here" in the context menu: `x-terminal-emulator` (started detached in the active panel's directory) / `open -a Terminal DIR`; failure shown in the status line | pytest: command + working dir, failure message, menu; manual test |
| WP24 Docked terminal | ⬜ | (after WP14) terminal **inside** the ncmd window instead of a separate window: it takes the place of the panel you are in (left or right), starts in that panel's directory; closing it (`exit`, or the same key again) brings the panel back, like the quick view (WP12). `Tab` switches between terminal and the other panel. Step 1 = feasibility, Qt has no terminal widget: (a) own small terminal widget = `pty` + `pyte` (pure-Python VT100 emulator, new dependency) painted in a Qt widget: works on Linux + macOS, no Windows (WP22 would need ConPTY), effort medium, colours/mouse/`mc`-like full-screen apps need testing; (b) `QTermWidget` (LXQt, C++): no maintained PySide6 bindings → not usable without building bindings; (c) X11 embedding of `xterm -into <winid>` via `QWindow.fromWinId`: little code, but X11 only (no Wayland, no macOS), looks foreign. Recommendation to verify: (a). To decide when starting: replace the active panel (as asked) or the other one (keeps the files of the active panel visible); key (`Ctrl+T` docked, `Shift+Ctrl+T` external window?); keep the terminal's shell alive when hidden | step 1: short report + prototype; then pytest: show/hide restores the panel, shell starts in the panel's directory, `exit` closes; manual test with `ls`, `vim`, `htop` |
| WP15 Settings | 🔧 | `QSettings` as INI file on every OS (`~/.config/ncmd/ncmd.ini`, human-editable, redirectable in tests): panel paths, window geometry, hidden toggle, sort column/order per panel; saved on close, loaded at start; command-line dirs win, a saved dir that is gone falls back to home; `editor` (command, file path appended, hand-edited) for F4, else default app; failed editor start → status line | pytest: save/restore with temp settings (autouse fixture, real settings never touched), CLI wins, missing dir → home, editor command + failure — code done, manual test open |
| WP16 Logging | 🔧 | `ncmd/applog.py`: rotating log 5 × 1 MB (`~/.local/share/ncmd/ncmd.log`, macOS Application Support), UTF-8; every file op per source item with target and result (copy, move, drop, rename, mkdir, trash, delete permanently), conflict decisions, every per-item error (`Job.fail`, also from the worker thread), terminal/editor start failures, crashes (`sys.excepthook`); error dialogs show the log path; unwritable log → ncmd runs, one line on stderr | pytest: log written, rotation to 5 files, errors/decisions, window copy, crash hook, unwritable dir — code done, manual test open |
| WP21 Shift+arrow marking | ⬜ | `Shift+↑`/`Shift+↓`: marks the item under the cursor, moves the cursor and marks the next one too (extend marks by keyboard; `..` never marked). To decide when starting: does going back the other way unmark (like a selection), and do `Shift+PgUp/PgDn/Home/End` do the same? | pytest via `QTest`: marks after Shift+↓ ×3, `..` skipped, status count |

## Stage 5 — Delivery (v1.0.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP17 Linux install | ⬜ | `uv` (you install it), `uv tool install .`, `packaging/ncmd.desktop` | `ncmd` in the Cinnamon menu |
| WP18 macOS app | ⬜ | PyInstaller spec, build on the Mac, test there (needs you at a Mac) | `.app` starts, keys work incl. `Cmd` variants |
| WP22 Windows feasibility (portable exe) | ⬜ | Check how ncmd can run on Windows 10/11 as a single startable `.exe`, **no installation, no admin rights**. To check: (1) packaging: PyInstaller `--onefile` (unpacks to `%TEMP%` on every start, slower, AV false positives) vs. `--onedir` folder zipped (fast start, "portable folder") vs. Nuitka; resulting size with Qt6 + QtPdf; build only on Windows (or a Windows CI runner), no cross-compile. (2) code gaps already known: drive menu (`is_drive` only knows `/media`, `/mnt`, `/Volumes` → needs drive letters `C:\`, `D:\` and network drives from `QStorageInfo`; the `/` entry), trash browse (`$Recycle.Bin` is not browsable → only "open trash" via `shell:RecycleBinFolder`; `QFile.moveToTrash` works on Windows), "open in file manager" = Explorer, terminal (WP14: `wt.exe` / `cmd.exe`), symlinks (need developer mode/admin, `os.symlink` may fail), hidden files (Windows hidden attribute vs. dotfiles), `Ctrl+Q`/`Ctrl+1` conflicts, path separators in F5/F6 input (`os.sep` vs `/`). (3) no admin: settings in `QSettings` (registry HKCU) or an INI next to the exe for real portability. (4) SmartScreen warning for an unsigned exe, code signing cost. Result: short report (go / no-go, effort per gap, recommended packaging) appended to this file; decide on a WP to implement it | report written, your decision |
| WP19 Release | ⬜ | final README (purpose, usage, keys, install, checklist), version 1.0.0 | tag `v1.0.0` |
