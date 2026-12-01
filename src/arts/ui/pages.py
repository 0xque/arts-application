from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLineEdit,
    QListWidget, QTableWidget, QVBoxLayout, QWidget,
)

from arts.ui.forms import check
from arts.ui.preview import Canvas, Preview
from arts.ui.primitives import Segmented, button, label


def panel(name="surface", margins=16):
    widget = QFrame()
    widget.setObjectName(name)
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(margins, margins, margins, margins)
    layout.setSpacing(10)
    return widget, layout


def heading(title, subtitle):
    root = QWidget()
    layout = QVBoxLayout(root)
    layout.setContentsMargins(23, 22, 23, 18)
    layout.setSpacing(14)
    copy = QVBoxLayout()
    copy.setSpacing(3)
    copy.addWidget(label(title, "title"))
    copy.addWidget(label(subtitle, "muted"))
    layout.addLayout(copy)
    return root, layout


def controls(layout, *widgets, stretch=True):
    row = QHBoxLayout()
    row.setSpacing(7)
    for widget in widgets:
        row.addWidget(widget)
    if stretch:
        row.addStretch()
    layout.addLayout(row)
    return row


def dashboard(w):
    page, body = heading("Conversion workspace", "Convert animated 3D assets into transparent sprites for your game.")
    line = QHBoxLayout()
    w.project_badge = label("No project open", "mono")
    line.addWidget(w.project_badge)
    line.addStretch()
    line.addWidget(button("Open project…", w.open_dialog))
    line.addWidget(button("New project…", w.new_project, "primary"))
    body.addLayout(line)
    workspace = QHBoxLayout()
    workspace.setSpacing(14)
    viz, left = panel(margins=1)
    head = QHBoxLayout()
    head.setContentsMargins(14, 9, 14, 5)
    head.addWidget(label("Preview stage", "section"))
    head.addStretch()
    head.addWidget(label("ORTHOGRAPHIC", "mono"))
    left.addLayout(head)
    w.overview_canvas = Canvas()
    left.addWidget(w.overview_canvas, 1)
    foot = QHBoxLayout()
    foot.setContentsMargins(14, 1, 14, 8)
    w.overview_status = label("No active animation", "caption")
    foot.addWidget(w.overview_status)
    foot.addStretch()
    foot.addWidget(button("Open animations", lambda: w.navigate(2), "small"))
    left.addLayout(foot)
    workspace.addWidget(viz, 1)
    right_panel, right = panel("inspector")
    right_panel.setFixedWidth(302)
    right.addWidget(label("Import assets", "section"))
    help_text = label("Drop FBX files or folders anywhere in the workspace.", "muted")
    help_text.setWordWrap(True)
    right.addWidget(help_text)
    w.import_button = button("Import FBX…", w.import_dialog, "primary")
    w.demo_button = button("Load sample animation", w.import_demo)
    right.addWidget(w.import_button)
    right.addWidget(w.demo_button)
    right.addSpacing(10)
    right.addWidget(label("Selected animation", "section"))
    w.dashboard_selection = label("No animation selected", "muted")
    w.dashboard_selection.setWordWrap(True)
    right.addWidget(w.dashboard_selection)
    w.dashboard_preview = button("Quick preview", lambda: w.render_current("Quick preview"))
    w.dashboard_convert = button("Quick convert", lambda: w.render_current("Conversion"))
    controls(right, w.dashboard_preview, w.dashboard_convert, stretch=False)
    right.addSpacing(10)
    right.addWidget(label("Recent projects", "section"))
    w.recent = QListWidget()
    w.recent.setAccessibleName("Recent projects")
    w.recent.itemActivated.connect(w.open_recent)
    w.recent.setMinimumHeight(64)
    right.addWidget(w.recent, 1)
    right.addWidget(label("Recent conversions", "section"))
    w.recent_conversions = label("", "caption")
    right.addWidget(w.recent_conversions)
    right.addWidget(button("Open exports", lambda: w.navigate(5), "small"))
    workspace.addWidget(right_panel)
    body.addLayout(workspace, 1)
    return page


