"""Synchronize directories (WP83, Ctrl+Shift+F2): options and preview; what happens is decided in sync.py.

The scan runs in a worker that never touches Qt; the dialog polls it every TICK ms.
"""
import datetime
import os
import threading

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableView, QVBoxLayout)

from . import compare, sync
from .panel import format_size
from .settingsdlg import settings

TICK = 100
RED = "#c00000"
SYMBOLS = {sync.RIGHT: "→", sync.LEFT: "←", sync.SKIP: "skip", sync.DELETE: "✕ trash"}
ACTION = 2  # column


def when(mtime):
    """Date and time of a time stamp in ns."""
    try:
        return datetime.datetime.fromtimestamp(mtime / 1e9).strftime("%Y-%m-%d %H:%M")
    except (OSError, ValueError, OverflowError):  # broken time stamps; Windows before 1970
        return "?"


def _side_text(entry):
    if entry is None:
        return ""
    if entry.kind == "link":
        return f"link to {entry.target}"
    if entry.kind == "other":
        return "?"
    if entry.kind == "dir":
        return f"{entry.files} file(s), {format_size(entry.size)}" if entry.items else "folder"
    return f"{format_size(entry.size)}, {when(entry.mtime)}"


class Model(QAbstractTableModel):
    HEADERS = ("Name", "Left", "Action", "Right", "Note")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]

    def data(self, index, role=Qt.DisplayRole):
        row, column = self.rows[index.row()], index.column()
        if role == Qt.DisplayRole:
            folder = "dir" in {e.kind for e in (row.diff.left, row.diff.right) if e}
            return ((row.diff.rel or ".") + (os.sep if folder else ""), _side_text(row.diff.left), SYMBOLS[row.action],
                    _side_text(row.diff.right), row.note)[column]
        if role == Qt.ToolTipRole and column == 0:
            return row.diff.rel
        if role == Qt.TextAlignmentRole and column == ACTION:
            return Qt.AlignCenter
        if role == Qt.ForegroundRole and row.action == sync.DELETE and column == ACTION:
            return QColor(RED)

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def change(self, numbers, current):
        """Next action of row `current`, given to all rows `numbers` that allow it."""
        row = self.rows[current]
        action = row.choices[(row.choices.index(row.action) + 1) % len(row.choices)]
        for n in numbers:
            if action in self.rows[n].choices:
                self.rows[n].action = action
        self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(self.HEADERS) - 1))


