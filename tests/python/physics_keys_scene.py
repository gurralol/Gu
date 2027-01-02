# SPDX-FileCopyrightText: 2027 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later
"""Simple characters with a hop and a sideways step, to try and to test Physics keys.

blender --background --factory-startup --python physics_keys_scene.py -- result.blend
"""

import math
import sys

import bpy
from mathutils import Euler, Matrix, Vector

UP = Vector((0, 0, 1))
FRONT = Vector((0, -1, 0))

# name: (head, tail, parent, deforms the body)
CENTER = {
    "root": ((0, 0, 0), (0, -0.25, 0), None, False),
    "hips": ((0, 0, 0.95), (0, 0, 1.08), "root", True),
    "spine": ((0, 0, 1.08), (0, 0, 1.24), "hips", True),
    "chest": ((0, 0, 1.24), (0, 0, 1.48), "spine", True),
    "head": ((0, 0, 1.52), (0, 0, 1.76), "chest", True),
}
SIDE = {
    "upper_arm": ((0.20, 0, 1.43), (0.235, 0.01, 1.15), "chest", True),
    "forearm": ((0.235, 0.01, 1.15), (0.25, -0.02, 0.90), "upper_arm", True),
    "hand": ((0.25, -0.02, 0.90), (0.255, -0.035, 0.76), "forearm", True),
    "thigh": ((0.10, 0, 0.93), (0.10, -0.02, 0.50), "hips", True),
    "shin": ((0.10, -0.02, 0.50), (0.10, 0.02, 0.09), "thigh", True),
    "foot_body": ((0.10, 0.02, 0.09), (0.10, -0.15, 0.09), "shin", True),
    "foot": ((0.10, 0.02, 0.09), (0.10, -0.15, 0.09), "root", False),
    "knee": ((0.10, -0.60, 0.50), (0.10, -0.70, 0.50), "foot", False),
}
CONTROLS = ("root", "hips", "spine", "chest", "head", *(
    f"{part}.{side}" for side in "LR" for part in ("upper_arm", "forearm", "hand", "foot")))

# name: (center, half size, bevel)
BODY = {
    "hips": ((0, 0, 0.99), (0.15, 0.095, 0.095), 0.06),
    "spine": ((0, 0, 1.14), (0.125, 0.08, 0.085), 0.05),
    "chest": ((0, 0, 1.35), (0.17, 0.10, 0.135), 0.07),
    "head": ((0, -0.01, 1.645), (0.085, 0.10, 0.12), 0.07),
    "upper_arm.L": ((0.2175, 0.005, 1.29), (0.046, 0.046, 0.16), 0.04),
    "forearm.L": ((0.2425, -0.005, 1.025), (0.038, 0.038, 0.145), 0.034),
    "hand.L": ((0.2525, -0.028, 0.835), (0.022, 0.042, 0.075), 0.02),
    "thigh.L": ((0.10, -0.01, 0.715), (0.068, 0.072, 0.235), 0.06),
    "shin.L": ((0.10, 0, 0.295), (0.05, 0.054, 0.225), 0.045),
    "foot_body.L": ((0.10, -0.065, 0.045), (0.048, 0.135, 0.045), 0.03),
}


def mirrored(co):
    return (-co[0], *co[1:])


def make_armature():
    data = bpy.data.armatures.new("Character")
    rig = bpy.data.objects.new("Character", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    bones = dict(CENTER)
    for name, (head, tail, parent, deform) in SIDE.items():
        center = parent in CENTER
        bones[name + ".L"] = head, tail, parent if center else parent + ".L", deform
        bones[name + ".R"] = mirrored(head), mirrored(tail), parent if center else parent + ".R", deform
    for name, (head, tail, parent, deform) in bones.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail, bone.use_deform = head, tail, deform
        bone.align_roll(UP if name.startswith(("foot", "root", "knee")) else FRONT)
        if parent:
            bone.parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')

    for bone in rig.pose.bones:
        bone.rotation_mode = 'XYZ'
    for side in "LR":
        ik = rig.pose.bones["shin." + side].constraints.new('IK')
        ik.target, ik.subtarget, ik.chain_count = rig, "foot." + side, 2
        ik.pole_target, ik.pole_subtarget = rig, "knee." + side
        ik.pole_angle = math.radians(90)
        follow = rig.pose.bones["foot_body." + side].constraints.new('COPY_ROTATION')
        follow.target, follow.subtarget = rig, "foot." + side
        elbow = rig.pose.bones["forearm." + side]
        elbow.lock_rotation = False, True, True
        for bone in (elbow, rig.pose.bones["hand." + side], rig.pose.bones["upper_arm." + side]):
            bone.lock_location = True, True, True
    for name in ("spine", "chest", "head"):
        rig.pose.bones[name].lock_location = True, True, True

    roles = data.armature_preview_map
    roles.pelvis, roles.chest, roles.head = "hips", "chest", "head"
    for side in "LR":
        for part in ("upper_arm", "forearm", "hand", "thigh", "shin", "foot"):
            bone = ("foot_body." if part == "foot" else part + ".") + side
            setattr(roles, f"{part}_{side.lower()}", bone)
    roles.humanoid = True
    return rig


def make_shape(name, points, edges):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, edges, [])
    return bpy.data.objects.new(name, mesh)


