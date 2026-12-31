# SPDX-License-Identifier: GPL-2.0-or-later
"""CPU material runtime contracts. Run under a disposable factory Blender."""
import errno
from pathlib import Path
import tempfile
from time import perf_counter
import unittest
from unittest.mock import patch

import bpy
import numpy as np
from bl_operators import material_cache, material_eval as cpu, material_filters as filters
from bl_operators import material_anchors, material_recipe, material_runtime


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


class FilterTest(unittest.TestCase):
    def test_corner_and_wrap(self):
        source = np.zeros((29, 33, 3), np.float32)
        source[15:17, 15:17] = (.1, .6, .9)
        source[0, 0] = 1
        source[0, -1] = -.1
        operations = [
            filters.Op(lambda a: filters.box_blur(a, 2), 2),
            filters.Op(lambda a: a*a),
            filters.Op(lambda a: filters.box_blur(a, 4), 4),
        ]
        step, = filters.plan(operations)
        self.assertEqual(step.halos, (6, 4, 4, 0))
        for wrap in (True, False):
            def reference(data, radius):
                padded = np.pad(data, [(radius, radius)]*2+[(0, 0)], mode='wrap' if wrap else 'edge')
                size = radius*2+1
                window = np.lib.stride_tricks.sliding_window_view(padded, (size, size), axis=(0, 1))
                return window.mean(axis=(-1, -2))

            expected = reference(reference(source, 2)**2, 4)
            for block in (3, 16, 512):
                actual = filters.apply(source, operations, wrap=wrap, tile_size=block)
                np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-6)
                self.assertEqual(bool(actual[-1, -1, 0] > 0), wrap)

    def test_whole_image(self):
        data = np.arange(21*17, dtype=np.float32).reshape(21, 17)
        sizes = []

        def normalize(a):
            sizes.append(a.shape)
            return a/a.max()

        operations = [filters.Op(lambda a: a+1), filters.Op(normalize, global_pass=True), filters.Op(np.sqrt)]
        self.assertEqual([p.global_pass for p in filters.plan(operations)], [False, True, False])
        result = filters.apply(data, operations, tile_size=7)
        self.assertEqual(sizes, [data.shape])
        np.testing.assert_array_equal(result, np.sqrt((data+1)/data.size))
        with self.assertRaises(ValueError):
            filters.apply(data, [filters.Op(lambda a: a[1:])])
        with self.assertRaises(ValueError):
            filters.Op(np.sqrt, -1)


