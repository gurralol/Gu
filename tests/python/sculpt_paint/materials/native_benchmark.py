# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure full-frame dense sRGB evaluation in background mode with -- SIZE MAX_LAYERS OUT.jsonl."""
import json
from pathlib import Path
import resource
import sys
import time

import bpy
import numpy as np


def benchmark(size, layers, output):
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=size)
    rng = np.random.default_rng(42)
    with output.open("x") as log:
        for index in range(1, layers + 1):
            assert bpy.ops.paint.native_layer(action='PAINT') == {'FINISHED'}
            target = stack.entries[stack.active_uid]
            image = target.image
            image.pixels.foreach_set(rng.random(size * size * 4, dtype=np.float32))
            image.update()
            if index not in (1, 8, 20, 50, layers):
                continue
            times = []
            first = None
            for _ in range(6):
                start = time.perf_counter()
                assert bpy.ops.paint.native_evaluate(block=128, output="Benchmark") == {'FINISHED'}
                times.append(1000 * (time.perf_counter() - start))
                result = bpy.data.images["Benchmark"]
                sample = result.pixels[:16]
                assert np.isfinite(sample).all() and (first is None or sample == first)
                first = sample
                bpy.data.images.remove(result)
            info = dict(size=size, layers=index, cold=times[0], median=float(np.median(times[1:])),
                        p95=float(np.percentile(times[1:], 95)), times=times, sample=first,
                        peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
            print(json.dumps(info), file=log, flush=True)
            print("PASS", size, index, info["median"], flush=True)


if __name__ == "__main__":
    benchmark(int(sys.argv[-3]), int(sys.argv[-2]), Path(sys.argv[-1]))
