import json
import math
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from uuid import uuid4

SCHEMA = 1
MAX_FRAMES = 10000
ID_PATTERN = re.compile(r"[0-9a-f]{32}\Z")
COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}\Z")
ENGINES = ("EEVEE", "Cycles CPU")
APPEARANCES = ("Original", "Black silhouette", "Color silhouette")
VIEWS = ("Left profile", "Right profile", "Front", "Back", "Custom")
ROOT_MODES = ("Preserve", "Remove horizontal", "Remove XYZ")


def uid():
    return uuid4().hex


def source_path(value):
    path = Path(value)
    if not path.is_absolute() or path.suffix.lower() != ".fbx":
        raise ValueError("Choose an absolute path to an FBX file.")
    if not path.is_file():
        raise ValueError(f"Source FBX is missing: {path}")
    return path.resolve()


def project_path(value):
    path = Path(value).absolute()
    if path.suffix.lower() != ".arts":
        raise ValueError("Project filenames must end in .arts.")
    return path


def atomic_json(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".arts-", delete=False
    ) as handle:
        temp = Path(handle.name)
        try:
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def load_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def name_value(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 120 or "\x00" in value:
        raise ValueError("Enter a name of 1 to 120 characters.")
    return value.strip()


def number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"Expected a number between {low} and {high}.")
    return value


def integer(value, low, high):
    if type(value) is not int:
        raise ValueError("Expected a whole number.")
    return number(value, low, high)


def choice(value, options):
    if value not in options:
        raise ValueError(f"Unsupported option: {value}")
    return value


def boolean(value):
    if type(value) is not bool:
        raise ValueError("Expected true or false.")


def record(cls, data):
    if not isinstance(data, dict) or data.keys() - {f.name for f in fields(cls)}:
        raise ValueError(f"Invalid {cls.__name__} record.")
    return cls(**data)


@dataclass
class Camera:
    view: str = "Left profile"
    scale: float = 2.5
    center_z: float = 1.05
    offset_x: float = 0
    offset_y: float = 0
    azimuth: float = 180
    elevation: float = 0
    rotation: float = 0
    distance: float = 6
    subject_yaw: float = 0
    subject_scale: float = 1
    auto_flip: bool = True

    def validate(self):
        choice(self.view, VIEWS)
        number(self.scale, 0.001, 10000)
        for value in (self.center_z, self.offset_x, self.offset_y):
            number(value, -10000, 10000)
        for value in (self.azimuth, self.rotation, self.subject_yaw):
            number(value, -360, 360)
        number(self.elevation, -89.9, 89.9)
        number(self.distance, 0.01, 10000)
        number(self.subject_scale, 0.001, 10000)
        boolean(self.auto_flip)


@dataclass
class Sprite:
    appearance: str = "Original"
    silhouette: str = "#624aa3"
    flip: bool = False
    brightness: float = 1
    contrast: float = 1
    saturation: float = 1
    outline: int = 0
    pixel: int = 1
    padding: int = 0
    upscale: int = 1
    anchor_x: float = 0.5
    anchor_y: float = 0.9

    def validate(self):
        choice(self.appearance, APPEARANCES)
        if not isinstance(self.silhouette, str) or not COLOR_PATTERN.fullmatch(self.silhouette):
            raise ValueError("Use a six-digit hex silhouette color.")
        boolean(self.flip)
        for value in (self.brightness, self.contrast, self.saturation):
            number(value, 0, 4)
        integer(self.outline, 0, 8)
        integer(self.pixel, 1, 32)
        integer(self.padding, 0, 256)
        integer(self.upscale, 1, 4)
        number(self.anchor_x, 0, 1)
        number(self.anchor_y, 0, 1)


@dataclass
class Profile:
    name: str = "Character"
    id: str = field(default_factory=uid)
    camera: Camera = field(default_factory=Camera)
    sprite: Sprite = field(default_factory=Sprite)
    render: "Render | None" = None
    export: "Export | None" = None
    preview: str = ""

    @classmethod
    def parse(cls, data):
        value = record(cls, data)
        value.camera = record(Camera, data.get("camera", {}))
        value.sprite = record(Sprite, data.get("sprite", {}))
        if value.render is not None:
            value.render = record(Render, value.render)
        if value.export is not None:
            value.export = record(Export, value.export)
        value.validate()
        return value

    def validate(self):
        name_value(self.name)
        validate_id(self.id)
        self.camera.validate()
        self.sprite.validate()
        if not isinstance(self.preview, str) or (self.preview and (
                not Path(self.preview).is_absolute() or Path(self.preview).suffix.lower() != ".png"
        )):
            raise ValueError("The profile preview must be an absolute PNG path.")
        if self.render is not None:
            self.render.validate()
        if self.export is not None:
            self.export.validate()


