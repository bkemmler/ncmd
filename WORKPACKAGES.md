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
| WP9 Context menu & drag & drop | ✅ | right-click menu (F4–F8 actions; View and Terminal are added in WP11/WP14), drag between panels (copy, `Shift` = move), drag to/from other apps (drag out offers copy only; only local files accepted) | pytest: drag paths, drops (copy, move, into dir row, ignored cases), menu; manual test: drag into mail/browser, from Nemo |

## Stage 3 — Viewer (v0.3.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP10 Text & hex | ✅ | `viewer.py`: text with encoding detection (BOM, UTF-8, cp1252, Latin-1), hex view (lazy model), 10 MB limit + hint; syntax highlighting with `pygments` (decided: yes) up to 256 KB | pytest: encoding, truncation, hex format, highlighting; manual look via `python -m ncmd.viewer FILE` |
| WP11 Image & PDF, F3 | ✅ | images (`QImageReader`, fit to window, EXIF rotation), PDF (`QtPdf`, multi-page, fit width), F3 = own viewer window (`Esc`/`F3`/`F10` close), "View" in context menu; audio/video/other binary documents → default app; unknown binaries/programs → hex (never executed) | pytest: classify, image, PDF, window close, F3 wiring; manual test with jpg/png/pdf/mp4 |
| WP12 Quick view | ✅ | `Ctrl+Q` (macOS `Cmd+Y`): other panel shows viewer, follows the cursor (100 ms debounce); `Tab` into the view and back; media never launched; hex via button only (F4 stays Edit) | pytest: replace/restore, follow, Tab, media; manual test |

