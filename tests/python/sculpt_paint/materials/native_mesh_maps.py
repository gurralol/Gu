# SPDX-License-Identifier: GPL-2.0-or-later
"""Native thresholded and direct map masks from independent packed mesh bakes."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_eval, material_stack_v2, paint_maps
from bl_operators.material_bake import map_key
from bl_operators.paint_stack import tile_buffer

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from native_eval import evaluate
import native_import


def test(tiles, folder):
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 64
    stack.tile_list = ','.join(map(str, tiles))
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.height = -.4
    layer.lock_height = False
    rng = np.random.default_rng(16)
    originals = {}
    for number in tiles:
        for role in ('AO', 'CURVATURE', 'CAVITY'):
            values = rng.random((64, 64, 4), dtype=np.float32)
            values[..., 0] = values[..., 0]*1.3 - .15
            values[:4, :, 3] = 0
            values[4:30, :, 3] = 1
            entry = stack.maps.add()
            entry.name = map_key(role, number)
            entry.image = paint_maps.packed_map(role, values, channel_packed=True)
            entry.stale = False
            originals[role, number] = values.ravel()
    add = material_stack_v2.add_effect
    add(layer, "Wear", map_role='CURVATURE', strength=.8, threshold=.65, width=.45,
        edge_width=3, noise=.71, seed=7, scale=9.6)
    add(layer, "Cavities", map_role='CAVITY', threshold=.35, width=0, invert=True, operation='ADD', mix=.63)
    add(layer, "AO", kind='MAP', map_role='AO', invert=True, mix=.8)
    add(layer, "AO twice", kind='MAP', map_role='AO', mix=.2, operation='MAX')
    entry.stale = True
    assert any("CAVITY" in msg for msg in native_import.issues(mat))
    entry.stale = False
    reference = {}
    for number in tiles:
        for role in ('color', 'height'):
            values, alpha = material_eval.evaluate(stack, role, tile=number, backend='CPU')
            reference[role, number] = np.concatenate((values, alpha), -1)
            assert not np.any(alpha[:4]) and np.any(alpha[4:])
    copy = native_import.convert_copy(mat)
    bpy.context.object.active_material = copy
    saved = {}
    for (role, number), expected in reference.items():
        data = saved[role, number] = evaluate(role, 13, tile=number)
        np.testing.assert_array_equal(evaluate(role, tile=number), data)
        if role == 'height':
            data = data[..., (0, 3)]
        np.testing.assert_allclose(data, expected, rtol=0, atol=1e-5)
    sources = {}
    for item in copy.native_paint.entries:
        if item.kind != 'TARGET' or not item.role:
            continue
        assert item.locked
        assert sources.setdefault(item.role, item.image) == item.image
        assert len(item.image.packed_files) == len(tiles)
        for number in tiles:
            assert item.image != stack.maps[map_key(item.role, number)].image
            np.testing.assert_array_equal(tile_buffer(item.image, number).pixels[:], originals[item.role, number])
    assert len(sources) == 3
    path = str(folder / "maps.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for (role, number), data in saved.items():
        np.testing.assert_array_equal(evaluate(role, tile=number), data)
    print("PASS packed maps, UV validity, levels, inversion, edge, stale rejection and reload", tiles)


with tempfile.TemporaryDirectory() as tmp:
    for tiles in ((1001,), (1001, 1011)):
        test(tiles, Path(tmp))
