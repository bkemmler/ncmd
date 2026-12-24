"""Main window: two panels side by side, function key bar, window-wide shortcuts.

Usage: ncmd [LEFT_DIR] [RIGHT_DIR]
"""
import logging
import os
import shlex
import shutil
import stat
import subprocess
import sys

from PySide6.QtCore import QFile, QProcess, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from . import (about, applog, archive, checksum, compare, dupes, editor, favorites, fileops, jobs, keyhelp, multirename,
               openwith, props, search, settingsdlg, sync, syncdlg, term, usercmd, viewer)
from .panel import Panel, menu_label, set_list_font, split_name
from .settingsdlg import settings, split_command

MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"
log = logging.getLogger(__name__)
MTIME_SLACK = 2  # seconds: FAT (USB sticks) stores times in 2 s steps
COPY_RECENT = 10  # F5/F6 target directories offered in the dialog (setting copy_recent)


def _differs(mine, other):
    """Compare directories: is this entry missing on the other side, newer there, or same time but other size?
    Directories count only when missing; symlinks are compared as links, not followed."""
    if other is None:
        return True
    if mine.is_dir(follow_symlinks=False) or other.is_dir(follow_symlinks=False):
        return False
    a, b = mine.stat(follow_symlinks=False), other.stat(follow_symlinks=False)
    if abs(a.st_mtime - b.st_mtime) <= MTIME_SLACK:
        return a.st_size != b.st_size  # same time, different content: mark both, the user decides
    return a.st_mtime > b.st_mtime


def terminal_command(cwd):
    """(program, args) of the external terminal; it starts in cwd (also passed as working dir)."""
    if MAC:
        return "open", ["-a", "Terminal", cwd]
    if WIN:  # Windows Terminal if installed, else the classic console
        return ("wt.exe", ["-d", cwd]) if shutil.which("wt.exe") else ("cmd.exe", ["/k"])
    return "x-terminal-emulator", []  # Debian's alternatives pick the user's terminal


