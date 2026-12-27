# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the public API without any selected object or editor."""

from pathlib import Path
import runpy

import bpy
from bpy_extras.anim_utils import action_get_channelbag_for_slot
import animation_preview_api as api


def deselect():
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = None


def signature(curves):
    return [(fc.data_path, fc.array_index, tuple(m.type for m in fc.modifiers),
             [(tuple(k.co), k.interpolation, tuple(k.handle_left), tuple(k.handle_right),
               k.handle_left_type, k.handle_right_type) for k in fc.keyframe_points]) for fc in curves]


def check_slots():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add()
    obj = bpy.context.object
    scene = bpy.context.scene
    scene.render.fps = 24
    for frame, x in ((1, -2.), (25, 2.)):
        obj.location.x = x
        obj.keyframe_insert("location", index=0, frame=frame)
    adt = obj.animation_data
    action, first = adt.action, adt.action_slot
    second = action.slots.new('OBJECT', 'Second')
    adt.action_slot = second
    for frame, x in ((1, -3.), (25, 3.)):
        obj.location.x = x
        obj.keyframe_insert("location", index=0, frame=frame)
    adt.action_slot = first
    scene.frame_set(13, subframe=.25)
    curves = action_get_channelbag_for_slot(action, first).fcurves
    original = signature(curves)
    assert bpy.ops.pose.physics_between_keys() == {'FINISHED'}
    preview = adt.action
    assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
    adt.action_slot = second
    assert not bpy.ops.pose.armature_preview_switch.poll()
    adt.action_slot = first
    assert bpy.ops.pose.armature_preview_switch(display='RESULT') == {'FINISHED'}
    adt.action_slot = next(slot for slot in preview.slots if slot.identifier == second.identifier)
    assert not bpy.ops.pose.bake_physics_action.poll()
    assert not bpy.ops.pose.armature_preview_switch.poll()
    deselect()
    try:
        api.bake(obj)
        raise AssertionError("Baked a stale slot")
    except ValueError:
        pass
    adt.action_slot = next(slot for slot in preview.slots if slot.identifier == first.identifier)
    api.cancel(obj)
    assert adt.action == action and adt.action_slot == first and not obj.armature_preview.result
    assert obj.location.z == 0 and len(bpy.data.actions) == 1
    assert scene.frame_current_final == 13.25 and signature(curves) == original

    modifier = curves[0].modifiers.new('NOISE')
    untouched = signature(curves)
    try:
        api.preview_flight(obj, 1, 25)
        raise AssertionError("Modified curve must be protected")
    except ValueError as exc:
        assert "modified" in str(exc)
    assert adt.action == action and signature(curves) == untouched and len(bpy.data.actions) == 1
    curves[0].modifiers.remove(modifier)
    print("PASS slot isolation, unkeyed component restore, protected modifier, handles and failed-preview cleanup")


def check_script():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rig = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                             "tools/armature_preview/legged_ball.py"))["create_legged_ball"]()
    bpy.ops.pose.select_all(action='DESELECT')
    bpy.ops.object.mode_set(mode='OBJECT')
    deselect()
    scene.frame_set(8, subframe=.25)
    source = rig.animation_data.action
    frames = [36, .5, 18, 19.25, 0]
    assert api.API_VERSION == (1, 0)
    assert api.sample_flight(rig, 0, 36, whole_body=True, cancelled=lambda: True) is None
    assert scene.frame_current_final == 8.25
    original = api.sample_flight(rig, 0, 36, whole_body=True, frames=frames)
    assert original.samples[2].residual > .3
    for i in range(2):
        api.preview_flight(rig, 0, 36, control="Flight", whole_body=True)
        assert len(bpy.data.actions) == 2 and not source.flight_intervals
        solved = api.sample_flight(rig, 0, 36, whole_body=True, frames=frames)
        assert max(p.residual for p in solved.samples) < .001
        assert abs(solved.samples[2].seconds - .3) < 1e-6 and abs(solved.gravity[2] + 9.81) < 1e-5
        assert solved == api.sample_flight(rig, 0, 36, whole_body=True, frames=frames)
    baked = api.bake(rig)
    assert rig.animation_data.action == baked and source.use_fake_user
    assert not bpy.context.object and not bpy.context.selected_objects
    assert scene.frame_current_final == 8.25
    assert api.sample_flight(rig, 0, 36, whole_body=True, frames=frames) == solved
    print("PASS scripting without selection, cancellation, repeatable world samples and editable bake")


if __name__ == "__main__":
    check_slots()
    check_script()
