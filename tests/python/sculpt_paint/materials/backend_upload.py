# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground-only Gu legacy upload baseline. Pass -- new-report.json."""
import json
from pathlib import Path
import resource
import sys
import traceback

import bpy
import numpy as np
from bl_operators import material_cache, material_gpu

sys.path.insert(0, str(Path(__file__).parent))
from runtime_benchmark import stats, device


def measure():
    samples = np.random.default_rng(42).random((2048, 2048, 4), dtype=np.float32)
    engine = material_gpu.Engine(material_cache.Budget(128 * 1024**2))
    report = dict(device=device(), build=bpy.app.build_hash.decode())

    def upload():
        engine.textures.clear()
        texture = engine._upload(samples)
        # Readback forces completion. Includes hashing, allocation and the return trip.
        texture.read()

    report['upload_and_readback_ms'] = stats(upload, repeats=6)
    report['cached_lookup_ms'] = stats(lambda: engine._upload(samples), repeats=6)
    assert engine.stats.uploads == 7
    report['resident_device'] = device()
    report['peak_rss_mib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    with Path(sys.argv[-1]).open('x') as out:
        json.dump(report, out, indent=2)
    print("PASS 2K upload and readback")


def run():
    try:
        measure()
    except Exception:
        traceback.print_exc()
    finally:
        bpy.ops.wm.quit_blender()


if __name__ == '__main__':
    assert not bpy.app.background
    bpy.app.timers.register(run, first_interval=2)
