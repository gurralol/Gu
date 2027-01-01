# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve legacy recorded coverage once and require exact C++ replay on the copy."""
from pathlib import Path
import tempfile
import sys

import bpy
from bl_operators import material_history as history, material_strokes as strokes

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from native_brush import view
import native_import


def canvas():
    stack = bpy.context.object.active_material.native_paint
    return stack.entries[stack.active_uid].image


def reject(material):
    images = {im.session_uid: im.users for im in bpy.data.images}
    materials = {mat.session_uid: mat.users for mat in bpy.data.materials}
    try:
        native_import.convert_copy(material)
    except (RuntimeError, ValueError) as error:
        print("Expected refusal", error)
    else:
        raise AssertionError("Mismatched history accepted")
    assert images == {im.session_uid: im.users for im in bpy.data.images}
    assert materials == {mat.session_uid: mat.users for mat in bpy.data.materials}


def exercise(surface, folder):
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 128
    if not surface:
        stack.tile_list = '1001,1002'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    original = history.signature(layer.coverage)
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    with bpy.context.temp_override(**view()):
        tx = strokes.describe(bpy.context, stack, layer, seed=334)
        tx.update(diameter=60, strength=.85, pressure_size=True)
        tx['dynamics'].update(tip_flattening=.63, scatter_across=.3)
        if surface:
            r = bpy.context.region
            tx['samples'] = [strokes.sample((r.width * .5 + x, r.height * .5)) for x in range(-50, 50, 5)]
            strokes.locate(bpy.context, tx)
        else:
            tx.update(space='UV', origin=[0., 0.], scale=[1., 1.], diameter=18)
            tx['samples'] = [strokes.sample((i, 50), .2 + i/180, (.2, .5), seconds=i*.02)
                             for i in range(50, 148, 3)]
    before = history.commit(stack, layer, layer.coverage, tx)
    painted = history.signature(before)
    assert painted != original
    tx.update(erase=True, strength=.72)
    erased = history.commit(stack, layer, before, tx)
    saved = history.signature(erased)
    assert painted != saved
    bpy.ops.paint.texture_paint_toggle()
    # Corrupt metadata without changing the saved pixels. Verifying just the source
    # and result signatures would permit silently losing an enabled stroke.
    record = erased[history.KEY][history.entry(1)]
    record['enabled'] = False
    reject(mat)
    record['enabled'] = True
    token = erased[history.KEY]['start']
    erased[history.KEY]['start'] = 'bad'
    reject(mat)
    erased[history.KEY]['start'] = token
    copy = native_import.convert_copy(mat)
    obj.active_material = copy
    assert erased[history.KEY]['base'] != canvas()['_gu_native_dabs']['base']
    assert history.KEY not in canvas() and '_gu_native_dabs' not in erased
    assert copy['_gu_record_canvas'] == copy.native_paint.active_uid
    assert history.signature(canvas()) == history.signature(erased) == saved
    assert bpy.ops.paint.native_record(action='TOGGLE', index=1) == {'FINISHED'}
    assert history.signature(canvas()) == painted
    assert history.signature(erased) == saved
    original_name = mat.name
    path = str(folder / f"converted-{surface}.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    assert history.signature(canvas()) == painted
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert history.signature(canvas()) == original
    for i in range(2):
        assert bpy.ops.paint.native_record(action='TOGGLE', index=i) == {'FINISHED'}
    assert history.signature(canvas()) == saved
    legacy = bpy.data.materials[original_name].paint_stack.active.coverage
    assert history.signature(legacy) == saved
    assert history.verify(legacy)['count'] == 2
    print("PASS independent legacy Draw and erase migration", "surface" if surface else "UV across tiles")


with tempfile.TemporaryDirectory() as tmp:
    for surface in (False, True):
        exercise(surface, Path(tmp))
