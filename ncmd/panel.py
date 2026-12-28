"""One file panel: path bar, file list (Name | Ext | Size | Date), status line.

Cursor and marks are separate (Norton Commander semantics): the Qt selection is the
cursor bar, marks are a set of absolute paths painted in a highlight colour.
"""
import fnmatch
import glob
import logging
import os
import queue
import shutil
import sys
import threading
import time
import unicodedata

from PySide6.QtCore import (QAbstractTableModel, QDateTime, QDir, QEvent, QFileInfo, QMimeData, QModelIndex, QProcess,
                            QSignalBlocker, QSortFilterProxyModel, QStorageInfo, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import QAction, QColor, QDesktopServices, QDrag, QFont, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileIconProvider, QFileSystemModel, QHBoxLayout,
                               QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QProgressDialog, QStyle,
                               QStyledItemDelegate, QTabBar, QToolButton, QTreeView, QVBoxLayout, QWidget)

from . import archive, favorites, fileops, gitstatus, remote
from .settingsdlg import LIST_FONT_SIZES, settings

log = logging.getLogger(__name__)

COLUMNS = ("Name", "Ext", "Size", "Date")
MARK_COLOR = QColor("#d03000")
MARK_CURSOR_COLOR = QColor("#ffb4a0")  # marked row under the cursor: light red, readable on the highlight
# WP69 git state of a name: changed/staged, untracked, ignored; fixed, readable on light and dark lists
GIT_COLORS = {"M": QColor("#d98a00"), "?": QColor("#2e9d3a"), "!": QColor("#8c8c8c")}
FONT_KEYS = {"+": 1, "=": 1, "-": -1, "0": 0}  # with Ctrl (Cmd on macOS), like the viewer
GNOME_FILES = "x-special/gnome-copied-files"


def set_list_font(panels, size):
    """Point size of the file lists, clamped; path bar and status line keep theirs. Returns the size."""
    size = min(LIST_FONT_SIZES[-1], max(LIST_FONT_SIZES[0], size))
    for p in panels:
        font = p.view.font()
        font.setPointSize(size)
        p.view.setFont(font)  # marked rows: FontRole sets only bold, the size comes from here
    return size


def fold(text):
    """*.jpg also matches IMG_1.JPG, on Linux too; NFC: macOS names often have decomposed umlauts."""
    return unicodedata.normalize("NFC", text).casefold()


def matches(name, patterns):
    """name fits any of the folded patterns (`+`, `-`, filter)."""
    return any(fnmatch.fnmatchcase(fold(name), p) for p in patterns)


def split_name(name, is_dir):
    """'archive.tar.gz' -> ('archive.tar', 'gz'); dirs and dotfiles keep their full name."""
    stem, dot, ext = name.rpartition(".")
    if is_dir or not dot or not stem or "/" in ext or os.sep in ext:  # 'a.d/b' (search results): no extension
        return name, ""
    return stem, ext


class FileProxy(QSortFilterProxyModel):
    """Maps QFileSystemModel to our columns and sorts '..' first, then dirs, then files."""

    def __init__(self, fs):
        super().__init__()
        self.fs = fs
        self.marked = set()
        self.patterns = []  # panel filter (Ctrl+Shift+F): files not matching are hidden, dirs always shown
        self.git = None  # WP69: gitstatus.status() of the panel's directory
        self._keys, self._col, self._asc = {}, 0, True  # sort keys of _col: lessThan runs n·log n times
        self._watched = []  # signals of the source model that make the keys invalid
        self.setSourceModel(fs)

    def setSourceModel(self, model):
        """Also called for a hit list and back: the sort keys belong to one model."""
        self._keys.clear()
        for signal in self._watched:
            signal.disconnect(self._drop_keys)
        self._watched = [model.dataChanged, model.rowsRemoved, model.layoutChanged, model.modelReset]
        if hasattr(model, "fileRenamed"):
            self._watched.append(model.fileRenamed)
        for signal in self._watched:  # before super(): the keys must be gone when the proxy's own slots sort again
            signal.connect(self._drop_keys)
        super().setSourceModel(model)

    def _drop_keys(self, *_):
        self._keys.clear()

    def sort(self, column, order=Qt.AscendingOrder):
        self._keys.clear()
        self._col, self._asc = column, order == Qt.AscendingOrder
        super().sort(column, order)

    def set_patterns(self, patterns):
        if hasattr(self, "endFilterChange"):  # Qt 6.10+, where invalidateFilter is deprecated
            self.beginFilterChange()
            self.patterns = patterns
            self.endFilterChange()
        else:
            self.patterns = patterns
            self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self.patterns:
            return True
        src = self.fs.index(row, 0, parent)
        return self.fs.isDir(src) or matches(self.fs.fileName(src), self.patterns)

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
        if os.path.normpath(self.fs.filePath(src)) in self.marked:
            if role == Qt.ForegroundRole:
                return MARK_COLOR
            if role == Qt.FontRole:
                font = QFont()
                font.setBold(True)
                return font
        elif role == Qt.ForegroundRole and col == 0 and self.git and self.fs.fileName(src) != "..":
            c = gitstatus.code(self.git, self.fs.filePath(src), self.fs.isDir(src))
            if c:
                return GIT_COLORS[c]
        # Source columns 1..3 are Size/Type/Date; only column 0 data is reused as-is.
        return super().data(index, role) if col == 0 else None

    def lessThan(self, left, right):
        (lrank, lkey), (rrank, rkey) = self._key(left), self._key(right)
        if lrank != rrank:  # '..' and directories stay on top in both sort orders
            return (lrank < rrank) == self._asc
        return lkey < rkey

    def _key(self, index):
        """(0 '..' / 1 directory / 2 file, value of the sort column), read once per file."""
        ident = index.internalId(), index.row()  # row: ResultModel has no internal ids
        key = self._keys.get(ident)
        if key is None:
            name, is_dir = self.fs.fileName(index), self.fs.isDir(index)
            if self._col == 1:
                value = split_name(name, is_dir)[1].lower(), name.lower()
            elif self._col == 2 and not is_dir:
                value = self.fs.size(index)
            elif self._col == 3:
                value = self.fs.lastModified(index).toMSecsSinceEpoch()
            else:
                value = name.lower()
            key = self._keys[ident] = 0 if name == ".." else 1 if is_dir else 2, value
        return key

    def refresh(self, index):
        self.dataChanged.emit(index.siblingAtColumn(0), index.siblingAtColumn(len(COLUMNS) - 1))


