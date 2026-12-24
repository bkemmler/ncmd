"""F1: overview of the keys in a window.

KEYS are the rows of the Keys table in README.md, word for word (tests/test_keyhelp.py keeps
them equal), written in the README's Markdown: `key` and *word*.
"""
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

KEYS = [
    ("`F1`", "this key overview (`Esc` closes it)"),
    ("`Tab`", "switch panel"),
    ("`Enter` / double click", "open directory, archive (zip / tar, browse a temporary copy), or file with default app"),
    ("`Shift+Enter`", "open with…: choose the application (last choices for this file type on top)"),
    ("`Backspace`", "parent directory (cursor lands on the directory you left)"),
    ("`Alt+←` / `Alt+→` (macOS `Cmd+[` / `Cmd+]`)",
     "back / forward through the directories this panel showed, like a browser "
     "(cursor where it was; 50 steps, not kept after closing; vanished directories are skipped); "
     "also the `◀` / `▶` buttons (right click: list) and the mouse's thumb buttons"),
    ("`Alt+↓`", "list of this panel's history (back, then forward) to jump several steps, like the right click on `◀` / `▶`"),
    ("`Ctrl+N` (macOS `Cmd+N`)", "new tab in this panel: same directory and cursor, own empty history"),
    ("`Ctrl+W` (macOS `Cmd+W`)", "close this tab (the last one stays)"),
    ("`Ctrl+Tab` / `Ctrl+Shift+Tab` (macOS: the `Ctrl` key)", "next / previous tab of this panel (round)"),
    ("`Shift+F10` / `Menu` key", "context menu of the cursor item (as with the right click)"),
    ("`F9`", "menu of the commands that need no selected file (also the `☰` button right of each path bar)"),
    ("`F12`", "menu of your own commands: `1`–`9` start the first nine, *Manage…* adds and changes them"),
    ("arrows, `PgUp`/`PgDn`, `Home`/`End`", "move cursor"),
    ("typing letters", "quick search: jump to first matching name"),
    ("`Insert`", "mark/unmark, cursor moves down"),
    ("`Space`", "mark/unmark, cursor stays"),
    ("`Ctrl`+click / `Shift`+click", "mark/unmark one / mark range"),
    ("`Shift`+`↑`/`↓`/`PgUp`/`PgDn`/`Home`/`End`",
     "mark from where you started to the cursor; going back unmarks again, earlier marks stay"),
    ("`+` / `-`", "mark files / unmark files and folders by pattern (case ignored), e.g. `*.jpg *.png` "
     "(`+` suggests the cursor file's type: `Enter` marks all of them; `-` `Enter` unmarks everything)"),
    ("`*`", "mark all files; pressed again all files and folders, then all files again"),
    ("`Ctrl+S` / `Ctrl+Shift+S` (macOS `Cmd`)",
     "keep this directory's marks / mark the kept ones again, e.g. after `F5` (until ncmd closes)"),
    ("`Ctrl++` / `Ctrl+-` / `Ctrl+0` in a list, `Ctrl`+wheel (macOS `Cmd`)",
     "font of both file lists bigger / smaller / system size, 7 to 24 pt (kept)"),
    ("`F3`", "view file in ncmd's viewer window (`Esc`, `F3` or `F10` closes it); on a directory or `..` like `Enter`"),
    ("`Ctrl+Q` (macOS `Cmd+Y`)",
     "quick view on/off: the other panel shows the file under the cursor; `Tab` moves into the view (to scroll) and back"),
    ("`F4`", "edit file: the `editor` setting, else the default app"),
    ("`Shift+F4`", "built-in editor: asks for the file (prefilled: cursor file; a new name creates it)"),
    ("`F5`", "copy to a directory (prefilled: other panel, `Alt+↓` lists the last 10 targets of `F5`/`F6`; "
             "relative paths are relative to the active panel)"),
    ("`F2`", "rename the cursor item in place (name without extension selected); with several marks multi-rename"),
    ("`F6`", "move to a directory; for a single item a plain name renames it in place"),
    ("`Ctrl+M` (macOS `Cmd+M`)", "multi-rename the marked items by a pattern (`{name}`, `{ext}`, `{n:03}`, "
     "search/replace) with a preview"),
    ("`Ctrl+Z` (macOS `Cmd+Z`)", "in a file list: undo the last rename, multi-rename or move (one step, after a "
     "confirmation)"),
    ("`F7`", "create directory"),
    ("`F8` / `Del`", "move to trash (short confirmation)"),
    ("`Shift+F8` / `Shift+Del`", "delete permanently, bypassing the trash (strong warning, default *No*)"),
    ("`Shift+F5`", "pack the marked items (else the cursor item) into a new `.zip`, `.tar.gz`, `.tar.xz`, "
     "`.tar.bz2` or `.tar` (prefilled: other panel)"),
    ("`Ctrl+Shift+F5` (macOS `Cmd+Shift+F5`)", "create a symlink to the cursor item (marks: one each) in the other "
     "panel's directory, relative by default; an existing name is never replaced"),
    ("`Shift+F9`", "unpack the marked archives (else the cursor one) into a directory (prefilled: other panel); "
     "never overwrites"),
    ("`Alt+Enter` (macOS `Cmd+I`)", "properties: size, dates, owner; change the rights (Windows: read-only, hidden)"),
    ("`Ctrl+.` or `Ctrl+H` (macOS `Cmd+Shift+.`)", "show/hide hidden files"),
    ("`Ctrl+U`", "swap panel paths"),
    ("`Ctrl+Shift+C` (macOS `Cmd+Shift+C`)",
     "copy the full paths of the marked items (else the item under the cursor) to the clipboard, one per line"),
    ("`Ctrl+C` (macOS `Cmd+C`)", "copy the marked items (else the item under the cursor) as files to the clipboard, "
     "to paste in Explorer, Finder, a Linux file manager or the other panel"),
    ("`Ctrl+V` (macOS `Cmd+V`)", "copy the files on the clipboard into this directory (a cut in another app is "
     "copied too, the originals stay); into the same directory: a copy with a new name"),
    ("`Shift+F2`", "compare directories: mark in both panels what is only on that side or newer there"),
    ("`Ctrl+Shift+F2` (macOS `Cmd+Shift+F2`)", "synchronize both panels' directories with their subfolders: "
     "preview first (`Space` changes a row, `Shift+F3` compares, `Enter` starts, `Esc` cancels)"),
    ("`Shift+F3`", "compare files side by side: two marked files, else the cursor file with the one of the same "
     "name (else the cursor file) in the other panel"),
    ("`Ctrl+F` (macOS `Cmd+F`)", "find files below the current directory (name patterns, optional text inside, size, date)"),
    ("`Ctrl+Shift+D` (macOS `Cmd+Shift+D`)", "find duplicate files below the current directory: `Space` marks copies, "
     "`Enter` shows one in the panel, `F8` moves the marked ones to the trash"),
    ("`Ctrl+Shift+F` (macOS `Cmd+Shift+F`)",
     "filter the panel: show only files matching the patterns (folders stay); empty input or `Esc` in the list shows all"),
    ("`Ctrl+,` (macOS `Cmd+,`)", "settings dialog"),
    ("`Ctrl+T` (macOS `Cmd+T`)",
     "docked terminal on/off: a shell in the active panel's directory takes the place of the other panel (see below)"),
    ("`Ctrl+Enter` (macOS `Cmd+Enter`)", "name of the marks (else the cursor item) to the docked terminal's prompt, "
     "quoted; nothing runs"),
    ("`Ctrl+Shift+Enter` (macOS `Cmd+Shift+Enter`)", "the same with full paths (on `..`: the current directory)"),
    ("`Ctrl+Shift+T` (macOS `Cmd+Shift+T`)",
     "open an external terminal window in the active panel's directory (Linux: `x-terminal-emulator`, "
     "i.e. the terminal chosen via Debian alternatives; macOS: Terminal.app)"),
    ("`Ctrl+1` / `Ctrl+2` (macOS `Cmd`)",
     "drive menu for the left / right panel (also the `▾` button left of each path bar)"),
    ("`Ctrl+D` (macOS `Cmd+D`)", "add the active panel's directory to the favorites"),
    ("`Ctrl+→` / `Ctrl+←`", "right / left panel opens the other panel's cursor directory (or its path)"),
    ("path bar", "type a path + `Enter` to jump there; click a parent part of the path to go there, right click: *Copy path*"),
]

