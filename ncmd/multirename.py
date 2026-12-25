"""Multi-rename (WP45, Ctrl+M): rename the marked items by a pattern with a live preview.

Pattern placeholders: {name} (without extension), {ext} (with the dot), {n} counter with an
optional format such as {n:03}. Search / replace (plain text) then works on the new name.
Nothing is renamed while a new name is invalid, doubled, or taken by a file that stays.
"""
import logging
import os
import re
from collections import Counter

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from . import fileops
from .panel import split_name

log = logging.getLogger(__name__)
FIELD = re.compile(r"\{(name|ext|n)(?::([^}]*))?\}")  # own substitution: str.format would reach attributes


def new_name(path, pattern, n, search="", replace=""):
    name = os.path.basename(path)
    stem, ext = split_name(name, os.path.isdir(path))
    values = {"name": stem, "ext": "." + ext if ext else ""}

    def field(m):
        if m[1] != "n":
            return values[m[1]]
        try:
            return format(n, m[2] or "")
        except ValueError:
            return m[0]  # a broken format spec stays visible in the preview
    result = FIELD.sub(field, pattern)
    return result.replace(search, replace) if search else result


def plan(paths, pattern, start=1, search="", replace=""):
    """[(path, new name, problem or None)]; a new name equal to the old one means: leave it."""
    rows = [(p, new_name(p, pattern, start + i, search, replace)) for i, p in enumerate(paths)]
    moving = {p for p, new in rows if new != os.path.basename(p)}
    finals = [os.path.join(os.path.dirname(p), new) for p, new in rows]
    counts = Counter(finals)
    # shortcut: names are compared case-sensitively; on macOS/Windows "A" and "a" collide on disk,
    # the second rename then fails in phase 2 and is listed (and undone) instead of being refused here
    result = []
    for (path, new), final in zip(rows, finals):
        problem = None
        try:
            fileops._validate_name(new)
        except ValueError:
            problem = "invalid name"
        else:
            if counts[final] > 1:
                problem = "duplicate"
            elif (path in moving and final not in moving and os.path.lexists(final)
                  and not os.path.samestat(os.lstat(path), os.lstat(final))):
                problem = "exists"
        result.append((path, new, problem))
    return result


def apply(pairs, job):
    """Rename [(path, new name)] in two steps via temporary names, so swaps (a↔b) work.
    Errors go to job; returns the new paths that worked."""
    temps = []
    for i, (path, new) in enumerate(pairs):
        temp = os.path.join(os.path.dirname(path), f".ncmd-rename-{os.getpid()}-{i}")
        try:
            if os.path.lexists(temp):
                raise FileExistsError(f"temporary name exists: {temp}")
            os.rename(path, temp)
            temps.append((path, temp, new))
        except OSError as e:
            job.fail(path, e)
    done = []
    for path, temp, new in temps:
        final = os.path.join(os.path.dirname(path), new)
        try:
            if os.path.lexists(final):  # appeared since the preview
                raise FileExistsError(f"exists: {final}")
            os.rename(temp, final)
            log.info("Rename: %s -> %s", path, new)
            done.append(final)
        except OSError as e:
            job.fail(path, e)
            try:
                os.rename(temp, path)
            except OSError as back:
                job.fail(temp, f"could not restore the old name {os.path.basename(path)}: {back}")
    return done


class Dialog(QDialog):
    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Multi-rename")
        self.paths = paths
        self.pattern = QLineEdit("{name}{ext}")
        self.start = QSpinBox(minimum=0, maximum=10 ** 9, value=1)
        self.search, self.replace = QLineEdit(), QLineEdit()
        form = QFormLayout()
        form.addRow("Pattern:", self.pattern)
        form.addRow("", QLabel("{name} name without extension, {ext} extension with dot, {n} counter, "
                               "{n:03} counter with 3 digits"))
        form.addRow("Counter starts at:", self.start)
        form.addRow("Search:", self.search)
        form.addRow("Replace with:", self.replace)
        self.table = QTableWidget(len(paths), 2)
        self.table.setHorizontalHeaderLabels(["Old name", "New name"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.message = QLabel()
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table)
        layout.addWidget(self.message)
        layout.addWidget(self.buttons)
        for w in (self.pattern, self.search, self.replace):
            w.textChanged.connect(self.update)
        self.start.valueChanged.connect(self.update)
        self.resize(700, 500)
        self.update()
        self.table.resizeColumnToContents(0)

    def rows(self):
        return plan(self.paths, self.pattern.text(), self.start.value(), self.search.text(), self.replace.text())

    def update(self):
        rows = self.rows()
        red = QColor("#c00000")
        for i, (path, new, problem) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(os.path.basename(path)))
            item = QTableWidgetItem(new + (f"   ← {problem}" if problem else ""))
            if problem:
                item.setForeground(red)
            self.table.setItem(i, 1, item)
        problems = sum(1 for r in rows if r[2])
        changes = len(self.changes(rows))
        self.message.setText(f"{problems} problem(s): nothing will be renamed" if problems
                             else f"{changes} of {len(rows)} item(s) get a new name")
        self.message.setStyleSheet("color: #c00000" if problems else "")
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(not problems and changes > 0)

    @staticmethod
    def changes(rows):
        return [(p, new) for p, new, _ in rows if new != os.path.basename(p)]
