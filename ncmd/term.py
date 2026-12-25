"""Docked terminal (WP24): the user's shell on a pty, emulated by pyte, painted in a Qt widget.

Linux and macOS only (pty); on Windows SUPPORTED is False and Ctrl+T falls back to the external
terminal. Window-wide shortcuts (F5, Del, Ctrl+Q, …) are kept away while the terminal has focus,
so every key reaches the shell except Ctrl+T (hide), Ctrl+Shift+T (external) and Ctrl+Tab (back
to the panel).
"""
import collections
import contextlib
import copy
import logging
import os
import shlex
import signal
import struct
import subprocess
import sys

import pyte
from PySide6.QtCore import QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtGui import (QClipboard, QColor, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QPainter,
                           QPalette)
from PySide6.QtWidgets import QMenu, QWidget

from .settingsdlg import settings

try:
    import fcntl
    import termios
    SUPPORTED = True
except ImportError:  # Windows: no pty
    SUPPORTED = False

log = logging.getLogger(__name__)
MAC = sys.platform == "darwin"
DECCKM = 1 << 5  # pyte keeps private modes shifted by 5; DECCKM = application cursor keys
BRACKETED = 2004 << 5  # bracketed paste, switched on by bash/zsh
MOD = "Cmd" if MAC else "Ctrl"
FONT_KEYS = {Qt.Key_Plus: 1, Qt.Key_Equal: 1, Qt.Key_Minus: -1, Qt.Key_0: 0}  # with Ctrl, like the viewer
# macOS: with Cmd Qt may report the key of the layout's Latin command layer (German "+" key = "]"), the text stays
FONT_TEXT = {"+": 1, "=": 1, "-": -1, "0": 0}
MIN_FONT, MAX_FONT = 6, 40
HISTORY = 5000  # scrollback lines kept
WHEEL_STEP = 40  # angle delta per line: one 120° notch scrolls 3 lines
ALT_MODES = {47, 1047, 1049}  # alternate screen (xterm); 1049 is what less/vim/htop send
FOLLOW_MS = 150  # quiet time after shell output before the shell's directory is read (WP57)


def shell_cwd(pid):
    """Current directory of process pid (symlinks resolved by the OS); OSError if it cannot be read."""
    if not MAC:
        return os.readlink(f"/proc/{pid}/cwd")
    import ctypes  # macOS: proc_pidinfo(PROC_PIDVNODEPATHINFO), no lsof process after every prompt
    size, path_at = 2 * (152 + 1024), 152  # 2 × (vnode_info + MAXPATHLEN); the cwd's path comes first
    buf = ctypes.create_string_buffer(size)
    if ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True).proc_pidinfo(pid, 9, 0, buf, size) != size:
        raise OSError(ctypes.get_errno(), f"proc_pidinfo failed for pid {pid}")
    return os.fsdecode(buf.raw[path_at:path_at + 1024].split(b"\0", 1)[0])


