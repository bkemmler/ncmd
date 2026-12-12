"""One file panel: path bar, file list (Name | Ext | Size | Date), status line.

Cursor and marks are separate (Norton Commander semantics): the Qt selection is the
cursor bar, marks are a set of absolute paths painted in a highlight colour.
"""
import fnmatch
import os

from PySide6.QtCore import QDir, QModelIndex, QSortFilterProxyModel, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QFileSystemModel, QHeaderView, QInputDialog,
                               QLabel, QLineEdit, QTreeView, QVBoxLayout, QWidget)

COLUMNS = ("Name", "Ext", "Size", "Date")
MARK_COLOR = QColor("#d03000")


def split_name(name, is_dir):
    """'archive.tar.gz' -> ('archive.tar', 'gz'); dirs and dotfiles keep their full name."""
    stem, dot, ext = name.rpartition(".")
    if is_dir or not dot or not stem:
        return name, ""
    return stem, ext


class FileProxy(QSortFilterProxyModel):
    """Maps QFileSystemModel to our columns and sorts '..' first, then dirs, then files."""

    def __init__(self, fs):
        super().__init__()
        self.fs = fs
        self.marked = set()
        self.setSourceModel(fs)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole and section < len(COLUMNS):
            return COLUMNS[section]
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.DisplayRole):
        src = self.mapToSource(index)
        col = index.column()
        if role == Qt.DisplayRole:
            name, is_dir = self.fs.fileName(src), self.fs.isDir(src)
            if col == 0:
                return split_name(name, is_dir)[0]
            if col == 1:
                return split_name(name, is_dir)[1]
            if col == 2:
                return "<DIR>" if is_dir else format_size(self.fs.size(src))
            if col == 3:
                return self.fs.lastModified(src).toString("yyyy-MM-dd HH:mm")
        if role == Qt.TextAlignmentRole and col == 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if self.fs.filePath(src) in self.marked:
            if role == Qt.ForegroundRole:
                return MARK_COLOR
            if role == Qt.FontRole:
                font = QFont()
                font.setBold(True)
                return font
        # Source columns 1..3 are Size/Type/Date; only column 0 data is reused as-is.
        return super().data(index, role) if col == 0 else None

    def lessThan(self, left, right):
        asc = self.sortOrder() == Qt.AscendingOrder
        lname, rname = self.fs.fileName(left), self.fs.fileName(right)
        # '..' and directories stay on top in both sort orders.
        if lname == "..":
            return asc
        if rname == "..":
            return not asc
        ldir, rdir = self.fs.isDir(left), self.fs.isDir(right)
        if ldir != rdir:
            return ldir if asc else rdir
        col = self.sortColumn()
        if col == 1:
            key = lambda n, i: (split_name(n, self.fs.isDir(i))[1].lower(), n.lower())
            return key(lname, left) < key(rname, right)
        if col == 2 and not ldir:
            return self.fs.size(left) < self.fs.size(right)
        if col == 3:
            return self.fs.lastModified(left) < self.fs.lastModified(right)
        return lname.lower() < rname.lower()

    def refresh(self, index):
        self.dataChanged.emit(index.siblingAtColumn(0), index.siblingAtColumn(len(COLUMNS) - 1))


