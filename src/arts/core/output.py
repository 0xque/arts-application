import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path
from tempfile import mkdtemp
from uuid import uuid4

from PIL import Image, ImageChops, ImageColor, ImageEnhance, ImageFilter, ImageOps

from arts import __version__
from arts.core.godot_resource import Animation, write_sprite_frames
from arts.core.project import atomic_json, load_json


class Cancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel.is_set():
        raise Cancelled("Cancelled. Complete cached frames are available for retry.")


def contained(root, *parts):
    root = Path(root).resolve()
    target = root.joinpath(*parts)
    if not target.resolve().is_relative_to(root):
        raise ValueError("An output path resolves outside the selected folder.")
    return target


def slug(name):
    cleaned = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:48].rstrip("_") or "animation"
    if cleaned in {"con", "prn", "aux", "nul", *(f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10))}:
        return f"arts_{cleaned}"
    return cleaned


def frame_name(index):
    return f"{index + 1:04d}.png"


def file_digest(path, cancel):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        before = os.fstat(handle.fileno())
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            check_cancel(cancel)
            digest.update(chunk)
        after = os.fstat(handle.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("The file changed while it was being read. Try again after it has been saved.")
    return digest.hexdigest()


def valid_frame(path, size):
    if path.is_symlink():
        return False
    try:
        with Image.open(path) as frame:
            if frame.format != "PNG" or frame.mode != "RGBA" or frame.size != size:
                return False
            frame.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
    return True


def prepare_render(job, cache, worker, cancel, verified=None):
    stamp = None
    source = "built-in-courier"
    if verified is not None:
        _, stamps, source, digests = verified
        stamp = stamps.get(job["source"])
    elif not job["demo"]:
        path = Path(job["source"])
        before = path.stat()
        source = file_digest(path, cancel)
        after = path.stat()
        stamp = [after.st_size, after.st_mtime_ns]
        if stamp != [before.st_size, before.st_mtime_ns]:
            raise ValueError("The source FBX changed while preparing the render. Try again.")
    code_hash = file_digest(worker, cancel)
    settings = {key: job[key] for key in ("samples", "camera", "render", "root_mode", "root_bone", "blender")}
    paths = job["clip"].get("inspected", {}).get("external_images", [])
    textures = {}
    for item in paths:
        if verified is not None:
            textures[item] = digests[item]
            continue
        image = Path(item)
        if image.is_absolute() and image.is_file() and image.resolve().is_relative_to(Path(job["source"]).parent):
            textures[item] = file_digest(image, cancel)
        else:
            # A texture outside the asset folder may resolve differently in a later Blender process.
            textures[item] = uuid4().hex
    fingerprint = {
        "source": source, "textures": textures, "code": code_hash, "version": __version__, "configuration": settings,
    }
    key = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    frames = contained(cache, "raw", key)
    frames.mkdir(parents=True, exist_ok=True)
    size = job["render"]["width"], job["render"]["height"]
    missing = [i for i in range(len(job["samples"])) if not valid_frame(frames / frame_name(i), size)]
    return key, frames, missing, source, stamp


def spritesheet_grid(count, size, columns, gap, max_texture):
    width, height = size
    max_columns = (max_texture + gap) // (width + gap)
    max_rows = (max_texture + gap) // (height + gap)
    if columns:
        if columns > max_columns or math.ceil(count / columns) > max_rows:
            raise ValueError("The spritesheet exceeds the chosen texture limit. Change its columns, limit or frame size.")
    else:
        lower = max(1, math.ceil(count / max(1, max_rows)))
        upper = min(count, max_columns)
        if lower > upper or not max_rows:
            raise ValueError("The frames cannot fit on one spritesheet at this texture limit.")
        columns = min(upper, max(lower, round(math.sqrt(count * (height + gap) / (width + gap)))))
    return columns, math.ceil(count / columns)


def process_frame(source, spec, flip):
    rgba = source.convert("RGBA")
    alpha = rgba.getchannel("A")
    if spec["appearance"] != "Original":
        color = "#000000" if spec["appearance"] == "Black silhouette" else spec["silhouette"]
        rgba = Image.new("RGBA", rgba.size, (*ImageColor.getrgb(color), 255))
        rgba.putalpha(alpha)
    elif any(spec[key] != 1 for key in ("brightness", "contrast", "saturation")):
        rgb = rgba.convert("RGB")
        for key, transform in (("brightness", ImageEnhance.Brightness),
                               ("contrast", ImageEnhance.Contrast), ("saturation", ImageEnhance.Color)):
            if spec[key] != 1:
                rgb = transform(rgb).enhance(spec[key])
        rgba = rgb.convert("RGBA")
        rgba.putalpha(alpha)
    if flip:
        rgba = ImageOps.mirror(rgba)
    if spec["pixel"] > 1:
        width, height = rgba.size
        size = tuple(max(1, math.ceil(d / spec["pixel"])) for d in (width, height))
        rgba = rgba.resize(size, Image.Resampling.NEAREST).resize(rgba.size, Image.Resampling.NEAREST)
    if spec["padding"]:
        rgba = ImageOps.expand(rgba, spec["padding"], fill=(0, 0, 0, 0))
    if spec["outline"]:
        alpha = rgba.getchannel("A")
        outline = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(spec["outline"] * 2 + 1)), alpha)
        color = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
        color.putalpha(outline)
        color.alpha_composite(rgba)
        rgba = color
    if spec["upscale"] != 1:
        rgba = rgba.resize(tuple(axis * spec["upscale"] for axis in rgba.size), Image.Resampling.NEAREST)
    return rgba


