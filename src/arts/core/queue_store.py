"""Versioned queue records. Worker arguments are always rebuilt by ArTs."""
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, fields

from arts.core.project import atomic_json, choice, integer, load_json, name_value, record, uid, validate_id

KINDS = ("Inspect", "Quick preview", "Full preview", "Conversion", "Calibrate")
STATES = ("Pending", "Running", "Failed", "Cancelled", "Interrupted", "Blocked")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
SCHEMA = 1


def recipe_digest(job):
    # The Blender executable and thread count come from this installation.
    recipe = {key: value for key, value in job.items() if key not in {"blender", "threads", "profile"}}
    recipe["profile"] = {key: job["profile"][key] for key in ("id", "name")}
    if job["kind"] == "Inspect":
        clip = job["clip"]
        recipe = {key: job[key] for key in ("kind", "source", "demo", "project")}
        recipe["clip"] = {key: clip[key] for key in ("id", "profile")}
    return hashlib.sha256(json.dumps(recipe, sort_keys=True, allow_nan=False).encode()).hexdigest()


@dataclass
class QueueEntry:
    kind: str
    clip: str
    animation: str
    character: str
    recipe: str
    inputs: str
    total: int
    id: str = field(default_factory=uid)
    state: str = "Pending"
    detail: str = ""

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict) or data.keys() != {item.name for item in fields(cls)}:
            raise ValueError("Invalid saved render job.")
        entry = record(cls, data)
        choice(entry.kind, KINDS)
        validate_id(entry.id)
        validate_id(entry.clip)
        name_value(entry.animation)
        name_value(entry.character)
        choice(entry.state, STATES)
        integer(entry.total, 0, 10_000)
        if not all(isinstance(value, str) and DIGEST.fullmatch(value)
                   for value in (entry.recipe, entry.inputs)):
            raise ValueError("Invalid saved job fingerprint.")
        if not isinstance(entry.detail, str) or len(entry.detail) > 4096:
            raise ValueError("Invalid saved job detail.")
        return entry


class QueueStore:
    def __init__(self, path, project_id):
        self.path = path
        self.project_id = project_id

    def load(self):
        try:
            raw = load_json(self.path)
        except FileNotFoundError:
            return []
        try:
            if (not isinstance(raw, dict) or type(raw.get("schema")) is not int
                    or raw["schema"] != SCHEMA):
                raise ValueError("Unsupported render queue schema.")
            if raw.keys() != {"schema", "project", "entries"}:
                raise ValueError("Invalid saved render queue.")
            if raw["project"] != self.project_id or not isinstance(raw["entries"], list):
                raise ValueError("The saved queue does not belong to this project.")
            entries = [QueueEntry.parse(data) for data in raw["entries"]]
            if len({entry.id for entry in entries}) != len(entries):
                raise ValueError("The saved queue contains duplicate jobs.")
            return entries
        except (TypeError, OverflowError) as exc:
            raise ValueError("Invalid saved render queue.") from exc

    def save(self, entries):
        atomic_json(self.path, {"schema": SCHEMA, "project": self.project_id,
                                "entries": [asdict(entry) for entry in entries]})