class SyncDialog(QDialog):
    """accept() leaves the decided rows in self.model.rows."""

    def __init__(self, left, right, active, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Synchronize directories")
        self.resize(960, 600)
        self.left, self.right, self.active = left, right, active
        self.scan = self.thread = None
        arrow = "left → right" if active == sync.LEFT else "right → left"
        self.mode = QComboBox()
        self.mode.addItem("Complete both sides (the newer file wins)", sync.BOTH)
        self.mode.addItem(f"Active panel → other ({arrow}), nothing is deleted", sync.ONEWAY)
        self.mode.addItem(f"Mirror ({arrow}): also trash what is only in the target", sync.MIRROR)
        self.content = QCheckBox("Compare &content (slower)")
        self.hidden = QCheckBox("&Hidden files", checked=True)
        self.exclude = QLineEdit(settings().value("sync_exclude", "", type=str),
                                 placeholderText='names of files and folders, e.g. node_modules *.tmp "My Backup"')
        form = QFormLayout()
        for label, path in (("Left:", left), ("Right:", right)):
            text = QLabel(path)
            text.setTextFormat(Qt.PlainText)
            form.addRow(label, text)
        form.addRow("&Mode:", self.mode)
        boxes = QHBoxLayout()
        boxes.addWidget(self.content)
        boxes.addWidget(self.hidden)
        boxes.addStretch(1)
        form.addRow("", boxes)
        form.addRow("&Exclude:", self.exclude)
        self.model = Model(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setTabKeyNavigation(False)  # Tab leaves the list
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column, width in ((1, 190), (ACTION, 80), (3, 190), (4, 150)):
            self.table.setColumnWidth(column, width)
        self.table.clicked.connect(self._clicked)
        self.table.selectionModel().currentChanged.connect(self._buttons)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.change_button = QPushButton("Change (Space)", autoDefault=False)
        self.change_button.clicked.connect(self.change)
        self.compare_button = QPushButton("Compare (Shift+F3)", autoDefault=False)
        self.compare_button.clicked.connect(self.compare)
        self.start_button = QPushButton("Start", default=True)
        self.start_button.clicked.connect(self.start)
        cancel = QPushButton("Cancel", autoDefault=False)
        cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.change_button)
        row.addWidget(self.compare_button)
        row.addStretch(1)
        row.addWidget(self.start_button)
        row.addWidget(cancel)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.message)
        layout.addLayout(row)
        QShortcut(QKeySequence("Space"), self.table, self.change).setContext(Qt.WidgetShortcut)
        QShortcut(QKeySequence("Shift+F3"), self, self.compare)
        self.mode.currentIndexChanged.connect(self.replan)
        self.content.toggled.connect(self.rescan)
        self.hidden.toggled.connect(self.rescan)
        self.timer = QTimer(self, interval=TICK, timeout=self.poll)
        self.typing = QTimer(self, singleShot=True, interval=500, timeout=self.rescan)
        self.exclude.textEdited.connect(self._exclude_edited)
        self.table.setFocus()
        self.rescan()

    # --- comparing ---------------------------------------------------------------
    def _exclude_edited(self):
        self.start_button.setEnabled(False)  # the list no longer fits the field
        self.typing.start()

    def rescan(self, *_):
        self.typing.stop()
        if self.scan:
            self.scan.stop.set()
        self.model.set_rows([])
        self.scan = sync.Scan(self.left, self.right, self.content.isChecked(), self.hidden.isChecked(),
                              self.exclude.text())
        self.thread = threading.Thread(target=self.scan.run, name="sync scan", daemon=True)
        self.thread.start()
        self._buttons()
        self._say("Comparing…")
        self.timer.start()

    def scanning(self):
        return self.timer.isActive() or self.typing.isActive()

    def poll(self):
        if self.thread.is_alive():
            self._say(f"Comparing… {self.scan.seen} items")
            return
        self.timer.stop()
        self.replan()

    def replan(self, *_):
        if self.scanning():
            return
        rows, self.only_there = sync.plan(self.scan.diffs, self.mode.currentData(), self.active)
        self.model.set_rows(rows)
        if rows:
            self.table.setCurrentIndex(self.model.index(0, 0))
        self._summary()

    # --- the line below the list and the buttons ---------------------------------
    def _say(self, text, warn=False):
        self.message.setText(text)
        self.message.setStyleSheet(f"color: {RED}" if warn else "")

    def _summary(self):
        self._buttons()
        if self.scan.error:
            return self._say(self.scan.error, True)
        there = f" · {self.only_there} only there" if self.only_there else ""
        if not self.model.rows:
            return self._say("No differences" + there)
        t = sync.totals(self.model.rows)
        newer = f" ({t['newer']} newer there)" if t["newer"] else ""
        text = f"{t['new']} new, {t['replaced']} replaced{newer}, {t['deleted']} deleted, {t['skipped']} skipped{there}"
        full = [f"{side} needs {format_size(need)}, {format_size(self.scan.free[side])} free"
                for side, need in t["need"].items() if need > self.scan.free[side]]
        both, free = sum(max(0, need) for need in t["need"].values()), min(self.scan.free.values())
        if self.scan.one_drive and not full and both > free:
            full = [f"both sides together need {format_size(both)}, {format_size(free)} free"]
        self._say(" · ".join([text] + full), bool(full))

    def _buttons(self, *_):
        ready = not self.scanning() and not self.scan.error
        nothing = ready and not self.model.rows
        self.start_button.setText("Close" if nothing else "Start")
        self.start_button.setEnabled(nothing or ready and any(r.action != sync.SKIP for r in self.model.rows))
        row = self._row()
        self.change_button.setEnabled(row is not None)
        self.compare_button.setEnabled(bool(row and self._pair(row)))

    # --- one row -----------------------------------------------------------------
    def _row(self):
        index = self.table.currentIndex()
        return self.model.rows[index.row()] if index.isValid() else None

    @staticmethod
    def _pair(row):
        return row.diff.left and row.diff.right and row.diff.left.kind == row.diff.right.kind == "file"

    def _clicked(self, index):
        if QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return  # these only select
        if index.column() == ACTION and len(self.table.selectionModel().selectedRows()) == 1:
            self.change()

    def change(self):
        index = self.table.currentIndex()
        if index.isValid():
            chosen = {i.row() for i in self.table.selectionModel().selectedRows()} | {index.row()}
            self.model.change(chosen, index.row())
            self._summary()

    def compare(self):
        row = self._row()
        if row and self._pair(row):
            text = compare.run(self, os.path.join(self.left, row.diff.rel), os.path.join(self.right, row.diff.rel))
            if text:
                self._say(text)

    # --- leaving -----------------------------------------------------------------
    def start(self):
        if not self.start_button.isEnabled():
            return
        if not self.model.rows:
            return self.reject()
        deleted = sync.totals(self.model.rows)["deleted"]
        if deleted and QMessageBox.question(
                self, "Synchronize", f"Move {deleted} file(s) that are only in the target to the trash?\n\n"
                f"{self.right if self.active == sync.LEFT else self.left}",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.focusWidget() is self.exclude:
            self.rescan()  # not the default button: that would start with the old list
        else:
            super().keyPressEvent(event)

    def done(self, result):
        self.scan.stop.set()
        self.timer.stop()
        self.typing.stop()
        settings().setValue("sync_exclude", self.exclude.text())
        super().done(result)
