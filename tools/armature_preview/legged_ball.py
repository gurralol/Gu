# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a jump fixture with no anatomical mapping, IK or foot-roll controls.

blender --background --factory-startup --python-exit-code 1 --python tools/armature_preview/legged_ball.py -- /tmp/Hop.blend

Select Flight (already active) and preview the jump between its two keys.
Compare a control arc with a whole-body arc while the legs tuck at frame 18.
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector


def make_shell(rig):
    """Skin the rigid parts to their matching segments in one mesh."""
    mesh = bpy.data.meshes.new("Hopper shells")
    model = bpy.data.objects.new("Hopper", mesh)
    bpy.context.scene.collection.objects.link(model)
    model.parent = rig
    model.modifiers.new("Pose", 'ARMATURE').object = rig
    for name, rgb in (("Lagoon", (.02, .59, .54)), ("Ink", (.015, .034, .065)),
                      ("Ivory", (.94, .94, .81)), ("Tangerine", (1, .24, .035))):
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*rgb, 1)
        mesh.materials.append(material)

    bm = bmesh.new()
    weights = bm.verts.layers.deform.new()

    def part(bone, center, radii, material):
        group = model.vertex_groups.get(bone) or model.vertex_groups.new(name=bone)
        transform = Matrix.Translation(center) @ Matrix.Diagonal((*radii, 1))
        verts = bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=20,
                                          radius=1, matrix=transform)["verts"]
        for v in verts:
            v[weights][group.index] = 1
        for face in {f for v in verts for f in v.link_faces}:
            face.material_index = material
            face.smooth = True

    part("Ball", (0, 0, 1.12), (.33, .33, .33), 0)
    part("Ball", (0, -.253, 1.13), (.27, .107, .155), 1)
    for side, sign in ((".L", 1), (".R", -1)):
        part("Ball", (sign * .095, -.35, 1.135), (.025, .014, .053), 2)
        part("Ball", (sign * .317, 0, 1.12), (.043, .115, .115), 1)
        part("Ball", (sign * .348, 0, 1.12), (.028, .083, .083), 3)
        x = sign * .15
        part("Thigh" + side, (x, 0, .70), (.074, .074, .225), 2)
        part("Shin" + side, (x, 0, .50), (.083, .083, .083), 1)
        part("Shin" + side, (x, 0, .30), (.064, .064, .219), 0)
        part("Foot" + side, (x, -.075, .093), (.109, .195, .085), 3)
        part("Foot" + side, (x, -.075, .039), (.113, .202, .039), 1)
    bm.to_mesh(mesh)
    bm.free()


def create_legged_ball():
    """Add the character to an empty scene and return its selected rig in Pose Mode."""
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, 36
    scene.render.fps, scene.render.fps_base = 60, 1
    data = bpy.data.armatures.new("Hopper")
    rig = bpy.data.objects.new("Hopper rig", data)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')

    def bone(name, head, tail, parent=None):
        b = data.edit_bones.new(name)
        b.head, b.tail = head, tail
        if parent:
            b.parent = data.edit_bones[parent]
            b.use_connect = (b.head - b.parent.tail).length < 1e-6
        else:
            b.use_deform = False

    bone("Flight", (0, 0, 1.51), (0, 0, 1.69))
    bone("Ball", (0, 0, .79), (0, 0, 1.45), "Flight")
    for side, x in ((".L", .15), (".R", -.15)):
        bone("Thigh" + side, (x, 0, .90), (x, 0, .50), "Ball")
        bone("Shin" + side, (x, 0, .50), (x, 0, .10), "Thigh" + side)
        bone("Foot" + side, (x, 0, .10), (x, -.20, .10), "Shin" + side)
    bpy.ops.object.mode_set(mode='OBJECT')
    make_shell(rig)

    flight = rig.pose.bones["Flight"]
    for frame, x in ((0, -.35), (36, .35)):
        flight.location.x = x
        flight.keyframe_insert("location", frame=frame)
    for side in (".L", ".R"):
        for segment, degrees in (("Thigh", -65), ("Shin", 130), ("Foot", -65)):
            pb = rig.pose.bones[segment + side]
            axis = pb.bone.matrix_local.to_quaternion().inverted() @ Vector((1, 0, 0))
            for frame, angle in ((0, 0), (18, degrees), (36, 0)):
                pb.rotation_quaternion = Quaternion(axis, math.radians(angle))
                pb.keyframe_insert("rotation_quaternion", frame=frame)
    rig.animation_data.action.name = "Hop and tuck"
    scene.frame_set(0)
    bpy.ops.object.mode_set(mode='POSE')
    for pb in rig.pose.bones:
        pb.select = pb == flight
    data.bones.active = flight.bone
    return rig


if __name__ == "__main__":
    output = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    character = create_legged_ball()
    if hasattr(character, "armature_preview"):
        character.armature_preview.motion = 'JUMP'
        if hasattr(character.armature_preview, "show_flight"):
            bpy.context.scene["armature_preview_demo"] = True
            character.armature_preview.whole_body = True
            character.armature_preview.show_flight = True
            bpy.ops.pose.armature_preview_rebuild()
            bpy.context.scene.frame_set(18)
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.region_3d.view_rotation = Vector((-.46, 1, -.18)).to_track_quat('-Z', 'Y')
            space.region_3d.view_location = (.37, .16, 1)
            space.region_3d.view_distance = 2.8
            space.region_3d.view_perspective = 'ORTHO'
            space.shading.color_type = 'MATERIAL'
            space.overlay.show_relationship_lines = False
            space.overlay.show_cursor = False
            space.show_region_ui = True
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True)
