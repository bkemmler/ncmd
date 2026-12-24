"""Find duplicate files (WP85, Ctrl+Shift+D): same size, then same SHA-256; the marked copies go to the trash.

Scan and trash_marked() run in workers and never touch Qt; the window polls the scan every TICK ms.

Data safety rules:
- one file reached by several names (hard link, both panels showing it, link) is one file, never a duplicate;
- at least one file of each group stays unmarked;
- before each deletion the file and an unmarked copy must still be as the search saw them.
"""
import logging
import os
import stat
import threading
from collections import defaultdict
from typing import NamedTuple

from PySide6.QtCore import QFile, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from . import checksum, fileops, jobs, search, sync
from .panel import format_size
from .settingsdlg import settings
from .syncdlg import RED, when

log = logging.getLogger(__name__)
TICK = 100


class File(NamedTuple):
    path: str
    size: int
    mtime: int  # ns
    key: object  # the same for all names of one file


class Group(NamedTuple):
    size: int
    files: list  # oldest first

    @property
    def wasted(self):
        return self.size * (len(self.files) - 1)


def _look(path):
    st = os.lstat(path)  # not DirEntry.stat: Windows has no file number there
    key = (st.st_dev, st.st_ino) if st.st_ino else path  # some network file systems have no file numbers
    return st.st_mode, File(path, st.st_size, st.st_mtime_ns, key)


def _now(file):
    """Its present key while size and time are as found, else None. The key itself may differ: Linux makes up
    new file numbers on FAT sticks and some network drives."""
    try:
        now = _look(file.path)[1]
    except OSError:
        return None
    return now.key if now[:3] == file[:3] else None


class Scan:
    """run() fills groups, most wasted space first; the window reads the counters meanwhile, job.cancel ends it early."""

    def __init__(self, roots, smallest=1, hidden=True, exclude=""):
        self.roots, self.smallest, self.hidden = roots, max(1, smallest), hidden  # empty files are no duplicates
        self.exclude = sync.exclude_patterns(exclude)
        self.job = fileops.Job()
        self.groups, self.seen, self.skipped, self.error = [], 0, 0, ""
        self.todo = 0  # bytes to read, once the sizes are known

    def run(self):
        try:
            found, visited = {}, set()  # key -> File, so each file counts once; folders, for nested panels
            for root in self.roots:
                self._walk(root, found, visited)
            sizes = defaultdict(list)
            for file in found.values():
                sizes[file.size].append(file)
            same_size = sorted((files for files in sizes.values() if len(files) > 1), key=lambda f: -f[0].size)
            self.todo = sum(f.size for files in same_size for f in files)
            for files in same_size:  # biggest first: a stopped search has the ones that matter
                self._compare(files)
        except fileops.Cancelled:
            pass
        except OSError as e:
            self.error = f"Could not search: {e.strerror} ({e.filename})"
        except Exception as e:  # a bug must not look like "no duplicates"
            log.exception("duplicate search failed")
            self.error = f"Could not search: {e}"
        self.groups.sort(key=lambda g: (-g.wasted, g.files[0].path))

    def _walk(self, root, found, visited):
        folders = [root]
        while folders:
            folder = folders.pop()
            real = os.path.normcase(os.path.realpath(folder))
            if real in visited:
                continue
            visited.add(real)
            try:
                names = os.listdir(folder)
            except OSError:
                if folder == root:
                    raise
                self.skipped += 1
                continue
            for name in names:
                self.job.check()
                path = os.path.join(folder, name)
                if sync.excluded(name, self.exclude) or not self.hidden and sync.is_hidden(path):
                    continue
                try:
                    mode, file = _look(path)
                    if stat.S_ISDIR(mode):
                        if not fileops.is_link(path):  # a Windows junction looks like a directory
                            folders.append(path)
                    elif stat.S_ISREG(mode):
                        self.seen += 1
                        if file.size >= self.smallest:
                            found.setdefault(file.key, file)
                except OSError:
                    self.skipped += 1

    def _compare(self, files):
        same = defaultdict(list)
        for file in files:
            try:
                checksum.compute(file.path, "sha256", self.job)
            except OSError:
                self.skipped += 1
                continue
            if _now(file):
                same[self.job.digest].append(file)
            else:
                self.skipped += 1
        self.groups += [Group(copies[0].size, sorted(copies, key=lambda f: (f.mtime, f.path)))
                        for copies in same.values() if len(copies) > 1]


def trash_marked(groups, trash, job):
    """groups: [(marked files, unmarked files)]; trash(path) -> bool. Sets job.deleted (paths)."""
    job.deleted = []
    job.total_files = sum(len(marked) for marked, _ in groups)
    job.total_bytes = sum(f.size for marked, _ in groups for f in marked)
    for marked, kept in groups:
        for file in marked:
            job.check()
            key = _now(file)
            if not key:
                job.fail(file.path, "Changed since the search, kept")
            elif not any(_now(k) not in (None, key) for k in kept):  # same key: one file by now
                job.fail(file.path, "The unmarked copies are gone or changed since the search, kept")
            elif not trash(file.path):
                job.fail(file.path, "Could not move to the trash (no trash on this volume?), kept")
            else:
                log.info("Duplicate, trash: %s", file.path)
                job.deleted.append(file.path)
                if not any(map(_now, kept)):  # e.g. a folder and its own network share
                    job.fail(file.path, "The unmarked copy vanished with it, so both were one file: restore it "
                                        "from the trash")
            job.progress(file.size, 1, file.path)


