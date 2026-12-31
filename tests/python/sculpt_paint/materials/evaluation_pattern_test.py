# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare live and explicitly baked Surface Patterns across all v2 channels."""
import unittest
from unittest.mock import patch

import bpy
import numpy as np

from bl_operators import material_eval as cpu, paint_stack as v1, surface_patterns as patterns


def original_state():
    obj = bpy.context.object
    tree = obj.active_material.node_tree
    return (obj.name, obj.mode, tree.nodes.active.name, obj.active_material.paint_active_slot,
            frozenset((a.from_node.name, a.from_socket.identifier, a.to_node.name, a.to_socket.identifier)
                      for a in tree.links),
            tuple(sorted((db.session_uid, db.name) for kind in
                         (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.images,
                          bpy.data.scenes, bpy.data.node_groups) for db in kind)))


class LiveSurface(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings()
        self.obj = bpy.context.object
        self.stack = self.obj.active_material.paint_stack
        self.stack.resolution = 64
        self.assertEqual(bpy.ops.material.paint_stack_setup(editable=True), {'FINISHED'})

    def compare_to_bake(self, result):
        for role, arrays in result.items():
            for a, b in zip(arrays, v1.composite(self.stack, role)):
                np.testing.assert_allclose(a, b, atol=1e-5, rtol=0, err_msg=role)

    def test_channel(self):
        layer = self.stack.active
        layer.fill = True
        color = layer.color_settings
        color.pattern = 'WOOD'
        layer.color = (1, 1, 1)
        layer.low_roughness, layer.roughness = .25, .75
        layer.low_height, layer.height = -.2, .5
        layer.roughness_settings.pattern_source = 'color'
        layer.roughness_settings.invert_pattern = True
        layer.height_settings.pattern_source = 'color'
        # Negative coordinates in the pattern input, distinct from the output UV map.
        mesh = self.obj.data
        uv = mesh.uv_layers.new(name="Offset")
        for item in uv.uv:
            item.vector.x -= 2
        mesh.uv_layers.active_index = 0
        color.uv_map = "Offset"
        for mapping in ('OBJECT', 'UV', 'TRIPLANAR'):
            color.mapping = mapping
            color.seed, color.size = 177, .41
            baseline = cpu.evaluate(self.stack, 'color')[0]
            color.seed += 5
            changed = cpu.evaluate(self.stack, 'color')[0]
            self.assertGreater(np.ptp(changed - baseline), .1)
            color.size = .26
            before = original_state()
            with patch.object(patterns, 'bake_signals', wraps=patterns.bake_signals) as bake:
                live = cpu.evaluate_all(self.stack)
                self.assertEqual(bake.call_count, 1)
            self.assertEqual(before, original_state())
            self.assertIsNone(color.baked)
            grain = live['color'][0][..., 0:1]
            self.assertGreater(np.ptp(changed[..., :1] - grain), .1)
            np.testing.assert_allclose(live['roughness'][0], .75 - .5 * grain, atol=1e-6)
            np.testing.assert_allclose(live['height'][0], -.2 + .7 * grain, atol=1e-6)
            self.assertEqual(bpy.ops.material.channel_pattern_bake(channel='color'), {'FINISHED'})
            self.compare_to_bake(live)
            self.assertEqual(bpy.ops.material.channel_pattern_bake(channel='color', restore=True), {'FINISHED'})

    def test_catalog(self):
        layer = self.stack.active
        color = layer.color_settings
        layer.fill = True
        color.size = .35
        image = v1.new_canvas(self.stack, "Dots", floating=True)
        data = np.ones((64, 64, 4), np.float32)
        data[0:32, 0:32, :3] = 0
        image.pixels.foreach_set(data.ravel())
        image.update()
        color.image = image
        for kind, _, _ in patterns.KINDS:
            if kind == 'NONE':
                continue
            with self.subTest(kind=kind):
                color.pattern = kind
                before = original_state()
                value, alpha = cpu.evaluate(self.stack, 'color')
                self.assertEqual(before, original_state())
                self.assertTrue(np.all(np.isfinite(value)))
                self.assertGreater(np.ptp(value[..., 0]), .001)
                self.assertTrue(np.all(np.isfinite(alpha)))

    def test_layer(self):
        source = bpy.context.scene.surface_pattern
        source.kind = 'REPTILE'
        source.mapping = 'TRIPLANAR'
        source.angle = .3
        v1.append_layer(self.obj.active_material, v1.principled(self.obj.active_material), source)
        layer = self.stack.active
        layer.amount_color = .45
        layer.invert_height = True
        mask = self.obj.data.attributes.new('gu_mask_' + layer.uid, 'FLOAT', 'POINT')
        mask.data[0].value = .75
        before = original_state()
        live = cpu.evaluate_all(self.stack)
        self.assertEqual(before, original_state())
        self.assertEqual(layer.pattern.kind, 'REPTILE')
        self.assertIsNone(layer.coverage)
        self.assertEqual(bpy.ops.material.pattern_bake(), {'FINISHED'})
        self.compare_to_bake(live)

    def test_cleanup(self):
        layer = self.stack.active
        color = layer.color_settings
        color.pattern = 'PORES'
        before = original_state()
        with patch.object(patterns, 'bake_signals', side_effect=RuntimeError('Interrupted')):
            with self.assertRaisesRegex(RuntimeError, 'Interrupted'):
                cpu.evaluate(self.stack, 'color')
        self.assertEqual(before, original_state())
        color.mapping = 'UV'
        color.uv_map = "Missing"
        with self.assertRaisesRegex(ValueError, 'restore UV'):
            cpu.evaluate(self.stack, 'color')


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Live surface evaluation failed")