def format_size(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


class FileView(QTreeView):
    """List view with NC keys. Keys it does not handle fall through to Qt (arrows, quick search)."""
    focused = Signal()
    tab_pressed = Signal()

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.AscendingOrder)
        self.doubleClicked.connect(lambda _: panel.open_current())

    def event(self, e):
        # Tab is consumed by QWidget focus chaining before keyPressEvent, so catch it here.
        if e.type() == e.Type.KeyPress and e.key() == Qt.Key_Tab and not e.modifiers():
            self.tab_pressed.emit()
            return True
        return super().event(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.focused.emit()

    def keyPressEvent(self, e):
        key, text = e.key(), e.text()
        plain = not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
        p = self.panel
        if plain and key == Qt.Key_Insert:
            p.toggle_mark(self.currentIndex())
            self.setCurrentIndex(self.moveCursor(QAbstractItemView.MoveDown, Qt.NoModifier))
        elif plain and key == Qt.Key_Space:
            p.toggle_mark(self.currentIndex())
        elif plain and key in (Qt.Key_Return, Qt.Key_Enter):
            p.open_current()
        elif plain and key == Qt.Key_Backspace:
            p.go_up()
        elif plain and text in ("+", "-"):
            p.ask_pattern(text == "+")
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        idx = self.indexAt(e.position().toPoint())
        mods = e.modifiers()
        # Qt maps Cmd to ControlModifier on macOS, so Cmd-click works there too.
        if idx.isValid() and e.button() == Qt.LeftButton and mods & (Qt.ControlModifier | Qt.ShiftModifier):
            if mods & Qt.ShiftModifier:
                self.panel.mark_range(self.currentIndex(), idx)
            else:
                self.panel.toggle_mark(idx)
            self.setCurrentIndex(idx)
            return
        super().mousePressEvent(e)


class Panel(QWidget):
    def __init__(self, path):
        super().__init__()
        self.fs = QFileSystemModel(self)
        self.show_hidden = False
        self.set_filter()
        self.proxy = FileProxy(self.fs)
        self.cwd = None
        self._pending = None  # name to put the cursor on once the directory has loaded

        self.path_edit = QLineEdit()
        self.path_edit.returnPressed.connect(self._path_entered)
        self.view = FileView(self)
        self.view.setModel(self.proxy)
        header = self.view.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col, width in ((1, 60), (2, 90), (3, 130)):
            header.resizeSection(col, width)
        self.status = QLabel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.path_edit)
        layout.addWidget(self.view)
        layout.addWidget(self.status)

        self.fs.directoryLoaded.connect(self._loaded)
        self.proxy.rowsInserted.connect(lambda *_: self._apply_pending(final=False))
        self.navigate(path)

    # --- navigation -------------------------------------------------------------
    def set_filter(self):
        flags = QDir.AllEntries | QDir.AllDirs | QDir.NoDot | QDir.System
        self.fs.setFilter(flags | QDir.Hidden if self.show_hidden else flags)

    def toggle_hidden(self):
        self.show_hidden = not self.show_hidden
        self.set_filter()
        self.update_status()

    def navigate(self, path, select=".."):
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(path):
            return self._fail(f"Not a directory: {path}")
        if not os.access(path, os.R_OK | os.X_OK):
            return self._fail(f"Permission denied: {path}")
        self.cwd = path
        self.proxy.marked.clear()
        self._pending = select
        self.view.setRootIndex(self.proxy.mapFromSource(self.fs.setRootPath(path)))
        self.path_edit.setText(path)
        self._apply_pending(final=False)
        self.update_status()
        return True

    def _fail(self, msg):
        self.status.setText(msg)
        self.path_edit.setText(self.cwd or "")
        return False

    def _path_entered(self):
        if self.navigate(self.path_edit.text()):
            self.view.setFocus()

    def _loaded(self, path):
        if os.path.abspath(path) == self.cwd:
            self._apply_pending(final=True)
            self.update_status()

    def _apply_pending(self, final):
        root = self.view.rootIndex()
        rows = self.proxy.rowCount(root)
        if self._pending is None or not rows:
            return
        for r in range(rows):
            idx = self.proxy.index(r, 0, root)
            if self.fs.fileName(self.proxy.mapToSource(idx)) == self._pending:
                self.view.setCurrentIndex(idx)
                self._pending = None
                return
        if final:  # wanted name is not there (e.g. '/' has no '..'): take the first row
            self.view.setCurrentIndex(self.proxy.index(0, 0, root))
            self._pending = None

    def go_up(self):
        parent = os.path.dirname(self.cwd)
        if parent != self.cwd:
            self.navigate(parent, select=os.path.basename(self.cwd))

    def path_of(self, index):
        return self.fs.filePath(self.proxy.mapToSource(index)) if index.isValid() else None

    def name_of(self, index):
        return self.fs.fileName(self.proxy.mapToSource(index)) if index.isValid() else None

    def current_path(self):
        return self.path_of(self.view.currentIndex())

    def current_dir_under_cursor(self):
        """Directory under the cursor, or the panel's own path for files and '..'."""
        idx = self.view.currentIndex()
        if idx.isValid() and self.name_of(idx) != ".." and self.fs.isDir(self.proxy.mapToSource(idx)):
            return self.path_of(idx)
        return self.cwd

    def open_current(self):
        idx = self.view.currentIndex()
        if not idx.isValid():
            return
        if self.name_of(idx) == "..":
            self.go_up()
        elif self.fs.isDir(self.proxy.mapToSource(idx)):
            self.navigate(self.path_of(idx))
        else:
            self.open_external(self.path_of(idx))

    def open_external(self, path):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self.status.setText(f"No application to open: {path}")

    # --- marking ----------------------------------------------------------------
    def toggle_mark(self, index):
        if not index.isValid() or self.name_of(index) == "..":
            return
        path = self.path_of(index)
        self.proxy.marked.symmetric_difference_update({path})
        self.proxy.refresh(index)
        self.update_status()

    def mark_range(self, a, b):
        if not a.isValid():
            a = b
        for r in range(min(a.row(), b.row()), max(a.row(), b.row()) + 1):
            idx = self.proxy.index(r, 0, self.view.rootIndex())
            if self.name_of(idx) != "..":
                self.proxy.marked.add(self.path_of(idx))
        self.view.viewport().update()
        self.update_status()

    def ask_pattern(self, mark):
        pattern, ok = QInputDialog.getText(self, "Mark" if mark else "Unmark", "Pattern:", text="*")
        if ok and pattern.strip():
            self.mark_pattern(pattern, mark)

    def mark_pattern(self, pattern, mark=True):
        """Mark/unmark files (not dirs) matching any of the space-separated patterns."""
        patterns = pattern.split()
        root = self.view.rootIndex()
        for r in range(self.proxy.rowCount(root)):
            src = self.proxy.mapToSource(self.proxy.index(r, 0, root))
            if self.fs.isDir(src) or not any(fnmatch.fnmatch(self.fs.fileName(src), p) for p in patterns):
                continue
            if mark:
                self.proxy.marked.add(self.fs.filePath(src))
            else:
                self.proxy.marked.discard(self.fs.filePath(src))
        self.view.viewport().update()
        self.update_status()

    def marked_paths(self):
        return sorted(self.proxy.marked)

    def selection(self):
        """What F5-F8 act on: the marks, else the item under the cursor ('..' is never one)."""
        if self.proxy.marked:
            return self.marked_paths()
        idx = self.view.currentIndex()
        return [self.path_of(idx)] if idx.isValid() and self.name_of(idx) != ".." else []

    def clear_marks(self):
        self.proxy.marked.clear()
        self.view.viewport().update()
        self.update_status()

    def select(self, name):
        """Put the cursor on name, now or as soon as the file system model shows it."""
        self._pending = name
        self._apply_pending(final=False)

    # --- display ----------------------------------------------------------------
    def update_status(self):
        marked = self.proxy.marked
        if marked:
            size = sum(os.path.getsize(p) for p in marked if os.path.isfile(p))
            self.status.setText(f"{len(marked)} marked, {format_size(size)}")
        else:
            rows = self.proxy.rowCount(self.view.rootIndex())
            has_up = rows and self.name_of(self.proxy.index(0, 0, self.view.rootIndex())) == ".."
            self.status.setText(f"{rows - bool(has_up)} items")

    def set_active(self, active):
        self.path_edit.setStyleSheet(
            "background: palette(highlight); color: palette(highlighted-text);" if active else "")
