# SPDX-License-Identifier: GPL-2.0-or-later
"""Native library save must include hidden dirty data and independent replay originals."""
from pathlib import Path
import tempfile

import bpy
import numpy as np


def canvas(stack):
    return stack.entries[stack.active_uid].image


def exercise(folder):
    obj = bpy.context.object
    mat = obj.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    assert bpy.ops.paint.native_layer(action='START', resolution=32) == {'FINISHED'}
    assert bpy.ops.paint.native_record(region_face=0) == {'FINISHED'}
    uid = stack.active_uid
    painted = canvas(stack)
    original = painted['_gu_native_dabs']['base']
    expected = np.array(painted.pixels[:])
    assert np.any(expected)
    assert bpy.ops.paint.native_layer() == {'FINISHED'}
    active_uid = stack.active_uid
    dirty = canvas(stack)
    dirty.pixels.foreach_set(np.random.default_rng(42).random(len(dirty.pixels), dtype=np.float32))
    dirty.update()
    saved = np.array(dirty.pixels[:])
    stack.entries[stack.entries[stack.entries[active_uid].parent_uid].parent_uid].hidden = True
    assert dirty.is_dirty
    before = {i.session_uid: i.users for i in bpy.data.images}
    count = len(bpy.data.materials)
    # A missing destination and a canvas edited outside its recording must
    # fail after snapshot creation without keeping any temporary IDs.
    assert bpy.ops.material.paint_write_asset(directory=str(folder / 'missing')) == {'CANCELLED'}
    painted.pixels[3] = 1 - expected[3]
    painted.update()
    assert bpy.ops.material.paint_write_asset(directory=str(folder)) == {'CANCELLED'}
    assert painted.pixels[3] == 1 - expected[3] and painted.is_dirty
    assert not list(folder.iterdir())
    assert before == {i.session_uid: i.users for i in bpy.data.images}
    assert len(bpy.data.materials) == count
    painted.pixels[3] = expected[3]
    painted.update()
    assert bpy.ops.material.paint_write_asset(directory=str(folder)) == {'FINISHED'}
    assert len(bpy.data.materials) == count
    assert before == {i.session_uid: i.users for i in bpy.data.images}, [(i.name, i.users) for i in bpy.data.images]
    assert dirty.is_dirty and obj.active_material == mat and stack.active_uid == active_uid
    path, = folder.glob('*/' + '*.blend')
    with bpy.data.libraries.load(str(path), assets_only=True) as (available, dest):
        dest.materials = available.materials
    copy, = dest.materials
    assert copy != mat and copy.asset_data
    obj.active_material = copy
    local = copy.native_paint
    assert local.is_valid and local.active_uid == active_uid
    assert canvas(local) != dirty
    np.testing.assert_array_equal(canvas(local).pixels[:], saved)
    assert local.entries[local.entries[local.entries[active_uid].parent_uid].parent_uid].hidden
    local.select(uid)
    assert canvas(local) != painted and canvas(local)['_gu_native_dabs']['base'] != original
    np.testing.assert_array_equal(canvas(local).pixels[:], expected)
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert not any(canvas(local).pixels[3::4])
    np.testing.assert_array_equal(painted.pixels[:], expected)
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    np.testing.assert_array_equal(canvas(local).pixels[:], expected)
    path.rename(folder/'unavailable.blend')
    project = str(folder/'offline.blend')
    bpy.ops.wm.save_as_mainfile(filepath=project)
    bpy.ops.wm.open_mainfile(filepath=project)
    local = bpy.context.object.active_material.native_paint
    np.testing.assert_array_equal(local.entries[active_uid].image.pixels[:], saved)
    np.testing.assert_array_equal(canvas(local).pixels[:], expected)
    print("PASS library export, dirty hidden pixels, independent replay and offline reopen")


with tempfile.TemporaryDirectory() as directory:
    exercise(Path(directory))
