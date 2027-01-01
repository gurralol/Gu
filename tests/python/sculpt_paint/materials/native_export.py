# SPDX-License-Identifier: GPL-2.0-or-later
"""Read back every native EXR, including sparse tiles and a failed final tile."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate


def export(path, *, success=True, directx=False):
    try:
        status = bpy.ops.paint.native_export(directory=str(path), directx=directx)
    except RuntimeError as error:
        assert not success, error
    else:
        assert success and status == {'FINISHED'}
    assert not list(path.parent.glob(path.name + ".pending-*"))


def verify(path, tiles=None, directx=False):
    expected = set()
    for tile in tiles or (1001,):
        for role in ('color', 'height', 'roughness', 'metallic', 'normal'):
            name = role + (f".{tile}" if tiles else "") + ".exr"
            expected.add(name)
            image = bpy.data.images.load(str(path / name))
            assert image.is_float
            result = np.array(image.pixels[:], dtype=np.float32).reshape((*image.size, 4))
            bpy.data.images.remove(image)
            reference = evaluate("normal_dx" if directx and role == "normal" else role, tile=tile)
            np.testing.assert_array_equal(result, reference)
    assert {file.name for file in path.iterdir()} == expected


def test(folder):
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    target = stack.entries[stack.active_uid]
    layer = stack.entries[stack.entries[target.parent_uid].parent_uid]
    assert bpy.ops.paint.native_layer(action='CANVAS', uid=layer.uid, channel='height') == {'FINISHED'}
    height = stack.entries[stack.active_uid].image
    for i, image in enumerate((target.image, height)):
        data = np.random.default_rng(i).random(64 * 64 * 4, dtype=np.float32)
        data[::4] -= .5
        image.pixels.foreach_set(data)
        image.update()
    output = folder / 'maps'
    export(output, directx=True)
    verify(output, directx=True)
    assert height.is_dirty and target.image.is_dirty
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    export(output, success=False)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == before
    obj = bpy.context.object
    obj.active_material = bpy.data.materials.new("Tiled")
    mat = obj.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    image = bpy.data.images.new("Tiles", 32, 32, tiled=True, alpha=True)
    image.filepath_raw = str(folder / "Tiles.<UDIM>.png")
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1011, count=1, width=32, height=32, fill=True, alpha=True)
    for index, tile in enumerate(image.tiles):
        tile.pixels.foreach_set(np.random.default_rng(index).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    stack.add('TARGET', image=image, parent_uid=channel.uid)
    export(folder / 'sparse')
    verify(folder / 'sparse', (1001, 1011))
    packed = [entry.packed_file.data for entry in image.packed_files]
    assert len(packed) == 2
    image.tiles.new(1012)
    from bl_operators import material_portable
    assert any("pack every UV tile" in error for error in material_portable.audit()[1])
    export(folder / 'incomplete', success=False)
    assert not (folder / 'incomplete').exists()
    assert [entry.packed_file.data for entry in image.packed_files] == packed
    # Reload with an incomplete disk set. Tile 1011 exists only in the project.
    (folder / 'Tiles.1001.png').write_bytes(packed[0])
    image.reload()
    assert [entry.packed_file.data for entry in image.packed_files] == packed
    assert {tile.number for tile in image.tiles} >= {1001, 1011}
    verify(folder / 'sparse', (1001, 1011))
    assert not mat.node_tree.nodes
    print("PASS exact offline EXR maps, signed height, normals, sparse tiles and rollback")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
