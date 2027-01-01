# SPDX-License-Identifier: GPL-2.0-or-later
"""Native Image references preserve canvas precision and external ownership across a cold read."""
from pathlib import Path
import sys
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


def expect_damage(name, tile):
    try:
        bpy.ops.paint.native_check_sources()
    except RuntimeError as err:
        assert name in str(err) and str(tile) in str(err), err
    else:
        raise AssertionError('Did not report damaged source')


def verify_stored(folder):
    # A missing external file must be reported even if every pixel is still cached.
    check = bpy.ops.paint.native_check_sources
    assert check() == {'FINISHED'}
    external = folder / 'external.png'
    external.rename(folder / 'moved.png')
    expect_damage('external', 1001)
    (folder / 'moved.png').rename(external)
    assert check() == {'FINISHED'}

    mat = bpy.context.object.active_material = bpy.data.materials.new('Hidden project')
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    layer.hidden = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    image = bpy.data.images.new('Brushwork', 32, 32, tiled=True, alpha=True)
    image.filepath_raw = str(folder / 'Brushwork.<UDIM>.png')
    with bpy.context.temp_override(edit_image=image):
        assert bpy.ops.image.tile_add(number=1011, width=32, height=32, alpha=True, fill=True) == {'FINISHED'}
    for tile in image.tiles:
        tile.pixels.foreach_set(np.random.default_rng(tile.number).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    target = stack.add('TARGET', image=image, parent_uid=channel.uid)
    uid = target.uid
    original = folder / 'intact.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(original), compress=False) == {'FINISHED'}
    assert check() == {'FINISHED'}
    good = original.read_bytes()
    payload = image.packed_files[1].packed_file.data
    assert good.count(payload) == 1
    # Invalidate only the embedded image signature on a disposable copy. Supply a
    # valid disk tile to detect any silent fallback that could hide the corruption.
    damaged = folder / 'damaged.blend'
    corrupt = bytes(16) + payload[16:]
    damaged.write_bytes(good.replace(payload, corrupt))
    (folder / 'Brushwork.1011.png').write_bytes(payload)
    assert bpy.ops.wm.open_mainfile(filepath=str(damaged), load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    assert stack.entries[0].hidden
    image = stack.entries[uid].image
    expect_damage('Brushwork', 1011)
    image.tiles[0].pixels[0] = .25
    image.update()
    edited = list(image.tiles[0].pixels[:])
    expect_damage('Brushwork', 1011)
    assert image.is_dirty and image.packed_files[1].packed_file.data == corrupt
    assert edited == list(image.tiles[0].pixels[:])
    stack.entries[0].hidden = False
    try:
        bpy.ops.paint.native_evaluate(tile=1011, output="Broken")
    except RuntimeError:
        assert 'Broken' not in bpy.data.images
    else:
        raise AssertionError('Substituted missing packed image')
    stack.entries[0].hidden = True
    copy = folder / 'recovery.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(copy), copy=True) == {'FINISHED'}
    assert image.is_dirty
    assert bpy.ops.wm.open_mainfile(filepath=str(copy), load_ui=False) == {'FINISHED'}
    expect_damage('Brushwork', 1011)
    image = bpy.context.object.active_material.native_paint.entries[uid].image
    assert edited == list(image.tiles[0].pixels[:])
    assert image.packed_files[1].packed_file.data == corrupt
    assert original.read_bytes() == good
    assert bpy.ops.wm.open_mainfile(filepath=str(original), load_ui=False) == {'FINISHED'}
    assert check() == {'FINISHED'}
    print("PASS stored sources, missing external, hidden corrupt tile, intact sibling, recovery copy")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
        if '--round-trip-only' not in sys.argv:
            verify_stored(Path(tmp))