class LinkDialog(QDialog):
    """WP58: where the link goes, relative or absolute; Create on Enter, Esc cancels."""

    def __init__(self, label, start, relative, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create link")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(label))
        self.edit = QLineEdit(start)
        layout.addWidget(self.edit)
        self.relative = QCheckBox("&Relative link (still works when both are moved together)")
        self.relative.setChecked(relative)
        layout.addWidget(self.relative)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        create = buttons.addButton("&Create", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        create.setDefault(True)  # after it sits in the dialog, else Cancel would win on Enter
        self.edit.setFocus()


class MainWindow(QMainWindow):
    def __init__(self, left=None, right=None):
        super().__init__()
        self.setWindowTitle("ncmd")
        s = settings()
        problems = settingsdlg.repair(s)  # hand-edited ncmd.ini: bad values fall back to defaults
        for p in problems:
            log.warning("Invalid setting reset to default: %s", p)
        if not self.restoreGeometry(s.value("geometry", b"")):
            self.resize(1200, 700)
        home = os.path.expanduser("~")

        def start_dir(arg, side):  # command line, fixed start dir, last used dir if it still exists, home
            saved = s.value(f"{side}/path", "")
            return arg or s.value(f"{side}/start", "") or (saved if os.path.isdir(saved) else home)

        self.left, self.right = Panel(start_dir(left, "left")), Panel(start_dir(right, "right"))
        for side, panel, arg in (("left", self.left, left), ("right", self.right, right)):
            if not (arg or s.value(f"{side}/start", "")):  # WP70: a fixed start directory means one tab
                tab = str(s.value(f"{side}/tab", 0))
                panel.restore_tabs(s.value(f"{side}/tabs", [], type=list), int(tab) if tab.isdigit() else 0)
            panel.view.sortByColumn(int(s.value(f"{side}/sort_column", 0)),
                                    Qt.SortOrder(int(s.value(f"{side}/sort_order", 0))))
            if s.value("show_hidden", False, type=bool):
                panel.toggle_hidden()
        if s.contains("list_font_size"):  # repair() above removed values outside the limits
            set_list_font((self.left, self.right), s.value("list_font_size", type=int))
        self.active = self.left
        self._undo = None  # (kind "rename"/"move", [(old, new)], removed dirs, replaced targets), WP68
        for panel in (self.left, self.right):
            panel.view.focused.connect(lambda p=panel: self.set_active(p))
            panel.view.tab_pressed.connect(self.switch_panel)
            panel.view.customContextMenuRequested.connect(lambda pos, p=panel: self.context_menu(p, pos))
            panel.menu_button.clicked.connect(lambda _=False, p=panel: self.dir_menu(p))
            panel.view.dropped.connect(self.drop)
            panel.view.zoomed.connect(self.zoom_lists)
            # only in the file list: the editor, path bar and terminal keep their own Ctrl+Z
            QShortcut(QKeySequence("Ctrl+Z"), panel.view, self.undo).setContext(Qt.WidgetShortcut)
            QShortcut(QKeySequence("Ctrl+Shift+F"), panel.view, panel.ask_filter).setContext(Qt.WidgetShortcut)
            QShortcut(QKeySequence("Ctrl+S"), panel.view, panel.keep_marks).setContext(Qt.WidgetShortcut)
            QShortcut(QKeySequence("Ctrl+Shift+S"), panel.view, panel.restore_marks).setContext(Qt.WidgetShortcut)
            QShortcut(QKeySequence("Ctrl+N"), panel.view, lambda p=panel: p.new_tab()).setContext(Qt.WidgetShortcut)
            QShortcut(QKeySequence("Ctrl+W"), panel.view, lambda p=panel: p.close_tab()).setContext(Qt.WidgetShortcut)
            for k in ("Return", "Enter"):  # Enter = keypad
                QShortcut(QKeySequence("Ctrl+" + k), panel.view, self.to_terminal).setContext(Qt.WidgetShortcut)
                QShortcut(QKeySequence("Ctrl+Shift+" + k), panel.view,
                          lambda: self.to_terminal(True)).setContext(Qt.WidgetShortcut)
            panel.view.selectionModel().currentChanged.connect(lambda *_: self._quick_timer.start())

        # Quick view: takes the place of the other panel and shows the active panel's cursor item.
        self.quick = viewer.Viewer()
        self.quick.hex_shortcut.setEnabled(False)  # would be ambiguous with the window's F4 (edit)
        self.quick.md_shortcut.setEnabled(False)  # and F5 (copy)
        self.quick.hide()
        back = QShortcut(QKeySequence("Tab"), self.quick, lambda: self.active.view.setFocus())
        back.setContext(Qt.WidgetWithChildrenShortcut)  # PySide ignores context= in the constructor
        self.quick_hidden = None  # the panel the quick view replaces while it is on
        self._quick_timer = QTimer(self, singleShot=True, interval=100)  # holding an arrow key stays smooth
        self._quick_timer.timeout.connect(self._quick_follow)
        self.term = None  # docked terminal, created on the first Ctrl+T, kept while hidden
        self.term_hidden = None  # the panel the terminal replaces while it is on

        self.splitter = splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.left)
        splitter.addWidget(self.right)
        splitter.addWidget(self.quick)
        splitter.setChildrenCollapsible(False)

        fbar = QHBoxLayout()
        fbar.setSpacing(2)
        # Label, key, handler; handler None = not implemented yet (button disabled).
        fkeys = (("F1 Help", "F1", lambda: keyhelp.show(self)),
                 ("F2 Rename", "F2", self.rename_item),
                 ("F3 View", "F3", self.view),
                 ("F4 Edit", "F4", self.edit),
                 ("F5 Copy", "F5", self.copy_items),
                 ("F6 Move", "F6", self.move_items),
                 ("F7 MkDir", "F7", self.mkdir),
                 ("F8 Delete", "F8", self.trash))
        for label, key, handler in fkeys:
            button = QPushButton(label)
            button.setFocusPolicy(Qt.NoFocus)
            button.setEnabled(handler is not None)
            if handler:
                button.clicked.connect(self._command(handler))
                self._shortcut(key, handler)
            fbar.addWidget(button)

        self._shortcut("Shift+F4", self.edit_builtin)
        self._shortcut("Shift+F8", self.delete_permanently)
        # Del like F8; the path bar still gets Del, QLineEdit claims it via ShortcutOverride.
        self._shortcut("Del", self.trash)
        self._shortcut("Shift+Del", self.delete_permanently)
        for k in ["Ctrl+Shift+."] if MAC else ["Ctrl+H", "Ctrl+."]:  # macOS Cmd+. = cancel
            self._shortcut(k, self.toggle_hidden)
        self._shortcut("Ctrl+U", self.swap_panels)
        self._shortcut("Ctrl+T", self.toggle_terminal)
        self._shortcut("Ctrl+Shift+T", self.terminal)
        self._shortcut("Ctrl+Shift+C", self.copy_path)
        self._shortcut("Shift+F2", self.compare_dirs)
        self._shortcut("Ctrl+Shift+F2", self.sync_dirs)
        self._shortcut("Shift+F3", self.compare_files)
        self._shortcut("Ctrl+M", self.multi_rename)  # Total Commander's key; macOS Cmd+M = minimize, untested
        # Cinnamon grabs Alt+F5/Alt+F9 (the Total Commander pack/unpack keys), so Shift instead.
        self._shortcut("Shift+F5", self.pack)
        self._shortcut("Ctrl+Shift+F5", self.make_link)  # free in Cinnamon (it has Alt+F5, Ctrl+Alt+F5)
        self._shortcut("Shift+F9", self.unpack)
        for k in ["Ctrl+I"] if MAC else ["Alt+Return", "Alt+Enter"]:  # macOS: Cmd+I like Finder's Get Info
            self._shortcut(k, self.properties)
        for k in ("Shift+Return", "Shift+Enter"):  # Enter = default app, Shift+Enter = pick one
            self._shortcut(k, self.open_with)
        self._shortcut("Ctrl+F", self.find_files)  # Cinnamon grabs Alt+F7 (the NC key)
        self._shortcut("Ctrl+Shift+D", self.find_duplicates)
        self._shortcut("Ctrl+D", lambda: favorites.add_dialog(self, self.active.cwd))
        self._shortcut("Ctrl+,", self.edit_settings)  # Cmd+, on macOS, the usual Preferences key
        # Cinnamon grabs Alt+F1/Alt+F2, so the NC drive keys become Ctrl+1/Ctrl+2.
        self._shortcut("Ctrl+1", lambda: self.left.isVisible() and self.left.drive_menu())
        self._shortcut("Ctrl+2", lambda: self.right.isVisible() and self.right.drive_menu())
        self._shortcut("Shift+F10", self.keyboard_menu)  # laptops often lack the Menu key
        self._shortcut("F9", lambda: self.dir_menu(self.active))
        self._shortcut("F12", self.user_commands)
        self._shortcut("Ctrl+Y" if MAC else "Ctrl+Q", self.toggle_quick)  # Qt maps Ctrl to Cmd on macOS
        self._shortcut("Ctrl+Right", lambda: self.other_takes_path(self.right))
        self._shortcut("Ctrl+Left", lambda: self.other_takes_path(self.left))

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(splitter)
        layout.addLayout(fbar)
        self.setCentralWidget(central)
        self.set_active(self.left)
        self.left.view.setFocus()
        if problems:
            self.left.status.setText(f"Invalid settings reset to defaults: {'; '.join(problems)}")

    def closeEvent(self, e):
        s = settings()
        s.setValue("geometry", self.saveGeometry())
        s.setValue("show_hidden", self.left.show_hidden)
        for side, panel in (("left", self.left), ("right", self.right)):
            header = panel.view.header()
            s.setValue(f"{side}/path", panel.cwd)
            s.setValue(f"{side}/tabs", panel.tab_paths())
            s.setValue(f"{side}/tab", panel.tab)
            s.setValue(f"{side}/sort_column", header.sortIndicatorSection())
            s.setValue(f"{side}/sort_order", header.sortIndicatorOrder().value)
        s.sync()
        if s.status() != QSettings.NoError:  # never block closing over it, just say so
            log.error("Could not save settings to %s", s.fileName())
        if self.term:
            self.term.close_shell()
        for window in self.findChildren(usercmd.OutputWindow):
            window.quit()
        super().closeEvent(e)

    def _command(self, handler):
        """handler, after a path typed without Enter is gone: it acts on the panels' directories."""
        def run():
            self.left.show_path()
            self.right.show_path()
            handler()
        return run

    def _shortcut(self, key, handler):
        action = QAction(self)
        action.setShortcut(QKeySequence(key))
        action.triggered.connect(self._command(handler))
        self.addAction(action)

    @property
    def other(self):
        return self.right if self.active is self.left else self.left

    def set_active(self, panel):
        self.active = panel
        self.left.set_active(panel is self.left)
        self.right.set_active(panel is self.right)

    def zoom_lists(self, step):
        """Ctrl++ / Ctrl+- / Ctrl+0 in a file list: both lists one point bigger, smaller, system size; kept."""
        system = QApplication.font(self.left.view).pointSize()  # Windows themes give item views their own font
        system = system if system > 0 else 10  # -1: font set in pixels
        now = self.left.view.font().pointSize()
        size = system if step == 0 else (now if now > 0 else system) + step
        settings().setValue("list_font_size", set_list_font((self.left, self.right), size))

    def switch_panel(self):
        if self.quick_hidden:  # Tab moves between the panel and the quick view (to scroll it)
            self.quick.stack.currentWidget().setFocus()
            return
        if self.term_hidden:  # back from the terminal: Ctrl+Tab (Tab is shell completion there)
            self.term.setFocus()
            return
        target = self.other  # setFocus() below already flips self.active via the focused signal
        target.view.setFocus()
        self.set_active(target)

    def toggle_terminal(self):
        """Ctrl+T: docked terminal in place of the other panel; its shell lives on while hidden."""
        if not term.SUPPORTED:
            return self.terminal()
        if self.term_hidden:
            return self._hide_terminal()
        if self.quick_hidden:  # both use the other panel's place
            self.toggle_quick()
        if self.term is None:
            try:
                self.term = term.Terminal(self.active.cwd)
            except OSError as e:
                return self._error("Terminal", f"Could not start the shell: {e}")
            self.term.finished.connect(self._terminal_finished)
            self.term.leave.connect(lambda: self.active.view.setFocus())
            self.term.moved.connect(self._terminal_moved)
        else:  # the kept shell goes where the panel went meanwhile
            self.term.cd(self.active.cwd)
        self.term_hidden = self.other
        self._swap(self.term_hidden, self.term)
        self.term.setFocus()

    def to_terminal(self, full=False):
        """Ctrl+Enter / Ctrl+Shift+Enter: names (paths) of the marks, else the cursor item, at the docked
        terminal's prompt, quoted, never run; the keyboard stays in the panel."""
        p = self.active
        if not term.SUPPORTED:
            return p.status.setText("No docked terminal on Windows")
        if archive.inside(p.cwd):  # the unpacked copy is temporary, changes there never reach the archive
            return p.status.setText("Not inside an opened archive")
        paths = p.selection() or ([p.cwd] if full else [])  # '..': the path variant gives the directory itself
        if not paths:
            return
        if not self.term_hidden:
            self.toggle_terminal()
            if not self.term_hidden:  # the shell did not start
                return
        # relative, not the bare name: Find files' Mark all can mark items in subfolders
        full = full or p.results is not None  # search results: a path relative to the root fits no shell directory
        self.term.insert("".join(shlex.quote(x if full else os.path.relpath(x, p.cwd)) + " " for x in paths))
        p.view.setFocus()

    def _swap(self, old, new):
        """Show new in old's place with old's width (the splitter would re-share by size hints)."""
        s = self.splitter
        width = {s.widget(i): size for i, size in enumerate(s.sizes())}  # before: insert/show re-share
        width[new], width[old] = width[old], 0
        s.insertWidget(s.indexOf(old), new)
        old.hide()
        new.show()
        s.setSizes([width.get(s.widget(i), 0) for i in range(s.count())])

    def _hide_terminal(self):
        self._swap(self.term, self.term_hidden)
        self.term_hidden = None
        self.active.view.setFocus()

    def _terminal_moved(self, path):
        """WP57: cd in the docked terminal: the visible panel goes there; after cd .. the cursor is on
        the folder the shell came from. A directory the panel cannot show leaves it in place (status line)."""
        p = self.active
        if self.term_hidden and path != p.cwd and not p.results:  # search results stay until left by hand
            p.navigate(path, select=os.path.basename(p.cwd) if os.path.dirname(p.cwd) == path else "..")

    def _terminal_finished(self):  # 'exit' in the shell: panel back, next Ctrl+T starts a new shell
        if self.term_hidden:
            self._hide_terminal()
        self.term.deleteLater()
        self.term = None

    def toggle_quick(self):
        if self.term_hidden:
            self._hide_terminal()
        if self.quick_hidden:
            self._swap(self.quick, self.quick_hidden)
            self.quick.clear()
            self.quick_hidden = None
        else:
            self.quick_hidden = self.other
            self._swap(self.quick_hidden, self.quick)
            self._quick_follow()
        self.active.view.setFocus()

    def _quick_follow(self):
        if not self.quick_hidden:
            return
        path = self.active.current_path()
        if not path or not os.path.isfile(path):
            self.quick.clear(os.path.basename(path or ""))
            return
        kind = viewer.classify(path)
        if kind == "external":  # never start a player just by moving the cursor
            self.quick.clear(f"{os.path.basename(path)}: no preview, F3 or Enter opens it")
        else:
            self.quick.open(path, kind)

    def view(self):
        """F3: viewer for files; on a directory or '..' it does what Enter does."""
        path = self.active.current_path()
        if path and os.path.isdir(path):
            self.active.open_current()
            return
        if not path or not os.path.isfile(path):
            return
        if viewer.classify(path) == "external":
            self.active.open_external(path)
        else:
            viewer.open_window(path, self)

    def terminal(self):
        """Ctrl+Shift+T: external system terminal in the active panel's directory."""
        cwd = self.active.cwd
        cmd = terminal_command(cwd)
        if WIN:  # Qt starts console programs of a GUI app with CREATE_NO_WINDOW: cmd.exe would run invisible
            try:
                ok = bool(subprocess.Popen([cmd[0], *cmd[1]], cwd=cwd, creationflags=subprocess.CREATE_NEW_CONSOLE))
            except OSError:
                ok = False
        else:
            ok = QProcess.startDetached(cmd[0], cmd[1], cwd)[0]
        if not ok:
            self.active.status.setText(f"Could not start a terminal ({cmd[0]})")
            log.error("Could not start a terminal: %s %s in %s", cmd[0], cmd[1], cwd)

    def user_commands(self):
        """F12 (WP84): menu of the user's own commands, below the active panel's ☰ button."""
        button = self.active.menu_button
        usercmd.build_menu(self, self.run_command).exec(button.mapToGlobal(button.rect().bottomLeft()))

    def run_command(self, command):
        p = self.active
        files = p.selection()
        idx = p.view.currentIndex()
        current = p.path_of(idx) if idx.isValid() and p.name_of(idx) != ".." else None
        try:
            argv = usercmd.expand(command["command"], current, files, p.cwd, self.other.cwd)
        except ValueError as e:
            return p.status.setText(f"{command['name']}: {e}")
        log.info("User command '%s' in %s: %s", command["name"], p.cwd, argv)
        try:
            usercmd.OutputWindow(command["name"], argv, p.cwd, command.get("output", False), self)
        except (OSError, ValueError) as e:
            self._error(command["name"], f"Could not start {argv[0]}: {e}")

    def edit_settings(self):
        """Ctrl+,: settings dialog; editor, hidden files and git status apply at once, start dirs at the next start."""
        dialog = settingsdlg.SettingsDialog(settings(), self.left.show_hidden, self)
        if not dialog.exec():
            return
        if dialog.hidden.isChecked() != self.left.show_hidden:
            self.toggle_hidden()
        for p in (self.left, self.right):
            p.git_refresh()

    def edit(self):
        """F4: the 'editor' setting (a command, e.g. 'code -n'), else the default app."""
        path = self.active.current_path()
        if not path or not os.path.isfile(path):
            return
        editor = split_command(settings().value("editor", "") or "")
        if not editor:
            self.active.open_external(path)
        elif not QProcess.startDetached(editor[0], editor[1:] + [path], self.active.cwd)[0]:
            self.active.status.setText(f"Could not start the editor ({editor[0]})")
            log.error("Could not start the editor: %s %s", editor, path)

    def edit_builtin(self):
        """Shift+F4: built-in editor; asks for the file name (prefilled with the cursor's file),
        a new name creates the file on the first save."""
        path = self.active.current_path()
        name = os.path.basename(path) if path and os.path.isfile(path) else ""
        text, ok = QInputDialog.getText(self, "Edit", "File to edit (a new name creates it):", text=name)
        text = text.strip()
        if not ok or not text:
            return
        path = os.path.abspath(os.path.join(self.active.cwd, os.path.expanduser(text)))
        if os.path.isdir(path):
            self.active.status.setText(f"{text} is a directory")
            return
        editor.open_window(path, self)

    def open_with(self):
        """Shift+Enter: choose the application for the item under the cursor."""
        path = self.active.current_path()
        if not path or os.path.basename(path) == "..":
            return
        status = openwith.run(self, path, self.active.cwd)
        if status:
            self.active.status.setText(status)

    # --- file operations (F5-F8): act on the marks, else the item under the cursor ---------
    @staticmethod
    def _what(paths):
        return f"'{os.path.basename(paths[0])}'" if len(paths) == 1 else f"{len(paths)} items"

    def _ask_target(self, title, label, recent=True):
        """Ask for a target, prefilled with the other panel, the last F5/F6 targets below (not checked:
        a dead network mount would freeze the dialog); relative to the active panel."""
        recent = [p for p in self._copy_recent() if p != self.other.cwd] if recent else []
        text, ok = QInputDialog.getItem(self, title, label, [self.other.cwd] + recent, 0, True)
        text = text.strip()
        if not ok or not text:
            return None, None
        return text, os.path.abspath(os.path.join(self.active.cwd, os.path.expanduser(text)))

    @staticmethod
    def _copy_recent():
        return [p for p in settings().value("copy_recent", [], type=list) if p][:COPY_RECENT]

    def _remember_target(self, path):
        """A used F5/F6 target directory, newest first; unpacked archives are temporary, so not kept."""
        if not archive.archive_of(path):
            settings().setValue("copy_recent", [path] + [p for p in self._copy_recent() if p != path][:COPY_RECENT - 1])

    def _error(self, title, err):
        log.error("%s: %s", title, err)
        QMessageBox.warning(self, title, f"{err}{applog.hint()}")

    def _run(self, title, fn, sources, *args):
        target = f" -> {args[0]}" if args else ""
        for src in sources:
            log.info("%s: %s%s", title, src, target)
        job = jobs.run_job(self, title, fn, sources, *args)
        log.info("%s: %s, %d error(s)", title, "cancelled" if job.cancelled else "finished", len(job.errors))
        if not job.cancelled:
            self._unmark(sources)
        jobs.show_errors(self, f"{title}: errors", job)
        return job

    def _unmark(self, paths):
        """Marks belong to the panel the items came from, which need not be the active one."""
        self.left.unmark(paths)
        self.right.unmark(paths)

    def _menu(self, panel):
        """Context menu: commands for the cursor item / the marks; the others are in _dir_menu."""
        free = panel.results is None  # WP71: no rename, paste, kept marks or pack in search results
        return self._build_menu(
            ("View\tF3", self.view), ("Open", panel.open_current),
            ("Open in new tab", lambda: panel.new_tab(panel.current_dir_under_cursor())),
            ("Open with…\tShift+Enter", self.open_with), ("Edit\tF4", self.edit),
            ("Edit (built-in)…\tShift+F4", self.edit_builtin), ("Copy path\tCtrl+Shift+C", self.copy_path),
            ("Copy to clipboard\tCtrl+C", panel.copy_files), ("Paste\tCtrl+V", panel.paste_files, free),
            ("Compare files\tShift+F3", self.compare_files),
            ("Keep marks\tCtrl+S", panel.keep_marks, free and bool(panel.proxy.marked)),
            ("Restore marks\tCtrl+Shift+S", panel.restore_marks, free and panel.cwd in panel.kept_marks), None,
            ("Rename\tF2", self.rename_item, free),
            ("Copy\tF5", self.copy_items),
            ("Create link…\tCtrl+Shift+F5", self.make_link,
             not (archive.inside(panel.cwd) or archive.inside(self.other.cwd))),
            ("Move / Rename\tF6", self.move_items),
            ("Multi-rename…\tCtrl+M", self.multi_rename, free),
            ("Pack…\tShift+F5", self.pack, free),
            ("Unpack…\tShift+F9", self.unpack),
            ("Checksum…", self.checksum, os.path.isfile(panel.current_path() or "")),
            ("Properties…\t" + ("Cmd+I" if MAC else "Alt+Enter"), self.properties), None,
            ("Name to terminal\tCtrl+Enter", self.to_terminal),
            ("Path to terminal\tCtrl+Shift+Enter", lambda: self.to_terminal(True)), None,
            ("Delete\tF8", self.trash), ("Delete permanently\tShift+F8", self.delete_permanently))

    def _dir_menu(self, panel):
        """☰ / F9 (WP87): commands that need no selected file."""
        free = panel.results is None  # WP71: no new directory or filter in search results
        return self._build_menu(
            ("New directory\tF7", self.mkdir, free), ("Find files…\tCtrl+F", self.find_files),
            ("Find duplicate files…\tCtrl+Shift+D", self.find_duplicates),
            ("Filter…\tCtrl+Shift+F", panel.ask_filter, free), None,
            ("Compare directories\tShift+F2", self.compare_dirs),
            ("Synchronize directories…\tCtrl+Shift+F2", self.sync_dirs),
            (self._undo_label() + "\tCtrl+Z", self.undo, bool(self._undo)), None,
            ("Terminal\tCtrl+T", self.toggle_terminal),
            ("External terminal\tCtrl+Shift+T", self.terminal),
            ("User commands…\tF12", self.user_commands), None,
            ("Settings…\tCtrl+,", self.edit_settings))

    def _build_menu(self, *entries):
        """Entries: (label, handler[, enabled]), None = separator."""
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for entry in entries:
            if entry:
                menu.addAction(menu_label(entry[0]), entry[1]).setEnabled(entry[2] if len(entry) > 2 else True)
            else:
                menu.addSeparator()
        return menu

    def context_menu(self, panel, pos):
        # The press already moved the cursor to the clicked row; the menu acts like the F-keys.
        panel.view.setFocus()
        self.set_active(panel)
        panel.show_path()
        self._menu(panel).exec(panel.view.viewport().mapToGlobal(pos))

    def dir_menu(self, panel):
        panel.view.setFocus()
        self.set_active(panel)  # the commands act on the active panel
        panel.show_path()  # ... and on its directory, not on a path typed without Enter
        self._dir_menu(panel).exec(panel.menu_button.mapToGlobal(panel.menu_button.rect().bottomLeft()))

    def keyboard_menu(self):
        """Shift+F10: the context menu under the cursor row of the active panel."""
        view = self.active.view
        rect = view.visualRect(view.currentIndex())
        self.context_menu(self.active, rect.bottomLeft() if rect.isValid() else view.viewport().rect().topLeft())

    def drop(self, paths, dest, move):
        job = self._run("Move" if move else "Copy", fileops.move if move else fileops.copy, paths, dest)
        if move and job.moved:  # nothing moved: the previous undo step stays
            self._undo = ("move", job.moved, job.removed_dirs, job.replaced)

    # --- undo the last rename / move (WP68): one step, this session, Ctrl+Z in a file list ---------
    def _undo_label(self):
        if not self._undo:
            return "Undo"
        kind, pairs = self._undo[:2]
        if len(pairs) == 1:
            old, new = (favorites.menu_name(os.path.basename(p)) for p in pairs[0])
            return f"Undo: rename '{old}' → '{new}'" if kind == "rename" else f"Undo: move '{new}'"
        return f"Undo: {kind} {len(pairs)} items"

    def undo(self):
        """Put the last rename/multi-rename/move back after a confirmation; then the step is gone."""
        if not self._undo:
            return self.active.status.setText("Nothing to undo")
        kind, pairs, removed, replaced = self._undo
        lines = [f"{os.path.basename(new)} → {old}" for old, new in pairs]
        if len(lines) > 10:
            lines = lines[:10] + [f"… and {len(lines) - 10} more"]
        warnings = [f"{os.path.basename(p)} had replaced an existing file; that one cannot come back."
                    for p in replaced]
        box = QMessageBox(QMessageBox.Question, "Undo",
                          f"{'Rename' if kind == 'rename' else 'Move'} {len(pairs)} item(s) back?", parent=self)
        box.setInformativeText("\n".join(warnings + [""] * bool(warnings) + lines))
        yes = box.addButton("Undo", QMessageBox.AcceptRole)
        box.setEscapeButton(box.addButton(QMessageBox.Cancel))
        box.setDefaultButton(yes)
        box.exec()
        if box.clickedButton() is not yes:
            return
        self._undo = None
        done = []
        if kind == "rename":  # two steps via temporary names, so swapped names come back too
            job = jobs.run_job(self, "Undo", lambda job: done.extend(
                multirename.apply([(new, os.path.basename(old)) for old, new in pairs], job)))
            for old, new in pairs:
                if old in done:
                    log.info("Undo rename: %s -> %s", new, old)
        else:  # a conflict that appeared meanwhile is skipped, never asked
            job = jobs.run_job(self, "Undo", lambda job: done.extend(fileops.move_back(pairs, removed, job)),
                               ask=lambda *_: (fileops.SKIP, True))
        log.info("Undo: %s, %d back, %d error(s)", "cancelled" if job.cancelled else "finished",
                 len(done), len(job.errors))
        self.active.clear_marks()
        if done and os.path.normpath(os.path.dirname(done[0])) == os.path.normpath(self.active.cwd):
            self.active.select(os.path.basename(done[0]))
        self.active.status.setText(f"Undone: {len(done)} item(s) {'renamed' if kind == 'rename' else 'moved'} back")
        jobs.show_errors(self, "Undo: errors", job)

    def copy_path(self):
        """Ctrl+Shift+C: full paths of the marks (else the cursor item) to the clipboard, one per line."""
        paths = self.active.selection()
        if paths:
            QApplication.clipboard().setText("\n".join(paths))
            self.active.status.setText(f"Copied {len(paths)} path(s)")

    def compare_dirs(self):
        """Shift+F2: mark in each panel what is missing on the other side or newer than there."""
        if self.left.cwd == self.right.cwd:
            self.active.status.setText("Both panels show the same directory")
            return
        if self.left.results or self.right.results:  # marks would land on files the list does not show
            self.active.status.setText("Compare directories: not in search results (Backspace first)")
            return
        try:
            left, right = (self._entries(p) for p in (self.left, self.right))
            for panel, mine, other in ((self.left, left, right), (self.right, right, left)):
                marks = {e.path for name, e in mine.items() if _differs(e, other.get(name))}
                panel.set_marks(marks)
                panel.status.setText(f"{len(marks)} newer/only here")
        except OSError as e:
            log.warning("compare failed: %s", e)
            self.active.status.setText(f"Could not compare: {e.strerror} ({e.filename})")

    def sync_dirs(self):
        """Ctrl+Shift+F2 (WP83): make both panels' directories the same, with a preview."""
        left, right = self.left.cwd, self.right.cwd
        refuse = ("not in search results (Backspace first)" if self.left.results or self.right.results
                  else "not inside an opened archive" if archive.inside(left) or archive.inside(right)
                  else "both panels show the same directory, or one lies inside the other"
                  if fileops._inside(left, right) or fileops._inside(right, left) else "")
        if refuse:
            return self.active.status.setText(f"Synchronize: {refuse}")
        dialog = syncdlg.SyncDialog(left, right, sync.LEFT if self.active is self.left else sync.RIGHT, self)
        accepted = dialog.exec() == QDialog.Accepted
        rows = dialog.model.rows
        dialog.deleteLater()
        if not accepted:
            return
        log.info("Synchronize (%s): %s <-> %s", dialog.mode.currentData(), left, right)
        job = jobs.run_job(self, "Synchronize", sync.apply, rows, left, right, QFile.moveToTrash)
        self._unmark(job.deleted)
        text = (f"{'Synchronize cancelled' if job.cancelled else 'Synchronized'}: {job.new} new, {job.over} replaced, "
                f"{len(job.deleted)} moved to the trash")
        if job.kept:
            text += ", nothing deleted because of " + ("the cancel" if job.cancelled else "errors")
        log.info("%s, %d error(s)", text, len(job.errors))
        self.active.status.setText(text)
        jobs.show_errors(self, "Synchronize: errors", job)

    def compare_files(self):
        """Shift+F3: two marked files of the active panel, else the cursor file against the file of the
        same name in the other panel, else against the other panel's cursor file."""
        marked = self.active.marked_paths()
        if len(marked) == 2:
            pair = marked
        else:
            mine = self.active.current_path()
            other = mine and os.path.join(self.other.cwd, os.path.basename(mine))
            if other and not os.path.isfile(other):
                other = self.other.current_path()
            pair = [mine, other]
        if not all(p and os.path.isfile(p) for p in pair) or pair[0] == pair[1]:
            self.active.status.setText("Compare: mark two files, or put the cursor on a file in each panel")
            return
        log.info("Compare: %s <-> %s", *pair)
        text = compare.run(self, *pair)
        if text:
            self.active.status.setText(text)

    def multi_rename(self):
        """Ctrl+M: rename the marks (else the cursor item) by a pattern, with a preview."""
        paths = self.active.selection()
        if not paths or self.active.results:
            return
        dialog = multirename.Dialog(paths, self)
        if dialog.exec() != QDialog.Accepted:
            return
        rows = dialog.rows()
        pairs = multirename.Dialog.changes(rows)
        if any(r[2] for r in rows) or not pairs:  # the disk changed while the dialog was open
            return self._error("Multi-rename", "Nothing renamed: the names changed meanwhile, try again.")
        job = fileops.Job()
        done = multirename.apply(pairs, job)
        self._undo = ("rename", [(p, os.path.join(os.path.dirname(p), n)) for p, n in pairs
                                 if os.path.join(os.path.dirname(p), n) in done], [], [])
        self.active.clear_marks()
        if done:
            self.active.select(os.path.basename(done[0]))
            self.active.status.setText(f"Renamed {len(done)} item(s)")
        jobs.show_errors(self, "Multi-rename: errors", job)

    def find_files(self):
        """Ctrl+F: search below the active panel's directory; the chosen file is shown in that panel,
        *Mark all* marks every result there (marks are full paths, so F5/F6/F8 reach subfolders too)."""
        panel = self.active
        path = search.run(self, panel.cwd, panel.show_hidden)
        if isinstance(path, tuple):  # Show in panel (WP71)
            panel.show_results(path)
            panel.view.setFocus()
        elif isinstance(path, list):
            panel.set_name_filter("")  # a hit hidden by the filter would be marked but not shown
            panel.set_marks(map(os.path.normpath, path))
            panel.update_status()
            panel.view.setFocus()
        elif path:
            panel.navigate(os.path.dirname(path), select=os.path.basename(path))
            panel.view.setFocus()

    def find_duplicates(self):
        """Ctrl+Shift+D (WP85): window with the files of equal content below the active panel's directory."""
        root, other = self.active.cwd, self.other.cwd
        if archive.inside(root):
            return self.active.status.setText("Find duplicate files: not inside an opened archive")
        window = dupes.DupesDialog(root, None if other == root or archive.inside(other) else other, self)
        window.chosen.connect(self._go_to)
        window.trashed.connect(self._unmark)
        window.show()

    def _go_to(self, path):
        panel = self.active
        if not os.path.lexists(path):
            return panel.status.setText(f"No longer there: {path}")
        if not panel.show_hidden and sync.is_hidden(path):  # else the cursor would find nothing
            self.toggle_hidden()
        panel.navigate(os.path.dirname(path), select=os.path.basename(path))
        self.activateWindow()
        panel.view.setFocus()

    @staticmethod
    def _entries(panel):
        """Name -> DirEntry of the panel's level, hidden files only if the panel shows them."""
        with os.scandir(panel.cwd) as it:
            return {e.name: e for e in it if panel.show_hidden or not e.name.startswith(".")}

    def copy_items(self):
        sources = self.active.selection()
        if not sources:
            return
        _, dest = self._ask_target("Copy", f"Copy {self._what(sources)} to directory:")
        if dest is None:
            return
        if not os.path.isdir(dest):
            return self._error("Copy", f"Not a directory: {dest}")
        self._remember_target(dest)
        self._run("Copy", fileops.copy, sources, dest)

    def make_link(self):
        """Ctrl+Shift+F5 (WP58): a symlink to the cursor item (marks: one each) in the other panel's directory."""
        sources = self.active.selection()
        if not sources:
            return
        if archive.inside(self.active.cwd) or archive.inside(self.other.cwd):  # temp copies vanish
            return self.active.status.setText("Not inside an opened archive")
        single = len(sources) == 1
        start = os.path.join(self.other.cwd, os.path.basename(sources[0])) if single else self.other.cwd
        dialog = LinkDialog(f"Link to {self._what(sources)}" + (" (path and name):" if single else " in directory:"),
                            start, settings().value("link_relative", True, type=bool), self)
        if dialog.exec() != QDialog.Accepted or not dialog.edit.text().strip():
            return
        relative = dialog.relative.isChecked()
        settings().setValue("link_relative", relative)
        dest = os.path.abspath(os.path.join(self.active.cwd, os.path.expanduser(dialog.edit.text().strip())))
        if not single and not os.path.isdir(dest):
            return self._error("Create link", f"Not a directory: {dest}")
        self._run("Create link", fileops.link, sources, dest, relative)
        where = os.path.dirname(dest) if single else dest
        if where == self.other.cwd:
            self.other.select(os.path.basename(dest if single else sources[0]))

    def move_items(self):  # not 'move': that is QWidget.move
        sources = self.active.selection()
        if not sources:
            return
        single = len(sources) == 1
        label = f"Move {self._what(sources)} to directory" + (", or enter a new name:" if single else ":")
        text, dest = self._ask_target("Move / Rename" if single else "Move", label)
        if dest is None:
            return
        if os.path.isdir(dest):
            self._remember_target(dest)
            job = self._run("Move", fileops.move, sources, dest)
            if job.moved:
                self._undo = ("move", job.moved, job.removed_dirs, job.replaced)
        elif single and os.sep not in text:  # a plain name that is no directory = rename in place
            self._rename(sources[0], text)
        else:
            self._error("Move", f"Not a directory: {dest}")

    def rename_item(self):
        """F2: rename the cursor item in place (like Explorer/Finder); several marks: multi-rename."""
        sources = self.active.selection()
        if self.active.results:
            return
        if len(sources) != 1:
            return self.multi_rename()
        old = os.path.basename(sources[0])
        stem = split_name(old, os.path.isdir(sources[0]))[0]

        def select_stem():  # like Explorer/Finder: typing replaces the name, the extension stays
            for dialog in self.findChildren(QInputDialog):
                edit = dialog.findChild(QLineEdit)
                if dialog.isVisible() and edit and edit.text() == old:
                    edit.setSelection(0, len(stem))

        QTimer.singleShot(0, select_stem)  # runs once the dialog below is up
        text, ok = QInputDialog.getText(self, "Rename", f"New name for '{old}':", text=old)
        text = text.strip()
        if ok and text and text != old:
            self._rename(sources[0], text)

    def _rename(self, path, name):
        log.info("Rename: %s -> %s", path, name)
        try:
            self._undo = ("rename", [(path, fileops.rename(path, name))], [], [])
        except (OSError, ValueError) as e:
            return self._error("Rename", e)
        self.active.clear_marks()
        self.active.select(name)

    def pack(self):
        """Shift+F5: pack the marks (else the cursor item) into a new archive, by default in the other panel."""
        sources = self.active.selection()
        if not sources or self.active.results:  # hits of the same name would clash in the archive
            return
        name = os.path.basename(sources[0]) if len(sources) == 1 else os.path.basename(self.active.cwd) or "archive"
        text, ok = QInputDialog.getText(self, "Pack", f"Pack {self._what(sources)} into "
                                        "(.zip, .tar.gz, .tar.xz, .tar.bz2 or .tar):",
                                        text=os.path.join(self.other.cwd, name + ".zip"))
        text = text.strip()
        if not ok or not text:
            return
        out = os.path.abspath(os.path.join(self.active.cwd, os.path.expanduser(text)))
        if archive.kind(out) not in ("zip", "tar") or os.path.isdir(out):
            return self._error("Pack", f"Give a file name ending in .zip, .tar.gz, .tar.xz, .tar.bz2 or .tar: {out}")
        if any(fileops._inside(os.path.dirname(out), s) for s in sources):
            return self._error("Pack", "The archive cannot be placed inside a folder that is being packed.")
        if os.path.lexists(out) and QMessageBox.question(
                self, "Pack", f"{out} exists. Replace it?", QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        job = self._run("Pack", archive.pack, sources, out)
        if not job.cancelled and os.path.dirname(out) == self.other.cwd:
            self.other.select(os.path.basename(out))

    def unpack(self):
        """Shift+F9: unpack the marked archives (else the cursor one), by default into the other panel."""
        sources = [p for p in self.active.selection() if archive.kind(p) and os.path.isfile(p)]
        if not sources:
            self.active.status.setText("No archive under the cursor or marked (.zip, .tar.*, .gz, .bz2, .xz)")
            return
        _, dest = self._ask_target("Unpack", f"Unpack {self._what(sources)} into directory:", recent=False)
        if dest is None:
            return
        if not os.path.isdir(dest):
            return self._error("Unpack", f"Not a directory: {dest}")
        job = self._run("Unpack", archive.unpack, sources, dest)
        created = getattr(job, "created", [])
        for path in created:
            log.info("Unpacked: %s", path)
        if created and dest == self.other.cwd:
            self.other.select(os.path.basename(created[0]))

    def checksum(self):
        """Context menu: checksum of the cursor file (WP52)."""
        path = self.active.current_path()
        if path and os.path.isfile(path):
            checksum.show(self, path)

    def properties(self):
        """Alt+Enter (macOS Cmd+I): properties of the cursor item; OK applies changed rights."""
        path = self.active.current_path()
        if not path or os.path.basename(path) == "..":
            return
        try:
            dialog = props.PropertiesDialog(path, self)
        except OSError as e:
            return self._error("Properties", e)
        if dialog.exec() != QDialog.Accepted:
            return
        if props.WIN:
            log.info("Attributes: %s read-only=%s hidden=%s", path, dialog.readonly.isChecked(), dialog.hidden.isChecked())
            try:
                props.set_attributes(path, dialog.readonly.isChecked(), dialog.hidden.isChecked())
            except OSError as e:
                self._error("Properties", e)
            return
        mode, recursive = dialog.mode(), dialog.recursive.isChecked()  # only shown for folders
        if dialog.is_link or (mode == stat.S_IMODE(dialog.st.st_mode) and not recursive):
            return
        log.info("Rights: %s -> %o%s", path, mode, " (recursive)" if recursive else "")
        self._run("Change rights", fileops.chmod, [path], mode, recursive)

    def mkdir(self):
        if self.active.results:
            return
        name, ok = QInputDialog.getText(self, "Make directory", "Name:")
        name = name.strip()
        if not ok or not name:
            return
        log.info("Make directory: %s", os.path.join(self.active.cwd, name))
        try:
            fileops.mkdir(self.active.cwd, name)
        except (OSError, ValueError) as e:
            return self._error("Make directory", e)
        self.active.select(name)

    def trash(self):
        sources = self.active.selection()
        if not sources:
            return
        if QMessageBox.question(self, "Delete", f"Move {self._what(sources)} to the trash?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        # shortcut: runs in the GUI thread (moveToTrash is a rename); use run_job if it ever copies
        job = fileops.Job()
        for path in sources:
            log.info("Trash: %s", path)
            if not QFile.moveToTrash(path):
                job.fail(path, "Could not move to the trash (no trash on this volume? Shift+F8 deletes permanently)")
        self.active.clear_marks()
        jobs.show_errors(self, "Delete: errors", job)

    def delete_permanently(self):
        sources = self.active.selection()
        if not sources:
            return
        answer = QMessageBox.warning(
            self, "Delete permanently",
            f"Permanently delete {self._what(sources)}?\n\nThis bypasses the trash and cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self._run("Delete permanently", fileops.delete_permanently, sources)

    def toggle_hidden(self):
        self.left.toggle_hidden()
        self.right.toggle_hidden()

    def swap_panels(self):
        left, right = self.left.cwd, self.right.cwd
        self.left.navigate(right)
        self.right.navigate(left)

    def other_takes_path(self, target):
        source = self.left if target is self.right else self.right
        target.navigate(source.current_dir_under_cursor())


def restore_env(env=os.environ):
    """Packed app (PyInstaller, Linux AppImage): give started programs the system's environment again.
    PyInstaller points LD_LIBRARY_PATH at its bundled libraries (old value in *_ORIG); a shell, editor, gio,
    git or xdg-open started from ncmd would load ncmd's Qt/SSL. ncmd itself keeps them: the loader reads
    LD_LIBRARY_PATH once at process start."""
    if not getattr(sys, "frozen", False):
        return
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif getattr(sys, "_MEIPASS", "\0") in env.get("LD_LIBRARY_PATH", ""):
        del env["LD_LIBRARY_PATH"]  # there was none before PyInstaller set it


def main():
    restore_env()
    # Before the QApplication exists: Qt registers the app ID with the desktop portal on construction,
    # setting it afterwards tries a second registration ("Connection already associated ...").
    QApplication.setApplicationName("ncmd")
    QApplication.setDesktopFileName("ncmd")  # taskbar/dock groups the window under packaging/ncmd.desktop
    app = QApplication(sys.argv)
    icon = QIcon.fromTheme("system-file-manager")  # same icon as the menu entry
    app.setWindowIcon(icon if not icon.isNull() else QIcon(about.logo()))  # no icon theme: Windows
    applog.setup()  # needs the application name for its directory
    window = MainWindow(*sys.argv[1:3])
    window.show()
    if settings().value("about_at_start", True, type=bool):
        about.show(window, timeout=5000)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