def circle(name, along=0.5, count=32):
    """Around the length of a bone that is one unit long."""
    points = [(math.cos(a), along, math.sin(a)) for a in
              (2 * math.pi * i / count for i in range(count))]
    return make_shape(name, points, [(i, (i + 1) % count) for i in range(count)])


def rectangle(name, x, y0, y1, z):
    points = [(-x, y0, z), (x, y0, z), (x, y1, z), (-x, y1, z)]
    return make_shape(name, points, [(0, 1), (1, 2), (2, 3), (3, 0)])


def give_shapes(rig):
    """Lines around the body to pick and pose, like most character rigs."""
    ring, sole, ground = circle("Shape Ring"), rectangle("Shape Foot", 0.075, -0.09, 0.22, -0.085), \
        rectangle("Shape Root", 0.30, -0.25, 0.35, 0.002)
    sizes = {"hips": (0.24, 0.3), "spine": (0.17, 0.5), "chest": (0.215, 0.6), "head": (0.14, 0.55),
             "upper_arm": (0.075, 0.5), "forearm": (0.062, 0.5), "hand": (0.058, 0.5)}
    for bone in rig.pose.bones:
        kind, _, side = bone.name.partition(".")
        bone.bone.hide = bone.name not in CONTROLS
        bone.hide = bone.name not in CONTROLS
        if bone.name not in CONTROLS:
            continue
        bone.use_custom_shape_bone_size = False
        bone.custom_shape_wire_width = 2
        if kind == "foot":
            bone.custom_shape = sole
        elif kind == "root":
            bone.custom_shape = ground
        else:
            radius, along = sizes[kind]
            bone.custom_shape = ring
            bone.custom_shape_scale_xyz = radius, 1, radius
            # The ring sits half a unit along the bone.
            bone.custom_shape_translation = 0, along * bone.length - 0.5, 0
        bone.color.palette = ('THEME09' if kind in {"hips", "foot"} else
                              'THEME10' if kind == "root" else
                              'THEME04' if side == "L" else 'THEME01' if side == "R" else 'THEME03')


def make_body(rig):
    import bmesh
    bm = bmesh.new()
    groups = []
    parts = dict(BODY)
    for name, (center, size, bevel) in BODY.items():
        if name.endswith(".L"):
            parts[name[:-1] + "R"] = mirrored(center), size, bevel
    layer = bm.verts.layers.deform.verify()
    for index, (name, (center, size, bevel)) in enumerate(parts.items()):
        groups.append(name)
        part = bmesh.ops.create_cube(
            bm, size=2, matrix=Matrix.LocRotScale(Vector(center), None, Vector(size)))["verts"]
        edges = {edge for vert in part for edge in vert.link_edges}
        result = bmesh.ops.bevel(
            bm, geom=[*part, *edges], offset=min(bevel, min(size) * 0.92), segments=4, profile=0.5,
            affect='EDGES')
        for vert in result["verts"]:
            vert[layer][index] = 1
        for vert in bm.verts:
            if not vert[layer]:
                vert[layer][index] = 1
    # A nose shows where the character looks.
    nose = bmesh.ops.create_uvsphere(
        bm, u_segments=12, v_segments=8, radius=0.022,
        matrix=Matrix.Translation((0, -0.115, 1.645)))["verts"]
    for vert in nose:
        vert[layer][groups.index("head")] = 1
    mesh = bpy.data.meshes.new("Body")
    bm.to_mesh(mesh)
    bm.free()
    for face in mesh.polygons:
        face.use_smooth = True
    body = bpy.data.objects.new("Body", mesh)
    for name in groups:
        body.vertex_groups.new(name=name)
    body.parent = rig
    body.modifiers.new("Armature", 'ARMATURE').object = rig
    body.hide_select = True
    bpy.context.scene.collection.objects.link(body)
    return body


