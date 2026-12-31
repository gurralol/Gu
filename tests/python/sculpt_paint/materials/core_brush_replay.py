# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with -- <Core pack> [new report.json]. Replays pressure on each actual bundled brush."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from bl_operators import material_pack as pack, material_shelf as shelf
from bl_operators.material_shelf_preview import encode_png

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stylized'))
from strokes import setup, paint, pixels, samples


def replay(root, report=None, *, expected=20):
    digest = pack.file_digest(root/'pack.json')
    records = shelf.checked_pack(root, refresh=True)['items']
    brushes = [item for item in records if item['kind'] == 'brush']
    assert len(brushes) == expected > 0
    results = {}
    for projected in (False, True):
        size = 512
        # A mixer needs variation within the dab footprint to make its transfer visible.
        data = np.ones((size, size, 4), dtype=np.float32)
        data[:, :size//2, :3] = [.55, .28, .12]
        data[:, ::4, :3] = [.1, .2, .5]
        cards = []
        for item in brushes:
            # Undo can invalidate an editor context and the canvas ID. Build a fresh one.
            ctx, canvas, transform = setup(size, False, projected, diameter=96)
            bpy.ops.preferences.asset_library_add(directory=str(root), name='Offline Core')
            lib = next(l for l in bpy.context.preferences.filepaths.asset_libraries
                       if l.path and Path(l.path).resolve() == root)
            ref = reference(lib, item)
            with bpy.context.temp_override(**ctx):
                result = bpy.ops.material.paint_asset(**ref) if projected else bpy.ops.brush.asset_activate(**ref)
                assert result == {'FINISHED'}
            brush = bpy.context.tool_settings.image_paint.brush
            assert brush.name == item['title'] and brush.mask_texture.image.packed_file
            canvas.pixels.foreach_set(data.ravel())
            canvas.update()
            bpy.ops.ed.undo_push(message="Striped canvas")
            before = pixels(canvas)
            events = samples(transform, 'curve', 96)
            for n, event in enumerate(events):
                event['pressure'] = .1 + .9*n/(len(events)-1)
            paint(ctx, events)
            after = pixels(canvas)
            count = int(np.count_nonzero(before != after))
            print("PRESSURE", projected, item['title'], count, flush=True)
            assert count > 10, item['title']
            results.setdefault(item['id'], {})['3D' if projected else '2D'] = count
            rgb = after.reshape(256, 2, 256, 2, 4)[:, :, :, :, :3].mean(axis=(1, 3))
            cards.append(rgb)
            assert bpy.ops.ed.undo() == {'FINISHED'}
            canvas = bpy.data.images["Canvas"]
            np.testing.assert_array_equal(before, pixels(canvas))
        if report:
            columns = 4 if expected == 20 else 5
            cards.extend(np.zeros_like(cards[0]) for _ in range(-len(cards) % columns))
            sheet = np.vstack([np.hstack(cards[i:i+columns])
                               for i in range(len(cards)-columns, -1, -columns)])
            suffix = '-3D.png' if projected else '-2D.png'
            with report.with_name(report.stem + suffix).open('xb') as out:
                out.write(encode_png(sheet))
    assert digest == pack.file_digest(root/'pack.json')
    return dict(items=results, index_sha256=digest)


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:]
    report = replay(Path(args[0]).resolve(), Path(args[1]) if len(args) > 1 else None)
    if len(args) > 1:
        with Path(args[1]).open('x') as out:
            json.dump(report, out, indent=2)
    print("PASS 20 local brushes across 2D and 3D editors")
