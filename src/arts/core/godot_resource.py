"""Godot 4's text SpriteFrames format, shared by the two export workflows."""
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Animation:
    name: str
    loop: bool
    speed: float
    files: tuple[str, ...]


def write_sprite_frames(path: Path, project: Path, final: Path, animations: list[Animation]):
    relative = final.relative_to(project).as_posix()
    paths = dict.fromkeys(file for animation in animations for file in animation.files)
    ids = {file: f"{i}_frame" for i, file in enumerate(paths, 1)}
    lines = [f'[gd_resource type="SpriteFrames" load_steps={len(ids) + 1} format=3]', ""]
    for file, texture_id in ids.items():
        src = json.dumps(f"res://{relative}/{file}", ensure_ascii=False)
        lines.append(f'[ext_resource type="Texture2D" path={src} id="{texture_id}"]')
    lines += ["", "[resource]", "animations = ["]
    blocks = []
    for animation in animations:
        frames = ",\n".join(
            f'{{ "duration": 1.0, "texture": ExtResource("{ids[file]}") }}' for file in animation.files
        )
        blocks.append("\n".join([
            '{', '"frames": [', frames, "],", f'"loop": {str(animation.loop).lower()},',
            f'"name": &{json.dumps(animation.name, ensure_ascii=False)},',
            f'"speed": {float(animation.speed)}', '}',
        ]))
    lines += [",\n".join(blocks), "]", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
