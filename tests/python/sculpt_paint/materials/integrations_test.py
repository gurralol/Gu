# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory Blender regression suite for cross-tool material inputs."""
from pathlib import Path
import sys
import unittest

import bpy
import numpy as np

from bl_operators import material_integrations as live

sys.path.insert(0, str(Path(__file__).parent))
from surface_tools_test import setup, alpha


class Sculpt(unittest.TestCase):
    def test_partial(self):
        obj = setup()
        mesh = obj.data
        opt = bpy.context.scene.material_input
        self.assertEqual(bpy.ops.material.input_layer(), {'CANCELLED'})
        attr = mesh.attributes.new('.sculpt_mask', 'FLOAT', 'POINT')
        layer = live.add(obj, live.options(opt))
        self.assertEqual(alpha(obj).max(), 0.)
        attr.data[0].value = 1.
        count = live.refresh(layer)
        self.assertGreater(count, 1000)
        self.assertLess(count, 4096)
        np.testing.assert_array_equal(alpha(obj)[:, 16:], 0.)
        partial = alpha(obj)
        live.refresh(layer, force=True)
        np.testing.assert_array_equal(partial, alpha(obj))
        self.assertEqual(live.refresh(layer), 0)
        for i in range(10):
            attr.data[1].value = i/10.
            live.schedule(obj)
        self.assertEqual(len(live._pending), 1)
        live.flush()
        self.assertGreater(alpha(obj)[0, 15], .8)
        self.assertEqual(live.refresh(layer), 0)
        self.assertEqual(bpy.ops.material.input_layer(action='FREEZE'), {'FINISHED'})
        self.assertFalse(layer.get('gu_input'))
        self.assertFalse(layer.coverage.get('_gu_paint_lock'))

    def test_wrinkles(self):
        obj = setup()
        obj.data['_bp_sculpt_layers'] = dict(basis=live.read(obj.data.vertices, 'co', 3).ravel().tolist())
        obj.data.vertices[2].co.z = -.04
        obj.data.update()
        before = live.read(obj.data.vertices, 'co', 3)
        opt = bpy.context.scene.material_input
        opt.kind = 'WRINKLE'
        layer = live.add(obj, live.options(opt))
        self.assertGreater(alpha(obj).max(), .6)
        np.testing.assert_array_equal(before, live.read(obj.data.vertices, 'co', 3))
        obj.data.vertices[2].co.z = .04
        obj.data.update()
        bpy.context.view_layer.update()
        live.flush()
        self.assertEqual(alpha(obj).max(), 0.)
        del obj.data['_bp_sculpt_layers']
        live.schedule(obj)
        live.flush()
        self.assertIn("matching", live._errors[layer.id_data.session_uid, layer.uid])


class Shared(unittest.TestCase):
    def test_share(self):
        obj = setup()
        obj.scale = (1.7, .8, 2.)
        obj.rotation_euler.z = .4
        bpy.context.view_layer.update()
        baseline = live.read(obj.data.vertices, 'co', 3)
        opt = bpy.context.scene.material_pattern_link
        opt.size, opt.seed, opt.relief = .26, 13, .04
        bpy.ops.ed.undo_push(message="Before")
        bpy.ops.object.mode_set(mode='SCULPT')
        self.assertEqual(bpy.ops.material.shared_pattern(), {'FINISHED'})
        layer = obj.active_material.paint_stack.active
        asset = layer.pattern_asset
        sculpt = obj.data['_bp_sculpt_layers']
        native = sculpt['layer_%d' % sculpt['active']]
        self.assertEqual(native['gu_pattern_asset'], asset)
        self.assertAlmostEqual(layer.pattern.size, native['size'])
        expected = np.array([asset.evaluate(co)[3] for co in baseline])
        current = live.read(obj.data.vertices, 'co', 3)
        np.testing.assert_allclose(current[:, 2], expected*opt.relief, atol=1e-5)
        opt.sculpt_scale = .75
        opt.paint_scale = 1.4
        opt.seed = 9
        self.assertEqual(bpy.ops.material.shared_pattern(action='UPDATE'), {'FINISHED'})
        self.assertAlmostEqual(layer.pattern.size, opt.size*1.4)
        self.assertFalse(np.array_equal(current, live.read(obj.data.vertices, 'co', 3)))
        self.assertEqual(bpy.ops.material.shared_pattern(action='DETACH'), {'FINISHED'})
        opt.seed = 29
        self.assertEqual(bpy.ops.material.shared_pattern(action='UPDATE'), {'FINISHED'})
        self.assertEqual(layer.pattern.seed, 9)
        self.assertEqual(obj.data['_bp_sculpt_layers']['layer_1']['seed'], 29)
        bpy.ops.object.mode_set(mode='OBJECT')


