# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the change-resolution transaction with -- large for a 4K round trip."""
from pathlib import Path
import sys
import tempfile
import bpy
import numpy as np
from bl_operators import material_strokes as strokes, material_history as h, material_resolution as res
from bl_operators import material_designer as md, material_eval

ctx = bpy.context


def make(size):
    bpy.ops.wm.read_factory_settings()
    mat = ctx.object.active_material
    mat.paint_stack.resolution = size
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.paint.texture_paint_toggle()
    stack = ctx.object.active_material.paint_stack
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    tx = strokes.describe(ctx, stack, stack.active, seed=3)
    tx.update(space='UV', origin=[0., 0.], scale=[1., 1.], diameter=11)
    tx['samples'] = [strokes.sample((x, 50+x*.1), .8, seconds=x*.01) for x in range(10, 90)]
    h.commit(stack, stack.active, stack.active.coverage, tx)
    bpy.ops.paint.texture_paint_toggle()
    return stack


def recorded(large):
    small, big = (1024, 4096) if large else (64, 128)
    expected = h.signature(make(big).active.coverage)
    stack = make(small)
    token = h.signature(stack.active.coverage)
    start = len(bpy.data.images)
    ticks = iter((False, False, True))
    try:
        res.resize(ctx, big, cancel=lambda: next(ticks))
    except ValueError as ex:
        assert 'Cancelled' in str(ex)
    else:
        raise AssertionError("Cancellation ignored")
    assert len(bpy.data.images) == start and ctx.object.active_material == stack.id_data
    result = res.resize(ctx, big)
    assert h.signature(stack.active.coverage) == token
    assert h.signature(result.active.coverage) == expected
    assert result.active.coverage[h.KEY]['base'].size[0] == small
    assert bpy.ops.material.stroke_edit(action='TOGGLE') == {'FINISHED'}
    assert not h.pixels(result.active.coverage).any()
    assert bpy.ops.material.stroke_edit(action='TOGGLE') == {'FINISHED'}
    assert h.signature(res.resize(ctx, small).active.coverage) == token
    print("PASS independent Draw", small, big, small)


def raster_graph():
    bpy.ops.wm.read_factory_settings()
    tree = md.new("Preview")
    node = md.add(tree, "COLOR", R=.8, G=.5, B=.25)
    md.output(tree, node, 0, 'color')
    layer = md.apply(ctx, tree, resolution=64)
    layer.coverage.pixels[3] = 0.
    layer.coverage.update()
    token = h.signature(layer.coverage)
    result = res.resize(ctx, 128)
    assert material_eval.evaluate(result, 'color')[0].shape == (128, 128, 3)
    assert h.signature(res.resize(ctx, 64).active.coverage) == token
    bpy.ops.wm.read_factory_settings()
    ctx.object.active_material.paint_stack.resolution = 64
    bpy.ops.material.apply_steel()
    assert ctx.object.active_material.paint_stack.maps
    result = res.resize(ctx, 96)
    assert all(m.image.size[0] == 96 and not m.stale for m in result.maps)
    assert np.isfinite(material_eval.evaluate(result, 'color')[0]).all()
    with tempfile.TemporaryDirectory() as work:
        path = str(Path(work)/"Steel.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    assert ctx.object.active_material.paint_stack.resolution == 96
    print("PASS graph and steel")


def repeated_slots():
    stack = make(64)
    obj = ctx.object
    name = stack.id_data.name
    obj.data.materials.append(stack.id_data)
    obj.data.polygons[0].material_index = 1
    original = obj.active_material
    ticks = iter([False, True])
    try:
        res.resize(ctx, 128, cancel=lambda: next(ticks))
    except ValueError:
        pass
    assert all(s.material == original for s in obj.material_slots)
    resized = res.resize(ctx, 128)
    assert all(s.material == resized.id_data for s in obj.material_slots)
    assert resized.id_data.name == name and resized.uid == stack.uid
    other = obj.copy()
    ctx.collection.objects.link(other)
    local = res.resize(ctx, 96)
    assert all(s.material == local.id_data for s in obj.material_slots)
    assert other.active_material == resized.id_data and local.uid != resized.uid


def projected_maps():
    from bl_operators import material_bake, material_recipe, paint_maps

    bpy.ops.wm.read_factory_settings()
    mat = material_recipe.apply_base(ctx, resolution=32)
    opts = ctx.scene.material_bake
    for role in material_bake.MAPS:
        setattr(opts, material_bake.switch(role), role in {'HEIGHT', 'DISPLACEMENT'})
    high = ctx.object.copy()
    high.name = "Offset"
    high.scale *= 1.025
    ctx.collection.objects.link(high)
    opts.high = high
    material_bake.bake(ctx)
    assert 'RAY_ERRORS' in mat.paint_stack.maps
    original = [(m.signature, m.image, m.stale) for m in mat.paint_stack.maps]
    opts.high = None
    assert bpy.ops.material.paint_resolution(size=64) == {'CANCELLED'}
    opts.high = high
    opts.front += .04
    assert bpy.ops.material.paint_resolution(size=64) == {'CANCELLED'}
    assert ctx.object.active_material == mat
    assert [(m.signature, m.image, m.stale) for m in mat.paint_stack.maps] == original
    opts.property_unset('front')
    stack = res.resize(ctx, 64)
    assert len(stack.maps) == 3 and 'RAY_ERRORS' in stack.maps
    assert all(not m.stale and m.image.size[0] == 64 for m in stack.maps)
    values = paint_maps.map_values(stack, 'HEIGHT')
    assert np.max(values[..., 0]) > .02
    opts.high = None
    material_bake.bake(ctx)
    stack = res.resize(ctx, 96)
    assert 'RAY_ERRORS' not in stack.maps and all(not m.stale for m in stack.maps)
    print("PASS projection diagnostics, removed high source, changed ray settings and intentional rebake")


projected_maps()
recorded('large' in sys.argv)
repeated_slots()
raster_graph()
