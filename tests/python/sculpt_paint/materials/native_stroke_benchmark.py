# SPDX-License-Identifier: GPL-2.0-or-later
"""Background projection, cached channel refresh and undo. Run with -- SIZE PATH.jsonl."""
import json
from pathlib import Path
import resource
import sys
from time import perf_counter

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_brush import view, samples, activate, paint, pixels

CHANNELS = ('color', 'roughness', 'metallic', 'height')


def stack():
    return bpy.context.object.active_material.native_paint


def add_layer(size, tiles):
    data = stack()
    layer = data.add('LAYER')
    layer.paint_rgb = True
    for role, value in zip(CHANNELS, (.75, .32, .62, -.5), strict=True):
        channel = data.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (value, value, value, 1)
        if role != 'color':
            continue
        image = bpy.data.images.new("Source", size, size, alpha=True, tiled=len(tiles) > 1)
        image.generated_color = (0, 0, 0, 0)
        if len(tiles) > 1:
            image.filepath_raw = "//Source.<UDIM>.png"
            with bpy.context.temp_override(edit_image=image):
                for tile in tiles[1:]:
                    assert bpy.ops.image.tile_add(number=tile, count=1, width=size, height=size,
                                                   fill=True, alpha=True, color=(0, 0, 0, 0)) == {'FINISHED'}
            image.pixels[0] = 0
            image.update()
        data.select(data.add('TARGET', image=image, parent_uid=channel.uid).uid)


def output(role, tile, reuse):
    name = f"Cached {role} {tile}" if reuse else "Fresh"
    assert bpy.ops.paint.native_evaluate(output=name, reuse=reuse, block=128, channel=role,
                                         tile=tile, report_blocks=reuse) == {'FINISHED'}
    return bpy.data.images[name]


def elapsed(start):
    return 1000 * (perf_counter() - start)


def measure(size, tiles, layers, channels, log):
    names = CHANNELS[:channels]
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    stack().select(stack().active_uid)
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'curve', 128)
    bpy.ops.ed.undo_push(message="Benchmark")

    def refresh():
        start = perf_counter()
        for role in names:
            for tile in tiles:
                output(role, tile, True)
        return elapsed(start)

    cold = refresh()
    times = []
    for trial in range(6):
        ctx = view()
        start = perf_counter()
        paint(ctx, events)
        brush = elapsed(start)
        changed = refresh()
        if trial == 5:
            full = 0
            for role in names:
                for tile in tiles:
                    start = perf_counter()
                    fresh = output(role, tile, False)
                    full += elapsed(start)
                    expected = pixels(fresh)
                    bpy.data.images.remove(fresh)
                    actual = pixels(output(role, tile, True))
                    np.testing.assert_array_equal(expected, actual)
                    if tile == 1001 and layers == 1:
                        assert np.any(actual[3::4] > 0), "Missed canvas"
                    if tile != 1001:
                        assert not np.any(actual[3::4]), "Untouched tile changed"
                    del actual, expected
        start = perf_counter()
        assert bpy.ops.ed.undo() == {'FINISHED'}
        undo = elapsed(start)
        restored = refresh()
        times.append([brush, changed, undo, restored])
    source = stack().entries[stack().active_uid].image
    assert not np.any(pixels(source)[3::4]), "Undo changed the source"
    for role in names:
        for tile in tiles:
            bpy.data.images.remove(bpy.data.images[f"Cached {role} {tile}"])
    bpy.ops.paint.texture_paint_toggle()
    stats = dict(size=size, tiles=tiles, layers=layers, channels=channels,
                 build=bpy.app.build_hash.decode(), cold_ms=cold, full_ms=full, samples_ms=times,
                 median_ms=np.median(times[1:], axis=0).tolist(),
                 p95_ms=np.percentile(times[1:], 95, axis=0).tolist(),
                 peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    print(json.dumps(stats), file=log, flush=True)
    print("PASS", size, layers, channels, stats['median_ms'], flush=True)


def run(size, path):
    bpy.context.preferences.experimental.use_3d_texture_paint = False
    bpy.context.object.active_material.node_tree.nodes.clear()
    stack().initialize(resolution=size)
    tiles = (1001, 1011) if size == 8192 else (1001,)
    limit = 1 if size == 8192 else 50
    with path.open('x') as log:
        for i in range(1, limit + 1):
            add_layer(size, tiles)
            if i in (1, 8, 20, 50):
                measure(size, tiles, i, 1, log)
                if size == 2048:
                    measure(size, tiles, i, 4, log)
            if i < limit:
                # The current top stays transparent until the next test. Every
                # lower layer has nonzero coverage and a unique resident image.
                image = stack().entries[stack().active_uid].image
                data = np.empty((size * size, 4), dtype=np.float32)
                data[:] = ((i % 7) / 7, .3, .7, .15)
                image.pixels.foreach_set(data.ravel())
                image.update()
                del data


run(int(sys.argv[-2]), Path(sys.argv[-1]))