def sewn(obj):
    from bl_operators import garment, garment_finish
    from types import SimpleNamespace
    import json
    xy = [(x, y, 0.) for y in range(3) for x in range(2)]
    faces = [(0, 1, 3, 2), (2, 3, 5, 4)]
    pieces = [garment.new_mesh(bpy.context, name, xy, [], faces) for name in ("Front", "Back")]
    for panel in pieces:
        panel.hide_viewport = panel.hide_render = True
    seam = SimpleNamespace(first=pieces[0], second=pieces[1], name="Join",
                           runs=json.dumps([[1, 3, 5], [0, 2, 4]]), topology=garment.seam_key(*pieces))
    settings = SimpleNamespace(seams=[seam], patterns=[SimpleNamespace(obj=p) for p in pieces], stitching=True)
    mat = obj.active_material
    mesh = bpy.data.meshes.new("Tailoring")
    mesh.from_pydata(xy+[(x+1.01, y, z) for x, y, z in xy], [(1, 6), (3, 8), (5, 10)],
                     faces+[tuple(i+6 for i in f) for f in faces])
    mesh.materials.append(mat)
    obj.data = mesh
    obj['_panel_offsets'] = [0, 6]
    obj['_fitting_topology'] = repr(garment.topology(obj))
    garment_finish.apply_uv(obj, {'uv': [((x+i)*.5, y*.5) for i in range(2) for x, y, z in xy]})
    garment_finish.mark_edges(settings, obj)
    mat.paint_stack.uv_map = 'Pattern'
    bpy.context.view_layer.update()


class Garment(unittest.TestCase):
    def test_paired(self):
        obj = setup()
        sewn(obj)
        opt = bpy.context.scene.material_input
        opt.trim_width = .22
        opt.pitch = .25
        for kind in ('SEAM', 'STITCH', 'PANEL', 'GRAIN'):
            opt.kind = kind
            live.add(obj, live.options(opt))
            mask = alpha(obj)
            if kind in {'SEAM', 'STITCH'}:
                np.testing.assert_array_equal(mask[:, 31], mask[:, 32])
                self.assertGreater(mask.max(), .8)
                self.assertEqual(mask[:, 0].max(), 0.)
                if kind == 'STITCH':
                    self.assertLess(mask[:, 31].min(), .05)
            if kind == 'PANEL':
                self.assertEqual(mask[:, :32].min(), 1.)
                self.assertEqual(mask[:, 32:].max(), 0.)
            if kind == 'GRAIN':
                self.assertGreater(mask[20].std(), .25)
                self.assertEqual(mask[:, 0].std(), 0.)
        obj.data.attributes.remove(obj.data.attributes["garment_seam"])
        opt.kind = 'STITCH'
        with self.assertRaisesRegex(ValueError, "Refit"):
            live.add(obj, live.options(opt))
        obj['_fitting_topology'] = 'mismatched'
        with self.assertRaisesRegex(ValueError, "topology"):
            live.add(obj, live.options(opt))


