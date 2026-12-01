from pathlib import Path

from PySide6.QtCore import QProcess, QSettings, QStandardPaths, QTimer, Qt
from PySide6.QtGui import QAction, QIcon, QImage, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QListWidgetItem, QMainWindow, QMenu,
    QStackedWidget, QVBoxLayout, QWidget, QFileDialog, QMessageBox,
)

from arts.core.blender import find_blender, version_from_output
from arts.core.output import load_sequence
from arts.core.project import ENGINES, Export, Render
from arts.core.sampling import sample_frames
from arts.ui.forms import form
from arts.ui.jobs import Queue
from arts.ui.pages import BUILDERS
from arts.ui.primitives import RailSplit, Status, button, label, stylesheet
from arts.ui.project_actions import ProjectActions
from arts.ui.render_actions import RenderActions

PAGES = ("Dashboard", "Characters", "Animations", "Sprite Editor", "Render Queue", "Exports", "Settings")
ROLE = Qt.ItemDataRole.UserRole


class Window(QMainWindow, ProjectActions, RenderActions):
    def __init__(self, cache=None, threads=0):
        super().__init__()
        self.setWindowTitle("ArTs · Animated Renders to Sprites")
        self.resize(1360, 850)
        self.setMinimumSize(1000, 660)
        self.setAcceptDrops(True)
        self.settings = QSettings()
        self.threads = threads
        self.project = None
        self.path = None
        self.clip_id = None
        self.profile_id = None
        self.version = ""
        self.blender_path = ""
        self.find_blender = find_blender
        self.in_memory_outputs = {}
        self.current_output = None
        self.calibration = None
        default_cache = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
        self.jobs = Queue(cache or Path(default_cache) / "render-v1", self)
        self.jobs.resolve_job = self.resolve_queue_entry
        temp_root = self.settings.value("temporary", "", str)
        self.jobs.temp_base = temp_root if temp_root else None
        self.detector = QProcess(self)
        self.detector.finished.connect(self.probe_finished)
        self.detector.errorOccurred.connect(self.probe_error)
        self.probe_deadline = QTimer(self, interval=10000, singleShot=True)
        self.probe_deadline.timeout.connect(self.probe_timeout)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.split = RailSplit()
        root.addWidget(self.split, 1)
        self.setCentralWidget(central)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setMinimumWidth(168)
        rail.setMaximumWidth(280)
        nav = QVBoxLayout(rail)
        nav.setContentsMargins(13, 21, 13, 15)
        nav.setSpacing(5)
        brand = QHBoxLayout()
        brand.setSpacing(9)
        icon = label()
        icon.setPixmap(QIcon(str(Path(__file__).resolve().parents[1] / "resources" / "arts.svg")).pixmap(38, 38))
        brand.addWidget(icon)
        mark = QVBoxLayout()
        mark.setSpacing(0)
        mark.addWidget(label("ArTs", "railTitle"))
        mark.addWidget(label("Sprite tools", "caption"))
        brand.addLayout(mark, 1)
        nav.addLayout(brand)
        nav.addSpacing(29)
        nav.addWidget(label("Workspace", "caption"))
        self.stack = QStackedWidget()
        self.nav_group = QButtonGroup(self)
        for index, title in enumerate(PAGES):
            item = button(title, variant="rail")
            item.setCheckable(True)
            self.nav_group.addButton(item, index)
            nav.addWidget(item)
            self.stack.addWidget(BUILDERS[index](self))
        nav.addStretch()
        hairline = QFrame()
        hairline.setObjectName("divider")
        hairline.setFixedHeight(1)
        nav.addWidget(hairline)
        project_menu = button("Project options", variant="ghost")
        self.popup(project_menu, (
            ("New project…", self.new_project), ("Open project…", self.open_dialog),
            ("Save project", lambda: self.save(report=True)), ("Save project as…", self.save_as),
        ))
        nav.addWidget(project_menu)
        self.nav_group.idClicked.connect(self.navigate)
        self.add_shortcut("New project", QKeySequence.StandardKey.New, self.new_project)
        self.add_shortcut("Open project", QKeySequence.StandardKey.Open, self.open_dialog)
        self.add_shortcut("Save project", QKeySequence.StandardKey.Save, lambda: self.save(report=True))
        self.add_shortcut("Toggle navigation rail", QKeySequence("Ctrl+B"), self.split.toggle_rail)

        self.split.addWidget(rail)
        self.split.addWidget(self.stack)
        self.split.setCollapsible(1, False)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([196, 1164])
        statusbar = QFrame()
        statusbar.setObjectName("statusbar")
        bar = QHBoxLayout(statusbar)
        bar.setContentsMargins(15, 7, 15, 7)
        bar.setSpacing(19)
        self.blender_status = Status("Checking Blender", "busy")
        self.operation = Status("Ready")
        self.operation.text.setMaximumWidth(900)
        bar.addWidget(self.blender_status)
        bar.addWidget(self.operation)
        bar.addStretch()
        root.addWidget(statusbar)

        self.jobs.changed.connect(self.refresh_queue)
        self.jobs.completed.connect(self.task_completed)
        self.jobs.storage_error.connect(lambda detail: self.notify(detail, "error"))
        self.preview.frame_changed.connect(self.update_overview)
        self.apply_theme(int(self.settings.value("light", False, bool)))
        self.navigate(0)
        self.refresh()
        QTimer.singleShot(0, self.probe)

    def add_shortcut(self, caption, sequence, target):
        action = QAction(caption, self)
        action.setShortcut(QKeySequence(sequence))
        action.triggered.connect(target)
        self.addAction(action)

    def popup(self, trigger, choices):
        menu = QMenu(trigger)
        for caption, target in choices:
            action = menu.addAction(caption)
            action.triggered.connect(lambda checked=False, fn=target: fn())
        trigger.setMenu(menu)
        return menu

    def navigate(self, index):
        self.nav_group.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)
        if index != 2:
            self.preview.pause()

    def apply_theme(self, theme):
        light = bool(theme)
        self.settings.setValue("light", light)
        self.theme.set_index(int(light))
        self.setStyleSheet(stylesheet(light))
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black if light else Qt.GlobalColor.white)
        self.setPalette(palette)
        for canvas in (self.overview_canvas, self.preview.canvas, self.profile_canvas):
            canvas.light = light
            canvas.update()

    def notify(self, message, tone="idle"):
        self.operation.set_status(message, tone)

    def choose_blender(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose Blender executable", self.executable.text())
        if path:
            self.executable.setText(path)
            self.probe()

    def probe(self):
        if self.detector.state() != QProcess.ProcessState.NotRunning:
            return
        exe = self.executable.text().strip().strip('"')
        self.version = self.blender_path = ""
        self.blender_status.set_status("Checking Blender", "busy")
        self.refresh_details()
        if not exe or not Path(exe).is_absolute() or not Path(exe).is_file():
            self.blender_status.set_status("Select the Blender executable", "error")
            return
        self.probing_executable = str(Path(exe).resolve())
        self.detector.start(self.probing_executable, ["--version"])
        self.probe_deadline.start()

    def probe_finished(self, code, exit_status):
        self.probe_deadline.stop()
        try:
            if code or exit_status != QProcess.ExitStatus.NormalExit:
                raise ValueError(f"Blender version check exited with code {code}.")
            output = bytes(self.detector.readAllStandardOutput()).decode(errors="replace")
            self.version = version_from_output(output)
        except ValueError as exc:
            self.blender_status.set_status(str(exc), "error")
            return
        self.blender_path = self.probing_executable
        self.settings.setValue("blender", self.blender_path)
        self.blender_status.set_status(self.version, "ready")
        self.refresh_details()

    def probe_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.probe_deadline.stop()
            self.blender_status.set_status("Could not start Blender", "error")

    def probe_timeout(self):
        self.detector.kill()
        self.blender_status.set_status("Blender version check timed out", "error")

    def defaults(self, kind=Render):
        data = kind()
        for key, value in vars(data).items():
            if key != "godot":
                setattr(data, key, self.settings.value(f"default/{key}", value, type(value)))
        try:
            data.validate()
            return data
        except ValueError:
            return kind()

    def default_fps(self):
        value = self.settings.value("default/fps", 30, int)
        return min(240, max(1, value))

    def configure_defaults(self):
        data = self.defaults()
        export = self.defaults(Export)
        entries = [
            ("width", "New project width", data.width, 16, 4096),
            ("height", "New project height", data.height, 16, 4096),
            ("samples", "New project samples", data.samples, 1, 256),
            ("engine", "New project engine", data.engine, ENGINES),
            ("fps", "New animation target FPS", self.default_fps(), 1, 240),
            ("columns", "New sheet columns (0 = auto)", export.columns, 0, 256),
            ("gap", "New sheet gap", export.gap, 0, 128),
            ("order", "New sheet fill", export.order, ("Rows", "Columns")),
            ("max_texture", "New sheet texture limit", export.max_texture, 32, 8192),
            ("gif", "Include GIF by default", export.gif),
        ]
        values = form(self, "Defaults for new projects", entries)
        if values:
            for key, value in values.items():
                self.settings.setValue(f"default/{key}", value)
            self.refresh_details()
            self.notify("Defaults saved.")

    def workspace_paths(self):
        entries = [
            ("output", "Default export folder", self.settings.value("default/output", "", str)),
            ("temporary", "Temporary job folder", self.settings.value("temporary", "", str)),
        ]

        def verify(values):
            for path in values.values():
                if path and (not Path(path).is_absolute() or not Path(path).is_dir()):
                    raise ValueError("Use an existing absolute folder path, or leave the field blank.")

        values = form(self, "Workspace folders", entries, "Leave a folder blank to use the automatic location.", verify)
        if values:
            self.settings.setValue("default/output", values["output"])
            self.settings.setValue("temporary", values["temporary"])
            self.jobs.temp_base = values["temporary"] or None
            self.notify("Workspace folders saved.")

    def auto_preview(self, enabled):
        self.settings.setValue("automatic_preview", enabled)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.import_files(paths)

    def set_project(self, project, path):
        self.project, self.path = project, path
        self.calibration = None
        self.clip_id = None
        self.profile_id = project.profiles[0].id
        self.in_memory_outputs.clear()
        self.current_output = None
        self.preview.set_sequence(None, {})
        recent = self.settings.value("recent", [], list)
        self.settings.setValue("recent", ([str(path)] + [p for p in recent if p != str(path)])[:10])
        self.refresh()
        return self.attach_project_queue(project, path)

    def current_clip(self):
        if self.project:
            return next((clip for clip in self.project.clips if clip.id == self.clip_id), None)
        return None

    def need_clip(self):
        clip = self.current_clip()
        if clip is None:
            self.notify("Select an animation in the library.")
        return clip

    def selected_profile(self):
        clip = self.current_clip()
        from_character_page = self.stack.currentIndex() == 1
        return self.project.profile(self.profile_id if from_character_page or clip is None else clip.profile)

    def refresh(self):
        self.project_badge.setText(self.path.name if self.path else "No project open")
        self.setWindowTitle(f"{self.project.name} · ArTs" if self.project else "ArTs · Animated Renders to Sprites")
        self.recent.clear()
        for path in self.settings.value("recent", [], list):
            item = QListWidgetItem(Path(path).name)
            item.setData(ROLE, path)
            item.setToolTip(path)
            self.recent.addItem(item)
        self.profile_list.blockSignals(True)
        self.profile_list.clear()
        if self.project:
            for profile in self.project.profiles:
                item = QListWidgetItem(profile.name)
                item.setData(ROLE, profile.id)
                self.profile_list.addItem(item)
                if profile.id == self.profile_id:
                    self.profile_list.setCurrentItem(item)
        self.profile_list.blockSignals(False)
        self.refresh_clips()
        self.refresh_exports()

    def refresh_clips(self):
        self.clip_list.blockSignals(True)
        self.clip_list.clear()
        query = self.filter.text().casefold().strip()
        if self.project:
            for clip in self.project.clips:
                if query not in (clip.name + " " + self.project.profile(clip.profile).name).casefold():
                    continue
                item = QListWidgetItem(clip.name)
                if not clip.inspected:
                    item.setText(f"{clip.name}  ·  uninspected")
                item.setData(ROLE, clip.id)
                item.setToolTip("Built-in courier" if clip.demo else clip.source)
                self.clip_list.addItem(item)
                if clip.id == self.clip_id:
                    self.clip_list.setCurrentItem(item)
        if self.clip_list.currentRow() == -1 and self.clip_list.count():
            self.clip_list.setCurrentRow(0)
        selected = self.clip_list.currentItem()
        self.clip_id = selected.data(ROLE) if selected else None
        self.clip_list.blockSignals(False)
        self.refresh_details()
        self.show_clip_preview()

    def profile_changed(self, item, _):
        if item:
            self.profile_id = item.data(ROLE)
        self.refresh_details()

    def clip_changed(self, item, _):
        self.clip_id = item.data(ROLE) if item else None
        self.refresh_details()
        self.show_clip_preview()

    def refresh_details(self):
        clip = self.current_clip()
        project = self.project
        self.import_button.setEnabled(project is not None)
        self.demo_button.setEnabled(project is not None)
        ready = bool(clip and clip.inspected and self.version and (clip.demo or Path(clip.source).is_file()))
        for widget in (self.quick, self.full, self.convert, self.enqueue,
                       self.dashboard_preview, self.dashboard_convert):
            widget.setEnabled(ready)
        self.clip_name.setText(clip.name if clip else "No animation selected")
        self.dashboard_selection.setText(clip.name if clip else "No animation selected")
        self.clip_summary.setText("")
        self.clip_warning.setText("")
        self.profile_summary.setText("Create or open a project to manage character profiles.")
        self.profile_canvas.empty = "A completed conversion appears here."
        self.profile_canvas.image = QImage()
        if project:
            image = project.profile(self.profile_id).preview
            if image:
                self.profile_canvas.image.load(image)
        self.profile_canvas.update()
        self.sprite_summary.setText("Select an animation or character to edit sprite settings.")
        render = project.render if project else self.defaults()
        self.render_summary.setText(f"{render.width} × {render.height} px  ·  {render.samples} samples  ·  {render.engine}")
        if project:
            profile = project.profile(self.profile_id)
            linked = sum(clip.profile == profile.id for clip in project.clips)
            effective = project.render_for(profile)
            layout = "Character export override" if profile.export else "Project export settings"
            self.profile_summary.setText(
                f"{profile.name}\n\n{linked} animation(s)\n{profile.camera.view}\n"
                f"Orthographic scale {profile.camera.scale:g}\n{profile.sprite.appearance}\n"
                f"{effective.width} × {effective.height} px · {effective.engine}\n{layout}"
            )
            if clip:
                profile = project.profile(clip.profile)
                sprite = clip.sprite or profile.sprite
                scope = "Animation override" if clip.sprite else "Character defaults"
                self.sprite_summary.setText(
                    f"{clip.name}  ·  {scope}\n\n{sprite.appearance}\n"
                    f"Brightness {sprite.brightness:g}  ·  contrast {sprite.contrast:g}  ·  saturation {sprite.saturation:g}\n"
                    f"Outline {sprite.outline}px  ·  pixel block {sprite.pixel}px  ·  padding {sprite.padding}px\n"
                    f"Scale {sprite.upscale}×\n"
                    f"Origin {sprite.anchor_x:g}, {sprite.anchor_y:g}"
                )
                if clip.inspected:
                    start, end = clip.range()
                    try:
                        frames = len(sample_frames(start, end, clip.source_fps, clip.target_fps))
                        reported = clip.inspected.get("reported_fps")
                        rate_note = f"\nFBX     {reported:g} FPS" if reported and abs(reported - clip.source_fps) > 0.01 else ""
                        self.clip_summary.setText(f"{profile.name}\n\nSource  {start:g}–{end:g}\n"
                                                  f"Rate    {clip.source_fps} → {clip.target_fps} FPS{rate_note}\n"
                                                  f"Output  {frames} frames\nLength  {frames / clip.target_fps:.3f} s\n\n"
                                                  f"{profile.camera.view}\nScale   {profile.camera.scale:g}")
                    except ValueError as exc:
                        self.clip_summary.setText(str(exc))
                elif clip.demo or Path(clip.source).is_file():
                    self.clip_summary.setText("Waiting for source inspection.")
                if not clip.demo and not Path(clip.source).is_file():
                    self.clip_warning.setText("Source FBX missing. Use Manage animation to relocate it.")
                if clip.id in self.in_memory_outputs:
                    warnings = self.in_memory_outputs[clip.id][1]["warnings"]
                    if warnings:
                        self.clip_warning.setText("\n".join(warnings))

    def show_clip_preview(self):
        clip = self.current_clip()
        output = self.in_memory_outputs.get(clip.id) if clip else None
        if output is None and clip:
            for item in reversed(self.project.history):
                if item["clip"] == clip.id:
                    folder = Path(item["folder"])
                    try:
                        output = folder, load_sequence(folder, clip.id)
                        break
                    except (OSError, ValueError, TypeError, KeyError):
                        continue
        if output and output[0] != self.current_output:
            self.current_output = output[0]
            self.preview.set_sequence(*output)
        elif not output:
            self.current_output = None
            prompt = "Choose Quick preview, Full preview, or Convert animation." if clip else "Import an FBX or inspect the sample animation."
            self.preview.set_sequence(None, {}, prompt)
        self.update_overview()

    def update_overview(self, _=None):
        self.overview_canvas.image = self.preview.canvas.image
        self.overview_canvas.update()
        clip = self.current_clip()
        status = clip.name if clip else "No active animation"
        if self.preview.paths:
            status += f"  ·  {len(self.preview.paths)} rendered frames"
        self.overview_status.setText(status)

    def refresh_exports(self):
        self.exports_list.clear()
        if self.project:
            count = len(self.project.history)
            self.recent_conversions.setText(f"{count} completed conversion(s)" if count else "No conversions in this project")
        else:
            self.recent_conversions.setText("Open a project to see its exports.")
        if self.project:
            for data in reversed(self.project.history):
                path = Path(data["folder"])
                row = QListWidgetItem(f"{data['name']}  ·  {path.parent.name} / {path.name}")
                row.setData(ROLE, str(path))
                row.setToolTip(str(path))
                self.exports_list.addItem(row)
            if self.exports_list.count():
                self.exports_list.setCurrentRow(0)

    def closeEvent(self, event):
        if self.jobs.active:
            answer = QMessageBox.question(self, "Stop current job?",
                                          "Closing ArTs stops the current job. Complete cached PNGs stay available.")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.jobs.shutdown()
        if self.detector.state() != QProcess.ProcessState.NotRunning:
            self.detector.kill()
            self.detector.waitForFinished(1000)
        super().closeEvent(event)