class Screen(pyte.Screen):
    """pyte screen that keeps the lines scrolling off the top (WP47) and has the alternate screen
    of full-screen apps (WP50): less/vim draw on a blank screen, on exit the shell screen is back
    and their lines never reach the history.

    A window that got lower while the app ran drops the shell screen's top lines into the history
    on return, like resize() does; wider/narrower lines are not reflowed (neither does resize()).
    """

    def __init__(self, columns, lines):
        super().__init__(columns, lines)
        self.history = collections.deque(maxlen=HISTORY)
        self.pushed = 0  # lines ever added; the view uses it to stay put while output arrives
        self.saved = None  # (buffer, cursor or None, lines) of the shell screen while the alternate screen is up

    def reset(self):  # ESC c (`reset`): back on the main screen
        self.saved = None
        super().reset()

    def _keep(self, count):
        if self.saved:  # alternate screen: a pager's lines are not shell output
            return
        self.history.extend(self.buffer[y] for y in range(count))  # line objects: pyte replaces, never edits them
        self.pushed += count

    def set_mode(self, *modes, **kwargs):
        if kwargs.get("private") and ALT_MODES & set(modes) and not self.saved:
            # only 1049 saves the cursor (xterm); 47/1047 just switch the buffer
            self.saved = self.buffer, copy.copy(self.cursor) if 1049 in modes else None, self.lines
            self.buffer = collections.defaultdict(self.buffer.default_factory)
            self.dirty.update(range(self.lines))
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes, **kwargs):
        if kwargs.get("private") and ALT_MODES & set(modes) and self.saved:
            self.buffer, cursor, lines = self.saved
            self.saved = None
            shift = max(0, lines - self.lines)  # window got lower meanwhile: drop the top lines like resize() does
            if shift:
                self._keep(shift)
                self.buffer = collections.defaultdict(self.buffer.default_factory,
                                                      {y - shift: line for y, line in self.buffer.items() if y >= shift})
            if cursor:  # entered with 1049: its cursor comes back; 47/1047 leave the app's cursor where it is
                self.cursor = cursor
                self.cursor.y -= shift
            self.ensure_vbounds()
            self.ensure_hbounds()
            self.dirty.update(range(self.lines))
        super().reset_mode(*modes, **kwargs)

    def index(self):
        top, bottom = self.margins or (0, self.lines - 1)
        if top == 0 and self.cursor.y == bottom:
            self._keep(1)
        super().index()

    def resize(self, lines=None, columns=None):
        if lines and lines < self.lines:  # pyte drops the top lines
            self._keep(self.lines - lines)
        super().resize(lines, columns)

    def erase_in_display(self, how=0, *args, **kwargs):
        if how == 3:  # `clear` sends ESC[3J: forget the scrollback, like xterm
            self.history.clear()
        super().erase_in_display(how, *args, **kwargs)


def selected_text(lines, a, b):
    """Text between cells a and b ((row, col), either order, both included); line ends trimmed."""
    (r0, c0), (r1, c1) = sorted((a, b))
    rows = []
    for r in range(r0, r1 + 1):
        line = lines[r]
        rows.append(line[c0 if r == r0 else 0: c1 + 1 if r == r1 else len(line)].rstrip())
    return "\n".join(rows)


def login_shell():
    """The user's shell from the password database: apps started from the Finder/Dock may lack $SHELL."""
    import pwd  # Unix only, like the terminal itself
    try:
        return pwd.getpwuid(os.getuid()).pw_shell or "/bin/sh"
    except KeyError:
        return "/bin/sh"

COLORS = {  # xterm defaults; pyte names (incl. its 'bfightmagenta' typo, see .get fallback)
    "black": "#000000", "red": "#cd0000", "green": "#00cd00", "brown": "#cdcd00",
    "blue": "#0000ee", "magenta": "#cd00cd", "cyan": "#00cdcd", "white": "#e5e5e5",
    "brightblack": "#7f7f7f", "brightred": "#ff0000", "brightgreen": "#00ff00",
    "brightbrown": "#ffff00", "brightblue": "#5c5cff", "brightmagenta": "#ff00ff",
    "bfightmagenta": "#ff00ff", "brightcyan": "#00ffff", "brightwhite": "#ffffff",
}
KEYS = {
    Qt.Key_Return: b"\r", Qt.Key_Enter: b"\r", Qt.Key_Backspace: b"\x7f", Qt.Key_Tab: b"\t",
    Qt.Key_Backtab: b"\x1b[Z", Qt.Key_Escape: b"\x1b", Qt.Key_Insert: b"\x1b[2~",
    Qt.Key_Delete: b"\x1b[3~", Qt.Key_PageUp: b"\x1b[5~", Qt.Key_PageDown: b"\x1b[6~",
    Qt.Key_F1: b"\x1bOP", Qt.Key_F2: b"\x1bOQ", Qt.Key_F3: b"\x1bOR", Qt.Key_F4: b"\x1bOS",
    Qt.Key_F5: b"\x1b[15~", Qt.Key_F6: b"\x1b[17~", Qt.Key_F7: b"\x1b[18~", Qt.Key_F8: b"\x1b[19~",
    Qt.Key_F9: b"\x1b[20~", Qt.Key_F10: b"\x1b[21~", Qt.Key_F11: b"\x1b[23~", Qt.Key_F12: b"\x1b[24~",
}
CURSOR_KEYS = {Qt.Key_Up: b"A", Qt.Key_Down: b"B", Qt.Key_Right: b"C", Qt.Key_Left: b"D",
               Qt.Key_Home: b"H", Qt.Key_End: b"F"}
