"""Render the About logo (ncmd/about.py) as a 1024 px PNG for the macOS app icon.

    python packaging/make_icon.py build/ncmd.png

PyInstaller turns the PNG into ncmd.icns itself (needs Pillow).
"""
import sys

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from ncmd import about

SIZE = 1024


def render(path):
    image = QImage(SIZE, SIZE, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(about.LOGO)).render(painter)
    painter.end()
    if not image.save(path):
        raise SystemExit(f"could not write {path}")


if __name__ == "__main__":
    app = QGuiApplication(["make_icon", "-platform", "offscreen"])
    render(sys.argv[1])
