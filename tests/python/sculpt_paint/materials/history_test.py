# SPDX-License-Identifier: GPL-2.0-or-later
import tempfile
from pathlib import Path
import bpy
import numpy as np
from bl_operators import material_history as h, material_stack_v2 as v2


def stack():
    return bpy.context.object.active_material.paint_stack


def original():
    stack().resolution = 64
    stack().tile_list = "1001,1011"
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack().active
    layer.locked = True
    assert bpy.ops.material.paint_record() == {'CANCELLED'}
    layer.locked = False
    assert h.source(layer) == "Raster only"
    target = layer.coverage
    h.tile_buffer(target, 1011).pixels[7] = .7
    target.update()
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    base = target[h.KEY]['base']
    token = target[h.KEY]["start"]
    assert token == h.signature(base) and base["_gu_paint_lock"]
    h.tile_buffer(target, 1011).pixels[7] = 0.
    target.update()
    assert h.signature(target) != token and h.signature(base) == token
    target.pack()
    bpy.ops.material.paint_record()
    assert h.source(layer) == "Paused"
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    layer.edit_mask = True
    assert h.source(layer) == "Raster only"
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert layer.mask[h.KEY]['base'] != base
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder)/"start.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    layer = stack().active
    assert h.source(layer) == "Recorded"
    assert h.signature(layer.coverage[h.KEY]['base']) == token
    copy = v2.local_copy(bpy.context, stack().id_data)
    copy.paint_stack.active.mask[h.KEY]["count"] = 3
    assert layer.mask[h.KEY]["count"] == 0


if __name__ == "__main__":
    original()
    print("PASS immutable source and independent histories")