def characters(w):
    page, body = heading("Characters", "Share camera framing and sprite settings across a character’s animations.")
    controls(body, button("Add character…", w.add_profile, "primary"), button("Rename…", w.rename_profile),
             button("Camera…", w.edit_camera), button("Calibrate profile", w.calibrate_profile),
             button("Sprite settings…", lambda: w.edit_sprite("Character")), button("Queue character", w.queue_profile))
    controls(body, button("Character render settings…", w.edit_profile_render),
             button("Character export settings…", lambda: w.edit_export(character=True)),
             button("Use project defaults", w.reset_profile_overrides))
    workspace = QHBoxLayout()
    w.profile_list = QListWidget()
    w.profile_list.setAccessibleName("Character profiles")
    w.profile_list.currentItemChanged.connect(w.profile_changed)
    workspace.addWidget(w.profile_list, 2)
    summary, layout = panel("inspector")
    layout.addWidget(label("Profile", "section"))
    w.profile_summary = label("", "muted")
    w.profile_summary.setWordWrap(True)
    layout.addWidget(w.profile_summary)
    w.profile_canvas = Canvas()
    layout.addWidget(w.profile_canvas, 1)
    workspace.addWidget(summary, 3)
    body.addLayout(workspace, 1)
    return page


def animations(w):
    page, body = heading("Animations", "Inspect source actions and preview the sampled sprite sequence.")
    controls(body, button("Import FBX…", w.import_dialog, "primary"),
             button("Load sample", w.import_demo), button("Inspect again", w.inspect_current),
             button("Settings…", w.edit_clip), button("Camera…", w.edit_camera))
    row = QHBoxLayout()
    row.setSpacing(12)
    library, left = panel(margins=11)
    library.setMinimumWidth(175)
    library.setMaximumWidth(226)
    left.addWidget(label("Animation library", "section"))
    w.filter = QLineEdit()
    w.filter.setAccessibleName("Search animations")
    w.filter.setPlaceholderText("Search animations")
    w.filter.textChanged.connect(w.refresh_clips)
    left.addWidget(w.filter)
    w.clip_list = QListWidget()
    w.clip_list.setAccessibleName("Animations")
    w.clip_list.currentItemChanged.connect(w.clip_changed)
    left.addWidget(w.clip_list, 1)
    more = button("Manage animation", variant="ghost")
    w.clip_menu = w.popup(more, (
        ("Assign character…", w.assign_clip), ("Duplicate settings", w.duplicate_clip),
        ("Relocate FBX…", w.relocate_clip), ("Remove from project…", w.remove_clip),
    ))
    left.addWidget(more)
    row.addWidget(library)
    w.preview = Preview()
    row.addWidget(w.preview, 1)
    inspector, right = panel("inspector", 14)
    inspector.setMinimumWidth(201)
    inspector.setMaximumWidth(239)
    right.addWidget(label("Animation details", "section"))
    w.clip_name = label("No animation", "muted")
    w.clip_name.setWordWrap(True)
    right.addWidget(w.clip_name)
    w.clip_summary = label("", "mono")
    w.clip_summary.setWordWrap(True)
    right.addWidget(w.clip_summary)
    w.clip_warning = label("", "caption")
    w.clip_warning.setWordWrap(True)
    right.addWidget(w.clip_warning)
    right.addStretch()
    w.quick = button("Quick preview", lambda: w.render_current("Quick preview"))
    w.full = button("Full preview", lambda: w.render_current("Full preview"))
    w.enqueue = button("Add to queue", lambda: w.render_current("Conversion", urgent=False))
    w.convert = button("Convert animation", lambda: w.render_current("Conversion"), "primary")
    for widget in (w.quick, w.full, w.enqueue, w.convert):
        right.addWidget(widget)
    row.addWidget(inspector)
    body.addLayout(row, 1)
    return page


def sprite_editor(w):
    page, body = heading("Sprite editor", "Apply image adjustments without changing the source FBX or raw renders.")
    controls(body, button("Edit animation…", lambda: w.edit_sprite("Animation"), "primary"),
             button("Edit character…", lambda: w.edit_sprite("Character")),
             button("Batch overrides…", w.batch_sprite),
             button("Use character settings", w.reset_sprite),
             button("Render edited preview", lambda: w.render_current("Full preview")))
    frame, layout = panel()
    layout.addWidget(label("Applied settings", "section"))
    w.sprite_summary = label("", "muted")
    w.sprite_summary.setWordWrap(True)
    layout.addWidget(w.sprite_summary)
    layout.addStretch()
    body.addWidget(frame, 1)
    return page


