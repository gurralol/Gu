# SPDX-License-Identifier: GPL-2.0-or-later
"""Merge and flatten must preserve editable originals and independent channel coverage."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate, compare

source = bpy.context.object.active_material
source.node_tree.nodes.clear()
source.use_fake_user = True
stack = source.native_paint
stack.initialize(resolution=32)
op = bpy.ops.paint.native_layer
assert op(action='FILL', name='Ground', color=(.2, .3, .4, 1)) == {'FINISHED'}
stack.entries[stack.active_uid].opacity = .22
assert op(action='PAINT', name='Top') == {'FINISHED'}
target = stack.entries[stack.active_uid]
layer = stack.entries[stack.entries[target.parent_uid].parent_uid]
assert op(action='CANVAS', uid=layer.uid, channel='height') == {'FINISHED'}
height = stack.entries[stack.active_uid].image
for index, image in enumerate((target.image, height)):
    pixels = np.random.default_rng(index).random(32 * 32 * 4, dtype=np.float32)
    if index:
        pixels[::4] -= .5
    image.pixels.foreach_set(pixels)
    image.update()
roles = ('color', 'roughness', 'metallic', 'height')
expected = {role: evaluate(role) for role in roles}
original = [entry.uid for entry in stack.entries]
for mode in ('MERGE', 'FLATTEN'):
    assert op(action=mode, name=mode) == {'FINISHED'}
    assert bpy.context.object.active_material == source
    assert target.image.is_dirty and height.is_dirty
    assert [entry.uid for entry in stack.entries] == original
    result = bpy.data.materials[mode]
    records = result.native_paint.entries
    assert sum(entry.kind == 'LAYER' for entry in records) == (3 if mode == 'MERGE' else 1)
    assert all(entry.image not in (target.image, height) for entry in records)
    bpy.context.object.active_material = result
    for role in roles:
        compare(role, expected[role])
    bpy.context.object.active_material = source
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "flatten.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for mode in ('MERGE', 'FLATTEN'):
        bpy.context.object.active_material = bpy.data.materials[mode]
        for role in roles:
            compare(role, expected[role])
print("PASS independent merge and flatten with fractional coverage and signed height")


def sparse():
    obj = bpy.context.object
    mat = obj.active_material = bpy.data.materials.new("Sparse")
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    image = bpy.data.images.new("Source", 32, 32, tiled=True, alpha=True)
    image.filepath_raw = "//Source.<UDIM>.png"
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1011, width=32, height=32, fill=True, alpha=True)
    for i, tile in enumerate(image.tiles):
        tile.pixels.foreach_set(np.random.default_rng(i).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    for role in roles:
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (.25, .25, .25, 1)
        if role == 'color':
            stack.add('TARGET', image=image, parent_uid=channel.uid)
    expected = {(tile, role): evaluate(role, tile=tile) for tile in (1001, 1011) for role in roles}
    for mode in ('MERGE', 'FLATTEN'):
        assert op(action=mode, name='Sparse ' + mode) == {'FINISHED'}
    image.tiles.new(1012)
    before = set(bpy.data.images)
    try:
        op(action='FLATTEN', name='Missing')
    except RuntimeError:
        assert 'Missing' not in bpy.data.materials and set(bpy.data.images) == before
    else:
        raise AssertionError('Incomplete tile accepted')
    image.tiles.remove(image.tiles[-1])
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "sparse.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        for reload_file in (False, True):
            if reload_file:
                assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
            for mode in ('MERGE', 'FLATTEN'):
                result = bpy.data.materials['Sparse ' + mode]
                bpy.context.object.active_material = result
                for item in result.native_paint.entries:
                    if item.image:
                        assert [t.number for t in item.image.tiles] == [1001, 1011]
                        assert len(item.image.packed_files) == 2
                for (tile, role), data in expected.items():
                    np.testing.assert_allclose(evaluate(role, tile=tile), data, atol=1e-6)
    print("PASS sparse merge and flatten, rollback and reload")


sparse()


def live_copies(folder):
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    assert op(action='START', resolution=64) == {'FINISHED'}
    assert bpy.ops.paint.native_record(region_face=0) == {'FINISHED'}
    uid = mat.native_paint.active_uid
    painted = mat.native_paint.entries[uid].image
    original = painted['_gu_native_dabs']['base']
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    assert op(action='FILL', color=(.21, .5, .76, 1)) == {'FINISHED'}

    def outputs(material):
        return {n.get('_gu_native_output_v1'): n.image for n in material.node_tree.nodes
                if n.type == 'TEX_IMAGE' and n.get('_gu_native_output_v1')}

    expected = {mat.name: (.21, .5, .76)}
    for mode, value in (('MERGE', .38), ('FLATTEN', .81)):
        assert op(action=mode, name=mode) == {'FINISHED'}
        result = bpy.data.materials[mode]
        assert set(outputs(result).values()).isdisjoint(outputs(mat).values())
        if mode == 'MERGE':
            copied = result.native_paint.entries[uid].image
            assert copied != painted and copied['_gu_native_dabs']['base'] != original
        obj.active_material = result
        expected[mode] = (value, .2, .4)
        assert op(action='FILL', color=(*expected[mode], 1)) == {'FINISHED'}
        obj.active_material = mat
    assert op(action='FILL', color=(.3, .6, .9, 1)) == {'FINISHED'}
    expected[mat.name] = (.3, .6, .9)
    for reopen in (False, True):
        if reopen:
            path = str(folder / 'live.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        for name, rgb in expected.items():
            images = outputs(bpy.data.materials[name])
            assert len(images) == 3 and all(i.users == 1 for i in images.values())
            np.testing.assert_allclose(images[1].pixels[:4], (*rgb, 1), atol=1e-6)
    print("PASS independent merged and flattened shader images and recorded bases after reload")


with tempfile.TemporaryDirectory() as directory:
    live_copies(Path(directory))


def live_optional(folder):
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill, layer.opacity = True, .5
    stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    for role in ('ior', 'emission', 'subsurface_radius'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value, channel.opacity = (2, .4, .7, 1), .5
        binding = stack.add('EFFECT', role='OUTPUT.' + role, parent_uid=layer.uid)
        binding.value = (1, 1, 1, 1)
        binding.shader_output = True
    # Export an additional IOR contribution without connecting it to the shader.
    overlay = stack.add('LAYER')
    overlay.fill, overlay.opacity = True, .75
    stack.add('CHANNEL', role='color', parent_uid=overlay.uid)
    stack.add('CHANNEL', role='ior', parent_uid=overlay.uid).value = (3, 3, 3, 1)
    stack.add('EFFECT', role='OUTPUT.ior', parent_uid=overlay.uid).value = (1, 1, 1, 1)
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}

    def outputs(material):
        return {n.get('_gu_native_output_v1'): np.array(n.image.pixels[:4])
                for n in material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.get('_gu_native_output_v1')}

    reference = outputs(mat)
    assert len(reference) == 6 and reference[5][3] == .25
    fields = {role: evaluate(role) for role in ('ior', 'emission', 'subsurface_radius')}
    np.testing.assert_allclose(fields['ior'][0, 0], (2.5625, 2.5625, 2.5625, 1))
    np.testing.assert_allclose(reference[16], (2, 2, 2, .25))
    for mode in ('MERGE', 'FLATTEN'):
        assert op(action=mode, name=mode) == {'FINISHED'}
    for reload_file in (False, True):
        if reload_file:
            path = str(folder / 'optional.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        for mode in ('MERGE', 'FLATTEN'):
            copy = bpy.context.object.active_material = bpy.data.materials[mode]
            actual = outputs(copy)
            for key, rgba in reference.items():
                np.testing.assert_allclose(actual[key], rgba, atol=1e-6, err_msg=mode + str(key))
            for role, field in fields.items():
                np.testing.assert_allclose(evaluate(role), field, atol=1e-6)
    print("PASS independent optional shader coverage and export defaults after merge, flatten and reload")


with tempfile.TemporaryDirectory() as directory:
    live_optional(Path(directory))


def animated_copies():
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    assert op(action='START', resolution=32) == {'FINISHED'}
    assert op(action='FILL', name='Animated') == {'FINISHED'}
    stack = mat.native_paint
    item = stack.entries[stack.active_uid]
    assert mat.keyframe_insert(data_path='diffuse_color', frame=1)
    assert op(action='FLATTEN', name='Unrelated') == {'FINISHED'}
    assert bpy.data.materials['Unrelated'].animation_data.action
    assert item.keyframe_insert(data_path='opacity', frame=1)
    assert op(action='MERGE', name='Retained') == {'FINISHED'}
    assert bpy.data.materials['Retained'].native_paint.entries[item.uid].hidden

    def reject(mode):
        before = set(bpy.data.images)
        try:
            op(action=mode, name='Conflict')
        except RuntimeError as error:
            assert 'animated paint' in str(error)
        else:
            raise AssertionError(mode)
        assert 'Conflict' not in bpy.data.materials and set(bpy.data.images) == before

    reject('FLATTEN')
    assert item.keyframe_insert(data_path='hidden', frame=1)
    reject('MERGE')
    adt = mat.animation_data
    action, slot = adt.action, adt.action_slot
    adt.action = None
    strip = adt.nla_tracks.new().strips.new('Animation', 1, action)
    strip.action_slot = slot
    reject('FLATTEN')
    reject('MERGE')
    adt.nla_tracks.remove(adt.nla_tracks[0])
    item.driver_add('hidden').driver.expression = 'frame == 1'
    reject('MERGE')
    reject('FLATTEN')
    print("PASS action, NLA and driver isolation for animated material copies")


animated_copies()
