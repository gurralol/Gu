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
    # Extra ID properties and references from animation escape manual
    # enumeration of the paint stack and the material node tree.
    extra = bpy.data.images.new("External dependency", width=4, height=4)
    mat['nested'] = {'reference': extra}
    assert bpy.ops.material.paint_write_asset(directory=str(folder)) == {'CANCELLED'}
    del mat['nested']
    bpy.data.images.remove(extra)
    anim = mat.animation_data_create()
    action = bpy.data.actions.new("Asset animation")
    anim.action = action
    action['target'] = obj
    assert bpy.ops.material.paint_write_asset(directory=str(folder)) == {'CANCELLED'}
    del action['target']
    assert not list(folder.iterdir())
    assert action.users == 1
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
    assert copy.animation_data.action and copy.animation_data.action != action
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


def revisions(folder):
    from bl_operators.paint_library import write_asset
    bpy.ops.wm.read_factory_settings()
    op = bpy.ops.paint.native_layer
    obj = bpy.context.object
    source = obj.active_material
    assert op(action='START', resolution=32) == {'FINISHED'}
    stack = source.native_paint
    uid = stack.active_uid
    channel = stack.entries[uid].parent_uid
    owner = stack.entries[channel].parent_uid
    stack.entries[channel].value = (.1, .2, .3, 1)
    stack.entries[owner].opacity = .77

    def append(revision):
        path = write_asset(source, folder, revision)
        with bpy.data.libraries.load(str(path), assets_only=True) as (available, dest):
            dest.materials = available.materials
        path.rename(folder / f'gone-{revision}.blend')
        return dest.materials[0]

    local = append(1)
    stack.entries[channel].value = (.4, .5, .6, 1)
    stack.entries[owner].opacity = .41
    newer = append(2)
    newer['_gu_native_asset_v1']['unrelated'] = source
    assert op(action='FILL') == {'FINISHED'}
    incompatible = append(3)
    obj.active_material = local
    local.native_paint.entries[channel].value[1] = .82
    assert bpy.ops.paint.native_record(region_face=0, strength=.72) == {'FINISHED'}
    edited = canvas(local.native_paint)
    pixels = np.array(edited.pixels[:])
    assert op(action='FILL') == {'FINISHED'}
    local_uid = local.native_paint.active_uid
    bpy.ops.ed.undo_push(message="Local overrides")
    baseline = newer['_gu_native_asset_v1']
    last = baseline[str(baseline['count'] - 1)]
    old_blend = last['blend']
    last['blend'] = 999
    try:
        op(action='UPDATE_ASSET', asset_material_uid=newer.session_uid)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Corrupt final setting accepted")
    assert local['_gu_native_asset_v1']['revision'] == 1
    assert abs(local.native_paint.entries[owner].opacity - .77) < 1e-6
    last['blend'] = old_blend
    assert op(action='UPDATE_ASSET', asset_material_uid=newer.session_uid) == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Updated settings")
    assert 'unrelated' not in local['_gu_native_asset_v1']
    assert local.native_paint.entries[uid].image == edited
    np.testing.assert_array_equal(edited.pixels[:], pixels)
    np.testing.assert_allclose(local.native_paint.entries[channel].value, (.4, .82, .6, 1))
    assert abs(local.native_paint.entries[owner].opacity - .41) < 1e-6
    assert local.native_paint.active_uid == local_uid
    for target in (newer, incompatible):
        try:
            op(action='UPDATE_ASSET', asset_material_uid=target.session_uid)
        except RuntimeError as err:
            print("Expected revision refusal", err)
        else:
            raise AssertionError('Accepted incompatible revision')
        np.testing.assert_allclose(local.native_paint.entries[channel].value, (.4, .82, .6, 1))
    assert bpy.ops.ed.undo() == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    np.testing.assert_allclose(stack.entries[channel].value, (.1, .82, .3, 1))
    assert bpy.ops.ed.redo() == {'FINISHED'}
    path = str(folder/'instance.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    local = bpy.context.object.active_material
    stack = local.native_paint
    np.testing.assert_allclose(stack.entries[channel].value, (.4, .82, .6, 1))
    assert op(action='RESET_ASSET') == {'FINISHED'}
    np.testing.assert_allclose(stack.entries[channel].value, (.4, .5, .6, 1))
    np.testing.assert_array_equal(stack.entries[uid].image.pixels[:], pixels)
    assert stack.entries.get(local_uid)
    assert op(action='LOCAL_ASSET') == {'FINISHED'}
    assert '_gu_native_asset_v1' not in local
    print("PASS library revisions, local component override, independent strokes, conflicts, undo, offline reset")


with tempfile.TemporaryDirectory() as directory:
    revisions(Path(directory))


def live_snapshot(folder):
    from bl_operators.paint_library import write_native_asset
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=64) == {'FINISHED'}
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    assert op(action='FILL', color=(.21, .5, .76, 1)) == {'FINISHED'}

    def outputs(material):
        return {n.get('_gu_native_output_v1'): n.image for n in material.node_tree.nodes
                if n.type == 'TEX_IMAGE' and n.get('_gu_native_output_v1')}

    def verify(material, color):
        images = outputs(material)
        assert len(images) == 3 and all(i.users == 1 for i in images.values())
        np.testing.assert_allclose(images[1].pixels[:4], (*color, 1), atol=1e-6)

    original = (.21, .5, .76)
    verify(mat, original)
    before = set(bpy.data.images)
    path = write_native_asset(mat, folder)
    assert set(bpy.data.images) == before
    verify(mat, original)
    with bpy.data.libraries.load(str(path), assets_only=True) as (src, dst):
        dst.materials = src.materials[:]
    copy = obj.active_material = dst.materials[0]
    assert set(outputs(copy).values()).isdisjoint(outputs(mat).values())
    verify(copy, original)
    assert op(action='FILL', color=(.8, .2, .4, 1)) == {'FINISHED'}
    verify(copy, (.8, .2, .4))
    verify(mat, original)
    obj.active_material = mat
    assert op(action='FILL', color=(.2, .4, .6, 1)) == {'FINISHED'}
    verify(mat, (.2, .4, .6))
    verify(copy, (.8, .2, .4))
    print("PASS independent live outputs, pending pixels, library append, source refresh and cleanup")


with tempfile.TemporaryDirectory() as directory:
    live_snapshot(Path(directory))
