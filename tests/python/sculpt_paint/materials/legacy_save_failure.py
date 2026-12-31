# SPDX-License-Identifier: GPL-2.0-or-later
"""A late image pack error must cancel a .blend overwrite, even with no Python callback."""
from pathlib import Path
import tempfile

import bpy


def test(folder, editable):
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    stack.resolution = 32
    if editable:
        stack.tile_list = '1001,1002'
    else:
        stack.tile_count = 2
    assert bpy.ops.material.paint_stack_setup(editable=editable) == {'FINISHED'}
    first = stack.active.coverage
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    path = folder / 'legacy.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path)) == {'FINISHED'}
    original = path.read_bytes()
    first.tiles[0].pixels[3] = 1
    first.update()
    image = stack.active.coverage
    image.tiles[0].pixels[3] = 1
    image.update()
    extra = image.tiles.new(1003)
    try:
        result = bpy.ops.wm.save_mainfile()
    except RuntimeError as error:
        assert 'Cannot stage paint image' in str(error), error
    else:
        assert result == {'CANCELLED'}, result
    assert path.read_bytes() == original and image.is_dirty and first.is_dirty, (image.is_dirty, first.is_dirty)
    image.tiles.remove(extra)
    assert bpy.ops.wm.save_mainfile() == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
    assert bpy.context.object.active_material.paint_stack.active.coverage.tiles[0].pixels[3] == 1


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for editable in (False, True):
            test(Path(tmp), editable)
    print("PASS failed V1/V2 image pack cannot overwrite the last good file")