class RecordedWear(unittest.TestCase):
    def test_records(self):
        from tempfile import TemporaryDirectory
        from bl_operators import material_wear_inputs as wear, paint_export
        obj = setup()
        scene = bpy.context.scene
        opt = scene.material_input
        opt.kind, opt.first, opt.last = 'CONTACT', 1, 3
        self.assertEqual(bpy.ops.material.record_wear(), {'CANCELLED'})
        attr = obj.data.attributes.new('contact', 'FLOAT', 'POINT')
        count = len(obj.data.vertices)
        attr.data.foreach_set('value', np.full(count, .3, np.float32))
        obj.data.update()
        bpy.context.view_layer.update()
        self.assertEqual(bpy.ops.material.record_wear(), {'FINISHED'})
        wear.record(obj, 'CONTACT', 3, [.9]*count)
        with self.assertRaisesRegex(ValueError, 'frame 2'):
            live.add(obj, live.options(opt))
        wear.record(obj, 'CONTACT', 2, [.6]*count)
        live.add(obj, live.options(opt))
        np.testing.assert_allclose(alpha(obj), .6, atol=1e-5)
        for k, expected in (('STRAIN', .6), ('SLIDING', .9)):
            opt.kind = k
            for f, sample in enumerate((.1, .2, .6), 1):
                wear.record(obj, k, f, [sample*(-1 if k == 'STRAIN' else 1)]*count)
            live.add(obj, live.options(opt))
            np.testing.assert_allclose(alpha(obj), expected, atol=.5001/255)
        with self.assertRaisesRegex(ValueError, "finite"):
            wear.record(obj, 'STRAIN', 2, [float('nan')]*count)
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            wear.record(obj, 'CONTACT', 2, [-1]*count)
        opt.follow = True
        opt.first = 4
        with self.assertRaisesRegex(ValueError, "Start"):
            live.add(obj, live.options(opt))
        opt.first = 1
        layer = live.add(obj, live.options(opt))
        frames = []

        def observe(scene, _graph=None):
            frames.append(scene.frame_current)

        bpy.app.handlers.frame_change_pre.append(observe)
        try:
            for frame, expected in ((2, .3), (0, 0.), (4, .9), (1, .1), (3, .9), (2, .3)):
                scene.frame_set(frame)
                np.testing.assert_allclose(alpha(obj), expected, atol=.5001/255)
            with TemporaryDirectory() as folder:
                self.assertTrue(any(paint_export.export_maps(obj.active_material, folder).iterdir()))
            self.assertEqual(frames, [2, 0, 4, 1, 3, 2])
            self.assertEqual(live.refresh(layer), 0)
        finally:
            bpy.app.handlers.frame_change_pre.remove(observe)
        obj['_gu_wear']['topology'] = 'mismatched'
        with self.assertRaisesRegex(ValueError, 'topology'):
            live.refresh(layer)


def pose_keys(obj, local=False):
    obj.shape_key_add(name="Rest")
    key = obj.shape_key_add(name="Fold and extend")
    for point in key.data:
        co = point.co
        if local:
            co.x -= .052*np.sin(10.*co.x+co.y)*np.exp(-1.6*co.x**2-.9*co.y**2)
        else:
            co.x *= .7
            co.y *= 1.2
    for frame, value in ((1, 0.), (3, 1.), (7, .5), (9, 0.)):
        key.value = value
        key.keyframe_insert('value', frame=frame)
    bpy.context.scene.frame_set(1)
    return key


class Pose(unittest.TestCase):
    def test_pose(self):
        obj = setup()
        scene = bpy.context.scene
        opt = scene.material_input
        key = pose_keys(obj)
        opt.kind, opt.full_strain = 'POSE_FOLD', 30.
        layer = live.add(obj, live.options(opt))
        for frame, expected in ((7, .5), (1, 0.), (3, 1.), (9, 0.), (3, 1.)):
            scene.frame_set(frame)
            np.testing.assert_allclose(alpha(obj), expected, atol=.5001/255)
        # Large layouts can be streamed without retaining additional maps.
        budget = live.pose._LAYOUT_BYTES
        try:
            live.pose._LAYOUT_BYTES = 0
            reference = alpha(obj)
            live.refresh(layer, force=True)
            np.testing.assert_array_equal(alpha(obj), reference)
        finally:
            live.pose._LAYOUT_BYTES = budget
        key.value = .25
        bpy.context.view_layer.update()
        live.flush()
        np.testing.assert_allclose(alpha(obj), .25, atol=.5001/255)
        scene.frame_set(3)
        opt.kind, opt.full_strain = 'POSE_STRETCH', 20.
        layer = live.add(obj, live.options(opt))
        np.testing.assert_allclose(alpha(obj), 1., atol=.5001/255)
        self.assertIn('gu_rest_length', layer)
        self.assertEqual(bpy.ops.material.input_layer(action='FREEZE'), {'FINISHED'})
        self.assertNotIn('gu_rest_length', layer)
        scene.frame_set(9)
        np.testing.assert_allclose(alpha(obj), 1., atol=.5001/255)
        opt.reference = 'CURRENT'
        scene.frame_set(3)
        live.add(obj, live.options(opt))
        np.testing.assert_allclose(alpha(obj), 0., atol=.5001/255)
        scene.frame_set(1)
        np.testing.assert_allclose(alpha(obj), 1., atol=.5001/255)
        obj.modifiers.new("Topology", 'TRIANGULATE')
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(ValueError, 'edge order'):
            live.add(obj, live.options(opt))


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material input checks failed")
