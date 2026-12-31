# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end companion to stylized/stack_benchmark.py. Use a disposable Blender.

Run with --factory-startup -p 0 0 960 720 -t 4 --python-exit-code 1
-P workflow_benchmark.py -- 2048 /path/to/new.json. Run separately with -b for file I/O and baking.
Timings bracket synchronous operators, not tablet events or physical scanout.
"""
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import time

import bpy
import numpy as np
from bl_operators.paint_export import export_maps
from bl_operators.paint_stack import CompositeCache

sys.path.insert(0, str(Path(__file__).parent))
from profile_evaluation import test_material
from version_one import view
from strokes import paint, pixels, samples
from assets_test import activate


def device():
    if bpy.app.background:
        return None
    import gpu
    info = dict(renderer=gpu.platform.renderer_get(), driver=gpu.platform.version_get(),
                backend=gpu.platform.backend_type_get(), memory_mib=None)
    if 'NVIDIA' in info['renderer']:
        try:
            # Device-wide usage at the time of this sample, not application peak VRAM.
            output = subprocess.check_output(
                ['nvidia-smi', '--query-gpu=name,driver_version,memory.used,memory.total',
                 '--format=csv,noheader,nounits'], text=True, timeout=5)
            info['memory_mib'] = output.strip().splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def profile(size, directory):
    timings = {}
    stack = test_material(size)
    result = dict(build=bpy.app.build_hash.decode(), side=size, layers=len(stack.layers),
                  tiles=stack.tile_count, device=device(), samples_ms=timings)
    cache = CompositeCache()
    hits = []

    def measure(name, fn, *args, **kwargs):
        start = time.perf_counter()
        value = fn(*args, **kwargs)
        timings.setdefault(name, []).append((time.perf_counter() - start) * 1000)
        return value

    for i in range(4):
        cache.clear()
        rgb, alpha = measure("cold", cache.update, stack, 'color')
        assert np.isfinite(rgb).all() and np.all(alpha == 1)
        measure("unchanged", cache.update, stack, 'color')
        hits.append(len(cache.tiles) - len(cache.dirty) if cache.tiles else 0)

        def change():
            stack.active.opacity = .5 if i % 2 == 0 else .9
            return cache.update(stack, 'color')[0]

        color = measure("parameter", change)
        assert np.isfinite(color).all() and (cache.dirty or not cache.tiles)

    result['warm_hits'] = hits[1:]
    result['tiles_per_image'] = ((size + 127) // 128)**2
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    activate(view(), 'Gouache').use_alpha = True
    if not bpy.app.background:
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=2)
    region = view()['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'curve', 128)
    result.update(region=[region.width, region.height], events=len(events), diameter=128)
    bpy.ops.ed.undo_push(message="Baseline")

    def coverage():
        return pixels(bpy.context.object.active_material.paint_stack.active.coverage)[3::4]

    before = coverage()
    for _ in range(4):
        ctx = view()
        start = time.perf_counter()
        measure("stroke", paint, ctx, events)
        if not bpy.app.background:
            assert bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1) == {'FINISHED'}
            timings.setdefault("stroke_through_swap", []).append((time.perf_counter() - start)*1000)
        assert np.count_nonzero(before != coverage()) > 10
        assert measure("undo", bpy.ops.ed.undo) == {'FINISHED'}
        np.testing.assert_array_equal(before, coverage())
    bpy.ops.paint.texture_paint_toggle()

    # File loading invalidates foreground window context. Measure I/O in
    # a separate background process, with no pending UI events or GPU jobs.
    if bpy.app.background:
        profile_files(directory, measure)
    result['peak_rss_mib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1024**2 if sys.platform == 'darwin' else 1024)
    result['device_end'] = device()
    for values in timings.values():
        values.pop(0)
    result['median_ms'] = {key: statistics.median(values) for key, values in timings.items()}
    return result


def profile_files(directory, measure):
    for i in range(4):
        mat = bpy.context.object.active_material
        mat.paint_stack.map_type = 'CURVATURE'
        assert measure("bake_curvature", bpy.ops.material.paint_map_bake) == {'FINISHED'}
        assert bpy.ops.material.paint_stack_pack() == {'FINISHED'}
        path = str(directory / f"paint-{i}.blend")
        assert measure("save", bpy.ops.wm.save_as_mainfile, filepath=path) == {'FINISHED'}
        assert measure("reopen", bpy.ops.wm.open_mainfile, filepath=path, load_ui=False) == {'FINISHED'}
        mat = bpy.context.object.active_material
        assert mat.paint_stack.maps['CURVATURE'].image.packed_file
        files = measure("export", export_maps, mat, directory)
        assert len(list(files.glob("*.exr"))) == 5


def run():
    side, output = sys.argv[sys.argv.index("--") + 1:]
    with tempfile.TemporaryDirectory() as temp:
        report = profile(int(side), Path(temp))
    with Path(output).open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
    print("PASS workflow", report["median_ms"], flush=True)


def foreground():
    try:
        run()
    finally:
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    if bpy.app.background:
        run()
    else:
        # Let the Essentials asset shelf finish its initial load.
        bpy.app.timers.register(foreground, first_interval=2)
