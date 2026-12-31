# SPDX-License-Identifier: GPL-2.0-or-later
"""Reopen the completed clay exercise in a clean background Blender with -- FOLDER."""
from pathlib import Path
import sys

import bpy
import numpy as np
from bl_operators import material_designer as md, material_output, material_publish
from bl_operators.material_graph import pixels

sys.path.insert(0, str(Path(__file__).parent))
from steel_delivery import load_exr, read_png, png_codes, encoded_normal


def verify(folder):
    assert bpy.ops.wm.open_mainfile(filepath=str(folder/'Glazed Clay.blend'), load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.paint_stack
    assert len(stack.layers) == 2 and stack.active.mask.packed_file
    coverage = pixels(stack.active.mask)[..., 3]
    assert np.count_nonzero(coverage < .5) > 500 and np.count_nonzero(coverage == 1.) > 500
    source = stack.layers[0]['graph_source']
    size = stack.resolution
    original = md.evaluate(source, size, size)
    library = material_publish.load(folder/'Glaze/Source', 'local-graph')
    assert library != source
    params = {p.name: p.uid for p in md.parameters(library)}
    assert set(params) == {'Crack Density', 'Glaze'}
    loaded = md.evaluate(library, size, size)
    for name in ('color', 'height', 'roughness'):
        frozen = pixels(load_exr(folder/'Glaze/Frozen'/(name+'.exr')))
        np.testing.assert_allclose(frozen[..., :loaded[name].shape[2]], loaded[name], atol=1e-5, rtol=0)
        np.testing.assert_array_equal(original[name], loaded[name])
    for key, value in (('Crack Density', 34), ('Glaze', .45)):
        changed = md.evaluate(library, size, size, overrides={params[key]: value})
        assert np.max(np.abs(changed['color']-original['color'])) > .1
    fields = material_output.evaluate_tile(stack, 1001, packed=True)
    color, alpha = fields['color']
    gold = np.asarray(stack.active.color)
    expected = original['color'][..., :3]*coverage[..., None] + gold*(1-coverage[..., None])
    np.testing.assert_allclose(color, expected, atol=1.e-5, rtol=0)
    rgba = np.concatenate((color, alpha), axis=2)
    height = fields['height'][0][..., 0]
    orm = np.ones_like(rgba)
    orm[..., 1] = fields['roughness'][0][..., 0]
    orm[..., 2] = fields['metallic'][0][..., 0]
    for name, result in dict(color=rgba, height=np.dstack((height, height, height, alpha)),
                             orm=orm, normal=encoded_normal(stack, height)).items():
        path, = (folder/'Painted').glob('*/'+name+'.png')
        np.testing.assert_allclose(read_png(path, size), png_codes(name, result), atol=1, rtol=0)
    print("PASS independent clay reopen, exposed settings, source, frozen EXRs, gold mask and four PNGs")


verify(Path(sys.argv[-1]))
