# SPDX-License-Identifier: GPL-2.0-or-later
"""Native local Smart Materials and Masks. Run with factory startup."""
import tempfile
from pathlib import Path
import traceback
import bpy
import numpy as np
from bl_operators import material_smart as smart, material_pack, material_shelf_io as io


def stack():
    return bpy.context.object.active_material.paint_stack


def item(path):
    return material_pack.validate_pack(path.parents[2], inspect=True)['items'][0]


def check(root):
    ctx, ops = bpy.context, bpy.ops.material
    stack().resolution = 64
    assert ops.apply_steel() == {'FINISHED'}
    layer = stack().active
    stack().layers[0].color_settings.pattern = 'STRIPES'
    image = layer.coverage
    image.pixels[3] = 1.
    image.update()
    assert image.is_dirty
    _, maps, names, local = smart.describe(stack(), 'smart', False)
    assert 'CURVATURE' in maps and layer.name in names and local
    a = smart.save(ctx, root, "Stitched steel", "smart")
    b = smart.save(ctx, root, "Frozen steel", "smart", True)
    assert image.is_dirty and image.pixels[3] == 1.
    assert item(a)['preview']['sha256'] != item(b)['preview']['sha256']
    for path in (a, b):
        with io.temporary_asset(path, item(path)) as block:
            data = block.paint_stack
            assert not data.source_object and not data.maps and len(data.layers) == 6
            assert data.layers[0].color_settings.pattern == 'STRIPES'
            assert data.layers[-1].effects[0].anchor_uid == data.layers[-2].uid
            if path == a:
                assert not data.layers[-2].coverage
            else:
                assert data.layers[-2].coverage.pixels[3] == 1
    stack().active_index = 5
    try:
        smart.save(ctx, root, "No source", 'mask')
        raise AssertionError("Accepted an empty Smart Mask")
    except ValueError as ex:
        assert 'freeze' in str(ex)
    m = smart.save(ctx, root, "Frozen mask", 'mask', True)
    with io.temporary_asset(m, item(m)) as block:
        e = block.paint_stack.layers[0].effects[0]
        assert e.frozen and not e.anchor_uid
    assert ops.paint_effect(kind='CURVE') == {'FINISHED'}
    assert ops.paint_create_smart(kind='mask', name='Response', directory=str(root)) == {'FINISHED'}
    print("PASS dependency classification, exclusion, snapshot, external references and mask operator")
    return a, b, m


def run():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        paths = check(root)
        a, b, m = paths
        ctx = bpy.context
        first = io.apply_recipe(ctx, a, resolution=64)
        assert not first.paint_stack.layers[-2].coverage.pixels[3]
        second = io.apply_recipe(ctx, b, resolution=64, insert=True)
        assert len(stack().layers) == 12
        assert stack().layers[-2].coverage.pixels[3] == 1
        assert not stack().layers[4].coverage.pixels[3]
        owner = next(smart.owners(stack()))
        key = owner["recipe_instance"]
        old = owner["smart_base"]
        stack().layers[-2].coverage.pixels[7] = 1.
        stack().layers[-2].color = (.8, .4, .4)
        revision = smart.save(ctx, root, "Revised", "smart", uid=old["asset_id"], version=2)
        assert bpy.ops.material.paint_instance(action='RESET', key=key) == {'FINISHED'}
        assert stack().layers[-2].coverage.pixels[7] == 1.
        assert stack().layers[-2].color[0] < .6
        assert bpy.ops.material.paint_instance(action='UPDATE', key=key, filepath=str(revision)) == {'FINISHED'}
        assert abs(stack().layers[-2].color[0] - .8) < 1e-5
        assert stack().layers[-2].coverage.pixels[7] == 1.
        original = stack().id_data
        assert bpy.ops.material.paint_instance(action='UPDATE', key=key, filepath=str(revision)) == {'CANCELLED'}
        assert original == stack().id_data
        assert bpy.ops.material.paint_instance(action='REPLACE', key=key, filepath=str(a)) == {'FINISHED'}
        assert stack().layers[-2].coverage.pixels[7] == 1.
        assert bpy.ops.material.paint_instance(action='LOCAL', key=key) == {'FINISHED'}
        assert not list(smart.owners(stack()))
        assert stack().layers[4].coverage.pixels[7] == 0.
        smart.apply(ctx, m, item(m), insert=True, resolution=64)
        assert stack().active.effects[-1].frozen
        owner = next(smart.owners(stack()))
        assert owner["smart_base"]["recipe_kind"] == 'mask'
        assert bpy.ops.material.paint_instance(action='REPLACE', key=owner['recipe_instance'],
                                               filepath=str(a)) == {'CANCELLED'}
        file = str(root / "Reusable.blend")
        bpy.ops.wm.save_as_mainfile(filepath=file)
        if bpy.app.background:
            bpy.ops.wm.open_mainfile(filepath=file)
            assert next(smart.owners(stack()))["smart_base"]["recipe_kind"] == 'mask'
            assert bpy.ops.material.paint_instance(action='RESET', key=key) == {'CANCELLED'}
        print("PASS independent inserts, revision, downgrade protection, replace, reset, local copy and mask")


def live():
    try:
        for value in ('PRESS', 'RELEASE'):
            bpy.context.window.event_simulate(type='ESC', value=value)
        bpy.context.preferences.view.ui_scale = 1.25
        run()
        print("PASS foreground smart workflow")
    except BaseException:
        traceback.print_exc()
    finally:
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    if bpy.app.background:
        run()
    else:
        bpy.app.timers.register(live, first_interval=.75)
