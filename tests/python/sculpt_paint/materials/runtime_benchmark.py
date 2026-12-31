# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint runtime matrix. See docs/plans/materials/RUNTIME.md for invocation."""
import json
from pathlib import Path
import resource
import statistics
import sys
from time import perf_counter
import traceback

import bpy
import numpy as np
from bl_operators import material_eval as cpu, material_stack_v2 as v2, material_recipe, material_anchors
from bl_operators.paint_stack import tile_buffer

sys.path.insert(0, str(Path(__file__).parent))
from evaluation_test import write_alpha
from workflow_benchmark import device, view, activate, paint, samples, pixels


def setup(size, tiled=False):
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = size
    if tiled:
        stack.tile_list = '1001,1002,1011,1013'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    return stack


def stats(fn, repeats=3):
    times = []
    for _ in range(repeats+1):
        start = perf_counter()
        fn()
        times.append((perf_counter()-start)*1000)
    return dict(first=times[0], median=statistics.median(times[1:]), maximum=max(times[1:]),
                p95=float(np.percentile(times[1:], 95)), samples=times[1:])


def memory():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**2 if sys.platform == 'darwin' else 1024)


def stress(size, layers):
    tiled = size == 8192
    stack = setup(size, tiled)
    coverage = stack.active.coverage
    tiles = v2.tile_ids(stack)
    for tile in tiles:
        image = tile_buffer(coverage, tile)
        image.pixels[4*(33*size+tile%64)+3] = 1
    coverage.update()
    if not tiled:
        assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    for i in range(1, layers):
        assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
        stack.active.fill = True
        stack.active.color = (i/layers, .3, .1)
        if i % 4 == 1:
            v2.add_effect(stack.active, "Painted wear", anchor_uid=stack.layers[0].uid, edge_width=2)
        elif i % 4 == 2:
            stack.active.mask = stack.layers[0].mask
            stack.active.use_mask = True
    baseline = memory()
    cache = cpu.Cache(cpu_bytes=64*1024**2)
    roi = (0, 0, 513, 513) if tiled else None

    def evaluate():
        for tile in tiles:
            rgb, alpha = cpu.evaluate(stack, 'color', tile=tile, rect=roi, cache=cache)
            assert np.isfinite(rgb).all() and np.isfinite(alpha).all()
            if tiled:
                assert alpha[33, tile % 64, 0] == 1
        assert cache.cpu.used <= cache.cpu.limit

    elapsed = stats(evaluate)
    return dict(tiles=tiles, layers=layers, roi=roi, timings=elapsed, setup_peak_mib=baseline,
                peak_delta_mib=memory()-baseline, cache_peak=cache.cpu.peak, evictions=cache.cpu.evictions)


def blocks(size, layers):
    stack = setup(size)
    rng = np.random.default_rng(42)
    for i in range(layers):
        if i:
            assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
        layer = stack.active
        layer.color_settings.blend = ('MIX', 'MULTIPLY', 'OVERLAY', 'SCREEN')[i % 4]
        layer.color = rng.random(3)
        write_alpha(layer.coverage, rng.random((size, size), dtype=np.float32))
    result = {}
    original = cpu.TILE_SIZE
    try:
        for side in (128, 256, 512):
            cpu.TILE_SIZE = side
            for backend in ('CPU', 'GPU'):
                cache = cpu.Cache(cpu_bytes=0, gpu_bytes=128*1024**2)
                timings = stats(lambda: cpu.evaluate(stack, 'color', backend=backend, cache=cache))
                result[f'{backend}_{side}'] = dict(timings=timings, evictions=cache.gpu.evictions,
                                                   transfer=vars(cache.stats) if cache.stats else None)
                cache.clear()
            cache = cpu.Cache()
            result[f'warm_{side}'] = stats(lambda: cpu.evaluate(stack, 'color', cache=cache))
    finally:
        cpu.TILE_SIZE = original
    return result


def interactive(size, channels):
    stack = setup(size)
    if channels == 1:
        layer = stack.active
        layer.lock_height = layer.lock_roughness = layer.lock_metallic = True
    material_recipe.bind_maps(bpy.context, stack, ('CURVATURE',))
    v2.add_effect(stack.active, "Wear", map_role='CURVATURE', noise=.08)
    material_recipe.sync_effects(stack.active)
    material_anchors.flush()
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    activate(view(), 'Gouache').use_alpha = True
    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=2)
    region = view()['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'curve', 128)
    bpy.ops.ed.undo_push(message="Baseline")

    def current():
        return bpy.context.object.active_material.paint_stack.active

    def swap():
        assert bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1) == {'FINISHED'}

    def adjust():
        effect = current().effects[0]
        effect.threshold = .38 if effect.threshold >= .5 else .62
        assert material_anchors._step()
        swap()

    latencies, undos, refine = [], [], []
    for _ in range(6):
        ctx = view()
        start = perf_counter()
        paint(ctx, events)
        swap()
        latencies.append((perf_counter()-start)*1000)
        assert np.any(pixels(current().coverage)[3::4])
        start = perf_counter()
        assert bpy.ops.ed.undo() == {'FINISHED'}
        undos.append((perf_counter()-start)*1000)
        assert not np.any(pixels(current().coverage)[3::4])
        material_anchors.flush()
    slider = stats(adjust, repeats=5)
    for _ in range(4):
        adjust()
        start = perf_counter()
        material_anchors.flush()
        refine.append((perf_counter()-start)*1000)
    return dict(events=len(events), channels=channels, stroke_swap_ms=latencies[1:],
                stroke_p95_ms=float(np.percentile(latencies[1:], 95)), undo_ms=undos[1:],
                slider_swap_ms=slider, refine_ms=refine[1:])


def run():
    case, size, number, path = sys.argv[sys.argv.index("--")+1:]
    report = dict(case=case, size=int(size), device=device(), build=bpy.app.build_hash.decode())
    fn = {'stress': stress, 'blocks': blocks, 'interactive': interactive}[case]
    report['measurements'] = fn(int(size), int(number))
    report['peak_rss_mib'] = memory()
    report['device_end'] = device()
    with Path(path).open('x') as file:
        json.dump(report, file, indent=2)
    print("PASS matrix", case, size, number, flush=True)


def foreground():
    try:
        run()
    except Exception:
        traceback.print_exc()
    finally:
        bpy.ops.wm.quit_blender()


if __name__ == '__main__':
    if bpy.app.background:
        run()
    else:
        bpy.app.timers.register(foreground, first_interval=2)
