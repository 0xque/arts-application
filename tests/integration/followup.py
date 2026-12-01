"""Exercise queue restoration across real application process boundaries."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QFileDialog, QListWidget, QMessageBox, QPushButton, QSpinBox

from arts import app
from arts.core.blender import find_blender
from arts.core.project import Clip, Profile, Project, Render, Sprite, load_json
from arts.ui.godot_export import GodotExport
from arts.ui.jobs import Queue
from arts.ui.window import Window
from smoke import button_by_text, check_budget, checked_launch, click, wait


def project_file(root):
    return root / "Courier.arts"


def seed(window, root):
    click(window.demo_button)
    wait(window, lambda: window.current_clip() and window.current_clip().inspected, "Demo inspected")
    click(window.enqueue)
    with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(root / "Runner.fbx")], "")):
        click(button_by_text(window, "Import FBX…"))
    wait(window, lambda: window.current_clip().source and window.current_clip().inspected, "FBX inspected")
    click(window.enqueue)
    click(window.nav_group.button(4))
    window.queue_table.selectRow(len(window.jobs.tasks) - 1)
    click(button_by_text(window, "Move up"))
    wait(window, lambda: window.jobs.active is None, "Queue idle")
    expected = ["Runner", "Courier · stride"]
    assert [t.job["clip"]["name"] for t in window.jobs.tasks if t.state == "Pending"] == expected
    assert not window.project.history


def start_and_cancel(window, root):
    click(window.nav_group.button(4))
    table = window.queue_table
    assert table.rowCount() == 2
    assert [table.item(i, 1).text() for i in range(2)] == ["Runner", "Courier · stride"]
    assert [table.item(i, 3).text() for i in range(2)] == ["Pending", "Pending"]
    QTest.qWait(250)
    assert window.jobs.active is None and not window.project.history
    source = root / "Runner.fbx"
    original = (root / "original.fbx").read_bytes()
    blocked, demo = window.jobs.tasks
    started = []
    window.jobs.process.started.connect(lambda: started.append(window.jobs.active.job["clip"]["name"]))
    click(button_by_text(window, "Start queue"))
    wait(window, lambda: demo.state == "Complete", "Restored demo rendered")
    assert blocked.state == "Blocked" and "changed" in blocked.detail, blocked.detail
    assert started == ["Courier · stride"], started
    source.write_bytes(original)
    table.selectRow(0)
    click(button_by_text(window, "Retry / resume"))
    retry = window.jobs.tasks[-1]

    def cancel_after_frame():
        if window.jobs.active is retry and retry.current and not retry.cancel.is_set():
            click(button_by_text(window, "Cancel current"))

    window.jobs.changed.connect(cancel_after_frame)
    wait(window, lambda: retry.state in {"Cancelled", "Failed", "Complete"}, "Restored job cancelled")
    window.jobs.changed.disconnect(cancel_after_frame)
    assert retry.state == "Cancelled" and retry.current > 0, retry.detail
    assert window.project.history[0]["name"] == "Courier · stride"
    assert load_json(project_file(root).with_name("Courier.arts.queue.json"))["entries"][0]["state"] == "Cancelled"


def resume(window, root):
    click(window.nav_group.button(4))
    assert window.queue_table.rowCount() == 1
    assert window.queue_table.item(0, 3).text() == "Cancelled"
    QTest.qWait(250)
    assert window.jobs.active is None
    window.queue_table.selectRow(0)
    click(button_by_text(window, "Retry / resume"))
    retry = window.jobs.tasks[-1]
    wait(window, lambda: retry.state == "Complete", "Resume cancelled FBX after restart")
    assert 0 < retry.cached < retry.total, (retry.cached, retry.total)
    assert retry.result["source_frames"] == list(range(1, 18, 2))
    assert len(window.project.history) == 2
    print(f"Restored, blocked replaced input, cancelled, and reused {retry.cached}/{retry.total} PNGs after restart.")


def verify_bundle(godot, resource, names):
    engine = shutil.which("godot") or shutil.which("godot4")
    if not engine:
        print("Godot executable absent. Consolidated engine load pending.")
        return
    relative = resource.relative_to(godot).as_posix()
    script = godot / "verify_consolidated.gd"
    script.write_text(
        f'''extends SceneTree
func _initialize():
    var resource = load("res://{relative}")
    if not resource is SpriteFrames:
        quit(1)
        return
    var names = {json.dumps(names)}
    var valid = resource.get_animation_names().size() == 2
    for i in range(names.size()):
        var name = names[i]
        valid = valid and resource.get_frame_count(name) == [9, 5][i]
        valid = valid and resource.get_animation_speed(name) == [17.5, 23.25][i]
        valid = valid and resource.get_animation_loop(name) == [false, true][i]
        for j in range(resource.get_frame_count(name)):
            var texture = resource.get_frame_texture(name, j)
            valid = valid and texture != null and texture.get_width() == 72
            valid = valid and resource.get_frame_duration(name, j) == 1.0
    print("Consolidated SpriteFrames verified: ", valid)
    quit(0 if valid else 2)
''', encoding="utf-8")
    options = [engine, "--headless", "--path", str(godot)]
    subprocess.run([*options, "--editor", "--import", "--quit"], check=True, timeout=35,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    response = subprocess.run([*options, "--script", str(script)], check=True, capture_output=True,
                              text=True, timeout=20)
    assert "Consolidated SpriteFrames verified: true" in response.stdout, response.stdout + response.stderr
    print(response.stdout.strip())


def consolidate(window, root):
    demo, runner = window.project.clips
    demo.name, runner.name = "Turn / North", "Turn: North"
    other = Profile("Other character")
    window.project.profiles.append(other)
    window.project.clips.append(Clip("Unfinished", demo.profile, demo=True))
    window.project.clips.append(Clip("Other", other.id, demo=True))
    assert window.save()
    godot = root / "Godot @ café"
    godot.mkdir()
    (godot / "project.godot").write_text('config_version=5\n[application]\nconfig/name="ArTs fixture"\n')
    click(window.nav_group.button(5))
    errors, result = [], []

    def use_dialog():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, GodotExport)
            assert dialog.table.rowCount() == 2
            dialog.character.setCurrentIndex(1)
            assert dialog.table.rowCount() == 0 and not dialog.export_button.isEnabled()
            dialog.character.setCurrentIndex(0)
            assert dialog.table.rowCount() == 2
            for i in range(2):
                dialog.table.item(i, 0).setCheckState(Qt.CheckState.Unchecked)
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(godot)):
                click(next(b for b in dialog.findChildren(QPushButton) if b.text() == "Browse…"))
            assert not dialog.export_button.isEnabled()
            for i in range(2):
                dialog.table.item(i, 0).setCheckState(Qt.CheckState.Checked)
            dialog.table.cellWidget(0, 2).setValue(23.25)
            dialog.table.cellWidget(1, 2).setValue(17.5)
            dialog.table.item(1, 3).setCheckState(Qt.CheckState.Unchecked)
            dialog.table.selectRow(1)
            click(next(b for b in dialog.findChildren(QPushButton) if b.text() == "Move up"))
            assert dialog.table.item(0, 0).text() == runner.name
            assert dialog.table.cellWidget(0, 2).value() == 17.5
            names = [dialog.table.item(i, 1).text() for i in range(2)]
            assert names == [f"turn_north__{clip.id}" for clip in (runner, demo)]
            click(dialog.export_button)
            wait(window, lambda: dialog.future is None, "Build Godot package")
            assert dialog.output and dialog.output.is_file(), dialog.status.text()
            resource = dialog.output
            assert dialog.open_button.isEnabled()
            first = resource.read_bytes()
            animations = first.partition(b"[resource]")[2]
            assert animations.index(names[0].encode()) < animations.index(names[1].encode())
            click(dialog.export_button)
            wait(window, lambda: dialog.future is None, "Repeat identical Godot export")
            assert dialog.output == resource and resource.read_bytes() == first, dialog.status.text()
            dialog.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
            click(dialog.export_button)
            wait(window, lambda: dialog.future is None, "Export a subset")
            assert dialog.output and dialog.output != resource, dialog.status.text()
            assert names[0] in dialog.output.read_text() and names[1] not in dialog.output.read_text()
            result.append((resource, names))
        except BaseException as exc:
            errors.append(exc)
        finally:
            dialog.reject()

    QTimer.singleShot(30, use_dialog)
    click(button_by_text(window, "Build Godot SpriteFrames…"))
    if errors:
        raise errors[0]
    resource, names = result[0]
    finished = {item["clip"]: Path(item["folder"]) for item in window.project.history}
    for clip, name, count in zip((runner, demo), names, (9, 5)):
        for i in range(1, count + 1):
            frame = f"{i:04d}.png"
            assert (resource.parent / name / frame).read_bytes() == (finished[clip.id] / "frames" / frame).read_bytes()
    verify_bundle(godot, resource, names)


def batch_sprite(window, root):
    demo, runner, unfinished, other = window.project.clips
    runner.sprite = Sprite(padding=2)
    assert window.save()
    click(window.nav_group.button(2))
    assert window.current_clip().id == demo.id
    click(window.enqueue)
    pending = window.jobs.tasks[-1]
    assert pending.state == "Pending"
    click(window.nav_group.button(3))
    errors = []

    def dialog_button(dialog, text):
        return next(button for button in dialog.findChildren(QPushButton) if button.text() == text)

    def fill_form():
        dialog = QApplication.activeModalWidget()
        try:
            assert dialog.windowTitle() == "Sprite settings · 2 selected animations"
            next(w for w in dialog.findChildren(QComboBox) if w.accessibleName() == "Appearance").setCurrentText(
                "Black silhouette"
            )
            next(w for w in dialog.findChildren(QSpinBox) if w.accessibleName() == "Padding px").setValue(4)
            click(dialog_button(dialog, "Apply"))
        except BaseException as exc:
            errors.append(exc)
            dialog.reject()

    def select_clips():
        dialog = QApplication.activeModalWidget()
        try:
            assert dialog.windowTitle() == "Batch sprite overrides"
            items = dialog.findChild(QListWidget)
            edit = dialog_button(dialog, "Edit selected…")
            assert items.count() == 4 and edit.isEnabled()
            click(dialog_button(dialog, "Clear selection"))
            assert not edit.isEnabled()
            for i in (0, 3):
                items.setCurrentRow(i)
                QTest.keyClick(items, Qt.Key.Key_Space)
                assert items.item(i).checkState() == Qt.CheckState.Checked
            QTimer.singleShot(30, fill_form)
            click(edit)
        except BaseException as exc:
            errors.append(exc)
            dialog.reject()

    QTimer.singleShot(30, select_clips)
    click(button_by_text(window, "Batch overrides…"))
    if errors:
        raise errors[0]
    saved = Project.load(project_file(root))
    sprite = Sprite(appearance="Black silhouette", padding=4)
    assert [clip.sprite for clip in saved.clips] == [sprite, Sprite(padding=2), None, sprite]
    assert all(profile.sprite == Sprite() for profile in saved.profiles)
    assert window.project.clip(demo.id).sprite is not window.project.clip(other.id).sprite
    assert "Black silhouette" in window.sprite_summary.text()
    assert unfinished.sprite is None
    started = []
    window.jobs.process.started.connect(lambda: started.append(True))
    click(window.nav_group.button(4))
    click(button_by_text(window, "Start queue"))
    wait(window, lambda: pending.state == "Blocked", "Queued sprite settings changed")
    assert "settings changed" in pending.detail and not started
    print("Batch sprite overrides saved only for selected clips across two characters. Changed settings blocked a queued render.")


def interrupt(window, root):
    click(window.nav_group.button(2))
    click(window.convert)
    active = window.jobs.active
    assert active and active.state == "Running"
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        assert window.close()
    assert active.state == "Interrupted"


def check_interrupted(window, root):
    click(window.nav_group.button(4))
    assert [task.state for task in window.jobs.tasks] == ["Blocked", "Interrupted"]
    QTest.qWait(250)
    assert window.jobs.active is None
    table = window.queue_table
    assert table.item(1, 3).text() == "Interrupted"
    for _ in range(2):
        table.selectRow(0)
        click(button_by_text(window, "Remove job"))
    assert not window.jobs.tasks
    assert not load_json(project_file(root).with_name("Courier.arts.queue.json"))["entries"]
    print("Closing during preparation persisted Interrupted, and removal cleared both saved rows.")


def fractional(window, root):
    window.settings.setValue("default/fps", 1)
    with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(root / "Runner.fbx")], "")):
        click(window.import_button)
    wait(window, lambda: window.current_clip() and window.current_clip().inspected, "NTSC FBX inspected")
    clip = window.current_clip()
    expected_rate = 30000 / 1001
    expected_duration = 1020 / expected_rate
    reported = clip.inspected["reported_fps"]
    # Blender puts FBX time in whole-FPS frame coordinates while reporting the NTSC rate.
    time_scale = 30 / expected_rate
    first, last = clip.range()
    assert abs(first - time_scale) < 0.0001 and abs(last - 1020 * time_scale) < 0.0001, clip.inspected
    assert abs(reported - expected_rate) < 0.0001, clip.inspected
    print(f"NTSC fixture reports {reported:.8f} FPS, ArTs uses {clip.source_fps:g} FPS. "
          f"Known source duration {expected_duration:.6f} seconds.")
    assert "Output  35 frames" in window.clip_summary.text(), window.clip_summary.text()
    click(window.convert)
    wait(window, lambda: bool(window.project.history), "NTSC conversion", 60)
    result = window.jobs.tasks[-1].result
    assert abs(result["source_duration_seconds"] - expected_duration) < 0.0001, result
    expected_frames = [time_scale + 30 * i for i in range(35)]
    assert len(result["source_frames"]) == len(expected_frames)
    assert all(abs(a - b) < 0.001 for a, b in zip(result["source_frames"], expected_frames))
    print(f"NTSC conversion verified 35 samples, ending at source frame {result['source_frames'][-1]:.6f}. "
          f"Metadata duration {result['source_duration_seconds']:.6f} seconds.")


PHASES = {
    "seed": seed, "cancel": start_and_cancel, "resume": resume,
    "consolidate": consolidate, "batch": batch_sprite, "interrupt": interrupt,
    "interrupted": check_interrupted, "fractional": fractional,
}


def run_app(phase, root):
    errors = []

    def factory():
        window = Window(cache=root / "render-cache", threads=1)

        def verify():
            try:
                wait(window, lambda: window.version and window.project, "App started", 15)
                PHASES[phase](window, root)
            except BaseException as exc:
                errors.append(exc)
            finally:
                window.jobs.shutdown()
                window.close()
                QApplication.instance().quit()

        QTimer.singleShot(30, verify)
        return window

    with (patch.object(app, "Window", factory), patch.object(Queue, "_launch", checked_launch),
          patch.object(sys, "argv", ["arts", str(project_file(root))])):
        assert app.main() == 0
    if errors:
        raise errors[0]


def main():
    if len(sys.argv) > 2:
        run_app(sys.argv[1], Path(sys.argv[2]))
        return
    # Keep fixture and Qt settings local. The parent holds the lock for every phase.
    os.fstat(9)
    ntsc = sys.argv[1:] == ["--fractional"]
    with tempfile.TemporaryDirectory(prefix="arts-followup-") as tmp:
        root = Path(tmp)
        project = Project("Courier")
        project.render = (Render(width=24, height=24, samples=1, engine="Cycles CPU") if ntsc else
                          Render(width=72, height=72, samples=2, engine="Cycles CPU"))
        project.save(project_file(root))
        env = dict(os.environ, ALSOFT_DRIVERS="null", XDG_CONFIG_HOME=str(root / "config"),
                   XDG_CACHE_HOME=str(root / "cache"), XDG_DATA_HOME=str(root / "data"))
        check_budget()
        subprocess.run(
            [find_blender(), "--background", "--factory-startup", "--disable-autoexec", "-noaudio",
             "--threads", "1", "--python-exit-code", "1", "--python",
             str(Path(__file__).with_name("make_fbx.py").resolve()), "--", str(root / "Runner.fbx"),
             *(["--ntsc"] if ntsc else [])],
            env=env, check=True, capture_output=True, timeout=30,
        )
        phases = ["fractional"] if ntsc else [phase for phase in PHASES if phase != "fractional"]
        for phase in phases:
            subprocess.run([sys.executable, "-B", "-u", __file__, phase, tmp], env=env, check=True, timeout=90)
            if phase == "seed":
                source = root / "Runner.fbx"
                original = source.read_bytes()
                old = source.stat()
                (root / "original.fbx").write_bytes(original)
                source.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                os.utime(source, ns=(old.st_atime_ns, old.st_mtime_ns))


if __name__ == "__main__":
    main()
