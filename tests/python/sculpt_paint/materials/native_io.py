# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in background with -- OUTPUT.json [SIZE] to measure one dirty tile vs every tile."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np


def benchmark(folder, size):
    stack = bpy.context.object.active_material.native_paint
    stack.initialize(resolution=size)
    layer = stack.add('LAYER')
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    image = bpy.data.images.new('Sparse', size, size, alpha=True, tiled=True)
    image.filepath_raw = str(folder / "Sparse.<UDIM>.png")
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1011, width=size, height=size, fill=True, alpha=True)
    rng = np.random.default_rng(42)
    pixels = np.empty(size * size * 4, np.float32)

    def checksum(tile):
        tile.pixels.foreach_get(pixels)
        return hashlib.sha256(pixels).digest()

    for tile in image.tiles:
        tile.pixels.foreach_set(rng.random(pixels.size, dtype=np.float32))
    image.update()
    image.pack()
    uid = stack.add('TARGET', image=image, parent_uid=channel.uid).uid
    path = str(folder / 'sparse.blend')
    bpy.context.preferences.filepaths.save_version = 0
    samples = {}
    for step in range(6):
        for kind in ('patch', 'dense'):
            if kind == 'patch':
                # A single dab footprint, retaining the original quantized pixels elsewhere.
                tile = image.tiles[0]
                tile.pixels.foreach_get(pixels)
                pixels.reshape(size, size, 4)[:128, :128] = rng.random((128, 128, 4), dtype=np.float32)
                tile.pixels.foreach_set(pixels)
            else:
                for tile in image.tiles:
                    tile.pixels.foreach_set(rng.random(pixels.size, dtype=np.float32))
            image.update()
            expected = [checksum(t) for t in image.tiles]
            assert image.is_dirty
            start = perf_counter()
            assert bpy.ops.wm.save_as_mainfile(filepath=path, compress=False) == {'FINISHED'}
            saved = perf_counter()
            assert not image.is_dirty
            assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
            opened = perf_counter()
            image = bpy.context.object.active_material.native_paint.entries[uid].image
            assert [checksum(t) for t in image.tiles] == expected
            decoded = perf_counter()
            for label, value in (('save', saved-start), ('open', opened-saved), ('read', decoded-opened)):
                samples.setdefault(kind + '_' + label, []).append(1000 * value)
    return {key: dict(median=float(np.median(values[1:])), p95=float(np.percentile(values[1:], 95)),
                      samples=values) for key, values in samples.items()}


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    size = int(args[1]) if len(args) > 1 else 2048
    with tempfile.TemporaryDirectory() as tmp:
        result = benchmark(Path(tmp), size)
    with Path(args[0]).open('x') as out:
        json.dump(dict(build=bpy.app.build_hash.decode(), size=size, timings_ms=result), out, indent=2)
    print("PASS tiled saves", {key: round(value['median'], 1) for key, value in result.items()})
