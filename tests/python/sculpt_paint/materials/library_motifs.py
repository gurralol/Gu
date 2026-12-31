# SPDX-License-Identifier: GPL-2.0-or-later
"""Check all profiles and their round trip through two shelf destinations."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_motifs as motifs, material_pack as pack
from bl_operators import material_publish as library, material_shelf as shelf
from bl_operators.material_nodes import Context, OPERATIONS

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference


def check_profiles():
    op = OPERATIONS['MOTIF']
    params = {name: p.default for name, p in op.params.items()}
    ctx = Context(127, 93)
    warp = ctx.uv()[..., :1]*.03
    samples = set()
    for i, key in enumerate(motifs.PROFILES):
        settings = dict(params, Profile=key, Columns=3, Rows=5, Stagger=.35,
                        Direction=op.params['Direction'].choices[i % 4])
        first = op.fn(ctx, {'Warp': warp}, settings)['Height']
        assert np.isfinite(first).all() and first.shape == warp.shape
        assert first.max() <= 1.01 and first.min() >= 0. and first.std() > .02, key
        np.testing.assert_array_equal(first, op.fn(ctx, {'Warp': warp}, settings)['Height'])
        samples.add(first.tobytes())
    assert len(samples) == len(motifs.PROFILES)
    try:
        op.fn(Context(127, 93, budget=1000), {'Warp': warp}, params)
    except ValueError:
        pass
    else:
        raise AssertionError("Low-memory evaluation was accepted")
    print("PASS", len(samples), "distinct profiles, narrow budget, repeatability and non-square output")


def check_pack(root):
    from bl_operators import material_shelf_core as core
    material = bpy.data.materials.new('Fixed plate')
    material.metallic = .68
    for role in ('color', 'roughness', 'height'):
        texture = material.node_tree.nodes.new('ShaderNodeTexImage')
        texture.label = role
        texture.image = bpy.data.images.new(role, 32, 32)
        texture.image.pixels.foreach_set(np.full(32*32*4, .58, np.float32))
        texture.image.pack()
    pack.write_asset(root, 'zinc', 'base', material, 'Material Paint/Materials', features=[core.MAPSET])
    for kind, channel in [('generator', 'mask'), ('pattern', 'color')]:
        tree = md.new('Lace ' + kind)
        motif = md.add(tree, 'MOTIF', Profile='LACE', Columns=10, Rows=10)
        md.expose(motif, 'Width', name="Thread Width", minimum=.025, maximum=.2)
        if channel == 'color':
            ramp = md.add(tree, 'GRADIENT_MAP')
            md.link(tree, motif, 'Height', ramp, 'Value')
            md.output(tree, ramp, 'Color', channel)
        else:
            md.output(tree, motif, 'Height', channel)
        library.write(root, tree, uid='lace-'+kind, kind=kind)
    report = pack.build_pack(root)
    ctx = bpy.context
    registered = shelf.register_library(ctx, root)
    ctx.object.active_material.paint_stack.resolution = 96
    bpy.ops.paint.texture_paint_toggle()
    for item in reversed(report['items']):
        assert bpy.ops.material.paint_asset(**reference(registered, item)) == {'FINISHED'}
        if item['kind'] == 'base':
            assert abs(ctx.object.active_material.paint_stack.active.metallic - .68) < .001
    layer = ctx.object.active_material.paint_stack.active
    assert layer['graph_kind'] == 'material' and library.graph_type(layer['graph_source']) == 'pattern'
    assert layer.effects[-1]['graph_kind'] == 'mask'
    assert library.graph_type(layer.effects[-1]['graph_source']) == 'generator'
    print('PASS published pattern and generator targeting an editable mask')


check_profiles()
with tempfile.TemporaryDirectory() as work:
    check_pack(Path(work))
