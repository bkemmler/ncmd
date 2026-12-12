"""Docked terminal (WP24): the user's shell on a pty, emulated by pyte, painted in a Qt widget.

Linux and macOS only (pty); on Windows SUPPORTED is False and Ctrl+T falls back to the external
terminal. Window-wide shortcuts (F5, Del, Ctrl+Q, …) are kept away while the terminal has focus,
so every key reaches the shell except Ctrl+T (hide), Ctrl+Shift+T (external) and Ctrl+Tab (back
to the panel).
"""
import contextlib
import logging
import os
import signal
import struct
import subprocess
import sys

import pyte
from PySide6.QtCore import QSocketNotifier, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import QWidget

try:
    import fcntl
    import termios
    SUPPORTED = True
except ImportError:  # Windows: no pty
    SUPPORTED = False

log = logging.getLogger(__name__)
MAC = sys.platform == "darwin"
DECCKM = 1 << 5  # pyte keeps private modes shifted by 5; DECCKM = application cursor keys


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

    def __init__(self, cwd, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled, False)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.screen = pyte.Screen(80, 24)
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
        self.stream.feed(data)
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
        if e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and e.modifiers() & CTRL:
            return self.leave.emit()
        if e.key() == Qt.Key_V and e.modifiers() & Qt.ControlModifier and e.modifiers() & Qt.ShiftModifier \
                or e.key() == Qt.Key_Insert and e.modifiers() & Qt.ShiftModifier:
            return self.write(QGuiApplication.clipboard().text().replace("\n", "\r").encode())
        if data := key_bytes(e.key(), e.modifiers(), e.text(), DECCKM in self.screen.mode):
            self.write(data)  # modifier-only presses give b''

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
        for y in range(self.screen.lines):
            line = self.screen.buffer[y]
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
                run = "".join(text)
                if run.strip():
                    p.setFont(bold if c.bold else self.font())
                    p.setPen(fg)
                    p.drawText(start * cw, y * ch + ascent, run)
                    if c.underscore:
                        p.drawLine(start * cw, y * ch + ascent + 1, x * cw, y * ch + ascent + 1)
        if not cur.hidden and self.alive:
            rect = (cur.x * cw, cur.y * ch, cw, ch)
            if self.hasFocus():
                p.setCompositionMode(QPainter.RasterOp_SourceXorDestination)
                p.fillRect(*rect, QColor("white"))
            else:
                p.setPen(fg_default)
                p.drawRect(rect[0], rect[1], cw - 1, ch - 1)
