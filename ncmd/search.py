"""File search (Ctrl+F): name patterns, optional text, size and date, below the active panel's directory.

The worker (find) never touches Qt: it appends hits to a list and counts skipped items; the
dialog polls both every TICK ms, so results appear while the search runs.
"""
import codecs
import fnmatch
import logging
import os
import re
import stat
import threading

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout)

log = logging.getLogger(__name__)
TICK = 100
MAX_SIZE = 50 * 1024 * 1024  # content search skips bigger files
CHUNK = 1024 * 1024


class Search:
    def __init__(self):
        self.hits, self.skipped, self.big = [], 0, 0  # big: files over MAX_SIZE, not searched for text
        self.stop = threading.Event()


def _contains(path, needle):
    """Case-insensitive text search (umlauts too, needle casefolded); UTF-8, else read as cp1252.
    None for binary files (NUL in the first 8 KB)."""
    try:
        return _scan(path, needle, "strict")
    except UnicodeDecodeError:
        return _scan(path, needle, "cp1252")


def _scan(path, needle, mode):
    decoder = (codecs.getincrementaldecoder("utf-8")("strict") if mode == "strict"
               else codecs.getincrementaldecoder("cp1252")("replace"))  # keeps chunk-split characters whole
    with open(path, "rb") as f:
        tail = ""
        first = True
        while chunk := f.read(CHUNK):
            if first and b"\0" in chunk[:8192]:
                return None
            first = False
            data = tail + decoder.decode(chunk).casefold()
            if needle in data:
                return True
            tail = data[-(len(needle) - 1):] if len(needle) > 1 else ""
        decoder.decode(b"", final=True)  # cut UTF-8 at the end: retry as cp1252 like any other bad byte
    return False


def find(root, patterns, text, show_hidden, search, min_size=None, max_size=None, since=None, before=None):
    """Walk root (symlinked dirs not followed), append matching file paths to search.hits.
    Sizes in bytes, both included; since <= modified < before in seconds; a symlink counts as its target."""
    needle = text.casefold() if text else None
    need_stat = needle or any(limit is not None for limit in (min_size, max_size, since, before))

    def unreadable(err):
        search.skipped += 1

    for top, dirs, files in os.walk(root, onerror=unreadable):
        if search.stop.is_set():
            return
        dirs[:] = [d for d in dirs if not os.path.isjunction(os.path.join(top, d))]  # Windows: loops
        if not show_hidden:
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            files = [f for f in files if not f.startswith(".")]
        dirs.sort(key=str.lower)
        for name in sorted(files, key=str.lower):
            if not any(fnmatch.fnmatch(name.lower(), p) for p in patterns):
                continue
            path = os.path.join(top, name)
            if need_stat:
                if search.stop.is_set():
                    return
                try:
                    st = os.stat(path)
                except OSError:
                    if os.path.lexists(path) and not os.path.islink(path):  # not: vanished, broken link
                        search.skipped += 1
                    continue
                if (min_size is not None and st.st_size < min_size
                        or max_size is not None and st.st_size > max_size
                        or since is not None and st.st_mtime < since
                        or before is not None and st.st_mtime >= before):
                    continue
            if needle:
                if not stat.S_ISREG(st.st_mode):  # reading a pipe would hang
                    continue
                if st.st_size > MAX_SIZE:
                    search.big += 1
                    continue
                try:
                    if not _contains(path, needle):
                        continue
                except OSError:
                    search.skipped += 1
                    continue
                if search.stop.is_set():
                    return
            search.hits.append(path)


def parse_size(text, unit):
    """Bytes for "1,5" or "1.5" times unit, None for an empty field; ValueError for anything else."""
    text = text.strip()
    if text and not re.fullmatch(r"\d*[.,]?\d+", text):
        raise ValueError(text)
    return float(text.replace(",", ".")) * unit if text else None


