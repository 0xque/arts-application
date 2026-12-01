"""Offscreen desktop interactions that do not require a Blender render."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QPushButton

from arts import app
from arts.core.project import Project
from arts.ui.window import Window


def test_window(window, destination):
    window.show()
    QTest.qWait(100)
    for index in range(window.stack.count()):
        QTest.mouseClick(window.nav_group.button(index), Qt.MouseButton.LeftButton)
        assert window.stack.currentIndex() == index
    QTest.mouseClick(window.theme.group.button(1), Qt.MouseButton.LeftButton)
    assert window.settings.value("light", False, bool)
    QTest.mouseClick(window.theme.group.button(0), Qt.MouseButton.LeftButton)
    assert not window.settings.value("light", True, bool)

    trigger = next(widget for widget in window.findChildren(QPushButton) if widget.text() == "Project options")
    menu = trigger.menu()
    opened = []
    menu.aboutToShow.connect(lambda: opened.append(True))
    QTimer.singleShot(20, lambda: QTest.keyClick(menu, Qt.Key.Key_Escape))
    trigger.setFocus()
    QTest.keyClick(trigger, Qt.Key.Key_Space)
    QTest.qWait(45)
    assert opened and not menu.isVisible(), (opened, menu.isVisible(), QApplication.focusWidget())
    assert QApplication.focusWidget() is trigger

    window.navigate(0)
    new_button = next(widget for widget in window.stack.currentWidget().findChildren(QPushButton)
                      if widget.text() == "New project…")
    picked = []

    def accept_file():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QFileDialog):
            dialog.setDirectory(str(destination.parent))
            dialog.selectFile(destination.name)
            edit = dialog.findChild(QLineEdit, "fileNameEdit")
            edit.setText(destination.name)
            picked.append(True)
            dialog.accept()

    QTimer.singleShot(50, accept_file)
    QTest.mouseClick(new_button, Qt.MouseButton.LeftButton)
    assert picked and destination.is_file()
    assert window.path == destination
    assert Project.load(destination).name == destination.stem
    assert window.demo_button.isEnabled()
    window.navigate(2)
    window.activateWindow()
    window.nav_group.button(2).setFocus()
    QTest.qWait(30)
    QTest.keySequence(window, QKeySequence("Ctrl+B"))
    assert window.split.sizes()[0] == 0
    QTest.keySequence(window, QKeySequence("Ctrl+B"))
    assert window.split.sizes()[0] >= 168


def main():
    with tempfile.TemporaryDirectory(prefix="arts-qt-") as tmp:
        root = Path(tmp)
        os.environ["XDG_CONFIG_HOME"] = str(root / "config")
        os.environ["XDG_CACHE_HOME"] = str(root / "cache")
        errors = []

        def factory():
            window = Window(cache=root / "render-cache")

            def run():
                try:
                    test_window(window, root / "Draft @ project.arts")
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    window.close()
                    QApplication.instance().quit()

            QTimer.singleShot(30, run)
            return window

        with patch.object(app, "Window", factory), patch.object(sys, "argv", ["arts"]):
            assert app.main() == 0
        if errors:
            raise errors[0]
        print("Navigation, theme segments, popup Escape and focus, new project dialog, and rail shortcut passed.")


if __name__ == "__main__":
    main()
