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


if __name__ == "__main__":
    geometry()
    stance()
