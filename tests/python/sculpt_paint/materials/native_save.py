# SPDX-License-Identifier: GPL-2.0-or-later
"""File write failure and retry across multiple packed images and an external dependency."""
from pathlib import Path
import tempfile

import bpy
import numpy as np


def assert_rejected(op, **kwargs):
    try:
        result = op(**kwargs)
    except RuntimeError as error:
        print("Expected write failure", error)
        return
    assert result == {'CANCELLED'}, result


def read(image):
    data = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(data)
    return data


def verify(path, state):
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    for uid, expected in state.items():
        image = stack.entries[uid].image
        assert image.packed_file
        np.testing.assert_array_equal(read(image), expected)


def test(folder):
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=64)
    layer = stack.add('LAYER')
    images = {}
    for role in ('color', 'roughness'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        image = bpy.data.images.new(role, 64, 64, alpha=True)
        image.pixels[3] = 1
        images[stack.add('TARGET', image=image, parent_uid=channel.uid).uid] = image
    path = folder / 'revision.blend'
    bpy.context.preferences.filepaths.save_version = 1
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path)) == {'FINISHED'}
    original = path.read_bytes()
    old = {key: read(value) for key, value in images.items()}
    packed = {key: value.packed_file.data for key, value in images.items()}
    for index, image in enumerate(images.values()):
        image.pixels.foreach_set(np.random.default_rng(index).random(64 * 64 * 4, dtype=np.float32))
        image.update()
    current = {key: read(value) for key, value in images.items()}

    # Prevent creation of Blender's temporary file after staging has completed.
    blocked = folder / 'revision.blend@'
    blocked.mkdir()
    assert_rejected(bpy.ops.wm.save_mainfile)
    blocked.rmdir()
    assert path.read_bytes() == original
    for uid, image in images.items():
        assert image.is_dirty and image.packed_file.data == packed[uid]
        np.testing.assert_array_equal(read(image), current[uid])
    copy = folder / 'copy.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(copy), copy=True) == {'FINISHED'}
    assert all(image.is_dirty for image in images.values())
    assert bpy.ops.wm.save_mainfile() == {'FINISHED'}
    assert all(not image.is_dirty for image in images.values())
    external = bpy.data.images.new('External', 64, 64, alpha=True)
    external.filepath_raw = str(folder / 'source.png')
    external.save()
    channel = stack.add('CHANNEL', role='metallic', parent_uid=layer.uid)
    uid = stack.add('TARGET', image=external, parent_uid=channel.uid).uid
    external.pixels[3] = 1
    external.update()
    assert_rejected(bpy.ops.wm.save_mainfile)
    portable = folder / 'portable.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(portable), copy=True) == {'FINISHED'}
    assert external.is_dirty and not external.packed_file
    expected = read(external)
    (folder / 'source.png').unlink()
    verify(portable, {**current, uid: expected})
    verify(path, current)
    verify(copy, current)
    verify(folder / 'revision.blend1', old)
    print("PASS failed overwrite, retry, Save Copy and previous revision")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
