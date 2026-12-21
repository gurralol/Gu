# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a layered walk and compare two reopened files. Pass -- DIRECTORY to keep them."""
from pathlib import Path
import statistics
import sys
import tempfile
import time

import bpy
import numpy as np
from bl_operators.animation_layers import bake_copy, new_layer


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    scene = ctx.scene
    scene.frame_end = 25
    bpy.ops.object.armature_add(enter_editmode=True)
    rig = ctx.object
    rig.name = "Walker"
    bones = rig.data.edit_bones
    chest = bones[0]
    chest.name = "Chest"
    chest.head, chest.tail = (0, 0, 1), (0, 0, 1.8)
    for side, sign in (('L', 1), ('R', -1)):
        leg = bones.new("Leg." + side)
        leg.head, leg.tail = (.14 * sign, 0, 1), (.14 * sign, 0, 0)
        arm = bones.new("Arm." + side)
        arm.head, arm.tail = (.18 * sign, 0, 1.75), (.61 * sign, 0, 1.34)
        arm.parent = chest
    bpy.ops.object.mode_set(mode='POSE')
    for bone in rig.pose.bones:
        bone.rotation_mode = 'XYZ'
        bone.select = bone.name == "Arm.L"
    action = bpy.data.actions.new("Walk and wave")
    rig.animation_data_create().action = action
    slot = action.slots.new('OBJECT', rig.name)
    rig.animation_data.action_slot = slot

    def track(layer, path, axis, values):
        bag = layer.strips[0].channelbag(slot)
        curve = bag.fcurves.new(data_path=path, index=axis)
        for i, value in enumerate(values):
            point = curve.keyframe_points.insert(1 + i * 24 / (len(values)-1), value)
            point.interpolation = 'LINEAR'

    def rotate(layer, name, axis, angles):
        for i in range(3):
            track(layer, rig.pose.bones[name].path_from_id("rotation_euler"), i,
                  angles if i == axis else (0, 0))

    base = new_layer(action, "Walk")
    track(base, "location", 1, (1, -1))
    track(base, "location", 2, (0, .06, 0, .06, 0))
    for side, sign in (('L', 1), ('R', -1)):
        rotate(base, "Leg." + side, 0, (.4*sign, -.4*sign, .4*sign))
        rotate(base, "Arm." + side, 0, (-.21*sign, .21*sign, -.21*sign))
    rotate(base, "Chest", 0, (0, 0))
    breath = new_layer(action, "Breathing")
    breath.mix_mode = 'ADD'
    rotate(breath, "Chest", 0, (0, .12, 0))
    scene.frame_set(1)
    bpy.ops.anim.layer_control(mode='REFERENCE')
    wave = new_layer(action, "Wave")
    rotate(wave, "Arm.L", 2, (0, 1.55, 1.1, 1.55, 0))
    rotate(wave, "Leg.L", 0, (1, 1))  # Deliberately excluded by the arm mask.
    assert bpy.ops.anim.layer_control(mode='BONES') == {'FINISHED'}
    bpy.ops.anim.layer_timing(offset=2, speed=1.2)
    fix = new_layer(action, "Foot clearance")
    fix.mix_mode = 'ADD'
    track(fix, "location", 2, (0, .03, 0, .03, 0))
    action.layers.active_index = 2
    bpy.ops.object.mode_set(mode='OBJECT')
    scene.frame_set(7)
    for area in ctx.screen.areas:
        if area.type == 'DOPESHEET_EDITOR':
            area.spaces.active.mode = 'ACTION'
            area.spaces.active.show_region_ui = True


def playback():
    scene = bpy.context.scene
    samples = []
    for tick in range(4, 101):
        scene.frame_set(tick // 4, subframe=(tick % 4) / 4)
        rig = bpy.data.objects["Walker"].evaluated_get(bpy.context.evaluated_depsgraph_get())
        samples.append([np.array(rig.matrix_world @ b.matrix) for b in rig.pose.bones])
    return np.array(samples)


def verify(directory):
    build()
    editable = str(directory / "Walk-Layers.blend")
    baked = str(directory / "Walk-Flattened.blend")
    bpy.ops.wm.save_as_mainfile(filepath=editable)
    expected = playback()
    bpy.ops.wm.open_mainfile(filepath=editable)
    ctx = bpy.context
    rig = bpy.data.objects["Walker"]
    adt = rig.animation_data
    action = adt.action
    assert action.layers[action.layers.active_index].name == "Wave"
    np.testing.assert_allclose(playback(), expected, atol=1e-6)
    ctx.scene.frame_set(13)
    assert abs(rig.pose.bones["Leg.L"].rotation_euler.x + .4) < 1e-5
    assert abs(rig.pose.bones["Arm.L"].rotation_euler.z) > .9
    arm_angle = rig.pose.bones["Arm.L"].rotation_euler.z
    bpy.ops.anim.layer_timing(offset=10, speed=1)
    ctx.scene.frame_set(13)
    assert abs(rig.pose.bones["Arm.L"].rotation_euler.z - arm_angle) > .3
    assert abs(rig.pose.bones["Leg.L"].rotation_euler.x + .4) < 1e-5
    bpy.ops.anim.layer_timing(offset=2, speed=1.2)
    action.layers["Breathing"].mute = True
    ctx.scene.frame_set(13)
    assert abs(rig.pose.bones["Chest"].rotation_euler.x) < 1e-6
    action.layers["Breathing"].mute = False
    ctx.scene.frame_set(13)
    assert abs(rig.pose.bones["Chest"].rotation_euler.x - .12) < 1e-5
    flat = bake_copy(ctx, action, 1, 25, samples=4)
    adt.action = flat
    adt.action_slot = flat.slots[0]
    ctx.scene.frame_set(7)
    bpy.ops.wm.save_as_mainfile(filepath=baked)
    bpy.ops.wm.open_mainfile(filepath=baked)
    assert len(bpy.data.objects["Walker"].animation_data.action.layers) == 1
    actual = playback()
    print("Maximum world matrix error", np.max(abs(actual - expected)))
    np.testing.assert_allclose(actual, expected, atol=1e-5)


def benchmark():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    obj = bpy.data.objects.new("Benchmark", None)
    ctx.collection.objects.link(obj)
    action = bpy.data.actions.new("Benchmark")
    obj.animation_data_create().action = action
    slot = action.slots.new('OBJECT', obj.name)
    obj.animation_data.action_slot = slot
    for count in (1, 8, 32):
        while len(action.layers) < count:
            layer = new_layer(action, "Motion")
            layer.influence = .5 if len(action.layers) > 1 else 1
            bag = layer.strips[0].channelbag(slot)
            for i in range(3):
                curve = bag.fcurves.new(data_path="location", index=i)
                curve.keyframe_points.insert(1, 0)
                curve.keyframe_points.insert(25, len(action.layers))
        times = []
        for i in range(550):
            start = time.perf_counter_ns()
            ctx.scene.frame_set(1 + i % 25)
            if i >= 50:
                times.append((time.perf_counter_ns() - start) / 1000)
        assert obj.location.x >= max(1, count - 1)
        print("%d layers median %.2f us p95 %.2f us" %
              (count, statistics.median(times), np.percentile(times, 95)))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        verify(Path(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else temp))
    benchmark()