def pose(rig, frame, **channels):
    """Key a pose. Locations are in meters to the side, front and up, rotations in degrees."""
    for name, value in channels.items():
        kind = name[:3]
        name = name[4:].replace("__", ".")
        bone = rig.pose.bones[name]
        if kind == "loc":
            rest = bone.bone.matrix_local.to_3x3()
            bone.location = rest.inverted() @ Vector((value[0], -value[1], value[2]))
            bone.keyframe_insert("location", frame=frame, group=bone.name)
        else:
            bone.rotation_euler = Euler([math.radians(v) for v in value])
            bone.keyframe_insert("rotation_euler", frame=frame, group=bone.name)


def arms(swing, bend, out=4):
    """Both arms, positive swings to the front."""
    return {
        "rot_upper_arm__L": (swing, 0, out), "rot_upper_arm__R": (swing, 0, -out),
        "rot_forearm__L": (bend, 0, 0), "rot_forearm__R": (bend, 0, 0)}


def feet(left, right):
    return {"loc_foot__L": left, "loc_foot__R": right}


def hop(rig):
    there = 0.45
    stand, low = (0, 0, -0.035), (0, 0, 0)
    pose(rig, 1, loc_hips=stand, rot_hips=(0, 0, 0), rot_chest=(0, 0, 0), rot_head=(0, 0, 0), rot_spine=(0, 0, 0),
         **arms(0, 8), **feet(low, low))
    pose(rig, 11, loc_hips=(0, -0.10, -0.27), rot_hips=(24, 0, 0), rot_spine=(10, 0, 0),
         rot_chest=(6, 0, 0), rot_head=(-28, 0, 0), **arms(-45, 12))
    pose(rig, 16, loc_hips=(0, 0.07, -0.03), rot_hips=(4, 0, 0), rot_spine=(0, 0, 0),
         rot_chest=(-4, 0, 0), rot_head=(-4, 0, 0), **arms(55, 30), **feet(low, low))
    pose(rig, 21, loc_hips=(0, there / 2 + 0.03, 0.17), rot_hips=(10, 0, 0), rot_spine=(8, 0, 0),
         rot_chest=(2, 0, 0), rot_head=(-6, 0, 0), **arms(70, 40), **feet((0, there / 2, 0.24), (0, there / 2, 0.24)))
    pose(rig, 26, loc_hips=(0, there - 0.05, -0.08), rot_hips=(12, 0, 0), rot_spine=(6, 0, 0),
         rot_chest=(2, 0, 0), rot_head=(-14, 0, 0), **arms(35, 30), **feet((0, there, 0), (0, there, 0)))
    pose(rig, 31, loc_hips=(0, there - 0.08, -0.27), rot_hips=(26, 0, 0), rot_spine=(10, 0, 0),
         rot_chest=(4, 0, 0), rot_head=(-28, 0, 0), **arms(5, 20))
    pose(rig, 43, loc_hips=(0, there, -0.035), rot_hips=(0, 0, 0), rot_spine=(0, 0, 0),
         rot_chest=(0, 0, 0), rot_head=(0, 0, 0), **arms(0, 8))


def step(rig):
    there = 0.50
    low, side = (0, 0, 0), (there, 0, 0)
    pose(rig, 1, loc_hips=(0, 0, -0.035), rot_hips=(0, 0, 0), rot_chest=(0, 0, 0),
         **arms(0, 8), **feet(low, low))
    pose(rig, 11, loc_foot__L=low)
    pose(rig, 17, loc_foot__L=(there / 2, 0.03, 0.10))
    pose(rig, 23, loc_hips=(there / 2, 0, -0.10), rot_hips=(0, 0, 0), rot_chest=(0, 0, 0),
         **arms(4, 14, 12), loc_foot__L=side)
    pose(rig, 29, loc_foot__R=low)
    pose(rig, 35, loc_foot__R=(there / 2, 0.03, 0.08))
    pose(rig, 41, loc_foot__R=side)
    pose(rig, 49, loc_hips=(there, 0, -0.035), rot_hips=(0, 0, 0), rot_chest=(0, 0, 0),
         **arms(0, 8))


