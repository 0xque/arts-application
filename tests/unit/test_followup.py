import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from arts.core.godot_bundle import AnimationExport, export_sprite_frames, finished_clips
from arts.core.project import Clip, Project, atomic_json, load_json
from arts.core.queue_store import QueueEntry, QueueStore


class QueueStoreTests(unittest.TestCase):
    def test_schema_and_project_are_checked_before_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Project("Queue fixture")
            path = Path(tmp) / "Fixture.arts.queue.json"
            store = QueueStore(path, project.id)
            self.assertEqual(store.load(), [])
            clip = Clip("Run", project.profiles[0].id, demo=True)
            entry = QueueEntry("Conversion", clip.id, clip.name, "Courier", "0" * 64, "1" * 64, 9)
            store.save([entry])
            self.assertEqual(store.load(), [entry])
            with self.assertRaisesRegex(ValueError, "does not belong"):
                QueueStore(path, Project("Another fixture").id).load()
            raw = load_json(path)
            raw["schema"] = 2
            atomic_json(path, raw)
            with self.assertRaisesRegex(ValueError, "schema"):
                store.load()
            self.assertEqual(load_json(path), raw)
            raw["schema"] = 1
            raw["entries"][0]["executable"] = "/not/a/worker"
            atomic_json(path, raw)
            with self.assertRaisesRegex(ValueError, "Invalid saved render job"):
                store.load()


class GodotBundleTests(unittest.TestCase):
    def test_invalid_pixels_and_export_path_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            godot = root / "Godot"
            godot.mkdir()
            (godot / "project.godot").touch()
            project = Project("Sprite fixture")
            profile = project.profiles[0]
            clip = Clip("CON", profile.id, demo=True)
            project.clips.append(clip)
            original = root / "finished"
            (original / "frames").mkdir(parents=True)
            frame = original / "frames" / "0001.png"
            frame.write_bytes(b"truncated frame")
            metadata = {
                "kind": "Conversion", "animation_id": clip.id, "character_id": "invalid",
                "frame_order": ["frames/0001.png"], "source_frames": [1], "frame_count": 1,
                "target_fps": 30, "dimensions": [16, 16], "loop": True,
                "sprite_origin_px": [8, 8], "ground_baseline_px": 14,
            }
            atomic_json(original / "metadata.json", metadata)
            project.history.append({"clip": clip.id, "name": clip.name, "folder": str(original)})
            self.assertEqual(finished_clips(project, profile.id), [])
            metadata["character_id"] = profile.id
            atomic_json(original / "metadata.json", metadata)
            candidate, = finished_clips(project, profile.id)
            self.assertEqual(candidate.godot_name, "arts_con")
            choices = [AnimationExport(candidate, 30, True)]
            with self.assertRaisesRegex(ValueError, "invalid PNG"):
                export_sprite_frames(godot, profile, choices)
            self.assertEqual(list(godot.rglob("*.tres")), [])
            Image.new("RGBA", (16, 16)).save(frame)
            if os.name != "nt":
                export_root = godot / "arts_exports"
                export_root.rename(root / "old exports")
                export_root.symlink_to(original, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "outside"):
                    export_sprite_frames(godot, profile, choices)
                self.assertEqual(list(original.rglob("*.tres")), [])
