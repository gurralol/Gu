# SPDX-License-Identifier: GPL-2.0-or-later
"""Two shots on a biped with independently keyed ankles and a shared flight control.

Run with Blender in background and pass -- jump /tmp/Jump.blend or -- step /tmp/Step.blend.
Both constructors expect an empty scene and return (armature, role names).
"""

import math
from pathlib import Path
import runpy
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

demo = runpy.run_path(str(Path(__file__).with_name("demo.py")))
TAKEOFF, LANDING = 16, 34
LIFT, PLANT = 18, 36


def make_shell(rig, names):
    """Rigid shells with dark articulated joints and a contrasting planted sole."""
    mesh = bpy.data.meshes.new("Relay")
    model = bpy.data.objects.new("Relay", mesh)
    bpy.context.scene.collection.objects.link(model)
    model.parent = rig
    model.modifiers.new("Pose", 'ARMATURE').object = rig
    for name, rgb in (("Spruce", (.015, .52, .45)), ("Ink", (.015, .031, .056)),
                      ("Pearl", (.87, .92, .91)), ("Tangerine", (1, .22, .024))):
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*rgb, 1)
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = material.diffuse_color
        mesh.materials.append(material)

    bm = bmesh.new()
    weights = bm.verts.layers.deform.new()

    def part(role, center, size, index, rotation=Quaternion()):
        name = names[role]
        group = model.vertex_groups.get(name) or model.vertex_groups.new(name=name)
        matrix = Matrix.Translation(center) @ rotation.to_matrix().to_4x4() @ Matrix.Diagonal((*size, 1))
        verts = bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16,
                                          radius=1, matrix=matrix)["verts"]
        for v in verts:
            v[weights][group.index] = 1
        for face in {f for v in verts for f in v.link_faces}:
            face.material_index = index
            face.smooth = True

    part("pelvis", (0, 0, .979), (.181, .128, .123), 1)
    part("pelvis", (0, 0, 1.145), (.134, .10, .183), 2)
    part("chest", (0, 0, 1.361), (.222, .149, .204), 0)
    part("chest", (0, -.145, 1.36), (.041, .012, .041), 2)
    part("chest", (0, -.156, 1.36), (.022, .007, .022), 3)
    part("chest", (0, 0, 1.559), (.079, .079, .104), 1)
    part("head", (0, 0, 1.706), (.157, .155, .151), 2)
    part("head", (0, -.117, 1.71), (.143, .075, .084), 1)
    for side, sign in (("l", 1), ("r", -1)):
        part("head", (sign * .052, -.185, 1.712), (.013, .008, .027), 0)
        part("head", (sign * .151, 0, 1.71), (.025, .062, .062), 0)
        for label, radius, color in (("upper_arm", .062, 2), ("forearm", .056, 0),
                                     ("hand", .056, 1), ("thigh", .082, 2), ("shin", .066, 0)):
            role = label + "_" + side
            bone = rig.data.bones[names[role]]
            part(role, (bone.head_local + bone.tail_local) / 2, (radius, bone.length * .59, radius),
                 color, bone.matrix_local.to_quaternion())
            if label != "hand":
                part(role, bone.head_local, (radius * 1.06,) * 3, 1)
        foot = "foot_" + side
        part(foot, (sign * .15, -.05, .078), (.06, .116, .065), 3)
        part(foot, (sign * .15, -.05, .027), (.062, .122, .027), 1)
    bm.to_mesh(mesh)
    bm.free()


def character():
    rig, names = demo["create_rig"](name="Relay rig")
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = 30, 1
    scene.frame_end = 54
    bpy.ops.object.mode_set(mode='EDIT')
    bones = rig.data.edit_bones
    flight = bones.new("Flight")
    flight.head, flight.tail = (0, 0, 1.92), (0, 0, 2.12)
    flight.use_deform = False
    bones[names["pelvis"]].parent = flight
    for side, sign in (("l", 1), ("r", -1)):
        foot = bones[names["foot_" + side]]
        foot.tail.z = foot.head.z
        target = bones.new("Step " + side.upper())
        target.head, target.tail, target.roll = foot.head.copy(), foot.tail.copy(), foot.roll
        target.use_deform = False
        target.parent = flight
        knee = bones.new("Pole " + side.upper())
        knee.head = (sign * .22, -.8, .49)
        knee.tail = knee.head + Vector((0, -.10, 0))
        knee.parent = bones[names["pelvis"]]
        knee.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    for side in ("l", "r"):
        target = "Step " + side.upper()
        ik = rig.pose.bones[names["shin_" + side]].constraints.new('IK')
        ik.target, ik.subtarget, ik.chain_count, ik.use_stretch = rig, target, 2, False
        ik.pole_target, ik.pole_subtarget, ik.pole_angle = rig, "Pole " + side.upper(), -math.pi / 2
        foot = rig.pose.bones[names["foot_" + side]]
        orient = foot.constraints.new('COPY_ROTATION')
        orient.target, orient.subtarget = rig, target
        orient.owner_space = orient.target_space = 'POSE'
        setattr(rig.data.armature_preview_map, "foot_" + side + "_control", target)
    make_shell(rig, names)
    s = rig.armature_preview
    s.balance_hip, s.balance_chest = names["pelvis"], names["chest"]
    s.balance_lift, s.balance_pin = "Step L", "Step R"
    return rig, names


