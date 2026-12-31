# SPDX-License-Identifier: GPL-2.0-or-later
"""CPU material runtime contracts. Run under a disposable factory Blender."""
import unittest
from time import perf_counter

import bpy
import numpy as np
from bl_operators import material_cache, material_eval as cpu


def setup(size):
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = size
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    return stack


class CacheTest(unittest.TestCase):
    def test_accounting(self):
        budget = material_cache.Budget(12)
        for key in ('A', 'B', 'C'):
            self.assertTrue(budget.put(key, key, 4))
        self.assertEqual(budget.get('A'), 'A')
        self.assertTrue(budget.put('D', 'D', 6))
        self.assertEqual(list(budget.items), ['A', 'D'])
        self.assertEqual(budget.used, 10)
        self.assertEqual(budget.evictions, 2)
        self.assertFalse(budget.put('A', 'X', 13))
        self.assertEqual(budget.used, 6)
        budget.resize(0)
        self.assertFalse(budget.put('A', 'X', 1))
        self.assertEqual(budget.used, 0)
        self.assertEqual(budget.peak, 12)

    def test_eviction(self):
        stack = setup(257)
        stack.active.fill = True
        stack.active.color_settings.pattern = 'WEAVE'
        cache = cpu.Cache(cpu_bytes=256*256*16, gpu_bytes=1024, disk_bytes=2048)
        reference = cpu.evaluate(stack, 'color')
        for _ in range(2):
            for actual, expected in zip(cpu.evaluate(stack, 'color', cache=cache), reference):
                np.testing.assert_array_equal(actual, expected)
        self.assertGreater(cache.cpu.evictions, 0)
        self.assertLessEqual(cache.cpu.peak, cache.cpu.limit)
        self.assertEqual(cache.gpu.limit, 1024)
        self.assertEqual(cache.disk.limit, 2048)
        cache.clear()
        self.assertEqual(cache.cpu.used, 0)
        off = cpu.Cache(cpu_bytes=0, gpu_bytes=0, disk_bytes=0)
        for actual, expected in zip(cpu.evaluate(stack, 'color', cache=off), reference):
            np.testing.assert_array_equal(actual, expected)
        self.assertEqual(off.cpu.used, 0)

    def test_stamp(self):
        stack = setup(32)
        cache = cpu.Cache()

        def run(count, **kw):
            cpu.evaluate(stack, 'height', cache=cache, **kw)
            self.assertEqual(len(cache.dirty), count)

        run(1)
        run(0)
        run(1, quality='PREVIEW')
        run(0, quality='PREVIEW')
        run(1)
        bpy.context.scene.view_settings.exposure += .3
        run(1)
        run(0)
        version = material_cache.VERSION
        try:
            material_cache.VERSION += 1
            run(1)
        finally:
            material_cache.VERSION = version
        run(1)
        run(1, mip=1)
        run(0)
        run(1, base=.5)


class StorageTest(unittest.TestCase):
    def test_sparse_coverage(self):
        pixels = np.zeros((513, 513, 1), np.float32)
        mask = cpu.Plane(pixels)
        self.assertEqual(mask.nbytes, 0)
        pixels[:256, :256] = .25
        pixels[258, 261] = .1
        pixels[-1, -1] = 1
        mask = cpu.Plane(pixels)
        self.assertEqual(mask.nbytes, (2+256**2)*4)
        self.assertEqual(len(mask.blocks), 3)
        np.testing.assert_array_equal(mask.dense(), pixels)
        for region, _, _ in cpu._regions((0, 0, 513, 513), 513):
            np.testing.assert_array_equal(mask[region], pixels[region])

    def test_blank_fill(self):
        stack = setup(512)
        stack.active.fill = True
        cache = cpu.Cache()
        color, alpha = cpu.evaluate(stack, 'color', cache=cache)
        self.assertEqual(cache.cpu.used, 4*16)
        self.assertEqual(color.shape, (512, 512, 3))
        np.testing.assert_array_equal(alpha, 1)
        stack.active.fill = False
        color, alpha = cpu.evaluate(stack, 'color', cache=cache)
        self.assertEqual(cache.cpu.used, 4*16)
        np.testing.assert_array_equal(color, 0)
        np.testing.assert_array_equal(alpha, 0)

    def test_precision(self):
        rng = np.random.default_rng(7633)
        data = rng.random((1024, 1024, 1), dtype=np.float32)
        measured = []
        for dtype in (np.float32, np.float16):
            times = []
            for _ in range(4):
                start = perf_counter()
                plane = cpu.Plane(data, dtype=dtype)
                restored = plane.dense()
                times.append(1000*(perf_counter()-start))
            error = np.max(np.abs(restored-data))
            measured.append(plane.nbytes)
            print(dtype, "1K encode/decode ms", np.median(times[1:]), "max absolute error", error)
            self.assertLessEqual(error, 2e-3)
        self.assertEqual(measured[0], 2*measured[1])
        # Half storage can round a small signed feature away or accumulate visible drift.
        height = np.array([-.005, -.0001, .2, .4], np.float32)
        result = np.zeros_like(height)
        for _ in range(40):
            result = (result + height).astype(np.float16).astype(np.float32)
        self.assertGreater(np.max(np.abs(result-40*height)), .002)


if __name__ == "__main__":
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material runtime tests failed")
