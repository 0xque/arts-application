from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSplitter,
    QSplitterHandle, QStyle, QStyleOptionButton, QStylePainter, QWidget,
)

DARK = {
    "canvas": "#09090b", "base": "#18181e", "panel": "#212129",
    "popup": "#2a2a34", "ink": "#f4f4f5", "dim": "#b0b0ba",
    "soft": "#96969f", "line": "#34343d", "edge": "#494953",
    "quiet": "#292930", "hover": "#33333b", "accent": "#bdadf1",
    "selected": "#353047", "disabled": "#85858f", "primary_hover": "#ffffff",
}
LIGHT = {
    "canvas": "#ebebee", "base": "#f6f6f8", "panel": "#ffffff",
    "popup": "#ffffff", "ink": "#1a1b22", "dim": "#4d4e59",
    "soft": "#5e606c", "line": "#d7d7df", "edge": "#8f909c",
    "quiet": "#e9e9ef", "hover": "#dedee6", "accent": "#553f91",
    "selected": "#e5dcfa", "disabled": "#686874", "primary_hover": "#343442",
}
STATUS = {
    "ready": "#3aa460", "busy": "#f2af48", "error": "#ee4848",
    "idle": "#96969f",
}


def stylesheet(light=False):
    c = LIGHT if light else DARK
    return f"""
    QWidget {{ color: {c['ink']}; font-size: 13px; }}
    QMainWindow, QDialog, QMessageBox, QFileDialog {{ background: {c['base']}; }}
    QFrame#rail, QFrame#statusbar {{ background: {c['base']}; }}
    QFrame#surface, QFrame#inspector {{ background: {c['panel']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QFrame#divider {{ background: {c['line']}; max-height: 1px; }}
    QLabel#muted {{ color: {c['dim']}; }}
    QLabel#caption {{ color: {c['dim']}; font-size: 12px; }}
    QLabel#title {{ font-size: 29px; font-weight: 700; }}
    QLabel#section {{ font-size: 15px; font-weight: 650; }}
    QLabel#railTitle {{ font-size: 21px; font-weight: 700; }}
    QLabel#mono {{ color: {c['dim']}; font-family: "Consolas", "DejaVu Sans Mono"; font-size: 12px; }}
    QPushButton {{
        background: {c['quiet']}; border: 2px solid transparent; border-radius: 10px;
        min-height: 28px; padding: 0 10px; font-weight: 600;
    }}
    QPushButton:hover {{ background: {c['hover']}; }}
    QPushButton:pressed {{ background: {c['edge']}; }}
    QPushButton:focus {{ border-color: {c['ink']}; }}
    QPushButton:disabled {{ color: {c['disabled']}; background: transparent; }}
    QPushButton[variant="primary"]:enabled {{ color: {c['canvas']}; background: {c['ink']}; }}
    QPushButton[variant="primary"]:hover {{ background: {c['primary_hover']}; }}
    QPushButton[variant="primary"]:focus {{ border-color: {c['accent']}; }}
    QPushButton[variant="ghost"], QPushButton[variant="rail"] {{ background: transparent; color: {c['dim']}; }}
    QPushButton[variant="ghost"]:hover, QPushButton[variant="rail"]:hover {{ background: {c['hover']}; color: {c['ink']}; }}
    QPushButton[variant="rail"] {{ text-align: left; min-height: 32px; padding-left: 10px; }}
    QPushButton[variant="rail"]:checked {{ background: {c['selected']}; color: {c['accent']}; }}
    QPushButton[variant="small"] {{ min-height: 24px; border-radius: 9px; padding: 0 7px; }}
    QFrame#segment {{ background: {c['quiet']}; border-radius: 16px; }}
    QPushButton[variant="segment"] {{ min-height: 24px; border-radius: 14px; background: transparent; color: {c['dim']}; padding: 0 8px; }}
    QPushButton[variant="segment"]:checked {{ background: {c['selected']}; color: {c['accent']}; }}
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {c['quiet']}; border: 1px solid {c['line']}; border-radius: 8px;
        min-height: 28px; padding: 2px 7px; selection-background-color: {c['selected']};
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {c['ink']}; }}
    QComboBox QAbstractItemView, QMenu {{
        background: {c['popup']}; color: {c['ink']}; border: 1px solid {c['edge']};
        padding: 5px; selection-background-color: {c['selected']}; selection-color: {c['ink']};
    }}
    QMenu::item {{ padding: 7px 25px 7px 10px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {c['selected']}; }}
    QMenu::item:disabled {{ color: {c['disabled']}; }}
    QToolTip {{ background: {c['popup']}; color: {c['ink']}; border: 1px solid {c['edge']}; padding: 4px; }}
    QListWidget, QTableWidget {{ background: transparent; border: 1px solid {c['line']}; border-radius: 8px; outline: none; }}
    QListWidget:focus, QTableWidget:focus {{ border-color: {c['ink']}; }}
    QListWidget::item {{ padding: 9px 8px; border-bottom: 1px solid {c['line']}; }}
    QListWidget::item:selected, QTableWidget::item:selected {{ background: {c['selected']}; color: {c['ink']}; }}
    QHeaderView::section {{ background: {c['quiet']}; color: {c['dim']}; padding: 6px; border: 0; }}
    QCheckBox:focus {{ color: {c['accent']}; }}
    QScrollArea {{ border: 0; background: transparent; }}
    QSlider::groove:horizontal {{ height: 4px; background: {c['edge']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {c['accent']}; width: 12px; margin: -4px 0; border-radius: 6px; }}
    QSlider:focus {{ border: 1px solid {c['ink']}; border-radius: 5px; }}
    """


