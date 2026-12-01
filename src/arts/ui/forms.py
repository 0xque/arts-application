from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLineEdit, QSpinBox, QVBoxLayout,
)

from arts.core.project import APPEARANCES, ENGINES, ROOT_MODES, VIEWS, Camera, Sprite
from arts.ui.primitives import button, label


def spin(value, low, high):
    if any(isinstance(x, float) for x in (value, low, high)):
        control = QDoubleSpinBox()
        control.setDecimals(3)
        control.setSingleStep(0.1)
    else:
        control = QSpinBox()
    control.setRange(low, high)
    control.setValue(value)
    return control


def combo(options, current=None):
    widget = QComboBox()
    widget.addItems(options)
    if current is not None:
        widget.setCurrentText(current)
    return widget


def check(text, value):
    widget = QCheckBox(text)
    widget.setChecked(value)
    return widget


def form(parent, title, entries, hint="", verify=None):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(380)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 20, 22, 20)
    layout.setSpacing(12)
    layout.addWidget(label(title, "section"))
    if hint:
        dedicated = label(hint, "muted")
        dedicated.setWordWrap(True)
        layout.addWidget(dedicated)
    controls = {}
    form_layout = QFormLayout()
    for key, caption, value, *limits in entries:
        if isinstance(value, bool):
            widget = check("", value)
            getter = widget.isChecked
        elif limits and isinstance(limits[0], tuple):
            widget = combo(limits[0], value)
            getter = widget.currentText
        elif limits:
            widget = spin(value, *limits)
            getter = widget.value
        else:
            widget = QLineEdit(value)
            getter = widget.text
        widget.setAccessibleName(caption)
        form_layout.addRow(caption, widget)
        controls[key] = getter
    layout.addLayout(form_layout)
    error = label("", "muted")
    error.setWordWrap(True)
    layout.addWidget(error)
    row = QHBoxLayout()
    row.addStretch()
    row.addWidget(button("Cancel", dialog.reject, "ghost"))
    result = {}

    def save():
        values = {key: getter() for key, getter in controls.items()}
        try:
            if verify:
                verify(values)
            result.update(values)
        except (ValueError, OSError) as exc:
            error.setText(str(exc))
            return
        dialog.accept()

    save_button = button("Apply", save, "primary")
    save_button.setDefault(True)
    row.addWidget(save_button)
    layout.addLayout(row)
    return result if dialog.exec() == QDialog.DialogCode.Accepted else None


def camera_form(parent, camera):
    entries = [
        ("view", "View", camera.view, VIEWS), ("scale", "Orthographic scale", camera.scale, 0.001, 10000.0),
        ("center_z", "Center height", camera.center_z, -10000.0, 10000.0),
        ("offset_x", "Horizontal offset", camera.offset_x, -10000.0, 10000.0),
        ("offset_y", "Vertical offset", camera.offset_y, -10000.0, 10000.0),
        ("distance", "Camera distance", camera.distance, 0.01, 10000.0),
        ("azimuth", "Custom azimuth °", camera.azimuth, -360.0, 360.0),
        ("elevation", "Custom elevation °", camera.elevation, -89.9, 89.9),
        ("rotation", "Camera roll °", camera.rotation, -360.0, 360.0),
        ("subject_yaw", "Character yaw °", camera.subject_yaw, -360.0, 360.0),
        ("subject_scale", "Character scale", camera.subject_scale, 0.001, 10000.0),
        ("auto_flip", "Mirror left profile", camera.auto_flip),
    ]
    result = form(parent, "Camera and framing", entries,
                  "Scale and offsets apply to every animation in this character.",
                  lambda data: Camera(**data).validate())
    return Camera(**result) if result else None


def clip_form(parent, clip):
    start, end = (clip.range() if clip.inspected else (0.0, 0.0))
    entries = [
        ("name", "Animation name", clip.name),
        ("source_fps", "Source FPS", clip.source_fps, 1, 480),
        ("target_fps", "Target FPS", clip.target_fps, 1, 240),
        ("override", "Override action range", clip.start is not None or clip.end is not None),
        ("start", "First source frame", start, -1000000.0, 1000000.0),
        ("end", "Last source frame", end, -1000000.0, 1000000.0),
        ("loop", "Loop playback", clip.loop),
        ("trim_terminal", "Drop matching loop endpoint", clip.trim_terminal),
        ("root_mode", "Root travel", clip.root_mode, ROOT_MODES),
        ("root_bone", "Explicit root bone", clip.root_bone),
    ]

    def clip_values(data):
        result = dict(data)
        if not result.pop("override"):
            result["start"] = result["end"] = None
        return result

    def verify(data):
        check_clip = replace(clip, **clip_values(data))
        check_clip.validate()
        if check_clip.inspected:
            first, last = check_clip.range()
            if not check_clip.inspected["start"] <= first <= last <= check_clip.inspected["end"]:
                raise ValueError("Frame overrides must stay within the detected action.")

    bones = clip.inspected.get("bones", [])
    hint = f"Imported bones: {', '.join(bones[:8])}" if bones else ""
    result = form(parent, "Animation settings", entries, hint, verify)
    return clip_values(result) if result else None


SPRITE_ENTRIES = (
    ("appearance", "Appearance", APPEARANCES), ("silhouette", "Silhouette hex"),
    ("brightness", "Brightness", 0.0, 4.0), ("contrast", "Contrast", 0.0, 4.0),
    ("saturation", "Saturation", 0.0, 4.0), ("flip", "Mirror horizontally"),
    ("outline", "Outline px", 0, 8), ("pixel", "Pixel block size", 1, 32),
    ("padding", "Padding px", 0, 256), ("upscale", "Nearest-neighbor scale", 1, 4),
    ("anchor_x", "Origin X (0–1)", 0.0, 1.0),
    ("anchor_y", "Origin Y (0–1)", 0.0, 1.0),
)


def sprite_form(parent, sprite, scope, hint=""):
    entries = [(key, title, getattr(sprite, key), *limits) for key, title, *limits in SPRITE_ENTRIES]
    result = form(parent, f"Sprite settings · {scope}", entries, hint,
                  verify=lambda data: Sprite(**data).validate())
    return Sprite(**result) if result else None


def render_form(parent, render):
    return form(parent, "Custom render settings", [
        ("width", "Width px", render.width, 16, 4096), ("height", "Height px", render.height, 16, 4096),
        ("samples", "Render samples", render.samples, 1, 256), ("engine", "Render engine", render.engine, ENGINES),
    ])
