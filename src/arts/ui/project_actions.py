from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from arts.core.project import (
    Clip, Export, Profile, Project, name_value, project_path, source_path, uid,
)
from arts.ui.forms import camera_form, clip_form, render_form, sprite_form
from arts.ui.sprite_batch import select_animations


class ProjectActions:
    def can_switch_project(self):
        if self.jobs.active:
            self.notify("Finish or cancel the running job before switching projects.")
            return False
        return True

    def attach_project_queue(self, project, path):
        try:
            self.jobs.attach(path, project.id)
        except (OSError, ValueError) as exc:
            self.notify(f"Project open. Queue unavailable. {exc}", "error")
            return False
        return True

    def need_project(self):
        if self.project is None:
            self.notify("Create or open an ArTs project first.")
            return False
        return True

    def new_project(self, path=None):
        if not self.can_switch_project():
            return
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "New ArTs project", "", "ArTs projects (*.arts)")
        if not path:
            return
        path = Path(path)
        if not path.suffix:
            path = path.with_suffix(".arts")
        try:
            path = project_path(path)
            if path.exists():
                self.notify("That file already exists. Open it or choose a new name.", "error")
                return
            project = Project(name_value(path.stem))
            project.render = self.defaults()
            project.export = self.defaults(Export)
            project.output = self.settings.value("default/output", "", str)
            project.save(path)
            if self.set_project(project, path):
                self.notify(f"Created {path.name}", "ready")
        except (OSError, ValueError) as exc:
            self.notify(str(exc), "error")

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open ArTs project", "", "ArTs projects (*.arts)")
        if path:
            self.open_project(Path(path))

    def open_recent(self, item):
        from PySide6.QtCore import Qt
        self.open_project(Path(item.data(Qt.ItemDataRole.UserRole)))

    def open_project(self, path):
        if not self.can_switch_project():
            return
        try:
            path = project_path(path)
            project = Project.load(path)
        except (OSError, ValueError) as exc:
            self.notify(str(exc), "error")
            return
        if self.set_project(project, path):
            self.notify(f"Opened {path.name}", "ready")

    def save_as(self):
        if not self.need_project() or not self.can_switch_project():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save ArTs project as", str(self.path), "ArTs projects (*.arts)")
        if not path:
            return
        try:
            path = Path(path)
            if not path.suffix:
                path = path.with_suffix(".arts")
            path = project_path(path)
            self.project.save(path)
            if self.set_project(self.project, path):
                self.notify(f"Saved {path.name}", "ready")
        except (OSError, ValueError) as exc:
            self.notify(str(exc), "error")

    def save(self, report=False):
        if not self.need_project():
            return False
        try:
            self.project.save(self.path)
        except (OSError, ValueError) as exc:
            self.notify(f"Project could not be saved. {exc}", "error")
            return False
        if report:
            self.notify(f"Saved {self.path.name}", "ready")
        return True

    def add_profile(self):
        if not self.need_project():
            return
        name, ok = QInputDialog.getText(self, "Add character", "Character name")
        if ok:
            try:
                profile = Profile(name_value(name))
                self.project.profiles.append(profile)
                self.profile_id = profile.id
                self.save()
                self.refresh()
            except ValueError as exc:
                self.notify(str(exc), "error")

    def rename_profile(self):
        if not self.need_project():
            return
        profile = self.project.profile(self.profile_id)
        name, ok = QInputDialog.getText(self, "Rename character", "Character name", text=profile.name)
        if ok:
            try:
                profile.name = name_value(name)
                self.save()
                self.refresh()
            except ValueError as exc:
                self.notify(str(exc), "error")

    def edit_camera(self):
        if not self.need_project():
            return
        profile = self.selected_profile()
        camera = camera_form(self, profile.camera)
        if camera is not None:
            profile.camera = camera
            self.save()
            self.refresh_details()
            self.notify("Camera saved. Render a preview to see the new framing.")

    def edit_clip(self):
        clip = self.need_clip()
        if clip is None:
            return
        values = clip_form(self, clip)
        if values:
            self.project.clips[self.project.clips.index(clip)] = replace(clip, **values)
            self.save()
            self.refresh_clips()

    def assign_clip(self):
        clip = self.need_clip()
        if clip is None:
            return
        profiles = self.project.profiles
        choices = [f"{profile.name}  ·  {profile.id[:8]}" for profile in profiles]
        selected, ok = QInputDialog.getItem(self, "Assign character", "Character profile", choices, editable=False)
        if ok:
            clip.profile = profiles[choices.index(selected)].id
            self.save()
            self.refresh_clips()

    def duplicate_clip(self):
        clip = self.need_clip()
        if clip is None:
            return
        duplicate = replace(clip, id=uid(), name=clip.name[:115] + " copy")
        self.project.clips.append(duplicate)
        self.clip_id = duplicate.id
        self.filter.clear()
        self.save()
        self.refresh_clips()

    def relocate_clip(self):
        clip = self.need_clip()
        if clip is None or clip.demo:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Relocate source FBX", clip.source, "FBX (*.fbx *.FBX)")
        if path:
            try:
                clip.source = str(source_path(path))
                clip.inspected = {}
                clip.start = clip.end = None
                self.in_memory_outputs.pop(clip.id, None)
                self.save()
                self.refresh_clips()
                self.inspect_current()
            except (OSError, ValueError) as exc:
                self.notify(str(exc), "error")

    def remove_clip(self):
        clip = self.need_clip()
        if clip is None:
            return
        if QMessageBox.question(self, "Remove animation", f"Remove {clip.name} from this project? Its source file stays in place.") != QMessageBox.StandardButton.Yes:
            return
        self.project.clips.remove(clip)
        self.clip_id = None
        self.save()
        self.refresh_clips()

    def import_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Import animated FBX", "", "FBX (*.fbx *.FBX)")
        if files:
            self.import_files(files)

    def import_files(self, paths):
        if not self.need_project():
            return
        imported = []
        known = {(clip.profile, clip.source) for clip in self.project.clips if not clip.demo}

        def add(item):
            try:
                resolved = source_path(item)
                reference = str(resolved)
                key = self.profile_id, reference
                if key not in known:
                    clip = Clip(resolved.stem[:120], self.profile_id, source=reference, target_fps=self.default_fps())
                    imported.append(clip)
                    known.add(key)
            except (OSError, ValueError) as exc:
                self.notify(str(exc), "error")

        for entry in paths:
            path = Path(entry).absolute()
            if path.is_dir():
                for child in sorted(path.rglob("*")):
                    if child.suffix.lower() == ".fbx" and child.is_file():
                        add(child)
            else:
                add(path)
        if not imported:
            self.notify("No new FBX files were found.")
            return
        self.project.clips.extend(imported)
        self.finish_import(imported)

    def import_demo(self):
        if not self.need_project():
            return
        existing = next((clip for clip in self.project.clips if clip.demo), None)
        if existing:
            self.clip_id = existing.id
            self.navigate(2)
            self.refresh_clips()
            if not existing.inspected:
                self.inspect_current()
            return
        clip = Clip("Courier · stride", self.profile_id, demo=True, target_fps=self.default_fps())
        self.project.clips.append(clip)
        self.finish_import([clip])

    def finish_import(self, clips):
        self.clip_id = clips[0].id
        self.filter.clear()
        self.navigate(2)
        self.save()
        self.refresh_clips()
        for clip in clips:
            self.submit(clip, "Inspect", urgent=True)

    def inspect_current(self):
        clip = self.need_clip()
        if clip is not None:
            self.submit(clip, "Inspect", urgent=True)

    def edit_sprite(self, scope):
        if not self.need_project():
            return
        clip = self.current_clip()
        profile = self.selected_profile()
        if scope == "Animation" and clip is None:
            self.need_clip()
            return
        current = (clip.sprite or profile.sprite) if scope == "Animation" else profile.sprite
        sprite = sprite_form(self, current, scope)
        if sprite is not None:
            if scope == "Animation":
                clip.sprite = sprite
            else:
                profile.sprite = sprite
            self.save()
            self.refresh_details()
            self.notify("Settings saved. Render an edited preview to see the changes.")

    def reset_sprite(self):
        clip = self.need_clip()
        if clip is not None:
            clip.sprite = None
            self.save()
            self.refresh_details()

    def batch_sprite(self):
        if not self.need_project():
            return
        if not self.project.clips:
            self.notify("Add animations before applying a batch override.")
            return
        clips = select_animations(self)
        if not clips:
            return
        template = next((clip for clip in clips if clip.id == self.clip_id), clips[0])
        current = template.sprite or self.project.profile(template.profile).sprite
        sprite = sprite_form(self, current, f"{len(clips)} selected animations",
                             "Apply these values as the sprite override for each selected animation.")
        if sprite is None:
            return
        previous = [clip.sprite for clip in clips]
        for clip in clips:
            clip.sprite = replace(sprite)
        if not self.save():
            for clip, old in zip(clips, previous):
                clip.sprite = old
            return
        self.refresh_details()
        self.notify(f"Saved sprite overrides for {len(clips)} animations.", "ready")

    def quality(self, samples):
        if self.need_project():
            self.project.render.samples = samples
            self.save()
            self.refresh_details()

    def edit_profile_render(self):
        if not self.need_project():
            return
        profile = self.project.profile(self.profile_id)
        render = self.project.render_for(profile)
        values = render_form(self, render)
        if values:
            profile.render = replace(render, **values)
            self.save()
            self.refresh_details()

    def reset_profile_overrides(self):
        if self.need_project():
            profile = self.project.profile(self.profile_id)
            profile.render = profile.export = None
            self.save()
            self.refresh_details()

    def edit_render(self):
        if not self.need_project():
            return
        values = render_form(self, self.project.render)
        if values:
            self.project.render = replace(self.project.render, **values)
            self.save()
            self.refresh_details()
