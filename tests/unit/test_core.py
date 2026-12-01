import os
import tempfile
import threading
import unittest
from dataclasses import asdict
from pathlib import Path

from PIL import Image

from arts.core.blender import version_from_output
from arts.core.output import (
    contained, frame_name, godot_resource, prepare_render, process_frame,
    spritesheet_grid,
)
from arts.core.project import Camera, Clip, Project, Sprite, atomic_json, load_json
from arts.core.sampling import sample_frames
from arts.ui.jobs import WORKER, make_job


class CoreTests(unittest.TestCase):
    def test_frame_sampling(self):
        self.assertEqual(sample_frames(1, 39, 60, 30), list(range(1, 40, 2)))
        self.assertEqual(sample_frames(1, 6, 24, 30), [1, 1.8, 2.6, 3.4, 4.2, 5, 5.8])
        self.assertEqual(sample_frames(-2.5, 1, 60, 30), [-2.5, -0.5])
        with self.assertRaises(ValueError):
            sample_frames(3, 2, 60, 30)
        with self.assertRaises(ValueError):
            sample_frames(0, 20000, 60, 60)

    def test_project_roundtrip_and_invalid_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Parkour @ Joe.arts"
            project = Project("Parkour")
            profile = project.profiles[0]
            profile.camera = Camera(view="Front", scale=3)
            profile.render = project.render
            profile.render.samples = 24
            profile.preview = str(Path(tmp) / "Character.PNG")
            clip = Clip("Run", profile.id, str(Path(tmp) / "not currently present.fbx"), start=3)
            project.clips.append(clip)
            project.save(path)
            self.assertEqual(asdict(Project.load(path)), asdict(project))
            bad = load_json(path)
            bad["render"]["width"] = True
            atomic_json(path, bad)
            with self.assertRaises(ValueError):
                Project.load(path)
            bad["schema"] = 100
            atomic_json(path, bad)
            with self.assertRaisesRegex(ValueError, "schema"):
                Project.load(path)

    def test_silhouette_retains_alpha(self):
        image = Image.new("RGBA", (3, 1))
        image.putdata([(177, 22, 100, 0), (242, 30, 71, 92), (216, 88, 52, 255)])
        for option, expected in (("Black silhouette", (0, 0, 0)), ("Color silhouette", (98, 74, 163))):
            output = process_frame(image, asdict(Sprite(appearance=option)), False)
            self.assertEqual(output.getchannel("A").tobytes(), bytes((0, 92, 255)))
            self.assertEqual(output.getpixel((1, 0)), (*expected, 92))
        mirrored = process_frame(image, asdict(Sprite(flip=True, padding=2)), True)
        self.assertEqual(mirrored.size, (7, 5))
        self.assertEqual(mirrored.getpixel((2, 2)), (216, 88, 52, 255))
        scaled = process_frame(image, asdict(Sprite(upscale=2)), False)
        self.assertEqual(scaled.size, (6, 2))
        self.assertEqual(scaled.getpixel((3, 1)), (242, 30, 71, 92))

    def test_spritesheet_grid_and_paths(self):
        self.assertEqual(spritesheet_grid(5, (48, 48), 0, 2, 256), (2, 3))
        self.assertEqual(spritesheet_grid(5, (48, 48), 3, 2, 256), (3, 2))
        with self.assertRaises(ValueError):
            spritesheet_grid(5, (48, 48), 0, 2, 90)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output"
            root.mkdir()
            with self.assertRaises(ValueError):
                contained(root, "..", "outside.txt")
            if os.name != "nt":
                (root / "escape").symlink_to(tmp, target_is_directory=True)
                with self.assertRaises(ValueError):
                    contained(root, "escape", "outside.txt")
            resource = root / "run.tres"
            godot_resource(resource, root.parent, root, 'Run "fast"', False, 30, ["frames/0001.png", "frames/0002.png"])
            contents = resource.read_text(encoding="utf-8")
            self.assertIn('path="res://output/frames/0002.png"', contents)
            self.assertIn('"speed": 30.0', contents)
            self.assertIn('"loop": false', contents)
            self.assertIn(r'&"Run \"fast\""', contents)

    def test_cache_resume_and_source_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "Project.arts"
            source = root / "Runner @ sprint.fbx"
            source.write_bytes(b"first version")
            project = Project("Cache")
            project.clips.append(Clip("Run", project.profiles[0].id, str(source), inspected={"start": 1, "end": 7}))
            project.render.width = project.render.height = 16
            job = make_job(project, path, project.clips[0], "Conversion", "/x/blender", "Blender 5.2.3")
            stop = threading.Event()
            key, frames, missing, _, _ = prepare_render(job, root, WORKER, stop)
            self.assertEqual(missing, [0, 1, 2, 3])
            Image.new("RGBA", (16, 16)).save(frames / frame_name(0))
            (frames / frame_name(1)).write_bytes(b"truncated")
            self.assertEqual(prepare_render(job, root, WORKER, stop)[2], [1, 2, 3])
            job["sprite"]["appearance"] = "Black silhouette"
            self.assertEqual(prepare_render(job, root, WORKER, stop)[0], key)
            job["camera"]["scale"] = 3
            self.assertNotEqual(prepare_render(job, root, WORKER, stop)[0], key)
            job["camera"]["scale"] = 2.5
            source.write_bytes(b"second version")
            self.assertNotEqual(prepare_render(job, root, WORKER, stop)[0], key)

    def test_version_validation(self):
        self.assertEqual(version_from_output("Blender 5.1.0\nbuild date: x"), "Blender 5.1.0")
        with self.assertRaisesRegex(ValueError, "too old"):
            version_from_output("Blender 3.6.2")
        with self.assertRaisesRegex(ValueError, "did not report"):
            version_from_output("anything else")


if __name__ == "__main__":
    unittest.main()
