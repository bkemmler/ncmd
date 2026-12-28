# ncmd

Two-panel file manager in the spirit of Norton Commander, with a graphical UI (Qt 6),
for Linux (Debian 13), macOS and Windows 10/11. Everything the OS already does (open with default app,
trash, terminal, mounts) is delegated to the OS.

Status: **v2.2.1** for Linux (install script or AppImage), macOS (Apple Silicon app, unsigned) and Windows (portable folder, unsigned, not yet tested on a real PC) — navigation, marking, panel handling,
copy/move/rename/mkdir/delete, F3 viewer (text, hex, images, PDF), Shift+F4 editor, quick view, drive menu,
favorites, docked and external terminal, settings, log file, Linux install script.
Work packages and status: `WORKPACKAGES.md` (open), `WORKPACKAGES.done.md` (done), design: `CONCEPT.md`.

## Screenshots

All files, names and paths in the pictures are made up.

**Two panels** with tabs, marked files (red) and git status colours (orange changed, green new, grey ignored):

![Main window: a project folder with git colours on the left, a photo folder with three marked files on the right](docs/screenshots/main.png)

**Quick view** (`Ctrl+Q`): the other panel shows the file under the cursor, here a rendered Markdown file:

![Quick view: file list on the left, rendered Markdown file on the right](docs/screenshots/quick-view.png)

**Docked terminal** (`Ctrl+T`), it follows the panel's directory and the panel follows `cd`:

![Docked terminal: file list on the left, shell with git and build output on the right](docs/screenshots/terminal.png)

**Synchronize directories** (`Ctrl+Shift+F2`), nothing changes before *Start*:

![Synchronize directories: preview table with an arrow for each file that will be copied](docs/screenshots/synchronize.png)

**Compare files** (`Shift+F3`):

![Compare files: two versions of a Python file side by side, differences coloured](docs/screenshots/compare.png)

**Find files** (`Ctrl+F`) and **multi-rename** (`Ctrl+M`):

<img src="docs/screenshots/find-files.png" width="49%" alt="Find files: name, text, size and date fields above the list of hits"> <img src="docs/screenshots/multi-rename.png" width="49%" alt="Multi-rename: pattern with a counter and a preview of old and new names">

## Versions

