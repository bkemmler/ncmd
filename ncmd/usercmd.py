"""User commands (WP84, F12): own programs started for the panel's files, stored in commands.json next to ncmd.ini.

File format (human-editable): a list of {"name": "Pack", "command": "7z a out.7z %F", "output": true}.
No shell is involved: the command line is split first, then the placeholders are filled in, so a file name
can never become a second argument or a second command.
"""
import codecs
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .favorites import menu_name
from .settingsdlg import WIN, config_dir, load_list, save_list, split_command

log = logging.getLogger(__name__)
TITLE = "User commands"
TICK = 100  # ms between two looks at a running command
MAX_READ = 1 << 20  # bytes shown per look; a flood of output is cut, not queued
KILL_AFTER = 3000  # ms from the polite stop to the hard one
HELP = ("%f file under the cursor   %F marked files (else the one under the cursor)\n"
        "%d this directory   %D the other panel's directory   %% percent sign\n"
        'Full paths, each one argument. No shell: *, |, > and ~ need  sh -c "…"')


def file_path():
    return os.path.join(config_dir(), "commands.json")


def _check(commands):
    if not isinstance(commands, list):
        raise ValueError("expected a list of commands")
    for c in commands:
        if not (isinstance(c, dict) and isinstance(c.get("name"), str) and isinstance(c.get("command"), str)
                and isinstance(c.get("output", False), bool)):
            raise ValueError(f"not a command: {c!r}")


def load():
    return load_list(file_path(), _check)


def expand(command, current, files, here, other):
    """Command line -> argv. An argument with %F is repeated for each file. ValueError: nothing to start."""
    argv = split_command(command)
    if not argv:
        raise ValueError("The command is empty")
    argv[0] = os.path.expanduser(argv[0])
    values = {"%f": current, "%d": here, "%D": other, "%%": "%"}
    out = []
    for arg in argv:
        used = re.findall("%[fFdD%]", arg)
        if "%f" in used and not current or "%F" in used and not files:
            raise ValueError("No file under the cursor")
        for file in files if "%F" in used else [None]:
            out.append(re.sub("%[fFdD%]", lambda m: file if m[0] == "%F" else values[m[0]], arg))
    if WIN and (shutil.which(out[0]) or out[0]).lower().endswith((".bat", ".cmd")):
        # Windows runs these through cmd.exe, which reads the arguments again: a file "a&b" would start b
        bad = next((a for a in out[1:] if re.search(r'[&|<>^%"!]', a)), None)
        if bad:
            raise ValueError(f"A batch file cannot take this argument safely: {bad}")
    return out


def _start(argv, cwd):
    """-> (process, its output file opened for reading, the file's path). Raises OSError or ValueError (NUL).

    The output goes through a file, not a pipe: a hidden command goes on when ncmd closes, and writing to a
    closed pipe would end it. shortcut: the file grows without a limit, use a pipe if that ever fills a disk.
    """
    fd, path = tempfile.mkstemp(prefix="ncmd-", suffix=".log")
    try:
        process = subprocess.Popen(
            argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=fd, stderr=subprocess.STDOUT,
            start_new_session=not WIN,  # own group: Stop reaches its children, a closed terminal does not
            creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)
        return process, open(path, "rb"), path  # opened again: a shared handle would share its position too
    except (OSError, ValueError):
        os.close(fd)
        fd = None
        os.unlink(path)
        raise
    finally:
        if fd is not None:
            os.close(fd)


