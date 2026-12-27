# SPDX-License-Identifier: GPL-2.0-or-later
"""Gu --background --factory-startup --python-exit-code 1 --python tests/python/bl_animation_flight.py"""

import runpy
from pathlib import Path

import bpy
import armature_balance as balance
from mathutils import Vector

TOOLS = Path(__file__).resolve().parents[2] / "tools/armature_preview"


def check_mass():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig, names = runpy.run_path(str(TOOLS / "demo.py"))["create_rig"]()
    mapping = rig.data.armature_preview_map
    mapping.head = names["chest"]
    try:
        balance.segment_weights(rig)
        raise AssertionError("Expected duplicate segment rejection")
    except ValueError as exc:
        assert "map" in str(exc)
    mapping.humanoid = False
    bpy.ops.object.mode_set(mode='EDIT')
    helper = rig.data.edit_bones.new("Giant helper")
    helper.tail.z = 100
    bpy.ops.object.mode_set(mode='POSE')
    for bone in rig.data.bones:
        bone.mass_factor = 0
    try:
        balance.segment_weights(rig)
        raise AssertionError("Expected empty mass rejection")
    except ValueError as exc:
        assert "positive" in str(exc)
    for role, mass in (("chest", 3), ("pelvis", 1)):
        bone = rig.data.bones[names[role]]
        bone.mass_factor = mass / bone.length**3
    parent = bpy.data.objects.new("Parent", None)
    bpy.context.scene.collection.objects.link(parent)
    rig.parent = parent
    parent.rotation_euler.x = .8
    parent.location = (1, 2, 3)
    bpy.context.view_layer.update()
    weights = balance.segment_weights(rig)
    assert len(weights) == 2 and abs(weights[names["chest"]] - .75) < 1e-6
    expected = parent.matrix_world @ Vector((0, 0, .75 * 1.33 + .25 * 1.02))
    assert (balance.mass_center(rig, weights) - expected).length < 1e-6
    print("PASS normalized 3D masses, excluded helper, rotated parent and invalid mappings")


check_mass()


def check_tuck_baseline():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = runpy.run_path(str(TOOLS / "legged_ball.py"))["create_legged_ball"]()
    weights = balance.segment_weights(rig)
    rig.armature_preview.motion = 'JUMP'
    start = balance.mass_center(rig, weights)
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    bpy.context.scene.frame_set(18)
    rise = balance.mass_center(rig, weights).z - start.z
    assert abs(rise - .5604) < .001
    print(f"PASS control-only arc reproduces {rise:.4f} m center rise during tuck")


check_tuck_baseline()
