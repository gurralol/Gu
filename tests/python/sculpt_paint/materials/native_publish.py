# SPDX-License-Identifier: GPL-2.0-or-later
"""The optional output adapter stays constant and reversible as the native stack grows."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

tag = "_gu_native_output_v1"
publish = bpy.ops.paint.native_publish
edit = bpy.ops.paint.native_layer


def material():
    return bpy.context.object.active_material


def shader():
    return next(node for node in material().node_tree.nodes if node.type == 'BSDF_PRINCIPLED')


def outputs():
    return {node.get(tag): node.image for node in material().node_tree.nodes
            if node.type == 'TEX_IMAGE' and node.get(tag)}


def verify():
    images = outputs()
    assert set(images) == {1, 2, 3}
    for key, role in enumerate(('color', 'roughness', 'metallic'), 1):
        image = images[key]
        assert image.packed_file and image.get(tag) == key and image.users == 1
        pixels = np.array(image.pixels[:], dtype=np.float32).reshape((*image.size, 4))
        if key != 1:
            pixels[..., :3] *= pixels[..., 3:]
        np.testing.assert_allclose(pixels, evaluate(role), atol=1e-5, rtol=0)


def render(folder, engine, name):
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 96
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    path = folder / (name + '.png')
    scene.render.filepath = str(path)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    im = bpy.data.images.load(str(path))
    data = np.array(im.pixels[:]).reshape(96, 96, 4)[38:58, 38:58, :3].mean(axis=(0, 1))
    bpy.data.images.remove(im)
    return data


def test(folder):
    tree = material().node_tree
    artist = tree.nodes.new('ShaderNodeRGB')
    artist.name = 'Artist Color'
    artist.outputs[0].default_value = (.001, .01, 1, 1)
    tree.links.new(artist.outputs[0], shader().inputs['Base Color'])
    initial = len(tree.nodes)
    stack = material().native_paint
    stack.initialize(resolution=64)
    assert edit(action='FILL', color=(1, .01, .001, 1)) == {'FINISHED'}
    base = stack.active_uid
    for entry in stack.entries:
        if entry.role == 'roughness':
            entry.locked = False
            entry.value = (.25, .25, .25, 1)
    assert publish() == {'FINISHED'}
    assert len(tree.nodes) == initial + 6
    verify()
    count = len(bpy.data.images)
    for index in range(8):
        assert edit(action='PAINT') == {'FINISHED'}
        assert publish() == {'FINISHED'}
        assert len(tree.nodes) == initial + 6 and len(bpy.data.images) == count + index + 1
    verify()
    path = str(folder / "published.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    verify()
    tree = material().node_tree
    expected = evaluate('color')
    engines = ['CYCLES'] + (['BLENDER_EEVEE'] if '--eevee' in sys.argv else [])
    for engine in engines:
        red = render(folder, engine, engine + '-published')
        assert red[0] > red[2] + .1, red
        assert publish(disconnect=True) == {'FINISHED'}
        assert len(tree.nodes) == initial
        assert shader().inputs['Base Color'].links[0].from_node.name == 'Artist Color'
        np.testing.assert_array_equal(evaluate('color'), expected)
        blue = render(folder, engine, engine + '-original')
        assert blue[2] > blue[0] + .1, blue
        assert publish() == {'FINISHED'}
    texture = next(n for n in tree.nodes if n.get(tag) == 1 and n.type == 'TEX_IMAGE')
    tree.nodes.remove(texture)
    state = len(tree.nodes), len(tree.links), len(bpy.data.images)
    try:
        publish()
    except RuntimeError:
        pass
    else:
        raise AssertionError("Replaced a modified adapter")
    assert state == (len(tree.nodes), len(tree.links), len(bpy.data.images))
    np.testing.assert_array_equal(evaluate('color'), expected)
    print("PASS reversible constant-size adapter, artist link, reopen and render", engines)


def tiled(folder):
    mat = bpy.context.object.active_material = bpy.data.materials.new('UDIM')
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    image = bpy.data.images.new("Tiles", 32, 32, tiled=True, alpha=True)
    image.filepath_raw = "//Authored.<UDIM>.png"
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1011, width=32, height=32, fill=True, alpha=True)
    for index, tile in enumerate(image.tiles):
        tile.pixels.foreach_set(np.random.default_rng(index).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    for role in ('color', 'roughness', 'metallic'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (.25, .25, .25, 1)
        if role == 'color':
            stack.add('TARGET', image=image, parent_uid=channel.uid)
    assert publish() == {'FINISHED'}
    before = outputs(), set(bpy.data.images)
    image.tiles.new(1012)
    try:
        publish()
    except RuntimeError:
        assert before == (outputs(), set(bpy.data.images))
    else:
        raise AssertionError("Published an incomplete UDIM")
    image.tiles.remove(image.tiles[-1])
    path = str(folder / "published-tiles.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for key, role in enumerate(('color', 'roughness', 'metallic'), 1):
        output = outputs()[key]
        assert len(output.packed_files) == 2
        assert [t.number for t in output.tiles] == [1001, 1011]
        for tile in output.tiles:
            pixels = np.array(tile.pixels[:], dtype=np.float32).reshape(32, 32, 4)
            if key != 1:
                pixels[..., :3] *= pixels[..., 3:]
            np.testing.assert_allclose(pixels, evaluate(role, tile=tile.number), atol=1e-5, rtol=0)
    assert publish(disconnect=True) == {'FINISHED'}
    assert not outputs()
    print("PASS packed UDIM publication, missing tile rollback and reload")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
        tiled(Path(tmp))