class OutputWindow(QDialog):
    """Runs one command and shows its output. Without show_output it stays hidden, unless the command fails."""

    def __init__(self, name, argv, cwd, show_output, parent=None):
        """Raises OSError or ValueError if the program cannot be started."""
        process, output, path = _start(argv, cwd)  # first: a failure must not leave a half-built child of parent
        super().__init__(parent)
        self.process, self.log, self.path = process, output, path
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(name)
        self.resize(760, 460)
        self.name, self.show_output, self.code = name, show_output, None
        self.stopping = self.closing = False
        self.view = QPlainTextEdit(readOnly=True, maximumBlockCount=10000)
        self.view.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.view.setTabChangesFocus(True)
        self.state = QLabel("Running…")
        self.state.setTextFormat(Qt.PlainText)
        self.stop_button = QPushButton("&Stop", autoDefault=False)
        self.stop_button.clicked.connect(self.stop)
        self.close_button = QPushButton("Close", default=True)
        self.close_button.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.state, 1)
        row.addWidget(self.stop_button)
        row.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view)
        layout.addLayout(row)

        if not WIN:  # nobody needs the name; Windows keeps an open file, it goes at the end
            os.unlink(self.path)
        self.decoder = codecs.getincrementaldecoder("oem" if WIN else "utf-8")("replace")
        self.timer = QTimer(self, interval=TICK, timeout=self.poll)
        self.timer.start()
        if show_output:
            self.show()

    def _drop_file(self):
        self.log.close()
        try:
            os.unlink(self.path)
        except OSError:  # already gone, or on Windows a child process still writes to it
            pass

    def poll(self):
        code = self.process.poll()  # before reading, so nothing written until the end is missed
        if self.show_output or code:
            self._read()
        if code is None:
            return
        self.timer.stop()
        self.code = code
        self._drop_file()
        log.info("User command '%s' ended: %s", self.name, code)
        if self.closing or not code and not self.show_output:
            self.close()
            return
        self.state.setText("Finished" if not code else "Stopped" if self.stopping else
                           f"Ended by signal {-code}" if code < 0 else f"Failed: exit code {code}")
        self.stop_button.setEnabled(False)
        self.close_button.setFocus()
        self.show()

    def _read(self):
        skip = os.fstat(self.log.fileno()).st_size - self.log.tell() - MAX_READ
        if skip > 0:
            self.log.seek(skip, os.SEEK_CUR)
            self._append(f"\n[… {skip} bytes left out …]\n")
        self._append(self.decoder.decode(self.log.read(MAX_READ)).replace("\r\n", "\n"))

    def _append(self, text):
        bar = self.view.verticalScrollBar()
        follow = bar.value() == bar.maximum()  # scrolled up to read: stay there
        cursor = QTextCursor(self.view.document())  # not the view's own: a selection survives
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        if follow:
            bar.setValue(bar.maximum())

    def stop(self):
        """Ask the command and its children to end, after KILL_AFTER force them."""
        self.stopping = True
        self.stop_button.setEnabled(False)
        self.state.setText("Stopping…")
        self._signal(hard=False)
        QTimer.singleShot(KILL_AFTER, self, lambda: self._signal(hard=True))

    def _signal(self, hard):
        if self.process.poll() is not None:
            return
        log.info("User command '%s': stop%s", self.name, " (forced)" if hard else "")
        if WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            try:
                os.killpg(self.process.pid, signal.SIGKILL if hard else signal.SIGTERM)
            except OSError as e:  # e.g. it runs as root by now
                log.warning("User command '%s' could not be stopped: %s", self.name, e)

    def reject(self):  # Esc, Close and the window's X
        if self.code is None and not self.closing:  # closing: second try, it cannot be stopped (runs as root)
            if QMessageBox.question(self, self.name, "The command is still running. Stop it?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            if self.code is None:  # it may have ended behind the question
                self.closing = True  # when it has ended
                return self.stop()
        super().reject()
        self.close()

    def quit(self):
        """ncmd closes: a command with a window ends with it, a hidden one goes on."""
        self.timer.stop()
        if self.show_output and self.code is None:
            self._signal(hard=False)
        self._drop_file()


class EditDialog(QDialog):
    def __init__(self, command=None, parent=None):
        super().__init__(parent)
        command = command or {}
        self.setWindowTitle("Change command" if command else "New command")
        self.setMinimumWidth(560)
        self.name = QLineEdit(command.get("name", ""))
        self.command = QLineEdit(command.get("command", ""), placeholderText="e.g. gimp %F")
        self.output = QCheckBox("Show &output in a window (with a Stop button)", checked=command.get("output", False))
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        help_text = QLabel(HELP)
        help_text.setTextFormat(Qt.PlainText)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QFormLayout(self)
        form.addRow("&Name:", self.name)
        form.addRow("&Command:", self.command)
        form.addRow("", self.output)
        form.addRow("", help_text)
        form.addRow("", self.message)
        form.addRow(self.buttons)
        self.name.textChanged.connect(self.check)
        self.command.textChanged.connect(self.check)
        self.check()

    def check(self):
        try:
            ok, text = bool(split_command(self.command.text())), ""
        except ValueError as e:  # unbalanced quotes
            ok, text = False, f"Invalid command: {e}"
        self.message.setText(text)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(ok and bool(self.name.text().strip()))

    def value(self):
        return {"name": self.name.text().strip(), "command": self.command.text().strip(),
                "output": self.output.isChecked()}


class ManageDialog(QDialog):
    """The list in menu order: add, change (F2 / double click), delete (Del), move (Alt+Up / Alt+Down)."""

    def __init__(self, commands, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manage user commands")
        self.resize(680, 380)
        self.view = QTreeWidget(rootIsDecorated=False)
        self.view.setHeaderLabels(["Name", "Command", "Output"])
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.view.header().setStretchLastSection(False)
        self.view.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.view.setColumnWidth(0, 200)
        self.view.setColumnWidth(2, 70)
        for command in commands:
            self._put(QTreeWidgetItem(self.view), command)
        self.view.setCurrentItem(self.view.topLevelItem(0))
        self.view.itemDoubleClicked.connect(lambda *_: self.change())
        buttons = QHBoxLayout()
        for label, slot, tip in (("&Add…", self.add, "Ins"), ("&Change…", self.change, "F2"),
                                 ("&Delete", self.delete, "Del"),
                                 ("Move &up", lambda: self.move_by(-1), "Alt+↑"),
                                 ("Move do&wn", lambda: self.move_by(1), "Alt+↓")):
            button = QPushButton(label, toolTip=tip, autoDefault=False)
            button.clicked.connect(lambda _=False, s=slot: s())
            buttons.addWidget(button)
        buttons.addStretch()
        for keys, slot in (("Ins", self.add), ("F2", self.change), ("Del", self.delete),
                           ("Alt+Up", lambda: self.move_by(-1)), ("Alt+Down", lambda: self.move_by(1))):
            QShortcut(QKeySequence(keys), self.view, slot).setContext(Qt.WidgetShortcut)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view)
        layout.addLayout(buttons)
        layout.addWidget(box)
        self.view.setFocus()

    @staticmethod
    def _put(item, command):
        item.setData(0, Qt.UserRole, command)
        for column, text in enumerate((command["name"], command["command"], "yes" if command.get("output") else "")):
            item.setText(column, text)
        item.setToolTip(1, command["command"])

    def commands(self):
        return [self.view.topLevelItem(i).data(0, Qt.UserRole) for i in range(self.view.topLevelItemCount())]

    def add(self):
        dialog = EditDialog(parent=self)
        if dialog.exec():
            item = QTreeWidgetItem(self.view)
            self._put(item, dialog.value())
            self.view.setCurrentItem(item)

    def change(self):
        item = self.view.currentItem()
        if item is None:
            return
        old = item.data(0, Qt.UserRole)
        dialog = EditDialog(old, self)
        if dialog.exec():
            self._put(item, old | dialog.value())  # keeps fields somebody added to the file by hand

    def delete(self):  # no question: Cancel of this window brings it back
        item = self.view.currentItem()
        if item is not None:
            self.view.takeTopLevelItem(self.view.indexOfTopLevelItem(item))

    def move_by(self, step):
        item = self.view.currentItem()
        row = self.view.indexOfTopLevelItem(item) + step if item else -1
        if 0 <= row < self.view.topLevelItemCount():
            self.view.takeTopLevelItem(row - step)
            self.view.insertTopLevelItem(row, item)
            self.view.setCurrentItem(item)


def manage(parent):
    commands, problem = load()
    if problem:
        QMessageBox.warning(parent, TITLE, problem)
    dialog = ManageDialog(commands, parent)
    if not dialog.exec():
        return
    try:
        save_list(file_path(), dialog.commands())
        log.info("User commands changed")
    except OSError as e:
        log.error("Could not save user commands to %s: %s", file_path(), e)
        QMessageBox.warning(parent, TITLE, f"Could not save {file_path()}:\n{e}")


class _Menu(QMenu):
    """1 to 9 start the first nine commands. Own key handling: Qt has no '&' keys in menus on macOS."""
    digits = 0

    def keyPressEvent(self, e):
        if len(e.text()) == 1 and e.text() in "123456789"[:self.digits]:
            action = self.actions()[int(e.text()) - 1]
            self.close()
            action.trigger()
        else:
            super().keyPressEvent(e)


def build_menu(parent, start):
    """The commands, the first nine with the keys 1 to 9; start(command) runs one."""
    commands, problem = load()
    if problem:
        QMessageBox.warning(parent, TITLE, problem)
    menu = _Menu(parent)
    menu.digits = len(commands)
    menu.setAttribute(Qt.WA_DeleteOnClose)
    menu.setToolTipsVisible(True)
    for number, command in enumerate(commands, 1):
        label = f"{number}  " if number < 10 else ""
        action = menu.addAction(label + menu_name(command["name"]), lambda _=False, c=command: start(c))
        action.setToolTip(command["command"])
    if commands:
        menu.addSeparator()
    menu.addAction("&Manage…", lambda: manage(parent))
    return menu
