# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the reference evaluator against synthetic pixels and v1 stacks."""
import unittest

import bpy
import numpy as np

from bl_operators import material_eval as cpu, paint_stack as v1


def write_alpha(image, alpha):
    data = np.ones((*image.size[:], 4), np.float32)
    data[:, :, 3] = alpha
    image.pixels.foreach_set(data.ravel())
    image.update()


class Evaluation(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=False)
        self.obj = bpy.context.object
        self.stack = self.obj.active_material.paint_stack
        self.stack.resolution = 32
        self.assertEqual(bpy.ops.material.paint_stack_setup(), {'FINISHED'})

    def test_linear(self):
        layer = self.stack.active
        layer.color = (.8, .2, .4)
        layer.opacity = .5
        layer.height = -.4
        write_alpha(layer.coverage, np.arange(32) % 2)
        rgb, alpha = cpu.evaluate(self.stack, 'color')
        self.assertEqual(rgb.dtype, np.float32)
        self.assertEqual(alpha.shape, (32, 32, 1))
        np.testing.assert_array_equal(rgb[:, ::2], 0)
        np.testing.assert_array_equal(alpha[:, ::2], 0)
        np.testing.assert_array_equal(alpha[:, 1::2], .5)
        np.testing.assert_allclose(rgb[0, 1], (.4, .1, .2))
        self.assertEqual(bpy.ops.material.paint_layer_mask(), {'FINISHED'})
        write_alpha(layer.mask, (np.arange(32)[:, None] % 2))
        layer.invert_mask = True
        height, alpha = cpu.evaluate(self.stack, 'height')
        np.testing.assert_allclose(height[::2, 1::2], -.2)
        np.testing.assert_array_equal(height[1::2], 0)
        layer.lock_height = True
        height, alpha = cpu.evaluate(self.stack, 'height', base=-.3)
        np.testing.assert_allclose(height, -.3)
        np.testing.assert_array_equal(alpha, 1)

    def test_clipping(self):
        layer = self.stack.active
        layer.fill, layer.group = True, "Paint"
        layer.lock_metallic = True
        self.assertEqual(bpy.ops.material.paint_layer_add(), {'FINISHED'})
        coat = self.stack.active
        coat.fill, coat.clip, coat.metallic = True, True, 1
        self.stack.groups["Paint"].opacity = .25
        metallic, alpha = cpu.evaluate(self.stack, 'metallic')
        np.testing.assert_array_equal(alpha, .25)
        np.testing.assert_array_equal(metallic, .25)
        self.stack.groups["Paint"].visible = False
        for array in cpu.evaluate(self.stack, 'metallic'):
            np.testing.assert_array_equal(array, 0)

    def test_pigment(self):
        layer = self.stack.active
        layer.fill = True
        layer.pigment = v1.new_canvas(self.stack, "Pigment", color=True, floating=True)
        layer.pigment.pixels[:4] = (.1, .6, .7, 1.)
        np.testing.assert_allclose(cpu.evaluate(self.stack, 'color')[0][0, 0], (.1, .6, .7))
        layer.coverage = None
        layer.fill = False
        with self.assertRaisesRegex(ValueError, "missing paint coverage"):
            cpu.evaluate(self.stack, 'height')


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material evaluation failed")
