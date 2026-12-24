# ncmd — Concept

Two-panel file manager in the spirit of Norton Commander, with a graphical UI,
for Linux and macOS. Status: concept agreed 2026-12-12, implementation not started.

## 1. Goal and principles

- Fast keyboard **and** mouse operation: jump between the left and right panel,
  select files, view them, copy/move/delete.
- Personal tool (maybe a few colleagues later). No public distribution.
- **Delegate to the OS** wherever it already offers the function (open with default
  app, trash, terminal, mounted drives, network shares). No re-implementation.
- Small and maintainable: few modules, no plugin system, no settings dialog.

## 2. Target platforms

| Platform | Details |
|---|---|
| Linux | Debian 13, amd64, Cinnamon on X11 (other desktops should work, not tested) |
| macOS | Apple Silicon, unsigned `.app`, no notarization |

## 3. Technology

- **Python 3 + PySide6 (Qt 6)**, project managed with `uv`.
- Why Qt: it ships what a file manager needs on both platforms:
  - `QFileSystemModel`: async directory loading, built-in file watcher, sorting, system icons, human-readable sizes
  - `QFile.moveToTrash()`: OS trash on Linux (freedesktop) and macOS
  - `QDesktopServices.openUrl()`: open with default app (`xdg-open` / `open`)
  - `QStorageInfo`: mounted volumes
  - `QtPdf`, `QImageReader`: PDF and image viewing
  - native drag & drop to other applications via file URLs
- Rejected: Flutter (plugins needed for drag-out, PDF, trash), Tauri/Rust (two languages,
  file list + keyboard handling must be written in JS, PDF needs pdf.js), Rust-native GUIs
  (no file list widget, no drag-out, no PDF).
- UI language: **English only**, no i18n.

## 4. Scope v1

### Window layout

```
+---------------------------------+---------------------------------+
| /home/bernd/projects     (edit) | /media/bernd/usb         (edit) |
+---------------------------------+---------------------------------+
| Name        | Ext | Size | Date | Name        | Ext | Size | Date |
| ..          |     |      |      | ..          |     |      |      |
| docs        |     | <DIR>| ...  | photo       | jpg | 2 MB | ...  |
| readme      | md  | 3 KB | ...  | ...                             |
+---------------------------------+---------------------------------+
| 2 files marked, 4.1 MB          | 120 files, 1.2 GB               |
+---------------------------------+---------------------------------+
| F3 View | F4 Edit | F5 Copy | F6 Move | F7 MkDir | F8 Delete      |
+-------------------------------------------------------------------+
```

- Two independent panels, side by side, in one window.
- Columns: **Name | Ext | Size | Date** (small proxy model on top of `QFileSystemModel`).
  Click on a header sorts.
- Path bar above each panel, editable (type a path, Enter jumps there).
- Status line below each panel: number and size of marked files.
- Function key bar at the bottom, every entry clickable. No command line.
- Panel contents refresh automatically when the directory changes.
- Toggle hidden files.
- Key to copy the active panel's path to the other panel, key to swap panels.

### Keyboard (fixed, not configurable)

| Key | Action |
|---|---|
| `Tab` | switch active panel |
| `Enter` | enter directory / open file with default app |
| `Backspace` | parent directory |
| `Insert` | toggle mark on cursor item, move cursor down |
| `Space` | toggle mark on cursor item (cursor stays) |
| `+` / `-` | mark / unmark by pattern (e.g. `*.jpg`) |
| typing letters | quick search: jump to first matching name (`QTreeView.keyboardSearch`) |
| `F3` | view (built-in viewer, see 4.4) |
| `F4` | edit (default app, or `editor` from settings) |
| `F5` | copy marked items to other panel |
| `F6` | move / rename |
| `F7` | new directory |
| `F8` | delete to trash (with short confirmation) |
| `Shift+F8` | delete permanently (strong warning) |
| `Ctrl+1` / `Ctrl+2` | drive menu for left / right panel (Cinnamon grabs `Alt+F1`/`Alt+F2`) |
| `Ctrl+T` | open terminal in current directory |
| `Ctrl+H` (macOS `Cmd+Shift+.`) | toggle hidden files |
| `Ctrl+U` | swap panels |
| `Ctrl+→` / `Ctrl+←` | right / left panel opens the other panel's cursor directory (or its current path) |
| `Ctrl+Q` (macOS `Cmd+Y`) | quick view in other panel |