def place(bone, frame, offset):
    bone.location = bone.bone.matrix_local.to_quaternion().inverted() @ Vector(offset)
    bone.keyframe_insert("location", frame=frame)


def gesture(rig, names, frame, lean, reach, bend):
    """Arm swing in the chest frame, with head counter-rotation."""
    def rotate(role, rotation):
        bone = rig.pose.bones[names[role]]
        basis = bone.bone.matrix_local.to_quaternion()
        bone.rotation_quaternion = basis.inverted() @ rotation @ basis
        bone.keyframe_insert("rotation_quaternion", frame=frame)

    rotate("chest", Quaternion((1, 0, 0), math.radians(lean)))
    rotate("head", Quaternion((1, 0, 0), math.radians(-.72 * lean)))
    for side, sign in (("l", 1), ("r", -1)):
        parent = Quaternion()
        for part, degrees in (("upper_arm", reach), ("forearm", reach + bend)):
            role = part + "_" + side
            bone = rig.data.bones[names[role]]
            angle = math.radians(degrees)
            goal = Vector((sign * .32, -math.sin(angle), -math.cos(angle)))
            swing = (bone.tail_local - bone.head_local).rotation_difference(parent.inverted() @ goal)
            rotate(role, swing)
            parent = parent @ swing


def create_jump():
    rig, names = character()
    scene = bpy.context.scene
    for frame, y in ((0, .31), (TAKEOFF, .31), (LANDING, -.31), (54, -.31)):
        place(rig.pose.bones["Flight"], frame, (0, y, 0))
        place(rig.pose.bones[names["pelvis"]], frame, (0, 0, -.03))
    for side in ("L", "R"):
        for frame, lift in ((0, 0), (TAKEOFF, 0), (25, .31), (LANDING, 0), (54, 0)):
            place(rig.pose.bones["Step " + side], frame, (0, -.065 if lift else 0, lift))
    for pose in ((0, 4, 0, 16), (11, 25, -40, 15), (16, 10, 46, 26),
                 (25, 16, 77, 34), (34, 10, 46, 26), (40, 23, -29, 24), (54, 4, 0, 16)):
        gesture(rig, names, *pose)
    for frame, label in ((TAKEOFF, "Takeoff"), (25, "Tuck"), (LANDING, "Landing")):
        scene.timeline_markers.new(label, frame=frame)
    rig.animation_data.action.name = "Jump and recover"
    s = rig.armature_preview
    s.motion, s.whole_body, s.prepare_land = 'JUMP', True, True
    s.show_flight = True
    s.start, s.end, s.flight_from_keys = TAKEOFF, LANDING, False
    s.preparation_frames, s.recovery_frames = 14, 18
    scene.frame_set(0)
    demo["select_torso"](rig, {"root": "Flight"}, ("root",))
    return rig, names


def create_step():
    rig, names = character()
    scene = bpy.context.scene
    for frame, x, height in ((0, 0, 0), (LIFT, 0, 0), (27, .07, .225), (PLANT, .14, 0), (54, .14, 0)):
        place(rig.pose.bones["Step L"], frame, (x, -.035 if height else 0, height))
    for frame in (0, 54):
        place(rig.pose.bones["Step R"], frame, (0, 0, 0))
        place(rig.pose.bones[names["pelvis"]], frame, (0, 0, -.086))
    for pose in ((0, 3, 0, 16), (27, 8, 24, 31), (54, 3, 0, 16)):
        gesture(rig, names, *pose)
    scene.timeline_markers.new("Lift", frame=LIFT)
    scene.timeline_markers.new("Plant", frame=PLANT)
    rig.animation_data.action.name = "Side step"
    s = rig.armature_preview
    s.motion = 'BODY_BALANCE'
    s.start, s.end, s.balance_lead = 0, 54, 9
    if "support_mode" in s.bl_rna.properties:
        s.support_mode, s.show_support, s.support_margin = True, True, .01
        s.support_width, s.support_heel, s.support_toe = .1, .06, .16
        if "support_height" in s.bl_rna.properties:
            s.support_height = .09
        s.support_tolerance = .01
    scene.frame_set(0)
    demo["select_torso"](rig, names, ("chest",))
    return rig, names


if __name__ == "__main__":
    motion, output = sys.argv[sys.argv.index("--") + 1:]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, roles = {"jump": create_jump, "step": create_step}[motion]()
    if motion == "jump" or "support_mode" in obj.armature_preview.bl_rna.properties:
        bpy.ops.pose.armature_preview_rebuild()
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.overlay.show_relationship_lines = False
    jump = motion == "jump"
    bpy.context.scene.frame_set(25 if jump else 27)
    direction = (-1, .55, -.17) if jump else (-.22, 1, -.32)
    focus = (.20, .34, 1.18) if jump else (.34, .08, .92)
    demo["save_demo"](Path(output), focus, 3.4 if jump else 2.85, direction)
