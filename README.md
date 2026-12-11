# ncmd

Two-panel file manager in the spirit of Norton Commander, with a graphical UI (Qt 6),
for Linux (Debian 13) and macOS. Everything the OS already does (open with default app,
trash, terminal, mounts) is delegated to the OS.

Status: **v0.1.0 prototype** — navigation, marking and panel handling. File operations,
viewer and settings follow (see `WORKPACKAGES.md`, design in `CONCEPT.md`).

## Requirements

- Python 3.11+ (Debian 13 ships 3.13)
- PySide6 6.8+ (installed into a local venv, see below)
- Linux/X11: Qt 6 needs `libxcb-cursor0` (`sudo apt install libxcb-cursor0` if missing)

## Setup (development)

Run in the project folder:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Start

```bash
.venv/bin/ncmd [LEFT_DIR] [RIGHT_DIR]
```

Without arguments both panels start in your home directory.

## Keys (v0.1.0)

| Key | Action |
|---|---|
| `Tab` | switch panel |
| `Enter` / double click | open directory, or file with default app |
| `Backspace` | parent directory (cursor lands on the directory you left) |
| arrows, `PgUp`/`PgDn`, `Home`/`End` | move cursor |
| typing letters | quick search: jump to first matching name |
| `Insert` | mark/unmark, cursor moves down |
| `Space` | mark/unmark, cursor stays |
| `Ctrl`+click / `Shift`+click | mark/unmark one / mark range |
| `+` / `-` | mark / unmark files by pattern, e.g. `*.jpg *.png` |
| `F4` | open file with default app |
| `Ctrl+H` (macOS `Cmd+Shift+.`) | show/hide hidden files |
| `Ctrl+U` | swap panel paths |
| `Ctrl+→` / `Ctrl+←` | right / left panel opens the other panel's cursor directory (or its path) |
| path bar | type a path + `Enter` to jump there |

On macOS every `Ctrl` shortcut is `Cmd`. F3 and F5–F8 are shown but not active yet.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Runs offscreen (no window). Covers columns, sorting, navigation, marking, quick search,
panel switching and shortcuts.

## Manual checklist (v0.1.0)

Tick each item on the real desktop:

- [ ] Window opens, two panels, columns Name | Ext | Size | Date, `..` and directories on top
- [ ] Active panel's path bar is highlighted; `Tab` and mouse click switch it
- [ ] `Enter` into a directory, `Backspace` back: cursor is on the directory you left
- [ ] `Enter` / double click on a file opens it with the default app
- [ ] Clicking a column header sorts; directories stay on top in both directions
- [ ] `Insert`, `Space`, `Ctrl`+click, `Shift`+click mark; marked rows are bold and coloured and readable in your theme
- [ ] Status line shows "n marked, size"
- [ ] `+` with `*.txt` marks only text files, `-` unmarks
- [ ] Typing a few letters jumps to the matching file
- [ ] `Ctrl+H` shows/hides dotfiles in both panels
- [ ] `Ctrl+U` swaps, `Ctrl+→` / `Ctrl+←` copies the path to the other panel
- [ ] Path bar: valid path jumps, invalid path shows "Not a directory" and keeps the old path
- [ ] A file created in a terminal appears in the panel within a second or two
- [ ] Large directory (e.g. `/usr/bin`) loads without freezing
- [ ] Directory without permission (e.g. `/root`) shows "Permission denied"
- [ ] `F4` opens a text file in the default editor; F3, F5–F8 are greyed out