def gif_frame(rgba):
    # GIF has a single transparent palette index. PNGs retain full 8-bit alpha.
    indexed = rgba.convert("RGB").quantize(colors=255)
    colors = indexed.getpalette()[:765]
    indexed.putpalette(colors + [0] * (768 - len(colors)))
    indexed.paste(255, mask=rgba.getchannel("A").point(lambda a: 255 if a < 128 else 0))
    indexed.info["transparency"] = 255
    return indexed


def godot_resource(path, project_root, final, animation, loop, fps, files):
    write_sprite_frames(path, project_root, final, [Animation(animation, loop, fps, tuple(files))])


def publish(job, report, raw, key, digest, cache, cancel):
    check_cancel(cancel)
    is_preview = job["kind"] != "Conversion"
    options = job["export"]
    profile = job["profile"]
    clip = job["clip"]
    pad = job["sprite"]["padding"]
    upscale = job["sprite"]["upscale"]
    base_size = (job["render"]["width"], job["render"]["height"])
    size = tuple((value + pad * 2) * upscale for value in base_size)
    flip = job["sprite"]["flip"] ^ (job["camera"]["auto_flip"] and job["camera"]["view"] == "Left profile")
    count = len(job["samples"])
    fps = clip["target_fps"] if job["kind"] != "Quick preview" else min(clip["target_fps"], 6)
    godot = Path(options["godot"]).resolve() if options["godot"] and not is_preview else None
    if godot and not (godot / "project.godot").is_file():
        raise ValueError("The selected Godot folder must contain project.godot.")
    if is_preview:
        parent = contained(cache, "previews")
    else:
        base = contained(godot, "arts_exports") if godot else Path(job["output"]).resolve()
        parent = contained(base, f"{slug(profile['name'])}_{profile['id'][:8]}",
                           f"{slug(clip['name'])}_{clip['id'][:8]}")
    parent.mkdir(parents=True, exist_ok=True)
    final = contained(parent, uuid4().hex[:12])
    staging = Path(mkdtemp(dir=parent, prefix=".arts-result-"))
    files = []
    thumbs = []
    warnings = []
    try:
        frames = staging / "frames"
        frames.mkdir()
        first_frame = None
        blank = 0
        for index in range(count):
            check_cancel(cancel)
            src = raw / frame_name(index)
            if not valid_frame(src, base_size):
                raise ValueError(f"Blender did not produce a complete RGBA PNG for source frame {job['samples'][index]:g}.")
            with Image.open(src) as image:
                image = process_frame(image, job["sprite"], flip)
            if index == 0:
                first_frame = image.copy()
            if (index == count - 1 and index > 0 and clip["loop"] and clip["trim_terminal"]
                    and image.tobytes() == first_frame.tobytes()):
                count -= 1
                break
            if image.getchannel("A").getbbox() is None:
                blank += 1
            filename = f"frames/{frame_name(index)}"
            image.save(staging / filename)
            files.append(filename)
        if blank == count:
            raise ValueError("Every frame is transparent. Check the camera and confirm that the mesh is visible.")
        if blank:
            warnings.append(f"{blank} exported frame(s) are fully transparent.")
        if report["clipped_frames"]:
            warnings.append(f"Camera bounds exceeded on {len(report['clipped_frames'])} sampled frame(s).")
        if report.get("source_clipped_frames"):
            warnings.append(f"Camera bounds exceeded on {len(report['source_clipped_frames'])} unsampled source frame(s).")
        if report["root_warning"]:
            warnings.append(report["root_warning"])
        viewport_ground = report["ground"]
        anchor_x = 1 - job["sprite"]["anchor_x"] if flip else job["sprite"]["anchor_x"]
        origin = [(pad + anchor_x * base_size[0]) * upscale,
                  (pad + job["sprite"]["anchor_y"] * base_size[1]) * upscale]
        ground = (pad + viewport_ground * base_size[1]) * upscale
        metadata = {
            "schema": 1, "kind": job["kind"], "character": profile["name"],
            "character_id": profile["id"], "animation": clip["name"], "animation_id": clip["id"],
            "source_fps": clip["source_fps"], "target_fps": fps,
            "source_range": job["source_range"], "render_range": job["render_range"],
            "source_frames": job["samples"][:count], "frame_count": count, "frame_order": files,
            "duration_seconds": count / fps,
            "source_duration_seconds": (job["source_range"][1] - job["source_range"][0] + 1) / clip["source_fps"],
            "dimensions": list(size), "loop": clip["loop"],
            "sprite_origin_px": origin, "ground_baseline_px": ground,
            "camera": job["camera"], "render": job["render"], "horizontal_flip": flip,
            "root_motion": (report["root_motion"][:count] if report["root_motion"] else None),
            "root_motion_mode": clip["root_mode"], "warnings": warnings,
            "clipped_frames": [i for i in report["clipped_frames"] if i <= count],
            "clipped_source_frames": report.get("source_clipped_frames", []),
            "source_sha256": digest, "cache_key": key, "blender_version": job["blender"][1],
        }
        if not is_preview:
            cols, rows = spritesheet_grid(count, size, options["columns"], options["gap"], options["max_texture"])
            gap = options["gap"]
            sheet = Image.new("RGBA", (cols * (size[0] + gap) - gap, rows * (size[1] + gap) - gap))
            for index, filename in enumerate(files):
                check_cancel(cancel)
                with Image.open(staging / filename) as image:
                    if options["order"] == "Rows":
                        row, col = divmod(index, cols)
                    else:
                        col, row = divmod(index, rows)
                    sheet.paste(image, (col * (size[0] + gap), row * (size[1] + gap)))
                    if options["gif"] and count * size[0] * size[1] <= 32_000_000:
                        thumbs.append(gif_frame(image))
            sheet.save(staging / "spritesheet.png")
            metadata["spritesheet"] = {"file": "spritesheet.png", "columns": cols, "rows": rows, "gap": gap, "order": options["order"]}
            if thumbs:
                delay = [max(10, 10 * (round(100 * (i + 1) / fps) - round(100 * i / fps))) for i in range(count)]
                loop = {"loop": 0} if clip["loop"] else {}
                thumbs[0].save(staging / "preview.gif", save_all=True, append_images=thumbs[1:],
                               duration=delay, disposal=2, optimize=False, transparency=255, **loop)
                metadata["gif"] = "preview.gif"
            elif options["gif"]:
                warnings.append("GIF skipped because its frames exceed the 32-million-pixel preview limit.")
            if godot:
                name = slug(clip["name"]) + ".tres"
                godot_resource(staging / name, godot, final, clip["name"], clip["loop"], fps, files)
                metadata["godot"] = name
        atomic_json(staging / "metadata.json", metadata)
        check_cancel(cancel)
        os.rename(staging, final)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return final, metadata


