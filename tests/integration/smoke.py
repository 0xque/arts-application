"""Drive the normal entry point with real Qt clicks and low-cost Blender CPU jobs."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageChops
from PySide6.QtCore import QMimeData, QPointF, QTimer, Qt, QUrl
from PySide6.QtGui import QDropEvent, QDragEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from arts import app
from arts.core.blender import find_blender
from arts.core.project import Project, Render
from arts.ui.jobs import Queue
from arts.ui.window import Window


def check_budget():
    memory = next(line for line in Path("/proc/meminfo").read_text().splitlines()
                  if line.startswith("MemAvailable:"))
    assert int(memory.split()[1]) >= 4_700_000, memory
    print(memory, flush=True)


launch = Queue._launch


def checked_launch(queue):
    check_budget()
    launch(queue)


def wait(window, predicate, title, seconds=35):
    limit = monotonic() + seconds
    while not predicate():
        if monotonic() > limit:
            details = [(job.state, job.detail, job.logs[-1600:]) for job in window.jobs.tasks]
            raise AssertionError(f"{title}: {window.operation.text.text()}; {details}")
        QTest.qWait(5)


def click(widget):
    assert widget.isEnabled(), widget.text()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def button_by_text(window, text):
    return next(b for b in window.stack.currentWidget().findChildren(QPushButton) if b.text() == text)


def check_pngs(output, metadata):
    expected = tuple(metadata["dimensions"])
    counts = set()
    for filename in metadata["frame_order"]:
        with Image.open(output / filename) as image:
            assert image.mode == "RGBA" and image.size == expected
            alpha = image.getchannel("A")
            assert alpha.getextrema() == (0, 255)
            counts.add(alpha.tobytes())
    assert len(counts) > 1, "Rendered poses must change"
    return sorted(counts)


def check_sheet(output, metadata):
    dimensions = metadata["dimensions"]
    width, height = dimensions
    gridspec = metadata["spritesheet"]
    columns, rows, gap = (gridspec[key] for key in ("columns", "rows", "gap"))
    with Image.open(output / gridspec["file"]) as sheet:
        assert sheet.size == (columns * (width + gap) - gap, rows * (height + gap) - gap)
        for index, filename in enumerate(metadata["frame_order"]):
            if gridspec["order"] == "Rows":
                row, col = divmod(index, columns)
            else:
                col, row = divmod(index, rows)
            x, y = col * (width + gap), row * (height + gap)
            with Image.open(output / filename) as image:
                assert ImageChops.difference(sheet.crop((x, y, x + width, y + height)), image).getbbox(alpha_only=False) is None


def verify_godot(godot_root, task):
    exe = shutil.which("godot") or shutil.which("godot4")
    if not exe:
        print("Godot executable absent. Engine load pending.")
        return
    relative = (task.output / task.result["godot"]).relative_to(godot_root).as_posix()
    script = godot_root / "verify.gd"
    animation = json.dumps(task.result["animation"], ensure_ascii=False)
    length = task.result["frame_count"]
    script.write_text(
        f'''extends SceneTree
func _initialize():
    var resource = load("res://{relative}")
    if not resource is SpriteFrames:
        quit(1)
        return
    var name = {animation}
    var valid = resource.get_frame_count(name) == {length} and resource.get_animation_speed(name) == 30
    valid = valid and not resource.get_animation_loop(name) and resource.get_frame_texture(name, 0) != null
    print("SpriteFrames verified: ", valid)
    quit(0 if valid else 2)
''', encoding="utf-8")
    options = [exe, "--headless", "--path", str(godot_root)]
    subprocess.run([*options, "--editor", "--import", "--quit"], check=True, timeout=35,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    response = subprocess.run([*options, "--script", str(script)], check=True, capture_output=True, text=True, timeout=20)
    assert "SpriteFrames verified: true" in response.stdout, response.stdout + response.stderr
    print(response.stdout.strip())


def run_flow(window, project_file, fbx, godot, screenshots):
    wait(window, lambda: window.version and window.project, "Desktop startup", 12)
    assert window.path == project_file
    assert window.project.render.engine == "Cycles CPU"
    assert window.split.sizes()[0] >= 168
    handle = window.split.handle(1)
    QTest.keyClick(handle, Qt.Key.Key_Home)
    assert window.split.sizes()[0] == 0
    QTest.keyClick(handle, Qt.Key.Key_Right)
    assert window.split.sizes()[0] >= 168

    if screenshots:
        window.project.render = Render(width=168, height=168, samples=16, engine="Cycles CPU")
    click(window.demo_button)
    wait(window, lambda: window.current_clip() and window.current_clip().inspected, "Demo inspection")
    assert window.current_clip().range() == (1, 9)
    assert window.current_clip().inspected["reported_fps"] == 60
    click(window.convert)
    wait(window, lambda: len(window.project.history) == 1, "Demo conversion")
    demo = window.jobs.tasks[-1]
    assert demo.result["source_frames"] == [1, 3, 5, 7, 9]
    assert demo.result["clipped_frames"] == []
    assert abs(demo.result["duration_seconds"] - 5 / 30) < 1e-12
    check_pngs(demo.output, demo.result)
    check_sheet(demo.output, demo.result)
    with Image.open(demo.output / "preview.gif") as gif:
        assert gif.n_frames > 1
    assert not window.preview.canvas.image.isNull()
    click(window.preview.forward)
    assert window.preview.index == 1 and window.preview.source_frame.text() == "SOURCE 3"
    playhead = []
    window.preview.frame_changed.connect(playhead.append)
    click(window.preview.play)
    wait(window, lambda: len(playhead) > 3, "Preview playback", 2)
    click(window.preview.play)
    index = window.preview.index
    QTest.qWait(100)
    assert window.preview.index == index
    assert len(set(playhead)) >= 3
    if screenshots:
        window.resize(1360, 850)
        window.preview.scrub(1)
        window.preview.overlays.setChecked(True)
        QTest.qWait(30)
        assert window.grab().save(str(screenshots / "animations.png"))
        window.navigate(0)
        QTest.qWait(30)
        assert window.grab().save(str(screenshots / "dashboard.png"))

    window.project.render = Render(width=128, height=128, samples=3, engine="Cycles CPU")
    original_asset = hashlib.sha256(fbx.read_bytes()).digest()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(fbx))])
    position = window.rect().center()
    flags = Qt.DropAction.CopyAction
    mouse = Qt.MouseButton.LeftButton
    keys = Qt.KeyboardModifier.NoModifier
    drag = QDragEnterEvent(position, flags, mime, mouse, keys)
    QApplication.sendEvent(window, drag)
    drop = QDropEvent(QPointF(position), flags, mime, mouse, keys)
    QApplication.sendEvent(window, drop)
    assert drop.isAccepted()
    wait(window, lambda: window.current_clip() and not window.current_clip().demo and window.current_clip().inspected,
         "Skinned FBX imported by drag-and-drop")
    clip = window.current_clip()
    start, end = clip.range()
    assert (start, end) == (1, 17), clip.inspected
    assert clip.inspected["armatures"] == 1 and clip.inspected["meshes"] == 3, clip.inspected
    assert "root" in clip.inspected["bones"]
    assert clip.inspected["reported_fps"] == 60.0
    clip.loop = False
    window.project.export.godot = str(godot)
    window.project.export.columns = 3
    window.project.export.gap = 2
    window.project.export.order = "Columns"
    window.save()

    click(window.enqueue)
    tasks = window.jobs.tasks
    task = tasks[-1]
    assert task.state == "Pending"
    wait(window, lambda: window.jobs.active is None, "Queue idle")
    armed = True

    def cancel_at_first_frame():
        nonlocal armed
        if armed and window.jobs.active is task and task.current >= 1:
            armed = False
            window.jobs.cancel_active()

    window.jobs.changed.connect(cancel_at_first_frame)
    window.navigate(4)
    click(button_by_text(window, "Start queue"))
    wait(window, lambda: task.state in {"Cancelled", "Failed", "Complete"}, "Cancel active FBX job")
    window.jobs.changed.disconnect(cancel_at_first_frame)
    assert task.state == "Cancelled" and not armed, task.state
    assert len(window.project.history) == 1
    raw = list((window.jobs.cache / "raw").glob("*/0001.png"))
    assert len(raw) == 2, raw
    window.queue_table.selectRow(len(tasks) - 1)
    click(button_by_text(window, "Retry / resume"))
    resumed = tasks[-1]
    wait(window, lambda: resumed.state in {"Complete", "Failed"}, "Resume cancelled FBX job")
    assert resumed.state == "Complete", resumed.detail
    assert 0 < resumed.cached < resumed.total, (resumed.cached, resumed.total)
    assert len(window.project.history) == 2
    result = resumed.result
    assert result["source_frames"] == list(range(1, 18, 2))
    assert result["horizontal_flip"] is True and result["loop"] is False
    assert result["sprite_origin_px"] == [64, 115.2]
    assert result["root_motion"][-1][1] > 0.4, result["root_motion"]
    assert result["clipped_frames"] == []
    assert result["spritesheet"]["order"] == "Columns"
    check_pngs(resumed.output, result)
    check_sheet(resumed.output, result)
    for index in (0, len(result["frame_order"]) - 1):
        with Image.open(resumed.output / result["frame_order"][index]) as image:
            bbox = image.getchannel("A").getbbox()
            if index == 0:
                previous_x = bbox[0] + bbox[2]
            else:
                assert bbox[0] + bbox[2] > previous_x, "Original motion should travel right on screen"
    clip.root_mode = "Remove horizontal"
    clip.root_bone = "root"
    window.navigate(2)
    click(window.convert)
    removed = tasks[-1]
    wait(window, lambda: removed.state in {"Complete", "Failed"}, "Root motion removal")
    assert removed.state == "Complete", removed.detail
    assert removed.cached == 0, "Changed root motion mode must invalidate raw frames."
    assert removed.result["root_motion"] == result["root_motion"]
    first, last = removed.result["frame_order"][0], removed.result["frame_order"][-1]
    with Image.open(removed.output / first) as first_image, Image.open(removed.output / last) as last_image:
        bboxes = [image.getchannel("A").point(lambda a: 255 if a >= 128 else 0).getbbox()
                  for image in (first_image, last_image)]
        assert all(abs(a - b) <= 1 for a, b in zip(*bboxes)), (bboxes, removed.result["root_motion"])
    fit_profile = window.project.profiles[0]
    old_scale = fit_profile.camera.scale
    window.navigate(1)
    click(button_by_text(window, "Calibrate profile"))
    wait(window, lambda: window.calibration is None and window.jobs.active is None, "Shared camera calibration")
    assert all(task.state == "Complete" for task in tasks[-2:])
    assert fit_profile.camera.scale != old_scale
    assert Project.load(project_file).profiles[0].camera.scale == fit_profile.camera.scale
    assert hashlib.sha256(fbx.read_bytes()).digest() == original_asset
    assert not window.profile_canvas.image.isNull()
    assert Path(fit_profile.preview).is_file()
    window.open_project(project_file)
    assert window.preview.paths and not window.preview.canvas.image.isNull()
    assert len(Project.load(project_file).history) == 3
    verify_godot(godot, resumed)
    print(f"Synthetic FBX, right-facing motion, bounds, PNG/GIF/sheet/JSON, playback, cancellation and resume passed. {resumed.cached}/{resumed.total} frames reused.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    screenshots = args.screenshots.resolve() if args.screenshots else None
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    blender = find_blender()
    assert blender, "No local Blender detected."
    os.fstat(9)
    with tempfile.TemporaryDirectory(prefix="arts-smoke-") as tmp:
        folder = Path(tmp)
        os.environ["XDG_CONFIG_HOME"] = str(folder / "config")
        os.environ["XDG_CACHE_HOME"] = str(folder / "qt-cache")
        os.environ["XDG_DATA_HOME"] = str(folder / "data")
        godot = folder / "Minimal Godot project"
        godot.mkdir()
        (godot / "project.godot").write_text('config_version=5\n[application]\nconfig/name="ArTs fixture"\n', encoding="utf-8")
        fbx = folder / "Courier @ sprint café.fbx"
        env = {**os.environ, "ALSOFT_DRIVERS": "null"}
        check_budget()
        subprocess.run(
            [blender, "--background", "--factory-startup", "--disable-autoexec", "-noaudio",
             "--threads", "1", "--python-exit-code", "1", "--python",
             str(Path(__file__).with_name("make_fbx.py").resolve()), "--", str(fbx)],
            check=True, capture_output=True, timeout=30, env=env,
        )
        assert fbx.is_file()
        project_file = folder / "Parkour workshop.arts"
        project = Project("Parkour workshop")
        project.profiles[0].name = "Courier"
        project.render = Render(width=128, height=128, samples=3, engine="Cycles CPU")
        project.save(project_file)
        errors = []

        def factory():
            window = Window(cache=folder / "app-cache", threads=1)

            def verify():
                try:
                    run_flow(window, project_file, fbx, godot, screenshots)
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    window.jobs.shutdown()
                    QApplication.instance().quit()

            QTimer.singleShot(30, verify)
            return window

        with (patch.object(app, "Window", factory), patch.object(Queue, "_launch", checked_launch),
              patch.object(sys, "argv", ["arts", str(project_file)])):
            assert app.main() == 0
        if errors:
            raise errors[0]


if __name__ == "__main__":
    main()