@dataclass
class Clip:
    name: str
    profile: str
    source: str = ""
    id: str = field(default_factory=uid)
    demo: bool = False
    inspected: dict = field(default_factory=dict)
    source_fps: int = 60
    target_fps: int = 30
    start: float | None = None
    end: float | None = None
    loop: bool = True
    trim_terminal: bool = False
    root_mode: str = "Preserve"
    root_bone: str = ""
    sprite: Sprite | None = None

    @classmethod
    def parse(cls, data):
        value = record(cls, data)
        if value.sprite is not None:
            value.sprite = record(Sprite, value.sprite)
        value.validate()
        return value

    def validate(self):
        name_value(self.name)
        validate_id(self.id)
        validate_id(self.profile)
        boolean(self.demo)
        if not isinstance(self.source, str) or (
            not self.demo and (not Path(self.source).is_absolute() or Path(self.source).suffix.lower() != ".fbx")
        ):
            raise ValueError("Project source references must be absolute FBX paths.")
        if not isinstance(self.inspected, dict):
            raise ValueError("Invalid inspection record.")
        if self.inspected:
            for endpoint in ("start", "end"):
                number(self.inspected.get(endpoint), -1e6, 1e6)
            if self.inspected["end"] < self.inspected["start"]:
                raise ValueError("Invalid inspected frame range.")
            if "reported_fps" in self.inspected:
                number(self.inspected["reported_fps"], 0.001, 10000)
            for key in ("actions", "bones", "external_images"):
                values = self.inspected.get(key, [])
                if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
                    raise ValueError("Invalid inspected animation details.")
        integer(self.source_fps, 1, 480)
        integer(self.target_fps, 1, 240)
        for value in (self.start, self.end):
            if value is not None:
                number(value, -1e6, 1e6)
        if self.start is not None and self.end is not None and self.end < self.start:
            raise ValueError("End frame must be at or after the start frame.")
        boolean(self.loop)
        boolean(self.trim_terminal)
        choice(self.root_mode, ROOT_MODES)
        if not isinstance(self.root_bone, str) or len(self.root_bone) > 255:
            raise ValueError("Invalid root bone name.")
        if self.sprite is not None:
            self.sprite.validate()

    def range(self):
        return (
            self.inspected["start"] if self.start is None else self.start,
            self.inspected["end"] if self.end is None else self.end,
        )


@dataclass
class Render:
    width: int = 256
    height: int = 256
    samples: int = 16
    engine: str = "EEVEE"

    def validate(self):
        integer(self.width, 16, 4096)
        integer(self.height, 16, 4096)
        integer(self.samples, 1, 256)
        choice(self.engine, ENGINES)


@dataclass
class Export:
    columns: int = 0
    gap: int = 0
    order: str = "Rows"
    max_texture: int = 4096
    gif: bool = True
    godot: str = ""

    def validate(self):
        integer(self.columns, 0, 256)
        integer(self.gap, 0, 128)
        choice(self.order, ("Rows", "Columns"))
        integer(self.max_texture, 32, 8192)
        boolean(self.gif)
        if not isinstance(self.godot, str) or (self.godot and not Path(self.godot).is_absolute()):
            raise ValueError("Choose the absolute path of a Godot project folder.")


@dataclass
class Project:
    name: str
    id: str = field(default_factory=uid)
    profiles: list[Profile] = field(default_factory=lambda: [Profile()])
    clips: list[Clip] = field(default_factory=list)
    render: Render = field(default_factory=Render)
    export: Export = field(default_factory=Export)
    output: str = ""
    history: list[dict] = field(default_factory=list)
    schema: int = SCHEMA

    def validate(self):
        name_value(self.name)
        validate_id(self.id)
        self.render.validate()
        self.export.validate()
        if not isinstance(self.output, str) or (self.output and not Path(self.output).is_absolute()):
            raise ValueError("Output folder must be an absolute path.")
        if not isinstance(self.history, list) or not all(
            isinstance(item, dict)
            and isinstance(item.get("folder"), str)
            and Path(item["folder"]).is_absolute()
            and isinstance(item.get("clip"), str)
            and isinstance(item.get("name"), str)
            for item in self.history
        ):
            raise ValueError("Invalid render history.")
        for profile in self.profiles:
            profile.validate()
        for clip in self.clips:
            clip.validate()
        profiles = {profile.id for profile in self.profiles}
        if not profiles or len(profiles) != len(self.profiles):
            raise ValueError("Project must contain distinct character profiles.")
        clips = {clip.id for clip in self.clips}
        if len(clips) != len(self.clips) or any(clip.profile not in profiles for clip in self.clips):
            raise ValueError("Project has duplicate animations or unknown character profiles.")

    def save(self, path):
        self.validate()
        atomic_json(project_path(path), asdict(self))

    @classmethod
    def load(cls, path):
        raw = load_json(project_path(path))
        if not isinstance(raw, dict) or type(raw.get("schema")) is not int or raw["schema"] != SCHEMA:
            raise ValueError("This project schema is unsupported.")
        value = record(cls, raw)
        try:
            value.profiles = [Profile.parse(item) for item in raw["profiles"]]
            value.clips = [Clip.parse(item) for item in raw["clips"]]
            value.render = record(Render, raw.get("render", {}))
            value.export = record(Export, raw.get("export", {}))
            value.validate()
        except (KeyError, TypeError, OverflowError) as exc:
            raise ValueError("Project data is incomplete or malformed.") from exc
        return value

    def profile(self, profile_id):
        return next(item for item in self.profiles if item.id == profile_id)

    def clip(self, clip_id):
        return next(item for item in self.clips if item.id == clip_id)

    def render_for(self, profile):
        return profile.render or self.render

    def export_for(self, profile):
        return replace(profile.export, godot=self.export.godot) if profile.export else self.export


def validate_id(value):
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ValueError("Invalid project, character, or animation identifier.")
