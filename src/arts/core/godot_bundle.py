"""Package finished ArTs clips as a portable Godot SpriteFrames resource."""
import hashlib
import json
import os
import re
import shutil
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from arts.core.godot_resource import Animation, write_sprite_frames
from arts.core.output import contained, file_digest, frame_name, load_sequence, slug, valid_frame
from arts.core.project import Profile, Project, boolean, number, validate_id

SAFE_NAME = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*(?:__[a-f0-9]{32})?\Z")


@dataclass(frozen=True)
class FinishedClip:
    id: str
    name: str
    godot_name: str
    folder: Path
    speed: int
    loop: bool


@dataclass(frozen=True)
class AnimationExport:
    clip: FinishedClip
    speed: float
    loop: bool


def conversion(folder, clip_id, profile_id):
    try:
        data = load_sequence(folder, clip_id)
        count = len(data["frame_order"])
        size = data.get("dimensions")
        if (data.get("kind") != "Conversion" or data.get("character_id") != profile_id
                or type(data.get("frame_count")) is not int or data["frame_count"] != count
                or not isinstance(size, list) or len(size) != 2
                or any(type(side) is not int or not 1 <= side <= 18432 for side in size)):
            raise ValueError("The finished export is invalid or belongs to a different character.")
        return data
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("The finished export metadata is invalid.") from exc


def finished_clips(project: Project, profile_id: str) -> list[FinishedClip]:
    latest = {item["clip"]: Path(item["folder"]) for item in project.history}
    clips = [clip for clip in project.clips if clip.profile == profile_id and clip.id in latest]
    names = Counter(slug(clip.name) for clip in clips)
    finished = []
    for clip in clips:
        folder = latest[clip.id]
        try:
            data = conversion(folder, clip.id, profile_id)
        except (OSError, ValueError):
            continue
        name = slug(clip.name)
        if names[name] > 1:
            name += "__" + clip.id
        finished.append(FinishedClip(clip.id, clip.name, name, folder, data["target_fps"], data["loop"]))
    return finished


def export_sprite_frames(root: Path, profile: Profile, choices: list[AnimationExport]) -> Path:
    root = root.resolve()
    if not (root / "project.godot").is_file():
        raise ValueError("Choose a folder containing project.godot.")
    if not choices:
        raise ValueError("Choose at least one finished animation.")
    validate_id(profile.id)
    names, ids = set(), set()
    for choice in choices:
        clip = choice.clip
        validate_id(clip.id)
        if not SAFE_NAME.fullmatch(clip.godot_name) or clip.godot_name in names or clip.id in ids:
            raise ValueError("Animation names and IDs must be safe and unique.")
        names.add(clip.godot_name)
        ids.add(clip.id)
        number(choice.speed, 0.01, 240)
        boolean(choice.loop)
    parent = contained(root, "arts_exports", f"{slug(profile.name)}_{profile.id}", "sprite_frames")
    parent.mkdir(parents=True, exist_ok=True)
    stop = Event()
    with TemporaryDirectory(dir=parent, prefix=".arts-spriteframes-") as temp:
        stage = Path(temp) / "bundle"
        stage.mkdir()
        animations, digests = [], {}
        for choice in choices:
            clip = choice.clip
            data = conversion(clip.folder, clip.id, profile.id)
            (stage / clip.godot_name).mkdir()
            files = []
            for i, filename in enumerate(data["frame_order"]):
                source = contained(clip.folder, filename)
                if source.is_symlink():
                    raise ValueError(f"{clip.name} has a linked frame. Convert the animation again.")
                relative = f"{clip.godot_name}/{frame_name(i)}"
                copied = stage / relative
                shutil.copyfile(source, copied)
                if not valid_frame(copied, tuple(data["dimensions"])):
                    raise ValueError(f"{clip.name} has an invalid PNG at frame {i + 1}. Convert it again.")
                digests[relative] = file_digest(copied, stop)
                files.append(relative)
            animations.append(Animation(clip.godot_name, choice.loop, float(choice.speed), tuple(files)))
        signature = json.dumps([1, [asdict(animation) for animation in animations], digests],
                               sort_keys=True, allow_nan=False).encode()
        final = contained(parent, hashlib.sha256(signature).hexdigest()[:24])
        resource = "sprite_frames.tres"
        write_sprite_frames(stage / resource, root, final, animations)
        digests[resource] = file_digest(stage / resource, stop)
        if final.is_symlink():
            raise ValueError("The Godot export destination is a link.")
        if not final.exists():
            try:
                os.rename(stage, final)
                return final / resource
            except OSError:
                if not final.is_dir():
                    raise
        for name, digest in digests.items():
            existing = contained(final, name)
            if existing.is_symlink() or not existing.is_file() or file_digest(existing, stop) != digest:
                raise ValueError(f"The matching Godot export already exists with different files: {final}")
        return final / resource
