import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

source, dest = map(Path, sys.argv[1:])
renderer = QSvgRenderer(str(source))
if not renderer.isValid():
    raise SystemExit(f"Invalid SVG icon: {source}")
image = QImage(256, 256, QImage.Format.Format_RGBA8888)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
renderer.render(painter)
painter.end()
icon = Image.frombytes("RGBA", (256, 256), bytes(image.constBits()))
icon.save(dest, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