class ResultModel(QAbstractTableModel):
    """WP71: Find files hits as a flat list behind FileProxy, read through the same calls as QFileSystemModel
    (fileName is the path relative to the search root). Static: read once, files are never watched."""

    def __init__(self, root, paths, parent=None):
        super().__init__(parent)
        self.icons, self._icon_cache = QFileIconProvider(), {}
        self.rows = []  # (path, relative path, size, modified)
        for path in paths:
            try:
                st = os.stat(path)
            except OSError:  # gone since the search
                continue
            self.rows.append((path, os.path.relpath(path, root), st.st_size,
                              QDateTime.fromSecsSinceEpoch(int(st.st_mtime))))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def data(self, index, role=Qt.DisplayRole):  # FileProxy does the text; only the icon comes from here
        if role == Qt.DecorationRole and index.column() == 0:
            ext = os.path.splitext(self.rows[index.row()][0])[1].lower()
            if ext not in self._icon_cache:
                self._icon_cache[ext] = self.icons.icon(QFileInfo(self.rows[index.row()][0]))
            return self._icon_cache[ext]
        return None

    def filePath(self, index):
        return self.rows[index.row()][0]

    def fileName(self, index):
        return self.rows[index.row()][1]

    def isDir(self, index):
        return False  # the search finds files only

    def size(self, index):
        return self.rows[index.row()][2]

    def lastModified(self, index):
        return self.rows[index.row()][3]

    def prune(self):
        """Drop the hits that are gone (after F6/F8, or deleted elsewhere)."""
        for r in range(len(self.rows) - 1, -1, -1):
            if not os.path.lexists(self.rows[r][0]):
                self.beginRemoveRows(QModelIndex(), r, r)
                del self.rows[r]
                self.endRemoveRows()


def format_size(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


WIN = sys.platform == "win32"
DRIVE_ROOTS = ("/media/", "/run/media/", "/mnt/", "/Volumes/")
NETWORK_FS = {"cifs", "smb3", "smbfs", "nfs", "nfs4", "afpfs", "webdav", "davfs", "fuse.sshfs"}


def is_drive(root, fstype):
    """Removable media, network mounts and the user's FUSE mounts (gocryptfs, rclone, …) anywhere;
    hides system mounts (/run, /boot/efi, snaps, GVFS/portal FUSE under /run, AppImages under /tmp)."""
    return root.startswith(DRIVE_ROOTS) or fstype in NETWORK_FS or \
        fstype.startswith("fuse.") and not root.startswith(("/run/", "/tmp/"))


def is_network(path):
    """WP69: GVFS shares, ncmd's sshfs mounts, UNC/mapped Windows drives, network file systems; a mount
    that does not answer counts as network too. Blocks up to remote.WAIT s: call it off the GUI thread."""
    if path.startswith(tuple(p + os.sep for p in (remote.GVFS, remote.MOUNTS) if p)) or path.startswith("\\\\"):
        return True
    if sys.platform == "win32":  # the real platform, not WIN (tests fake that on Linux)
        import ctypes
        return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(path)[0] + "\\") == 4  # DRIVE_REMOTE
    # own key: timed(path) of navigate/_free runs at the same time in the GUI thread
    ok, fstype = remote.timed(f"{path} fstype", lambda: bytes(QStorageInfo(path).fileSystemType()).decode())
    return not ok or fstype in NETWORK_FS


def trash_dir():
    """The user's trash folder (home volume only; USB sticks have their own .Trash-<uid>).
    None on Windows: $Recycle.Bin cannot be browsed."""
    if WIN:
        return None
    if sys.platform == "darwin":
        return os.path.expanduser("~/.Trash")
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(data, "Trash", "files")


def drives():
    """[(label, path)]: home, /, mounted volumes, gvfs network shares mounted by Nemo.
    Windows: home and every drive letter (local, USB, mapped network drives)."""
    home = os.path.expanduser("~")
    entries = [("Home", home)] if WIN else [("Home", home), ("/", "/")]
    # each look at most remote.WAIT s: a hung network mount blocks statfs (WP76); path "" = disabled entry
    ok, volumes = remote.timed("volumes", _volumes)
    entries += volumes if ok else [("Volumes not responding (a network mount hangs)", "")]
    ok, shares = remote.timed(remote.GVFS, _gvfs_shares)
    entries += shares if ok else [(f"{remote.GVFS} not responding", "")]
    return entries + remote.sshfs_mounts()


def _volumes():
    entries = []
    for v in QStorageInfo.mountedVolumes():
        root = os.path.normpath(v.rootPath())
        if v.isValid() and v.isReady() and os.path.isdir(root) and os.path.dirname(root) != remote.MOUNTS and \
                (WIN or is_drive(root + "/", bytes(v.fileSystemType()).decode())):
            free = f"{format_size(v.bytesAvailable())} free of {format_size(v.bytesTotal())}"
            entries.append((f"{v.displayName()}  ({free})", root))
    return entries


def _gvfs_shares():
    gvfs = remote.GVFS
    try:
        return [(remote.label(name), os.path.join(gvfs, name)) for name in sorted(os.listdir(gvfs))]
    except OSError:
        return []  # shortcut: gvfs missing or not readable, shares then simply do not appear


MAC = sys.platform == "darwin"


def menu_label(text):
    """WP54: menu text with the key as macOS users press it (Qt maps Ctrl shortcuts to Cmd there)."""
    name, tab, key = text.rpartition("\t")  # only the key: the part before the tab can hold a file name
    return name + tab + key.replace("Ctrl+", "Cmd+") if MAC else text


HISTORY = 50  # entries per direction and panel
POLL = 100  # ms between looks at the directory-size thread
# Alt+←/→ (Linux), Cmd+[ / Cmd+] (macOS; Qt reports Cmd as Control there): (modifier, key) -> forward
HISTORY_KEYS = ({(Qt.ControlModifier, Qt.Key_BracketLeft): False, (Qt.ControlModifier, Qt.Key_BracketRight): True}
                if sys.platform == "darwin" else
                {(Qt.AltModifier, Qt.Key_Left): False, (Qt.AltModifier, Qt.Key_Right): True})
HISTORY_TIPS = ("Back", "Cmd+[" if sys.platform == "darwin" else "Alt+←"), ("Forward", "Cmd+]" if sys.platform == "darwin" else "Alt+→")
HISTORY_MENU = 15  # entries in the right-click list of the ◀ / ▶ buttons
TAB_MOD = Qt.MetaModifier if sys.platform == "darwin" else Qt.ControlModifier  # Ctrl+Tab: the real Ctrl key, Cmd+Tab is the OS's
SHIFT_MOVES = {Qt.Key_Up: QAbstractItemView.MoveUp, Qt.Key_Down: QAbstractItemView.MoveDown,
               Qt.Key_PageUp: QAbstractItemView.MovePageUp, Qt.Key_PageDown: QAbstractItemView.MovePageDown,
               Qt.Key_Home: QAbstractItemView.MoveHome, Qt.Key_End: QAbstractItemView.MoveEnd}


