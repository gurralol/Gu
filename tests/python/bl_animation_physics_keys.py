# SPDX-FileCopyrightText: 2027 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later
"""blender --background --factory-startup --python tests/python/bl_animation_physics_keys.py"""

import os
import sys
import tempfile
import unittest

import bpy
import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import physics_keys_scene as scenes
from armature_balance import segment_weights

KEYED = {"Hop": (1, 11, 16, 26, 31, 43), "Step": (1, 23, 49)}


class Motion:
    def __init__(self, rig, start=1, end=60):
        bones = rig.pose.bones
        values = rig.pose_matrices_over_time(
            bpy.context.scene, bpy.context.view_layer, start, end)
        m = np.array(values).reshape(end - start + 1, len(bones), 4, 4).transpose(0, 1, 3, 2)
        m[:, :, :3, 3] -= np.array(rig.location)
        self.start, self.matrices = start, m
        self.head = {b.name: m[:, i, :3, 3] for i, b in enumerate(bones)}
        self.center = sum(
            (m[:, bones.find(name), :3, 3] + m[:, bones.find(name), :3, 1] * bones[name].length / 2)
            * weight for name, weight in segment_weights(rig).items())


class PhysicsKeysTest(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings()
        self.rigs = scenes.build()

    def curves(self, rig, bone="hips"):
        return scenes.location_curves(rig, bone)

    def assert_near(self, a, b, tolerance, message=""):
        self.assertLess(np.abs(np.asarray(a) - np.asarray(b)).max(), tolerance, message)

    def assert_falls(self, motion, takeoff, landing):
        """The center of mass follows gravity and keeps its speed over the ground."""
        part = motion.center[takeoff - motion.start:landing - motion.start + 1]
        speed_up = np.diff(part, 2, axis=0) * 24**2
        self.assert_near(speed_up[:, 2], -9.81, 0.35)
        self.assert_near(speed_up[:, :2], 0, 0.35)

    def test_poses_stay(self):
        for move, frames in KEYED.items():
            plain = Motion(self.rigs[move + " keys only"])
            physics = Motion(self.rigs[move + " with physics"])
            frames = np.array(frames) - 1
            self.assert_near(plain.matrices[frames], physics.matrices[frames], 1e-3, move)
            self.assertGreater(np.abs(plain.center - physics.center).max(), 0.02)

    def test_feet_stay_on_the_ground(self):
        for move, planted in (
                ("Hop", {"L": ((1, 16), (26, 60)), "R": ((1, 16), (26, 60))}),
                ("Step", {"L": ((1, 11), (23, 60)), "R": ((1, 29), (41, 60))})):
            motion = Motion(self.rigs[move + " with physics"])
            for side, ranges in planted.items():
                for a, b in ranges:
                    foot = motion.head["foot_body." + side][a - 1:b]
                    self.assert_near(foot, foot[0], 2e-3, (move, side, a, b))

    def test_hop_falls(self):
        self.assert_falls(Motion(self.rigs["Hop with physics"]), 16, 26)

    def test_step_keeps_balance(self):
        """The body leans on the standing foot before it tips over to the other."""
        plain = Motion(self.rigs["Step keys only"]).center[:, 0]
        physics = Motion(self.rigs["Step with physics"]).center[:, 0]
        self.assertLess(physics[13], plain[13] - 0.03)

    def test_retime(self):
        rig = self.rigs["Hop with physics"]
        before = Motion(rig)
        for fc in rig.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
            for key in reversed(fc.keyframe_points):
                if key.co.x >= 21:
                    key.co_ui.x += 2 if key.co.x == 21 else 4
            fc.update()
        bpy.context.view_layer.update()
        motion = Motion(rig)
        self.assert_falls(motion, 16, 30)
        # Longer in the air means higher.
        self.assertGreater(motion.center[:, 2].max(), before.center[:, 2].max() + 0.1)

    def test_interpolation_does_not_matter(self):
        """Elastic and the like on a Physics key once threw the body around."""
        for move in ("Hop", "Step"):
            rig = self.rigs[move + " with physics"]
            before = Motion(rig)
            bag = rig.animation_data.action.layers[0].strips[0].channelbags[0]
            path = rig.pose.bones["hips"].path_from_id() + "."
            hips = [fc for fc in bag.fcurves if fc.data_path.startswith(path)]
            for interpolation in (
                    'ELASTIC', 'BOUNCE', 'BACK', 'EXPO', 'SINE', 'LINEAR', 'CONSTANT'):
                for fc in hips:
                    for key in fc.keyframe_points[:-1]:
                        key.interpolation = interpolation
                bpy.context.view_layer.update()
                after = Motion(rig)
                # The smooth path in between is sampled once per frame.
                self.assert_near(before.matrices, after.matrices, 0.01, (move, interpolation))
        # No strength keeps the animated curve, also this one.
        scenes.make_physics(rig, 0.0)
        self.assertGreater(np.abs(before.head["hips"] - Motion(rig).head["hips"]).max(), 0.05)

    def test_no_sudden_jumps(self):
        """Other timings move the body smoothly, without a frame that sticks out."""
        rig = self.rigs["Hop with physics"]
        bag = rig.animation_data.action.layers[0].strips[0].channelbags[0]
        keyed = {fc: [tuple(key.co) for key in fc.keyframe_points] for fc in bag.fcurves}
        frames = (1, 11, 16, 21, 26, 31, 43)
        for timing in (
                (1, 11, 16, 26, 36, 41, 43), (1, 11, 16, 26, 36, 41, 53), (1, 6, 9, 13, 17, 20, 26),
                (1, 21, 28, 33, 38, 47, 70), (1, 11, 16, 19, 30, 35, 47), (1, 11, 16, 27, 30, 35, 47),
                (1, 11, 16.4, 21.3, 26.6, 31.5, 43.2)):
            new = dict(zip(frames, timing))
            for fc in bag.fcurves:
                for key, (frame, _value) in zip(fc.keyframe_points, keyed[fc]):
                    key.co_ui.x = new[round(frame)]
                fc.update()
            bpy.context.view_layer.update()
            motion = Motion(rig, 1, 80)
            self.assert_falls(motion, round(timing[2]), round(timing[4]))
            for name in ("hips", "foot.L", "foot.R"):
                path = motion.head[name]
                # How far each frame is from the middle of the frames around it.
                off = np.linalg.norm(path[1:-1] - (path[2:] + path[:-2]) / 2, axis=1)
                keys = [round(t) - 2 for t in timing]
                calm = np.ones(len(off), bool)
                for key in keys:
                    calm[max(key - 1, 0):key + 2] = False
                self.assertLess(off[calm].max(), 0.06, (timing, name, int(off.argmax()) + 2))

    def test_strength(self):
        rig, plain = self.rigs["Hop with physics"], Motion(self.rigs["Hop keys only"])
        full = Motion(rig)
        for strength in (0.5, 0.0):
            scenes.make_physics(rig, strength)
            motion = Motion(rig)
            expected = plain.head["hips"] * (1 - strength) + full.head["hips"] * strength
            self.assert_near(motion.head["hips"], expected, 2e-3)

    def test_key_in_between(self):
        """Keying what is shown does not change the motion."""
        rig = self.rigs["Hop with physics"]
        before = Motion(rig)
        for frame in (21, 28):
            bpy.context.scene.frame_set(frame)
            for bone in ("hips", "foot.L", "foot.R"):
                rig.pose.bones[bone].keyframe_insert("location", frame=frame)
            self.assertEqual({key.type for fc in self.curves(rig) for key in fc.keyframe_points
                              if key.co.x == frame}, {'PHYSICS'})
            bpy.context.view_layer.update()
        self.assert_near(before.head["hips"], Motion(rig).head["hips"], 0.035)

    def test_unkeyed_pose_is_kept(self):
        rig = self.rigs["Hop with physics"]
        bpy.context.scene.frame_set(11)
        rig.pose.bones["head"].rotation_euler.x = 0.7
        for fc in self.curves(rig):
            fc.keyframe_points[-1].co_ui.x += 3
        # As the editors tag changed keys.
        import physics_keys
        physics_keys.solve(rig, bpy.context.scene, bpy.context.view_layer)
        self.assertAlmostEqual(rig.pose.bones["head"].rotation_euler.x, 0.7, 5)

    def test_back_to_normal_keys(self):
        rig, plain = self.rigs["Hop with physics"], Motion(self.rigs["Hop keys only"])
        for fc in self.curves(rig):
            self.assertTrue(fc.has_physics_offsets)
            for key in fc.keyframe_points:
                key.type = 'KEYFRAME'
        bpy.context.view_layer.update()
        action = rig.animation_data.action
        self.assertEqual(action.physics_keys_hash(), 0)
        self.assertFalse(any(fc.has_physics_offsets for fc in self.curves(rig)))
        self.assert_near(Motion(rig).matrices, plain.matrices, 1e-5)
        self.assertEqual(self.rigs["Hop keys only"].animation_data.action.physics_keys_hash(), 0)

    def test_physics_on_everything(self):
        """Pressing R with the whole column selected gives the same result."""
        rig = self.rigs["Hop with physics"]
        before = Motion(rig)
        for fc in rig.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
            for key in fc.keyframe_points[:-1]:
                key.type = 'PHYSICS'
        bpy.context.view_layer.update()
        self.assert_near(before.matrices, Motion(rig).matrices, 1e-4)

    def test_copy_save_and_load(self):
        rig = self.rigs["Step with physics"]
        before = Motion(rig)
        rig.animation_data.action = rig.animation_data.action.copy()
        self.assert_near(before.matrices, Motion(rig).matrices, 1e-6)
        # A result from another version is calculated again when opening the file.
        self.curves(rig)[0].physics_offsets_set(1, [1.0] * 40, update_pose=False)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "keys.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path)
            rig = bpy.data.objects["Step with physics"]
            self.assertTrue(all(fc.has_physics_offsets for fc in self.curves(rig)))
            self.assertEqual(self.curves(rig)[0].keyframe_points[0].physics_strength, 1)
            self.assert_near(before.matrices, Motion(rig).matrices, 1e-6)
            bpy.ops.wm.read_factory_settings()


if __name__ == "__main__":
    unittest.main(argv=[__file__, *(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])])
