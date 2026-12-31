# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end sparse UDIM and irregular source image checks."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_graph_paint, material_eval
from bl_operators import material_output, material_graph, paint_export, paint_stack, material_view

TILES = (1003, 1015, 1031)


def setup(numbers=TILES, size=48):
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = size
    stack.tile_list = ','.join(map(str, reversed(numbers)))
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert paint_stack.tile_numbers(stack) == numbers
    return stack


def coverage(stack, layer, tile):
    return paint_stack.coverage_alpha(layer.coverage, stack.resolution, tile)


def test(folder):
    ctx = bpy.context
    op = bpy.ops.material
    stack = setup()
    layer = stack.active
    layer.color_settings.pattern = 'STRIPES'
    layer.color_settings.scale = 3.65
    layer.color = (.82, .68, .01)
    assert op.paint_layer_mask() == {'FINISHED'}
    for tile in TILES:
        assert paint_stack.tile_size(stack, tile) == (48, 48)
        assert op.paint_udim(tile=str(tile)) == {'FINISHED'}
        assert material_view.target(ctx.object)[-1] == tile
        buf = paint_stack.tile_buffer(layer.coverage, tile)
        buf.pixels.foreach_set(np.full(48*48*4, .25*(1+TILES.index(tile)), np.float32))
    layer.coverage.update()
    assert op.paint_stack_pack() == {'FINISHED'}
    assert set(f.tile_number for f in layer.coverage.packed_files) == set(TILES)
    assert op.paint_output_add(role='emission') == {'FINISHED'}
    img = bpy.data.images.new('Rectangular', 7, 3, float_buffer=True, alpha=True)
    data = np.ones((3, 7, 4), np.float32)
    data[:, :, 0] = np.linspace(.125, .875, 7)
    img.pixels.foreach_set(data.ravel())
    img.update()
    img.pack()
    item = layer.material_outputs['emission']
    item.source = 'IMAGE'
    item.image = img
    ref = {n: material_output.evaluate_tile(stack, n) for n in TILES}
    for n in TILES:
        glow = ref[n]['emission'][0]
        np.testing.assert_allclose(glow[0, 0, 0], .125*coverage(stack, layer, n)[0, 0])
        np.testing.assert_allclose(glow[-1, -1, 0], .875*coverage(stack, layer, n)[0, 0])
    assert np.abs(ref[1003]['color'][0]-ref[1015]['color'][0]).max() > .1
    group = material_output.show_preview(stack, 'MATERIAL')
    for n in TILES:
        for role, (values, alpha) in ref[n].items():
            actual = material_eval._read(group.nodes[role].image, 48, n)
            np.testing.assert_allclose(actual[..., :values.shape[-1]], values, atol=1e-5)
    material_output.close_preview(stack.id_data)
    assert op.paint_flatten_copy(action='MERGE') == {'FINISHED'}
    assert op.paint_stack_pack() == {'FINISHED'}
    path = str(folder / "sparse.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    stack = ctx.object.active_material.paint_stack
    stack.export_format = 'EXR'
    out = paint_export.export_maps(stack.id_data, folder)
    assert len(list(out.glob("*.exr"))) == 6*len(TILES)
    for n in TILES:
        result = material_output.evaluate_tile(stack, n)
        for role, (values, alpha) in ref[n].items():
            np.testing.assert_allclose(result[role][0], values, atol=1.e-5, rtol=0)
            image = bpy.data.images.load(str(out/f"{role}.{n}.exr"))
            data = material_graph.pixels(image)
            np.testing.assert_allclose(data[..., :values.shape[-1]], values, atol=1.e-5)
    source = md.new()
    md.output(source, md.add(source, 'SOURCE'), 0, 'color')
    layer = md.apply(ctx, source, kind='filter')
    stack = layer.id_data.paint_stack
    material_graph_paint.refresh(ctx, layer)
    for tile in TILES:
        np.testing.assert_array_equal(coverage(stack, layer, tile), 1.)
    mask = md.new()
    md.output(mask, md.add(mask, 'CONSTANT', Value=.5), 0, 'mask')
    layer = md.apply(ctx, mask, kind='mask')
    stack = layer.id_data.paint_stack
    for tile in TILES:
        np.testing.assert_allclose(material_eval.effective_mask(stack, layer, tile=tile), .5)
    assert op.paint_udim(tile='1003') == {'FINISHED'}
    broken = stack.layers[0].coverage
    broken.tiles.remove(broken.tiles[1])
    assert op.paint_udim(tile='1015') == {'CANCELLED'}
    assert layer.coverage.tiles.active.number == 1003
    assert op.paint_stack_pack() == {'CANCELLED'}
    try:
        paint_export.export_maps(stack.id_data, folder)
        raise AssertionError("A missing tile must block export")
    except ValueError as ex:
        assert '1015' in str(ex), ex
    print("PASS leading gaps, 7 × 3 source, patterns, active tile, masks, graph, merge, proof, packing and EXR")


def single_and_classic(folder):
    bpy.ops.wm.read_factory_settings()
    stack = setup((1016,))
    stack.export_format = 'PNG'
    out = paint_export.export_maps(stack.id_data, folder)
    assert (out/'color.1016.png').is_file()
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = 32
    stack.tile_count = 2
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    assert stack.version == 1 and tuple(paint_stack.tile_numbers(stack)) == (1001, 1002)
    print("PASS lone 1016 and consecutive classic stack")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
        single_and_classic(Path(tmp))


def live(ctx, window, shot, key, folder):
    stack = ctx.object.active_material.paint_stack
    stack.tile_list = '1003,1003'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'CANCELLED'}
    stack = setup((1003, 1005, 1015), size=128)
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.4
    with window('IMAGE_EDITOR'):
        im = ctx.space_data.image
        assert im == stack.active.coverage
        assert bpy.ops.material.paint_udim(tile='1015') == {'FINISHED'}
        bpy.ops.image.view_all(fit_view=True)
    yield .5
    with window('IMAGE_EDITOR'):
        assert im.tiles.active.number == 1015
        stroke = []
        for i in range(25):
            p = ctx.region.view2d.view_to_region(4.2 + i*.025, 1.55, clip=False)
            stroke.append(dict(name='Tile', mouse=p, mouse_event=p, is_start=i == 0,
                               location=(0, 0, 0), pressure=1, size=6, time=i/50, x_tilt=0, y_tilt=0))
        assert bpy.ops.paint.image_paint(stroke=stroke, stroke_seed=34) == {'FINISHED'}
        counts = [np.count_nonzero(coverage(stack, stack.active, t)) for t in (1003, 1005, 1015)]
        print('Stroke counts', counts, flush=True)
        assert not any(counts[:2]) and counts[2] > 45
    yield .35
    shot('stroke')
    ctx.preferences.view.ui_scale = 1.25
    yield .55
    with window('IMAGE_EDITOR'):
        bpy.ops.ed.undo_push(message='Before adding the mask')
        assert bpy.ops.material.paint_layer_mask('EXEC_DEFAULT', True) == {'FINISHED'}
        assert ctx.space_data.image == stack.active.mask
        assert ctx.space_data.image.tiles.active.number == 1015
    yield .45
    shot('mask')
    with window('IMAGE_EDITOR'):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .4
    assert not ctx.object.active_material.paint_stack.active.mask