TERMINAL = [
    ("every key", "goes to the shell, incl. `Tab` (completion), `Del`, `F1`–`F12`, `Ctrl+C`; ncmd's keys do not fire"),
    ("`Ctrl+Tab` (macOS: the `Ctrl` key)", "back to the panel; `Tab` in the panel goes into the terminal again"),
    ("`Ctrl+T`", "hide the terminal, the shell keeps running; `Ctrl+T` again shows it"),
    ("`Ctrl+Shift+V` / `Shift+Insert`", "paste"),
    ("mouse drag / double click", "select text / a word; `Ctrl+Shift+C` copies it, middle click pastes it"),
    ("`Shift+PgUp` / `Shift+PgDn`, wheel", "scroll back through the last 5000 lines; typing returns to the prompt"),
    ("`Ctrl++` / `Ctrl+-` / `Ctrl+0`, `Ctrl`+wheel", "font bigger / smaller / default (kept)"),
    ("`exit`", "close the shell, the panel comes back"),
]

VIEWER = [
    ("`Esc` / `F3` / `F10`", "close the viewer window (`Esc` closes an open find field first)"),
    ("`Ctrl+F` / `F7`", "find in the text; `Enter` next, `Shift+Enter` previous (viewer window, not the quick view)"),
    ("`F4`", "text ↔ hex (in the quick view: the *Hex* button)"),
    ("`F5`", "`.md` files: rendered ↔ source Markdown, kept for the next file (in the quick view: the *Preview* button)"),
    ("`Ctrl++` / `Ctrl+-` / `Ctrl+0`, `Ctrl`+wheel",
     "text and hex: font bigger / smaller / default (kept); images and PDFs: zoom in / out / fit to the window"),
]

