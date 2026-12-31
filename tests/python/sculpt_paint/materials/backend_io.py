# SPDX-License-Identifier: GPL-2.0-or-later
"""Profile packed image I/O with -- FILE.json [resolution] in a disposable background process."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import resource
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np


def benchmark(folder, size):
    samples = defaultdict(list)

    def time(label, fn):
        start = perf_counter()
        result = fn()
        samples[label].append((perf_counter() - start) * 1000)
        return result

    rng = np.random.default_rng(42)
    obj = bpy.context.object
    stack = obj.active_material.paint_stack
    stack.resolution = size
    assert bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    bpy.context.preferences.filepaths.save_version = 0
    data = np.empty(size * size * 4, np.float32)

    def checksum(image):
        image.pixels.foreach_get(data)
        return hashlib.sha256(data).digest()

    for i in range(7):
        image = bpy.context.object.active_material.paint_stack.active.coverage
        image.pixels.foreach_set(rng.random(data.size, dtype=np.float32))
        image.update()
        expected = checksum(image)
        time("pack", image.pack)
        assert image.packed_file and not image.is_dirty
        for compressed in (bool(i % 2), not bool(i % 2)):
            label = 'compressed' if compressed else 'plain'
            path = str(folder / (label + '.blend'))
            assert time('save_' + label, lambda: bpy.ops.wm.save_as_mainfile(
                filepath=path, compress=compressed)) == {'FINISHED'}
            assert time('open_' + label, lambda: bpy.ops.wm.open_mainfile(
                filepath=path, load_ui=False)) == {'FINISHED'}
            image = bpy.context.object.active_material.paint_stack.active.coverage
            time('first_read_' + label, lambda: image.pixels.foreach_get(data))
            assert hashlib.sha256(data).digest() == expected
            time('warm_read_' + label, lambda: image.pixels.foreach_get(data))
    return dict(build=bpy.app.build_hash.decode(), size=size, rss_mib=resource.getrusage(
        resource.RUSAGE_SELF).ru_maxrss / 1024, timings_ms={
            key: dict(first=values[0], median=float(np.median(values[1:])),
                      p95=float(np.percentile(values[1:], 95)), samples=values)
            for key, values in samples.items()})


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    with tempfile.TemporaryDirectory() as tmp:
        result = benchmark(Path(tmp), int(args[1]) if len(args) > 1 else 2048)
    with Path(args[0]).open('x') as out:
        json.dump(result, out, indent=2)
    print("PASS packed pixels and I/O timing")
