"""Compare two files (WP44, Shift+F3): text side by side with the differences coloured,
binary files only as identical / different.

align() pairs the lines with difflib; the window shows the rows in two read-only text views
that scroll together. Alt+Down / Alt+Up jump to the next / previous difference.
"""
import difflib
import filecmp
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QKeySequence, QShortcut, QTextCursor, QTextFormat
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTextEdit, QVBoxLayout,
                               QWidget)

from . import viewer

COLOURS = {"replace": "#fff2a8", "delete": "#ffc8c8", "insert": "#c8f0c8", "filler": "#e4e4e4"}


def read_text(path):
    """(lines, encoding) or None for binary data; big files only up to the viewer's limit."""
    data, truncated = viewer.load(path)
    decoded = viewer.decode(data, truncated)
    if decoded is None:
        return None
    text, encoding = decoded
    return text.splitlines(), encoding


def align(a, b):
    """Rows (left, right, tag) for two line lists; None = filler line on that side.
    tag: 'equal', 'replace', 'delete' (left only) or 'insert' (right only)."""
    rows = []
    # shortcut: difflib is quadratic in the worst case; fine for source files and logs of a few MB
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        left, right = a[i1:i2], b[j1:j2]
        for k in range(max(len(left), len(right))):
            rows.append((left[k] if k < len(left) else None, right[k] if k < len(right) else None, tag))
    return rows


def hunks(rows):
    """Row numbers where a run of differences starts."""
    return [i for i, row in enumerate(rows) if row[2] != "equal" and (i == 0 or rows[i - 1][2] == "equal")]


class CompareWindow(QWidget):
    def __init__(self, left, right, a, b, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(f"{os.path.basename(left)} ↔ {os.path.basename(right)} — ncmd compare")
        (a_lines, a_enc), (b_lines, b_enc) = a, b
        self.rows = align(a_lines, b_lines)
        self.starts = hunks(self.rows)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.views = []
        panes = QHBoxLayout()
        for side, path in ((0, left), (1, right)):
            view = QPlainTextEdit(readOnly=True, lineWrapMode=QPlainTextEdit.NoWrap)
            view.setFont(font)
            view.setPlainText("\n".join(row[side] or "" for row in self.rows))
            view.setExtraSelections(self._marks(view, side))
            column = QVBoxLayout()
            title = QLabel(path)
            title.setTextInteractionFlags(Qt.TextSelectableByMouse)
            column.addWidget(title)
            column.addWidget(view)
            panes.addLayout(column)
            self.views.append(view)
        for one, other in ((0, 1), (1, 0)):  # scroll together
            self.views[one].verticalScrollBar().valueChanged.connect(self.views[other].verticalScrollBar().setValue)
            self.views[one].horizontalScrollBar().valueChanged.connect(
                self.views[other].horizontalScrollBar().setValue)
        n = len(self.starts)
        encodings = f"left {a_enc}, right {b_enc}" if a_enc != b_enc else a_enc
        self.status = QLabel((f"{n} difference(s)" if n else "No differences in the text (line ends or encoding differ)")
                             + f" · {encodings}")
        prev, nxt = QPushButton("↑ Previous  (Alt+Up)"), QPushButton("↓ Next  (Alt+Down)")
        prev.clicked.connect(lambda: self.jump(-1))
        nxt.clicked.connect(lambda: self.jump(1))
        bar = QHBoxLayout()
        bar.addWidget(self.status, 1)
        bar.addWidget(prev)
        bar.addWidget(nxt)
        layout = QVBoxLayout(self)
        layout.addLayout(panes)
        layout.addLayout(bar)
        QShortcut(QKeySequence("Alt+Down"), self, lambda: self.jump(1))
        QShortcut(QKeySequence("Alt+Up"), self, lambda: self.jump(-1))
        for key in ("Esc", "F10"):
            QShortcut(QKeySequence(key), self, self.close)
        self.current = -1
        if self.starts:
            self.jump(1)

    def _marks(self, view, side):
        marks = []
        for i, row in enumerate(self.rows):
            if row[2] == "equal":
                continue
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor(COLOURS["filler" if row[side] is None else row[2]]))
            sel.format.setForeground(QColor("black"))  # dark themes draw light text, unreadable on these
            sel.format.setProperty(QTextFormat.FullWidthSelection, True)
            sel.cursor = QTextCursor(view.document().findBlockByNumber(i))
            marks.append(sel)
        return marks

    def jump(self, step):
        """Cursor of both sides to the next (1) or previous (-1) difference; stays at the ends."""
        if not self.starts:
            return
        if self.current < 0:
            # no difference picked yet: the first one, whatever the direction
            target = 0
        else:
            target = max(0, min(len(self.starts) - 1, self.current + step))
        self.current = target
        row = self.starts[target]
        for view in self.views:
            view.setTextCursor(QTextCursor(view.document().findBlockByNumber(row)))
            view.centerCursor()
        self.status.setText(f"Difference {target + 1} of {len(self.starts)}" + self.status.text()[
            self.status.text().find(" · "):])


def run(parent, left, right):
    """Compare two files; returns a status text, or None after opening the window."""
    try:
        if filecmp.cmp(left, right, shallow=False):
            return f"{os.path.basename(left)} and {os.path.basename(right)} are identical"
        a, b = read_text(left), read_text(right)
    except OSError as e:
        return f"Could not compare: {e.strerror} ({e.filename})"
    if a is None or b is None:
        return (f"{os.path.basename(left)} and {os.path.basename(right)} differ (binary, "
                f"{os.path.getsize(left)} vs {os.path.getsize(right)} bytes)")
    window = CompareWindow(left, right, a, b, parent)
    if parent:
        window.setGeometry(parent.geometry())
    else:
        window.resize(1000, 700)
    window.show()
    window.activateWindow()
    return None
