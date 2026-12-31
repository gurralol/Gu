# SPDX-License-Identifier: GPL-2.0-or-later
"""A late missing tile must leave all previously packed bytes and dirty buffers intact."""
from pathlib import Path
import tempfile

import bpy

mat = bpy.context.object.active_material
stack = mat.paint_stack
stack.tile_count = 2
stack.resolution = 32
assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
image = stack.active.coverage
original = [part.packed_file.data for part in image.packed_files]
assert len(original) == 2
image.tiles[0].pixels[3] = 1
image.update()
assert image.is_dirty
extra = image.tiles.new(1003)
try:
    image.pack()
except RuntimeError as error:
    print("Rejected incomplete image", error)
else:
    raise AssertionError(f"Missing tile accepted, dirty={image.is_dirty}, "
                         f"original preserved={original == [p.packed_file.data for p in image.packed_files]}")
assert image.is_dirty and image.tiles[0].pixels[3] == 1
assert [part.packed_file.data for part in image.packed_files] == original
image.tiles.remove(extra)
image.pack()
assert not image.is_dirty and len(image.packed_files) == 2
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "retry.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    image = bpy.context.object.active_material.paint_stack.active.coverage
    assert image.tiles[0].pixels[3] == 1
    # Leave tile two cold. The second pack must retain its original contents.
    image.tiles[0].pixels[3] = 0
    image.pack()
    assert len(image.packed_files) == 2 and image.packed_files[1].packed_file.data == original[1]
print("PASS incomplete tile rollback and retry")
