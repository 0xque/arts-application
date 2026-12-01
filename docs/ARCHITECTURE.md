# Architecture and formats

## Desktop and Blender boundary

`src/arts/app.py` launches the PySide6 application. `ui/` contains the pages, project actions, preview canvas, and asynchronous queue. The Blender worker starts in a fresh factory scene for each job. It accepts a JSON request and emits line-delimited events for Qt to read. `core/` contains the versioned project model, rational frame sampling, PNG processing, cache validation, and export writers. Blender imports only its own Python modules and the worker.

The queue runs one Blender child at a time. ArTs captures input hashes when it queues a job. Before launch, a background thread rechecks those hashes and validates cached PNGs. The thread also handles post-processing. ArTs sends the executable and each argument separately, so spaces, Unicode, and `@` work in file paths. Blender starts with automatic script execution and audio disabled.

The cache fingerprint uses source file content, external texture content, exact source samples, camera, engine, frame size, samples, root settings, Blender version and executable path, and worker version. Post-processing changes can reuse unmodified raw PNGs. ArTs checks the mode, size, and readability of each cached frame. Complete PNGs are published atomically. A cancelled job can reuse its complete frames, and a new job with different render inputs uses a different key.

## Project files

A `.arts` file is UTF-8 JSON with schema version 1. It stores the project ID and name, profiles, clips, render settings, export settings, destination, and completed-conversion history. It references FBX assets by absolute path. Each profile and clip has a stable identifier so name changes cannot accidentally point to a different asset.

Camera and sprite settings live on a profile alongside the latest preview PNG reference and optional render and export overrides. A clip stores its source reference, last inspection, timing and root overrides, and any sprite override. Missing source files can be relocated through the interface. Saving replaces the project JSON atomically. Settings such as Blender path and theme use Qt’s per-user settings.

The render queue uses an adjacent `<project>.arts.queue.json` file with its own version and project ID. It stores incomplete jobs and their input and recipe hashes. ArTs checks those hashes against rebuilt job settings before launching Blender. **Save project as** opens a separate queue for the saved path.

Export folders are versioned per conversion, nested under character and animation folders with short ID suffixes. The app rejects paths that resolve outside the selected export root. History keeps the absolute output path so ArTs can reopen the sequence. Godot resource references use `res://` paths relative to the selected Godot project.

A consolidated SpriteFrames export uses the selected animation order and copies the exact finished frame PNGs. Its folder name depends on the animation names, frame content, order, speed, and loop flags.

## Timing and framing

Blender inspects active animation F-curves and enabled NLA strip ranges. It imports FBX with zero frame offset so metadata retains imported FBX frame numbers. An override must fall within the inspected range.

ArTs evaluates `start + i × source_fps / target_fps` while that value is at or below the end frame. It calculates the sequence using rational arithmetic and passes fractional results to Blender as subframes. A 60 FPS action from 1 to 39 produces 20 samples at 1, 3, …, 39. Playback advances from a monotonic clock at the target FPS. Optional loop-end removal drops only a final rendered frame that exactly matches the first.

The camera holds one center and scale across each render. Calibration checks the combined projected bounds across every clip in the profile, including integer source frames between the export samples. Bounds use evaluated Blender mesh boxes and can flag clipping conservatively for tilted geometry. The clips share a camera and a configured sprite origin.

## Export metadata

`metadata.json` records the following values.

| Fields | Meaning |
| --- | --- |
| `character_id`, `animation_id`, `character`, `animation` | Stable identifiers and current labels. |
| `source_fps`, `target_fps`, `source_range`, `render_range`, `source_frames` | Imported range, chosen range, output sampling order, and rates. |
| `frame_count`, `frame_order`, `duration_seconds`, `source_duration_seconds`, `loop` | PNG paths relative to the export, playback duration at the target rate, inclusive source duration estimate, and loop flag. |
| `dimensions`, `sprite_origin_px`, `ground_baseline_px`, `horizontal_flip` | Final pixel geometry, including padding, nearest-neighbor scaling, and horizontal mirroring. Origin coordinates start at the top left. |
| `camera`, `render`, `clipped_frames`, `clipped_source_frames`, `warnings` | Settings snapshot, one-based export-frame warnings, and unsampled source frame warnings. |
| `root_motion`, `root_motion_mode` | Original Blender world-space XYZ displacement per sample, measured from the first requested sample, or `null` for an ambiguous root. |
| `source_sha256`, `cache_key`, `blender_version` | Render provenance. The sample model uses a built-in marker in place of an FBX hash. |
| `spritesheet`, `gif`, `godot` | Optional output names and sheet grid details. PNG is the format to use for full 8-bit alpha. GIF uses a single transparent index. |
