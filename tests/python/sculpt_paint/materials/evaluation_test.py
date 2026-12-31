# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the reference evaluator against synthetic pixels and v1 stacks."""
import unittest

import bpy
import numpy as np

from bl_operators import material_eval as cpu, material_stack_v2 as v2, paint_stack as v1
from bl_operators.paint_maps import packed_map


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
        self.assertEqual(bpy.ops.material.paint_stack_setup(editable=True), {'FINISHED'})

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

    def test_group_opacity(self):
        first = self.stack.active
        first.group, first.fill, first.height = "Shared", True, .5
        self.assertEqual(bpy.ops.material.paint_layer_add(), {'FINISHED'})
        second = self.stack.active
        second.group, second.fill, second.height = "Shared", True, -.25
        group = self.stack.groups["Shared"]
        group.opacity = .5
        height, alpha = cpu.evaluate(self.stack, 'height')
        np.testing.assert_array_equal(height, 0.)
        np.testing.assert_array_equal(alpha, .75)
        group.isolate = True
        height, alpha = cpu.evaluate(self.stack, 'height')
        np.testing.assert_array_equal(height, -.125)
        np.testing.assert_array_equal(alpha, .5)
        group.visible = False
        for array in cpu.evaluate(self.stack, 'height'):
            np.testing.assert_array_equal(array, 0.)

    def test_random_stacks(self):
        rng = np.random.default_rng(921)
        modes = ('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD', 'SUBTRACT')
        for index, blend in enumerate(modes):
            if index:
                self.assertEqual(bpy.ops.material.paint_layer_add(), {'FINISHED'})
            layer = self.stack.active
            layer.color = rng.random(3)
            layer.height = rng.uniform(-1, 1)
            layer.metallic, layer.roughness, layer.opacity = rng.random(3)
            layer.clip = bool(index % 2)
            layer.group = "Paint"
            self.stack.groups["Paint"].opacity = .83
            layer.exposure = float(rng.random())
            layer.roughness_offset = .07
            layer.lock_metallic = index == 1
            write_alpha(layer.coverage, rng.random((32, 32)))
            self.assertEqual(bpy.ops.material.paint_layer_mask(), {'FINISHED'})
            write_alpha(layer.mask, rng.random((32, 32)))
            layer.invert_mask = bool(index % 3)
            layer.color_settings.pattern = ('NONE', 'STRIPES', 'WEAVE', 'CHECKER', 'DOTS', 'NONE')[index]
            layer.height_settings.pattern_source = 'color'
            layer.height_settings.invert_pattern = True
            for role in v1.CHANNELS:
                settings = getattr(layer, role + "_settings")
                settings.strength = float(rng.random())
                settings.use_pattern_as_mask = index % 3 == 0
                settings.blend = blend
                for base in (None, .4):
                    expected = v1.composite(self.stack, role, base=base)
                    for a, b in zip(cpu.evaluate(self.stack, role, base=base), expected):
                        np.testing.assert_allclose(a, b, atol=1e-6, rtol=0, err_msg=blend + role)

    def test_regions(self):
        # Non-power-of-two, crossing four blocks, and final single texel.
        self.obj.active_material = bpy.data.materials.new("Odd")
        self.stack = self.obj.active_material.paint_stack
        self.stack.resolution = 513
        self.assertEqual(bpy.ops.material.paint_stack_setup(editable=True), {'FINISHED'})
        layer = self.stack.active
        layer.fill = True
        layer.color_settings.pattern = 'WEAVE'
        layer.color_settings.scale = 5.3
        layer.opacity = .42
        layer.fill = False
        write_alpha(layer.coverage, np.arange(513) / 512)
        base = np.random.default_rng(42).random((513, 513, 3), dtype=np.float32)
        for mip in (0, 1, 2, 10):
            stride = 1 << mip
            background = base[::stride, ::stride]
            full = v1.composite(self.stack, 'color', stride=stride, base=background)
            n = len(background)
            for x0, y0, x1, y1 in [(0, 0, n, n), (n-1, n-1, n, n), (n//3, n//4, n, n)]:
                result = cpu.evaluate(self.stack, 'color', mip=mip, rect=(x0, y0, x1, y1), base=background)
                for image, expected in zip(result, full):
                    np.testing.assert_array_equal(image, expected[y0:y1, x0:x1])
        for options in (dict(rect=(-1, 0, 10, 4)), dict(rect=(2, 1, 2, 3)), dict(mip=-1), dict(tile=1002)):
            with self.assertRaises(ValueError):
                cpu.evaluate(self.stack, 'color', **options)

    def test_negative_uv_motif(self):
        motif = cpu._Motif('WEAVE', 4)
        negative = v1.pattern_pixels(motif, np.s_[-32:0, -32:0], 32, 1, 1001)
        positive = v1.pattern_pixels(motif, np.s_[0:32, 0:32], 32, 1, 1001)
        np.testing.assert_allclose(negative, positive, atol=2e-6, rtol=0)

    def test_cache(self):
        self.obj.active_material = bpy.data.materials.new("Dirty")
        self.stack = self.obj.active_material.paint_stack
        self.stack.resolution = 257
        self.assertEqual(bpy.ops.material.paint_stack_setup(editable=True), {'FINISHED'})
        cache = cpu.Cache()

        def compare(role="color", count=None, **options):
            stack = bpy.context.object.active_material.paint_stack
            result = cpu.evaluate(stack, role, cache=cache, **options)
            if count is not None:
                self.assertEqual(len(cache.dirty), count)
            for image, expected in zip(result, cpu.evaluate(stack, role, **options)):
                np.testing.assert_array_equal(image, expected)
                image[:] = -17  # Result buffers must never alias the cache.

        layer = self.stack.active
        compare(count=4)
        compare(count=0)
        layer.metallic = .9
        compare(count=0)
        pixels = np.zeros((257, 257), np.float32)
        pixels[-1, -1] = .7
        write_alpha(layer.coverage, pixels)
        compare(count=0, rect=(0, 0, 10, 10))
        compare(count=1)
        self.assertEqual(cache.dirty, {(256, 256, 257, 257)})
        compare(count=0)
        layer.height_settings.pattern = 'WEAVE'
        layer.color_settings.pattern_source = 'height'
        compare(count=4)
        layer.height_settings.scale = 55
        compare(count=4)
        compare(count=0)
        self.obj.location.x += .25
        bpy.context.view_layer.update()
        compare(count=4)
        self.obj.data.uv_layers.active.uv[0].vector.x += .01
        compare(count=4)
        self.stack.map_type = 'CURVATURE'
        self.assertEqual(bpy.ops.material.paint_map_bake(), {'FINISHED'})
        compare(count=4)
        compare(count=0)
        bpy.ops.ed.undo_push(message="Before")
        layer.opacity = .17
        bpy.ops.ed.undo_push(message="After")
        compare(count=4)
        self.assertEqual(bpy.ops.ed.undo(), {'FINISHED'})
        compare(count=4)
        compare(count=0)
        bpy.context.object.active_material.paint_stack.cache_mib = 0
        compare()
        self.assertFalse(cache._tiles)

    def test_live_masks(self):
        stack = self.stack
        layer = stack.active
        write_alpha(layer.coverage, 1)
        self.assertEqual(bpy.ops.material.paint_layer_mask(), {'FINISHED'})
        write_alpha(layer.mask, np.arange(32) % 2)
        original = layer.mask.pixels[:]
        for role in ('AO', 'CURVATURE', 'CAVITY'):
            data = np.ones((32, 32, 4), np.float32)
            data[0, :, 3] = 0
            data[..., 0] = np.arange(32) / 32
            entry = stack.maps.add()
            entry.name = role
            entry.image = packed_map(role, data)
            entry.stale = False
        wear = v2.add_effect(layer, "Wear", map_role='CURVATURE', threshold=.5, width=.5)
        np.testing.assert_array_equal(cpu.effective_mask(stack, layer)[1, [7, 16, 25]], (0., .5, 1.))
        wear.threshold = .25
        self.assertEqual(cpu.effective_mask(stack, layer)[1, 16], 1)
        wear.strength = 0
        np.testing.assert_array_equal(cpu.evaluate(stack, 'height')[1], 0)
        wear.strength = 1
        dirt = v2.add_effect(layer, "Dirt", map_role='AO', width=0, invert=True)
        np.testing.assert_array_equal(cpu.effective_mask(stack, layer)[1, [0, 8, 16]], (0., .5, 0.))
        dirt.map_role = 'CAVITY'
        dirt.noise = .8
        values = cpu.effective_mask(stack, layer)
        np.testing.assert_array_equal(values[0], 0)
        np.testing.assert_array_equal(values, cpu.effective_mask(stack, layer))
        alpha = cpu.evaluate_all(stack)['color'][1]
        np.testing.assert_allclose(alpha[1, 1::2, 0], values[1, 1::2])
        np.testing.assert_array_equal(alpha[:, ::2], 0)
        dirt.seed += 1
        self.assertFalse(np.array_equal(values, cpu.effective_mask(stack, layer)))
        self.assertEqual(original, layer.mask.pixels[:])
        stack.maps['CAVITY'].stale = True
        with self.assertRaisesRegex(ValueError, 'CAVITY'):
            cpu.evaluate(stack, 'color')
        dirt.enabled = False
        self.assertEqual(cpu.effective_mask(stack, layer)[1, 8], .5)

    def test_references(self):
        source = self.stack.active
        source.roughness = .6
        source.color = (.5, .5, .5)
        source.height = -.2
        origin = np.zeros((32, 32), np.float32)
        origin[0, 0] = 1
        write_alpha(source.coverage, origin)
        for channel, expected in (('coverage', 1.), ('color', .5), ('roughness', .6), ('height', -.2)):
            np.testing.assert_allclose(cpu.reference_values(self.stack, source, channel), origin * expected)
        self.assertEqual(bpy.ops.material.paint_layer_add(), {'FINISHED'})
        layer = self.stack.active
        layer.fill, layer.metallic = True, 1
        edge = v2.add_effect(layer, "Edge", anchor_uid=source.uid, edge_width=3)
        cache = cpu.Cache()
        reference = np.zeros((32, 32), np.float32)
        reference[:4, :4] = 1
        reference[0, 0] = 0
        np.testing.assert_array_equal(cpu.evaluate(self.stack, 'metallic', cache=cache)[0][..., 0], reference)
        edge.frozen = v1.new_canvas(self.stack, "Frozen")
        write_alpha(edge.frozen, origin)
        edge.anchor_uid = ""
        write_alpha(source.coverage, 0)
        np.testing.assert_array_equal(cpu.evaluate(self.stack, 'metallic', cache=cache)[0][..., 0], reference)
        edge.frozen = None
        edge.anchor_uid = source.uid
        np.testing.assert_array_equal(cpu.evaluate(self.stack, 'metallic', cache=cache)[0], 0)
        edge.anchor_uid = layer.uid
        with self.assertRaisesRegex(ValueError, "layer below"):
            cpu.evaluate(self.stack, 'color')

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
