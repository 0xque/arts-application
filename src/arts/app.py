import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from arts.ui.window import Window


def main():
    parser = argparse.ArgumentParser(description="ArTs · Animated Renders to Sprites")
    parser.add_argument("project", nargs="?", type=Path)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("ArTs")
    app.setOrganizationName("ArTs")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).parent / "resources" / "arts.svg")))
    window = Window()
    window.show()
    if args.project:
        QTimer.singleShot(0, lambda: window.open_project(args.project))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
