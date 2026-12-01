from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFrame, QHBoxLayout, QSlider, QVBoxLayout, QWidget,
)

from arts.ui.primitives import DARK, LIGHT, Segmented, button, label


class Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Rendered sprite canvas")
        self.setMinimumSize(245, 220)
        self.image = QImage()
        self.zoom = 0
        self.background = 0
        self.custom_color = QColor("#524e5c")
        self.light = False
        self.overlay = False
        self.metadata = {}
        self.empty = "Import an FBX or inspect the sample animation."
        self.mark = QPixmap(str(Path(__file__).resolve().parents[1] / "resources" / "arts.svg"))

    def paintEvent(self, event):
        colors = LIGHT if self.light else DARK
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(colors["canvas"]))
        center = self.rect().center()
        if self.image.isNull():
            for x in range(center.x() % 22, self.width(), 22):
                for y in range(center.y() % 22, self.height(), 22):
                    p.fillRect(x, y, 1, 1, QColor(colors["line"]))
            p.fillRect(QRect(center.x() - 1, 0, 1, self.height()), QColor(colors["line"]))
            p.fillRect(QRect(0, center.y() - 1, self.width(), 1), QColor(colors["line"]))
            icon = QRect(center.x() - 37, center.y() - 62, 74, 74)
            p.drawPixmap(icon, self.mark, self.mark.rect())
            p.setPen(QColor(colors["ink"]))
            font = p.font()
            font.setBold(True)
            font.setPixelSize(15)
            p.setFont(font)
            p.drawText(QRect(8, center.y() + 24, self.width() - 16, 24), Qt.AlignmentFlag.AlignCenter, "No rendered frames")
            font.setBold(False)
            font.setPixelSize(12)
            p.setFont(font)
            p.setPen(QColor(colors["dim"]))
            p.drawText(QRect(8, center.y() + 50, self.width() - 16, 47),
                       Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, self.empty)
            return
        scale = self.zoom / 100 if self.zoom else min(
            (self.width() - 48) / self.image.width(), (self.height() - 44) / self.image.height()
        )
        w, h = self.image.width() * scale, self.image.height() * scale
        target = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        p.save()
        p.setClipRect(target)
        if self.background == 0:
            p.fillRect(target, QColor("#313139"))
            tile = 14
            x0, y0 = target.left(), target.top()
            first_col, first_row = max(0, int(-x0 // tile)), max(0, int(-y0 // tile))
            last_col = min(int(w // tile) + 1, int((self.width() - x0) // tile) + 1)
            last_row = min(int(h // tile) + 1, int((self.height() - y0) // tile) + 1)
            for row in range(first_row, last_row):
                for col in range(first_col, last_col):
                    if (row + col) % 2:
                        p.fillRect(QRectF(x0 + col * tile, y0 + row * tile, tile, tile), QColor("#383841"))
        else:
            p.fillRect(target, (QColor("#ffffff"), QColor("#7b7b80"), self.custom_color)[self.background - 1])
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1)
        p.drawImage(target, self.image)
        if self.overlay:
            origin = self.metadata.get("sprite_origin_px")
            baseline = self.metadata.get("ground_baseline_px")
            if baseline is not None:
                y = target.top() + baseline * scale
                p.setPen(QPen(QColor("#f2af48"), 1, Qt.PenStyle.DashLine))
                p.drawLine(int(target.left()), int(y), int(target.right()), int(y))
            if origin:
                x = int(target.left() + origin[0] * scale)
                y = int(target.top() + origin[1] * scale)
                p.setPen(QPen(QColor("#bdadf1"), 2))
                p.drawLine(x - 7, y, x + 7, y)
                p.drawLine(x, y - 7, x, y + 7)
        p.restore()
        p.setPen(QPen(QColor(colors["edge"]), 1))
        p.drawRect(target)


class Preview(QFrame):
    frame_changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("surface")
        self.paths = []
        self.images = OrderedDict()
        self.metadata = {}
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=12)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.first_play_frame = 0
        self.index = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(13, 10, 13, 10)
        toolbar.addWidget(label("Sprite preview", "section"))
        toolbar.addStretch()
        self.background = Segmented("Preview background", ("Grid", "White", "Gray"))
        self.background.changed.connect(self.change_background)
        toolbar.addWidget(self.background)
        self.color_control = button("Color…", self.choose_color, "small", "Set a custom preview background")
        toolbar.addWidget(self.color_control)
        layout.addLayout(toolbar)
        self.canvas = Canvas()
        layout.addWidget(self.canvas, 1)

        timeline = QVBoxLayout()
        timeline.setContentsMargins(14, 10, 14, 12)
        timeline.setSpacing(8)
        line = QHBoxLayout()
        self.counter = label("Frame — / —", "mono")
        line.addWidget(self.counter)
        line.addStretch()
        self.source_frame = label("SOURCE —", "mono")
        line.addWidget(self.source_frame)
        timeline.addLayout(line)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Animation timeline")
        self.slider.valueChanged.connect(self.scrub)
        timeline.addWidget(self.slider)
        transport = QHBoxLayout()
        self.back = button("‹", lambda: self.step(-1), "small", "Previous frame")
        self.restart = button("↶", lambda: self.scrub(0), "small", "Restart")
        self.play = button("Play", self.toggle_play, "primary", "Play or pause the sequence")
        self.forward = button("›", lambda: self.step(1), "small", "Next frame")
        for widget in (self.back, self.restart, self.play, self.forward):
            transport.addWidget(widget)
        self.speed = QComboBox()
        self.speed.setAccessibleName("Playback speed")
        for value in (0.25, 0.5, 1, 1.5, 2):
            self.speed.addItem(f"{value:g}×", value)
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(self.reset_clock)
        transport.addWidget(self.speed)
        self.loop = QCheckBox("Loop")
        self.loop.setChecked(True)
        transport.addWidget(self.loop)
        transport.addStretch()
        self.overlays = QCheckBox("Guides")
        self.overlays.setToolTip("Show the origin crosshair and ground baseline.")
        self.overlays.toggled.connect(self.set_overlays)
        transport.addWidget(self.overlays)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName("Preview zoom")
        for value, text in ((0, "Fit"), (50, "50%"), (100, "100%"), (200, "200%"), (400, "400%")):
            self.zoom.addItem(text, value)
        self.zoom.currentIndexChanged.connect(self.set_zoom)
        transport.addWidget(self.zoom)
        timeline.addLayout(transport)
        layout.addLayout(timeline)
        self.set_sequence(None, {})

    def set_zoom(self):
        self.canvas.zoom = self.zoom.currentData()
        self.canvas.update()

    def change_background(self, index):
        self.canvas.background = index
        self.canvas.update()

    def choose_color(self):
        color = QColorDialog.getColor(self.canvas.custom_color, self, "Preview background")
        if color.isValid():
            self.canvas.custom_color = color
            self.change_background(3)
            current = self.background.group.checkedButton()
            if current:
                self.background.group.setExclusive(False)
                current.setChecked(False)
                self.background.group.setExclusive(True)

    def set_overlays(self, state):
        self.canvas.overlay = state
        self.canvas.update()

    def set_sequence(self, folder, metadata, empty=None):
        self.pause()
        self.images.clear()
        self.metadata = metadata
        self.canvas.metadata = metadata
        if empty:
            self.canvas.empty = empty
        self.paths = [folder / filename for filename in metadata.get("frame_order", [])] if folder else []
        self.slider.setRange(0, max(0, len(self.paths) - 1))
        self.loop.setChecked(metadata.get("loop", True))
        for control in (self.back, self.restart, self.play, self.forward, self.slider, self.speed, self.loop):
            control.setEnabled(bool(self.paths))
        self.show_frame(0)

    def show_frame(self, index):
        self.index = index
        if self.paths:
            path = self.paths[index]
            if path not in self.images:
                self.images[path] = QImage(str(path))
                if len(self.images) > 16:
                    self.images.popitem(last=False)
            self.images.move_to_end(path)
            self.canvas.image = self.images[path]
            self.counter.setText(f"Frame {index + 1:04d} / {len(self.paths):04d}")
            self.source_frame.setText(f"SOURCE {self.metadata['source_frames'][index]:g}")
        else:
            self.canvas.image = QImage()
            self.counter.setText("Frame — / —")
            self.source_frame.setText("SOURCE —")
        self.slider.blockSignals(True)
        self.slider.setValue(index)
        self.slider.blockSignals(False)
        self.canvas.update()
        self.frame_changed.emit(index)

    def scrub(self, index):
        if self.paths:
            self.show_frame(index)
            self.reset_clock()

    def step(self, delta):
        self.pause()
        self.scrub(max(0, min(len(self.paths) - 1, self.index + delta)))

    def reset_clock(self):
        self.first_play_frame = self.index
        self.clock.restart() if self.clock.isValid() else self.clock.start()

    def toggle_play(self):
        if self.timer.isActive():
            self.pause()
        elif self.paths:
            if self.index == len(self.paths) - 1:
                self.show_frame(0)
            self.reset_clock()
            self.timer.start()
            self.play.setText("Pause")

    def pause(self):
        self.timer.stop()
        self.play.setText("Play")

    def advance(self):
        index = self.first_play_frame + int(self.clock.elapsed() * self.metadata["target_fps"] * self.speed.currentData() / 1000)
        if index >= len(self.paths):
            if self.loop.isChecked():
                index %= len(self.paths)
            else:
                self.pause()
                index = len(self.paths) - 1
        if index != self.index:
            self.show_frame(index)
