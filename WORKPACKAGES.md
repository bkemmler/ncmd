# ncmd — Work packages

Work packages (WP) derived from `CONCEPT.md`. Each WP is small enough for one session,
ends with its own tests (where testable) and one git commit. Work them in order;
dependencies are listed where the order matters.

Status: 🔧 code written, not tested · ⬜ open. Done packages (✅) move to `WORKPACKAGES.done.md`.

## Stage 8 — Fixes and comfort (v1.4.0, v1.5.0, v1.6.0)

| WP | Status | Content | Done when |
|---|---|---|---|
| WP41b SSH connect on Windows | ⬜ | `net use Z: \\sshfs.r\user@host[!port]` (first free letter from Z: down; root, then `/home/<user>` as on Linux), password via `*` on stdin only (never on the command line, never stored: if `net use` does not read stdin, WP41b is dropped and the README hint stays), `net use Z: /delete`. Needs WinFsp + SSHFS-Win and a test on a real PC | — |

## Stage 11 — Search, sync, queue (v2.1.0, v2.2.0, v2.3.0)

All decided in the grill of 2026-12-22. New keys are free in ncmd; each also gets an entry in the
context menu or, without a selected file, in the `☰` menu (WP87; macOS `Cmd` instead of `Ctrl`), and a manual check that Cinnamon, macOS and Windows do not grab it.
2.1.0: WP80–WP82 · 2.2.0: WP83–WP85, WP87 · 2.3.0: WP86 alone (it changes how every file job runs).

| WP | Status | Content | Done when |
|---|---|---|---|
| WP84 User commands (v2.2.0) | 🔧 | Code done (`usercmd.py`). `F12` (`F9` went to the `☰` menu, WP87; also an entry there) opens a menu of own commands, the first nine by `1`–`9`, last entry *Manage…* (add, change, delete, sort; like the favorites dialog). Stored in `commands.json`, written atomically. Started without a shell (arguments split as in `split_command`), in the panel's directory. `%f` cursor file, `%F` marks (else the cursor file), `%d` this directory, `%D` the other panel's, `%%` a percent sign; full paths, each file one argument; nothing is appended without a placeholder. ncmd does not wait. Checkbox *show output* per command (default off): on → window with the output and *Stop*; off → only a failure (exit code, not found) is reported with its output. Hidden commands go on when ncmd closes. No freely chosen keys. Packed app: the system's environment (`main.restore_env`) | pytest: placeholders, names with spaces / quotes / `;` / `%` stay one argument, `%F` without marks, no placeholder, order and keys `1`–`9`, exit code and missing program reported, *Stop*, file kept and damaged file survived |
| WP85 Find duplicate files (v2.2.0) | 🔧 | Code done (`dupes.py`). `Ctrl+Shift+D`, also in the `☰` menu: active panel's directory with subfolders, checkbox *also the other panel*; smallest size (default 1 MB), hidden files and *Exclude* as in WP83. By size first, then checksum; in a worker with *Cancel*. Empty files, symlinks and hard links to the same file are no duplicates; the same file reached through both panels counts once. Own window with groups, most wasted space first: `Space` marks, `Enter` goes to the file in the panel, `F8` moves the marks to the trash. Nothing marked at first; button *Mark all but the oldest*. At least one file of each group always stays unmarked | pytest: same size but other content, hard link, symlink, empty file, nested panels, smallest size, exclude, last copy cannot be marked, all but the oldest, trash, cancel |
| WP86 File jobs in the background (v2.3.0) | ⬜ | The progress dialog gets a button *In background*; without it everything stays as today. One job at a time, the others wait in line: copy, move, pack, unpack, sync (WP83). While one runs in the background, a new one lines up without a progress dialog. Trash, renames and undo stay as they are. Progress in the status line; conflict questions and errors do not pop up: the job waits, the status line shows "question" / "3 errors" clearly, a click or `Ctrl+J` opens it. `Ctrl+J`: list of running and waiting jobs with progress, cancel each, show errors; no pause, no reordering. Closing ncmd asks: *Back* (default) or *Cancel jobs and quit*; the line is not saved. *Disconnect* / unmount refused while a job uses that drive. `Ctrl+Z` blocked while a job runs, then valid for the move that finished last. To change: `jobs.run_job` is synchronous today, and undo step, unmarking, git refresh and cursor all follow its return; only the modal dialog keeps jobs apart | pytest: order, second job waits, cancel running / waiting, conflict waits without a dialog, errors at the end, close question, disconnect refused, undo blocked then right, unmark and git refresh after the end, foreground job as before |