macOS: Qt maps `Ctrl` to `Cmd` automatically, so all `Ctrl` shortcuts above become `Cmd`
shortcuts, except the two listed explicitly (`Cmd+H` hides the app, `Cmd+Q` quits).
Additionally `Cmd+C`/`Cmd+V` copy between panels, `Cmd+Backspace` delete to trash,
F-keys via `fn`. `Space` marks on both platforms (consistency over Finder habit).

### Marking (Norton Commander semantics)

- Cursor and marking are separate. Moving the cursor keeps the marks.
- Marked items are shown in a highlight colour (yellow/red text), the cursor is a bar.
- Operations act on all marked items; if nothing is marked, on the cursor item.

### Mouse (system file manager semantics)

- Left click: set cursor. `Ctrl`-click (macOS `Cmd`-click): toggle mark. `Shift`-click: mark range.
- Double click: open.
- Right click: context menu (View, Edit, Copy, Move, Rename, Delete, Open with default app).
- `☰` right of each path bar (`F9`): commands that need no selected file (new directory, find, compare, terminal, settings).
- User commands (`F12`): own programs for the marked files, started without a shell (WP84).
- Find duplicate files (`Ctrl+Shift+D`): same size, then same checksum; marked copies go to the trash, one always stays (WP85).
- Drag & drop between panels and to/from other applications.

### 4.4 Viewer (F3)

- Built in: **text** (encoding detection, syntax highlighting), **hex**, **images**, **PDF** (`QtPdf`).
- Text and hex load at most the first **10 MB**, then show "truncated — open with default app".
  `shortcut: no streaming for multi-GB files, upgrade if large logs become a real use case`.
- Images and PDF are loaded completely.
- Display either full window or as **quick view in the other panel**.
- Audio, video and all other formats: open with default app.

### Drive menu (`Ctrl+1` / `Ctrl+2`)

- Opened by key or by a drive button next to each path bar.
- Entries: home directory, `/`, all mounted volumes from `QStorageInfo`
  (Linux `/media/<user>/…` and network mounts, macOS `/Volumes/…`). Unmounted/not ready ones are hidden.
- No bookmarks in v1.

### File operations

Implemented in `fileops.py`, **without any Qt dependency** (testable with plain pytest),
running in a worker thread.

- Copy: loop per file with `shutil.copy2` (keeps timestamps and permissions),
  directories recursively.
- Move on the same filesystem: `os.rename` (instant). Across filesystems: copy, check names and sizes (content too with the setting *Verify copies*), then delete source.
- Symlinks are copied as links, not followed.
- Conflicts: dialog with **Overwrite / Skip / Rename / Cancel**, each with "apply to all".
- One operation at a time, modal progress dialog (bytes + files) with **Cancel**.
  No queue in v1.
- Delete: `QFile.moveToTrash()` by default; permanent delete only via `Shift+F8`.
- Never uses sudo/root. Permission errors are collected; the operation continues with the
  remaining items and shows an error list at the end.

### Terminal

- Linux: `x-terminal-emulator` with working directory set (Debian alternatives).
- macOS: `open -a Terminal <dir>`.

## 5. Explicitly out of scope for v1

Archives as folders (extracting is done by the OS), FTP/SFTP (use OS-mounted shares),
directory sync, multi-rename, search, tabs, bookmarks, copy queue, settings dialog,
configurable key bindings, icon/tile view, `.deb` package, Apple notarization.

