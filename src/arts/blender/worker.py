"""Run by Blender in a fresh background process. Arguments follow Blender's --."""
import json
import math
import os
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector


def emit(stage, **data):
    print("ARTS " + json.dumps({"stage": stage, **data}), flush=True)


def material(name, color, metallic=0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = 0.31
    return mat


def demo_model():
    """An original articulated courier with a nine-frame, two-stride action."""
    ceramic = material("Ceramic", (0.66, 0.73, 0.87), 0.24)
    graphite = material("Graphite", (0.04, 0.065, 0.09), 0.18)
    amber = material("Signal amber", (0.96, 0.28, 0.055), 0.15)
    parent = bpy.data.objects.new("Root", None)
    bpy.context.collection.objects.link(parent)
    parts = {}

    def box(name, center, size, mat, owner=parent):
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        obj.name = name
        obj.parent = owner
        obj.location = center
        obj.dimensions = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        obj.data.materials.append(mat)
        bevel = obj.modifiers.new("Machined edges", "BEVEL")
        bevel.width, bevel.segments = (0.035, 3)
        obj.modifiers.new("Corner normals", "WEIGHTED_NORMAL")
        parts[name] = obj
        return obj

    box("Body", (0, 0, 1.21), (0.48, 0.35, 0.57), ceramic)
    box("Backpack", (0, -0.23, 1.28), (0.34, 0.19, 0.40), graphite)
    box("Belt", (0, 0, 0.91), (0.42, 0.32, 0.12), graphite)
    box("Helmet", (0, 0.08, 1.67), (0.40, 0.45, 0.31), ceramic)
    box("Visor", (0, 0.27, 1.68), (0.31, 0.13, 0.135), graphite)
    box("Side signal", (-0.25, 0.03, 1.23), (0.05, 0.14, 0.14), amber)
    joints = []
    for side in (-1, 1):
        thigh = box(f"Thigh {side}", (side * 0.141, 0.0, 0.69), (0.17, 0.22, 0.42), ceramic)
        calf = box(f"Calf {side}", (0, 0.04, -0.29), (0.14, 0.18, 0.33), graphite, thigh)
        box(f"Boot {side}", (0, 0.105, -0.15), (0.17, 0.31, 0.13), amber, calf)
        arm = box(f"Arm {side}", (side * 0.32, -0.03, 1.33), (0.15, 0.20, 0.38), graphite)
        box(f"Cuff {side}", (0, 0.075, -0.20), (0.16, 0.21, 0.18), ceramic, arm)
        joints.append((side, thigh, calf, arm))
    for frame in range(1, 10):
        wave = math.sin((frame - 1) * math.tau / 8)
        parent.location = (0, 0, 0.08 * wave * wave)
        parent.keyframe_insert("location", frame=frame)
        for side, thigh, calf, arm in joints:
            thigh.rotation_euler.x = 0.59 * wave * side
            calf.rotation_euler.x = -0.19 + min(0, 0.57 * wave * side)
            arm.rotation_euler.x = -0.51 * wave * side
            for obj in (thigh, calf, arm):
                obj.keyframe_insert("rotation_euler", frame=frame)
    return [parent, *parts.values()]


def import_asset(config):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if config["demo"]:
        bpy.context.scene.render.fps = 60
        objects = demo_model()
    else:
        bpy.ops.import_scene.fbx(filepath=config["source"], use_anim=True, anim_offset=0.0)
        objects = list(bpy.context.scene.objects)
    meshes = [obj for obj in objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError("The asset contains no renderable mesh. Download the FBX with skin.")
    return objects, meshes


def action_range(objects):
    ranges, names = [], set()
    for obj in objects:
        owners = [obj, getattr(obj.data, "shape_keys", None)]
        for owner in owners:
            animation = getattr(owner, "animation_data", None)
            if animation is None:
                continue
            action = animation.action
            if action is not None:
                curves = []
                slot = getattr(animation, "action_slot", None)
                if slot is not None:
                    for layer in action.layers:
                        for strip in layer.strips:
                            if strip.type == "KEYFRAME":
                                channel = strip.channelbag(slot)
                                if channel is not None:
                                    curves.extend(channel.fcurves)
                if curves:
                    extrema = [tuple(curve.range()) for curve in curves if not curve.is_empty]
                    if extrema:
                        ranges.append((min(r[0] for r in extrema), max(r[1] for r in extrema)))
                        names.add(action.name)
                elif slot is None:
                    ranges.append(tuple(action.frame_range))
                    names.add(action.name)
            if animation.use_nla:
                tracks = [track for track in animation.nla_tracks if not track.mute]
                solo = [track for track in tracks if track.is_solo]
                for track in (solo or tracks):
                    for strip in track.strips:
                        if not strip.mute:
                            ranges.append((strip.frame_start, strip.frame_end))
                            names.add(strip.name)
    if not ranges:
        raise ValueError("No animation with an assigned Blender action or NLA strip was found.")
    return min(r[0] for r in ranges), max(r[1] for r in ranges), sorted(names)


def set_frame(scene, frame):
    whole = math.floor(frame)
    scene.frame_set(whole, subframe=frame - whole)


def root_control(objects, requested, mode):
    armatures = [obj for obj in objects if obj.type == "ARMATURE"]
    if requested:
        bones = [(armature, armature.pose.bones[requested]) for armature in armatures
                 if requested in armature.pose.bones]
        if len(bones) != 1:
            raise ValueError(f"Root bone '{requested}' did not match exactly one armature.")
        return bones[0], ""
    roots = []
    for armature in armatures:
        for bone in armature.pose.bones:
            if bone.parent is None and bone.name.lower().split(":")[-1] in {"root", "root_motion"}:
                roots.append((armature, bone))
    if len(roots) == 1:
        return roots[0], ""
    if not armatures:
        eligible = [obj for obj in objects if obj.parent is None and obj.name.casefold() == "root"
                    and obj.animation_data and obj.animation_data.action]
        if len(eligible) == 1:
            return (eligible[0], None), ""
    reason = "Root motion is ambiguous. Choose the designated root bone to extract travel."
    if mode != "Preserve":
        raise ValueError(reason)
    return None, reason


class Motion:
    def __init__(self, objects, config):
        self.target, self.warning = root_control(objects, config["root_bone"], config["root_mode"])
        self.mode = config["root_mode"]
        self.anchor = None
        spec = config["camera"]
        self.subject = Matrix.Rotation(math.radians(spec.get("subject_yaw", 0)), 4, "Z") @ Matrix.Scale(
            spec.get("subject_scale", 1), 4
        )
        self.offset = bpy.data.objects.new("ArTs subject transform", None)
        bpy.context.scene.collection.objects.link(self.offset)
        for obj in objects:
            if obj.parent is None:
                obj.parent = self.offset
                obj.matrix_parent_inverse.identity()

    def pose(self, scene, frame):
        self.offset.matrix_world = Matrix.Identity(4)
        set_frame(scene, frame)
        delta = None
        shift = Vector((0, 0, 0))
        if self.target is not None:
            obj, bone = self.target
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            location = evaluated.matrix_world.translation.copy()
            if bone is not None:
                location = evaluated.matrix_world @ evaluated.pose.bones[bone.name].matrix.translation
            if self.anchor is None:
                self.anchor = location
            delta = location - self.anchor
            if self.mode != "Preserve":
                shift = delta.copy()
                if self.mode == "Remove horizontal":
                    shift.z = 0
        self.offset.matrix_world = self.subject @ Matrix.Translation(-shift)
        bpy.context.view_layer.update()
        return list(delta) if delta is not None else None


def camera_basis(spec):
    angles = {"Left profile": (180, 0), "Right profile": (0, 0), "Front": (90, 0), "Back": (-90, 0)}
    azimuth, elevation = (math.radians(x) for x in angles.get(spec["view"], (spec["azimuth"], spec["elevation"])))
    outward = Vector((math.cos(elevation) * math.cos(azimuth),
                      math.cos(elevation) * math.sin(azimuth), math.sin(elevation)))
    basis = (-outward).to_track_quat("-Z", "Y").to_matrix()
    return basis @ Euler((0, 0, math.radians(spec["rotation"]))).to_matrix()


def camera_setup(scene, spec, settings):
    scene.render.resolution_x = settings["width"]
    scene.render.resolution_y = settings["height"]
    scene.render.resolution_percentage = 100
    basis = camera_basis(spec)
    focus = Vector((0, 0, spec["center_z"])) + basis @ Vector((spec["offset_x"], spec["offset_y"], 0))
    data = bpy.data.cameras.new("ArTs orthographic")
    camera = bpy.data.objects.new("ArTs orthographic", data)
    scene.collection.objects.link(camera)
    data.type = "ORTHO"
    data.ortho_scale = spec["scale"]
    data.clip_end = max(1000, spec["distance"] * 10)
    camera.matrix_world = Matrix.Translation(focus + basis @ Vector((0, 0, spec["distance"]))) @ basis.to_4x4()
    scene.camera = camera
    bpy.context.view_layer.update()
    corners = data.view_frame(scene=scene)
    return camera, max(v.x for v in corners), max(v.y for v in corners)


def bounds(meshes, inverse):
    graph = bpy.context.evaluated_depsgraph_get()
    low = [math.inf] * 3
    high = [-math.inf] * 3
    for original in meshes:
        obj = original.evaluated_get(graph)
        if obj.hide_render:
            continue
        transform = inverse @ obj.matrix_world
        for corner in obj.bound_box:
            point = transform @ Vector(corner)
            for axis in range(3):
                low[axis] = min(low[axis], point[axis])
                high[axis] = max(high[axis], point[axis])
    if not math.isfinite(low[0]):
        raise ValueError("The asset contains no visible mesh bounds.")
    return low, high


def configure_render(scene, settings):
    render = scene.render
    if settings["engine"] == "EEVEE":
        render.engine = "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"
    else:
        render.engine = "CYCLES"
    if render.engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = settings["samples"]
        scene.cycles.use_denoising = False
    else:
        scene.eevee.taa_render_samples = settings["samples"]
    render.film_transparent = True
    render.use_motion_blur = False
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGBA"
    render.image_settings.color_depth = "8"
    render.use_file_extension = False
    scene.world = bpy.data.worlds.new("ArTs ambient")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.5
    focus = scene.camera.matrix_world.translation - scene.camera.matrix_world.to_3x3() @ Vector((0, 0, settings["distance"]))
    basis = scene.camera.matrix_world.to_3x3()
    scale = scene.camera.data.ortho_scale
    for name, local, energy, size in (
        ("Key", (-1.4, 1.6, 1.8), 275, 1.5),
        ("Fill", (1.7, 0.4, 1.5), 115, 2),
        ("Rim", (0.7, 1.1, -1), 195, 1.25),
    ):
        light = bpy.data.lights.new(name, "AREA")
        light.energy = energy * scale ** 2
        light.size = size * scale
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.location = focus + basis @ (Vector(local) * scale)
        obj.rotation_euler = (focus - obj.location).to_track_quat("-Z", "Y").to_euler()


def convert(config, objects, meshes, mode):
    scene = bpy.context.scene
    camera, half_x, half_y = camera_setup(scene, config["camera"], config["render"])
    inverse = camera.matrix_world.inverted()
    motion = Motion(objects, config)
    samples = config["samples"]
    original_motion = []
    clipped = []
    low = [math.inf] * 3
    high = [-math.inf] * 3
    missing = set(config.get("missing", []))
    if mode == "render" and missing:
        configure_render(scene, {**config["render"], "distance": config["camera"]["distance"]})
    for index, frame in enumerate(samples):
        original_motion.append(motion.pose(scene, frame))
        lower, upper = bounds(meshes, inverse)
        for axis in range(3):
            low[axis] = min(low[axis], lower[axis])
            high[axis] = max(high[axis], upper[axis])
        if (lower[0] < -half_x or lower[1] < -half_y or upper[0] > half_x or upper[1] > half_y
                or upper[2] > -camera.data.clip_start or lower[2] < -camera.data.clip_end):
            clipped.append(index + 1)
        if index in missing and mode == "render":
            folder = Path(config["frames_dir"])
            path = folder / f"{index + 1:04d}.png"
            stage = folder / f"{config['partial_prefix']}-{index + 1:04d}.partial"
            scene.render.filepath = str(stage)
            bpy.ops.render.render(write_still=True)
            verify_source(config)
            os.replace(stage, path)
        emit("frame", current=index + 1, total=len(samples), source=frame)
    checked = {round(frame, 6) for frame in samples}
    start, end = config["render_range"]
    if math.floor(end) - math.ceil(start) > 20000:
        raise ValueError("Reduce the source frame range to check at most 20,001 integer frames.")
    source_clipped = []
    for frame in range(math.ceil(start), math.floor(end) + 1):
        if frame in checked:
            continue
        motion.pose(scene, frame)
        lower, upper = bounds(meshes, inverse)
        for axis in range(3):
            low[axis] = min(low[axis], lower[axis])
            high[axis] = max(high[axis], upper[axis])
        if (lower[0] < -half_x or lower[1] < -half_y or upper[0] > half_x or upper[1] > half_y
                or upper[2] > -camera.data.clip_start or lower[2] < -camera.data.clip_end):
            source_clipped.append(frame)
    return {
        "source_clipped_frames": source_clipped,
        "bounds": [low, high], "half_view": [half_x, half_y], "clipped_frames": clipped,
        "root_motion": original_motion if motion.target else None, "root_warning": motion.warning,
        "ground": 0.5 - (inverse @ Vector((0, 0, 0))).y / (2 * half_y),
    }


def verify_source(config):
    for path, expected in config.get("input_stamps", {}).items():
        stat = Path(path).stat()
        if expected != [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_dev]:
            raise ValueError(f"Render input {Path(path).name} changed while Blender was working.")
    if config.get("source_stamp") is not None:
        stat = Path(config["source"]).stat()
        if config["source_stamp"] != [stat.st_size, stat.st_mtime_ns]:
            raise ValueError("The source FBX changed while loading. Inspect it again and retry.")


def external_images():
    return sorted({
        bpy.path.abspath(image.filepath)
        for image in bpy.data.images
        if image.source == "FILE" and not image.packed_files and image.filepath
    })


def main(config):
    verify_source(config)
    objects, meshes = import_asset(config)
    verify_source(config)
    start, end, actions = action_range(objects)
    if config["mode"] == "inspect":
        scene = bpy.context.scene
        return {
            "external_images": external_images(),
            "start": start, "end": end, "actions": actions, "meshes": len(meshes),
            "armatures": sum(obj.type == "ARMATURE" for obj in objects),
            "bones": sorted({bone.name for obj in objects if obj.type == "ARMATURE" for bone in obj.pose.bones}),
            "reported_fps": scene.render.fps / scene.render.fps_base,
        }
    if "input_stamps" in config:
        inspected = config["clip"]["inspected"].get("external_images", [])
        if set(inspected) != set(external_images()):
            raise ValueError("The FBX resolved different external textures. Inspect it again before rendering.")
    if any(abs(actual - inspected) > 1e-4 for actual, inspected in zip((start, end), config["source_range"])):
        raise ValueError("The source action range changed. Inspect the animation again before rendering.")
    result = convert(config, objects, meshes, config["mode"])
    verify_source(config)
    return result


if __name__ == "__main__":
    try:
        config_file = Path(sys.argv[sys.argv.index("--") + 1])
        config = json.loads(config_file.read_text(encoding="utf-8"))
        result = main(config)
        Path(config["result"]).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
        emit("complete")
    except Exception as exc:
        emit("error", message=str(exc))
        traceback.print_exc()
        raise
