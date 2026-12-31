# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint v1 compatibility corpus. Run in a disposable factory-startup process.

No arguments creates and checks temporary files. Pass -- --save DIR once to retain
the corpus, then -- --verify DIR on later builds without regenerating the originals.
"""
import argparse
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators.paint_export import export_maps
from bl_operators.paint_library import audit, write_asset
from bl_operators.paint_stack import CHANNELS, composite, tile_buffer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stylized"))
from assets_test import activate
from strokes import paint, pixels, samples, set_view3d_context_override


def view():
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    return ctx


def stroke():
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'curve', 96)
    bpy.ops.ed.undo_push(message="Paint")
    paint(ctx, events)
    bpy.ops.paint.texture_paint_toggle()


def paint_material():
    mat = bpy.context.object.active_material
    mat.name = "V1 Paint"
    stack = mat.paint_stack
    stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.group = "Wood"
    layer.color_settings.pattern = 'WOOD'
    layer.roughness_settings.pattern_source = 'color'
    layer.roughness_settings.invert_pattern = True
    try:
        composite(stack, 'color')
    except ValueError as ex:
        assert 'Bake the Base Color pattern' in str(ex)
    else:
        raise AssertionError("Expected v1 to require a pattern bake")
    assert bpy.ops.material.channel_pattern_bake(channel='color') == {'FINISHED'}
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    stack.active.fill = True
    stack.active.group = "Wood"
    stack.active.color = (.4, .11, .03)
    stack.active.opacity = .35
    stack.map_type = 'POSITION'
    assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
    assert bpy.ops.material.paint_map_mask() == {'FINISHED'}
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    stroke()
    assert np.count_nonzero(pixels(stack.active.coverage)[3::4]) > 10
    assert bpy.ops.material.paint_style(create=True) == {'FINISHED'}
    assert bpy.ops.material.paint_stack_pack() == {'FINISHED'}
    return mat


def tile_material():
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=17, y_subdivisions=17, location=(3, 0, 0))
    mesh = bpy.context.object.data
    for face in mesh.polygons:
        if face.center.x > 0:
            for loop in face.loop_indices:
                mesh.uv_layers.active.uv[loop].vector.x += 1
    mesh.update()
    mat = bpy.data.materials.new("V1 Relief")
    mesh.materials.append(mat)
    stack = mat.paint_stack
    stack.tile_count = 2
    stack.resolution = 64
    bpy.context.view_layer.update()
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    assert not bpy.ops.material.paint_map_bake.poll()
    stack.active.height = .5
    for i, tile in enumerate(stack.active.coverage.tiles):
        values = np.ones((64, 64, 4), np.float32)
        values[:, :, 3] = i
        tile.pixels.foreach_set(values.ravel())
    stack.active.coverage.update()
    assert bpy.ops.material.paint_stack_pack() == {'FINISHED'}
    bpy.ops.object.mode_set(mode='SCULPT')
    for mode in ('HEIGHT', 'RELIEF', 'TANGENT', 'CAVITY', 'WEAR'):
        assert bpy.ops.material.paint_sculpt_transfer(mode=mode) == {'FINISHED'}
    bpy.ops.object.mode_set(mode='OBJECT')
    return mat


def inspect(mat):
    stack = mat.paint_stack
    assert stack.version == 1
    assert not audit(mat), audit(mat)
    result = {}
    if stack.tile_count == 1:
        wood, coat, mask, hand, style = stack.layers
        assert wood.group == coat.group == "Wood" and wood.fill and coat.fill
        assert wood.roughness_settings.pattern_source == 'color' and wood.roughness_settings.invert_pattern
        assert wood.color_settings.baked.packed_file and mask.mask.packed_file
        assert style.is_filter and style.pigment.packed_file
        for key, image in (("hand", hand.coverage), ("mask", mask.mask), ("style", style.pigment)):
            result[key] = pixels(image)
            assert np.ptp(result[key]) > 0
    else:
        assert stack.tile_count == 2 and len(stack.sculpt_maps) == 4
        for entry in stack.sculpt_maps:
            assert len(entry.image.packed_files) == 2
            for number in (1001, 1002):
                result[f"{entry.name}-{number}"] = pixels(tile_buffer(entry.image, number))
        assert np.any(result['Sculpt Relief-1002'][::4] > 0)
    for number in range(1001, 1001 + stack.tile_count):
        for role in CHANNELS:
            value, alpha = composite(stack, role, tile=number)
            result[f"{role}-{number}"] = np.concatenate((value, alpha), axis=-1)
    return result


def generate(folder):
    folder.mkdir(parents=True, exist_ok=False)
    paint_mat = paint_material()
    relief_mat = tile_material()
    for mat in (paint_mat, relief_mat):
        np.savez_compressed(folder / (mat.name + ".npz"), **inspect(mat))
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / "v1.blend")) == {'FINISHED'}
    write_asset(paint_mat, str(folder))


def verify(folder):
    def compare(mat, name):
        values = inspect(mat)
        with np.load(folder / (name + ".npz"), allow_pickle=False) as expected:
            assert values.keys() == set(expected.files)
            for key, data in values.items():
                np.testing.assert_allclose(data, expected[key], rtol=0, atol=1e-5, err_msg=key)

    assert bpy.ops.wm.open_mainfile(filepath=str(folder / "v1.blend"), load_ui=False) == {'FINISHED'}
    for name in ("V1 Paint", "V1 Relief"):
        compare(bpy.data.materials[name], name)
    # Recomputed shading normals can invalidate the v1 signature on load.
    mat = bpy.data.materials['V1 Relief']
    assert bpy.context.object.active_material == mat
    bpy.ops.object.mode_set(mode='SCULPT')
    assert bpy.ops.material.paint_sculpt_transfer(mode='CHECK') == {'FINISHED'}
    if any(entry.stale for entry in mat.paint_stack.sculpt_maps):
        print("v1 requires sculpt map refresh after reopening")
        assert bpy.ops.material.paint_sculpt_transfer(mode='REFRESH') == {'FINISHED'}
        compare(mat, mat.name)
    with tempfile.TemporaryDirectory() as output:
        files = export_maps(bpy.data.materials['V1 Relief'], output)
        assert len(list(files.glob('sculpt_*.exr'))) == 8
        assert len(list(files.glob('normal.*.exr'))) == 2
    bpy.ops.wm.read_factory_settings(use_empty=True)
    asset, = folder.glob("paint_asset_*/*.blend")
    with bpy.data.libraries.load(str(asset), assets_only=True) as (source, dest):
        dest.materials = source.materials
    mat, = dest.materials
    assert mat.asset_data
    compare(mat, "V1 Paint")
    print("PASS material v1 file, exported maps and independent packed asset", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--save", type=Path)
    group.add_argument("--verify", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    with tempfile.TemporaryDirectory() as tmp:
        folder = (args.save or args.verify or Path(tmp) / "corpus").resolve()
        if not args.verify:
            generate(folder)
        verify(folder)
