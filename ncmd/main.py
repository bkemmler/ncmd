"""Main window: two panels side by side, function key bar, window-wide shortcuts.

Usage: ncmd [LEFT_DIR] [RIGHT_DIR]
"""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QMainWindow, QPushButton, QSplitter,
                               QVBoxLayout, QWidget)

from .panel import Panel

MAC = sys.platform == "darwin"


class MainWindow(QMainWindow):
    def __init__(self, left=None, right=None):
        super().__init__()
        self.setWindowTitle("ncmd")
        self.resize(1200, 700)
        home = os.path.expanduser("~")
        self.left, self.right = Panel(left or home), Panel(right or home)
        self.active = self.left
        for panel in (self.left, self.right):
            panel.view.focused.connect(lambda p=panel: self.set_active(p))
            panel.view.tab_pressed.connect(self.switch_panel)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.left)
        splitter.addWidget(self.right)
        splitter.setChildrenCollapsible(False)

        fbar = QHBoxLayout()
        fbar.setSpacing(2)
        # Label, key, handler; handler None = not implemented yet (button disabled).
        fkeys = (("F3 View", "F3", None),
                 ("F4 Edit", "F4", self.edit),
                 ("F5 Copy", "F5", None),
                 ("F6 Move", "F6", None),
                 ("F7 MkDir", "F7", None),
                 ("F8 Delete", "F8", None))
        for label, key, handler in fkeys:
            button = QPushButton(label)
            button.setFocusPolicy(Qt.NoFocus)
            button.setEnabled(handler is not None)
            if handler:
                button.clicked.connect(handler)
                self._shortcut(key, handler)
            fbar.addWidget(button)

        self._shortcut("Ctrl+Shift+." if MAC else "Ctrl+H", self.toggle_hidden)
        self._shortcut("Ctrl+U", self.swap_panels)
        self._shortcut("Ctrl+Right", lambda: self.other_takes_path(self.right))
        self._shortcut("Ctrl+Left", lambda: self.other_takes_path(self.left))

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(splitter)
        layout.addLayout(fbar)
        self.setCentralWidget(central)
        self.set_active(self.left)
        self.left.view.setFocus()

    def _shortcut(self, key, handler):
        action = QAction(self)
        action.setShortcut(QKeySequence(key))
        action.triggered.connect(handler)
        self.addAction(action)

    @property
    def other(self):
        return self.right if self.active is self.left else self.left

    def set_active(self, panel):
        self.active = panel
        self.left.set_active(panel is self.left)
        self.right.set_active(panel is self.right)

    def switch_panel(self):
        target = self.other  # setFocus() below already flips self.active via the focused signal
        target.view.setFocus()
        self.set_active(target)

    def edit(self):
        path = self.active.current_path()
        if path and os.path.isfile(path):
            self.active.open_external(path)

    def toggle_hidden(self):
        self.left.toggle_hidden()
        self.right.toggle_hidden()

    def swap_panels(self):
        left, right = self.left.cwd, self.right.cwd
        self.left.navigate(right)
        self.right.navigate(left)

    def other_takes_path(self, target):
        source = self.left if target is self.right else self.right
        target.navigate(source.current_dir_under_cursor())


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ncmd")
    window = MainWindow(*sys.argv[1:3])
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