- **2.2.1**: fixes the order of *Find files* hits shown in the panel (*Show in panel*): from the second list on, or after hits were deleted, they could be sorted wrongly. Only the order was wrong, never the names or what `F5`/`F6`/`F8` acted on.
- **2.2.0**: `Ctrl+Shift+F2` (or *Synchronize directories…* in the `☰` menu) makes both panels' directories the same, subfolders included: complete both sides, active panel → other, or mirror. A preview shows every difference and what will happen to it before anything is changed; deleting (mirror only) asks first and goes to the trash. New button `☰` right of each path bar (`F9`): the commands that need no selected file (*New directory*, *Find files*, *Filter*, *Compare directories*, *Synchronize directories*, *Undo*, both terminals, *Settings*) moved there from the context menu, which is now shorter; *Connect to server (SSH)* is only in the drive menu `▾`. All keys stay. `F12` (or *User commands…* in the `☰` menu) starts your own commands with the marked files, without a shell, with or without a window for the output. `Ctrl+Shift+D` (or *Find duplicate files…* in the `☰` menu) lists files with the same content, most wasted space first; the copies you mark go to the trash, and one of each always stays.
- **2.1.0**: *Find files* also filters by size (at least / at most) and by the day of the last change (from / to), and says how many files were too big to be searched for text. New setting *Verify copies* (off by default): every copied file is read back and compared with its source before it replaces the target. `Ctrl+S` keeps a directory's marks, `Ctrl+Shift+S` marks the same files again, e.g. to copy them to a second target.
- **2.0.0**: Linux AppImage (x86_64) attached to the release as `ncmd-linux-v2.0.0-x86_64.AppImage`: one file, no Python or `uv` needed (see *Install (Linux AppImage)*). *Checksum…* in the context menu: SHA-256 (or MD5 / SHA-1 / SHA-512) of a file, checked against a `SHA256SUMS`-style file next to it, the clipboard or a pasted value. `Ctrl+Shift+F5` (or *Create link…* in the context menu) makes a symlink to the cursor item (marks: one each) in the other panel, relative by default. On macOS the menus show `Cmd+…` instead of `Ctrl+…`. Git status colours also in a work tree whose `.git` is a renamed `.sync*` folder. Viewer: Markdown files open rendered, `F5` or *Preview* switches to the source and back. A marked entry under the cursor is light red instead of the plain highlight colour. Hiding the docked terminal with `Ctrl+T` no longer cuts its lines to two characters. Built-in editor: font size with `Ctrl++`/`Ctrl+-`/`Ctrl+0` and `Ctrl`+wheel, kept. `packaging/update-macos.sh` installs or updates the macOS app from the newest release in one step. Untested by hand so far: the AppImage on a fresh system, *Create link*, the macOS `Cmd` labels and the editor font size, plus the 1.9.0/1.10.0 work still marked 🔧 in `WORKPACKAGES.md` (CI tests all of it on Linux, macOS and Windows).
- **1.10.0**: `Ctrl+Z` in a file list (also in the context menu) undoes the last rename, multi-rename or move, after a confirmation that lists what goes back; nothing is ever overwritten. `Ctrl+Enter` types the cursor item's (or the marks') name at the docked terminal's prompt, `Ctrl+Shift+Enter` the full path, quoted and not run. `*` now marks all files, pressed again all files and folders (no longer inverts); `-` unmarks folders too, so `-` `Enter` clears every mark. `+` on an odd type suggests the right pattern: `*.[[]1]` for `x.[1]`, `*` for `report.draft 2`. `Ctrl+Shift+F` (or *Filter* in the context menu) shows only the files matching a pattern until the panel leaves the directory or `Esc`. Inside a git repository the file lists colour changed, new and ignored files (setting *Git status in file lists*). Tabs per panel: `Ctrl+N` new, `Ctrl+W` close, `Ctrl+Tab` / `Ctrl+Shift+Tab` switch, *Open in new tab* in the context menu; each tab keeps its directory, history, cursor, marks and filter, and the tabs come back at the next start. Viewer: `Ctrl++` / `Ctrl+-` / `Ctrl+0` and `Ctrl`+wheel change the font size of text and hex (kept), also with `Cmd++` on German Mac keyboards. macOS build with PySide6 below 6.12. *Connect to server (SSH)* on a non-English Linux desktop: unknown host keys and password logins are recognised again, refused passwords say *Login refused*, umlauts in messages stay readable. *Connect to server (SSH)* on macOS (and Linux without GVFS) with sshfs (FUSE-T or macFUSE); without it the entry says what to install. The overwrite question works by keyboard (`O` / `S` / `R` / `A`, `Tab`), also on macOS. `F2` renames the cursor item in place; the name without its extension is selected, so typing keeps `.txt`. The docked terminal follows the panel: shown again with `Ctrl+T`, it changes to the panel's current directory; and the panel follows a `cd` typed at the shell's prompt. An app killed while full-screen no longer leaves its screen behind; a selection does not survive a screen switch. The status line shows the free space of the panel's drive. *Find files*: *Mark all* marks every hit in the panel, also those in subfolders, for `F5`/`F6`/`F8`; *Show in panel* lists all hits with their paths in the panel until `Backspace`. Path bar: a click on a parent part of the path goes there, right click copies the path. Viewer: `F5` or *Preview* shows Markdown files rendered (kept for the next one). `◀` / `▶` buttons for each panel's directory history (right click or `Alt+↓`: list), the mouse's thumb buttons too. `F5` / `F6` offer the last 10 target directories (`Alt+↓` or the arrow; setting `copy_recent`). Dialogs by keyboard: *Manage favorites* moves entries with `Alt+↑` / `Alt+↓` and *Move to…*, deletes with `Del`; `Shift+F10` / `Menu` key opens the context menu; `↓` goes from the *Find files* fields into the hits; `Enter` in the conflict dialog now skips instead of overwriting. An unexpected error (a bug) now shows a box with the log path instead of seeming to do nothing. *Connect to server* and *Disconnect* run behind a dialog with *Cancel*; a server that stopped answering no longer freezes the drive menu, the status line or the panel, and *Disconnect* releases it. Fixes from the code review: the status line no longer shows *free: ?* (and git colours no longer go missing) when both look at the drive at once; a missing start directory opens home instead of an empty panel; the editor keeps CRLF in UTF-16 files and gives new files normal rights (not owner-only); packing a `.tar.*` skips a file that vanished instead of failing; an undo step is not replaced by a move that moved nothing; *Open with* fills `%f` inside an argument (`--file=%f`). `packaging/release.sh` only releases after green tests on Linux, macOS and Windows. Fixed library versions (`constraints.txt`) for the tests, the macOS and Windows builds and `packaging/install.sh`.
- **1.8.0**: Viewer: `Ctrl+F` / `F7` finds text (`Enter` next, `Shift+Enter` previous). `Ctrl+C` / `Ctrl+V` copy files through the clipboard, also to and from Explorer, Finder and Linux file managers. macOS: `Cmd++` / `Cmd+-` / `Cmd+0` change the font of the file lists and the docked terminal on German and other non-US keyboards too. Windows: `Ctrl+T` / `Ctrl+Shift+T` open a visible terminal window (`cmd.exe` used to start hidden).
- **1.7.0**: Docked terminal: `less`, `vim` and `htop` get their own screen, the shell output is back after quitting them and their pages stay out of the scrollback. Marking: `*` inverts the marks of the files; `+` suggests the cursor file's type, so `+` `Enter` marks all files of that type; `+`/`-` patterns ignore case on Linux too (`*.jpg` also marks `IMG_1.JPG`) and match umlauts in macOS file names. File lists: `Ctrl++` / `Ctrl+-` / `Ctrl+0` and `Ctrl`+wheel change the font size of both lists (7 to 24 pt, kept). macOS: `F3` never starts a program, `Cmd`+letter is no longer typed into the terminal, `Enter` in the Find results opens the file. Windows: `F7`, rename and multi-rename refuse names with `/` (no folder created or moved by accident); browsing into an archive works when `TEMP` is a short `RUNNER~1` style path. Tests run on Linux, macOS and Windows.
- **1.6.0**: Docked terminal: right-click *Copy*/*Paste*, bracketed paste, the cursor no longer covers the end of long commands. Drive menu: shows your own FUSE mounts (gocryptfs, rclone) too; *Unmount* USB sticks, disks, shares and FUSE mounts (Linux). `Shift+F3` compares two files side by side with the differences coloured; `Ctrl+M` renames many items by a pattern (`Urlaub_{n:03}{ext}`, search/replace) with a live preview. Docked terminal scrollback: `Shift+PgUp`/`Shift+PgDn` and the mouse wheel show the last 5000 lines.
- **1.5.0**: *Connect to server (SSH)…* in the drive menu and on right click (Linux): mounts `user@host` via GVFS, key or password login, recent addresses, *Disconnect*. The built-in editor saves safely (temporary file, then swapped in; rights and links stay); the copy/move progress dialog appears after 0.5 s instead of 4 s; *Find files* text search ignores case for umlauts too. `Shift+F5` packs into `.zip`/`.tar.*`, `Shift+F9` unpacks (never overwrites); `Alt+Enter` properties with rights (chmod, also recursive; Windows read-only/hidden).
- **1.4.0**: the viewer shows YAML files (`.yml`, `.yaml`) again; `F3` on a directory or `..` goes into it like `Enter`; docked terminal: font size (`Ctrl++`/`Ctrl+-`/`Ctrl+0`, `Ctrl`+wheel, kept), mouse selection, `Ctrl+Shift+C` copy, middle-click paste; `Shift+F4` built-in editor (keeps encoding and line ends, find).
- **1.3.0**: macOS app (Apple Silicon, unsigned) attached to the release as `ncmd-macos-v1.3.0.zip`; `Shift+Enter` opens with a chosen application; zoom for images and PDFs in the viewer; `Enter` on a zip / tar archive browses it like a directory; Windows build (portable folder, unsigned; preview, not yet tested on a real PC) attached as `ncmd-windows-v1.3.0.zip`; macOS install: re-sign the downloaded app locally (see *Install (macOS)*).
- **1.2.0**: About window at start can be turned off in the settings, `Ctrl+Shift+C` copies paths, `Alt+←`/`Alt+→` directory history, marked directories count in the size sum of the status line, `Shift+F2` compares directories, `Ctrl+F` finds files.
- **1.1.0**: `F1` key help, About window, `Ctrl+.` toggles hidden files.
- **1.0.0**: first release (Linux). Install with `packaging/install.sh`.
- **0.1.0**: prototype (panels, navigation, marking).

The version is set once in `pyproject.toml`; ncmd writes it to the log at every start
(`ncmd 1.3.0 started (Python …, Qt …, linux)`), so include that line when reporting a problem.

## Requirements

- Python 3.12+ (Debian 13 ships 3.13)
- PySide6 6.8+, Pygments 2.15+ and pyte 0.8+ (installed into a local venv, see below)
- Linux/X11: Qt 6 needs `libxcb-cursor0` (`sudo apt install libxcb-cursor0` if missing)

## Install (Linux AppImage)

One file, no Python or `uv` needed: x86_64 Linux with glibc 2.35 or newer (Debian 12/13, Mint 21+,
Ubuntu 22.04+). Download `ncmd-linux-vX.Y.Z-x86_64.AppImage` from the
[releases page](https://github.com/bkemmler/ncmd/releases), make it executable and start it
(or in the file manager: *Properties* → *Permissions* → *Allow executing*, then double click):

```bash
chmod +x ncmd-linux-v*-x86_64.AppImage
```

```bash
./ncmd-linux-v*-x86_64.AppImage
```

- **Menu entry:** the AppImage adds none by itself. [Gear Lever](https://flathub.org/apps/it.mijorus.gearlever)
  or [AppImageLauncher](https://github.com/TheAssassin/AppImageLauncher) move it to a fixed place and add one.
- **Update:** download the new AppImage and replace the old one; settings, favorites and log stay
  (`~/.config/ncmd`, `~/.local/share/ncmd`).
- **FUSE:** the AppImage needs no `libfuse2`, only `fusermount` (part of every desktop install).
  Without FUSE (containers) start it with `--appimage-extract-and-run`.
- **Look:** ncmd brings its own Qt, so dialogs and controls may look plainer (Qt's *Fusion* style) than with
  `packaging/install.sh`, which uses the system's style. Started from a terminal on a newer system, it may
  print harmless warnings from its bundled GTK (`xapp-gtk3-module`, `libgvfscommon.so: undefined symbol`);
  ncmd uses the system's `gio` program, not that module.
- **System tools:** GVFS (`gio`, SSH connect), the terminal, *Open with* and `git` come from your system as usual;
  ncmd starts them with the system's library path, not its own.

**Build**: GitHub builds it (`.github/workflows/linux.yml`, `ubuntu-22.04` runner for the oldest glibc, PyInstaller
with `packaging/ncmd-linux.spec`, versions from `constraints.txt`, `packaging/AppRun` as the entry, appimagetool and
the AppImage runtime in fixed versions checked by SHA-256). Publishing a release with `packaging/release.sh` starts
it and attaches the AppImage after a few minutes. It checks that `libxcb-cursor` is bundled and runs a smoke test
(the AppImage starts on X11 under Xvfb, logs its version and keeps running). To build without a release: GitHub →
*Actions* → *linux* → *Run workflow*; the AppImage is then under the run's *Artifacts*.

## Install (Linux)

Installs ncmd for your user only (no root): the command `ncmd` in `~/.local/bin` and a
menu entry (Cinnamon: *System Tools*, or search "ncmd"). Needs [uv](https://docs.astral.sh/uv/getting-started/installation/).
Run in the project folder:

```bash
packaging/install.sh
```

Run it again to update after changing or pulling the code. To remove program and menu entry
(settings, favorites and log in `~/.config/ncmd` and `~/.local/share/ncmd` are kept):

```bash
packaging/install.sh --uninstall
```

The script runs `uv tool install --force --reinstall --constraints constraints.txt .` (the
versions the CI tested, see *Fixed versions*) and copies `packaging/ncmd.desktop`
to `~/.local/share/applications/` with the absolute path to `ncmd`, so the menu entry works
even before `~/.local/bin` is on your PATH (it usually is after the next login). It warns if
`libxcb-cursor0` is missing. The icon is the theme's `system-file-manager` icon.

## Install (macOS)

Apple Silicon Macs, macOS 12 or newer. Download `ncmd-macos-vX.Y.Z.zip` from the
[releases page](https://github.com/bkemmler/ncmd/releases) and unzip it (double click).
The app is not signed by Apple. Recent macOS versions (seen on macOS 27) hold the downloaded
app before it starts: no window, no output, the process sits at 0 % CPU. Signing it again on
your own Mac fixes that. In Terminal, in the folder with the unzipped app:

```bash
mkdir -p ~/Applications
```

```bash
ditto ncmd.app ~/Applications/ncmd.app
```

```bash
xattr -dr com.apple.quarantine ~/Applications/ncmd.app
```

```bash
codesign --force --deep -s - ~/Applications/ncmd.app
```

```bash
open ~/Applications/ncmd.app
```

Sign it in `~/Applications`: Terminal may not change apps in `/Applications` ("Write
permissions error"). After the first start ncmd is in Spotlight and Launchpad; to keep it in the
Dock, right click its Dock icon → *Options* → *Keep in Dock*. You can drag the signed app to
*Applications* in Finder afterwards; the signature stays. Do not keep an unsigned copy there,
or Spotlight may start that one.

If `open` says *Launch failed* (`Launchd job spawn failed`) and starting
`~/Applications/ncmd.app/Contents/MacOS/ncmd` directly says `permission denied`, the program file
lost its execute right. Setting it again needed local admin rights (seen on 1.8.0), then sign again:

```bash
sudo chmod +x ~/Applications/ncmd.app/Contents/MacOS/ncmd
```

```bash
sudo codesign --force --deep -s - ~/Applications/ncmd.app
```

`codesign --verify --deep --strict` may report `QtVirtualKeyboardQml.framework` as invalid (1.8.0,
built with PySide6 6.12); ncmd does not use it and starts anyway. Later builds use PySide6 below 6.12.

macOS asks for access to Desktop, Documents, Downloads and external volumes the first time
ncmd opens them — expected. Apps started from the Dock do not see the `PATH` of your shell:
give the F4 editor with its full path (e.g. `/opt/homebrew/bin/code`) in the settings.
To update, replace `ncmd.app` and sign the new one as above; settings and favorites stay.
`packaging/update-macos.sh` does all of this in one go (also for the first install): it downloads
the newest `ncmd-macos-v*.zip` from the releases page (or takes a zip you name, e.g. a workflow
artifact), shows the installed and the new version, puts the app into `~/Applications`, removes the
quarantine flag, sets the execute right, signs it and starts it. Quit ncmd first. If a step fails,
the old app is put back. Copy the script to the Mac (or download it from the repository), then:

```bash
bash update-macos.sh
```

**Build**: GitHub builds the app (`.github/workflows/macos.yml`, `macos-latest` runner, Apple Silicon, PyInstaller
with `packaging/ncmd.spec`, versions from `constraints.txt` (PySide6 below 6.12), icon rendered from the About logo by `packaging/make_icon.py`).
Publishing a release with `packaging/release.sh` starts it; after about 10 minutes the zip is
attached to the release page. It also runs the tests on macOS (informative, they do not stop
the build) and a smoke test (the app must start, log its version and keep running).
To build without a release: GitHub → *Actions* → *macos* → *Run workflow*; the zip is then
under the run's *Artifacts*.

## Install (Windows)

Windows 10/11, 64 bit, no installation and no admin rights. Download `ncmd-windows-vX.Y.Z.zip`
from the [releases page](https://github.com/bkemmler/ncmd/releases), unzip it anywhere in your
profile (e.g. `C:\Users\you\Apps`) and start `ncmd\ncmd.exe`. The exe is not signed, so
SmartScreen shows "Windows protected your PC" on the first start: *More info* → *Run anyway*.
Company PCs with AppLocker/WDAC may block unsigned programs from the user profile entirely —
then ask your IT. To update, replace the `ncmd` folder; settings stay.

Settings and favorites are in `%APPDATA%\ncmd` (`ncmd.ini`, `favorites.json`, `commands.json`), the log in
`%LOCALAPPDATA%\ncmd`. **Portable** (USB stick): put an `ncmd.ini` (may be empty) next to
`ncmd.exe`; ncmd then keeps settings and favorites there (the log stays in `%LOCALAPPDATA%`).

Differences on Windows:
- Drive menu: Home and every drive letter (local disks, USB sticks, mapped network drives; card
  readers without a card are left out). No `/` entry.
- Trash: `F8` moves to the Recycle Bin; *Trash (browse)* is not offered (the Recycle Bin is not a
  normal folder), *Open trash in file manager* opens it in Explorer.
- `Ctrl+T` (docked terminal) needs a pty, which Windows lacks: it opens the external terminal
  instead. `Ctrl+Shift+T`: Windows Terminal (`wt.exe`) if installed, else `cmd.exe`, in the
  panel's directory.
- `Shift+Enter` (*Open with…*) shows Windows' own "How do you want to open this file?" dialog.
- `F3` never starts programs: `.exe`, `.dll`, `.msi`, `.lnk`, `.jar` and any file starting with
  the `MZ` program header are shown in hex.
- `F4` editor with spaces in the path: put it in double quotes,
  `"C:\Program Files\Notepad++\notepad++.exe" -multiInst` (*Browse…* does that for you).
- Junctions (`Application Data`, `My Documents` … in your profile) are treated like links:
  size sums, copy, move and search do not descend into them. Copying a link or junction needs
  Windows developer mode (else that item is listed as an error, the rest is copied).
- Overwriting a read-only or open file fails with "access denied" in the error list; the rest
  continues.

**Build**: GitHub builds the folder (`.github/workflows/windows.yml`, `windows-latest` runner,
PyInstaller `--onedir` with `packaging/ncmd-windows.spec`, icon from the About logo), like the
macOS app: on every published release (zip attached after about 10 minutes) or by hand via
*Actions* → *windows* → *Run workflow*. It runs the tests on Windows (informative) and a smoke
test (starts, logs its version, keeps running).

## Setup (development)

Run in the project folder:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]" -c constraints.txt
```

### Fixed versions

`constraints.txt` holds the exact versions of PySide6, Pygments, pyte, pytest, PyInstaller and
Pillow. The CI (`tests.yml`), the builds (`macos.yml`, `windows.yml`, `linux.yml`) and `packaging/install.sh`
install with it, so a new PySide6 on PyPI cannot break a build or a user's install overnight.
`pyproject.toml` keeps only lower bounds for people who run `pip install` themselves.
PySide6 stays below 6.12 (the macOS app bundle fails `codesign --verify --strict` with 6.12).

To raise a version: change the line in `constraints.txt`, run
`.venv/bin/pip install -e ".[dev]" -c constraints.txt` and the tests, commit that file alone
("Raise PySide6 to 6.x.y") and push; the release workflows build with it from the next release on.
The Linux CI step for the Qt system libraries retries a broken package mirror (`Acquire::Retries=3`,
a second try after 30 s) instead of failing the run.

## Push to GitHub

```bash
packaging/gitpush.sh            # current branch
packaging/gitpush.sh --tags     # also tags, e.g. v1.0.0
```

Pushes only after these checks, otherwise it stops with an `ERROR:` line and pushes nothing:
all tracked changes are committed; `origin` has no commits you lack (else it tells you to
pull); none of the files to be pushed is customer data or a secret (`*.xlsx`, `*.zip`,
`*.bak`, `output/`, `sessions/`, `.env`, `*.pem`, `*.key`, `id_rsa`/`id_ed25519`, or any
file containing a private key, whatever its name). Shows the commits it pushes.
Needs the remote `origin` over HTTPS and a GitHub login for git, once:
`gh auth login --scopes workflow` then `gh auth setup-git` (the `workflow` scope lets you push
changes under `.github/workflows/`; an SSH remote with a key known to GitHub works too).

## Release

1. Set the new version in `pyproject.toml` (`version = "1.1.0"`) and add a line
   `- **1.1.0**: what changed` at the top of the *Versions* list above. Commit both.
2. Push (`packaging/gitpush.sh`) and wait until the *tests* run of that commit on GitHub is
   green on Linux, macOS and Windows (`gh run watch`). A job that failed for no reason of
   ncmd (mirror, no runner): `gh run rerun <id> --failed`.
3. Smoke check on each system you can reach (about 5 minutes, see below).
4. Run:

   ```bash
   packaging/release.sh
   ```

It refuses unless you are on `main` with nothing uncommitted, the tag `v1.1.0` does not
exist yet, the version is above the last release tag and the README line is there. It also
refuses, and says why, unless the newest *tests* run of this commit succeeded on all three
systems (still running: wait; failed or cancelled: the `gh run rerun` command; no run: push
first; `gh` missing or not logged in), and while `WORKPACKAGES.md` has 🔧 rows (code not
tested by you) unless the version line says *untested*. `packaging/release.sh --force`
overrides these two checks and prints what it overrides. Then it runs the tests (stops if one fails),
creates the annotated tag `v1.1.0` with the README line as message, pushes branch and tag
with `packaging/gitpush.sh --tags` (same checks; a failed push removes the local tag again)
and creates the GitHub release page with `gh` (`sudo apt install gh`, once `gh auth login`).
GitHub attaches the source code as zip/tar.gz. If `gh` fails, the tag is already on GitHub
and the script prints the link to create the release page in the browser.

### Smoke check before a release

The full *Manual checklist* below is for new features; this short one catches a broken build.
On each system, with the version to release:

1. Start ncmd: both panels show, the status line shows the free space.
2. Navigate: `Enter` into a folder, `Backspace` / `..` back, the drive menu (`Ctrl+1`) opens.
3. `F3` on a text file shows it, `Esc` closes.
4. `F5` copies a file to the other panel, `F6` renames / moves it back.
5. `F7` creates a folder, `F8` deletes it (to the trash).
6. *Find files* (`Ctrl+F`, macOS `Cmd+F`) finds a file by name.
7. `Shift+F5` packs a file into a zip, `Shift+F9` unpacks it.
8. The settings dialog (`Ctrl+,`, macOS `Cmd+,`) opens and closes with `Esc`.
9. Quit and start again: the panels open in the same folders.
10. `ncmd.log` (see *Log* below) has no new `ERROR` and no *Unexpected error* box showed.

- **Linux AppImage:** the AppImage from the release starts by double click on Mint (Cinnamon); `F4` opens your editor.
- **macOS:** the app from the release zip starts from the Finder (right click → *Open* the first time).
- **Windows:** `ncmd.exe` from the portable folder starts; `F3` on a file with umlauts in the name works.

## Start

```bash
.venv/bin/ncmd [LEFT_DIR] [RIGHT_DIR]
```

Without arguments the panels start where they were when ncmd was last closed (home
directory on the first start, or if that directory is gone). Directories given on the
command line win.

At start the **About NiceCMD** window (logo, version, Python/Qt versions) shows for 5
seconds and closes itself; it does not take the keyboard, so you can start typing in the
panels at once. *Close* or `Esc` closes it earlier. It is also in the settings dialog
(*About NiceCMD…*), where you can also turn the start window off. The command, window
title and menu entry stay `ncmd`.

## Settings

**Settings dialog**: `Ctrl+,` (macOS `Cmd+,`) or `☰` (`F9`) → *Settings…*:

- **F4 editor command**, e.g. `gnome-text-editor` or `code -n` (*Browse…* picks a program);
  empty = default app.
- **Start directory** per panel (absolute path, *Browse…*); empty = where the panel was
  when ncmd was last closed, with all its tabs. Directories given on the command line still win;
  either way the panel then starts with just that one tab. A start or command-line directory that
  does not exist (unplugged stick, typo) opens the home directory instead (logged).
- **Show hidden files**.
- **Show About NiceCMD at start** (default on).
- **Git status in file lists** (default on): see *Git status* under Keys.
- **Verify copies** (default off): read every copied file back and compare it, see *Verify copies* under Keys.
- *About NiceCMD…* opens the About window.

Input is checked while you type: the editor command must exist (in `PATH`, or an
executable file), quotes must be balanced, start directories must exist and be readable.
The problem is shown in red under the field and *OK* stays disabled until it is fixed.
*Cancel* changes nothing. Editor, hidden files, git status and verify apply at once, start directories at the
next start.

Everything is stored in an INI file, saved when the window closes and loaded at start:
Linux `~/.config/ncmd/ncmd.ini`, macOS `~/Library/Preferences/ncmd/ncmd.ini`
(Qt's per-user config location). The file can be edited by hand; values that fail the
checks above (or a sort column/order out of range) are reset to the default at start,
named in the status line and written to the log.

| Key | Meaning |
|---|---|
| `left/path`, `right/path` | panel directories when ncmd was closed (last used) |
| `left/tabs`, `left/tab` (same for `right`) | the panel's tabs (directories in order) and the active one (0 = first) when ncmd was closed; restored at start unless a start directory or command-line directory is given, tabs whose directory is gone are left out (logged) |
| `left/start`, `right/start` | fixed start directory (dialog); missing = last used |
| `left/sort_column`, `left/sort_order` (same for `right`) | sort column (0 Name, 1 Ext, 2 Size, 3 Date) and order (0 ascending, 1 descending) |
| `show_hidden` | hidden files shown (`Ctrl+.` / `Ctrl+H`) |
| `about_at_start` | `false`: no About window at start (dialog); missing = `true` |
| `git_status` | `false`: no git colours in the file lists (dialog); missing = `true` |
| `verify_copy` | `true`: copied files are read back and compared with the source (dialog); missing = `false` |
| `list_font_size` | font size of both file lists in points, 7 to 24 (`Ctrl++`/`Ctrl+-` in a list); path bar and status line keep the system size; missing = system size |
| `terminal_font_size` | docked terminal font size in points, 6 to 40 (`Ctrl++`/`Ctrl+-` there); missing = system monospace size |
| `editor_font_size` | built-in editor font size in points, 6 to 40 (`Ctrl++`/`Ctrl+-` there); missing = system monospace size |
| `viewer_font_size` | viewer text and hex font size in points, 6 to 40 (`Ctrl++`/`Ctrl+-` there); missing = system monospace size |
| `viewer_markdown_preview` | `true`: Markdown files open rendered in the viewer, `false`: as source (`F5` / *Preview* switches and saves it); default `true` |
| `ssh_recent` | last 10 addresses that connected (*Connect to server*), newest first; never passwords |
| `copy_recent` | last 10 target directories of `F5` / `F6`, newest first, offered below the other panel in their dialog (not checked when shown, so a dead network mount cannot freeze it; folders inside opened archives are left out); delete the line to clear it |
| `geometry` | window size and position |
| `editor` | command for `F4`, e.g. `editor=gnome-text-editor` or `editor=code -n`; the file path is appended. Empty or missing: the default app. |

## Log

Every file operation (copy, move, rename, mkdir, trash, permanent delete: source, target,
result), every overwrite/skip/rename decision and every error is written to
`ncmd.log`: Linux `~/.local/share/ncmd/`, macOS `~/Library/Application Support/ncmd/`,
Windows `%LOCALAPPDATA%\ncmd\` (also with a portable `ncmd.ini`).
At 1 MB it rotates (`ncmd.log.1` … `ncmd.log.4`, so at most 5 MB). Error dialogs show the
log path. If the log cannot be written, ncmd still runs and says so once on the terminal.

**Unexpected errors** (a bug in ncmd) are logged with their trace and show a box *Unexpected
error* with the error, "ncmd keeps running, the action may not have finished" and the log path
(`Enter` or `Esc` closes it). The same error at the same place shows its box only once per run
(a repeating error only fills the log), and never two boxes at once. Errors in background threads
(directory sizes, properties) only go to the log. Please send the log lines when you see this box.

## Keys

`F1` in ncmd shows this table too.

| Key | Action |
|---|---|
| `F1` | this key overview (`Esc` closes it) |
| `Tab` | switch panel |
| `Enter` / double click | open directory, archive (zip / tar, browse a temporary copy), or file with default app |
| `Shift+Enter` | open with…: choose the application (last choices for this file type on top) |
| `Backspace` | parent directory (cursor lands on the directory you left) |
| `Alt+←` / `Alt+→` (macOS `Cmd+[` / `Cmd+]`) | back / forward through the directories this panel showed, like a browser (cursor where it was; 50 steps, not kept after closing; vanished directories are skipped); also the `◀` / `▶` buttons (right click: list) and the mouse's thumb buttons |
| `Alt+↓` | list of this panel's history (back, then forward) to jump several steps, like the right click on `◀` / `▶` |
| `Ctrl+N` (macOS `Cmd+N`) | new tab in this panel: same directory and cursor, own empty history |
| `Ctrl+W` (macOS `Cmd+W`) | close this tab (the last one stays) |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` (macOS: the `Ctrl` key) | next / previous tab of this panel (round) |
| `Shift+F10` / `Menu` key | context menu of the cursor item (as with the right click) |
| `F9` | menu of the commands that need no selected file (also the `☰` button right of each path bar) |
| `F12` | menu of your own commands: `1`–`9` start the first nine, *Manage…* adds and changes them |
| arrows, `PgUp`/`PgDn`, `Home`/`End` | move cursor |
| typing letters | quick search: jump to first matching name |
| `Insert` | mark/unmark, cursor moves down |
| `Space` | mark/unmark, cursor stays |
| `Ctrl`+click / `Shift`+click | mark/unmark one / mark range |
| `Shift`+`↑`/`↓`/`PgUp`/`PgDn`/`Home`/`End` | mark from where you started to the cursor; going back unmarks again, earlier marks stay |
| `+` / `-` | mark files / unmark files and folders by pattern (case ignored), e.g. `*.jpg *.png` (`+` suggests the cursor file's type: `Enter` marks all of them; `-` `Enter` unmarks everything) |
| `*` | mark all files; pressed again all files and folders, then all files again |
| `Ctrl+S` / `Ctrl+Shift+S` (macOS `Cmd`) | keep this directory's marks / mark the kept ones again, e.g. after `F5` (until ncmd closes) |
| `Ctrl++` / `Ctrl+-` / `Ctrl+0` in a list, `Ctrl`+wheel (macOS `Cmd`) | font of both file lists bigger / smaller / system size, 7 to 24 pt (kept) |
| `F3` | view file in ncmd's viewer window (`Esc`, `F3` or `F10` closes it); on a directory or `..` like `Enter` |
| `Ctrl+Q` (macOS `Cmd+Y`) | quick view on/off: the other panel shows the file under the cursor; `Tab` moves into the view (to scroll) and back |
| `F4` | edit file: the `editor` setting, else the default app |
| `Shift+F4` | built-in editor: asks for the file (prefilled: cursor file; a new name creates it) |
| `F5` | copy to a directory (prefilled: other panel, `Alt+↓` lists the last 10 targets of `F5`/`F6`; relative paths are relative to the active panel) |
| `F2` | rename the cursor item in place (name without extension selected); with several marks multi-rename |
| `F6` | move to a directory; for a single item a plain name renames it in place |
| `Ctrl+M` (macOS `Cmd+M`) | multi-rename the marked items by a pattern (`{name}`, `{ext}`, `{n:03}`, search/replace) with a preview |
| `Ctrl+Z` (macOS `Cmd+Z`) | in a file list: undo the last rename, multi-rename or move (one step, after a confirmation) |
| `F7` | create directory |
| `F8` / `Del` | move to trash (short confirmation) |
| `Shift+F8` / `Shift+Del` | delete permanently, bypassing the trash (strong warning, default *No*) |
| `Shift+F5` | pack the marked items (else the cursor item) into a new `.zip`, `.tar.gz`, `.tar.xz`, `.tar.bz2` or `.tar` (prefilled: other panel) |
| `Ctrl+Shift+F5` (macOS `Cmd+Shift+F5`) | create a symlink to the cursor item (marks: one each) in the other panel's directory, relative by default; an existing name is never replaced |
| `Shift+F9` | unpack the marked archives (else the cursor one) into a directory (prefilled: other panel); never overwrites |
| `Alt+Enter` (macOS `Cmd+I`) | properties: size, dates, owner; change the rights (Windows: read-only, hidden) |
| `Ctrl+.` or `Ctrl+H` (macOS `Cmd+Shift+.`) | show/hide hidden files |
| `Ctrl+U` | swap panel paths |
| `Ctrl+Shift+C` (macOS `Cmd+Shift+C`) | copy the full paths of the marked items (else the item under the cursor) to the clipboard, one per line |
| `Ctrl+C` (macOS `Cmd+C`) | copy the marked items (else the item under the cursor) as files to the clipboard, to paste in Explorer, Finder, a Linux file manager or the other panel |
| `Ctrl+V` (macOS `Cmd+V`) | copy the files on the clipboard into this directory (a cut in another app is copied too, the originals stay); into the same directory: a copy with a new name |
| `Shift+F2` | compare directories: mark in both panels what is only on that side or newer there |
| `Ctrl+Shift+F2` (macOS `Cmd+Shift+F2`) | synchronize both panels' directories with their subfolders: preview first (`Space` changes a row, `Shift+F3` compares, `Enter` starts, `Esc` cancels) |
| `Shift+F3` | compare files side by side: two marked files, else the cursor file with the one of the same name (else the cursor file) in the other panel |
| `Ctrl+F` (macOS `Cmd+F`) | find files below the current directory (name patterns, optional text inside, size, date) |
| `Ctrl+Shift+D` (macOS `Cmd+Shift+D`) | find duplicate files below the current directory: `Space` marks copies, `Enter` shows one in the panel, `F8` moves the marked ones to the trash |
| `Ctrl+Shift+F` (macOS `Cmd+Shift+F`) | filter the panel: show only files matching the patterns (folders stay); empty input or `Esc` in the list shows all |
| `Ctrl+,` (macOS `Cmd+,`) | settings dialog |
| `Ctrl+T` (macOS `Cmd+T`) | docked terminal on/off: a shell in the active panel's directory takes the place of the other panel (see below) |
| `Ctrl+Enter` (macOS `Cmd+Enter`) | name of the marks (else the cursor item) to the docked terminal's prompt, quoted; nothing runs |
| `Ctrl+Shift+Enter` (macOS `Cmd+Shift+Enter`) | the same with full paths (on `..`: the current directory) |
| `Ctrl+Shift+T` (macOS `Cmd+Shift+T`) | open an external terminal window in the active panel's directory (Linux: `x-terminal-emulator`, i.e. the terminal chosen via Debian alternatives; macOS: Terminal.app) |
| `Ctrl+1` / `Ctrl+2` (macOS `Cmd`) | drive menu for the left / right panel (also the `▾` button left of each path bar) |
| `Ctrl+D` (macOS `Cmd+D`) | add the active panel's directory to the favorites |
| `Ctrl+→` / `Ctrl+←` | right / left panel opens the other panel's cursor directory (or its path) |
| path bar | type a path + `Enter` to jump there; click a parent part of the path to go there, right click: *Copy path* |

On macOS every `Ctrl` shortcut is `Cmd`.

Marked entries are red and bold; under the cursor a marked entry is light red, so the highlight does not hide
the mark.

The status line shows "N marked, size" for the marked items. Marked directories are measured in
the background (contents included, symlinks not followed, unreadable parts skipped); "…" after the
size means the measuring is still running. Sizes are measured again after all marks are removed.
Without marks it shows the number of items and the free space of the panel's drive ("12 items · 48.3 GB
free"; left out when the system does not report it, and inside archives).

*Compare directories* (`Shift+F2`, also in the `☰` menu) replaces the marks in both panels:
a file is marked if the other panel has no entry of that name, if it is newer than the other side's
file (more than 2 s, the time step of FAT/USB sticks), or if both have the same time but different
sizes (then on both sides, you decide). Only the shown level is compared; a directory is marked only
when it is missing on the other side; hidden files only when they are shown. The status line says
"N newer/only here", then `F5` copies exactly those. Not while a panel shows *Find files* results
(the marks would land on files the list does not show): `Backspace` first.

*Synchronize directories* (`Ctrl+Shift+F2`, also in the `☰` menu) compares both panels' directories
with all subfolders and shows the differences; nothing is changed before *Start*. Equal files are not listed.

| | Complete both sides (default) | Active panel → other | Mirror |
|---|---|---|---|
| missing on one side | copied there | copied to the other panel | copied to the other panel |
| newer in the active panel | replaces the older one | replaces the older one | replaces the older one |
| newer in the other panel | replaces the older one | skipped, "newer there", can be changed | replaced, counted as "newer there" |
| same time, but different | skipped, can be changed | the active panel wins | the active panel wins |
| only in the other panel | copied to the active panel | stays, counted as "only there" | moved to the trash |

- *Different* means another size or a time more than 2 s apart. With *Compare content* files of the same
  size are read and compared; equal content with another time then counts as equal.
- `Space`, a click on the action or *Change* switches a row between its possible actions, also for several
  selected rows. `Shift+F3` or *Compare* shows both files side by side. `Enter` starts, `Esc` cancels.
  Another mode or option builds the list again; changes made by hand are lost then.
- A folder missing on one side is one row. *Exclude* takes names or patterns of files and folders at every
  level (`node_modules *.tmp "My Backup"`: names with a space in double quotes, case ignored) and is kept
  for the next time. Excluded files, and hidden ones with *Hidden files* off (leading dot, on Windows also
  the *Hidden* attribute, on either side), are neither copied nor deleted. Never touched: trash and system
  folders of a drive (`.Trash`, `.Trash-*`, `$RECYCLE.BIN`, `System Volume Information`, `lost+found`, …) and unfinished copies.
- Can only be skipped, with the reason in the last column: folders that cannot be read, a file against
  a folder, and names that differ only in case or in how an umlaut is stored. Links are compared
  and copied as links, never followed.
- Too little free space (counted together when both sides are on one drive) is shown in red; you can start anyway.
- Before each action both sides are checked again: what changed since the preview is skipped and listed.
  *Mirror* asks before it starts (default *No*), copies first and deletes last; after an error or *Cancel*
  while copying nothing is deleted. Deleted files go to the trash; where there is none, the file stays and is listed.
- Replaced files are not kept, and `Ctrl+Z` does not undo a synchronization.
- **Limit:** ncmd does not remember earlier runs. With *Complete both sides* a file you deleted on
  one side comes back from the other.
- Marks and the panel filter have no effect here. Refused when both panels show the same directory or one lies
  inside the other, in *Find files* results and inside opened archives.

*Find duplicate files* (`Ctrl+Shift+D`, also in the `☰` menu) searches the active panel's directory with all
subfolders, with *Also the other panel* both, for files with the same content (same size, then same SHA-256).
The groups are listed by wasted space; nothing is marked at first.

- *Smallest size* is 1 MB at first (empty: all but empty files). *Hidden files* and *Exclude* work as in
  *Synchronize directories*; *Exclude* has its own list here, also kept for the next time.
- `Space` or a click on the box marks, also several selected files; *Mark all but the oldest* marks in every group.
  The last copy of a group cannot be marked. `F8` moves the marked files to the trash after a question; where there
  is no trash, the file stays and is listed.
- `Enter` or a double click shows the file in the panel; the window stays open beside it.
- `Esc` or *Stop* ends a running search and lists what was compared so far (biggest files first); otherwise `Esc` closes.
- One file with several names is no duplicate: hard links, links (never followed), a folder shown in both panels.
- Before each deletion the file and an unmarked copy are checked again (size and time): what changed
  since the search is kept and listed. `Ctrl+Z` does not undo it; restore from the trash.
- Not inside opened archives.

*User commands* (`F12`, also in the `☰` menu) is a menu of your own programs; `1`–`9` start the first nine.
*Manage…* adds, changes (`F2`), deletes (`Del`) and sorts them (`Alt+↑` / `Alt+↓`). They run in the active
panel's directory, ncmd does not wait for them. Placeholders in the command:

| | |
|---|---|
| `%f` | file or folder under the cursor |
| `%F` | the marked ones, else the one under the cursor |
| `%d` / `%D` | this panel's / the other panel's directory |
| `%%` | a percent sign |

- All are full paths, and each file stays one argument, whatever its name contains: `gimp %F`. An argument with
  `%F` in it is repeated for each file (`--add=%F`). Without a placeholder no file is handed over.
- There is no shell. For `*`, `|` or `>` start one yourself and pass the files behind the script, never inside it:
  `sh -c 'wc -l "$@" | sort -n' sh %F`.
- *Show output in a window*: output while the command runs, *Stop* ends it with its child processes. Closing the
  window asks first; closing ncmd stops the command. Without the option you hear nothing unless the command fails
  (exit code not 0), then its output is shown; it goes on when ncmd closes. The last 10,000 lines are kept.
- Windows: a `.bat` or `.cmd` file does not start with an argument that contains `& | < > ^ % " !`, because
  Windows would run parts of such a file name as a command.
- Inside an opened archive the command gets the temporary copy: changes never reach the archive.
- Stored in `commands.json` next to `ncmd.ini`; an unreadable file is kept as `commands.json.bak`.

*Compare files* (`Shift+F3`, also in the context menu) compares two marked files of the active
panel, else the cursor file with the file of the same name in the other panel, else with the other
panel's cursor file. Identical files only give "identical" in the status line, binary files "differ"
with both sizes. Text files open a window with both sides next to each other, scrolling together:
changed lines yellow, lines only on the left red, only on the right green, the gap on the other side
grey. `Alt+↓` / `Alt+↑` jump to the next / previous difference, `Esc` or `F10` closes. Encodings are
detected like in the viewer (up to 10 MB); "No differences in the text" means only the line ends or
the encoding differ.

*Multi-rename* (`Ctrl+M`, also in the context menu) renames the marked items (else the cursor item)
by a pattern: `{name}` is the name without extension, `{ext}` the extension with its dot (folders
have none), `{n}` a counter (start value settable), `{n:03}` the counter with three digits. Example:
`Urlaub_{n:03}{ext}` gives `Urlaub_001.jpg`, `Urlaub_002.jpg`, … in the panel's sort order by name.
*Search* / *Replace with* then replace plain text in the new name. The table shows old → new while
you type; an invalid name, the same new name twice, or a name taken by a file that is not renamed
away is shown in red and *OK* stays off, so nothing changes. Swapping names (`a` ↔ `b`) works,
because the items are first moved to temporary names. Errors (e.g. no permission) are listed at the
end; an item that fails keeps its old name.

*Undo* (`Ctrl+Z` in a file list, also in the `☰` menu: "Undo: rename 'a' → 'b'", "Undo: move 3
items") puts the last `F2` rename, multi-rename, `F6` move or move by drag and drop back. It is one
step, kept in memory for this window only: a new rename or move replaces it (a move where nothing
moved, all skipped or failed, does not), an undo uses it up (also
a cancelled or partly failed one), there is no redo. Copy, delete, pack and the other operations are
not undone (delete has the trash); they do not clear the step either. A confirmation lists what goes
where (the first 10 items; `Enter` = *Undo*, `Esc` = *Cancel*). Only what really moved is put back,
also an item that was renamed to `name (1)` on a conflict; skipped and failed items were not moved.
Items go back to exactly their old path, through the progress dialog with *Cancel* (across drives:
copy, check, delete, like `F6`). An item whose old path is taken meanwhile, that is gone, or whose old
folder is gone stays where it is and is listed at the end; nothing is ever overwritten. A folder that
`F6` merged into an existing one comes back as its own folder again. When the move had overwritten a
file, the confirmation says that the overwritten file cannot come back. In the built-in editor, the
path bar and the terminal `Ctrl+Z` keeps its usual meaning.

*Find files* (`Ctrl+F`, also in the `☰` menu) searches the active panel's directory and all
subdirectories. *Name* takes space-separated patterns like `*.pdf *.odt` (case does not matter),
*Text* optionally a text the file must contain (case-insensitive, umlauts too: `äpfel` finds
`ÄPFEL`; files are read as UTF-8, else as Windows-1252; binary files and files over 50 MB are
skipped, the status line says how many were too big). *Size* takes *at least* and *at most* in KB, MB
or GB (1 KB = 1024 bytes, `1.5` or `1,5`), *Modified* a first and a last day (tick *from* / *to*, then
type the date or open the calendar); the limits themselves are included. All filters apply together
and are empty each time the window opens; a wrong value (letters, *at least* bigger than *at most*,
*from* after *to*) is named and nothing is searched. For a symlink the size and date of its target
count, a broken one is left out once such a filter is set. `Enter` in a field starts the search, `↓`
goes from a text or number field into the results (in a date or unit it changes the value); results appear while it runs, the
status line counts them and the unreadable files and directories it skipped. *Stop* or `Esc` stops a running
search, `Esc` again closes the window. Symlinked directories are not followed, hidden files are
searched only when the panels show them. `Enter` or double click on a result opens its directory
in the active panel with the cursor on the file. *Mark all* (a running search stops first) marks
every listed hit in the active panel instead, also those in subfolders; the status line then adds
"· N in subfolders", and `F5`, `F6`, `F8` or `Ctrl+C` act on all of them (`F5`/`F6` put them side
by side into the target folder; equal names get the overwrite question). The panel itself still
shows only its own directory; *Mark all* clears the panel's filter.

*Show in panel* lists every hit in the active panel instead of its directory: the *Name* column
holds the path below the search folder (`sub/report.pdf`), sorting by column works as usual, the
path bar says *Search results:* and the folder. `Enter`, `F3`, `F4`, `F5`/`F6` (side by side into
the target, equal names get the overwrite question), `F8`, `Shift+F9`, the marking keys, `Ctrl+C`,
dragging out and *Properties* work on the hits; `Ctrl+Enter` types full paths at the terminal.
`F2`, `Ctrl+M`, `Shift+F5`, `F7`, pasting or dropping into the list and the filter do nothing there.
Hits moved or deleted (also from outside) leave the list after the next file operation. `Backspace`
or `Alt+←` go back to the search folder (cursor on the file if it lies right there), any other
navigation leaves the list too; it is no history entry, a new tab and a restart show the folder,
and a `cd` at the docked terminal leaves the list alone.

**Tabs**: each panel can hold several directories. `Ctrl+N` opens a tab in the same directory
(cursor kept, own empty history), the context menu's *Open in new tab* opens the folder under the
cursor; `Ctrl+Tab` / `Ctrl+Shift+Tab` go round the tabs, `Ctrl+W` closes one (then the tab to the
right is shown, at the end the one to the left; the last tab stays). The tab bar above the path bar
only shows with two or more tabs: a click switches, `×` closes. A tab shows the folder's name, the
tooltip the full path. Every tab keeps its own directory, history (`Alt+←` / `Alt+→`), cursor, marks
and filter; sorting and hidden files apply to the whole panel. `F5` / `F6` copy into the other
panel's active tab, the docked terminal moves the active tab. A tab whose directory vanished shows
the home directory when you switch to it. The open tabs are restored at the next start (not their
history or marks).

*Filter* (`Ctrl+Shift+F`, also in the `☰` menu) shows only the files of the panel matching
space-separated patterns such as `*.pdf *.odt` (case does not matter, like `+`); folders and `..`
always stay. The dialog suggests the cursor file's type, or the current filter; empty input shows
everything again, so does `Esc` in the file list. Marks of files the filter hides are dropped, and
`+`, `-` and `*` act only on what is shown. The status line starts with the filter, e.g.
"Filter *.pdf · 12 of 80 items". The filter belongs to the panel and ends when it leaves the
directory; it is not saved.

**Keep and restore marks**: `Ctrl+S` in the file list (also *Keep marks* in the context menu) keeps
the directory's marks, `Ctrl+Shift+S` (*Restore marks*) replaces the current marks with the kept ones,
as often as you like, e.g. after `F5` to copy the same files to a second target. There is one set per
directory, shared by both panels and all tabs, until ncmd closes; keeping again replaces it, without
marks it stays as it is. The status line says what could not be marked: files that are gone, moved
or renamed are *missing*, files the filter or the hidden files setting does not show are *hidden*
(clear the filter and restore again to get them too). Marks in subfolders (*Find files* → *Mark all*) come
back as well. If nothing can be restored the current marks stay. Not in search results.

**Git status.** Inside a git work tree the name column shows the git state: changed files (also
staged, new in the index, renamed) are orange, untracked files green, ignored files grey. A folder
is orange when anything inside it is changed or new (a new folder too), grey when it is ignored.
Marked entries keep the red mark colour. A work tree is a folder with `.git`, or with a `.sync*`
folder that is a git directory (a renamed `.git`: `HEAD` and `objects` inside; used through
`--git-dir`/`--work-tree`, and not shown green itself). `git status` runs in the background for the panel's
directory only (it never blocks the list), again after file operations and when files in the
directory change; a commit made elsewhere shows after the next directory change. Nothing runs
without `git` (macOS: Homebrew git or the Command Line Tools), outside a repository, on network
mounts (SMB, NFS, SSH, mapped Windows drives) or when the setting *Git status in file lists* is
off. A repository git refuses (e.g. *dubious ownership* on a USB disk) or that takes longer than
10 s stays uncoloured; the reason is in the log. A folder reached through a symlink (into or
inside a repository) stays uncoloured: git reports the real path.

**Create link** (`Ctrl+Shift+F5` or right click → *Create link…*): makes a symlink to the cursor item
in the other panel's directory. The dialog is prefilled with `<other panel>/<name>`; change the path
or name there. With marks it asks for a directory and makes one link per item, named like the item.
*Relative link* (on by default, kept as `link_relative`) stores the way from the link to the item, so
both can move together; off stores the full path. An existing name is never replaced: it is listed
as an error and the other links are still made. Not inside an opened archive (its files are a
temporary copy). Windows allows links only with developer mode or admin rights and says so;
`F8` on a link deletes only the link.

**Checksum** (right click → *Checksum…*, `Shift+F10` by keyboard; files only): computes the SHA-256
of the cursor file for checking a download, with progress and *Cancel* for large files. The expected
value comes from a file next to it — `<name>.sha256` / `.sha512` / `.sha1` / `.md5`, or
`SHA256SUMS` / `SHA512SUMS` / `SHA1SUMS` / `MD5SUMS` when they list the file (GNU or BSD style) —
else from the clipboard if it holds a checksum (copy it from the download page first), or paste
it into *Expected*. The dialog then shows **✓ matches** (green) or **✗ differs** (red) and the
source. MD5, SHA-1 or SHA-512 are computed only when the expected value has their length (32, 40,
128 hex digits); a pasted value of another length computes that algorithm. `Enter` / *Copy* copies
the checksum, `Esc` closes. Only the cursor file, marks are ignored.

*Open with…* (`Shift+Enter`, also in the context menu) lists the applications for the item under
the cursor (files and directories). On Linux these are the installed `.desktop` applications that
declare its type (e.g. a `.py` file also gets the text editors); on macOS all apps in
`/Applications`, `/System/Applications` and `~/Applications`. *Other command…* takes any command
line (the path is appended, or put `%f` where it belongs). The last five choices for each file type
come first next time (kept in `ncmd.ini`, group `open_with`); the system's default app stays as it
is — change that in Nemo or Finder.

*Archives* (`.zip`, `.tar`, `.tar.gz`/`.tgz`, `.tar.bz2`, `.tar.xz`, and single `.gz`/`.bz2`/`.xz`
files): `Enter` unpacks the archive into a temporary copy (progress dialog with Cancel) and the
panel shows it like a directory — browse, `F3` views, `F5` copies out to the other panel. `Backspace`
at its top level goes back to the archive with the cursor on it. The status line says
"in <name> (temporary copy, changes are not saved)": the path bar shows the temporary path, and
`F6`/`F8`/`F7` inside change only the copy, never the archive. Opening the same unchanged archive
again reuses the copy; all copies are deleted when ncmd quits. Entries that would land outside the
copy (`../` paths, links leaving it) are refused and listed as errors; a damaged archive shows an
error, and the panel stays where it was if nothing could be unpacked. From a zip or
`.tar.gz` with damage inside, the readable part is unpacked; the error says that files may be missing
or wrong, or names them. A plain `.tar` has no checksum of its contents:
damage in it can go unnoticed. Other formats (`.7z`, `.rar`) still open with the default
app.

*Pack* (`Shift+F5`, also in the context menu) puts the marked items (else the cursor item) into a
new archive; the name is prefilled with the other panel and `<item>.zip` (several items: the
folder's name), the ending picks the format: `.zip`, `.tar.gz`/`.tgz`, `.tar.xz`, `.tar.bz2`, `.tar`.
Progress dialog with Cancel; the archive is written as `<name>.ncmd-part` and renamed when complete,
so Cancel or an error never leaves half an archive. An existing archive is replaced only after a
question; an archive inside a folder being packed is refused. Links are not followed: tar stores
them as links, zip cannot hold links and lists them as errors (use `.tar.gz` for those).
*Unpack* (`Shift+F9`) unpacks the marked archives (else the cursor one) into a directory, prefilled
with the other panel. It never overwrites: an archive with a single top-level entry (usually its
folder) gives just that entry, one with several gets a folder named after the archive; a name that
exists gets ` (1)`. The same safety rules as for browsing apply (`../` and outside links refused);
Cancel leaves nothing behind.

*Properties* (`Alt+Enter`, macOS `Cmd+I`, also in the context menu) shows name, folder, type (link
target), size (folders: counted in the background), modified and accessed time and owner of the
cursor item. On Linux and macOS the rights can be changed as boxes (read / write / execute for
owner, group, others) or as octal (`644`, `755`; four digits set setuid/setgid/sticky too); for a
folder optionally for everything inside — folders get exactly these rights, files get execute only
if they already had it (so text files do not become programs). Links are never changed (their
rights are the target's). On Windows the dialog has *Read-only* and *Hidden* instead. `OK` applies.

F5–F8 act on the marked items, or on the item under the cursor if nothing is marked.
Copy and move show a progress dialog with Cancel (after half a second, short jobs show none); an existing target asks
Overwrite / Skip / Rename / Cancel (optionally for all); keys `O` / `S` / `R` / `Esc`, `A` ticks
*Apply to all*, `Tab` reaches every button (also on macOS). Failed items are listed at the end,
the rest is still done. Files are copied to `<name>.ncmd-part` and renamed when complete,
so a cancelled copy never leaves a half-written target.

**Verify copies** (setting, off by default): after copying, each file is flushed to the disk, then source and
copy are read again and compared byte by byte, before the copy replaces the target. If they differ,
the copy is deleted, source and old target stay, the file is listed as *Verification failed: the copy
differs from the source* and the rest goes on (no second try). It covers `F5`, paste, drop, `F6` to
another drive (the source is deleted only after its copy passed) and undoing such a move; not packing,
unpacking, links or moves on the same drive. The first half of a file's progress is copying, the second
*Verifying …*; the log says how many files passed. It takes clearly longer, most of all with many small files.
Limit: on Linux ncmd asks the system to forget its cached copy first, but the system, a network
server or the drive may still answer from memory (macOS and Windows usually do), so a bad disk is not
surely found.

## Drive menu

`Ctrl+1` / `Ctrl+2` or the `▾` button lists: Home, `/`, mounted USB sticks and disks
(`/media/…`, `/run/media/…`, `/mnt/…`, macOS `/Volumes/…`, with free space), network
mounts (CIFS/SMB, NFS, SSHFS), your own FUSE mounts anywhere (gocryptfs, rclone, …) and
shares mounted in Nemo (`/run/user/<uid>/gvfs/…`). System mounts (`/run`, `/boot/efi`, snaps,
running AppImages, …) are hidden. Mounting stays with the OS (Nemo,
Finder, the desktop's drive applet). On Linux every entry except Home and `/` has an
**Unmount** entry (USB sticks, disks, network mounts; **Disconnect** for shares and servers
under GVFS): panels inside it go to your home first, then `gio mount -u` releases it as Nemo
does, without root; FUSE mounts such as gocryptfs with `fusermount -u` (as `gocryptfs -u`). A busy or system mount says why in the status line.

**Connect to server (SSH)…** (drive menu `▾`; Linux and macOS): asks for
`user@host[:port][/path]`, e.g. `pi@raspberrypi` or `bob@example.com:2222/srv/www`; the last
10 working addresses are offered (setting `ssh_recent`). On Linux ncmd mounts it with GVFS
(`gio mount sftp://…`, the same as Nemo's *Connect to Server*); on macOS, and on Linux
without GVFS, with `sshfs` into `~/.ncmd-mounts/user@host[:port]` (see below). The panel goes there:
to the path, or without one to `/home/<user>` if it exists, else `/`. Every panel function
works there (F3–F8, `Shift+F4`, search, copy between local and remote), just slower.

- Login: your SSH key / agent and `~/.ssh/config` first; if the server wants a password,
  ncmd asks for it. The password goes to `gio` only, it is never stored or logged. If the
  server refuses it (wrong password, or no password login for this user, typical for `root`),
  ncmd says *Login refused* instead of asking again. This works in every desktop language.
- A server ncmd has never seen (host key not in `known_hosts`) is not accepted blindly:
  ncmd says so; connect once with `ssh user@host` (`ssh -p PORT user@host` for another port) in the terminal (`Ctrl+T`), check and
  accept the key, then connect again.
- Mounted servers appear in the drive menu as `user@host (SSH)`, each with a
  **Disconnect** entry; panels inside it go to your home first. The mount also stays
  after ncmd closes, until you disconnect or log out (as in Nemo).
- While logging in (at most 60 s) and disconnecting, a dialog *Connecting to …* /
  *Disconnecting …* shows; the window keeps drawing. *Cancel* (or `Esc`) stops `gio` /
  `sshfs` and removes the empty sshfs mount folder.
- A mount that does not answer (server off, network gone) never freezes ncmd: every look at
  it gives up after 1 s. The drive menu shows it as `user@host (SSH, not responding)` (other
  volumes that hang: *Volumes not responding*), the status line says `free: ?`, going into
  it says *Not responding* and the panel stays; a panel already inside keeps its old list.
  *Disconnect* of a not-responding sshfs mount detaches it at once (`fusermount -u -z`,
  macOS `umount -f`).
- **sshfs** (macOS; Linux without GVFS): install [FUSE-T](https://www.fuse-t.org) and its
  sshfs package (no kernel extension), or macFUSE with sshfs; ncmd also finds `sshfs` in
  `/opt/homebrew/bin` and `/usr/local/bin`. Login first with key / agent only, then the
  password once via `password_stdin` (key login off for that try, so a key passphrase
  prompt cannot swallow it). `-p` only when the address has a port, else the `Port` from
  `~/.ssh/config` applies. A dead mount (server gone) is listed with *Disconnect* and
  released before connecting again. Mount options
  `reconnect,ServerAliveInterval=15,ServerAliveCountMax=3,ConnectTimeout=15`: a lost server
  gives an error after about 45 s. *Disconnect* runs `umount`
  (Linux `fusermount -u`), forced only for a not-responding mount, and removes the empty folder; ncmd finds mounts
  left from an earlier run.
- Nothing installed: the entry says what to install. Windows: not built in yet; install
  WinFsp + SSHFS-Win and map the server yourself (`net use X: \\sshfs.r\user@host`), then
  it is a drive letter.

Below the drives come the **favorites**, then at the end of the menu:

- **Add current directory to favorites…** (`Ctrl+D`): asks for a name (prefilled with the
  folder name) and a group; type a new group like `Work / Clients` to create it (nested).
- **Manage favorites…**: tree of groups and entries; drag & drop to move, by keyboard
  `Alt+↑` / `Alt+↓` (up / down inside the group) and *Move to…* (pick the target group from a
  list), *New group*, *Rename* (also double click / `F2`), *Delete* (also `Del`; asks if a group
  is not empty). Saved on *OK*.
- **Trash (browse)**: the panel shows the trash folder (Linux `~/.local/share/Trash/files`,
  macOS `~/.Trash`), e.g. to view or copy something out. Greyed out until something was
  trashed for the first time.
- **Open trash in file manager**: opens the trash in Nemo (`trash:///`) or Finder.
  **Restore and empty the trash there**: moving files back by hand would leave stale
  entries behind (`.trashinfo` on Linux, "Put Back" data on macOS). Trash folders on USB
  sticks are shown by Nemo/Finder only.

Favorite groups are submenus (any depth); hovering an entry shows its folder. A favorite whose folder
is missing (stick unplugged) is greyed out, never removed. Favorites are stored in
`favorites.json` next to `ncmd.ini` (Linux `~/.config/ncmd/`), human-editable:

```json
[
  {"name": "Work", "children": [{"name": "Clients", "path": "/home/me/clients"}]},
  {"name": "Downloads", "path": "/home/me/Downloads"}
]
```

An unreadable file is renamed to `favorites.json.bak` (named in the status line and the log)
and the favorites start empty. GTK/Nemo bookmarks are not imported.

## Viewer (F3)

`F3` opens the file under the cursor in a separate window of the size of the main window
(on a directory or `..` it changes into it, like `Enter`). Also usable on its own:

```bash
.venv/bin/python -m ncmd.viewer FILE
```

- Text: encoding detected (BOM, UTF-8, Windows-1252, Latin-1), syntax colours for source
  files up to 256 KB (Pygments, light or dark style following the desktop theme).
- Find (viewer window only): `Ctrl+F` (macOS `Cmd+F`) or `F7` opens a find field below the
  text; typing jumps to the first match, `Enter` next, `Shift+Enter` previous, case-insensitive,
  wraps around; red when nothing is found. `Esc` closes the field, a second `Esc` the window.
  Text view only: not in hex, images or PDFs.
- Hex: `F4` or the *Hex* button toggles hex for text files.
- Markdown (`.md`, `.markdown`): opens rendered (headings, lists, tables, links, images next to the
  file); web links open in the browser. `F5` or the *Preview* button switches between rendered and
  source. The choice is kept
  (`viewer_markdown_preview`), so the next Markdown file opens the same way. Find works in the
  preview; `Ctrl++` / `Ctrl+-` enlarge it for this file only. In the quick view `F5` stays *Copy*,
  use the button there.
- Images (everything Qt reads: PNG, JPEG, GIF, BMP, WebP, SVG, …): fitted to the window,
  never enlarged, EXIF rotation applied; the header shows the pixel size.
- PDF: all pages, scrollable, fitted to the width; the header shows the page count.
- Zoom for images and PDFs: `Ctrl++` (or `Ctrl+=`) / `Ctrl+-` / `Ctrl+0` = fit again, or `Ctrl`
  + mouse wheel (macOS `Cmd`); steps of 25 %, 5 %–1600 %. A zoomed image scrolls and keeps its
  middle in view; every new file starts fitted. In the quick view, `Tab` into the view first.
- Font size of text and hex: the same keys and `Ctrl`+wheel, 6–40 pt, `Ctrl+0` = system size;
  kept (`viewer_font_size`) for every later viewer and the quick view.
- Audio, video and other binary documents (office files, archives, …) go straight to the
  default app. Unknown binaries and programs open in hex instead, so `F3` never runs anything.
- Only the first 10 MB of a text/binary file are loaded; the header says so.
  *Open with default app* in the header is always available.

**Quick view** (`Ctrl+Q`, macOS `Cmd+Y`): the same viewer takes the place of the other
panel and follows the cursor. Directories show their name only; audio/video show
"no preview" (moving the cursor never starts a player). The hex toggle works via the
*Hex* button only, since `F4` stays *Edit* in the main window. `Ctrl+Q` again brings
the panel back.

## Built-in editor (Shift+F4)

For small changes without leaving ncmd; `F4` still starts your own editor. `Shift+F4` asks
for the file name, prefilled with the file under the cursor; relative names are relative to
the active panel, a name that does not exist yet creates the file on the first save. The file
opens in a window of the size of the main window.

- Saves with the file's own encoding (as the viewer detects it), BOM and line ends (`LF` or
  `CRLF`); the status line shows them and the cursor position. New files: UTF-8, the
  system's line ends. A character the encoding cannot hold (e.g. Chinese in a Windows-1252
  file): ncmd asks to save as UTF-8 instead.
- Syntax colours like the viewer, for files up to 64 KB, refreshed after a short typing pause.
- `Ctrl+S` or `F2` saves, `Ctrl+F` opens the find field (not case sensitive, wraps around;
  `Enter`/`F3` next, `Shift+Enter`/`Shift+F3` previous, red = not found, `Esc` closes it).
- `Esc` or `F10` closes the window; with unsaved changes (`*` in the title) it asks *Save*,
  *Discard* or *Cancel*.
- `Ctrl++` / `Ctrl+-` / `Ctrl+0` and `Ctrl`+wheel make the font bigger / smaller / default
  (6 to 40 points); the size is kept (`editor_font_size`) for every later editor window.
- Binary files and files over 10 MB are refused with a message.
- Safe save: written to a temporary file next to it, then swapped in, so a crash or a full
  disk never leaves half a file; rights stay, a symlink stays a symlink (its target is saved).
  Files of another owner (e.g. as root), with hard links or in a read-only folder are written
  in place instead, so owner and links stay.
- Not included: undo after closing, auto-indent, several files in one window, line wrap.

## Docked terminal (Ctrl+T)

`Ctrl+T` starts your shell (`$SHELL`) in the active panel's directory, in place of the
other panel, like the quick view. Keys:

- Inside the terminal every key goes to the shell, including `Tab` (completion), `Del`,
  `F1`–`F12` and `Ctrl+C`/`Ctrl+Q`/`Ctrl+U`; ncmd's shortcuts do not fire there. On macOS
  the shell gets the physical `Ctrl` key; `Cmd`+letter is never typed into it.
- `Ctrl+Tab` (on macOS the physical `Ctrl` key) goes back to the panel, `Tab` in the panel
  goes into the terminal again.
- `Ctrl+T` (in the terminal or the panel) hides it; the shell keeps running and `Ctrl+T`
  shows it again as you left it. If the active panel went to another directory meanwhile
  and the shell waits at its prompt, it gets a `cd` there (a half-typed line is dropped; a
  running program such as `vim` is left alone). `exit` closes it and brings the panel back.
- The other way round, the panel follows the shell: after a `cd` at the prompt the visible
  panel shows the shell's new directory (an entry in its history, `Alt+←` goes back; the
  keyboard stays in the terminal; after `cd ..` the cursor is on the folder you came from).
  Only the shell itself counts: a `cd` in a nested shell (`bash`, `sudo -s`, `ssh`) or `:cd`
  in `vim` does not move the panel. A directory behind a symlink shows up under its real
  path. A directory the panel cannot show (no permission, hanging mount) leaves it where it
  is and says why in the status line.
- Paste: `Ctrl+Shift+V`, `Shift+Insert` or right click → *Paste* (right click also offers
  *Copy*). bash and zsh get the text as a bracketed paste: it is inserted, a pasted line
  break does not run anything until you press `Enter`.
- File names from the panel (Norton Commander habit): `Ctrl+Enter` in the file list types the
  cursor item's name at the prompt, `Ctrl+Shift+Enter` its full path (on `..`: the panel's
  directory); with marks, all of them. Quoted when needed (`'my file.txt'`), each followed by
  a space, never with `Enter`, so nothing runs; the marks stay and the keyboard stays in the
  panel. Marks in subfolders (*Find files* → *Mark all*) come relative to the panel's
  directory (`sub/inner.txt`). A hidden terminal is shown (started if needed) first. Also in
  the context menu (*Name to terminal*, *Path to terminal*). Not inside an opened archive (its
  unpacked copy is temporary) and not on Windows; the status line says so.
- Select with the mouse (drag; double click selects a word). `Ctrl+Shift+C` copies the
  selection, a middle click pastes it (on Linux the selection is also the X11 primary
  selection, as in other terminals). Typing removes the selection.
- Scrollback: `Shift+PgUp` / `Shift+PgDn` (a page) or the mouse wheel (3 lines a notch)
  show the last 5000 lines that scrolled away; top right shows how far back you are
  (`↑ 40 / 1200`). Output that keeps coming does not move what you read; typing or pasting
  goes back to the prompt. `clear` also empties the scrollback.
- Font size: `Ctrl++` / `Ctrl+-` / `Ctrl+0` (default) or `Ctrl`+wheel (6–40 pt); it is
  kept for the next start (`terminal_font_size`), the rows and columns follow.

It emulates an xterm (`TERM=xterm-256color`, 256 and true colours, bold, underline), the
size follows the window. Full-screen apps (`less`, `vim`, `htop`) get their own screen: after
quitting them the shell output from before is back, and their screens stay out of the
scrollback. While they run, the mouse wheel and `Shift+PgUp` / `Shift+PgDn` go to them
(the wheel as arrow keys), not to the scrollback. Switching screens removes a mouse selection.
If such an app is killed without switching back (`kill -9`), the shell's screen comes back as soon as
the shell shows its prompt again (a `Killed` message in between is not kept; of a prompt over two lines
only the last shows until `Enter`). This works for the docked terminal's own shell only, not inside
`ssh` or a nested shell; a full-screen program the shell runs itself, such as `fzf` from a key
binding, is left alone. If the screen ever stays stuck
(or keys echo oddly), `reset` clears it and returns to normal; the scrollback stays. Not supported: mouse in full-screen apps. Use `Ctrl+Shift+T` for heavy terminal work.
Closing ncmd hangs up the shell (`SIGHUP`), like closing a terminal window.
Windows has no pty: there `Ctrl+T` opens the external terminal.

## Mouse

- **Right click**: context menu (View, Open, Open in new tab, Open with…, Edit, Edit (built-in), Copy path, Copy to clipboard, Paste, Compare files, Keep marks, Restore marks, Rename, Copy, Create link, Move / Rename, Multi-rename, Pack, Unpack, Checksum, Properties, Name to terminal, Path to terminal, Delete,
  Delete permanently); entries act like the function keys.
- **`☰`** right of each path bar (`F9` for the active panel): the commands that need no selected file
  (New directory, Find files, Find duplicate files, Filter, Compare directories, Synchronize directories, Undo, Terminal,
  External terminal, User commands, Settings). A click makes that panel the active one. In the docked terminal `F9` and `F12` go to the shell.
- **Path bar**: a click on a parent part of the path (e.g. `home` in `/home/anna/Bilder`) goes
  there, with the cursor on the folder you came from; a click on the last part or right of the text
  lets you type as before (while typing, clicks only move the text cursor). Not inside archives.
  Right click: *Copy path* (the panel's directory) and, over a parent part, *Copy path to '…'*,
  above the usual edit entries. A path typed without `Enter` is dropped as soon as you go back to a
  file list, open a menu or use a function key: commands act on the panel's directory, and the bar shows it.
- **`◀` / `▶`** left of each path bar: back / forward in that panel's history (grey when there is
  nothing; the tooltip names the directory). Right click lists up to 15 directories, a click jumps
  straight there. The mouse's back / forward thumb buttons do the same over a file list.
- **Drag & drop** between the panels and from other apps (Nemo, Finder, desktop): copies;
  hold `Shift` while dropping to move. Dropping onto a directory row puts the items into
  that directory, anywhere else into the panel's directory. The status line shows the target.
  Dragging the item under the cursor drags all marks if it is marked.
- Dragging **out** to other apps (mail, browser, file manager) always offers a copy, so no
  other program can move or delete files out of ncmd by accident.
- Only local files are accepted; links from a browser are refused (no downloads).
- **Clipboard** (keyboard or right click → *Copy to clipboard* / *Paste*): `Ctrl+C` in a file list puts
  the marked items (else the cursor item) on the clipboard as files; paste them in Explorer, Finder,
  Nemo/Nautilus/Dolphin or the other panel. `Ctrl+V` copies files from the clipboard into the panel's
  directory with the normal copy job (conflict questions, cancel, errors). A *cut* in another app is
  copied too, the originals stay; ncmd has no cut. Pasting into the same directory makes a copy with a
  new name. On Linux and Windows `Ctrl+Insert` / `Shift+Insert` do the same.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Runs offscreen (no window). GitHub runs the same suite on every push and pull request
(`.github/workflows/tests.yml`, Ubuntu, macOS and Windows, Python 3.13); the result shows on the commit and
in the pull request. A dialog no test answers is closed after 20 s and fails that test (`tests/conftest.py`);
a test stuck for 2 minutes prints where it hangs and ends the run; the log lists the 15 slowest tests. Tests that need shell scripts, POSIX rights, symlinks, FIFOs or Linux paths are skipped on
Windows (`posix_only` in `tests/conftest.py`). Covers columns, sorting (also after a file changed or was renamed, and for each new list of hits), navigation, marking (incl. light red for a marked row under the cursor, the `*` files / everything cycle, `-` unmarking folders, the `+` type suggestion incl. `[` escaped and `*` for a type with a space, patterns ignore case and match decomposed umlauts), the panel filter (folders and `..` stay, hidden marks dropped, marking keys act on what is shown, status line, `Esc` / empty input clear, leaving the directory clears, dialog prefill, `Ctrl+Shift+F`, menu, *Mark all* clears), keeping and restoring marks (after `F5`, a directory change and in the other panel, a second keep replaces, an empty one does not, missing, hidden and subfolder files counted, nothing to restore, refused in search results, keys and menu), the git status colours (temporary repository: changed, staged, renamed (also only in the work tree), untracked, ignored files and folders, a folder with a change two levels down, inside an ignored or untracked folder, a `.sync*` folder as the git directory, marks win, `..` never, refresh after a new file and a file job, one run per directory change, subfolder, search results, nothing runs without git, outside a repository, with the setting off or on a network mount, a refused or too slow repository logged once, the settings checkbox), the checksum (known SHA-256 / MD5, Cancel, expected value from `<name>.sha256`, a GNU or BSD style `*SUMS` file only when it lists the file, the clipboard, matches / differs / not a checksum, a pasted MD5 computes MD5, `Enter` copies, `Esc` closes, menu entry grey on a folder), symlinks (relative and absolute, marks one each, a link to a folder, an existing name refused and kept, the Windows rights message, `Enter` creates, `Esc` cancels, the key, the menu entry and its kept setting, grey inside an archive), menu labels with `Cmd+` on macOS, the `☰` menu (click and `F9`, both panels, entries), user commands (placeholders, awkward names stay one argument, batch files refused, marks and directories, nothing without a file, failure and missing program reported, output while running, *Stop* with child processes and by force, a flood of output cut, keys stay in the window, closing the window or ncmd, menu order and `1`–`9`, damaged file, manage by keys and buttons), tabs (`Ctrl+N` / `Ctrl+W` / `Ctrl+Tab` / `Ctrl+Shift+Tab`, tab bar only from two tabs, history, cursor, marks and filter per tab, click and `×`, *Open in new tab*, closing goes right then left, the last tab stays, a vanished directory shows home, restored after a restart without vanished ones, one tab with a command-line or start directory, a missing start directory opens home), quick search,
the file list font size (keys and `Ctrl`+wheel change both lists, 7–24 pt limits, path bar and status line unchanged, marked rows follow, kept, bad setting removed),
panel switching, shortcuts, file operations (conflicts, symlinks, cancel, cross-device
move; *Verify copies*: a corrupted copy is reported, old target and source stay, also for a move across drives, no part file left, the rest goes on, cancel while verifying, progress adds up, nothing read back when off, the setting reaches the job), the F2–F8 wiring (F3 on a directory and `..`, F2 renames in place with the name without extension selected or opens multi-rename for marks; the `F5`/`F6` target list: kept, capped, newest first, no duplicates, not for bad targets, renames, cancels, archive folders or unpack; the real dialog with the default selected and `Alt+↓` opening the list), the status line's free space (shown, left out when unknown), the path bar (click on a parent part goes there with the cursor on the folder left, last part stays for typing, root part, *Copy path* entries in the right-click menu), the `◀` / `▶` buttons (grey state, tooltip, list newest first, jump several steps, mouse thumb buttons), the viewer (encodings, hex, find with wrap-around and Esc order, YAML colours, images, PDF, zoom keys and wheel with limits and reset, text and hex font size: keys, German `Cmd++` as `Cmd+]`, wheel, limit, kept; Markdown preview: on by default, `F5` to source and back, find in it, hex and back, off for `.txt`, kept for the next viewer), the built-in editor (encoding/BOM/line ends kept, also CRLF in UTF-16, new files with normal rights, UTF-8 offer, unsaved-changes question, find with wrap-around, font size by keys and wheel (limited, kept, tab width follows), `Shift+F4` name prompt, safe save keeps rights/symlinks/hard links and leaves no temporary file on errors), the drive menu, SSH connect (with a fake `gio`: address parsing and refusals, key / password / unknown host / already mounted, also with German daemon messages, refused password, English prompts in UTF-8, password only on stdin, recent list, connect → remote home, disconnect moves panels out, install hint without tools; sshfs with a fake `sshfs`: arguments, no `-p` without a port, key then password on stdin only (key login off), refused, cancel, unknown host with `ssh -p PORT`, empty mount folder removed, no wait for the background ssh, dead mount listed and released before reconnecting, Disconnect with `umount`/`fusermount` and the quick view's file released first, Homebrew folders; a slow fake server: the window handles events during the connect, *Cancel* and `Esc` kill it and remove the folder, the password is asked in the GUI thread; a hanging mount: drive menu entry *not responding* without a second wait, `navigate` refuses, `free: ?`, *Volumes not responding*, lazy *Disconnect*),
the install script (against a fake `uv` in a temporary home, installs with `constraints.txt`, the `.desktop` file
validated), the push script (against a local bare repo: push, refusal of customer data,
secrets, uncommitted changes and an origin that is ahead, tags), the release script (fake
`gh`: tag + release, refusals incl. a version below the last tag, failed push removes the tag; asks for the `tests` run of HEAD, refuses without a run, while it runs, when it failed or was cancelled, when `gh` is not logged in, with 🔧 work packages unless the version line says *untested*; `--force` releases and warns), the docked terminal (key bytes, a real `/bin/sh` in a pty: start directory,
hide/show keeps the shell, shown again it follows the panel's new directory (not while a program runs), the panel follows `cd` at the prompt (history entry, focus stays, `cd ..` cursor on the folder, a nested shell's `cd` ignored, symlinked path not taken as a move, reported once, unreadable shell directory switches it off), `exit`, colours, window shortcuts blocked inside, font size keys/limits/kept, mouse selection, copy, middle-click paste, `Ctrl+Shift+V` into the shell, right-click menu, bracketed paste, `Ctrl+Enter` / `Ctrl+Shift+Enter` (also keypad `Enter`): shell started and the quoted name typed but not run, focus stays in the panel, path variant, `..`, marks incl. subfolders kept, hidden terminal shown again, menu entry, refused inside an archive and without a pty, scrollback: lines kept / limit / `clear`, `Shift+PgUp`/`PgDn`, wheel, view stays while output arrives, typing and pasting return, selection in the scrolled view, only the visible history lines read, alternate screen: blank, kept out of the scrollback, shell screen and cursor restored (cursor only for 1049, 47/1047 keep the app's), also after the window got lower, wheel and `Shift+PgUp` go to the app, `reset`, a killed app's screen dropped once the shell is in front (1049 and 1047, not for the shell's own fzf), selection cleared on a switch), unmounting (only offered beside Home and `/`, `gio mount -u`, FUSE via a fake `fusermount3`, panel leaves first, busy error shown; own FUSE mounts listed, GVFS/AppImage ones not), the favorites (file load/save, broken file → backup, nested menu, add/manage dialogs, manage by keyboard: `Alt+↑`/`Alt+↓`, *Move to…*, `Del`, the *Delete* button asks for a group), the keyboard paths in dialogs (`Enter` in the conflict dialog skips, `↓` from the *Find files* fields into the hits, `Alt+↓` lists a panel's history, `Shift+F10` opens the context menu),
the settings (each test uses its own temporary settings file, your real one is never touched)
and the log (written, rotation, errors, crash hook: an error in a slot is logged and shows one box with the log path, a repeat or an error while the box is open shows none, a box without a log file, thread errors only logged), the settings dialog checks and the
repair of a broken `ncmd.ini`, and the `F1` help (its table must equal the Keys table above:
when you change a key, edit both this README and `ncmd/keyhelp.py`), and the About window
(logo, version, closes itself without taking the focus, opened from the settings dialog,
start window can be turned off), *Copy path* (cursor item, marked items, `..` never) and files via the clipboard (`Ctrl+C` URLs plus the GNOME format, `Ctrl+V` into the other panel, into the same directory, GNOME-only clipboard, no files, `..` never) and the directory history (back/forward,
cursor position, forward list dropped by a new jump, limit, vanished directory skipped, one per panel) and directory sizes in the
marked sum (files + directories, symlinks not followed, marks changed while measuring, unreadable
subdirectory) and *Compare directories* (only here, newer each side, 2 s slack, same time but other
size, directories, hidden files, marks replaced, same directory, unreadable directory, refused in search results, menu entry) and *Synchronize directories* (plan of each mode, 2 s slack, content, excluded / hidden / system folders also in mirror, links, file against folder, almost equal names, unreadable folders, changed after the preview, errors and cancel delete nothing, no trash, the question's default *No*, refusals, keys and mouse in the preview; the trash is a stand-in) and *Find duplicate files* (same size but other content, hard links, links, empty files, nested panels, smallest size, exclude, changed or vanished files kept, the last copy cannot be marked, all but the oldest, trash, stop, keys) and *Find files* (patterns and case, text inside
incl. across read blocks, umlauts in any case in UTF-8 (split between blocks) and Windows-1252, binary and too big files skipped (the big ones counted), size and date limits (exactly on the limit, first and last second of a day, combined with name and text, link target, broken link, comma and point, wrong values refused, empty at the start, `Enter` in every kind of field), hidden files, symlink loop, unreadable
directory counted, `Enter` chooses (also where the list ignores it, as on macOS), `Esc` stops then closes, jump with the cursor on the file, *Mark all* returns every hit and marks them in the panel with the subfolder count, *Show in panel*: relative paths, `F3`/`F5`/`F8` on hits, deleted hits leave, blocked commands and menu entries, `Backspace` / `Alt+←` / navigation leave, tabs keep the folder, menu entry) and *Open with…* (`.desktop` parsing with
parent types and user entries first, `Exec` field codes, macOS app list, last choices first per
type, `Shift+Enter` starts the choice, own command, `%f` inside an argument, failed start not remembered) and archives (format
by name, zip / tar.gz / single .gz unpacked with times kept, `../` entries and outside links refused,
damaged archive, damage inside a `.tar.gz` reported, a damaged file in a zip listed and the others kept, cancel, `Enter` in and `Backspace` out with the cursor on the archive, unchanged
archive reused, changed one unpacked again, cancelled copy removed, cleanup) and packing / unpacking
(zip and all tar kinds round trip with links and rights, zip lists links as errors, single folder
unpacked as is, existing name gets ` (1)`, no temporary folder left, a file vanishing while packing a tar skipped, Cancel and damaged archive
leave nothing, `Shift+F5`/`Shift+F9` prefilled with the other panel, wrong ending and archive inside
the packed folder refused) and *Properties* (boxes ↔ octal, folder size, links not changeable,
recursive rights keep files non-executable and never follow links, `Alt+Enter` applies, Windows
read-only) and *Compare files* (line alignment and difference starts, identical and binary files
only in the status line, window with colours, jumps and limits, other line ends only, two marks /
same name / other cursor, folders refused) and *Multi-rename* (placeholders, counter formats, unknown
fields stay literal, folders without extension, duplicate / existing / invalid names refused, swap
via temporary names, a name that appears meanwhile is listed and the item keeps its old name,
`Ctrl+M` renames the marks, Cancel and problems change nothing) and *Undo* (`F2`, case-only rename,
multi-rename with swapped names, `F6` move with a `name (1)` rename, an overwritten file (warned) and a
merged folder, across drives; old path taken, item gone, old folder gone: skipped and listed; cancel;
one step only, used up also after errors, *Nothing to undo*, a move of nothing keeps the step; `Esc` keeps the step; the list shortened
after 10; `Ctrl+Z` in the path bar is not an undo; the menu entry names the step or is grey) and the macOS build pieces that run on Linux (app icon
rendered from the logo, specs compile, the AppImage's `AppRun` and AppDir paths match, a packed app gives started programs the system's `LD_LIBRARY_PATH` back, terminal finds the login shell without `$SHELL`, `Cmd`+letter
never reaches the shell, `F3` never starts programs even when the MIME database names them differently) and the
Windows branches, run on Linux with the platform flag switched (editor command with
`C:\Program Files\…`, terminal `wt.exe`/`cmd.exe` in its own console, drive list from fake volumes, Recycle Bin via
Explorer, *Open with* dialog, move with overwrite without `os.rename`, junctions not followed,
portable `ncmd.ini`, `F3` never starts `.exe`/`.msi`/`.lnk`/`.jar`/`MZ` files).

## Manual checklist (v2.2.1)

Tick each item on the real desktop:

Install:

- [ ] `packaging/install.sh` finishes without errors; `ncmd` appears in the Cinnamon menu with an icon and starts
- [ ] The running window shows the same icon in the taskbar, grouped with a pinned ncmd launcher (not a second icon)
- [ ] Change some code, run the script again: the menu starts the new version
- [ ] `packaging/install.sh --uninstall`: menu entry and `ncmd` command are gone, `~/.config/ncmd` is still there

Linux AppImage (the file from the release page or the *linux* workflow's artifact, on a fresh VM):

- [ ] The *linux* workflow on GitHub is green and the AppImage is attached to the release (or under *Artifacts*)
- [ ] Mint 22 (Cinnamon): `chmod +x`, double click: starts, the About window shows the version (not "dev")
- [ ] Programs started from it work as from the install script: `F4` editor (e.g. Kate, VS Code, gedit), docked terminal (`Ctrl+T`, run `ls`), external terminal (`Ctrl+Shift+T`), *Open with* and *Open with default app* in the viewer, `F3` on an image and a PDF
- [ ] In the docked terminal `echo $LD_LIBRARY_PATH` shows nothing (or your own value), no `/tmp/.mount_…` path
- [ ] *Connect to server (SSH)* via GVFS works; inside a git repository the git colours show
- [ ] Debian 13 without `libfuse2t64` installed: the AppImage starts by double click (no FUSE error)
- [ ] Gear Lever or AppImageLauncher adds a menu entry that starts it
- [ ] Replace it with a newer AppImage: settings and favorites are still there

macOS (Apple Silicon, the zip from the release page):

- [ ] The *macos* workflow on GitHub is green and the zip is attached to the release
- [ ] Unzip, copy, sign and open as in *Install (macOS)*: starts with the NiceCMD icon in the Dock; the About window shows the version (not "dev")
- [ ] `bash update-macos.sh` with ncmd running refuses; quit, run again: shows old and new version, starts the new app; settings and favorites are still there
- [ ] `Cmd` variants from the Keys table work: `Cmd+Y` quick view (`Cmd+Q` quits, as usual on macOS), `Cmd+Shift+.` hidden files, `Cmd+[`/`Cmd+]` history, `Cmd+F` search, `Cmd+,` settings, `Shift+Enter` open with (lists the apps, opens with the chosen one), `Cmd++`/`Cmd+-`/`Cmd+0` font of the file lists and the docked terminal with a German keyboard (the list must not jump in the history)
- [ ] F-keys reach ncmd (on a MacBook with `fn`, or *Use F1, F2 as standard function keys*); `F3` text, image and PDF; `F5`/`F6`/`F8` (trash) on a scratch folder
- [ ] `F5` to two different folders, then `F5` again: other panel prefilled and selected (typing replaces it), `Alt+↓` (or a click on the arrow) lists both, newest first; picking one with the arrow keys + `Enter` or a click copies there; `F6` shows the same list, `Shift+F9` (unpack) none
- [ ] Drive menu shows a USB stick under `/Volumes`; *Trash* entries work
- [ ] `Cmd+T` docked terminal runs your shell (zsh) in the panel's directory; `Cmd+Shift+T` opens Terminal.app there; `Cmd+U` in the terminal types nothing, `Ctrl+U` clears the line
- [ ] `Cmd+F`, search, `Enter` on a result: the panel jumps to the file; `F3` on a program (e.g. `/bin/ls`) shows hex, nothing runs
- [ ] `F4` with an empty editor setting opens the default app; settings and log are in `~/Library/…` as described above

Windows 10/11 (a normal user without admin rights, the zip from the release page):

- [ ] The *windows* workflow on GitHub is green and the zip is attached to the release
- [ ] Unzip into the profile, start `ncmd.exe`: SmartScreen → *More info* → *Run anyway*; window and taskbar show the NiceCMD icon; the About window shows the version (not "dev")
- [ ] Paths show with `\`; `Enter`/`Backspace`, `Alt+←`/`Alt+→`, path bar with `C:\Windows` work; marking with `Ins` and `+`, size sum in the status line
- [ ] `F5`/`F6` between `C:` and a USB stick (cross-drive move), *Overwrite* on `F6` replaces the target; `F7`, `F2`, `F8` (Recycle Bin), `Shift+F8`
- [ ] `F5` of your profile folder into a scratch folder: no endless counting in `Application Data` (junction), errors for the junctions are listed, the rest copied
- [ ] Drive menu: `C:`, USB stick, a mapped network drive with free space; *Open trash in file manager* opens the Recycle Bin, there is no *Trash (browse)*
- [ ] `F3` on a text, image, PDF; on an `.exe` and an `.msi`: hex view, nothing starts
- [ ] `F4` with `"C:\Program Files\Notepad++\notepad++.exe"` (via *Browse…*) opens the file; `Shift+Enter` shows the Windows *Open with* dialog
- [ ] `Ctrl+Shift+T` and `Ctrl+T` open a visible Windows Terminal (or `cmd`) window in the panel's directory, with and without Windows Terminal installed
- [ ] `Enter` on a `.zip` browses it; `Ctrl+F` finds files; keys from the Keys table do not clash with Windows (`F10`, `Ctrl+Q`, `Ctrl+1`/`Ctrl+2`)
- [ ] Settings in `%APPDATA%\ncmd\ncmd.ini`; an empty `ncmd.ini` next to `ncmd.exe` makes it portable (settings, favorites saved there)

Panels:

- [ ] Window opens, two panels, columns Name | Ext | Size | Date, `..` and directories on top
- [ ] The About NiceCMD window shows logo and version, closes after 5 s; typing right after start reaches the panel; settings → *About NiceCMD…* opens it again; unticking *Show About NiceCMD at start* keeps it away at the next start
- [ ] `F1` (or the *F1 Help* button) shows the key overview, readable in your theme, scrolls with the arrows; `Esc` closes it
- [ ] Active panel's path bar is highlighted; `Tab` and mouse click switch it
- [ ] `Enter` into a directory, `Backspace` back: cursor is on the directory you left
- [ ] Jump via path bar or favorites, then `Alt+←`: back where you were, cursor on the same entry; `Alt+→` forward again (Cinnamon must not grab `Alt+←`)
- [ ] `◀` / `▶`: grey at start, tooltip names the directory; right click on `◀` lists the directories, a click jumps several steps; the mouse's thumb buttons go back / forward in the panel under the pointer
- [ ] `Alt+↓` in a panel with history: the list opens below `◀` (back entries, then *Forward*), arrows + `Enter` jump there, `Esc` closes it; in a fresh panel the status line says "No history yet"
- [ ] `Enter` / double click on a file opens it with the default app
- [ ] `Shift+Enter` on a `.txt`, a picture and a directory: sensible applications listed; the chosen one opens it; next time it is on top; *Other command…* with `gedit` works; `Esc` closes the dialog; the default app (`Enter`) is unchanged
- [ ] `Enter` on a `.zip` and a `.tar.gz` (a few hundred MB: progress dialog, Cancel leaves the panel where it was): contents shown, status says "temporary copy"; `F3` on a file inside, `F5` to the other panel copies it out; `Backspace` at the top: cursor on the archive; `Enter` again opens at once; a `.log.gz` shows the one unpacked file; after quitting no `ncmd-archives-*` left in `/tmp`
- [ ] Clicking a column header sorts; directories stay on top in both directions
- [ ] `Insert`, `Space`, `Ctrl`+click, `Shift`+click mark; marked rows are bold and coloured and readable in your theme; the cursor on a marked row shows it light red
- [ ] `Shift+↓` three times marks four items, `Shift+↑` unmarks again; `Shift+End` marks to the end; `..` is never marked
- [ ] Status line shows "n marked, size"; marking a big directory (e.g. `/usr`) shows "…" for a moment, then the size including its contents, and the window stays responsive meanwhile
- [ ] `+` with `*.txt` marks only text files, `-` unmarks
- [ ] Cursor on a `.jpg`, `+` shows `*.jpg`, `Enter` marks all JPEGs
- [ ] Cursor on `x.[1]`, `+` shows `*.[[]1]`, `Enter` marks only it; on `report.draft 2` `+` shows `*`
- [ ] `*` marks all files, `*` again all files and folders (never `..`), `*` again only the files; `-` `Enter` unmarks everything, folders too
- [ ] `Ctrl+Shift+F` (macOS `Cmd+Shift+F`; the desktop must not grab it) with `*.pdf`: only PDFs and the folders show, the status line says "Filter *.pdf · N of M items"; `*` marks only the PDFs; `Esc` shows all again; filter again, `Enter` into a folder and back: no filter
- [ ] Mark three files, `Ctrl+S` (macOS `Cmd+S`): "3 marks kept"; `F5`: marks gone; `Ctrl+Shift+S`: the three are marked again, copy them to a second target; delete one, restore: "2 marks restored · 1 missing"; the same directory in the other panel: `Ctrl+Shift+S` marks them there too; `Ctrl+S` in the built-in editor still saves
- [ ] In a git checkout: a changed file is orange, a new one green, `build/` or another ignored folder grey, a folder with a change inside orange; mark one: red bold; `F7` a folder / `F8` a file: colours follow within a second; settings → untick *Git status in file lists*: colours gone at once; a SMB/sshfs mount shows no colours and does not slow down; a project whose git directory is a `.sync*` folder shows the same colours, the `.sync*` folder itself uncoloured
- [ ] Checksum: download a file with its `SHA256SUMS` (e.g. an Ubuntu ISO), right click it → *Checksum…*: progress, then green *✓ matches (SHA256SUMS)*; copy an MD5 from a web page, *Checksum…* on a file without a sums file: MD5 computed, matches; change one digit in *Expected*: red *✗ differs*; `Enter` copies, `Esc` closes; on a folder the entry is grey
- [ ] Create link: cursor on a file, `Ctrl+Shift+F5`, `Enter`: the link appears in the other panel with the cursor on it, `ls -l` shows `../…`; untick *Relative link*: full path; mark a folder and two files: three links; again: three errors, nothing replaced; `F8` on a link leaves the file
- [ ] macOS: right click in a file list and in the `☰` menu — the shortcuts say `Cmd+…`, none says `Ctrl+…`
- [ ] Tabs: `Ctrl+N` (macOS `Cmd+N`) shows the tab bar with two tabs, go into a folder in the second, `Ctrl+Tab` (macOS: the `Ctrl` key) back to the first: its directory, cursor and `Alt+←` history are as left; right click a folder → *Open in new tab*; click a tab, `×` closes it, `Ctrl+W` closes the active one, the last stays and the bar disappears; quit with three tabs and start again: same tabs, same active one (the desktop must not grab `Ctrl+Tab` / `Ctrl+W`)
- [ ] Typing a few letters jumps to the matching file
- [ ] `Ctrl+.` and `Ctrl+H` show/hide dotfiles in both panels
- [ ] `Ctrl+U` swaps, `Ctrl+→` / `Ctrl+←` copies the path to the other panel
- [ ] Path bar: valid path jumps, invalid path shows "Not a directory" and keeps the old path
- [ ] A file created in a terminal appears in the panel within a second or two
- [ ] Large directory (e.g. `/usr/bin`) loads without freezing
- [ ] Directory without permission (e.g. `/root`) shows "Permission denied"
- [ ] `F4` opens a text file in the default editor

File operations (use a scratch directory):

- [ ] `F5` on a large file or folder (several GB): progress moves, window stays responsive, `Cancel` stops it and no `*.ncmd-part` is left
- [ ] *Settings…* → *Verify copies* on, `F5` of a file of several GB to a USB stick: the label changes to *Verifying …*, the bar reaches the end, `Cancel` during *Verifying …* leaves no `*.ncmd-part`; `F6` to the stick works; the log says *… file(s) verified*; turn it off again: copying is as fast as before
- [ ] `F5` onto existing files: conflict dialog; "Apply to all" asks only once
- [ ] Conflict dialog by keyboard only (also macOS): `A` then `S` skips all, `O` overwrites, `R` renames, `Esc` cancels; `Tab` + `Space` reach every button
- [ ] Conflict dialog: *Skip* is the highlighted default, plain `Enter` skips (never overwrites)
- [ ] `F6` to the other panel moves; `F6` + a plain name renames in place, cursor on the new name
- [ ] `F2` opens *Rename* with the cursor name, only the part before the extension selected (typing `neu` on `bild.jpg` gives `neu.jpg`), `Enter` renames, cursor on the new name; with several marks the multi-rename dialog
- [ ] Path bar: click on `home` in the path → the panel is there, cursor on your home folder; click on the last part → you can type a path; right click → *Copy path* / *Copy path to 'home'* paste the right text (Windows: click on `C:` goes to `C:\`)
- [ ] Status line without marks shows "… items · N GB free", matching `df -h` (Windows: Explorer) for that drive; on a USB stick it shows the stick's free space
- [ ] *Find files* `*.txt` in a folder with subfolders, *Mark all*: the panel says "N marked, size · M in subfolders"; `F5` to an empty folder copies all hits there
- [ ] *Find files* `*.txt` with subfolders, *Show in panel*: the panel lists `sub/x.txt` paths with icons, sizes and dates; `F3` views one, `F8` deletes one (it leaves the list), `F7`/`F2` do nothing; `Backspace` shows the folder again with the cursor on a top-level hit
- [ ] *Find files*: after a search `↓` in the *Name* field goes into the results, `Enter` there jumps to the file
- [ ] *Find files* with *Size at least* `10` MB: only big files; tick *Modified from*, pick a day in the calendar and also type one, `Enter`: only files changed since then; *at least* `5`, *at most* `1`: refused with the reason
- [ ] *Synchronize*: a scratch folder left, a copy of it on a USB stick right, change, add and delete a few files on both sides; `Ctrl+Shift+F2` (macOS `Cmd+Shift+F2`; the desktop must not grab it): the list shows exactly these; `Space`, click and *Change* switch the action, `Shift+F3` compares, `Enter` starts; again: "No differences"
- [ ] *Synchronize* → *Mirror*: `Enter` asks with the number, *No* is the default and returns to the list; *Yes*: the files are in the trash (also Windows Recycle Bin, macOS trash), on a drive without a trash they stay and are listed; a large folder: progress moves, *Cancel* deletes nothing
- [ ] *Find duplicate files*: a scratch folder with a few files over 1 MB copied into subfolders and renamed; `Ctrl+Shift+D` (macOS `Cmd+Shift+D`; the desktop must not grab it), `Enter`: exactly these groups; `Enter` on a file shows it in the panel, the window stays; *Mark all but the oldest*, then `Space` on the unmarked one is refused; `F8` asks, the marked files are in the trash (also Windows Recycle Bin, macOS trash)
- [ ] *Find duplicate files* in a large folder: progress moves, `Esc` stops and lists what was found, a second `Esc` closes
- [ ] `F6` from/to a USB stick (other filesystem): copied, then source removed
- [ ] `F7` creates a directory, cursor lands on it
- [ ] `F8` moves to the trash (visible in Nemo / Finder trash, restorable)
- [ ] `Shift+F8` warns, *No* is the default, *Yes* deletes
- [ ] Copy into a read-only directory: error list at the end, other items done

Viewer (`F3`):

- [ ] A `.py` / `.sh` / `.json` file shows colours that are readable in your theme
- [ ] A text file with umlauts from Windows (Windows-1252) shows ä ö ü correctly
- [ ] A binary file (e.g. `/usr/bin/ls`) opens in hex; `F4` toggles hex on a text file
- [ ] `F3` on `README.md` opens rendered (headings, table, links open in the browser), `F5`: source, `F5`: rendered again; `F5` to source, `F3` on another `.md` opens as source, `F5` back; `F5` on a `.txt` does nothing; quick view: *Preview* button, `F5` still copies
- [ ] A file > 10 MB shows "first 10.0 MB shown" and *Open with default app* works
- [ ] A phone photo (`.jpg`, portrait) is upright and fits the window; resizing rescales it
- [ ] A `.png` with transparency and a small icon (not enlarged) look right
- [ ] A multi-page `.pdf` scrolls through all pages; a password-protected one shows an error
- [ ] Zoom a photo and a `.pdf` with `Ctrl++`, `Ctrl+-` and `Ctrl`+wheel: sharp, scrollable, the middle stays in view; `Ctrl+0` fits again; the next file starts fitted
- [ ] Text file in the viewer (and in hex): `Ctrl++` / `Ctrl+-` / `Ctrl`+wheel change the font (macOS `Cmd++` on a German keyboard too), `Ctrl+0` back; the next viewer keeps the size
- [ ] An `.mp4` / `.mp3` starts in the default player instead of the viewer
- [ ] `Esc`, `F3` and `F10` close the viewer window; focus is back in the panel
- [ ] In the viewer window `Ctrl+F` (or `F7`), type a word: the first match is selected; `Enter` / `Shift+Enter` move on and back, wrapping; `Esc` closes the field, the next `Esc` the window
- [ ] `F3` on a `.yml` file shows it with colours; `F3` on a directory goes into it, `F3` on `..` back out
- [ ] `Shift+F4` on a file opens the editor; change, `Ctrl+S`, `F3` shows the change; a Windows (`CRLF`) file stays `CRLF`; `Esc` with changes asks; `Ctrl+F` finds and wraps; a new name creates the file; an executable script stays executable after saving, a symlink stays a symlink; `Ctrl++` and `Ctrl`+wheel make the font bigger, `Ctrl+0` resets it, the next `Shift+F4` keeps the size
- [ ] `Ctrl+Q`: other panel becomes the quick view; holding `↓` over a folder of photos/texts stays smooth
- [ ] Quick view: `Tab` into the view, arrow keys scroll, `Tab` back; `Ctrl+Q` restores the panel

Terminal:

- [ ] `Ctrl+Shift+T` opens your terminal window, already in the active panel's directory (`pwd`)
- [ ] `☰` → *External terminal* does the same
- [ ] `Ctrl+T`: the other panel becomes a shell with your prompt, `pwd` = active panel's directory
- [ ] `Ctrl+T` hide, go to another directory in the panel, `Ctrl+T`: `pwd` = the new directory (macOS too); with `vim` running it is left alone
- [ ] In the terminal `cd /tmp`: the panel shows `/tmp` (macOS too), `cd ..` puts the cursor on `tmp`, `Alt+←` goes back; after `bash` a `cd` does not move the panel
- [ ] `ls --color`, `git log` (pager), `Tab` completion, `↑` history, `Ctrl+C`, `Ctrl+R` work; umlauts type and show correctly
- [ ] `vim` and `htop` look right, react to keys, resize with the window; quit cleanly
- [ ] `Ctrl+Tab` back to the panel, `Tab` into the terminal; `Del`/`F8` in the terminal never trash a file
- [ ] `Ctrl+T` hides it, `Ctrl+T` again shows the same shell; `exit` brings the panel back
- [ ] `Ctrl+Enter` on `my file.txt` (terminal hidden): the terminal shows `'my file.txt' ` at the prompt, nothing runs, the cursor stays in the panel; `Ctrl+Shift+Enter` the full path; two marked files → both names; the desktop (Cinnamon, macOS `Cmd+Enter`) does not grab the keys
- [ ] Terminal and quick view get exactly the other panel's width; moving the divider while they are shown is kept when the panel comes back
- [ ] Drag with the mouse selects, `Ctrl+Shift+C` copies, middle click pastes; `Ctrl++`/`Ctrl+-` change the font, still so after a restart
- [ ] Right click → *Paste* and `Ctrl+Shift+V` paste in bash; a pasted two-line text waits for `Enter`; `↑` to a long command: the cursor sits after its last character
- [ ] `seq 1 2000`, then `Shift+PgUp` and the wheel scroll back to `1` (label top right); while `ping localhost` runs the scrolled view stays put; a key jumps back to the prompt; `clear` empties the scrollback
- [ ] In a file list `Ctrl++` a few times, `Ctrl`+wheel down, `Ctrl+0`: both lists change together, path bar and status line stay, it stops at 24 / 7 pt; marked rows grow too; after a restart the size is kept
- [ ] `ls -l`, then `less README.md`, scroll a few pages, `q`: the `ls` output is back and `Shift+PgUp` shows no `less` pages; same with `vim` / `htop`; the wheel scrolls inside `less`; make the terminal lower while `less` runs, `q`: the prompt is visible
- [ ] `vim x`, from another terminal `kill -9 $(pgrep -n vim)`: the screen with `$ vim x` is back with a fresh prompt, `Shift+PgUp` scrolls again; with fzf's `Ctrl+R` (if installed) the fzf screen stays until you leave it; select text in `less`, press `q`: the selection is gone
- [ ] USB stick in the drive menu → *Unmount STICK* (panel inside it goes home); the stick disappears from the menu and Nemo; `/` and Home have no such entry
- [ ] A gocryptfs folder mounted in your home shows in the drive menu; *Unmount …* releases it (`mount | grep gocryptfs` is empty); with a shell inside it, the status line says busy
- [ ] `Ctrl+Shift+V` pastes; closing ncmd with a running shell leaves no stray shell (`ps`)

Drive menu:

- [ ] `Ctrl+1` / `Ctrl+2` open the menu below the left / right `▾` button; the panel becomes active
- [ ] Plug in a USB stick: it appears with free space after reopening the menu; choosing it jumps there
- [ ] An SMB share mounted in Nemo appears and opens
- [ ] No clutter from system mounts
- [ ] *Connect to server (SSH)…* with a key-only server: panel is in your remote home; with a password server: asks, wrong password shows the error; F3, `Shift+F4` + save, F5 to local work there
- [ ] Unknown host gives the `ssh` hint; after `ssh user@host` once it connects
- [ ] German desktop: unknown host still gives the `ssh` hint; `root@host` with a password the server refuses says *Login refused*
- [ ] macOS without sshfs: *Connect to server* says what to install; with FUSE-T + sshfs (app started from the Finder): key server and password server connect into `~/.ncmd-mounts/…`, wrong password says *Login refused*, unknown host gives the `ssh` hint
- [ ] macOS: the server shows as `user@host (SSH)`, also after restarting ncmd; *Disconnect* moves the panel home, the folder in `~/.ncmd-mounts` is gone; with a file open there it says busy
- [ ] sshfs: a host with `Port` in `~/.ssh/config` connects without `:port`; a PDF from the server in the quick view (`Ctrl+Y`): *Disconnect* works the first time; server switched off: the entry still offers *Disconnect*, connecting again works
- [ ] The server shows in the drive menu as `user@host (SSH)`; *Disconnect* moves the panel home and the entry is gone; the address is offered next time
- [ ] Connect to a host that does not answer (wrong IP): the *Connecting to …* dialog shows, the window still redraws, *Cancel* / `Esc` ends it at once
- [ ] Server switched off (or network cable out) while connected: drive menu opens within about 1 s with *(SSH, not responding)* (sshfs), the status line shows `free: ?`, going there says *Not responding*; *Disconnect* releases it; connecting again later works
- [ ] `F8` a file, then *Trash (browse)*: the file is listed there
- [ ] *Open trash in file manager*: Nemo (or Finder) opens the trash; restoring there puts the file back

Favorites:

- [ ] `Ctrl+D` in a directory, group `Work / Clients`: the menu shows *Work* → *Clients* → the entry; choosing it jumps there
- [ ] *Manage favorites…*: drag an entry into another group, rename one, delete a group (asks), *OK*: the menu shows the changes; *Cancel* keeps the old ones
- [ ] *Manage favorites…* without the mouse: `Alt+↑` / `Alt+↓` move an entry, `Tab` to *Move to…* (or `Alt+M`), pick a group with the arrows + `Enter`, `Del` deletes, `Enter` = *OK*, `Esc` = *Cancel*
- [ ] A favorite on a USB stick is greyed out while the stick is unplugged and works again after plugging it in
- [ ] Break `~/.config/ncmd/favorites.json` (e.g. delete a bracket), open the menu: status line names the backup, favorites are empty

Settings:

- [ ] Change both panel directories, sort one panel by Size descending, `Ctrl+H`, resize/move the window, close ncmd
- [ ] Start ncmd without arguments: same directories, sorting, hidden files, size and position
- [ ] `ncmd /tmp`: left panel is `/tmp`, right panel as saved
- [ ] `Ctrl+,`: set the editor to `gnome-text-editor` (or *Browse…* to your editor), *OK*: `F4` opens files in it right away
- [ ] In the dialog type `nonsense-editor`: red "Command not found", *OK* greyed out; `Enter` does not close it; *Cancel* keeps the old editor
- [ ] Start directory `/nope`: red message; a valid one (*Browse…*) takes effect at the next start instead of the last used directory
- [ ] `ncmd /nope`: that panel opens the home directory, `Backspace` works there
- [ ] *Show hidden files* toggles both panels at once
- [ ] Put `editor=nonsense` into `ncmd.ini` while ncmd is closed, start: status line says it was reset, the log has a warning, `F4` uses the default app

Log:

- [ ] After copying, moving, renaming and trashing a few files, `~/.local/share/ncmd/ncmd.log` lists each with source and target
- [ ] If a box *Unexpected error* ever appears: it names the log, `Esc` closes it, ncmd stays usable, the log has a `CRITICAL Unhandled exception` trace (no way to provoke it on purpose; pytest covers it)
- [ ] Copy into a read-only directory: the error dialog names the log path; the log has one `ERROR` line per failed item
- [ ] Overwriting via the conflict dialog shows `Target exists: … -> overwrite` in the log

Mouse:

- [ ] Right click on a file: cursor jumps there, menu entries work (e.g. Copy, Delete)
- [ ] `Shift+F10` (and the `Menu` key, if the keyboard has one): the same menu opens below the cursor row, arrows + `Enter` run an entry, `Esc` closes it
- [ ] `☰` right of the path bar, on the left and the right panel: the menu opens below the button and fits on the screen, *New directory* creates it in that panel; `F9` opens the menu of the active panel (not grabbed by Cinnamon, macOS or Windows), arrows + `Enter` run an entry, `Esc` closes it
- [ ] `F12` (not grabbed by Cinnamon, macOS or Windows; on a Mac laptop `Fn+F12`) → *Manage…*: add an image program with `%F` and `ping` to an address with *Show output*; mark two pictures, `F12` `1` opens both; `F12` `2` shows the lines as they come, *Stop* ends it; a misspelt program shows an error
- [ ] `Ctrl+Shift+C` on a file, then paste in a text editor: its full path; with three marked items: three lines; right click → *Copy path* does the same
- [ ] `Ctrl+C` on two marked files, `Ctrl+V` in Explorer / Finder / Nemo: both copied; `Ctrl+C` there, `Ctrl+V` in ncmd: copied into the panel's directory (also a folder); a cut there leaves the originals; `Ctrl+V` in the same directory: a copy with a new name; `Ctrl+C` in the path bar still copies text
- [ ] Copy a folder to a USB stick, change one file on each side and add one: `Shift+F2` marks exactly the changed/new ones on each side (unchanged files are not marked despite the FAT time steps), `F5` copies them over
- [ ] `Shift+F3` on a changed text file with the same name in the other panel: both sides line up, colours match the changes, `Alt+↓`/`Alt+↑` jump, scrolling one side scrolls the other; identical copy → "identical" in the status line; two images → "differ (binary …)"
- [ ] Mark a few photos, `Ctrl+M`, pattern `Urlaub_{n:03}{ext}`: preview shows `Urlaub_001.jpg` …, *OK* renames, cursor on the first new name; a pattern without `{n}` shows "duplicate" in red and *OK* stays off
- [ ] `F6` two files to the other panel, then `Ctrl+Z` in the file list: the confirmation lists both, `Enter` puts them back, status "Undone: 2 item(s) moved back"; `Ctrl+Z` again says "Nothing to undo"; `F2` a file, `F9` shows "Undo: rename 'a' → 'b'", `Esc` in the confirmation changes nothing; `Ctrl+Z` in the built-in editor still undoes typing
- [ ] Mark a folder and two files, `Shift+F5`, accept `….zip`: the archive appears in the other panel with the cursor on it; `Enter` shows the content; again as `.tar.gz` with a symlink inside: kept as a link; Cancel during a big folder leaves no `.ncmd-part`
- [ ] `Shift+F9` on that `.zip` into a scratch folder: a folder named after the archive; again: ` (1)`; an archive with one top folder gives just that folder; the unpacked files open in LibreOffice / the image viewer
- [ ] `Alt+Enter` on a script: size, dates, owner shown; untick *Others read*, `OK`: `ls -l` shows it; octal `755`; on a folder with *Also for everything inside*: text files stay non-executable; on a symlink the rights are greyed out
- [ ] `Ctrl+F` in your home directory, *Name* `*.pdf`: results appear while searching, the window stays responsive, *Stop* works; with a *Text*: only files containing it (`äpfel` also finds `Äpfel`); `Enter` on a result: the panel shows its directory with the cursor on the file
- [ ] Drag a file to the other panel: copied; with `Shift` held at the drop: moved
- [ ] Mark several files, drag one of them: all marked files are copied
- [ ] Drag onto a directory row: lands inside that directory
- [ ] Drag a file into a mail (Thunderbird) or browser upload field: attached / uploaded
- [ ] Drag from Nemo into ncmd: copied, the original stays in Nemo
- [ ] Drag from ncmd into Nemo: copied, the original stays in ncmd
