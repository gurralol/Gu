# SPDX-License-Identifier: GPL-2.0-or-later
"""New canvases inherit sparse UDIMs and save all edited sibling tiles."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

material = bpy.context.object.active_material
material.node_tree.nodes.clear()
stack = material.native_paint
stack.initialize(resolution=64)
layer = stack.add('LAYER')
channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
original = bpy.data.images.new("Base", 64, 64, alpha=True, tiled=True)
original.filepath_raw = "//base.<UDIM>.png"
with bpy.context.temp_override(edit_image=original):
    for number in (1004, 1012):
        assert bpy.ops.image.tile_add(number=number, count=1, width=64, height=64, fill=True,
                                      alpha=True, color=(0, 0, 0, 0)) == {'FINISHED'}
original.pixels[0] = 0
original.update()
original.pack()
stack.select(stack.add('TARGET', image=original, parent_uid=channel.uid).uid)
saved = [part.packed_file.data for part in original.packed_files]


def add(action, **kwargs):
    assert bpy.ops.paint.native_layer(action=action, **kwargs) == {'FINISHED'}
    item = stack.entries[stack.active_uid]
    image = item.image
    assert image.source == 'TILED' and len(image.packed_files) == 3
    assert [tile.number for tile in image.tiles] == [1001, 1004, 1012]
    for tile in image.tiles:
        np.testing.assert_array_equal(tile.pixels[:], 1 if action == 'MASK' else 0)
    return item


color = add('PAINT')
owner = stack.entries[color.parent_uid].parent_uid
mask = add('MASK', uid=owner)
height = add('CANVAS', channel='height', uid=owner)
assert height.image.is_float
sources = {}
results = {}
for item in (color, mask, height):
    sources[item.uid] = []
    for index, tile in enumerate(item.image.tiles):
        values = np.random.default_rng(index).random(64 * 64 * 4, dtype=np.float32)
        if item == height:
            values[0::4] -= .5
        tile.pixels.foreach_set(values)
        sources[item.uid].append(np.array(tile.pixels[:]))
    item.image.update()
for tile in original.tiles:
    for role in ('color', 'height'):
        results[role, tile.number] = evaluate(role, tile=tile.number)
assert saved == [part.packed_file.data for part in original.packed_files]
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "sparse.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    for uid, expected in sources.items():
        image = stack.entries[uid].image
        np.testing.assert_array_equal([tile.pixels[:] for tile in image.tiles], expected)
    for (role, tile), value in results.items():
        np.testing.assert_array_equal(evaluate(role, tile=tile), value)
print("PASS sparse paint, mask and signed height creation, every tile edited and cold read")
