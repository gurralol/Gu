# SPDX-License-Identifier: GPL-2.0-or-later
"""Native stack identity, ownership and blend I/O without shader nodes."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import bpy
import numpy as np


def rejected(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except RuntimeError:
        return
    raise AssertionError(f"Unexpected success: {fn}")


def pixels(image):
    data = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(data)
    return data


def build():
    mat = bpy.data.materials.new('Record')
    mat.use_fake_user = True
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    assert stack.version == 0 and stack.is_valid
    rejected(stack.add, 'LAYER')
    stack.initialize(resolution=32)
    rejected(stack.initialize, resolution=64)
    group = stack.add('GROUP', name='Face')
    layer = stack.add('LAYER', name='Detail', parent_uid=group.uid, uid="legacy-id")
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    image = bpy.data.images.new('Authored', 32, 32, alpha=True)
    image.pixels.foreach_set(np.random.default_rng(42).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    before = image.users
    target = stack.add('TARGET', image=image, parent_uid=channel.uid)
    assert image.users == before + 1
    stack.select(target.uid)
    mask = bpy.data.images.new('Mask', 32, 32, alpha=True)
    mask.pixels[3] = 1
    mask.pack()
    stack.add('MASK', image=mask, parent_uid=layer.uid)
    users = image.users, mask.users
    rejected(stack.add, 'MASK', image=image, parent_uid=layer.uid)
    rejected(stack.add, 'CHANNEL', role='color', parent_uid=layer.uid)
    rejected(stack.add, 'TARGET', image=mask, parent_uid=channel.uid)
    adjust = stack.add('EFFECT', role='ADJUST', parent_uid=layer.uid)
    rejected(stack.add, 'EFFECT', role='ADJUST', parent_uid=layer.uid)
    stack.remove(adjust)
    assert users == (image.users, mask.users) and stack.active_uid == target.uid
    other = stack.add('LAYER', name='Top')
    effect = stack.add('EFFECT', parent_uid=other.uid, role='wear')
    stack.add('REFERENCE', parent_uid=other.uid, source_uid=layer.uid)
    assert stack.entries[layer.uid] == layer
    wrong = bpy.data.images.new('Wrong', 16, 16)
    rejected(stack.add, 'TARGET', image=wrong, parent_uid=channel.uid)
    rejected(stack.add, 'REFERENCE', parent_uid=layer.uid, source_uid='missing')
    rejected(stack.add, 'LAYER', uid=layer.uid)
    rejected(stack.add, 'LAYER', parent_uid=layer.uid)
    rejected(stack.add, 'GROUP', uid='self', parent_uid='self')
    rejected(stack.add, 'TARGET', parent_uid=channel.uid)
    rejected(stack.remove, layer)
    rejected(stack.select, 'missing')
    assert stack.is_valid and len(stack.entries) == 8
    duplicate = mat.copy()
    copy = duplicate.native_paint
    assert copy.entries[layer.uid].name == layer.name and copy.active_uid == target.uid
    rejected(copy.remove, effect)
    copy.entries[layer.uid].opacity = .25
    assert layer.opacity == 1
    copy.remove(copy.entries[target.uid])
    assert not copy.active_uid and stack.active_uid == target.uid
    assert image.users == before + 1
    bpy.data.materials.remove(duplicate)
    replacement = image.copy()
    replacement.pixels.foreach_set(pixels(image))
    replacement.update()
    replacement.pack()
    image.user_remap(replacement)
    assert target.image == replacement and stack.is_valid
    return [entry.uid for entry in stack.entries], pixels(replacement)


def verify(mat, ids, expected):
    stack = mat.native_paint
    assert stack.is_valid and stack.version == 1 and stack.resolution == 32
    assert [entry.uid for entry in stack.entries] == ids
    assert len(set(ids)) == len(ids)
    assert not mat.node_tree.nodes
    target = stack.entries[stack.active_uid]
    assert target.kind == 'TARGET' and target.image.packed_file
    np.testing.assert_array_equal(pixels(target.image), expected)


def localize(path, ids, expected):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(path), link=True) as (_, dst):
        dst.materials = ['Record']
    mat, = dst.materials
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    obj.data.materials.append(mat)
    local = mat.make_local()
    assert local.library is None and obj.active_material == local
    verify(local, ids, expected)
    stack = local.native_paint
    for item in stack.entries:
        if item.image:
            assert item.image.library
            image = item.image.make_local()
            assert image.library is None and item.image == image
    target = stack.entries[stack.active_uid].image
    mask = next(e.image for e in stack.entries if e.kind == 'MASK')
    before = pixels(mask)
    target.pixels[:4] = (.1, .2, .3, 1)
    target.update()
    edited = pixels(target)
    assert not np.array_equal(expected, edited)
    stack.entries['legacy-id'].hidden = True
    folder = path.parent
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'local.blend')) == {'FINISHED'}
    np.savez(folder / 'expected.npz', ids=ids, target=edited, mask=before)
    path.rename(folder / 'offline.blend')
    cmd = [bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode', '--disable-autoexec',
           '-t', '2', '-noaudio', '--python-exit-code', '1', '-P', str(Path(__file__).resolve()),
           '--', 'verify-local', str(folder)]
    subprocess.run(cmd, check=True, timeout=60, cwd=folder,
                   env={**os.environ, 'BLENDER_USER_CONFIG': str(folder / 'config')})
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'offline.blend'), load_ui=False) == {'FINISHED'}
    original = bpy.data.materials['Record']
    verify(original, ids, expected)
    assert not original.native_paint.entries['legacy-id'].hidden


def verify_local(folder):
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'local.blend'), load_ui=False) == {'FINISHED'}
    mat = bpy.context.object.active_material
    assert not mat.library
    stack = mat.native_paint
    assert stack.entries['legacy-id'].hidden
    assert all(not e.image or not e.image.library for e in stack.entries)
    with np.load(folder / 'expected.npz') as data:
        verify(mat, data['ids'].tolist(), data['target'])
        mask = next(e.image for e in stack.entries if e.kind == 'MASK')
        np.testing.assert_array_equal(pixels(mask), data['mask'])
    stack.entries['legacy-id'].hidden = False
    assert stack.add('LAYER').uid
    print("PASS localized images, hidden edits and independent offline reopen")


def test():
    with tempfile.TemporaryDirectory() as tmp:
        ids, expected = build()
        path = str(Path(tmp) / 'record.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
        verify(bpy.data.materials['Record'], ids, expected)
        for link in (False, True):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            with bpy.data.libraries.load(path, link=link) as (_, dst):
                dst.materials = ['Record']
            mat, = dst.materials
            verify(mat, ids, expected)
            if link:
                rejected(mat.native_paint.add, 'LAYER')
                bpy.ops.mesh.primitive_cube_add()
                bpy.context.object.data.materials.append(mat)
                override = mat.override_create(remap_local_usages=True)
                verify(override, ids, expected)
                rejected(override.native_paint.add, 'LAYER')
            else:
                assert mat.native_paint.add('LAYER').uid
        localize(Path(path), ids, expected)
    print("PASS native stack identity, copy, validation, remap, reopen, append, link and override")


if __name__ == '__main__':
    if sys.argv[-2:-1] == ['verify-local']:
        verify_local(Path(sys.argv[-1]))
    else:
        test()
