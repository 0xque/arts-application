"""Native Godot SpriteFrames export dialog."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from arts.core.godot_bundle import AnimationExport, FinishedClip, export_sprite_frames, finished_clips
from arts.ui.primitives import button, label


@dataclass
class Row:
    clip: FinishedClip
    speed: float
    loop: bool
    included: bool = True


class GodotExport(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Build Godot SpriteFrames")
        self.resize(820, 490)
        self.project = parent.project
        self.project_dir = parent.path.parent
        self.rows: list[Row] = []
        self.future = None
        self.output = None
        self.poll = QTimer(self, interval=100)
        self.poll.timeout.connect(self.collect_export)

        body = QVBoxLayout(self)
        self.inputs = QWidget()
        layout = QVBoxLayout(self.inputs)
        layout.setContentsMargins(0, 0, 0, 0)
        body.addWidget(self.inputs, 1)
        top = QHBoxLayout()
        self.character = QComboBox()
        self.character.setAccessibleName("Character")
        for profile in self.project.profiles:
            self.character.addItem(profile.name, profile.id)
        self.character.setCurrentIndex(self.character.findData(parent.selected_profile().id))
        top.addWidget(label("Character"))
        top.addWidget(self.character, 1)
        layout.addLayout(top)

        destination = QHBoxLayout()
        self.root = QLineEdit(self.project.export.godot)
        self.root.setReadOnly(True)
        self.root.setAccessibleName("Godot project folder")
        destination.addWidget(label("Godot project"))
        destination.addWidget(self.root, 1)
        destination.addWidget(button("Browse…", self.browse))
        layout.addLayout(destination)
        layout.addWidget(label("Select finished animations and arrange them in export order.", "muted"))

        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName("Finished animations")
        self.table.setHorizontalHeaderLabels(("Animation", "Godot name", "FPS", "Loop"))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.table, 1)
        order = QHBoxLayout()
        order.addWidget(button("Move up", lambda: self.move(-1)))
        order.addWidget(button("Move down", lambda: self.move(1)))
        order.addStretch()
        layout.addLayout(order)

        self.status = label("", "muted")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.status)
        actions = QHBoxLayout()
        self.open_button = button("Open export folder", self.open_folder)
        self.open_button.setEnabled(False)
        self.export_button = button("Export SpriteFrames", self.start_export, "primary")
        self.close_button = button("Close", self.reject)
        actions.addWidget(self.open_button)
        actions.addStretch()
        actions.addWidget(self.close_button)
        actions.addWidget(self.export_button)
        body.addLayout(actions)
        self.character.currentIndexChanged.connect(self.select_character)
        self.table.itemChanged.connect(self.refresh_button)
        self.root.textChanged.connect(self.refresh_button)
        self.select_character()

    def select_character(self):
        clips = finished_clips(self.project, self.character.currentData())
        self.rows = [Row(clip, clip.speed, clip.loop) for clip in clips]
        self.show_rows(0)
        self.status.setText("" if clips else "No finished conversions for this character.")

    def show_rows(self, selected):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            self.table.setItem(i, 0, self.check_item(row.clip.name, row.included))
            name = QTableWidgetItem(row.clip.godot_name)
            name.setFlags(name.flags() & ~Qt.ItemFlag.ItemIsEditable)
            name.setToolTip(str(row.clip.folder))
            self.table.setItem(i, 1, name)
            speed = QDoubleSpinBox()
            speed.setDecimals(2)
            speed.setRange(0.01, 240)
            speed.setValue(row.speed)
            speed.setAccessibleName(f"{row.clip.name} speed in FPS")
            self.table.setCellWidget(i, 2, speed)
            self.table.setItem(i, 3, self.check_item("", row.loop))
        if self.rows:
            self.table.selectRow(selected)
        self.table.blockSignals(False)
        self.refresh_button()

    @staticmethod
    def check_item(text, checked):
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        return item

    def read_rows(self):
        for i, row in enumerate(self.rows):
            row.included = self.table.item(i, 0).checkState() == Qt.CheckState.Checked
            row.speed = self.table.cellWidget(i, 2).value()
            row.loop = self.table.item(i, 3).checkState() == Qt.CheckState.Checked

    def refresh_button(self):
        checked = any(self.table.item(i, 0).checkState() == Qt.CheckState.Checked
                      for i in range(self.table.rowCount()))
        self.export_button.setEnabled(self.future is None and bool(self.root.text()) and checked)

    def move(self, direction):
        i = self.table.currentRow()
        next_index = i + direction
        if i < 0 or not 0 <= next_index < len(self.rows):
            return
        self.read_rows()
        self.rows[i], self.rows[next_index] = self.rows[next_index], self.rows[i]
        self.show_rows(next_index)

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a Godot project folder",
                                               self.root.text() or str(self.project_dir))
        if not path:
            return
        if (Path(path) / "project.godot").is_file():
            self.root.setText(path)
            self.status.clear()
        else:
            self.status.setText("Choose a folder containing project.godot.")

    def start_export(self):
        self.read_rows()
        choices = [AnimationExport(row.clip, row.speed, row.loop) for row in self.rows if row.included]
        profile = self.project.profile(self.character.currentData())
        self.output = None
        self.open_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.inputs.setEnabled(False)
        self.status.setText("Copying frames and writing the Godot resource…")
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="arts-godot")
        self.future = self.worker.submit(export_sprite_frames, Path(self.root.text()), profile, choices)
        self.refresh_button()
        self.poll.start()

    def collect_export(self):
        if not self.future.done():
            return
        self.poll.stop()
        try:
            self.output = self.future.result()
            self.status.setText(str(self.output))
            self.open_button.setEnabled(True)
        except Exception as exc:
            self.status.setText(str(exc))
        finally:
            self.worker.shutdown(wait=False)
            self.future = None
            self.inputs.setEnabled(True)
            self.close_button.setEnabled(True)
            self.refresh_button()

    def reject(self):
        if self.future is None:
            super().reject()

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output.parent)))
