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
