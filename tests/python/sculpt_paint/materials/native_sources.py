# SPDX-License-Identifier: GPL-2.0-or-later
"""Native Image references preserve canvas precision and external ownership across a cold read."""
from pathlib import Path
import tempfile

import bpy
import numpy as np


def data(image):
    result = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(result)
    return result


def test(folder):
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER', name="Images")
    expected = {}
    for role, floating in (('color', False), ('height', True), ('float_default', True), ('external', False)):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        image = bpy.data.images.new(role, 32, 32, alpha=True, float_buffer=floating)
        if role == 'height':
            image.colorspace_settings.name = 'Non-Color'
            image.alpha_mode = 'PREMUL'
        values = np.random.default_rng(42).random(len(image.pixels), dtype=np.float32)
        if floating:
            values[::4] = values[::4] * 4 - 2
        image.pixels.foreach_set(values)
        image.update()
        if role == 'external':
            image.filepath_raw = str(folder / 'external.png')
            image.save()
        target = stack.add('TARGET', image=image, parent_uid=channel.uid)
        assert bool(image.packed_file) == (role != 'external')
        assert target.image == image
        if floating:
            assert image.alpha_mode == 'PREMUL'
        expected[target.uid] = (image.colorspace_settings.name, image.alpha_mode, image.is_float, data(image))
    path = str(folder / 'sources.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    for uid, (encoding, alpha, floating, values) in expected.items():
        image = stack.entries[uid].image
        actual = data(image)
        assert (image.colorspace_settings.name, image.alpha_mode, image.is_float) == (encoding, alpha, floating)
        np.testing.assert_array_equal(actual, values)
    print("PASS packed byte, signed float and external image sources without shader nodes")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
