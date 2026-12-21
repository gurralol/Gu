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


def add_layer(action, name, slot, channels):
    layer = action.layers.new(name, allow_multiple=True)
    bag = layer.strips.new(type='KEYFRAME').channelbags.new(slot)
    for path, index, samples in channels:
        curve = bag.fcurves.new(data_path=path, index=index)
        for t, value in samples:
            curve.keyframe_points.insert(t, value).interpolation = 'LINEAR'
    return layer


def target(name, action=None):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    if action is None:
        action = bpy.data.actions.new(name)
        action.slots.new('OBJECT', name)
    adt = obj.animation_data_create()
    adt.action = action
    adt.action_slot = action.slots[0]
    return obj, action


class LayerTest(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.obj, self.action = target("Native")
        self.base = add_layer(self.action, "Base", self.action.slots[0], [
            ("location", 0, [(1, 1), (13, 13)]), ("location", 1, [(1, 2), (13, 2)])])
        self.upper = add_layer(self.action, "Gesture", self.action.slots[0], [
            ("location", 0, [(1, 4), (13, 28)]), ("location", 2, [(1, 5), (13, 5)])])

    def test_native_and_nla(self):
        shared, _ = target("Shared", self.action)
        push_walk_to_nla(shared)
        stacked, base = target("Stacked")
        add_layer(base, "Base", base.slots[0], [
            ("location", 0, [(1, 1), (13, 13)]), ("location", 1, [(1, 2), (13, 2)])])
        push_walk_to_nla(stacked)
        top = bpy.data.actions.new("Top")
        slot = top.slots.new('OBJECT', stacked.name)
        add_layer(top, "Top", slot, [
            ("location", 0, [(1, 4), (13, 28)]), ("location", 2, [(1, 5), (13, 5)])])
        strip = stacked.animation_data.nla_tracks.new().strips.new("Top", 4, top)
        strip.action_slot = slot
        strip.scale = 2
        for t in (4, 5.5, 10, 28):
            bpy.context.scene.frame_set(int(t), subframe=t % 1)
            self.assertEqual(tuple(shared.location), tuple(stacked.location))
            self.assertEqual(tuple(shared.location), (t, 2, 5))
            self.assertEqual(tuple(self.obj.location), (2*min(t, 13)+2, 2, 5))
        shared.select_set(True)
        bpy.context.view_layer.objects.active = shared
        area = bpy.context.screen.areas[0]
        area.type = 'NLA_EDITOR'
        with bpy.context.temp_override(area=area):
            bpy.ops.nla.select_all(action='DESELECT')
            tracks = shared.animation_data.nla_tracks
            tracks.active = tracks[0]
            tracks[0].strips[0].select = True
            self.assertEqual(bpy.ops.nla.tweakmode_enter(), {'FINISHED'})
            bpy.context.scene.frame_set(9)
            self.assertEqual(tuple(shared.location), (9, 2, 5))
            bpy.ops.nla.tweakmode_exit()


    def test_layer_state(self):
        action = self.action
        uid = self.upper.identifier
        self.assertGreater(uid, 0)
        self.upper.name = "Base"
        self.assertNotEqual(self.base.name, self.upper.name)
        self.assertEqual(self.upper.identifier, uid)
        self.upper.mute = True
        bpy.context.scene.frame_set(3)
        self.assertEqual(self.obj.location.x, 3)
        self.upper.mute = False
        self.base.solo = True
        bpy.context.scene.frame_set(4)
        self.assertEqual(self.obj.location.x, 4)
        self.base.solo = False
        self.upper.lock = True
        self.upper.influence = .25
        action.layers.move(1, 0)
        self.assertEqual(action.layers.active_index, 0)
        copy = action.copy()
        copy.layers.remove(copy.layers[0])
        self.assertEqual(copy.layers.active_index, 0)
        self.assertEqual(len(action.layers), 2)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "Layers.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            action = bpy.data.objects["Native"].animation_data.action
            self.assertEqual(action.layers[0].identifier, uid)
            self.assertTrue(action.layers[0].lock)
            self.assertEqual(action.layers[0].influence, .25)
            self.assertEqual(action.layers.active_index, 0)


    def test_blending(self):
        bpy.context.scene.frame_set(4)
        self.upper.influence = .25
        bpy.context.scene.frame_set(5)
        self.assertAlmostEqual(self.obj.location.x, 6.75)
        self.assertEqual(self.obj.location.y, 2)
        self.upper.mix_mode = 'ADD'
        self.action["_gu_layers"][self.upper.name]["reference"] = 2.
        bpy.context.scene.frame_set(5)
        self.assertAlmostEqual(self.obj.location.x, 6.5)
        self.upper.mix_mode = 'MULTIPLY'
        bpy.context.scene.frame_set(5)
        self.assertEqual(self.obj.location.x, 5)
        self.obj["amount"] = 1.
        for layer, value in ((self.base, 2), (self.upper, 3)):
            bag = layer.strips[0].channelbags[0]
            bag.fcurves.new(data_path='["amount"]', index=0).keyframe_points.insert(1, value)
            bag.fcurves.new(data_path='hide_render', index=0).keyframe_points.insert(1, value-2)
        self.obj.update_tag()
        bpy.context.scene.frame_set(6)
        self.assertEqual(self.obj["amount"], 3)
        self.upper.mix_mode = 'REPLACE'
        bpy.context.scene.frame_set(7)
        self.assertFalse(self.obj.hide_render)
        self.upper.influence = .5
        bpy.context.scene.frame_set(8)
        self.assertTrue(self.obj.hide_render)
        self.upper.influence = 0
        bpy.context.scene.frame_set(9)
        self.assertEqual(self.obj.location.x, 9)


    def test_rotations_scale(self):
        import math
        from mathutils import Quaternion
        self.obj.rotation_mode = 'QUATERNION'
        rotations = [Quaternion((0, 0, 1), math.radians(a)) for a in (170, -170)]
        for layer, rotation in zip((self.base, self.upper), rotations):
            bag = layer.strips[0].channelbags[0]
            for i, v in enumerate(rotation):
                bag.fcurves.new(data_path='rotation_quaternion', index=i).keyframe_points.insert(1, v*2)
        self.upper.influence = .5
        bpy.context.scene.frame_set(2)
        q = self.obj.rotation_quaternion
        self.assertAlmostEqual(q.magnitude, 1, places=5)
        self.assertAlmostEqual(abs(q.z), 1, places=5)
        for layer, scale in ((self.base, (-2, 0, 1)), (self.upper, (2, 1, 0))):
            for i, value in enumerate(scale):
                c = layer.strips[0].channelbags[0].fcurves.new(data_path="scale", index=i)
                c.keyframe_points.insert(0, value)
                c.keyframe_points.insert(4, value if layer == self.base else value + 2)
        self.upper.mix_mode = 'ADD'
        bpy.context.scene.frame_set(4)
        self.assertEqual(tuple(self.obj.scale), (-3, 0, 2))

    def test_parented_euler(self):
        import math
        bpy.ops.object.armature_add(enter_editmode=True)
        rig = bpy.context.object
        child = rig.data.edit_bones.new("Child")
        child.parent = rig.data.edit_bones[0]
        child.head, child.tail = (0, 0, 1), (0, 0, 2)
        bpy.ops.object.mode_set(mode='OBJECT')
        rig.pose.bones["Child"].rotation_mode = 'XYZ'
        rig.animation_data_create().action = self.action
        rig.animation_data.action_slot = self.action.slots[0]
        for layer, angle in ((self.base, 170), (self.upper, -170)):
            for i, value in enumerate((0, 0, math.radians(angle))):
                curve = layer.strips[0].channelbags[0].fcurves.new(
                    data_path='pose.bones["Child"].rotation_euler', index=i)
                curve.keyframe_points.insert(1, value)
        self.upper.influence = .5
        bpy.context.scene.frame_set(5)
        self.assertAlmostEqual(rig.pose.bones["Child"].rotation_euler.z, math.pi, places=5)


    def test_local_delta(self):
        from mathutils import Quaternion
        self.obj.rotation_mode = 'QUATERNION'
        lower = Quaternion((1, 0, 0), .7)
        rest = Quaternion((0, 1, 0), .4)
        delta = Quaternion((0, 0, 1), .8)
        for layer, first, last in ((self.base, lower, lower), (self.upper, rest, rest @ delta)):
            for i, value in enumerate(first):
                c = layer.strips[0].channelbags[0].fcurves.new(data_path='rotation_quaternion', index=i)
                c.keyframe_points.insert(0, value)
                c.keyframe_points.insert(4, last[i])
        self.upper.mix_mode = 'ADD'
        self.upper.influence = .5
        bpy.context.scene.frame_set(4)
        expected = lower @ Quaternion((0, 0, 1), .4)
        self.assertAlmostEqual(abs(expected.dot(self.obj.rotation_quaternion)), 1, places=5)


    def test_mask_and_weight(self):
        bpy.context.view_layer.objects.active = self.obj
        control = bpy.ops.anim.layer_control
        control(mode='PROPERTY', channel="location", value=.5)
        for t, v in ((1, 0), (9, 1)):
            bpy.context.scene.frame_set(t)
            control(mode='WEIGHT_KEY', value=v)
        bpy.context.scene.frame_set(5)
        self.assertAlmostEqual(self.obj.location.x, 6.75)
        self.assertEqual(self.obj.location.y, 2)
        control(mode='CLEAR_MASK')
        bpy.context.scene.frame_set(5)
        self.assertAlmostEqual(self.obj.location.x, 8.5)

    def test_wave_mask(self):
        bpy.ops.object.armature_add(enter_editmode=True)
        rig = bpy.context.object
        rig.data.edit_bones[0].name = "Leg"
        arm = rig.data.edit_bones.new("Arm")
        arm.head, arm.tail = (0, 0, 1), (1, 0, 1)
        bpy.ops.object.mode_set(mode='POSE')
        rig.animation_data_create().action = self.action
        rig.animation_data.action_slot = self.action.slots[0]
        for bone in rig.pose.bones:
            bone.select = bone.name == "Arm"
            for layer, v in ((self.base, 2), (self.upper, 6)):
                bag = layer.strips[0].channelbags[0]
                bag.fcurves.new(data_path=bone.path_from_id("location"), index=0).keyframe_points.insert(1, v)
        self.assertEqual(bpy.ops.anim.layer_control(mode='BONES', value=.75), {'FINISHED'})
        rig.pose.bones["Arm"].name = "Hand"
        bpy.context.scene.frame_set(3)
        self.assertEqual(rig.pose.bones["Leg"].location.x, 2)
        self.assertEqual(rig.pose.bones["Hand"].location.x, 5)


    def test_key_visible_pose(self):
        self.upper.influence = .25
        bpy.context.scene.frame_set(5)
        self.obj.location.x = 11
        self.assertTrue(self.obj.keyframe_insert("location", index=0))
        curve = self.upper.strips[0].channelbags[0].fcurves[0]
        self.assertEqual(curve.evaluate(5), 29)
        bpy.context.scene.frame_set(5)
        self.assertAlmostEqual(self.obj.location.x, 11)
        self.assertTrue(self.obj.keyframe_delete("location", index=0, frame=5))
        self.assertEqual(len(curve.keyframe_points), 2)
        self.upper.influence = 1
        self.action.layers.active_index = 0
        self.assertFalse(self.obj.keyframe_insert("location", index=0))
        self.action.layers.active_index = 1
        self.upper.lock = True
        self.assertFalse(self.obj.keyframe_insert("location", index=0))
        self.upper.lock = False
        self.upper.influence = 0
        self.assertFalse(self.obj.keyframe_insert("location", index=0))


    def test_new_additive_channel(self):
        bpy.context.scene.frame_set(4)
        self.upper.mix_mode = 'ADD'
        self.upper.influence = .5
        self.obj.location.y = 5
        self.assertTrue(self.obj.keyframe_insert("location", index=1))
        bpy.context.scene.frame_set(4)
        self.assertAlmostEqual(self.obj.location.y, 5)
        self.assertEqual(len(self.base.strips[0].channelbags[0].fcurves[1].keyframe_points), 2)


    def test_editors(self):
        bpy.context.view_layer.objects.active = self.obj
        edit = bpy.ops.anim.layer_edit
        areas = list(bpy.context.screen.areas)
        for area, space in zip(areas, ('DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'DOPESHEET_EDITOR')):
            area.type = space
        areas[0].spaces.active.mode = 'ACTION'
        areas[2].spaces.active.mode = 'TIMELINE'
        with bpy.context.temp_override(area=areas[0]):
            edit(operation='ADD')
            self.assertEqual(len(self.action.layers), 3)
        with bpy.context.temp_override(area=areas[1]):
            self.assertEqual(self.action.layers.active_index, 2)
            edit(operation='PREVIOUS')
        with bpy.context.temp_override(area=areas[2]):
            self.assertEqual(self.action.layers.active_index, 1)
            self.obj.location.x = 34
            self.assertTrue(self.obj.keyframe_insert("location", index=0, frame=10))
            self.assertEqual(self.upper.strips[0].channelbags[0].fcurves[0].evaluate(10), 34)
            edit(operation='DUPLICATE')
            edit(operation='DOWN')
            edit(operation='REMOVE')
            self.assertEqual(len(self.action.layers), 3)


    def test_timing(self):
        bpy.context.view_layer.objects.active = self.obj
        scene = bpy.context.scene
        timing = bpy.ops.anim.layer_timing
        timing(offset=1, speed=2, start=1, end=9)
        for t, expected in ((1.5, 4), (5.5, 20), (6.25, 7)):
            scene.frame_set(int(t), subframe=t % 1)
            self.assertAlmostEqual(self.obj.location.x, expected)
        self.obj.location.x = 11
        self.obj.keyframe_insert("location", index=0, frame=6.25)
        self.assertAlmostEqual(self.upper.strips[0].channelbags[0].fcurves[0].evaluate(2.5), 11)
        self.assertTrue(self.obj.keyframe_delete("location", index=0, frame=6.25))
        timing(offset=14, speed=-1)
        scene.frame_set(10, subframe=.5)
        self.assertAlmostEqual(self.obj.location.x, 9)
        push_walk_to_nla(self.obj)
        strip = self.obj.animation_data.nla_tracks[0].strips[0]
        strip.repeat = 2
        for t in (10, 34):
            scene.frame_set(t)
            self.assertAlmostEqual(self.obj.location.x, 22)
        strip.use_reverse = True
        strip.repeat = 1
        scene.frame_set(10)
        self.assertAlmostEqual(self.obj.location.x, 10)


    def test_reuse(self):
        bpy.context.view_layer.objects.active = self.obj
        tools = bpy.ops.anim.layer_reuse
        self.assertEqual(tools(operation='GROUP'), {'FINISHED'})
        tools(operation='TOGGLE')
        self.assertTrue(all(l.mute for l in self.action.layers))
        tools(operation='TOGGLE')
        tools(operation='EXTRACT')
        self.assertEqual(len(bpy.data.actions["Native Gesture"].layers), 1)
        tools(operation='MIRROR')
        mirror = self.action.layers[-1].strips[0].channelbags[0]
        self.assertEqual(mirror.fcurves[0].evaluate(1), -4)
        self.action.layers.remove(self.action.layers[-1])
        self.action.layers.active_index = 1
        self.obj["slide"] = 0.
        for layer, value in ((self.base, 2), (self.upper, 6)):
            layer.strips[0].channelbags[0].fcurves.new(data_path='["slide"]', index=0).keyframe_points.insert(1, value)
        bpy.ops.anim.layer_control(mode='PROPERTY', channel="slide", value=.5)
        bpy.ops.anim.layer_control(mode='PROPERTY', channel="location", value=.25)
        bpy.ops.anim.layer_timing(offset=1, speed=2)
        def poses(action):
            self.obj.animation_data.action = action
            self.obj.animation_data.action_slot = action.slots[0]
            samples = []
            for t in (1, 2.5, 5, 6.5):
                bpy.context.scene.frame_set(int(t), subframe=t%1)
                samples.append((*self.obj.location, self.obj["slide"]))
            return samples
        expected = poses(self.action)
        for op, suffix in (('BAKE', "Baked"), ('MERGE', "Merged")):
            self.assertEqual(tools(operation=op, start=1, end=7), {'FINISHED'})
            self.assertEqual(self.obj.animation_data.action, self.action)
            copy = bpy.data.actions["Native " + suffix]
            self.assertEqual(len(copy.layers), 1)
            self.assertEqual(poses(copy), expected)
            self.assertEqual(poses(self.action), expected)


class PhysicsLayerTest(unittest.TestCase):
    def test_ponytail_inputs_and_output(self):
        import runpy
        import numpy as np
        demo = runpy.run_path(str(Path(__file__).parent / "sculpt_paint" / "physical_groom_ponytail.py"))
        with tempfile.TemporaryDirectory() as directory:
            demo["build"](Path(directory) / "Shot.blend")
        scene = bpy.context.scene
        pony = bpy.data.objects["Ponytail"]
        action = pony.animation_data.action
        slot = pony.animation_data.action_slot
        base = action.layers[0].strips[0].channelbag(slot)
        grip = next(f for f in base.fcurves if "attachments" in f.data_path)
        release = add_layer(action, "Release", slot, [])
        release.strips[0].channelbag(slot).fcurves.new_from_fcurve(grip)
        for key in grip.keyframe_points:
            key.co.y = 1
        grip.update()

        # A downstream transform is a display correction. The solver receives the
        # input geometry at Strand, never the translated result from this node.
        tree = bpy.data.node_groups.new("After Strand", 'GeometryNodeTree')
        for direction in ('INPUT', 'OUTPUT'):
            tree.interface.new_socket(name="Geometry", in_out=direction, socket_type='NodeSocketGeometry')
        shift = tree.interface.new_socket(name="Shift", in_out='INPUT', socket_type='NodeSocketVector')
        node = tree.nodes.new("GeometryNodeTransform")
        source = tree.nodes.new("NodeGroupInput")
        tree.links.new(source.outputs[0], node.inputs[0])
        tree.links.new(source.outputs[1], node.inputs["Translation"])
        tree.links.new(node.outputs[0], tree.nodes.new("NodeGroupOutput").inputs[0])
        mod = pony.modifiers.new("Output", 'NODES')
        mod.node_group = tree
        path = mod.path_from_id() + ".properties.inputs." + shift.identifier + ".value"
        base.fcurves.new(data_path=path, index=2).keyframe_points.insert(1, 0)
        correction = add_layer(action, "Output only", slot, [(path, 2, [(1, 0), (30, .1)])])

        def play():
            samples = []
            for frame in range(1, 33):
                scene.frame_set(frame)
                obj = pony.evaluated_get(bpy.context.evaluated_depsgraph_get())
                if frame == 30:
                    self.assertEqual(obj.modifiers[0].attachments[0].strength, float(release.mute))
                samples.append(np.array([tuple(p.position) for p in obj.data.points]))
            return np.array(samples)

        corrected = play()
        correction.mute = True
        released = play()
        np.testing.assert_allclose(corrected[-1] - released[-1], np.tile(
            (0., 0., .1), (len(pony.data.points), 1)), atol=1e-5)
        release.mute = True
        self.assertTrue(scene.physics_groups[0].point_cache.is_outdated)
        held = play()
        self.assertGreater(np.max(abs(released[-1] - held[-1])), .001)
        release.mute = False
        np.testing.assert_allclose(play(), released, atol=1e-5)


    def test_geometry_takes(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ctx = bpy.context
        scene = ctx.scene
        scene.physics_frame_end = 8
        data = bpy.data.hair_curves.new("Guide")
        data.add_curves([8])
        for i, point in enumerate(data.points):
            point.position = (i * .03, 0, 0)
        obj = bpy.data.objects.new("Hair", data)
        scene.collection.objects.link(obj)
        ctx.view_layer.objects.active = obj
        obj.modifiers.new("Hair", 'STRAND').bending_compliance = 100000
        take = bpy.ops.anim.layer_take
        group = scene.physics_groups[0]

        def tip():
            scene.frame_set(6)
            return obj.evaluated_get(ctx.evaluated_depsgraph_get()).data.points[-1].position.z

        take(operation='CAPTURE', name="Fall")
        down = tip()
        scene.gravity.z = 9.81
        take(operation='CAPTURE', name="Rise")
        up = tip()
        self.assertGreater(up - down, .001)
        for name, height in (("Fall", down), ("Rise", up)):
            take(operation='SWITCH', name=name)
            self.assertAlmostEqual(tip(), height, places=5)
        take(operation='LIVE')
        self.assertFalse(group.point_cache.is_baked)
        scene.gravity.z = 0
        for frame in range(1, 6):
            scene.frame_set(frame)
        self.assertAlmostEqual(tip(), 0, places=5)
        data.add_curves([3])
        with self.assertRaisesRegex(RuntimeError, "topology"):
            take(operation='SWITCH', name="Fall")
        self.assertFalse(group.point_cache.is_baked)

    def test_key_take(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.object.armature_add()
        obj = bpy.context.object
        bpy.context.scene.frame_end = 3
        bone = obj.pose.bones[0]
        for frame in (1, 3):
            bone.location.x = frame
            bone.keyframe_insert("location", frame=frame)
            obj["load"] = float(frame)
            obj.keyframe_insert('["load"]', frame=frame)
        original = obj.animation_data.action
        bpy.ops.anim.layer_take(operation='KEYS', name="Pose")
        self.assertEqual(original, obj.animation_data.action)
        action = bpy.data.actions["Pose"]
        curves = action.layers[0].strips[0].channelbag(action.slots[0]).fcurves
        for path in (bone.path_from_id("location"), '["load"]'):
            curve = next(c for c in curves if c.data_path == path and c.array_index == 0)
            self.assertAlmostEqual(curve.evaluate(2), 2)
            self.assertEqual(len(curve.keyframe_points), 3)

    def test_cloth_connectivity(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ctx = bpy.context
        ctx.scene.physics_frame_end = 3
        mesh = bpy.data.meshes.new("Cloth")
        points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        mesh.from_pydata(points, [], [(0, 1, 2), (0, 2, 3)])
        obj = bpy.data.objects.new("Cloth", mesh)
        ctx.scene.collection.objects.link(obj)
        ctx.view_layer.objects.active = obj
        obj.modifiers.new("Sheet", 'CLOTH')
        take = bpy.ops.anim.layer_take
        take(operation='CAPTURE', name="Sheet")
        take(operation='LIVE')
        mesh.clear_geometry()
        mesh.from_pydata(points, [], [(0, 1, 3), (1, 2, 3)])
        with self.assertRaisesRegex(RuntimeError, "topology"):
            take(operation='SWITCH', name="Sheet")

if __name__ == "__main__":
    unittest.main(argv=[__file__])
