import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from PySide6.QtCore import QLockFile, QObject, QProcess, QProcessEnvironment, QTimer, Signal

from arts.core.output import Cancelled, check_cancel, prepare_render, publish, read_result, spritesheet_grid
from arts.core.project import atomic_json, source_path
from arts.core.queue_store import KINDS, QueueEntry, QueueStore, recipe_digest
from arts.core.render_inputs import InputsChanged, check_inputs, read_inputs
from arts.core.sampling import sample_frames

WORKER = Path(__file__).resolve().parents[1] / "blender" / "worker.py"


def make_job(project, path, clip, kind, executable, version, threads=0):
    profile = project.profile(clip.profile)
    src = "" if clip.demo else str(source_path(clip.source))
    if not executable or not version:
        raise ValueError("Test a Blender installation in Settings first.")
    output = project.output or str(path.parent / (path.stem + " output"))
    render = project.render_for(profile)
    export = project.export_for(profile)
    job = {
        "kind": kind, "demo": clip.demo, "source": src, "clip": asdict(clip),
        "profile": asdict(profile), "camera": asdict(profile.camera),
        "sprite": asdict(clip.sprite or profile.sprite), "render": asdict(render),
        "root_mode": clip.root_mode, "root_bone": clip.root_bone, "mode": "inspect",
        "blender": [executable, version], "output": output, "export": asdict(export),
        "threads": threads, "project": project.id,
    }
    if kind == "Inspect":
        return job
    if not clip.inspected:
        raise ValueError("Inspect the animation before rendering.")
    clip.validate()
    profile.camera.validate()
    (clip.sprite or profile.sprite).validate()
    render.validate()
    export.validate()
    start, end = clip.range()
    if start < clip.inspected["start"] or end > clip.inspected["end"]:
        raise ValueError("Frame overrides must stay inside the detected action range.")
    fps = min(clip.target_fps, 6) if kind == "Quick preview" else clip.target_fps
    frames = sample_frames(start, end, clip.source_fps, fps)
    if kind == "Quick preview":
        if frames[-1] != end:
            frames.append(float(end))
        if len(frames) > 12:
            frames = [frames[round(i * (len(frames) - 1) / 11)] for i in range(12)]
    if kind in {"Quick preview", "Full preview"}:
        render = job["render"]
        ratio = min(1, (128 if kind == "Quick preview" else 192) / max(render["width"], render["height"]))
        render["width"] = max(16, round(render["width"] * ratio))
        render["height"] = max(16, round(render["height"] * ratio))
        render["samples"] = min(render["samples"], 4 if kind == "Quick preview" else 8)
        job["sprite"]["padding"] = round(job["sprite"]["padding"] * ratio)
        job["sprite"]["outline"] = round(job["sprite"]["outline"] * ratio)
        job["sprite"]["pixel"] = max(1, round(job["sprite"]["pixel"] * ratio))
    if kind == "Conversion":
        pad = job["sprite"]["padding"]
        scale = job["sprite"]["upscale"]
        size = tuple((job["render"][key] + pad * 2) * scale for key in ("width", "height"))
        specs = job["export"]
        spritesheet_grid(len(frames), size, specs["columns"], specs["gap"], specs["max_texture"])
        if specs["godot"] and not (Path(specs["godot"]) / "project.godot").is_file():
            raise ValueError("Select a Godot folder containing project.godot.")
    job.update(
        mode="bounds" if kind == "Calibrate" else "render", samples=frames,
        source_range=[clip.inspected["start"], clip.inspected["end"]], render_range=[start, end],
    )
    return job


@dataclass
class Task:
    job: dict
    urgent: bool
    state: str = "Pending"
    detail: str = ""
    current: int = 0
    total: int = 0
    cached: int = 0
    elapsed: float = 0
    output: Path | None = None
    result: dict | None = None
    logs: str = ""
    started: float = 0
    cancel: threading.Event = field(default_factory=threading.Event)
    entry: QueueEntry | None = None


