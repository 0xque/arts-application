from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout

from arts.ui.primitives import button, label


def select_animations(parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Batch sprite overrides")
    dialog.resize(570, 450)
    layout = QVBoxLayout(dialog)
    layout.addWidget(label("Choose animations to receive the same sprite override.", "muted"))
    items = QListWidget()
    items.setAccessibleName("Animations to override")
    profiles = {profile.id: profile.name for profile in parent.project.profiles}
    for clip in parent.project.clips:
        item = QListWidgetItem(f"{clip.name}  ·  {profiles[clip.profile]}")
        item.setData(Qt.ItemDataRole.UserRole, clip.id)
        item.setCheckState(Qt.CheckState.Checked if clip.id == parent.clip_id else Qt.CheckState.Unchecked)
        items.addItem(item)
    layout.addWidget(items, 1)

    def checked_ids():
        return {items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(items.count())
                if items.item(i).checkState() == Qt.CheckState.Checked}

    def set_checked(state):
        items.blockSignals(True)
        for i in range(items.count()):
            items.item(i).setCheckState(state)
        items.blockSignals(False)
        edit.setEnabled(bool(checked_ids()))

    actions = QHBoxLayout()
    actions.addWidget(button("Select all", lambda: set_checked(Qt.CheckState.Checked)))
    actions.addWidget(button("Clear selection", lambda: set_checked(Qt.CheckState.Unchecked)))
    actions.addStretch()
    actions.addWidget(button("Cancel", dialog.reject))
    edit = button("Edit selected…", dialog.accept, "primary")
    edit.setEnabled(bool(checked_ids()))
    items.itemChanged.connect(lambda _: edit.setEnabled(bool(checked_ids())))
    actions.addWidget(edit)
    layout.addLayout(actions)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    ids = checked_ids() if accepted else set()
    dialog.deleteLater()
    return [clip for clip in parent.project.clips if clip.id in ids]