Added after this list was written (see `WORKPACKAGES.md` and `WORKPACKAGES.done.md`): bookmarks as favorites (WP23), settings
dialog (WP25), search (WP29), browsing archives (WP36) and packing/unpacking them (WP43), SFTP via
GVFS mounts (WP40, Linux), multi-rename (WP45), tabs (WP70). Planned: directory sync (WP83), copy queue
(WP86). Still out of scope: FTP, configurable key bindings, icon/tile view, `.deb` package, Apple notarization.

## 6. Settings and state

- `QSettings` (platform default location) remembers: both panel paths, window size/position,
  hidden-files toggle, sort column/order per panel.
- One optional setting `editor` (command for F4). Edited by hand, no dialog.

## 7. Logging

- Python `logging` with `RotatingFileHandler`, 5 × 1 MB.
- Linux: `~/.local/state/ncmd/ncmd.log`, macOS: `~/Library/Logs/ncmd/ncmd.log`.
- Logs every file operation (source, target, result) and every error with full message.
- Error dialogs show the full message and the log path.

## 8. Code structure

```
ncmd/
  pyproject.toml        # uv project, entry point `ncmd`, version
  ncmd/
    main.py             # window, layout, key bindings, function key bar, drive menu, terminal
    panel.py            # panel widget: QTreeView + QFileSystemModel + Ext proxy, marking, path bar, status line
    fileops.py          # copy/move/delete/mkdir, conflict callback, progress, cancel — no Qt
    viewer.py           # text/hex/image/PDF viewer, full window and quick view
  tests/
    test_fileops.py
    test_smoke.py       # starts the window with QT_QPA_PLATFORM=offscreen
  packaging/
    ncmd.desktop        # Linux menu entry
    ncmd.spec           # PyInstaller spec for macOS .app
  README.md
  CONCEPT.md
```

## 9. Tests

- `pytest` for `fileops.py`: conflicts (overwrite/skip/rename/all), symlinks, move same
  filesystem vs. cross filesystem, cancel in the middle, missing permissions.
- Smoke test: main window starts offscreen without error.
- UI behaviour: manual checklist in `README.md`.

## 10. Installation

- Linux: `uv tool install .` → command `ncmd`; copy `packaging/ncmd.desktop` to
  `~/.local/share/applications/` for the Cinnamon menu.
- macOS: build `ncmd.app` with PyInstaller **on the Mac** (no cross-build), move to `/Applications`.
  macOS will ask for access to Desktop/Documents/external volumes on first use — expected.

## 11. Versioning

- Local git repository in `ncmd`, branch `main`, one commit per stage or meaningful step,
  no feature branches, no remote.
- Version in `pyproject.toml`, semantic versioning.
- Development environment: plain `python3 -m venv .venv` + `pip install -e ".[dev]"`;
  `uv` only from stage 5 (installation).

## 12. Implementation stages

Broken down into work packages with status in `WORKPACKAGES.md` (open) and `WORKPACKAGES.done.md` (done).

1. **Prototype**: two panels (Name | Ext | Size | Date), `Tab`, `Enter`, `Backspace`, path bar,
   status line, marking (`Insert`, `Space`, mouse, `+`/`-`), quick search, hidden files,
   swap panels, other panel takes path, function key bar visible (F3, F5–F8 disabled).
   Verified by offscreen smoke test, `QTest` key tests, manual checklist. Linux only.
2. **File operations**: `fileops.py` with tests, then F5–F8 with conflict and progress dialogs.
3. **Viewer**: F3 full window and quick view.
4. **Comfort**: drive menu, terminal, `QSettings`, logging.
5. **Delivery**: `.desktop` file, macOS `.app` build, README with manual test checklist.

## 13. Open points

- PySide6 / `QtPdf` on macOS (Apple Silicon) — not verified yet.
