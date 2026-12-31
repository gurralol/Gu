# SPDX-License-Identifier: GPL-2.0-or-later
"""Match graph output to paint, including layer insertion, masks, regenerating and reloading."""
from pathlib import Path
import tempfile
import bpy
import numpy as np
from bl_operators import material_designer as md, material_eval as ev, material_graph_paint as gp
from bl_operators import material_channels, material_graph

ctx = bpy.context
tree = md.new("Glazed")
base = md.add(tree, "COLOR", R=.8, G=.5, B=.25)
control = md.expose(base, 'G', name="Glaze", minimum=0., maximum=1.)
key = control.uid
md.output(tree, base, 0, 'color')
for role, value in {'roughness': .6, 'metallic': .23, 'height': -.2, 'ao': .9, 'opacity': .7}.items():
    md.output(tree, md.add(tree, "CONSTANT", Value=value), 0, role)
md.output(tree, md.add(tree, "COLOR", R=.5, G=.5, B=1.), 0, 'normal')
md.output(tree, base, 0, 'emission')
expected = md.evaluate(tree, 64, 64)
layer = md.apply(ctx, tree, resolution=64)
stack = layer.id_data.paint_stack


def compare(stack, expected):
    channels = ev.evaluate_all(stack)
    material_channels.evaluate(stack, 1001, channels, combine_height=False)
    for name, (pixels, alpha) in channels.items():
        np.testing.assert_allclose(pixels, expected[name][..., :pixels.shape[-1]], atol=2.e-6, err_msg=name)
        np.testing.assert_array_equal(alpha, 1.)


compare(stack, expected)
layer[key] = .25
gp.refresh(ctx, layer)
expected = md.evaluate(tree, 64, 64, overrides={key: .25})
compare(stack, expected)
assert control.value == .5
layer.coverage.pixels[3] = 0.
gp.refresh(ctx, layer)
assert layer.coverage.pixels[3] == 0.
layer.coverage.pixels[3] = 1.
layer.coverage.pack()
mask = md.new("Edges")
md.output(mask, md.add(mask, 'MESH_MAP', Role='CURVATURE'), 'Value', 'mask')
layer = md.apply(ctx, mask, kind='mask')
stack = layer.id_data.paint_stack
maps = gp.maps_for(ctx, stack, {'CURVATURE'})
np.testing.assert_allclose(ev.effective_mask(stack, layer), md.evaluate(mask, 64, 64, maps=maps)['mask'][..., 0],
                           atol=1e-6)
assert layer.get("graph_source") == tree
old = layer.id_data
try:
    md.apply(ctx, tree, kind='fill', channel="unknown")
    raise AssertionError("Invalid fill accepted")
except ValueError:
    assert ctx.object.active_material == old
layer = md.apply(ctx, tree, kind='fill', channel='color')
assert len(layer.id_data.paint_stack.layers) == 2
source = md.new("Filter")
md.output(source, md.add(source, 'SOURCE'), 0, 'color')
layer = md.apply(ctx, source, kind='filter')
stack = layer.id_data.paint_stack
np.testing.assert_allclose(ev.evaluate(stack, 'color')[0], md.evaluate(tree, 64, 64)['color'][..., :3])
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / 'applied.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    stack = ctx.object.active_material.paint_stack
    assert stack.layers[0][key] == .25
    gp.refresh(ctx, stack.active)
    np.testing.assert_allclose(ev.evaluate(stack, 'color')[0][0, 0], (.8, .5, .25), atol=1.e-6)
print("PASS graph paint")