def label(text="", role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    return widget


class Button(QPushButton):
    def paintEvent(self, event):
        if not self.isDown():
            super().paintEvent(event)
            return
        painter = QStylePainter(self)
        center = self.rect().center()
        painter.translate(center)
        painter.scale(0.96, 0.96)
        painter.translate(-center)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)


def button(title, target=None, variant="quiet", hint=""):
    widget = Button(title)
    widget.setProperty("variant", variant)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if target:
        widget.clicked.connect(lambda checked=False: target())
    if hint:
        widget.setToolTip(hint)
    return widget


class Status(QWidget):
    def __init__(self, text, tone="idle"):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.dot = QFrame()
        self.dot.setFixedSize(8, 8)
        self.text = label(role="caption")
        row.addWidget(self.dot)
        row.addWidget(self.text)
        self.set_status(text, tone)

    def set_status(self, text, tone="idle"):
        self.text.setText(text)
        self.setAccessibleName(text)
        self.setToolTip(text)
        self.dot.setStyleSheet(f"background: {STATUS[tone]}; border-radius: 4px;")


class Segmented(QFrame):
    changed = Signal(int)

    def __init__(self, name, choices):
        super().__init__()
        self.setObjectName("segment")
        self.setAccessibleName(name)
        self.group = QButtonGroup(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        for index, text in enumerate(choices):
            option = button(text, variant="segment")
            option.setCheckable(True)
            self.group.addButton(option, index)
            row.addWidget(option)
        self.set_index(0)
        self.group.idClicked.connect(self.changed)

    def set_index(self, index):
        self.group.button(index).setChecked(True)


class RailHandle(QSplitterHandle):
    def __init__(self, orientation, splitter):
        super().__init__(orientation, splitter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Resize navigation rail")
        self.setToolTip("Drag or use arrow keys to resize. Double-click to collapse or restore.")
        self.original = None

    def paintEvent(self, event):
        painter = QPainter(self)
        color = self.palette().text().color() if self.hasFocus() else QColor("#494953")
        painter.setPen(QPen(color, 2 if self.hasFocus() else 1))
        center = self.rect().center().x()
        painter.drawLine(center, 0, center, self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRect(center - 1, self.height() // 2 - 11, 3, 22), 2, 2)

    def mousePressEvent(self, event):
        self.setFocus()
        self.original = self.splitter().sizes()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.original = None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self.original is None:
            return
        current = self.splitter().sizes()[0]
        snap = next((width for width in (168, 196, 224) if abs(current - width) <= 5), None)
        if snap is not None:
            self.splitter().resize_rail(snap)

    def mouseDoubleClickEvent(self, event):
        self.splitter().toggle_rail()

    def keyPressEvent(self, event):
        splitter = self.splitter()
        key = event.key()
        width = splitter.sizes()[0]
        step = 24 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 12
        if key == Qt.Key.Key_Escape and self.original is not None:
            splitter.setSizes(self.original)
            self.original = None
        elif key == Qt.Key.Key_Home:
            splitter.resize_rail(0)
        elif key == Qt.Key.Key_End:
            splitter.resize_rail(280)
        elif key == Qt.Key.Key_Right:
            splitter.resize_rail(max(168, width + step))
        elif key == Qt.Key.Key_Left:
            splitter.resize_rail(width - step if width > 168 else 0)
        else:
            super().keyPressEvent(event)


class RailSplit(QSplitter):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setHandleWidth(8)
        self.remembered = 196

    def createHandle(self):
        return RailHandle(self.orientation(), self)

    def resize_rail(self, width):
        old, main = self.sizes()
        if width == 0 and old > 0:
            self.remembered = old
        width = max(0, min(width, old + main))
        self.setSizes([width, old + main - width])

    def toggle_rail(self):
        self.resize_rail(0 if self.sizes()[0] else self.remembered)
