from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QPlainTextEdit, QTableWidgetItem, QVBoxLayout,
)

from arts.core.output import contained, spritesheet_grid
from arts.core.render_inputs import InputsChanged
from arts.core.sampling import sample_frames
from arts.ui.forms import form
from arts.ui.godot_export import GodotExport
from arts.ui.jobs import make_job
from arts.ui.primitives import button, label


class RenderActions:
    def submit(self, clip, kind, urgent=True):
        try:
            job = make_job(self.project, self.path, clip, kind, self.blender_path, self.version, self.threads)
            task = self.jobs.enqueue(job, urgent)
        except (ValueError, OSError, OverflowError) as exc:
            self.notify(str(exc), "error")
            return None
        if not urgent:
            self.notify(f"Queued {clip.name}. Start it from Render Queue.")
        return task

    def resolve_queue_entry(self, entry):
        try:
            clip = self.project.clip(entry.clip)
        except StopIteration as exc:
            raise InputsChanged("This animation was removed. Remove the saved job or restore the animation.") from exc
        try:
            return make_job(self.project, self.path, clip, entry.kind, self.blender_path, self.version, self.threads)
        except (OSError, ValueError, OverflowError) as exc:
            raise InputsChanged(str(exc)) from exc

    def start_queue(self):
        if self.version:
            self.jobs.start()
        else:
            self.notify("Test a Blender installation in Settings first.", "error")

    def render_current(self, kind, urgent=True):
        clip = self.need_clip()
        if clip is not None and self.submit(clip, kind, urgent):
            if urgent:
                self.navigate(2)

    def queue_profile(self):
        if not self.need_project():
            return
        profile = self.project.profile(self.profile_id)
        clips = [clip for clip in self.project.clips if clip.profile == profile.id and clip.inspected]
        tasks = [task for clip in clips if (task := self.submit(clip, "Conversion", urgent=False))]
        self.notify(f"{len(tasks)} inspected animation(s) queued." if tasks else "No inspected animations to queue.")
        if tasks:
            self.navigate(4)

    def calibrate_profile(self):
        if not self.need_project():
            return
        if self.calibration:
            self.notify("A character calibration is already pending.")
            return
        profile = self.selected_profile()
        all_clips = [clip for clip in self.project.clips if clip.profile == profile.id]
        if not all_clips or any(not clip.inspected for clip in all_clips):
            self.notify("Inspect every animation in this profile before calibrating.", "error")
            return
        jobs = []
        try:
            for clip in all_clips:
                # Bounds do not change the current camera. Apply one new scale after every clip completes.
                jobs.append(make_job(self.project, self.path, clip, "Calibrate",
                                     self.blender_path, self.version, self.threads))
            tasks = self.jobs.enqueue_calibration(jobs)
        except (OSError, ValueError) as exc:
            self.notify(str(exc), "error")
            return
        self.calibration = {"tasks": tasks, "camera": asdict(profile.camera), "profile": profile.id,
                            "project": self.project.id, "render": asdict(self.project.render_for(profile))}
        self.notify(f"Calibrating {profile.name} across {len(tasks)} animation(s).", "busy")

    def finish_calibration(self, task):
        calibration = self.calibration
        if not calibration or all(item is not task for item in calibration["tasks"]):
            return
        tasks = calibration["tasks"]
        if any(item.state in {"Pending", "Running"} for item in tasks):
            return
        self.calibration = None
        if any(item.state != "Complete" for item in tasks):
            self.notify("Calibration ended before all bounds were available.", "error")
            return
        if self.project is None or self.project.id != calibration["project"]:
            return
        profile = self.project.profile(calibration["profile"])
        if asdict(profile.camera) != calibration["camera"] or asdict(self.project.render_for(profile)) != calibration["render"]:
            self.notify("Camera or render settings changed during calibration. Run it again.", "error")
            return
        if any(task.job["clip"] != asdict(self.project.clip(task.job["clip"]["id"])) for task in tasks
               if any(clip.id == task.job["clip"]["id"] for clip in self.project.clips)):
            self.notify("Animation settings changed during calibration. Run it again.", "error")
            return
        clip_ids = {item.job["clip"]["id"] for item in tasks}
        if clip_ids != {clip.id for clip in self.project.clips if clip.profile == profile.id}:
            self.notify("Profile membership changed during calibration. Run it again.", "error")
            return
        factor = 0.0
        for item in tasks:
            report = item.result
            half = report["half_view"]
            factor = max(factor, *(abs(point[axis]) / half[axis]
                                   for point in report["bounds"] for axis in (0, 1)))
        profile.camera.scale = round(min(10000, max(0.001, profile.camera.scale * factor * 1.12)), 3)
        self.save()
        self.refresh_details()
        self.notify(f"Calibrated {profile.name} to an orthographic scale of {profile.camera.scale:g}.", "ready")

    def refresh_queue(self):
        current = self.queue_table.currentRow()
        if self.queue_table.rowCount() != len(self.jobs.tasks):
            self.queue_table.setRowCount(len(self.jobs.tasks))
        for row, task in enumerate(self.jobs.tasks):
            progress = f"{task.current / task.total:.0%}" if task.total else "—"
            cells = (task.job["profile"]["name"], task.job["clip"]["name"], task.job["kind"],
                     task.state, f"{task.current}/{task.total}" if task.total else "—", progress, f"{task.elapsed:.1f} s")
            for col, value in enumerate(cells):
                cell = self.queue_table.item(row, col)
                if cell is None:
                    cell = QTableWidgetItem(value)
                    self.queue_table.setItem(row, col, cell)
                elif cell.text() != value:
                    cell.setText(value)
                if col == 3:
                    cell.setToolTip(task.detail)
        if current >= 0 and current < len(self.jobs.tasks):
            self.queue_table.selectRow(current)
        task = self.jobs.active
        if task:
            suffix = f" · {task.current}/{task.total}" if task.total else ""
            self.operation.set_status(f"{task.job['kind']} · {task.job['clip']['name']}{suffix}", "busy")
            self.queue_message.setText(task.detail)
        elif self.jobs.tasks:
            self.queue_message.setText((self.selected_task() or self.jobs.tasks[-1]).detail)
        else:
            self.queue_message.clear()

    def task_completed(self, task):
        if task.state != "Complete":
            self.notify(task.detail, "error" if task.state == "Failed" else "idle")
            self.finish_calibration(task)
            return
        if task.job["kind"] == "Calibrate":
            self.finish_calibration(task)
            return
        self.notify(f"{task.job['kind']} complete · {task.job['clip']['name']}", "ready")
        if self.project is None or task.job["project"] != self.project.id:
            return
        clip = next((clip for clip in self.project.clips if clip.id == task.job["clip"]["id"]), None)
        if clip is None:
            return
        if task.job["kind"] == "Inspect":
            if clip.source != task.job["clip"]["source"]:
                return
            first = not clip.inspected
            clip.inspected = task.result
            reported = task.result.get("reported_fps")
            if first and clip.source_fps == 60 and reported and 1 <= round(reported) <= 480:
                clip.source_fps = round(reported)
            if clip.start is not None and clip.start < clip.inspected["start"]:
                clip.start = None
            if clip.end is not None and clip.end > clip.inspected["end"]:
                clip.end = None
            if clip.start is not None and clip.start > clip.inspected["end"]:
                clip.start = None
            if clip.end is not None and clip.end < clip.inspected["start"]:
                clip.end = None
            self.save()
            if (first and clip.id == self.clip_id and self.settings.value("automatic_preview", False, bool)):
                self.submit(clip, "Quick preview")
        else:
            self.in_memory_outputs[clip.id] = task.output, task.result
            if task.job["kind"] == "Conversion":
                profile = self.project.profile(task.job["profile"]["id"])
                profile.preview = str(task.output / task.result["frame_order"][0])
                self.project.history.append({"clip": clip.id, "name": task.job["clip"]["name"],
                                             "folder": str(task.output)})
                self.save()
                self.refresh_exports()
            if task.result["warnings"]:
                self.notify(" · ".join(task.result["warnings"]), "error" if task.result["clipped_frames"] else "idle")
        self.refresh_clips()

    def selected_task(self):
        index = self.queue_table.currentRow()
        return self.jobs.tasks[index] if 0 <= index < len(self.jobs.tasks) else None

    def retry_job(self):
        task = self.selected_task()
        if not self.version:
            self.notify("Test a Blender installation in Settings first.", "error")
        elif task and task.job["kind"] == "Calibrate":
            self.notify("Run Calibrate profile again to check all animations together.")
        elif task and task.entry and task.state in {"Failed", "Cancelled", "Interrupted", "Blocked"}:
            try:
                self.jobs.retry(task)
            except (OSError, ValueError) as exc:
                self.notify(str(exc), "error")
        else:
            self.notify("Select a failed, interrupted, blocked, or cancelled job.")

    def move_task(self, direction):
        task = self.selected_task()
        tasks = self.jobs.tasks
        if task is not None and task.state == "Pending":
            row = self.queue_table.currentRow()
            other = next((i for i in range(row + direction, len(tasks) if direction > 0 else -1, direction)
                          if tasks[i].state == "Pending"), None)
            if other is not None:
                try:
                    self.jobs.move(row, other)
                    self.queue_table.selectRow(other)
                except (OSError, ValueError) as exc:
                    self.notify(str(exc), "error")

    def remove_task(self):
        task = self.selected_task()
        if task is not None and task.state != "Running":
            try:
                self.jobs.remove(self.queue_table.currentRow())
                if self.calibration and any(item is task for item in self.calibration["tasks"]) and task.state == "Pending":
                    task.state = "Cancelled"
                    self.finish_calibration(task)
            except (OSError, ValueError) as exc:
                self.notify(str(exc), "error")
        else:
            self.notify("Select a job that is idle.")

    def show_job_details(self):
        task = self.selected_task()
        if task is None:
            self.notify("Select a queue row.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Job details")
        dialog.resize(610, 330)
        layout = QVBoxLayout(dialog)
        heading = label(task.detail or task.state, "section")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        logs = QPlainTextEdit(task.logs or "No Blender log was captured.")
        logs.setReadOnly(True)
        layout.addWidget(logs, 1)
        layout.addWidget(button("Close", dialog.accept))
        dialog.exec()

    def choose_output(self):
        if not self.need_project():
            return
        path = QFileDialog.getExistingDirectory(self, "Choose export folder", self.project.output or str(self.path.parent))
        if path:
            self.project.output = str(Path(path).resolve())
            self.save()
            self.notify(f"Output folder set to {path}")

    def build_godot(self):
        if self.need_project():
            dialog = GodotExport(self)
            dialog.exec()
            if dialog.output:
                self.notify(f"Exported {dialog.output.name} to {dialog.output.parent}", "ready")
            dialog.deleteLater()

    def choose_godot(self):
        if not self.need_project():
            return
        path = QFileDialog.getExistingDirectory(self, "Choose a Godot project folder", self.project.export.godot or str(self.path.parent))
        if path and (Path(path) / "project.godot").is_file():
            self.project.export.godot = str(Path(path).resolve())
            self.save()
            self.notify("Exports will appear under arts_exports inside the Godot project.")
        elif path:
            self.notify("Select a folder containing project.godot.", "error")

    def clear_godot(self):
        if self.need_project():
            self.project.export.godot = ""
            self.save()
            self.notify("Godot destination cleared.")

    def edit_export(self, character=False):
        if not self.need_project():
            return
        profile = self.project.profile(self.profile_id) if character else None
        data = self.project.export_for(profile) if profile else self.project.export
        values = form(self, "Character export settings" if profile else "Export settings", [
            ("columns", "Columns (0 = automatic)", data.columns, 0, 256),
            ("gap", "Gap between frames", data.gap, 0, 128),
            ("order", "Fill sheet by", data.order, ("Rows", "Columns")),
            ("max_texture", "Maximum texture side", data.max_texture, 32, 8192),
            ("gif", "Export GIF preview", data.gif),
        ])
        if values:
            if profile:
                profile.export = replace(data, godot="", **values)
            else:
                self.project.export = replace(data, **values)
            self.save()
            self.refresh_details()

    def plan_sheet(self):
        clip = self.need_clip()
        if clip is None:
            return
        if not clip.inspected:
            self.notify("Inspect the animation to estimate its sheet.")
            return
        profile = self.project.profile(clip.profile)
        render, export = self.project.render_for(profile), self.project.export_for(profile)
        sprite = clip.sprite or profile.sprite
        size = tuple((axis + 2 * sprite.padding) * sprite.upscale for axis in (render.width, render.height))
        try:
            samples = len(sample_frames(*clip.range(), clip.source_fps, clip.target_fps))
            columns, rows = spritesheet_grid(samples, size, export.columns, export.gap, export.max_texture)
        except ValueError as exc:
            self.notify(str(exc), "error")
            return
        width = columns * (size[0] + export.gap) - export.gap
        height = rows * (size[1] + export.gap) - export.gap
        self.notify(f"{clip.name} · {samples} frames, {columns} × {rows} tiles, {width} × {height} px")

    def open_task_output(self):
        task = self.selected_task()
        if task is not None and task.output:
            self.open_folder(task.output)
        else:
            self.notify("Select a queue row with a completed output.")

    def export_folder(self):
        item = self.exports_list.currentItem()
        if item:
            return Path(item.data(Qt.ItemDataRole.UserRole))
        self.notify("Select a completed export.")
        return None

    def open_export(self):
        folder = self.export_folder()
        if folder:
            self.open_folder(folder)

    def open_folder(self, folder):
        if not folder.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.notify(f"Could not open folder {folder}", "error")

    def view_sheet(self):
        folder = self.export_folder()
        if folder is None:
            return
        try:
            image = QPixmap(str(contained(folder, "spritesheet.png")))
        except ValueError as exc:
            self.notify(str(exc), "error")
            return
        if image.isNull():
            self.notify("The selected spritesheet is missing.", "error")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Exported spritesheet")
        layout = QVBoxLayout(dialog)
        view = label()
        view.setPixmap(image.scaled(880, 620, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))
        layout.addWidget(view)
        layout.addWidget(button("Close", dialog.accept))
        dialog.exec()
