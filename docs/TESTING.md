# Test ArTs locally

Run the ordinary tests from the project folder.

```bash
PYTHONPATH=src python3 -B -m unittest discover -s tests/unit -v
```

With pytest installed, use `PYTHONPATH=src python3 -m pytest tests/unit`. The base suite covers FPS sampling, project serialization and validation, alpha, sheet geometry, path escapes, Godot resource formatting, and cache reuse and invalidation. It uses temporary fixtures.

Run the offscreen GUI checks for navigation, theme controls, keyboard focus and popup dismissal, and the project save dialog.

```bash
PYTHONPATH=src QT_QPA_PLATFORM=offscreen python3 -B tests/gui/smoke.py
```

Run the Linux integration check using the shared host lease.

```bash
scripts/smoke-linux.sh --screenshots milestones
```

The script uses Qt offscreen and checks for 4,700,000 kB available memory before starting. It uses small Cycles CPU jobs with one Blender render thread. It calls the application entry point, drives the UI, creates an original skinned FBX fixture, inspects and renders it, validates the real exports, and exercises cancellation and resume. If a local Godot 4 executable is available, it imports the images and reads the generated resource. Set `ARTS_NATIVE_LEASE` when running on a host with a different shared lock path. Omit `--screenshots` to run without capturing images.

Run `scripts/smoke-linux.sh --followup` to check queue restoration across process restarts, replaced inputs, cancellation and resume, consolidated Godot export, and batch sprite overrides.

Run `scripts/smoke-linux.sh --followup --fractional` to convert a synthetic 29.97 FPS FBX and compare its sample times and metadata duration to the fixture's known timing.

See the actual commands and outcomes in the milestone record. The host could not report NVIDIA GPU utilization, so EEVEE rendering and the Windows build still need platform verification. [Milestones](../milestones/STATUS.md)