class SpillTest(unittest.TestCase):
    def test_quota_and_project_ownership(self):
        stack = setup(512)
        stack.active.fill = True
        stack.active.color_settings.pattern = 'WEAVE'
        with tempfile.TemporaryDirectory() as output:
            cache = cpu.Cache(cpu_bytes=0, disk_bytes=1100000, directory=output)
            reference = cpu.evaluate(stack, 'color', cache=cache)
            self.assertEqual(len(cache.disk.items), 1)
            self.assertEqual(cache.disk.evictions, 3)
            self.assertLessEqual(cache.disk.peak, cache.disk.limit)
            path = str(Path(output) / "source.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            cache.clear()
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            reopened = bpy.context.object.active_material.paint_stack
            for a, b in zip(cpu.evaluate(reopened, 'color'), reference):
                np.testing.assert_array_equal(a, b)

    def test_spill(self):
        stack = setup(512)
        stack.active.fill = True
        stack.active.color_settings.pattern = 'WEAVE'
        reference = cpu.evaluate(stack, 'color')
        with tempfile.TemporaryDirectory() as output:
            cache = cpu.Cache(cpu_bytes=256*256*16, disk_bytes=5*1024**2, directory=output)
            for count in (4, 0):
                actual = cpu.evaluate(stack, 'color', cache=cache)
                self.assertEqual(len(cache.dirty), count)
                for a, b in zip(actual, reference):
                    np.testing.assert_array_equal(a, b)
            self.assertEqual(len(cache.disk.items), 3)
            root, = Path(output).iterdir()
            self.assertEqual(sum(p.stat().st_size for p in root.iterdir()), cache.disk.used)
            for file in root.iterdir():
                file.write_bytes(b"corrupt")
            for a, b in zip(cpu.evaluate(stack, 'color', cache=cache), reference):
                np.testing.assert_array_equal(a, b)
            self.assertEqual(cache.disk.failures, 3)
            cache.clear()
            self.assertFalse(list(Path(output).iterdir()))

    def test_missing_and_readonly(self):
        stack = setup(32)
        stack.active.fill = True
        cache = cpu.Cache(cpu_bytes=0, disk_bytes=32768)
        reference = cpu.evaluate(stack, 'color')

        def verify():
            for a, b in zip(cpu.evaluate(stack, 'color', cache=cache), reference):
                np.testing.assert_array_equal(a, b)

        verify()
        root = Path(cache.disk._temp.name)
        first, = root.iterdir()
        first.unlink()
        root.rmdir()
        verify()
        self.assertTrue(cache.dirty)
        root = Path(cache.disk._temp.name)
        entry, = root.iterdir()
        with entry.open('r+b') as file:
            file.seek(8)
            file.write(b'\0'*4)
        verify()
        self.assertTrue(cache.dirty)
        for error in (errno.EROFS, errno.ENOSPC):
            cache.clear()
            with patch.object(material_cache.tempfile, "NamedTemporaryFile", side_effect=OSError(error, "Fault")):
                verify()
                self.assertEqual(cache.disk.used, 0)
                self.assertFalse(list(Path(cache.disk._temp.name).iterdir()))
        cache.clear()
        with patch.object(Path, 'replace', side_effect=OSError("interrupted publish")):
            verify()
            self.assertFalse(list(Path(cache.disk._temp.name).iterdir()))
        cache.clear()


class RuntimeTest(unittest.TestCase):
    def test_headless_fallback(self):
        stack = setup(64)
        stack.active.fill = True
        expected = cpu.evaluate(stack, 'color')
        for backend in ('GPU', 'AUTO'):
            cache = cpu.Cache()
            actual = cpu.evaluate(stack, 'color', backend=backend, cache=cache)
            for image, reference in zip(actual, expected):
                np.testing.assert_array_equal(image, reference)
            self.assertEqual(cache.gpu.used, 0)

    def test_priority_and_cancellation(self):
        scheduler = material_runtime.Scheduler()
        hidden = scheduler.submit(1, 2, "one", "a", brush=True, now=0)
        first = scheduler.submit(2, 1, "two", "b", mip=2, now=0)
        brush = scheduler.submit(2, 1, "two", "c", brush=True, now=0)
        self.assertEqual(scheduler.next(1, now=0), brush)
        scheduler.cancel(brush)
        self.assertEqual(scheduler.next(1, now=0), first)
        self.assertEqual(scheduler.next(2, now=0), hidden)
        scheduler.complete(first, now=0, preview=True)
        self.assertEqual(scheduler.next(1, now=.05), hidden)
        refinement = scheduler.next(1, now=.2)
        self.assertEqual(refinement.mip, 0)
        for i in range(100):
            last = scheduler.submit(2, 1, "two", "b", mip=2, now=.2+i*.001)
        scheduler.complete(refinement, preview=False)
        self.assertFalse(scheduler.current(refinement))
        self.assertEqual(scheduler.next(1, now=1), last)
        self.assertEqual(len(scheduler.pending), 2)
        scheduler.reset()
        self.assertFalse(scheduler.current(last))
        self.assertFalse(scheduler.pending)

    def test_idle_refinement(self):
        stack = setup(513)
        mat = stack.id_data
        mat = material_recipe.apply_wear_mask(bpy.context)
        stack = mat.paint_stack
        layer = stack.active
        effect = layer.effects[0]
        texture = next(n for n in mat.node_tree.nodes if n.get("paint_role") == "effect_texture")
        previous = texture.image
        for value in (.3, .47, .62):
            effect.threshold = value
        self.assertEqual(len(material_anchors._jobs.pending), 1)
        self.assertTrue(material_anchors._step())
        self.assertEqual(tuple(texture.image.size), (257, 257))
        self.assertEqual(texture["material_full_image"], previous)
        # A fresh edit supersedes the queued refinement and retains this draft until publication.
        effect.threshold = .4
        material_anchors.flush()
        self.assertEqual(texture.image, previous)
        self.assertNotIn("material_full_image", texture)
        self.assertFalse(any(im.get("material_draft") for im in bpy.data.images))
        alpha = np.empty(len(previous.pixels), np.float32)
        previous.pixels.foreach_get(alpha)
        np.testing.assert_array_equal(alpha[3::4], cpu.effective_mask(stack, layer).ravel())
        # Simulate undo dispatch after queueing an edit and before its final publication.
        bpy.ops.ed.undo_push(message="Original")
        effect.threshold = .9
        stale = next(iter(material_anchors._jobs.pending.values()))
        bpy.ops.ed.undo_push(message="Changed")
        self.assertEqual(bpy.ops.ed.undo(), {'FINISHED'})
        self.assertFalse(material_anchors._jobs.current(stale))
        material_anchors.flush()
        active = bpy.context.object.active_material.paint_stack.active
        self.assertAlmostEqual(active.effects[0].threshold, .4)


if __name__ == "__main__":
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material runtime tests failed")