def queue(w):
    page, body = heading("Render queue", "Inspect and render in isolated Blender background processes.")
    controls(body, button("Start queue", w.start_queue, "primary"), button("Cancel current", w.jobs.cancel_active),
             button("Stop after current", w.jobs.stop_after), button("Retry / resume", w.retry_job))
    controls(body, button("Move up", lambda: w.move_task(-1)), button("Move down", lambda: w.move_task(1)),
             button("Remove job", w.remove_task), button("Open output", w.open_task_output),
             button("Job details", w.show_job_details))
    w.queue_table = QTableWidget(0, 7)
    w.queue_table.setHorizontalHeaderLabels(("Character", "Animation", "Job", "Status", "Frames", "Progress", "Elapsed"))
    w.queue_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    w.queue_table.horizontalHeader().setStretchLastSection(True)
    w.queue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    w.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    w.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    body.addWidget(w.queue_table, 1)
    w.queue_message = label("", "muted")
    w.queue_message.setWordWrap(True)
    body.addWidget(w.queue_message)
    w.queue_table.currentCellChanged.connect(
        lambda *_: w.queue_message.setText(w.selected_task().detail if w.selected_task() else "")
        if not w.jobs.active else None
    )
    return page


def exports(w):
    page, body = heading("Exports", "Find completed PNG sequences, spritesheets, metadata, and optional Godot resources.")
    controls(body, button("Export settings…", w.edit_export, "primary"), button("Output folder…", w.choose_output),
             button("Godot project…", w.choose_godot), button("Clear Godot destination", w.clear_godot))
    controls(body, button("Build Godot SpriteFrames…", w.build_godot, "primary"),
             button("Open folder", w.open_export), button("View spritesheet", w.view_sheet),
             button("Plan current sheet", w.plan_sheet))
    w.exports_list = QListWidget()
    w.exports_list.setAccessibleName("Export history")
    w.exports_list.itemActivated.connect(lambda: w.open_export())
    body.addWidget(w.exports_list, 1)
    return page


def settings(w):
    page, body = heading("Settings", "Configure the local Blender executable and the project’s render defaults.")
    frame, layout = panel()
    layout.addWidget(label("Blender executable", "section"))
    w.executable = QLineEdit(w.settings.value("blender", w.find_blender(), str))
    w.executable.setAccessibleName("Blender executable")
    line = QHBoxLayout()
    line.addWidget(w.executable, 1)
    line.addWidget(button("Browse…", w.choose_blender))
    line.addWidget(button("Test installation", w.probe, "primary"))
    layout.addLayout(line)
    layout.addSpacing(13)
    layout.addWidget(label("Project render settings", "section"))
    w.render_summary = label("", "muted")
    layout.addWidget(w.render_summary)
    controls(layout, button("Custom settings…", w.edit_render), button("Fast preview", lambda: w.quality(4)),
             button("Standard", lambda: w.quality(16)), button("High quality", lambda: w.quality(64)))
    layout.addSpacing(13)
    layout.addWidget(label("Application defaults", "section"))
    controls(layout, button("New project defaults…", w.configure_defaults),
             button("Workspace folders…", w.workspace_paths),
             button("Open render cache", lambda: w.open_folder(w.jobs.cache)))
    auto = check("Render a quick preview after inspecting the selected animation",
                 w.settings.value("automatic_preview", False, bool))
    auto.toggled.connect(w.auto_preview)
    layout.addWidget(auto)
    layout.addSpacing(13)
    layout.addWidget(label("Theme", "section"))
    w.theme = Segmented("Theme", ("Dark", "Light"))
    w.theme.changed.connect(w.apply_theme)
    controls(layout, w.theme)
    body.addWidget(frame)
    body.addStretch()
    return page


BUILDERS = (dashboard, characters, animations, sprite_editor, queue, exports, settings)