def location_curves(rig, bone="hips"):
    bag = rig.animation_data.action.layers[0].strips[0].channelbag(rig.animation_data.action_slot)
    path = rig.pose.bones[bone].path_from_id("location")
    return [fc for fc in bag.fcurves if fc.data_path == path]


def make_physics(rig, strength=1.0):
    """What R > Physics does to all but the last key of the hips."""
    for fc in location_curves(rig):
        for key in fc.keyframe_points[:-1]:
            key.type = 'PHYSICS'
            key.physics_strength = strength
    bpy.context.view_layer.update()


def add_character(source, body, name, location, color):
    rig = source.copy()
    rig.name = name
    rig.location = location
    bpy.context.scene.collection.objects.link(rig)
    for bone in rig.pose.bones:
        for con in bone.constraints:
            con.target = rig
            if con.type == 'IK':
                con.pole_target = rig
    skin = body.copy()
    skin.name = name + " Body"
    skin.parent = rig
    skin.modifiers[0].object = rig
    skin.color = color
    bpy.context.scene.collection.objects.link(skin)
    return rig


def label(text, location, size=0.13):
    curve = bpy.data.curves.new(text, 'FONT')
    curve.body, curve.size, curve.align_x = text, size, 'CENTER'
    obj = bpy.data.objects.new(text, curve)
    obj.location = location
    obj.rotation_euler.x = math.pi / 2
    obj.color = (0.75, 0.75, 0.78, 1)
    obj.hide_select = True
    bpy.context.scene.collection.objects.link(obj)


GREY, VIOLET, ORANGE = (0.42, 0.43, 0.46, 1), (0.42, 0.26, 0.85, 1), (0.95, 0.42, 0.10, 1)


def build():
    """Return the characters by name."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, 60
    bpy.context.preferences.edit.keyframe_new_handle_type = 'AUTO_CLAMPED'
    source = make_armature()
    give_shapes(source)
    body = make_body(source)
    rigs = {}
    for name, move, x, color in (
            ("Hop keys only", hop, -3.6, GREY), ("Hop with physics", hop, -2.4, VIOLET),
            ("Step keys only", step, -0.9, GREY), ("Step with physics", step, 0.9, VIOLET),
            ("Your character", None, 2.8, ORANGE)):
        rig = rigs[name] = add_character(source, body, name, (x, 0, 0), color)
        if move:
            move(rig)
            rig.animation_data.action.name = name
        label(name, (x + (0.25 if move == step else 0), 0, 2.12))
    for obj in (source, body):
        bpy.data.objects.remove(obj)
    bpy.context.view_layer.update()
    for name in ("Hop with physics", "Step with physics"):
        make_physics(rigs[name])
    scene.frame_set(1)
    return rigs


def finish(rigs):
    """Make the scene comfortable to open: every character can be posed right away."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'DOPESHEET_EDITOR':
                # Only the frames of the examples, for some room between the keys.
                for region in area.regions:
                    if region.type == 'WINDOW' and bpy.context.window and not bpy.app.background:
                        with bpy.context.temp_override(
                                screen=screen, area=area, region=region,
                                window=bpy.context.window):
                            if bpy.ops.action.view_all.poll():
                                bpy.ops.action.view_all()
            if area.type != 'VIEW_3D':
                continue
            space = area.spaces.active
            space.shading.type = 'SOLID'
            space.shading.color_type = 'OBJECT'
            space.shading.show_cavity = True
            space.overlay.show_relationship_lines = False
            space.overlay.show_cursor = False
            view = space.region_3d
            view.view_perspective = 'PERSP'
            view.view_rotation = Euler((math.radians(78), 0, math.radians(14))).to_quaternion()
            view.view_location = (-0.3, 0, 0.75)
            view.view_distance = 8.2
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj.type == 'ARMATURE')
    bpy.context.view_layer.objects.active = rigs["Your character"]
    bpy.ops.object.mode_set(mode='POSE')
    for name, rig in rigs.items():
        for bone in rig.pose.bones:
            bone.select = bone.name == "hips" and name == "Hop with physics"
        if name == "Hop with physics":
            rig.data.bones.active = rig.data.bones["hips"]


if __name__ == "__main__":
    finish(build())
    bpy.ops.wm.save_as_mainfile(filepath=sys.argv[sys.argv.index("--") + 1])