class MarkDelegate(QStyledItemDelegate):
    """The cursor row is drawn in the theme's highlighted text colour, which hides the mark colour."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if option.state & QStyle.State_Selected and index.data(Qt.ForegroundRole) == MARK_COLOR:
            option.palette.setColor(QPalette.HighlightedText, MARK_CURSOR_COLOR)


class FileView(QTreeView):
    """List view with NC keys. Keys it does not handle fall through to Qt (arrows, quick search)."""
    focused = Signal()
    tab_pressed = Signal()
    dropped = Signal(list, str, bool)  # paths, destination directory, move
    zoomed = Signal(int)  # font step: 1 bigger, -1 smaller, 0 system size

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setItemDelegate(MarkDelegate(self))
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.AscendingOrder)
        self.doubleClicked.connect(lambda _: panel.open_current())
        # QShortcut, not keyPressEvent: on macOS non-US layouts (German "+") Cmd reports the US key code,
        # the shortcut map also tries the layout's other keys.
        for k, step in FONT_KEYS.items():
            QShortcut(QKeySequence("Ctrl+" + k), self, lambda s=step: self.zoomed.emit(s)).setContext(
                Qt.WidgetShortcut)

    def event(self, e):
        # Tab is consumed by QWidget focus chaining before keyPressEvent, so catch it here.
        if e.type() == e.Type.KeyPress and e.key() == Qt.Key_Tab and not e.modifiers():
            self.tab_pressed.emit()
            return True
        if e.type() == e.Type.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and e.modifiers() & TAB_MOD:
            self.panel.next_tab(-1 if e.key() == Qt.Key_Backtab or e.modifiers() & Qt.ShiftModifier else 1)
            return True
        return super().event(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.focused.emit()

    def keyPressEvent(self, e):
        key, text = e.key(), e.text()
        plain = not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
        p = self.panel
        # Arrow keys carry KeypadModifier on macOS (and some X11 setups); it does not count.
        if e.modifiers() & Qt.ControlModifier and text in FONT_KEYS:  # before history: German Cmd++ may come as Cmd+]
            self.zoomed.emit(FONT_KEYS[text])
        elif e.matches(QKeySequence.Copy):  # before Insert: also Ctrl+Insert / Shift+Insert on Linux and Windows
            p.copy_files()
        elif e.matches(QKeySequence.Paste):
            p.paste_files()
        elif e.modifiers() & ~Qt.KeypadModifier == Qt.ShiftModifier and key in SHIFT_MOVES:
            p.shift_mark(self.moveCursor(SHIFT_MOVES[key], Qt.NoModifier))
        elif (e.modifiers() & ~Qt.KeypadModifier, key) in HISTORY_KEYS:
            p.history(HISTORY_KEYS[e.modifiers() & ~Qt.KeypadModifier, key])
        elif e.modifiers() & ~Qt.KeypadModifier == Qt.AltModifier and key == Qt.Key_Down:
            p.history_list()
        elif plain and key == Qt.Key_Insert:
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
        elif plain and text == "*":
            p.cycle_marks()
        elif plain and key == Qt.Key_Escape and p.filter_text:
            p.set_name_filter("")
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier and e.angleDelta().y():
            self.zoomed.emit(1 if e.angleDelta().y() > 0 else -1)
        else:
            super().wheelEvent(e)

    def mousePressEvent(self, e):
        if e.button() in (Qt.BackButton, Qt.ForwardButton):  # thumb buttons of the mouse
            self.panel.history(e.button() == Qt.ForwardButton)
            return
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

    # --- drag & drop ---------------------------------------------------------------
    def drag_paths(self):
        """The marks if the dragged (cursor) item is marked, else just that item."""
        p, idx = self.panel, self.currentIndex()
        path = p.path_of(idx)
        if not path or p.name_of(idx) == "..":
            return []
        return p.marked_paths() if path in p.proxy.marked else [path]

    def startDrag(self, actions):
        paths = self.drag_paths()
        if not paths:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(path) for path in paths])
        drag = QDrag(self)
        drag.setMimeData(mime)
        # Copy only: other apps (Nemo, Finder) must never move or delete our files on their own.
        # A Shift-drag into the other panel is still a move, ncmd does that itself in dropEvent.
        drag.exec(Qt.CopyAction, Qt.CopyAction)

    def drop_target(self, e):
        """(paths, dest_dir, move) for an acceptable drop, else None. Only local files."""
        urls = e.mimeData().urls() if e.mimeData().hasUrls() else []
        p = self.panel
        if not urls or not all(u.isLocalFile() for u in urls) or p.results:  # no drop into search results
            return None
        paths = [os.path.normpath(u.toLocalFile()) for u in urls]
        idx = self.indexAt(e.position().toPoint())
        dest = p.cwd
        if idx.isValid() and p.name_of(idx) != ".." and p.proxy.fs.isDir(p.proxy.mapToSource(idx)):
            dest = p.path_of(idx)
        if all(path == dest or os.path.dirname(path) == dest for path in paths):
            return None  # onto itself or into the folder it already is in: almost always a slip
        return paths, dest, bool(e.modifiers() & Qt.ShiftModifier)

    def dragEnterEvent(self, e):
        # Accept any local files here; dragMoveEvent decides per row where a drop is allowed.
        if e.mimeData().hasUrls() and all(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        target = self.drop_target(e)
        if target:
            paths, dest, move = target
            e.setDropAction(Qt.CopyAction)  # what the source is told; a move is done by us
            e.accept()
            self.panel.status.setText(f"Drop: {'move' if move else 'copy'} {len(paths)} item(s) to {dest}")
        else:
            e.ignore()
            self.panel.update_status()

    def dragLeaveEvent(self, e):
        self.panel.update_status()

    def dropEvent(self, e):
        target = self.drop_target(e)
        self.panel.update_status()
        if not target:
            return e.ignore()
        e.setDropAction(Qt.CopyAction)
        e.accept()
        # Run the job after the drop returns: a modal dialog inside dropEvent would block the
        # drag source (another app waits for the drop to finish).
        QTimer.singleShot(0, lambda: self.dropped.emit(*target))


class Panel(QWidget):
    def __init__(self, path):
        super().__init__()
        self.fs = QFileSystemModel(self)
        self.show_hidden = False
        self.set_filter()
        self.proxy = FileProxy(self.fs)
        self.cwd = None
        self.filter_text = ""  # as typed for Ctrl+Shift+F; per panel, gone when leaving the directory
        self._pending = None  # name to put the cursor on once the directory has loaded
        self._shift_run = None  # (cwd, anchor row, marks before the run, cursor row and marks after the last move)
        self.back, self.forward = [], []  # directory history: (path, name under the cursor when left)
        self._dir_sizes = {}  # marked directory -> bytes, filled by the measuring thread
        self._measure_job = None  # (generation, directories, thread)
        self.results = None  # WP71: ResultModel while Find files hits are shown (cwd is the search root)
        self._git_gen, self._git_job = 0, None  # WP69: newest wanted run, (generation, thread, result list)
        self._git_loading = False  # cwd still filling in: model signals are the listing, not changes
        self._git_timer = QTimer(self, singleShot=True, interval=500, timeout=self.git_refresh)

        self.path_edit = QLineEdit()
        self.path_edit.returnPressed.connect(self._path_entered)
        self.path_edit.installEventFilter(self)  # a click on a parent part of the path goes there
        self.path_edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.path_edit.customContextMenuRequested.connect(
            lambda pos: self._path_menu(pos).exec(self.path_edit.mapToGlobal(pos)))
        self.drive_button = QToolButton(text="▾", toolTip=menu_label("Drives (Ctrl+1 / Ctrl+2)"))
        self.drive_button.setFocusPolicy(Qt.NoFocus)
        self.drive_button.clicked.connect(self.drive_menu)
        self.nav_buttons = []  # ◀ / ▶: history of this panel, right click lists it
        for forward, text in ((False, "◀"), (True, "▶")):
            b = QToolButton(text=text, enabled=False)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, f=forward: self.history(f))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(
                lambda pos, f=forward, b=b: self._history_menu(f).exec(b.mapToGlobal(pos)))
            self.nav_buttons.append(b)
        self.menu_button = QToolButton(text="☰", toolTip="Commands for this directory (F9)")  # the window opens it
        self.menu_button.setFocusPolicy(Qt.NoFocus)
        self.view = FileView(self)
        self.view.setModel(self.proxy)
        self.view.focused.connect(self.show_path)
        header = self.view.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col, width in ((1, 60), (2, 90), (3, 130)):
            header.resizeSection(col, width)
        self.status = QLabel()
        # WP70 tabs: the active tab's state lives in the panel's attributes, the others in states
        self.tab_bar = QTabBar(tabsClosable=True, focusPolicy=Qt.NoFocus, expanding=False, visible=False)
        self.tab_bar.addTab("")
        self.tab_bar.currentChanged.connect(self.switch_tab)
        self.tab_bar.tabCloseRequested.connect(self.close_tab)
        self.states, self.tab = [None], 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tab_bar)
        bar = QHBoxLayout()
        bar.setSpacing(2)
        for b in self.nav_buttons:
            bar.addWidget(b)
        bar.addWidget(self.drive_button)
        bar.addWidget(self.path_edit)
        bar.addWidget(self.menu_button)
        layout.addLayout(bar)
        layout.addWidget(self.view)
        layout.addWidget(self.status)

        self.fs.directoryLoaded.connect(self._loaded)
        for signal in (self.fs.rowsInserted, self.fs.rowsRemoved, self.fs.dataChanged):  # F2, F7, edits from outside
            signal.connect(self._git_later)
        self.proxy.rowsInserted.connect(lambda *_: self._apply_pending(final=False))
        if not self.navigate(path):  # start dir gone (USB stick, typo on the command line): home
            log.warning("Start directory not usable: %s", self.status.text())
            self.navigate(os.path.expanduser("~"))

    # --- navigation -------------------------------------------------------------
    def set_filter(self):
        flags = QDir.AllEntries | QDir.AllDirs | QDir.NoDot | QDir.System
        self.fs.setFilter(flags | QDir.Hidden if self.show_hidden else flags)

    def toggle_hidden(self):
        self.show_hidden = not self.show_hidden
        self.set_filter()
        self.update_status()

    def navigate(self, path, select="..", record=True):
        path = os.path.abspath(os.path.expanduser(path))
        ok, is_dir = remote.timed(path, os.path.isdir, path)
        if not ok:
            return self._fail(f"Not responding: {path} (a network mount hangs; Disconnect it in the drive menu)")
        if not is_dir:
            return self._fail(f"Not a directory: {path}")
        if not os.access(path, os.R_OK | os.X_OK):
            return self._fail(f"Permission denied: {path}")
        if record and self.cwd and path != self.cwd:
            self.back = (self.back + [self._here()])[-HISTORY:]
            self.forward = []
        if path != self.cwd and self.filter_text:
            self.filter_text = ""
            self.proxy.set_patterns([])
        if self.results:
            self.results = None
            self._source(self.fs)
        self.cwd = path
        self.proxy.marked.clear()
        self._pending = select
        self.view.setRootIndex(self.proxy.mapFromSource(self.fs.setRootPath(path)))
        self.path_edit.setText(path)
        self.tab_bar.setTabText(self.tab, favorites.menu_name(os.path.basename(path) or path))  # root: "/" or "C:\"
        self.tab_bar.setTabToolTip(self.tab, path)
        self._apply_pending(final=False)
        self._git_loading = True  # rows filling in now are no change: navigate runs git itself
        self.git_refresh()
        self.update_status()
        self._update_nav()
        return True

    def _update_nav(self):
        for b, entries, (word, keys) in zip(self.nav_buttons, (self.back, self.forward), HISTORY_TIPS):
            b.setEnabled(bool(entries))
            b.setToolTip(f"{word} to {entries[-1][0]} ({keys}; list: right click or Alt+↓)" if entries else word)

    def _history_menu(self, *directions):
        """Right click on ◀ / ▶: one direction; Alt+Down: back, then forward below a separator."""
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for forward in directions:
            entries = self.forward if forward else self.back
            if entries and menu.actions():
                menu.addSection("Forward")
            for i in range(len(entries) - 1, max(-1, len(entries) - 1 - HISTORY_MENU), -1):
                menu.addAction(favorites.menu_name(entries[i][0]), lambda i=i, f=forward: self.history(f, i))
        return menu

    def history_list(self):
        """Alt+Down: the history list (what the right click on ◀ / ▶ shows) by keyboard."""
        menu = self._history_menu(False, True)
        if menu.actions():
            b = self.nav_buttons[0]
            menu.exec(b.mapToGlobal(b.rect().bottomLeft()))
        else:
            menu.close()
            self.status.setText("No history yet")

    def _drive_menu(self):
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        mounts = []
        backend = remote.backend()
        for label, path in drives():
            if not path:
                menu.addAction(favorites.menu_name(label)).setEnabled(False)
                continue
            menu.addAction(favorites.menu_name(label), lambda p=path: self.navigate(p)).setToolTip(path)
            # unmounting volumes and shares needs gio; ncmd's own sshfs servers do not
            if (backend == "gio" or remote.is_mount(path)) and path not in (os.path.expanduser("~"), "/"):
                mounts.append((label.split("  (")[0], path))  # without the "free of" part
        menu.addSeparator()
        connect = menu.addAction("Connect to server (SSH)…", self.connect_server)
        connect.setToolTip({"gio": "mounts sftp:// with GVFS (gio)", "sshfs": "mounts with sshfs"}.get(
            backend, "not installed: shows what to install"))
        for label, path in mounts:
            verb = "Disconnect" if path.startswith(remote.GVFS + os.sep) or remote.is_mount(path) else "Unmount"
            menu.addAction(f"{verb} {favorites.menu_name(label)}",
                           lambda p=path, t=f"{verb}ed {label}": self.unmount(p, t))
        menu.addSeparator()
        tree, problem = favorites.load()
        if problem:
            self.status.setText(problem)
        favorites.fill_menu(menu, tree, self.navigate)
        menu.addAction(menu_label("Add current directory to favorites…\tCtrl+D"),lambda: favorites.add_dialog(self, self.cwd))
        menu.addAction("Manage favorites…", lambda: favorites.manage_dialog(self))
        menu.addSeparator()
        trash = trash_dir()
        # Browsing only: restore/empty stay with the OS, which keeps .trashinfo / Put Back data right.
        if trash:
            menu.addAction("Trash (browse)", lambda: self.navigate(trash)).setEnabled(os.path.isdir(trash))
        menu.addAction("Open trash in file manager (restore, empty)", self.open_trash)
        menu.setToolTipsVisible(True)
        return menu

    def connect_server(self):
        """Ask for [user@]host[:port][/path] (recent ones offered), mount it, go there."""
        if not remote.available():
            QMessageBox.information(self, "Connect to server (SSH)", remote.install_hint())
            return
        recent = remote.recent()
        text, ok = QInputDialog.getItem(self, "Connect to server (SSH)", "user@host[:port][/path]:",
                                        recent or [""], 0, True)
        if not ok or not text.strip():
            return
        try:
            uri, host, user, port, path = remote.parse(text)
        except ValueError as e:
            self.status.setText(str(e))
            return

        def ask_password(parent):
            password, ok = QInputDialog.getText(parent, "Connect to server (SSH)", f"Password for {uri}:",
                                                QLineEdit.Password)
            return password if ok else None

        error = self._busy("Connect to server (SSH)", f"Connecting to {uri} …",
                           lambda gui: remote.mount(uri, lambda: gui(ask_password)))
        mounted = None if error else remote.mount_dir(host, user, port)
        if not mounted:
            self.status.setText(f"{uri}: {error or 'connected, but the mount was not found'}")
            return
        remote.remember(text.strip())
        target = os.path.join(mounted, path.lstrip("/"))
        home = os.path.join(mounted, "home", user)
        if path == "/" and user and os.path.isdir(home):  # no path given: the user's home if there
            target = home
        self.navigate(target)

    def unmount(self, path, done_text):
        """Server, share or USB stick; panels inside it go home first, so nothing keeps it busy."""
        for panel in self.window().findChildren(Panel):
            if panel.cwd == path or (panel.cwd or "").startswith(path + os.sep):
                panel.navigate(os.path.expanduser("~"))
        quick = getattr(self.window(), "quick", None)  # a PDF in the quick view keeps its file open
        if quick is not None and (quick.path or "").startswith(path + os.sep):
            quick.clear()
        verb = done_text.split()[0][:-2]  # "Disconnected x" -> "Disconnect"
        error = self._busy(verb, f"{verb}ing {path} …", lambda gui: remote.unmount(path))
        self.status.setText(f"{path}: {error}" if error else done_text)

    def _busy(self, title, text, fn):
        """fn(gui) in a worker thread behind a modal dialog with Cancel (Esc), so the window keeps
        drawing while a server answers (WP76). gui(f) runs f(dialog) in the GUI thread (the password
        question) and returns its result. Cancel kills the running command (remote.CANCEL).
        Returns fn's result, 'Cancelled' if the worker did not stop in time."""
        calls, answers, result = queue.Queue(), queue.Queue(), []

        def gui(f):  # worker thread: block until the GUI answered
            calls.put(f)
            return answers.get()

        def work():
            try:
                result.append(fn(gui))
            except Exception as e:  # a bug must not leave the dialog open forever
                log.exception("%s failed", text)
                result.append(str(e))

        remote.CANCEL.clear()
        dialog = QProgressDialog(text, "Cancel", 0, 0, self)
        dialog.setWindowTitle(title)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumWidth(420)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.canceled.connect(remote.CANCEL.set)  # the command dies, the worker ends, tick closes
        thread = threading.Thread(target=work, name=text, daemon=True)

        def tick():
            try:
                f = calls.get_nowait()
            except queue.Empty:
                pass
            else:
                timer.stop()  # the question runs its own event loop; no ticks meanwhile
                answers.put(f(dialog))
                timer.start()
            if not thread.is_alive():
                timer.stop()
                dialog.accept()

        timer = QTimer(dialog, interval=50, timeout=tick)
        thread.start()
        timer.start()
        dialog.exec()
        timer.stop()
        if thread.is_alive():  # Cancel, Esc or the window's X
            remote.CANCEL.set()
        end = time.monotonic() + 2 * remote.WAIT  # a worker stuck in a hung mount is left behind
        while thread.is_alive() and time.monotonic() < end:
            try:
                calls.get(timeout=0.05)
                answers.put(None)
            except queue.Empty:
                pass
        dialog.deleteLater()
        return result[0] if result else "Cancelled"

    def open_trash(self):
        if WIN:
            if not QProcess.startDetached("explorer.exe", ["shell:RecycleBinFolder"])[0]:
                self.status.setText("Could not start explorer.exe")
            return
        url = QUrl.fromLocalFile(trash_dir()) if sys.platform == "darwin" else QUrl("trash:///")
        if not QDesktopServices.openUrl(url):
            self.status.setText("No file manager to open the trash")

    def drive_menu(self):
        self.view.setFocus()  # makes this the active panel
        self.show_path()
        self._drive_menu().exec(self.drive_button.mapToGlobal(self.drive_button.rect().bottomLeft()))

    def show_path(self):
        """The path bar says where the panel is; text typed there without Enter goes."""
        self.path_edit.setText(f"Search results: {self.cwd}" if self.results else self.cwd or "")

    def _fail(self, msg):
        self.status.setText(msg)
        self.show_path()
        return False

    def _path_entered(self):
        if self.navigate(self.path_edit.text()):
            self.view.setFocus()

    def _part_at(self, pos):
        """(directory, child on the way down) for the parent part of the path bar under pos; None for the last
        part, the space after the text and inside archives (the bar shows the unpack folder there)."""
        text = self.path_edit.text()
        end = text.find(os.sep, self.path_edit.cursorPositionAt(pos))
        if end < 0 or self.results or archive.archive_of(self.cwd):
            return None
        target = os.path.normpath(text[:end + 1])  # keeps the root: "/", "C:\"
        return (target, text[end + 1:].split(os.sep)[0]) if target != self.cwd else None

    def eventFilter(self, obj, e):
        if (obj is self.path_edit and e.type() == QEvent.MouseButtonPress and e.button() == Qt.LeftButton
                and not self.path_edit.hasFocus()):  # while typing, clicks place the text cursor
            part = self._part_at(e.position().toPoint())
            if part:
                if self.navigate(*part):  # cursor on the folder you came from, like Backspace
                    self.view.setFocus()
                return True
        return super().eventFilter(obj, e)

    def _path_menu(self, pos):
        """The line edit's own menu with Copy path (and the clicked parent's path) on top."""
        menu = self.path_edit.createStandardContextMenu()
        menu.setAttribute(Qt.WA_DeleteOnClose)
        first = menu.actions()[0] if menu.actions() else None
        part = self._part_at(pos)
        entries = [("Copy path", self.cwd)] + ([(f"Copy path to '{os.path.basename(part[0]) or part[0]}'",
                                                  part[0])] if part else [])
        for label, path in entries:
            action = QAction(favorites.menu_name(label), menu)
            action.triggered.connect(lambda _=False, p=path: QApplication.clipboard().setText(p))
            menu.insertAction(first, action)
        menu.insertSeparator(first)
        return menu

    def _loaded(self, path):
        if os.path.abspath(path) == self.cwd:
            self._git_loading = False
            self._apply_pending(final=True)
            self.update_status()

    def _apply_pending(self, final):
        root = self.view.rootIndex()
        rows = self.proxy.rowCount(root)
        if self._pending is None or not rows:
            return
        for r in range(rows):
            idx = self.proxy.index(r, 0, root)
            if self.proxy.fs.fileName(self.proxy.mapToSource(idx)) == self._pending:
                self.view.setCurrentIndex(idx)
                self._pending = None
                return
        if final:  # wanted name is not there (e.g. '/' has no '..'): take the first row
            self.view.setCurrentIndex(self.proxy.index(0, 0, root))
            self._pending = None

    def _here(self):
        return self.cwd, ".." if self.results else self.name_of(self.view.currentIndex()) or ".."

    def history(self, forward, index=None):
        """Alt+← / Alt+→, ◀ / ▶: like a browser; directories that are gone (or unreadable) are skipped.
        index: jump to that entry of the list (right-click menu); the ones passed move to the other list."""
        if self.results:  # the result list is no history entry: first back to the search root
            return self.go_up()
        src, dst = (self.forward, self.back) if forward else (self.back, self.forward)
        passed = []
        while src:
            i = len(src) - 1
            path, name = src.pop()
            if os.path.isdir(path) and os.access(path, os.R_OK | os.X_OK):
                if index is None or i <= index:
                    dst.append(self._here())
                    dst.extend(passed)
                    self.navigate(path, select=name, record=False)
                    return
                passed.append((path, name))
        src.extend(reversed(passed))  # nothing to go to: keep what was only passed
        self._update_nav()

    # --- tabs (WP70) ---------------------------------------------------------------
    def _state(self, cwd=None, name=None):
        """The active tab as a dict; with cwd: a fresh tab there (own empty history, no marks)."""
        if cwd:
            return {"cwd": cwd, "back": [], "forward": [], "name": name or "..", "marked": set(), "filter": ""}
        return {"cwd": self.cwd, "back": self.back, "forward": self.forward, "name": self._here()[1],
                "marked": set() if self.results else set(self.proxy.marked), "filter": self.filter_text}

    def _load(self, i):
        """Make tab i the active one: its directory, history, cursor, marks and filter."""
        st, self.tab = self.states[i], i
        self.states[i] = None
        with QSignalBlocker(self.tab_bar):
            self.tab_bar.setCurrentIndex(i)
        self.back, self.forward = st["back"], st["forward"]
        if not self.navigate(st["cwd"], select=st["name"], record=False):  # gone meanwhile: home
            self.navigate(os.path.expanduser("~"), record=False)
        elif st["filter"] != self.filter_text:  # navigate kept the old tab's filter (same directory)
            self.set_name_filter(st["filter"])
        if self.cwd == st["cwd"]:
            self.proxy.marked.update(st["marked"])
        self.tab_bar.setVisible(len(self.states) > 1)
        self._update_nav()
        self.update_status()
        self.view.viewport().update()

    def switch_tab(self, i):
        """Click on a tab / Ctrl+Tab."""
        if i != self.tab and 0 <= i < len(self.states):
            self.states[self.tab] = self._state()
            self._load(i)

    def next_tab(self, step):
        """Ctrl+Tab / Ctrl+Shift+Tab: the next / previous tab, round."""
        self.switch_tab((self.tab + step) % len(self.states))

    def new_tab(self, path=None):
        """Ctrl+N: a tab in this directory, cursor kept; path (Open in new tab): a tab there."""
        self.states[self.tab] = self._state()
        self.states.append(self._state(path or self.cwd, None if path else self._here()[1]))
        with QSignalBlocker(self.tab_bar):
            self.tab_bar.addTab("")
        self._load(len(self.states) - 1)

    def close_tab(self, i=None):
        """Ctrl+W / ×: close tab i (default the active one); the last tab stays. Then the right neighbour."""
        i = self.tab if i is None or i is False else i
        if len(self.states) < 2:
            return
        self.states.pop(i)
        with QSignalBlocker(self.tab_bar):
            self.tab_bar.removeTab(i)
        if i == self.tab:
            self._load(min(i, len(self.states) - 1))
        else:
            self.tab -= i < self.tab
            with QSignalBlocker(self.tab_bar):
                self.tab_bar.setCurrentIndex(self.tab)
            self.tab_bar.setVisible(len(self.states) > 1)

    def tab_paths(self):
        """Directories of all tabs in order (saved on quit)."""
        return [self.cwd if i == self.tab else st["cwd"] for i, st in enumerate(self.states)]

    def restore_tabs(self, paths, active):
        """Start: the saved tabs; ones whose directory is gone are dropped (logged), none left: as is."""
        keep = [p for p in paths if os.path.isdir(p)]
        for p in paths:
            if p not in keep:
                log.info("Tab dropped, directory is gone: %s", p)
        if not keep:
            return
        active = paths[active] if 0 <= active < len(paths) and paths[active] in keep else keep[0]
        with QSignalBlocker(self.tab_bar):
            while self.tab_bar.count() < len(keep):
                self.tab_bar.addTab("")
        self.states = []
        for i, p in enumerate(keep):
            self.states.append(self._state(p))
            self.tab_bar.setTabText(i, favorites.menu_name(os.path.basename(p) or p))
            self.tab_bar.setTabToolTip(i, p)
        self._load(keep.index(active))

    def _source(self, model):
        """Switch the list between the file system and a ResultModel (the old ResultModel goes)."""
        old = self.proxy.fs
        self.proxy.fs = model
        self.proxy.setSourceModel(model)
        if old is not self.fs and old is not model:
            old.deleteLater()

    def show_results(self, paths):
        """WP71: Find files hits as a flat list here until Backspace or any navigation; cwd stays the search root."""
        if self.filter_text:
            self.set_name_filter("")
        self.proxy.marked.clear()
        self._pending = None
        self.results = ResultModel(self.cwd, paths, self)
        self._source(self.results)
        self.view.setRootIndex(QModelIndex())
        self.view.setCurrentIndex(self.proxy.index(0, 0))
        self.show_path()
        self.update_status()

    def go_up(self):
        if self.results:  # back to the search root, cursor on the file if it lies right there
            path = self.current_path()
            return self.navigate(self.cwd, select=os.path.basename(path)
                                 if path and os.path.dirname(path) == self.cwd else "..")
        arc = archive.archive_of(self.cwd)
        if arc:  # top of an unpacked archive: back to the archive file
            self.navigate(os.path.dirname(arc), select=os.path.basename(arc))
            return
        parent = os.path.dirname(self.cwd)
        if parent != self.cwd:
            self.navigate(parent, select=os.path.basename(self.cwd))

    def path_of(self, index):
        # normpath: Qt gives C:/x on Windows, Python C:\x; all paths in ncmd are the Python form
        return os.path.normpath(self.proxy.fs.filePath(self.proxy.mapToSource(index))) if index.isValid() else None

    def name_of(self, index):
        return self.proxy.fs.fileName(self.proxy.mapToSource(index)) if index.isValid() else None

    def current_path(self):
        return self.path_of(self.view.currentIndex())

    def current_dir_under_cursor(self):
        """Directory under the cursor, or the panel's own path for files and '..'."""
        idx = self.view.currentIndex()
        if idx.isValid() and self.name_of(idx) != ".." and self.proxy.fs.isDir(self.proxy.mapToSource(idx)):
            return self.path_of(idx)
        return self.cwd

    def open_current(self):
        idx = self.view.currentIndex()
        if not idx.isValid():
            return
        if self.name_of(idx) == "..":
            self.go_up()
        elif self.proxy.fs.isDir(self.proxy.mapToSource(idx)):
            self.navigate(self.path_of(idx))
        elif archive.kind(self.path_of(idx)):
            self.open_archive(self.path_of(idx))
        else:
            self.open_external(self.path_of(idx))

    def open_archive(self, path):
        """Enter on an archive: unpack it to a temporary copy (once) and show that."""
        root = archive.cached(path)
        if not root:
            from . import jobs  # jobs imports this module
            root = archive.target(path)
            log.info("Open archive: %s -> %s", path, root)
            job = jobs.run_job(self, f"Open {os.path.basename(path)}", archive.extract, path, root)
            if not job.cancelled:
                jobs.show_errors(self, "Open archive: errors", job)
            if job.cancelled or not os.listdir(root):
                archive.discard(root)
                return
            archive.register(path, root)
        self.navigate(root)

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

    def shift_mark(self, target):
        """Shift+arrow: marks = marks before this run + rows from the anchor to the cursor.

        A run continues while the cursor is where the last Shift move left it; going back
        towards the anchor unmarks again, marks from before the run stay.
        """
        cur = self.view.currentIndex()
        if not target.isValid() or not cur.isValid():
            return
        run = self._shift_run
        # A new run starts after any other cursor move or mark change (Space, +, F5 unmarking, …).
        if not run or run[0] != self.cwd or run[3] != cur.row() or run[4] != self.proxy.marked:
            run = (self.cwd, cur.row(), set(self.proxy.marked), None, None)
        _, anchor, base, _, _ = run
        marks = set(base)
        for r in range(min(anchor, target.row()), max(anchor, target.row()) + 1):
            idx = self.proxy.index(r, 0, self.view.rootIndex())
            if self.name_of(idx) != "..":
                marks.add(self.path_of(idx))
        self.proxy.marked.clear()
        self.proxy.marked.update(marks)  # same set object: FileProxy keeps a reference
        self.view.setCurrentIndex(target)
        self._shift_run = (self.cwd, anchor, base, target.row(), marks)
        self.view.viewport().update()
        self.update_status()

    def ask_pattern(self, mark):
        pattern, ok = QInputDialog.getText(self, "Mark" if mark else "Unmark", "Pattern:",
                                           text=self.cursor_pattern() if mark else "*")
        if ok and pattern.strip():
            self.mark_pattern(pattern, mark)

    def ask_filter(self):
        """Ctrl+Shift+F: show only the files matching the patterns; empty input shows all again."""
        if self.results:
            return
        text, ok = QInputDialog.getText(self, "Filter", "Show files matching (empty: all):",
                                        text=self.filter_text or self.cursor_pattern())
        if ok:
            self.set_name_filter(text)

    def set_name_filter(self, text):
        """Hide the files not matching text (folders and '..' stay); marks of hidden files are dropped."""
        self.filter_text = text.strip()
        self.proxy.set_patterns(fold(self.filter_text).split())
        shown = {path for _, path in self._items(dirs=True)}
        self.proxy.marked.difference_update(  # marks in subfolders (Find files → Mark all) are not affected
            [p for p in self.proxy.marked if os.path.dirname(p) == self.cwd and p not in shown])
        if not self.view.currentIndex().isValid():
            self.view.setCurrentIndex(self.proxy.index(0, 0, self.view.rootIndex()))
        self.view.viewport().update()
        self.update_status()

    def cursor_pattern(self):
        """`*.ext` of the cursor file (Enter marks all of that type), else `*`; `[*?` in ext escaped."""
        idx = self.view.currentIndex()
        if not idx.isValid():
            return "*"
        ext = split_name(self.name_of(idx), self.proxy.fs.isDir(self.proxy.mapToSource(idx)))[1]
        # patterns are split on whitespace, so a type with a space cannot be written as one
        return f"*.{glob.escape(ext)}" if ext and not any(c.isspace() for c in ext) else "*"

    def _items(self, dirs=False):
        """(source index, path) of the files in the panel, with dirs=True also of the dirs ('..' never)."""
        root = self.view.rootIndex()
        for r in range(self.proxy.rowCount(root)):
            src = self.proxy.mapToSource(self.proxy.index(r, 0, root))
            if self.proxy.fs.fileName(src) != ".." and (dirs or not self.proxy.fs.isDir(src)):
                yield src, os.path.normpath(self.proxy.fs.filePath(src))

    def mark_pattern(self, pattern, mark=True):
        """Mark files (not dirs) / unmark files and dirs matching any of the space-separated patterns, ignoring case."""
        patterns = fold(pattern).split()
        for src, path in self._items(dirs=not mark):  # dirs too when unmarking: `-` Enter clears every mark
            if not matches(self.proxy.fs.fileName(src), patterns):
                continue
            if mark:
                self.proxy.marked.add(path)
            else:
                self.proxy.marked.discard(path)
        self.view.viewport().update()
        self.update_status()

    def cycle_marks(self):
        """`*`: all files marked; pressed again all files and dirs; then the files only again."""
        files = {path for _, path in self._items()}
        everything = {path for _, path in self._items(dirs=True)}
        self.set_marks(everything if self.proxy.marked == files and files != everything else files)
        self.update_status()

    kept_marks = {}  # directory -> marks kept there (WP82); on the class: shared by both panels and all tabs

    def keep_marks(self):
        """Ctrl+S: remember this directory's marks until ncmd closes; without marks the old set stays."""
        if self.results:
            self.status.setText("Not in search results")
        elif not self.proxy.marked:
            self.status.setText("Nothing marked, nothing kept")
        else:
            self.kept_marks[self.cwd] = set(self.proxy.marked)
            n = len(self.proxy.marked)
            self.status.setText(f"{n} mark{'s' * (n != 1)} kept")

    def restore_marks(self):
        """Ctrl+Shift+S: replace the marks by the kept ones that still exist and are not hidden here."""
        if self.results:
            self.status.setText("Not in search results")
            return
        kept = self.kept_marks.get(self.cwd)
        if not kept:
            self.status.setText("No marks kept for this directory")
            return
        there = {p for p in kept if os.path.lexists(p)}
        below = {p for p in there if os.path.dirname(p) != self.cwd}  # Find files → Mark all
        marks = below | there & {path for _, path in self._items(dirs=True)}
        if marks:
            self.set_marks(marks)
        notes = [f" · {n} {what}" for n, what in ((len(kept - there), "missing"), (len(there - marks), "hidden"),
                                                  (len(below), "in subfolders")) if n]
        self.status.setText(f"{len(marks) or 'No'} mark{'s' * (len(marks) != 1)} restored{''.join(notes)}")

    def marked_paths(self):
        return sorted(self.proxy.marked)

    def selection(self):
        """What F5-F8 act on: the marks, else the item under the cursor ('..' is never one)."""
        if self.proxy.marked:
            return self.marked_paths()
        idx = self.view.currentIndex()
        return [self.path_of(idx)] if idx.isValid() and self.name_of(idx) != ".." else []

    def copy_files(self):
        """Ctrl+C: the selection as files on the clipboard, to paste in Explorer, Finder, Nemo or the other panel."""
        paths = self.selection()
        if not paths:
            return
        urls = [QUrl.fromLocalFile(path) for path in paths]
        mime = QMimeData()
        mime.setUrls(urls)
        # GNOME file managers (Nautilus, Nemo, Caja) paste only this format
        mime.setData(GNOME_FILES, ("copy\n" + "\n".join(u.toString() for u in urls)).encode())
        QApplication.clipboard().setMimeData(mime)
        self.status.setText(f"Copied {len(paths)} item(s) to the clipboard")

    def paste_files(self):
        """Ctrl+V: copy the files on the clipboard into this directory; a cut in another app is copied too."""
        if self.results:
            return
        mime = QApplication.clipboard().mimeData()
        urls = mime.urls() if mime else []
        if not urls and mime and mime.hasFormat(GNOME_FILES):
            urls = [QUrl(line) for line in bytes(mime.data(GNOME_FILES)).decode().splitlines()[1:]]
        paths = [os.path.normpath(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if not paths:
            self.status.setText("The clipboard holds no files")
            return
        self.view.dropped.emit(paths, self.cwd, False)  # same copy job as a drop

    def set_marks(self, paths):
        """Replace all marks (status line is left to the caller)."""
        self.proxy.marked.clear()
        self.proxy.marked.update(paths)  # same set object: FileProxy keeps a reference
        self.view.viewport().update()

    def clear_marks(self):
        self.unmark(list(self.proxy.marked))

    def unmark(self, paths):
        """After every file job (and F8); in search results also drops the hits that are gone."""
        self.proxy.marked.difference_update(paths)
        if self.results:
            self.results.prune()
        self.view.viewport().update()
        self.git_refresh()
        self.update_status()

    def select(self, name):
        """Put the cursor on name, now or as soon as the file system model shows it."""
        self._pending = name
        self._apply_pending(final=False)

    # --- display ----------------------------------------------------------------
    def update_status(self):
        marked = self.proxy.marked
        prefix = f"Filter {self.filter_text} · " if self.filter_text else ""
        if marked:
            dirs = [p for p in marked if fileops._is_dir(p)]  # symlinks to directories count as 0, like files
            missing = [d for d in dirs if d not in self._dir_sizes]
            size = (sum(os.path.getsize(p) for p in marked if os.path.isfile(p))
                    + sum(self._dir_sizes.get(d, 0) for d in dirs))
            elsewhere = sum(os.path.dirname(p) != self.cwd for p in marked)  # Find files → Mark all
            note = f" · {elsewhere} in subfolders" if elsewhere else ""
            self.status.setText(f"{prefix}{len(marked)} marked, {format_size(size)}{' …' if missing else ''}{note}")
            if missing:
                self._measure(missing)
        else:
            self._dir_sizes.clear()  # sizes may have changed by the next marking (copy, delete)
            if self._measure_job:  # a run still going must not write its old sizes back
                gen, _, thread = self._measure_job
                self._measure_job = (gen + 1, set(), thread)
            rows = self.proxy.rowCount(self.view.rootIndex())
            has_up = rows and self.name_of(self.proxy.index(0, 0, self.view.rootIndex())) == ".."
            if self.results:
                return self.status.setText(f"{rows} search results · Backspace: back to the directory")
            if self.filter_text:
                total = self.fs.rowCount(self.proxy.mapToSource(self.view.rootIndex())) - bool(has_up)
                return self.status.setText(f"{prefix}{rows - bool(has_up)} of {total} items")
            arc = archive.inside(self.cwd or "")
            note = f" · in {os.path.basename(arc)} (temporary copy, changes are not saved)" if arc else self._free()
            self.status.setText(f"{rows - bool(has_up)} items{note}")

    def _free(self):
        """' · 12.4 GB free' for the panel's volume, ' · free: ?' if it does not answer, '' if unknown."""
        if not self.cwd:
            return ""
        try:
            ok, usage = remote.timed(self.cwd, shutil.disk_usage, self.cwd)
        except OSError:
            return ""
        return f" · {format_size(usage.free)} free" if ok else " · free: ?"

    def _measure(self, dirs):
        """Sizes of marked directories in a worker thread (no Qt there); polled until done."""
        job = self._measure_job
        if job and job[2].is_alive() and set(dirs) <= job[1]:
            return  # already being measured
        gen = (job[0] + 1) if job else 1

        def work():
            for d in dirs:
                # shortcut: a newer marking stops the old run between directories, not inside a huge one
                if self._measure_job[0] != gen:
                    return
                size = fileops.measure([d])[0]
                if self._measure_job[0] == gen:  # marks changed meanwhile: the size may be stale
                    self._dir_sizes[d] = size

        thread = threading.Thread(target=work, daemon=True)
        self._measure_job = (gen, set(dirs), thread)
        thread.start()
        QTimer.singleShot(POLL, self, self._poll_measure)

    def _poll_measure(self):
        if self._measure_job[2].is_alive():
            QTimer.singleShot(POLL, self, self._poll_measure)
        else:
            self.update_status()

    def git_refresh(self):
        """WP69: git status of cwd in a worker thread, polled; one run at a time, the newest request wins."""
        self._git_gen += 1
        if not (self._git_job and self._git_job[1].is_alive()):
            self._git_start()  # else _poll_git starts it when the running one ends

    def _git_later(self, *_):
        """File model changed (F2, F7, edits from outside): one run 0.5 s later; not restarted, so a folder
        written to all the time (a log) still refreshes twice a second."""
        if not self._git_loading and not self._git_timer.isActive():
            self._git_timer.start()

    def _git_start(self):
        gen, cwd, out = self._git_gen, self.cwd, []
        if not settings().value("git_status", True, type=bool):
            self.proxy.git = None
            return self.view.viewport().update()
        thread = threading.Thread(target=lambda: out.append(None if is_network(cwd) else gitstatus.status(cwd)),
                                  daemon=True)
        self._git_job = (gen, thread, out)
        thread.start()
        QTimer.singleShot(POLL, self, self._poll_git)

    def _poll_git(self):
        gen, thread, out = self._git_job
        if thread.is_alive():
            return QTimer.singleShot(POLL, self, self._poll_git)
        if gen != self._git_gen:  # directory or files changed meanwhile: that result is stale
            return self._git_start()
        self.proxy.git = out[0] if out else None
        self.view.viewport().update()

    def set_active(self, active):
        self.path_edit.setStyleSheet(
            "background: palette(highlight); color: palette(highlighted-text);" if active else "")