class DupesDialog(QDialog):
    """Non-modal, so the list stays while the panels show its files."""
    chosen = Signal(str)  # show this file in the panel
    trashed = Signal(list)  # paths

    def __init__(self, root, other, parent=None):
        """other: the other panel's directory, None if it cannot take part."""
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Find duplicate files")
        self.resize(860, 600)
        self.root, self.other = root, other
        self.scan = self.thread = None
        self._clear()
        place = QLabel(root)
        place.setTextFormat(Qt.PlainText)
        self.both = QCheckBox("Also the &other panel" + (f": {other}" if other else "").replace("&", "&&"))
        self.both.setEnabled(other is not None)
        self.smallest, self.unit = QLineEdit("1"), QComboBox()
        for power, name in enumerate(("KB", "MB", "GB"), 1):
            self.unit.addItem(name, 1024 ** power)
        self.unit.setCurrentText("MB")
        self.unit.setAccessibleName("Unit of the smallest size")
        self.hidden = QCheckBox("&Hidden files", checked=True)
        self.exclude = QLineEdit(settings().value("dupes_exclude", "", type=str),
                                 placeholderText='names of files and folders, e.g. node_modules *.tmp "My Backup"')
        sizes = QHBoxLayout()
        sizes.addWidget(self.smallest)
        sizes.addWidget(self.unit)
        sizes.addWidget(self.hidden)
        sizes.addStretch(1)
        form = QFormLayout()
        form.addRow("In:", place)
        form.addRow("", self.both)
        form.addRow("&Smallest size:", sizes)
        form.labelForField(sizes).setBuddy(self.smallest)
        form.addRow("&Exclude:", self.exclude)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Modified"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, 150)
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemDoubleClicked.connect(self.go)
        self.tree.currentItemChanged.connect(self._buttons)
        self.message = QLabel("Nothing is marked or deleted by the search itself")
        self.message.setTextFormat(Qt.PlainText)
        self.search_button = QPushButton("Search", default=True)
        self.search_button.clicked.connect(self.start_or_stop)
        self.mark_button = QPushButton("Mark (Space)", autoDefault=False)
        self.mark_button.clicked.connect(self.toggle)
        self.all_button = QPushButton("Mark &all but the oldest", autoDefault=False)
        self.all_button.clicked.connect(self.mark_all)
        self.go_button = QPushButton("Show in panel (Enter)", autoDefault=False)
        self.go_button.clicked.connect(self.go)
        self.trash_button = QPushButton("Trash (F8)", autoDefault=False)
        self.trash_button.clicked.connect(self.trash)
        close = QPushButton("Close", autoDefault=False)
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        for button in (self.mark_button, self.all_button, self.go_button, self.trash_button):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.search_button)
        row.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.message)
        layout.addLayout(row)
        QShortcut(QKeySequence("Space"), self.tree, self.toggle).setContext(Qt.WidgetShortcut)
        QShortcut(QKeySequence("F8"), self, self.trash)
        self.timer = QTimer(self, interval=TICK, timeout=self.poll)
        self._buttons()
        self.smallest.setFocus()
        self.smallest.selectAll()

    # --- searching ---------------------------------------------------------------
    def running(self):
        return self.timer.isActive()

    def start_or_stop(self):
        if self.running():
            self.scan.job.cancel.set()
        else:
            self.start()

    def start(self):
        try:
            smallest = search.parse_size(self.smallest.text(), self.unit.currentData())
        except ValueError:
            self._say("Smallest size: a number like 10 or 1.5, or empty", True)
            self.smallest.setFocus()
            return self.smallest.selectAll()
        roots = [self.root, self.other] if self.both.isChecked() else [self.root]
        self._clear()
        self.tree.clear()
        self.scan = Scan(roots, smallest or 1, self.hidden.isChecked(), self.exclude.text())
        self.thread = threading.Thread(target=self.scan.run, name="duplicates", daemon=True)
        self.thread.start()
        self.timer.start()
        self.search_button.setText("Stop")
        self.tree.setFocus()  # Space and Enter work on the list as soon as it is there
        self._buttons()
        self.poll()

    def poll(self):
        if self.thread.is_alive():
            scan = self.scan
            return self._say(f"Comparing… {format_size(scan.job.done_bytes)} of {format_size(scan.todo)}" if scan.todo
                             else f"Searching… {scan.seen} files")
        self.timer.stop()
        self.search_button.setText("Search")
        self._fill(self.scan.groups)

    # --- the list ----------------------------------------------------------------
    def _clear(self):
        self.groups, self.marked = [], []  # marked: for each group the numbers of its marked files
        self.count = self.bytes = 0

    def _fill(self, groups):
        self._clear()
        self.tree.clear()
        self.groups, self.marked = groups, [set() for _ in groups]
        tops = []
        for g, group in enumerate(groups):
            top = QTreeWidgetItem([f"{len(group.files)} × {format_size(group.size)}, {format_size(group.wasted)} wasted"])
            for n, file in enumerate(group.files):
                name = file.path if len(self.scan.roots) > 1 else os.path.relpath(file.path, self.root)
                item = QTreeWidgetItem(top, [name, when(file.mtime)])
                item.setData(0, Qt.UserRole, (g, n))
                item.setCheckState(0, Qt.Unchecked)
                item.setToolTip(0, file.path)
            tops.append(top)
        self.tree.addTopLevelItems(tops)
        for top in tops:
            top.setFirstColumnSpanned(True)
        self.tree.expandAll()
        if tops:
            self.tree.setCurrentItem(tops[0].child(0))
        self.found = (f"{len(groups)} group(s), {sum(len(g.files) for g in groups)} files, "
                      f"{format_size(sum(g.wasted for g in groups))} wasted" if groups else "No duplicates")
        if self.scan.skipped:
            self.found += f", {self.scan.skipped} unreadable or changed skipped"
        if self.scan.job.cancel.is_set():
            self.found += " (stopped, not everything was compared)"
        self._summary()

    def _say(self, text, warn=False):
        self.message.setText(text)
        self.message.setStyleSheet(f"color: {RED}" if warn else "")

    def _summary(self):
        self._buttons()
        if self.scan.error:
            return self._say(self.scan.error, True)
        self._say(self.found + (f" · {self.count} marked, {format_size(self.bytes)}" if self.count else ""))

    def _buttons(self, *_):
        item = self.tree.currentItem()
        self.mark_button.setEnabled(bool(self.groups))
        self.all_button.setEnabled(bool(self.groups))
        self.go_button.setEnabled(bool(item and item.parent()))
        self.trash_button.setEnabled(self.count > 0)

    # --- marking -----------------------------------------------------------------
    def _changed(self, item):
        """Every mark ends up here (Space, click on the box, buttons): the last copy is refused."""
        g, n = item.data(0, Qt.UserRole)
        on, marked = item.checkState(0) == Qt.Checked, self.marked[g]
        if on == (n in marked):
            return
        if on and len(marked) == len(self.groups[g].files) - 1:
            item.setCheckState(0, Qt.Unchecked)
            return self._say("One copy of each group has to stay unmarked", True)
        (marked.add if on else marked.remove)(n)
        self.count += 1 if on else -1
        self.bytes += self.groups[g].size if on else -self.groups[g].size
        self._summary()

    def toggle(self):
        """Space: the cursor file's new state for all selected files."""
        files = [i for i in self.tree.selectedItems() if i.parent()]
        if not files:
            return
        current = self.tree.currentItem()
        first = current if current and current.parent() and current.isSelected() else files[0]
        state = Qt.Unchecked if first.checkState(0) == Qt.Checked else Qt.Checked
        for item in sorted(files, key=lambda i: i.data(0, Qt.UserRole)[1], reverse=True):  # the oldest stays
            item.setCheckState(0, state)

    def mark_all(self):
        for g in range(len(self.groups)):
            top = self.tree.topLevelItem(g)
            top.child(0).setCheckState(0, Qt.Unchecked)  # first, else the last of the others is refused
            for n in range(1, top.childCount()):
                top.child(n).setCheckState(0, Qt.Checked)

    # --- acting ------------------------------------------------------------------
    def go(self, *_):
        item = self.tree.currentItem()
        if item and item.parent():
            g, n = item.data(0, Qt.UserRole)
            self.chosen.emit(self.groups[g].files[n].path)

    def trash(self):
        if not self.count:
            return
        if QMessageBox.question(self, "Delete", f"Move {self.count} marked file(s), {format_size(self.bytes)}, to the "
                                "trash?\n\nAt least one copy of each stays.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        chosen = [([f for n, f in enumerate(group.files) if n in marked],
                   [f for n, f in enumerate(group.files) if n not in marked])
                  for group, marked in zip(self.groups, self.marked) if marked]
        job = jobs.run_job(self, "Delete", trash_marked, chosen, QFile.moveToTrash)
        gone = set(job.deleted)
        left = [Group(g.size, [f for f in g.files if f.path not in gone]) for g in self.groups]
        self._fill([g for g in left if len(g.files) > 1])
        self._say(f"{len(gone)} moved to the trash · {self.message.text()}")
        self.trashed.emit(job.deleted)
        jobs.show_errors(self, "Delete: errors", job)

    # --- leaving -----------------------------------------------------------------
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.tree.hasFocus():
            self.go()  # not the default button: that would search again
        else:
            super().keyPressEvent(event)

    def reject(self):
        """Esc stops a running search; when idle it closes the window."""
        if self.running():
            self.scan.job.cancel.set()
        else:
            super().reject()

    def closeEvent(self, event):  # the X and Close close even while searching
        self.done(QDialog.Rejected)

    def done(self, result):
        if self.scan:
            self.scan.job.cancel.set()
        self.timer.stop()
        settings().setValue("dupes_exclude", self.exclude.text())
        super().done(result)
