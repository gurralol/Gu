# SPDX-License-Identifier: GPL-2.0-or-later
"""Convert a raster veil, straight channel planes and shared clipping shape."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_flatten as flatten, paint_stack

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from surface_tools_test import setup
from backend_corpus import maps
from native_eval import compare
import native_import


def raster():
    obj = setup()
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    layer = stack.active
    layer.fill = True
    layer.color = (.8, .4, .7)
    layer.height = -.2
    flatten.rasterize(stack, 'RASTER')
    layer = stack.active
    for role, im in flatten.stored(layer).items():
        values = np.array(im.pixels[:], dtype='f').reshape(-1, 4)
        values[:, 3] = .7 if role == 'signal' else .2
        im.pixels.foreach_set(values.ravel())
        im.update()
        im.pack()
    paint_stack.append_layer(mat, paint_stack.principled(mat))
    stack.active.clip = stack.active.fill = True
    stack.active.color = (0, 1, 0)
    stack.active.opacity = .65
    expected = dict(maps(mat))
    result = native_import.convert_copy(mat)
    assert obj.active_material == mat and not mat.native_paint.version
    sources = set(flatten.stored(layer).values())
    assert all(e.image not in sources for e in result.native_paint.entries)
    gate = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'weight_color')
    gate.operation = 'ADD'
    assert any('weight_color' in issue for issue in native_import.issues(mat))
    gate.operation = 'MULTIPLY'
    obj.active_material = result
    for role, values in expected.items():
        compare(role, values)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'raster.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, values in expected.items():
            compare(role, values)
    print("PASS independent raster channels, clipping, damaged weight refusal, source isolation and reload")


raster()
