import hashlib
import json
from pathlib import Path

from arts.core.output import file_digest
from arts.core.queue_store import recipe_digest


class InputsChanged(ValueError):
    pass


def file_stamp(stat):
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_dev]


def read_inputs(job, cancel):
    """Hash content and retain file identities for checks around Blender import."""
    paths = [] if job["demo"] else [job["source"]]
    if paths and job["kind"] != "Inspect":
        inspected = job["clip"]["inspected"]
        images = inspected.get("external_images", [])
        if not isinstance(images, list) or not all(isinstance(p, str) and Path(p).is_absolute() for p in images):
            raise InputsChanged("Inspect the FBX again to identify its external textures.")
        paths.extend(sorted(set(images) - set(paths)))
    stamps, digests = {}, {}
    for name in paths:
        path = Path(name)
        try:
            if not path.is_file():
                raise ValueError("The file is missing or is not a regular file.")
            before = file_stamp(path.stat())
            digests[name] = file_digest(path, cancel)
            after = file_stamp(path.stat())
        except (OSError, ValueError) as exc:
            raise InputsChanged(f"Cannot verify render input {path.name}. {exc}") from exc
        if before != after:
            raise InputsChanged(f"{path.name} changed while it was being checked.")
        stamps[name] = after
    source = digests.get(job["source"], "built-in-courier")
    inspected_source = job["clip"]["inspected"].get("source_sha256")
    if job["kind"] != "Inspect" and inspected_source and source != inspected_source:
        raise InputsChanged("The source FBX changed since inspection. Inspect it again, then queue a new job.")
    seal = hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
    return seal, stamps, source, digests


def check_inputs(job, entry, cancel):
    if recipe_digest(job) != entry.recipe:
        raise InputsChanged("Animation, character, or output settings changed. Restore the queued settings or queue a new job.")
    inputs = read_inputs(job, cancel)
    if inputs[0] != entry.inputs:
        raise InputsChanged("The source FBX or its textures changed. Inspect the animation and queue a new job.")
    return inputs
