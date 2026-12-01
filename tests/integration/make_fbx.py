"""Run with Blender --python and pass an output path after --."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

output_path, *options = sys.argv[sys.argv.index("--") + 1:]
output = Path(output_path).resolve()
ntsc = options == ["--ntsc"]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
default_engine = "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"
scene.render.engine = default_engine
assert scene.eevee.taa_render_samples > 0
scene.render.fps = 30 if ntsc else 60
scene.render.fps_base = 1.001 if ntsc else 1.0
scene.frame_start = 1
scene.frame_end = 1020 if ntsc else 17
rig = bpy.data.armatures.new("Runner skeleton")
armature = bpy.data.objects.new("Runner rig", rig)
scene.collection.objects.link(armature)
bpy.context.view_layer.objects.active = armature
armature.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
root = rig.edit_bones.new("root")
root.head, root.tail = (0, 0, 0.10), (0, 0, 0.75)
body = rig.edit_bones.new("body")
body.head, body.tail = (0, 0, 0.75), (0, 0, 1.42)
body.parent = root
bpy.ops.object.mode_set(mode="OBJECT")

for name, location, dims, color, bone in (
    ("Boot", (0, 0.05, 0.22), (0.55, 0.58, 0.37), (0.91, 0.23, 0.05), "root"),
    ("Torso", (0, 0, 0.91), (0.49, 0.40, 1.05), (0.35, 0.52, 0.83), "body"),
    ("Sensor", (0, 0.25, 1.28), (0.25, 0.20, 0.17), (0.96, 0.55, 0.09), "body"),
):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    mesh = bpy.context.object
    mesh.name = name
    mesh.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    mesh.parent = armature
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    mesh.data.materials.append(material)
    group = mesh.vertex_groups.new(name=bone)
    group.add(range(len(mesh.data.vertices)), 1, "REPLACE")
    modifier = mesh.modifiers.new("Deform", "ARMATURE")
    modifier.object = armature

root, body = armature.pose.bones["root"], armature.pose.bones["body"]
body.rotation_mode = "XYZ"
for frame in range(1, scene.frame_end + 1):
    t = (frame - 1) / (scene.frame_end - 1)
    root.location = root.bone.matrix_local.to_3x3().inverted() @ Vector((0, t * 0.48, 0.12 * math.sin(t * math.pi)))
    body.rotation_euler.z = 0.3 * math.sin(t * math.tau)
    root.keyframe_insert("location", frame=frame)
    body.keyframe_insert("rotation_euler", frame=frame)
bpy.ops.export_scene.fbx(
    filepath=str(output), bake_anim=True, bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0, add_leaf_bones=False,
)