class Queue(QObject):
    changed = Signal()
    completed = Signal(object)
    storage_error = Signal(str)

    def __init__(self, cache, parent=None):
        super().__init__(parent)
        self.cache = Path(cache).resolve()
        self.cache.mkdir(parents=True, exist_ok=True)
        self.tasks = []
        self.active = None
        self.run_pending = False
        self.store = None
        self.lock = None
        self.resolve_job = None
        self.closing = False
        self.process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("ALSOFT_DRIVERS", "null")
        self.process.setProcessEnvironment(environment)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.tick = QTimer(self, interval=100)
        self.tick.timeout.connect(self._poll)
        self.thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="arts-disk")
        self.future = None
        self.buffer = ""
        self.temp = None
        self.temp_base = None
        self.prepared = None
        self.inputs = None
        self.phase = ""
        self.partial_prefix = ""
        self.tick.start()

    def attach(self, path, project_id):
        self.detach()
        self.tasks.clear()
        self.run_pending = False
        path = path.resolve()
        file = path.with_name(path.name + ".queue.json")
        lock = QLockFile(str(file) + ".lock")
        lock.setStaleLockTime(0)
        try:
            if not lock.tryLock(0):
                raise ValueError("The queue is open in another ArTs window or its folder is not writable.")
            if file.is_symlink() or (file.exists() and not file.is_file()):
                raise ValueError("The saved queue must be a regular file beside the project.")
            store = QueueStore(file, project_id)
            for entry in store.load():
                if entry.state == "Running":
                    entry.state = "Interrupted"
                    entry.detail = "ArTs closed during this job. Retry to check for reusable frames."
                elif entry.state == "Pending":
                    entry.detail = "Restored. ArTs checks the inputs when you start the queue."
                if entry.kind == "Calibrate" and entry.state in {"Pending", "Interrupted"}:
                    entry.state = "Interrupted"
                    entry.detail = "Run Calibrate profile again to check all animations together."
                job = {"kind": entry.kind, "clip": {"id": entry.clip, "name": entry.animation},
                       "profile": {"name": entry.character}}
                self.tasks.append(Task(job, False, entry.state, entry.detail, total=entry.total, entry=entry))
        except (OSError, ValueError):
            lock.unlock()
            raise
        else:
            self.lock, self.store = lock, store
        finally:
            self.changed.emit()

    def detach(self):
        if self.lock:
            self.lock.unlock()
        self.lock = self.store = None

    def persist(self):
        if self.store is None:
            raise ValueError("The queue is unavailable. Reopen the project to check its queue file.")
        entries = []
        for task in self.tasks:
            if task.entry and task.state != "Complete":
                task.entry.state = task.state
                task.entry.detail = task.detail[:4096]
                entries.append(task.entry)
        self.store.save(entries)

    def enqueue(self, job, urgent=False):
        task = self._task(job, urgent)
        self._append([task])
        self._next()
        return task

    def enqueue_calibration(self, jobs):
        tasks = [self._task(job, True) for job in jobs]
        self._append(tasks)
        QTimer.singleShot(0, self._next)
        return tasks

    def _task(self, job, urgent):
        total = len(job.get("samples", []))
        task = Task(job, urgent, total=total)
        if job["kind"] not in KINDS:
            raise ValueError("Unsupported render job.")
        inputs, *_ = read_inputs(job, task.cancel)
        task.entry = QueueEntry(job["kind"], job["clip"]["id"], job["clip"]["name"],
                                job["profile"]["name"], recipe_digest(job), inputs, total)
        return task

    def _append(self, tasks):
        start = len(self.tasks)
        self.tasks.extend(tasks)
        try:
            self.persist()
        except (OSError, ValueError):
            del self.tasks[start:]
            raise
        self.changed.emit()

    def start(self):
        self.run_pending = True
        self._next()

    def stop_after(self):
        self.run_pending = False
        for task in self.tasks:
            if task.state == "Pending":
                task.urgent = False
        self.changed.emit()

    def retry(self, task):
        entry, task.entry = task.entry, None
        retry = Task(task.job, True, total=entry.total, entry=entry)
        try:
            self._append([retry])
        except (OSError, ValueError):
            task.entry = entry
            raise
        self._next()
        return retry

    def move(self, first, second):
        self.tasks[first], self.tasks[second] = self.tasks[second], self.tasks[first]
        try:
            if self.tasks[first].entry or self.tasks[second].entry:
                self.persist()
        except (OSError, ValueError):
            self.tasks[first], self.tasks[second] = self.tasks[second], self.tasks[first]
            raise
        self.changed.emit()

    def remove(self, index):
        task = self.tasks.pop(index)
        try:
            if task.entry:
                self.persist()
        except (OSError, ValueError):
            self.tasks.insert(index, task)
            raise
        self.changed.emit()

    def cancel_active(self):
        if self.active is None:
            return
        self.active.cancel.set()
        self.active.detail = "Cancelling…"
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
        self.changed.emit()

    def _next(self):
        if self.active is not None or self.closing:
            return
        task = next((t for t in self.tasks if t.state == "Pending" and t.urgent), None)
        if task is None and self.run_pending:
            task = next((t for t in self.tasks if t.state == "Pending"), None)
        if task is None:
            self.run_pending = False
            return
        self.active = task
        task.state = "Running"
        task.started = monotonic()
        try:
            if task.entry:
                self.persist()
                task.job = self.resolve_job(task.entry)
            self.temp = TemporaryDirectory(prefix="arts-blender-", dir=self.temp_base)
            self.request = Path(self.temp.name) / "request.json"
            self.report = Path(self.temp.name) / "result.json"
            task.detail = "Checking source and reusable frames"
            self.phase = "prepare"
            self.future = self.thread.submit(self._prepare, task)
        except InputsChanged as exc:
            self._done("Blocked", str(exc))
        except (OSError, ValueError) as exc:
            self._done("Failed", str(exc))
        self.changed.emit()

    def _prepare(self, task):
        inputs = check_inputs(task.job, task.entry, task.cancel)
        prepared = (prepare_render(task.job, self.cache, WORKER, task.cancel, inputs)
                    if task.job["mode"] == "render" else None)
        return inputs, prepared

    def _launch(self):
        task = self.active
        check_cancel(task.cancel)
        job = {**task.job, "result": str(self.report)}
        job["input_stamps"] = self.inputs[1]
        if self.prepared is not None:
            _, frames, missing, _, _ = self.prepared
            self.partial_prefix = uuid4().hex
            job.update(frames_dir=str(frames), missing=missing,
                       partial_prefix=self.partial_prefix)
            task.cached = task.total - len(missing)
            task.detail = f"{len(missing)} to render · {task.cached} cached"
        else:
            task.detail = "Reading mesh and animation data"
        atomic_json(self.request, job)
        args = ["--background", "--factory-startup", "--disable-autoexec", "-noaudio", "--python-exit-code", "1"]
        if job["threads"]:
            args += ["--threads", str(job["threads"])]
        args += ["--python", str(WORKER), "--", str(self.request)]
        self.buffer = ""
        self.phase = "blender"
        self.process.start(job["blender"][0], args)

    def _read(self):
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if self.active is None or not data:
            return
        self.buffer += data
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self._line(line)
        if len(self.buffer) > 16384:
            self.buffer = self.buffer[-16384:]

    def _line(self, line):
        if not line.startswith("ARTS "):
            self.active.logs = (self.active.logs + line + "\n")[-10000:]
            return
        try:
            event = json.loads(line[5:])
        except json.JSONDecodeError:
            return
        if event["stage"] == "frame":
            self.active.current = event["current"]
            self.active.total = event["total"]
            self.changed.emit()
        elif event["stage"] == "error":
            self.active.detail = event["message"]

    def _finished(self, code, exit_status):
        if self.active is None:
            return
        self._read()
        if self.buffer:
            self._line(self.buffer)
        task = self.active
        try:
            check_cancel(task.cancel)
            if code or exit_status != QProcess.ExitStatus.NormalExit:
                raise ValueError(f"Blender exited with code {code}. {task.detail}")
            report = read_result(self.report)
            if task.job["mode"] != "render":
                if task.job["mode"] == "inspect":
                    report["source_sha256"] = self.inputs[2]
                task.result = report
                self._done("Complete", "Source inspected" if task.job["mode"] == "inspect" else "Bounds evaluated")
                return
            key, frames, _, digest, _ = self.prepared
            task.detail = "Processing frames and writing exports"
            self.phase = "export"
            self.future = self.thread.submit(publish, task.job, report, frames, key, digest, self.cache, task.cancel)
        except Cancelled as exc:
            self._done("Cancelled", str(exc))
        except (OSError, ValueError) as exc:
            self._done("Failed", str(exc))

    def _process_error(self, error):
        if self.active is not None and error == QProcess.ProcessError.FailedToStart:
            self._done("Failed", self.process.errorString())

    def _poll(self):
        if self.active is None:
            return
        self.active.elapsed = monotonic() - self.active.started
        self.changed.emit()
        if self.future is None or not self.future.done():
            return
        future, self.future = self.future, None
        try:
            data = future.result()
            if self.phase == "prepare":
                self.inputs, self.prepared = data
                self._launch()
            else:
                self.active.output, self.active.result = data
                self._done("Complete", "Frames ready")
        except Cancelled as exc:
            self._done("Cancelled", str(exc))
        except InputsChanged as exc:
            self._done("Blocked", str(exc))
        except Exception as exc:
            self._done("Cancelled" if self.closing and self.active.cancel.is_set() else "Failed", str(exc))

    def _done(self, state, detail):
        task = self.active
        if self.closing and state == "Cancelled":
            state, detail = "Interrupted", "ArTs closed during this job. Retry to check for reusable frames."
        task.state, task.detail = state, detail
        task.elapsed = monotonic() - task.started
        self.active = None
        if self.prepared and self.partial_prefix:
            for path in self.prepared[1].glob(f"{self.partial_prefix}-*.partial"):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        self.prepared = None
        self.inputs = None
        self.partial_prefix = ""
        self.phase = ""
        if self.temp:
            self.temp.cleanup()
            self.temp = None
        self.changed.emit()
        self.completed.emit(task)
        if task.entry:
            try:
                self.persist()
            except (OSError, ValueError) as exc:
                self.run_pending = False
                self.storage_error.emit(f"Could not save the queue. {exc}")
        QTimer.singleShot(0, self._next)

    def shutdown(self):
        if self.closing:
            return
        self.closing = True
        self.tick.stop()
        self.stop_after()
        self.cancel_active()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(3000)
        self.thread.shutdown(wait=True, cancel_futures=True)
        if self.active and self.future:
            self._poll()
        if self.temp:
            self.temp.cleanup()
        self.detach()