CTRL = Qt.MetaModifier if MAC else Qt.ControlModifier  # macOS: Qt's Control is Cmd, Meta is Ctrl


def key_bytes(key, mods, text, app_cursor=False):
    """Bytes a terminal sends for a key press (xterm conventions); b'' = nothing."""
    mods &= ~Qt.KeypadModifier
    if key in CURSOR_KEYS:
        return (b"\x1bO" if app_cursor else b"\x1b[") + CURSOR_KEYS[key]
    if key in KEYS:
        return KEYS[key]
    if MAC and mods & Qt.ControlModifier:  # Cmd+letter is a command on macOS, never typed into the shell
        return b""
    if mods & CTRL and Qt.Key_A <= key <= Qt.Key_Z:
        return bytes([key - Qt.Key_A + 1])
    if mods & CTRL and key in (Qt.Key_Space, Qt.Key_At):
        return b"\0"
    if mods & CTRL and Qt.Key_BracketLeft <= key <= Qt.Key_Underscore:  # [ \ ] ^ _
        return bytes([key - Qt.Key_BracketLeft + 0x1b])
    data = text.encode("utf-8")
    return b"\x1b" + data if data and mods & Qt.AltModifier else data


class Terminal(QWidget):
    finished = Signal()  # the shell exited
    leave = Signal()  # Ctrl+Tab: focus back to the panel
    moved = Signal(str)  # WP57: the shell itself changed its directory (cd at the prompt)

    def __init__(self, cwd, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled, False)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.default_size = font.pointSize() if font.pointSize() > 0 else 10  # -1: font set in pixels
        size = settings().value("terminal_font_size", self.default_size, type=int)
        font.setPointSize(min(MAX_FONT, max(MIN_FONT, size)))
        self.setFont(font)
        self.anchor, self.sel = None, None  # mouse selection: cells (row, col) of the view
        self.alt_job = False  # WP63: a job (not the shell itself) brought up the alternate screen
        self.scroll, self._wheel = 0, 0  # view: lines scrolled back into the history; wheel remainder
        self.screen = Screen(80, 24)
        self.screen.write_process_input = self._answer  # replies to cursor/device queries go to the app
        self.stream = pyte.ByteStream(self.screen)
        self.fd, slave = os.openpty()
        shell = os.environ.get("SHELL") or login_shell()
        env = dict(os.environ, TERM="xterm-256color", COLORTERM="")
        env.pop("COLUMNS", None)
        env.pop("LINES", None)
        try:
            # setsid + TIOCSCTTY: the shell gets the pty as controlling terminal (job control, Ctrl+C)
            self.proc = subprocess.Popen([shell], stdin=slave, stdout=slave, stderr=slave, cwd=cwd, env=env,
                                         start_new_session=True,
                                         preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        except OSError:
            os.close(self.fd)
            raise
        finally:
            os.close(slave)
        os.set_blocking(self.fd, False)
        self.dir = cwd  # the shell's directory as last seen or sent by cd()
        self.follow = QTimer(self, singleShot=True, interval=FOLLOW_MS, timeout=self._check_dir)
        self.follow.timeout.connect(self._shell_back)  # own slot: stays when _check_dir switches itself off
        log.info("Docked terminal: %s in %s (pid %d)", shell, cwd, self.proc.pid)
        self.notifier = QSocketNotifier(self.fd, QSocketNotifier.Read, self)
        self.notifier.activated.connect(self._read)
        self._resize_pty()

    # --- process side --------------------------------------------------------------------
    def write(self, data):
        if self.fd is not None and data:
            try:
                os.write(self.fd, data)
            except BlockingIOError:
                pass  # shortcut: pty buffer full (huge paste) drops the rest; queue it if that matters
            except OSError:
                self._done()

    def cd(self, path):
        """Follow the panel: cd to path if the shell waits at its prompt; a running program is left alone."""
        if path == self.dir or self.fd is None:
            return
        if self._idle():  # no job in the foreground. Ctrl+E Ctrl+U drop a half-typed line; the leading space keeps cd out of the history
            log.info("Docked terminal follows the panel: %s", path)
            self.write(b"\x05\x15 cd " + os.fsencode(shlex.quote(path)) + b"\r")
            self.dir = path

    def _idle(self):
        try:
            return os.tcgetpgrp(self.fd) == self.proc.pid
        except OSError:
            return False

    def _check_dir(self):
        """Output went quiet: if the shell itself (not a program it runs) is in a new directory, say so."""
        if self.fd is None or not self._idle():
            return
        try:
            cwd = shell_cwd(self.proc.pid)
        except OSError as e:
            log.warning("Panel cannot follow the docked terminal: %s", e)
            self.follow.timeout.disconnect(self._check_dir)  # off for this shell, not logged after every prompt
            return
        if cwd != os.path.realpath(self.dir):  # the OS gives the resolved path, the panel may sit in a symlink
            self.dir = cwd  # kept even if the panel cannot go there: no repeat after the next output
            self.moved.emit(cwd)

    def _shell_back(self):
        """An app killed on the alternate screen (kill -9 vim) never switched back: once the shell itself is in
        front again, its screen returns, with the shell's new prompt line on the cursor row."""
        s = self.screen
        if not (self.alt_job and self.fd is not None and self._idle()):
            return
        log.info("Docked terminal: a program left the alternate screen up, back to the shell screen")
        line, x = s.buffer[s.cursor.y], s.cursor.x  # the prompt the shell just drew on the alternate screen
        s.reset_mode(1049, private=True)
        s.buffer[s.cursor.y], s.cursor.x = line, x
        self.alt_job, self.sel = False, None
        self.update()

    def _answer(self, text):
        self.write(text.encode())

    def _read(self):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:  # EIO: the shell and everything on the pty is gone
            data = b""
        if not data:
            return self._done()
        self.feed(data)

    def feed(self, data):
        """Output of the shell to the screen."""
        pushed, saved = self.screen.pushed, self.screen.saved
        self.stream.feed(data)
        if self.screen.saved is not saved:  # screen switched: a selection would mark cells of the other screen
            self.sel = None
            # a job (not the shell's own fzf etc.) brought it up: _shell_back may end it if the job dies
            self.alt_job = self.screen.saved is not None and not self._idle()
        self.follow.start()  # restarted by every output: checked once the prompt is drawn
        if self.screen.saved:  # full-screen app: show its screen, not the history above it
            self.scroll = 0
        elif self.scroll:  # scrolled back: keep showing the same lines while output goes on below
            self.scroll = min(len(self.screen.history), self.scroll + self.screen.pushed - pushed)
        self.update()

    def _done(self):
        if self.fd is None:
            return
        self.notifier.setEnabled(False)
        os.close(self.fd)
        self.fd = None
        try:
            code = self.proc.wait(timeout=1)  # EIO comes as the shell exits; reap it, no zombie
        except subprocess.TimeoutExpired:  # shell closed the pty but lives on: hang it up
            with contextlib.suppress(OSError):
                os.killpg(self.proc.pid, signal.SIGHUP)
            code = "hung up"
        log.info("Docked terminal ended (exit code %s)", code)
        self.finished.emit()

    def close_shell(self):
        """ncmd quits: hang up like a terminal window closing (SIGHUP to the shell's session)."""
        if self.fd is None:
            return
        with contextlib.suppress(OSError):
            os.killpg(self.proc.pid, signal.SIGHUP)
        self.notifier.setEnabled(False)
        os.close(self.fd)
        self.fd = None
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    @property
    def alive(self):
        return self.fd is not None

    def text(self):
        """Screen content as lines (for tests and debugging)."""
        return [line.rstrip() for line in self.screen.display]

    # --- widget side ---------------------------------------------------------------------
    def _cell(self):
        fm = QFontMetrics(self.font())
        return max(1, fm.horizontalAdvance("M")), max(1, fm.height())

    def _resize_pty(self):
        if not self.isVisible():  # Ctrl+T hides it at width 0: 2 columns would cut every line for good
            return
        cw, ch = self._cell()
        cols, rows = max(2, self.width() // cw), max(2, self.height() // ch)
        if (cols, rows) != (self.screen.columns, self.screen.lines):
            self.screen.resize(rows, cols)
        if self.fd is not None:  # the kernel sends SIGWINCH to the app on the pty
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def resizeEvent(self, e):
        self._resize_pty()
        super().resizeEvent(e)

    def event(self, e):
        # Claim every key before the window's shortcuts see it, so F8/Del/Ctrl+Q go to the shell.
        if e.type() == e.Type.ShortcutOverride and not self._ours(e):
            e.accept()
            return True
        if e.type() == e.Type.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and not self._ours(e):
            self.keyPressEvent(e)  # Tab is shell completion, not focus change
            return True
        return super().event(e)

    @staticmethod
    def _ours(e):
        """Keys the window keeps: Ctrl+T (hide), Ctrl+Shift+T (external), Ctrl+Tab (back to the panel)."""
        mods = e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier | Qt.MetaModifier)
        return e.key() == Qt.Key_T and mods in (Qt.ControlModifier, Qt.ControlModifier | Qt.ShiftModifier) \
            or e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and mods & CTRL  # macOS: real Ctrl, Cmd+Tab is the OS's

    def keyPressEvent(self, e):
        ctrl_shift = e.modifiers() & Qt.ControlModifier and e.modifiers() & Qt.ShiftModifier
        if e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and e.modifiers() & CTRL:
            return self.leave.emit()
        if e.key() == Qt.Key_V and ctrl_shift or e.key() == Qt.Key_Insert and e.modifiers() & Qt.ShiftModifier:
            return self.paste(QClipboard.Clipboard)
        if e.key() == Qt.Key_C and ctrl_shift:  # like other terminals: copy, never an interrupt
            return self.copy(QClipboard.Clipboard)
        if e.modifiers() & Qt.ControlModifier and (e.text() in FONT_TEXT or e.key() in FONT_KEYS):
            return self.zoom(FONT_TEXT[e.text()] if e.text() in FONT_TEXT else FONT_KEYS[e.key()])
        if e.key() in (Qt.Key_PageUp, Qt.Key_PageDown) and e.modifiers() & Qt.ShiftModifier and not self.screen.saved:
            page = self.screen.lines - 1
            return self.scroll_by(page if e.key() == Qt.Key_PageUp else -page)
        if data := key_bytes(e.key(), e.modifiers(), e.text(), DECCKM in self.screen.mode):
            self.sel, self.scroll = None, 0  # typing shows the prompt again
            self.update()
            self.write(data)  # modifier-only presses give b''

    def scroll_by(self, lines):
        """View further back (positive) or forward (negative) in the history, clamped."""
        scroll = min(len(self.screen.history), max(0, self.scroll + lines))
        if scroll != self.scroll:
            self.scroll, self.sel = scroll, None
            self.update()

    def rows(self):
        """The pyte lines the view shows: the end of the history, then the screen."""
        s = self.screen
        screen = [s.buffer[y] for y in range(s.lines)]
        if not self.scroll:
            return screen
        n = len(s.history)
        top = max(0, n - self.scroll)  # index the visible lines only: islice/list walk all 5000 per paint
        return ([s.history[i] for i in range(top, min(n, top + s.lines))] + screen)[:s.lines]

    def view_text(self):
        """The view as strings, one per row (what selection and double click work on)."""
        return ["".join(line[x].data for x in range(self.screen.columns)) for line in self.rows()]

    # --- font size, selection, clipboard -------------------------------------------------
    def zoom(self, step):
        """Font size one point bigger (1), smaller (-1) or back to the system size (0); kept."""
        font = self.font()
        size = self.default_size if step == 0 else font.pointSize() + step
        font.setPointSize(min(MAX_FONT, max(MIN_FONT, size)))
        self.setFont(font)
        settings().setValue("terminal_font_size", font.pointSize())
        self._resize_pty()
        self.update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier and e.angleDelta().y():
            self.zoom(1 if e.angleDelta().y() > 0 else -1)
        elif e.angleDelta().y():  # touchpads send small steps: keep the remainder
            self._wheel += e.angleDelta().y()
            lines = int(self._wheel / WHEEL_STEP)
            self._wheel -= lines * WHEEL_STEP
            if self.screen.saved:  # less/vim: the wheel scrolls the app (arrow keys), like xterm's alternateScroll
                key = Qt.Key_Up if lines > 0 else Qt.Key_Down
                self.write(key_bytes(key, Qt.NoModifier, "", DECCKM in self.screen.mode) * abs(lines))
            else:
                self.scroll_by(lines)

    def _cell_at(self, pos):
        cw, ch = self._cell()
        return (min(self.screen.lines - 1, max(0, int(pos.y()) // ch)),
                min(self.screen.columns - 1, max(0, int(pos.x()) // cw)))

    def selection(self):
        return selected_text(self.view_text(), *self.sel) if self.sel else ""

    def copy(self, mode):
        if text := self.selection():
            QGuiApplication.clipboard().setText(text, mode)

    def paste(self, mode):
        self.insert(QGuiApplication.clipboard().text(mode))

    def insert(self, text):
        """Text at the prompt as if pasted: bracketed when the shell asked for it, so nothing runs."""
        data = text.replace("\r\n", "\r").replace("\n", "\r").encode()
        if data and BRACKETED in self.screen.mode:  # the shell inserts it as text, a newline does not run it
            data = b"\x1b[200~" + data.replace(b"\x1b[201~", b"") + b"\x1b[201~"
        if data:
            self.scroll = 0
            self.update()
        self.write(data)

    def menu(self):
        menu = QMenu(self)
        menu.addAction(f"Copy\t{MOD}+Shift+C", lambda: self.copy(QClipboard.Clipboard)).setEnabled(bool(self.sel))
        menu.addAction(f"Paste\t{MOD}+Shift+V", lambda: self.paste(QClipboard.Clipboard))
        return menu

    def contextMenuEvent(self, e):
        self.menu().exec(e.globalPos())

    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() == Qt.LeftButton:
            self.anchor, self.sel = self._cell_at(e.position()), None
            self.update()
        elif e.button() == Qt.MiddleButton:  # X11 habit: paste the last selection
            clip = QGuiApplication.clipboard()
            self.paste(QClipboard.Selection if clip.supportsSelection() else QClipboard.Clipboard)

    def mouseMoveEvent(self, e):
        if self.anchor and e.buttons() & Qt.LeftButton:
            self.sel = (self.anchor, self._cell_at(e.position()))
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.sel and QGuiApplication.clipboard().supportsSelection():
            self.copy(QClipboard.Selection)

    def mouseDoubleClickEvent(self, e):
        """Select the word (run of non-blank characters) under the mouse."""
        if e.button() != Qt.LeftButton:
            return
        row, col = self._cell_at(e.position())
        line = self.view_text()[row]
        if col >= len(line) or line[col].isspace():
            return
        start, end = col, col
        while start > 0 and not line[start - 1].isspace():
            start -= 1
        while end + 1 < len(line) and not line[end + 1].isspace():
            end += 1
        self.anchor, self.sel = (row, start), ((row, start), (row, end))
        self.mouseReleaseEvent(e)
        self.update()

    def focusNextPrevChild(self, forward):
        return False  # keep Tab

    def _color(self, name, default):
        if name == "default":
            return default
        if name in COLORS:
            return QColor(COLORS[name])
        return QColor("#" + name) if len(name) == 6 else default  # pyte gives 256/true colours as hex

    def paintEvent(self, e):
        p = QPainter(self)
        pal = self.palette()
        fg_default, bg_default = pal.color(QPalette.Text), pal.color(QPalette.Base)
        p.fillRect(self.rect(), bg_default)
        cw, ch = self._cell()
        ascent = QFontMetrics(self.font()).ascent()
        bold = QFont(self.font())
        bold.setBold(True)
        cur = self.screen.cursor
        for y, line in enumerate(self.rows()):
            x = 0
            while x < self.screen.columns:  # draw runs of equally styled cells in one go
                c = line[x]
                style = (c.fg, c.bg, c.bold, c.reverse, c.underscore)
                start, text = x, [c.data]
                x += 1
                while x < self.screen.columns and (line[x].fg, line[x].bg, line[x].bold, line[x].reverse,
                                                   line[x].underscore) == style:
                    text.append(line[x].data)
                    x += 1
                fg, bg = self._color(c.fg, fg_default), self._color(c.bg, bg_default)
                if c.reverse:
                    fg, bg = bg, fg
                if bg != bg_default:
                    p.fillRect(start * cw, y * ch, (x - start) * cw, ch, bg)
                if "".join(text).strip():
                    p.setFont(bold if c.bold else self.font())
                    p.setPen(fg)
                    for i, char in enumerate(text):  # per cell: real glyph widths are fractional, a run drifts
                        if char.strip():
                            p.drawText((start + i) * cw, y * ch + ascent, char)
                    if c.underscore:
                        p.drawLine(start * cw, y * ch + ascent + 1, x * cw, y * ch + ascent + 1)
        if self.sel:  # inverted cells, like the cursor
            (r0, c0), (r1, c1) = sorted(self.sel)
            p.setCompositionMode(QPainter.RasterOp_SourceXorDestination)
            for r in range(r0, r1 + 1):
                start, end = (c0 if r == r0 else 0), (c1 + 1 if r == r1 else self.screen.columns)
                p.fillRect(start * cw, r * ch, (end - start) * cw, ch, QColor("white"))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if self.scroll:  # where we are, top right
            p.setFont(self.font())
            label = f" ↑ {self.scroll} / {len(self.screen.history)} "
            box = p.boundingRect(self.rect(), Qt.AlignRight | Qt.AlignTop, label)
            p.fillRect(box, fg_default)
            p.setPen(bg_default)
            p.drawText(box, Qt.AlignCenter, label)
        if not cur.hidden and self.alive and cur.y + self.scroll < self.screen.lines:
            rect = (cur.x * cw, (cur.y + self.scroll) * ch, cw, ch)
            if self.hasFocus():
                p.setCompositionMode(QPainter.RasterOp_SourceXorDestination)
                p.fillRect(*rect, QColor("white"))
            else:
                p.setPen(fg_default)
                p.drawRect(rect[0], rect[1], cw - 1, ch - 1)
