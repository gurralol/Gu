# SPDX-License-Identifier: GPL-2.0-or-later
"""Single-layer walk baseline for Action layers. Run in a factory-startup background session."""

from pathlib import Path
import tempfile
import unittest

import bpy


# Action frame, forward travel, hip height, left/right stride blend, shoe lift.
# Literal intermediate samples keep the oracle independent of F-Curve evaluation.
KEYS = (
    (1, 0, 0, 0, 0),
    (4, .3, .06, .5, .04),
    (7, .6, 0, 1, 0),
    (10, .9, .06, .5, .04),
    (13, 1.2, 0, 0, 0),
)
SUBFRAMES = (
    (1.75, .075, .015, .125, .01),
    (5.5, .45, .03, .75, .02),
    (9.25, .825, .045, .625, .03),
    (12.25, 1.125, .015, .125, .01),
)


def build_walk():
    """Two foot triangles exchange leads as the root travels along X."""
    mesh = bpy.data.meshes.new("Feet")
    vertices = [(x + dx, y + dy, 0) for x, y in ((-.2, .1), (.2, -.1))
                for dx, dy in ((0, 0), (.1, 0), (0, .05))]
    mesh.from_pydata(vertices, [], [(0, 1, 2), (3, 4, 5)])
    walker = bpy.data.objects.new("Walker", mesh)
    bpy.context.collection.objects.link(walker)
    walker.shape_key_add(name="Basis")
    stride = walker.shape_key_add(name="Stride")
    for i, point in enumerate(stride.data):
        point.co.x += .4 if i < 3 else -.4
    lift = walker.modifiers.new("Lift", 'DISPLACE')
    lift.direction = 'Z'
    lift.mid_level = 0

    action = bpy.data.actions.new("Walk")
    strip = action.layers.new("Base").strips.new(type='KEYFRAME')
    for owner in (walker, mesh.shape_keys):
        slot = action.slots.new(owner.id_type, owner.name)
        strip.channelbags.new(slot)
        adt = owner.animation_data_create()
        adt.action = action
        adt.action_slot = slot

    # Go through the public keying path, including the nested modifier and KeyBlock paths.
    for frame, x, z, blend, strength in KEYS:
        walker.location = (x, 0, z)
        walker.keyframe_insert("location", index=0, frame=frame)
        walker.keyframe_insert("location", index=2, frame=frame)
        lift.strength = strength
        lift.keyframe_insert("strength", frame=frame)
        stride.value = blend
        stride.keyframe_insert("value", frame=frame)
    for bag in strip.channelbags:
        for curve in bag.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
    return walker


def push_walk_to_nla(walker):
    """Only retime the Object slot. The Key slot keeps sampling the same Action in scene time."""
    adt = walker.animation_data
    action, slot = adt.action, adt.action_slot
    adt.action = None
    track = adt.nla_tracks.new()
    strip = track.strips.new("Walk", 4, action)
    strip.action_slot = slot
    strip.scale = 2
    strip.extrapolation = 'NOTHING'


class WalkTest(unittest.TestCase):
    def check_samples(self, nla):
        walker = bpy.data.objects["Walker"]
        keys = walker.data.shape_keys
        action = keys.animation_data.action
        self.assertEqual(len(action.slots), 2)
        self.assertEqual(len(action.layers), 1)
        self.assertEqual(len(action.layers[0].strips), 1)
        obj_anim = walker.animation_data
        if nla:
            self.assertIsNone(obj_anim.action)
            obj_anim = obj_anim.nla_tracks[0].strips[0]
            self.assertEqual((obj_anim.frame_start, obj_anim.frame_end), (4, 28))
        self.assertEqual(obj_anim.action, action)
        self.assertEqual(obj_anim.action_slot, action.slots[0])
        self.assertEqual(keys.animation_data.action_slot, action.slots[1])
        strip = action.layers[0].strips[0]
        self.assertEqual([len(strip.channelbag(slot).fcurves) for slot in action.slots], [3, 1])

        for frame, x, z, blend, strength in KEYS + SUBFRAMES:
            scene_time = frame
            if nla:
                # The direct slot reaches its last key at scene frame 13 and holds after it.
                scene_time = 4 + 2 * (frame - 1)
                blend = {4: .5, 5.5: .75, 10: .5}.get(scene_time, 0)
            with self.subTest(nla=nla, time=scene_time):
                bpy.context.scene.frame_set(int(scene_time), subframe=scene_time % 1)
                graph = bpy.context.evaluated_depsgraph_get()
                obj = walker.evaluated_get(graph)
                self.assertAlmostEqual(obj.location.x, x, delta=1e-6)
                self.assertAlmostEqual(obj.location.z, z, delta=1e-6)
                self.assertAlmostEqual(obj.modifiers["Lift"].strength, strength, delta=1e-6)
                evaluated_keys = keys.evaluated_get(graph)
                self.assertAlmostEqual(evaluated_keys.key_blocks["Stride"].value, blend, delta=1e-6)
                for index, direction in ((0, 1), (3, -1)):
                    foot = obj.matrix_world @ obj.data.vertices[index].co
                    self.assertAlmostEqual(foot.x, x + direction * (.4 * blend - .2), delta=1e-6)
                    self.assertAlmostEqual(foot.z, z + strength, delta=1e-6)

    def test_walk(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        walker = build_walk()
        self.check_samples(False)
        push_walk_to_nla(walker)
        self.check_samples(True)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "Walk.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            self.check_samples(True)


if __name__ == "__main__":
    unittest.main(argv=[__file__])