class SearchDialog(QDialog):
    """Pattern + text in, results list out; Enter/double click on a result sets self.chosen (a path) and
    closes, *Mark all* sets it to the list of all results, *Show in panel* to a tuple of them."""

    def __init__(self, root, show_hidden, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Find files")
        self.resize(640, 480)
        self.root, self.show_hidden = root, show_hidden
        self.chosen = None
        self.search, self.thread, self.shown = None, None, 0
        self.pattern = QLineEdit("*")
        self.text = QLineEdit(placeholderText="optional: text inside the files")
        form = QFormLayout()
        form.addRow("In:", QLabel(root))
        form.addRow("Name:", self.pattern)
        form.addRow("Text:", self.text)
        self.min_size, self.min_unit, self.max_size, self.max_unit = QLineEdit(), QComboBox(), QLineEdit(), QComboBox()
        sizes = QHBoxLayout()
        for label, edit, unit in (("at least", self.min_size, self.min_unit), ("at most", self.max_size, self.max_unit)):
            for power, name in enumerate(("KB", "MB", "GB"), 1):
                unit.addItem(name, 1024 ** power)
            unit.setCurrentText("MB")
            edit.setAccessibleName(f"Size {label}")
            sizes.addWidget(QLabel(label))
            sizes.addWidget(edit, 1)
            sizes.addWidget(unit)
        form.addRow("Size:", sizes)
        self.since_on, self.until_on = QCheckBox("from"), QCheckBox("to")
        self.since, self.until = (QDateEdit(QDate.currentDate(), calendarPopup=True, displayFormat="yyyy-MM-dd",
                                            enabled=False) for _ in range(2))
        dates = QHBoxLayout()
        for box, edit in ((self.since_on, self.since), (self.until_on, self.until)):
            box.toggled.connect(edit.setEnabled)
            dates.addWidget(box)
            dates.addWidget(edit, 1)
        form.addRow("Modified:", dates)
        self.button = QPushButton("Search", autoDefault=False)
        self.button.clicked.connect(self.toggle)
        self.results = QListWidget()
        self.results.itemActivated.connect(self.choose)
        self.mark_all = QPushButton("Mark all", autoDefault=False, enabled=False,
                                    toolTip="Mark every result in the panel (also in subfolders) for F5/F6/F8/F2")
        self.mark_all.clicked.connect(self.choose_all)
        self.in_panel = QPushButton("Show in panel", autoDefault=False, enabled=False,
                                    toolTip="List every result in the panel (Backspace: back to the directory)")
        self.in_panel.clicked.connect(lambda: self.choose_all(as_list=True))
        self.status = QLabel("Patterns like *.pdf *.odt (case does not matter)")
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.in_panel)
        row.addWidget(self.mark_all)
        row.addWidget(self.button)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.results, 1)
        layout.addLayout(row)
        self.timer = QTimer(self, interval=TICK, timeout=self.poll)

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def toggle(self):
        if self.running():
            self.search.stop.set()
        else:
            self.start()

    def limits(self):
        """find()'s size and date arguments from the fields, or None after naming the wrong field."""
        found = {}
        for key, edit, unit in (("min_size", self.min_size, self.min_unit), ("max_size", self.max_size, self.max_unit)):
            try:
                found[key] = parse_size(edit.text(), unit.currentData())
            except ValueError:
                return self._refuse(edit, "Size: a number like 10 or 1.5, or empty")
        if None not in found.values() and found["min_size"] > found["max_size"]:
            return self._refuse(self.min_size, "Size: \"at least\" is bigger than \"at most\"")
        since, until = self.since.date(), self.until.date()
        if self.since_on.isChecked() and self.until_on.isChecked() and since > until:
            return self._refuse(self.since, "Modified: \"from\" is after \"to\"")
        if self.since_on.isChecked():
            found["since"] = since.startOfDay().toSecsSinceEpoch()  # Qt: datetime fails before 1970 on Windows
        if self.until_on.isChecked():
            found["before"] = until.addDays(1).startOfDay().toSecsSinceEpoch()
        return found

    def _refuse(self, field, message):
        if self.running():
            self.search.stop.set()
        self.timer.stop()  # the poll would overwrite the message
        self.button.setText("Search")
        self.status.setText(message)
        field.setFocus()
        field.selectAll()

    def start(self):
        patterns = self.pattern.text().lower().split() or ["*"]
        limits = self.limits()
        if limits is None:
            return
        if self.running():
            self.search.stop.set()
        self.search, self.shown = Search(), 0
        self.results.clear()
        self.thread = threading.Thread(target=self._work, name="search", daemon=True,
                                       args=(patterns, self.text.text(), self.search, limits))
        self.thread.start()
        self.button.setText("Stop")
        self.timer.start()
        self.poll()

    def _work(self, patterns, text, search, limits):
        try:
            find(self.root, patterns, text, self.show_hidden, search, **limits)
        except Exception:  # a bug must not leave the dialog "searching" forever
            log.exception("search failed")

    def poll(self):
        running = self.running()  # before reading the hits: none may arrive unseen after the last poll
        hits = self.search.hits
        for path in hits[self.shown:len(hits)]:
            item = QListWidgetItem(os.path.relpath(path, self.root))
            item.setData(Qt.UserRole, path)
            self.results.addItem(item)
        self.shown = self.results.count()
        self.mark_all.setEnabled(self.shown > 0)
        self.in_panel.setEnabled(self.shown > 0)
        if self.results.currentRow() < 0 and self.shown:
            self.results.setCurrentRow(0)
        skipped = f", {self.search.skipped} unreadable skipped" if self.search.skipped else ""
        if self.search.big:
            skipped += f", {self.search.big} over {MAX_SIZE // 1024 ** 2} MB not searched for text"
        if running:
            self.status.setText(f"{self.shown} found{skipped} – searching…")
        else:
            self.timer.stop()
            self.button.setText("Search")
            stopped = " (stopped)" if self.search.stop.is_set() else ""
            self.status.setText(f"{self.shown} found{skipped}{stopped}")

    def choose(self, item):
        self.chosen = item.data(Qt.UserRole)
        self.accept()

    def choose_all(self, as_list=False):  # a running search stops: what is listed is what gets marked / shown
        hits = [self.results.item(i).data(Qt.UserRole) for i in range(self.results.count())]
        self.chosen = tuple(hits) if as_list else hits
        self.accept()

    def keyPressEvent(self, event):
        # macOS list views do not activate on Return (it means rename there), so the key ends up here
        item, field = self.results.currentItem(), self.focusWidget()
        enter = event.key() in (Qt.Key_Return, Qt.Key_Enter)
        if enter and self.results.hasFocus() and item:
            self.choose(item)
        elif enter and isinstance(field, (QLineEdit, QComboBox, QCheckBox, QDateEdit)):
            self.start()
        elif event.key() == Qt.Key_Down and item and isinstance(field, QLineEdit):
            self.results.setFocus()  # from the fields straight into the hits, without Tab Tab
        else:
            super().keyPressEvent(event)

    def reject(self):
        """Esc stops a running search; when idle it closes the dialog."""
        if self.running():
            self.search.stop.set()
        else:
            super().reject()

    def closeEvent(self, e):  # the window's X closes even while searching (Esc only stops)
        self.done(QDialog.Rejected)

    def done(self, result):
        if self.search:
            self.search.stop.set()
        self.timer.stop()
        super().done(result)


def run(parent, root, show_hidden):
    """Show the dialog; returns the chosen file's path, the list of all results (Mark all), a tuple of all
    results (Show in panel) or None."""
    dialog = SearchDialog(root, show_hidden, parent)
    dialog.exec()
    dialog.deleteLater()
    return dialog.chosen