def load_sequence(folder, clip_id):
    metadata = load_json(contained(folder, "metadata.json"))
    if not isinstance(metadata, dict) or metadata.get("animation_id") != clip_id:
        raise ValueError("The export does not belong to this animation.")
    order, frames = metadata["frame_order"], metadata["source_frames"]
    rate = metadata["target_fps"]
    if (not isinstance(order, list) or not isinstance(frames, list) or len(order) != len(frames)
            or not 1 <= len(order) <= 10000 or type(rate) is not int or not 1 <= rate <= 240):
        raise ValueError("The saved preview sequence is invalid.")
    for i, (relative, frame) in enumerate(zip(order, frames)):
        if (relative != f"frames/{frame_name(i)}" or not contained(folder, relative).is_file()
                or type(frame) not in (int, float) or not math.isfinite(frame)):
            raise ValueError("The saved preview frame is invalid or missing.")
    origin = metadata.get("sprite_origin_px")
    ground = metadata.get("ground_baseline_px")
    if (not isinstance(origin, list) or len(origin) != 2
            or not all(type(value) in (int, float) and math.isfinite(value) for value in [*origin, ground])):
        raise ValueError("The saved preview guides are invalid.")
    if type(metadata.get("loop")) is not bool:
        raise ValueError("The saved preview loop setting is invalid.")
    return metadata


def read_result(path):
    if not path.is_file():
        raise ValueError("Blender did not return a result. Check the job error details.")
    return load_json(path)
