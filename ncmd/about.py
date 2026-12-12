"""About dialog: shown 5 s at start (main()) and from the settings dialog."""
import platform

from PySide6.QtCore import Qt, QTimer, qVersion
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from . import applog

NAME = "NiceCMD"

# Two file panels with a highlighted cursor row and a prompt; inline so no package data is needed.
LOGO = b"""<svg xmlns="http://www.w3.org/2000/svg" width="160" height="160" viewBox="0 0 160 160">
 <defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
   <stop offset="0" stop-color="#0f6cbd"/><stop offset="1" stop-color="#03787c"/>
  </linearGradient>
 </defs>
 <rect x="4" y="4" width="152" height="152" rx="30" fill="url(#bg)"/>
 <rect x="20" y="26" width="56" height="88" rx="6" fill="#ffffff" fill-opacity="0.92"/>
 <rect x="84" y="26" width="56" height="88" rx="6" fill="#ffffff" fill-opacity="0.92"/>
 <g fill="#0f6cbd" fill-opacity="0.55">
  <rect x="27" y="36" width="34" height="5" rx="2.5"/><rect x="27" y="48" width="42" height="5" rx="2.5"/>
  <rect x="27" y="72" width="30" height="5" rx="2.5"/><rect x="27" y="84" width="38" height="5" rx="2.5"/>
  <rect x="27" y="96" width="26" height="5" rx="2.5"/>
  <rect x="91" y="36" width="40" height="5" rx="2.5"/><rect x="91" y="48" width="28" height="5" rx="2.5"/>
  <rect x="91" y="60" width="36" height="5" rx="2.5"/><rect x="91" y="84" width="32" height="5" rx="2.5"/>
  <rect x="91" y="96" width="42" height="5" rx="2.5"/>
 </g>
 <rect x="23" y="57" width="50" height="11" rx="3" fill="#ffb900"/>
 <rect x="87" y="69" width="50" height="11" rx="3" fill="#03787c" fill-opacity="0.35"/>
 <path d="M30 126 l10 7 -10 7" fill="none" stroke="#ffffff" stroke-width="5" stroke-linecap="round"
       stroke-linejoin="round"/>
 <rect x="48" y="136" width="20" height="5" rx="2.5" fill="#ffffff"/>
</svg>"""


def logo():
    pixmap = QPixmap()
    pixmap.loadFromData(LOGO, "SVG")
    return pixmap


def show(parent, timeout=None):
    """Non-modal; with timeout (ms) it closes itself and does not take the keyboard from the main window."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"About {NAME}")
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    image = QLabel(pixmap=logo(), alignment=Qt.AlignCenter)
    title = QLabel(f"<h1 style='margin:0'>{NAME}</h1>", alignment=Qt.AlignCenter)
    text = QLabel(f"Version {applog.version()}<br>Two-panel file manager<br>"
                  f"<small>Python {platform.python_version()} · Qt {qVersion()}</small>", alignment=Qt.AlignCenter)
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.rejected.connect(dialog.reject)
    layout = QVBoxLayout(dialog)
    for widget in (image, title, text, buttons):
        layout.addWidget(widget)
    layout.setContentsMargins(32, 24, 32, 16)
    if timeout:
        dialog.setAttribute(Qt.WA_ShowWithoutActivating)  # typing at start goes to the panels
        QTimer.singleShot(timeout, dialog, dialog.close)  # context object: no call after a manual close
    dialog.show()
    if timeout:
        parent.activateWindow()  # for platforms/window managers that ignore WA_ShowWithoutActivating
    return dialog
