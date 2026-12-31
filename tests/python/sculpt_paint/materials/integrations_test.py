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


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material input checks failed")