## Stage 4 — Comfort (v0.4.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP13 Drive menu | ✅ | `Ctrl+1`/`Ctrl+2` + `▾` button left of the path bar; Home, `/`, `QStorageInfo` volumes under `/media`, `/run/media`, `/mnt`, `/Volumes` or with a network filesystem (free space shown), Nemo's gvfs shares; system mounts hidden | pytest: mount filter, menu navigates, Ctrl+1/2; manual test with USB stick |
| WP20 Trash access | ✅ | "Trash (browse)" entry in the drive menu: panel jumps to the trash folder (Linux `$XDG_DATA_HOME/Trash/files`, default `~/.local/share/Trash/files`; macOS `~/.Trash`; greyed out while missing); drive-menu entry "open trash in file manager" (`trash:///` in Nemo, Finder) for restore and empty. Restore stays with the OS, because moving back by hand leaves stale `.trashinfo` entries (Linux) and Finder's "Put Back" data (macOS). Trash folders on USB sticks (`.Trash-<uid>`) are shown by Nemo/Finder, not by ncmd | pytest: trash path (XDG), browse entry, disabled when missing, open URL; manual test: F8, open trash, restore in Nemo |
| WP23 Favorites | ✅ | **Done** (`ncmd/favorites.py`): decided `Ctrl+D` (macOS `Cmd+D`); entries only in the drive menu, not in the context menu (it lives there already); no import of GTK/Nemo bookmarks. Group input in the add dialog as `A / B` (missing groups created), file next to `ncmd.ini` via `settingsdlg.config_dir()` (so tests stay isolated), written atomically (temp + rename), save errors → message + log. — Original plan: (after WP13; storage with WP15) favourite directories in the drive menu (`▾`, `Ctrl+1`/`Ctrl+2`) as a **tree**: groups and sub-groups become submenus, any depth, many entries. "Add current directory to favorites" (shortcut, e.g. `Ctrl+D`, + menu entry; asks for name and group, prefilled with the folder name). "Manage favorites…" dialog: tree view with drag & drop to move, new group, rename, delete. Stored as a JSON file in the config dir (`QStandardPaths.AppConfigLocation`, e.g. `~/.config/ncmd/favorites.json`), human-editable, survives updates. A favourite whose folder no longer exists (unplugged stick) is shown greyed out, not removed. To decide when starting: shortcut, whether favourites also go into the context menu, import of Nemo/GTK bookmarks (`~/.config/gtk-3.0/bookmarks`) yes/no | pytest: JSON load/save (incl. broken file → empty + backup), nested menu built from the tree, add/rename/move/delete, missing folder greyed out; manual test — code done, tested |
| WP14 Terminal | ✅ | `Ctrl+T` (since WP24: `Ctrl+Shift+T`) + "Terminal here" (since WP24: "External terminal") in the context menu: `x-terminal-emulator` (started detached in the active panel's directory) / `open -a Terminal DIR`; failure shown in the status line | pytest: command + working dir, failure message, menu; manual test |
| WP24 Docked terminal | ✅ | **Done as (a)**: `ncmd/term.py` = `pty` + `pyte` (new dependency) painted in a `QWidget`. Decided: replaces the **other** panel (like the quick view; terminal and quick view take turns), `Ctrl+T` docked / `Ctrl+Shift+T` external window, shell keeps running while hidden, `exit` closes it, `SIGHUP` on window close. Deviation: `Tab` stays in the shell (completion), `Ctrl+Tab` (macOS: physical `Ctrl`) goes back to the panel, `Tab` in the panel goes to the terminal. All keys inside go to the shell (window shortcuts blocked except `Ctrl+T`/`Ctrl+Shift+T`/`Ctrl+Tab`). Paste `Ctrl+Shift+V` / `Shift+Insert`. Not done: scrollback, mouse selection/copy, mouse reporting, alternate screen. Windows: falls back to the external terminal. Original text: (after WP14) terminal **inside** the ncmd window instead of a separate window: it takes the place of the panel you are in (left or right), starts in that panel's directory; closing it (`exit`, or the same key again) brings the panel back, like the quick view (WP12). `Tab` switches between terminal and the other panel. Step 1 = feasibility, Qt has no terminal widget: (a) own small terminal widget = `pty` + `pyte` (pure-Python VT100 emulator, new dependency) painted in a Qt widget: works on Linux + macOS, no Windows (WP22 would need ConPTY), effort medium, colours/mouse/`mc`-like full-screen apps need testing; (b) `QTermWidget` (LXQt, C++): no maintained PySide6 bindings → not usable without building bindings; (c) X11 embedding of `xterm -into <winid>` via `QWindow.fromWinId`: little code, but X11 only (no Wayland, no macOS), looks foreign. Recommendation to verify: (a). To decide when starting: replace the active panel (as asked) or the other one (keeps the files of the active panel visible); key (`Ctrl+T` docked, `Shift+Ctrl+T` external window?); keep the terminal's shell alive when hidden | step 1: short report + prototype; then pytest: show/hide restores the panel, shell starts in the panel's directory, `exit` closes; manual test with `ls`, `vim`, `htop` |
| WP15 Settings | ✅ | `QSettings` as INI file on every OS (`~/.config/ncmd/ncmd.ini`, human-editable, redirectable in tests): panel paths, window geometry, hidden toggle, sort column/order per panel; saved on close, loaded at start; command-line dirs win, a saved dir that is gone falls back to home; `editor` (command, file path appended, hand-edited) for F4, else default app; failed editor start → status line | pytest: save/restore with temp settings (autouse fixture, real settings never touched), CLI wins, missing dir → home, editor command + failure — code done, tested |
| WP16 Logging | ✅ | `ncmd/applog.py`: rotating log 5 × 1 MB (`~/.local/share/ncmd/ncmd.log`, macOS Application Support), UTF-8; every file op per source item with target and result (copy, move, drop, rename, mkdir, trash, delete permanently), conflict decisions, every per-item error (`Job.fail`, also from the worker thread), terminal/editor start failures, crashes (`sys.excepthook`); error dialogs show the log path; unwritable log → ncmd runs, one line on stderr | pytest: log written, rotation to 5 files, errors/decisions, window copy, crash hook, unwritable dir — code done, tested |
| WP21 Shift+arrow marking | ✅ | `Shift+↑`/`↓`/`PgUp`/`PgDn`/`Home`/`End`: marks = marks before the run + every row from the anchor (where the run started) to the cursor, `..` never marked. Decided: going back towards the anchor unmarks again (like a selection), marks from before the run stay; any other cursor move or mark change starts a new run (`Panel.shift_mark`) | pytest via `QTest`: Shift+↓ ×3 marks 4 + status, `..` skipped, going back unmarks and keeps earlier marks, plain move starts a new run, Shift+End/Home — code done, tested |
| WP25 Settings dialog | ✅ | `ncmd/settingsdlg.py`, `Ctrl+,` (macOS `Cmd+,`) + context menu *Settings…*. Fields (decided): F4 editor (command, *Browse…*), start directory per panel (`left/start`, `right/start`; empty = last used; order: command line, fixed, last used, home), show hidden files; WP23/WP24 add theirs later. Validation while typing: editor exists (`shutil.which` or executable file, `shlex` → balanced quotes), start dirs absolute, existing, readable; message in red at the field, *OK* disabled, `accept()` re-checks (Enter); *Cancel* changes nothing. Apply (decided): editor + hidden at once, start dirs at next start. Start-up `repair()`: same checks + sort column/order range on the hand-edited `ncmd.ini`, invalid values removed (= default), named in the status line, logged (also fixes a crash on a non-numeric sort value). Not done: macOS app-menu *Preferences…* (ncmd has no menu bar) | pytest: editor/dir checks (parametrized), invalid input blocks OK + Enter, valid input saved, empty removes key, Cancel keeps values, hidden applied at once, fixed start dir beats last used, broken INI → defaults + status + log — code done, tested |

## Stage 5 — Delivery (v1.0.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP17 Linux install | ✅ | `uv` (you install it), `packaging/install.sh` (user-only, no root): `uv tool install --force --reinstall .` (else uv reuses a cached build of the same version), `packaging/ncmd.desktop` copied to `~/.local/share/applications/` with the absolute `ncmd` path (menu works before `~/.local/bin` is on the session PATH), `--uninstall` (settings/favorites/log kept), warning if `libxcb-cursor0` is missing. Decided: theme icon `system-file-manager` (no own icon), `app.setDesktopFileName("ncmd")` + window icon for taskbar grouping; no `MimeType=inode/directory` (could take over opening folders from Nemo), no `%F` | pytest: script against a fake `uv` in a temp HOME (entry with absolute path, uninstall, uv missing, uv failure stops), `desktop-file-validate` — code done, tested (`ncmd` in the Cinnamon menu) |
| WP18 macOS app | ⬜ | PyInstaller spec, build on the Mac, test there (needs you at a Mac) | `.app` starts, keys work incl. `Cmd` variants |
| WP22 Windows feasibility (portable exe) | ✅ | **Report written** (see "WP22 report" at the end); decided: go, implemented as WP26. Original task: |
| WP26 Windows port | ⬜ | (after WP22, see its report) gaps 1–8 + 12 of the WP22 report: (1) `F3` never starts `.exe`/`.msi`/`.com` (Windows binary MIME types to hex, or allow-list for external), (2) paths normalised at the Qt boundary (`os.path.normpath` for `path_of`, `fs.filePath`, `cwd`), (3) `os.replace` instead of `os.rename` in `_move` (overwrite), (4) editor command with Windows paths (`shlex` non-POSIX + quote stripping), (5) drive menu: all `QStorageInfo` volumes incl. drive letters and mapped network drives, no `/`/gvfs, (6) trash: browse entry hidden, *Open trash* = `explorer.exe shell:RecycleBinFolder`, (7) terminal `wt.exe -d DIR`, else `cmd.exe`, (8) junctions treated like links (`os.path.isjunction`), (12) own `.ico` for window and exe. Dependencies `PySide6-Essentials` + `PySide6-Pdf` instead of `PySide6` (all OS). PyInstaller `--onedir` build (`packaging/ncmd-windows.spec` + build script, run on a Windows PC/VM or GitHub Actions `windows-latest`), zip `ncmd-windows-vX.Y.Z.zip`. To decide when starting: portable mode (`ncmd.ini` next to `ncmd.exe`), clear read-only attribute before overwrite (gap 10), signing yes/no. Needs a Windows PC/VM from you | pytest (on Linux, platform branches via monkeypatch): F3 classification of Windows binaries, path normalisation, overwrite on move, editor parsing with `C:\Program Files\…`, drive list from fake volumes, terminal command, junction skipped; manual checklist on Windows 10/11 without admin rights (start from zip, F3–F8, drives incl. USB stick + network drive, trash, terminal, SmartScreen behaviour) | Check how ncmd can run on Windows 10/11 as a single startable `.exe`, **no installation, no admin rights**. To check: (1) packaging: PyInstaller `--onefile` (unpacks to `%TEMP%` on every start, slower, AV false positives) vs. `--onedir` folder zipped (fast start, "portable folder") vs. Nuitka; resulting size with Qt6 + QtPdf; build only on Windows (or a Windows CI runner), no cross-compile. (2) code gaps already known: drive menu (`is_drive` only knows `/media`, `/mnt`, `/Volumes` → needs drive letters `C:\`, `D:\` and network drives from `QStorageInfo`; the `/` entry), trash browse (`$Recycle.Bin` is not browsable → only "open trash" via `shell:RecycleBinFolder`; `QFile.moveToTrash` works on Windows), "open in file manager" = Explorer, terminal (WP14: `wt.exe` / `cmd.exe`), symlinks (need developer mode/admin, `os.symlink` may fail), hidden files (Windows hidden attribute vs. dotfiles), `Ctrl+Q`/`Ctrl+1` conflicts, path separators in F5/F6 input (`os.sep` vs `/`). (3) no admin: settings in `QSettings` (registry HKCU) or an INI next to the exe for real portability. (4) SmartScreen warning for an unsigned exe, code signing cost. Result: short report (go / no-go, effort per gap, recommended packaging) appended to this file; decide on a WP to implement it | report written, your decision |
| WP27 Key help (F1) | 🔧 | `F1` (and an *F1 Help* button in the function key bar): non-modal window `ncmd/keyhelp.py` with the Keys table of the README (word for word, Markdown rendered: keys bold monospace), notes, docked terminal and viewer keys; `Esc`/*Close* shuts it. Not done: context menu entry, macOS `Cmd+?` | pytest: help table == README Keys table (keeps both in sync), Markdown → HTML, `F1` opens / `Esc` closes, button — code done, manual test open |
| WP19 Release | 🔧 | final README (purpose, usage, keys, install, checklist), version 1.0.0. Done: version 1.0.0 in `pyproject.toml` (single source, read via `importlib.metadata`), logged at every start with Python/Qt/platform; README status, *Versions* section, checklist v1.0.0, drive menu section order fixed. Release is Linux only (macOS app = WP18, Windows = WP26) | tag `v1.0.0` **after** the manual checklist passes (WP9–WP17, WP20–WP25 tested 2026-12-12) — code done, tag open: run `packaging/release.sh` |

## WP22 report — Windows 10/11, portable, no admin

Desk study of the code (2026-12-12); nothing was run on Windows. Sizes are estimates.

**Result: go, with conditions.** Qt does the heavy lifting on Windows too (file model, trash
via `QFile.moveToTrash`, default app, drag & drop, PDF), and settings/log already use
per-user paths without registry or admin rights. About **3–4 days** of code work plus testing
on a real Windows PC. Conditions: (a) a Windows PC or VM for building and testing (no
cross-build), (b) the target PCs must allow running an unsigned exe from the user profile —
in company networks AppLocker/WDAC often block exactly this, which would be a no-go there.

**Recommended packaging:** PyInstaller `--onedir`, the folder zipped ("unzip and start
`ncmd.exe`"). `--onefile` unpacks ~100 MB to `%TEMP%` on every start (slow, more antivirus
false positives); Nuitka needs a C compiler and long builds for no gain here. Build on the
Windows PC or a GitHub Actions `windows-latest` runner. Depend on `PySide6-Essentials` +
`PySide6-Pdf` instead of the full `PySide6` (ncmd only uses QtCore/Gui/Widgets/Pdf/PdfWidgets;
measured on Linux: Essentials 251 MB + Pdf 6 MB vs. 700 MB with Addons and WebEngine), so the
bundle should end up around 100–150 MB unpacked, 40–60 MB zipped (estimate).

**Gaps found in the code** (must = wrong or unsafe on Windows):

| # | Gap | Where | Fix | Effort |
|---|---|---|---|---|
| 1 | **must, safety:** `F3` on `.exe`/`.msi`/`.com` would *start* the program: `classify()` sends undecodable files to the default app unless their MIME type is in `HEX_MIMES`, which only knows Linux/macOS binaries | `viewer.py` `HEX_MIMES` | add `application/x-ms-dos-executable`, `application/x-msdownload`, `application/x-msi`, `application/x-ole-storage`, … or better: allow-list (only office/media types go external) | 0.5 d incl. test |
| 2 | **must:** Qt paths use `/` (`C:/Users/x`), Python uses `\`; comparisons like `os.path.dirname(path) == dest` (drop target), `_inside()`, cwd vs. `fs.filePath()` would fail | `panel.py` `path_of`, `navigate`, drop handler | `os.path.normpath` at the Qt boundary (`path_of`, `fs.filePath`, `cwd`) | 1 d |
| 3 | **must:** `F6` with *Overwrite* fails: `os.rename` onto an existing file raises `FileExistsError` on Windows | `fileops._move` | `os.replace` (same on Linux/macOS) | 0.1 d |
| 4 | **must:** `F4` editor setting: `shlex.split` (POSIX mode) eats the backslashes of `C:\Program Files\…` | `main.edit`, `settingsdlg.check_editor` | `shlex.split(posix=False)` on Windows and strip quotes, or a plain path field | 0.3 d |
| 5 | drive menu: `is_drive` only knows `/media`, `/mnt`, `/Volumes`; `/` entry meaningless | `panel.drives` | on Windows list every `QStorageInfo` volume (`C:\`, `D:\`, mapped network drives) with label + free space; drop `/` and gvfs | 0.5 d |
| 6 | trash: `$Recycle.Bin` is not browsable | `panel._drive_menu` | hide *Trash (browse)*; *Open trash* = `explorer.exe shell:RecycleBinFolder` (`QFile.moveToTrash` itself works) | 0.2 d |
| 7 | terminal: `x-terminal-emulator` missing | `main.terminal` | `wt.exe -d DIR` if present, else `cmd.exe` with working dir | 0.2 d |
| 8 | to verify: **junctions** (`C:\Users\x\Application Data` etc.) are not symlinks for `os.path.islink`; `measure`/copy (`os.walk`) might descend into them (loops, huge counts). `shutil.rmtree` (delete) does not follow them | `fileops` | treat `os.path.isjunction()` (3.12+) like a link | 0.3 d |
| 9 | symlinks: copying a symlink needs developer mode/admin → that item fails with a clear error, rest continues (acceptable as is) | `fileops._copy_link` | none, document | — |
| 10 | read-only or open (locked) files: overwrite/delete fail with "access denied" → error list (acceptable); optional: clear read-only attribute before overwrite | `fileops` | optional | 0.2 d |
| 11 | hidden files: Windows uses the hidden attribute (Qt honours it); dotfiles are always shown — fine | — | none | — |
| 12 | icon: `QIcon.fromTheme("system-file-manager")` is empty on Windows | `main.main` | ship an `.ico` (also needed for the exe) | 0.2 d |
| 13 | keys: no known conflicts (`Ctrl+Q`, `Ctrl+1/2`, `Ctrl+H`, `F1`–`F10` free; `F10` would open a menu bar, ncmd has none) | — | verify on Windows | — |

Not affected: settings (`QSettings` INI → `%APPDATA%\ncmd\ncmd.ini`, no registry), favorites
(next to it), log (`%LOCALAPPDATA%\ncmd`), copy via `.ncmd-part` + `os.replace`,
cross-drive move (Windows reports `EXDEV` too), default app, drag & drop, viewer, PDF.
Optional for a truly portable stick install: use `ncmd.ini` next to `ncmd.exe` if it exists
(0.2 d).

**Unsigned exe:** SmartScreen shows "Windows protected your PC" on first start (*More info →
Run anyway*); the warning fades only with signing reputation. Signing costs roughly
€200–400/year for an OV certificate (hardware token), or a cloud signing service at a few
euros a month where available to you — check current offers before deciding.

**Proposed next step (your decision):** WP26 "Windows port" = gaps 1–8 + 12 as code with tests
(1–4 also make Linux/macOS more robust), PyInstaller `--onedir` build script, manual
checklist on Windows. Gap 3 is a one-word fix that could go in right away.
