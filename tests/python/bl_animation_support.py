# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in Gu with --background --factory-startup --python-exit-code 1 --python this-file."""

import math
from pathlib import Path
import runpy

import bpy
import armature_balance as balance
import armature_support as support
from mathutils import Quaternion, Vector

DEMO = runpy.run_path(str(Path(__file__).resolve().parents[2] / "tools/armature_preview/stance_demo.py"))


def geometry():
    p = Vector((.1, .2))
    square = support.hull([Vector((x, y)) for x in (-1, 0, 1, 0) for y in (-1, 0, 1)])
    assert len(square) == 4 and support.nearest(p, square) == p
    safe = support.inset(square, .25)
    assert support.nearest(Vector((2, 1)), safe) == Vector((.75, .75))
    assert support.nearest(Vector((-2, 0)), safe) == Vector((-.75, 0))
    assert not support.inset(square, 2)
    print("PASS support hull, nearest point, margin and collapsed bounds")


def settle(rig):
    for i in range(15):
        bpy.context.view_layer.update()
        balance.update_body(rig)
    bpy.context.view_layer.update()
    return balance.support_guide(rig)


def stance():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig, names = DEMO["create_step"]()
    s = rig.armature_preview
    scene = bpy.context.scene
    hip = rig.pose.bones[names["pelvis"]]
    foot = rig.pose.bones[s.balance_lift]
    stationary = rig.pose.bones[names["foot_r"]]
    anchor = stationary.head.copy()
    assert bpy.ops.pose.armature_live_balance() == {'FINISHED'}
    helper = s.balance_offset
    base = settle(rig)
    assert base["contacts"] == ('SOLE', 'SOLE') and len(base["patches"]) == 4
    hip.location.x += .03
    assert settle(rig)["residual"] < 1e-6 and helper.location.length < 1e-6
    scene.frame_set(27)
    single = settle(rig)
    assert single["contacts"] == ('AIR', 'SOLE')
    assert single["residual"] < .001 and helper.location.x < -.08
    assert (stationary.head - anchor).length < .001
    s.support_influence = .5
    halfway = settle(rig)
    s.support_mute = True
    uncorrected = settle(rig)
    assert helper.location.length < 1e-6
    assert .35 < halfway["residual"] / uncorrected["residual"] < .65
    s.support_mute, s.support_influence = False, 1
    assert settle(rig)["residual"] < .001
    override = s.support_intervals.add()
    override.foot, override.start, override.end, override.contact = 'SECOND', 26.5, 28, 'AIR'
    assert settle(rig)["contacts"] == ('AIR', 'AIR') and helper.location.length < 1e-6
    scene.frame_set(40)
    assert settle(rig)["contacts"] == ('SOLE', 'SOLE')
    assert helper.location.length < .001
    # Roll onto the toe, then release the heel and place both patches again.
    foot.rotation_quaternion = Quaternion((1, 0, 0), -.3)
    foot.location.z += .035
    assert settle(rig)["contacts"][0] == 'TOE'
    foot.rotation_quaternion = Quaternion()
    foot.location.z -= .035
    assert settle(rig)["contacts"][0] == 'SOLE'
    assert bpy.ops.pose.armature_live_balance() == {'FINISHED'}
    assert not s.balance_offset and not hip.constraints
    print("PASS safe lean, single support, independent plant, influence, mute, no support, toe pivot and replant")


def step():
    from time import perf_counter

    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig, names = DEMO["create_step"]()
    s = rig.armature_preview
    scene = bpy.context.scene
    s.start, s.end, s.balance_lead = 0, 54, 10
    hip = rig.pose.bones[names["pelvis"]]
    stationary = rig.pose.bones[names["foot_r"]]
    anchor = stationary.head.copy()
    source = rig.animation_data.action

    # A safe lean and the end of a cancelled motion should need no correction.
    assert bpy.ops.pose.armature_live_balance() == {'FINISHED'}
    initial = hip.location.copy()
    hip.location.x += .07
    assert settle(rig)["residual"] < 1e-6 and s.balance_offset.location.length < 1e-6
    hip.location = initial
    scene.frame_set(27)
    begin = perf_counter()
    live = settle(rig)
    settle_ms = (perf_counter() - begin) * 1000
    hip_live = hip.head.copy()
    assert live["contacts"] == ('AIR', 'SOLE') and live["residual"] < .001
    scene.frame_set(0)
    settle(rig)
    assert s.balance_offset.location.length < .001
    assert bpy.ops.pose.armature_live_balance() == {'FINISHED'}
    assert not s.balance_offset and not hip.constraints

    scene.frame_set(12, subframe=.5)
    begin = perf_counter()
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    build_ms = (perf_counter() - begin) * 1000
    assert scene.frame_current_final == 12.5 and rig.animation_data.action == s.result
    assert source == s.source and "gu_step_guide" not in source
    offsets = []
    worst_plant = worst_balance = 0
    for frame in range(55):
        scene.frame_set(frame)
        guide = balance.support_guide(rig)
        assert guide and guide["contacts"][1] == 'SOLE'
        worst_plant = max(worst_plant, (anchor - stationary.head).length)
        if guide["contacts"][0] == 'SOLE':
            sole = rig.pose.bones[names["foot_l"]]
            ankle = rig.pose.bones[s.balance_lift]
            worst_plant = max(worst_plant, (sole.head - ankle.head).length)
        if frame == 27:
            assert guide["contacts"] == ('AIR', 'SOLE')
            assert (hip_live - hip.head).length < .001, (hip_live, hip.head)
        worst_balance = max(worst_balance, guide["residual"])
        offsets.append(hip.location.x)
    assert worst_plant < .001 and worst_balance < .001, (worst_plant, worst_balance)
    assert abs(offsets[0]) < 1e-6 and abs(offsets[-1]) < 1e-6
    assert offsets[27] < offsets[16] < -.04 and offsets[27] < offsets[40] < -.01
    assert max(abs(x - y) for x, y in zip(offsets, offsets[1:])) < .03
    print(f"PASS anticipated weight transfer, planted error {1000 * worst_plant:.3f} mm, "
          f"residual {1000 * worst_balance:.3f} mm, live settle {settle_ms:.1f} ms, "
          f"55-frame preview {build_ms:.1f} ms")

    # When a second foot lifts, no stand correction may be left in the air.
    assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
    assert not balance.support_guide(rig) and rig.animation_data.action == source
    right = rig.pose.bones[s.balance_pin]
    for frame, z in ((18, 0), (27, .16), (36, 0)):
        DEMO["place"](right, frame, (0, 0, z))
    scene.frame_set(27)
    authored = hip.location.copy()
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    info = balance.support_guide(rig)
    assert info["contacts"] == ('AIR', 'AIR') and info["target"] is None
    assert (hip.location - authored).length < 1e-6
    assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
    assert not hip.constraints and not s.balance_offset
    print("PASS both feet airborne suspends support, restore original after hop")


if __name__ == "__main__":
    geometry()
    stance()
    step()
