# SPDX-License-Identifier: GPL-2.0-or-later
"""Copy dirty tiled sources and masks without changing the last good revision."""
from pathlib import Path
import tempfile

import bpy
import numpy as np


def tiles(image):
    return [np.array(tile.pixels[:], dtype=np.float32) for tile in image.tiles]


mat = bpy.context.object.active_material
mat.node_tree.nodes.clear()
stack = mat.native_paint
stack.initialize(resolution=32)
layer = stack.add('LAYER', name="Scars")
layer.paint_rgb = True
mask = bpy.data.images.new("Mask", 32, 32, alpha=True)
stack.add('MASK', image=mask, parent_uid=layer.uid)
channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
image = bpy.data.images.new("Scars", 32, 32, alpha=True, tiled=True)
image.filepath_raw = "//Scars.<UDIM>.png"
with bpy.context.temp_override(edit_image=image):
    bpy.ops.image.tile_add(number=1003, count=1, width=32, height=32, fill=True, alpha=True)
image.pixels[0] = 0
image.update()
image.pack()
target = stack.add('TARGET', image=image, parent_uid=channel.uid)
stack.select(target.uid)
original = [part.packed_file.data for part in image.packed_files]
mask.pixels[3] = .25
for number, tile in enumerate(image.tiles):
    tile.pixels.foreach_set(np.random.default_rng(number).random(32 * 32 * 4, dtype=np.float32))
image.update()
expected = tiles(image)
extra = image.tiles.new(1004)
before = len(stack.entries), len(bpy.data.images)
try:
    bpy.ops.paint.native_layer(action='DUPLICATE', uid=layer.uid)
except RuntimeError:
    pass
else:
    raise AssertionError("Missing tile accepted")
assert before == (len(stack.entries), len(bpy.data.images))
assert stack.active_uid == target.uid
image.tiles.remove(extra)
assert bpy.ops.paint.native_layer(action='DUPLICATE', uid=layer.uid) == {'FINISHED'}
other = stack.entries[stack.active_uid]
assert other.uid != target.uid and other.image != image
assert image.is_dirty and [part.packed_file.data for part in image.packed_files] == original
assert len(stack.entries) == 8
np.testing.assert_array_equal(tiles(other.image), expected)
copy_mask = [item.image for item in stack.entries if item.kind == 'MASK'][-1]
assert mask != copy_mask and mask.pixels[:] == copy_mask.pixels[:]
image.tiles[1].pixels[3] = 0
image.update()
np.testing.assert_array_equal(tiles(other.image), expected)
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "copies.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    np.testing.assert_array_equal(tiles(stack.entries[stack.active_uid].image), expected)
print("PASS independent dirty sparse UDIM and mask duplication, rollback and reload")