EDITOR = [
    ("`Ctrl+S` / `F2`", "save (same encoding and line ends)"),
    ("`Ctrl+F`", "find; `Enter`/`F3` next, `Shift+Enter`/`Shift+F3` previous, `Esc` closes the find field"),
    ("`Esc` / `F10`", "close the editor (asks about unsaved changes)"),
    ("`Ctrl++` / `Ctrl+-` / `Ctrl+0`, `Ctrl`+wheel", "font bigger / smaller / default (kept)"),
]

NOTES = ["On macOS every `Ctrl` shortcut is `Cmd`.",
         "F5–F8 act on the marked items, or on the item under the cursor if nothing is marked."]


def to_html(text):
    """README Markdown → HTML: `code` bold monospace, *word* italic (not inside code: `*.jpg`)."""
    parts = html.escape(text, quote=False).split("`")
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = f"<code><b>{part}</b></code>"
        else:
            words = part.split("*")
            parts[i] = "".join(f"<i>{w}</i>" if j % 2 else w for j, w in enumerate(words))
    return "".join(parts)


def page():
    def table(title, rows):
        cells = "".join(f"<tr><td style='padding:2px 12px 2px 0' nowrap>{to_html(k)}</td><td>{to_html(a)}</td></tr>"
                        for k, a in rows)
        return f"<h3>{title}</h3><table>{cells}</table>"
    notes = "".join(f"<p>{to_html(n)}</p>" for n in NOTES)
    return (table("Panels", KEYS) + notes + table("Docked terminal", TERMINAL) + table("Viewer (F3)", VIEWER)
            + table("Editor (Shift+F4)", EDITOR))


def show(parent):
    """Non-modal window, so it can stay open next to ncmd; Esc or Close shuts it."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("ncmd keys")
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    view = QTextBrowser()
    view.setHtml(page())
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.rejected.connect(dialog.reject)
    layout = QVBoxLayout(dialog)
    layout.addWidget(view)
    layout.addWidget(buttons)
    dialog.resize(min(900, parent.width()), parent.height())
    dialog.show()
    view.setFocus()  # arrows/PgDn scroll at once
    return dialog
