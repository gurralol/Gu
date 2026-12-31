# SPDX-License-Identifier: GPL-2.0-or-later
"""Freeze legacy projects once with -- --save DIR. Use -- --verify DIR in a fresh process."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_eval, paint_stack

sys.path.insert(0, str(Path(__file__).resolve().parent))
import version_one


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(mat):
    stack = mat.paint_stack
    layers = []
    for layer in stack.layers:
        fields = {k: getattr(layer, k) for k in ('uid', 'name', 'opacity', 'visible', 'locked',
                                                  'fill', 'paint_rgb', 'paint_target', 'use_mask', 'invert_mask')}
        fields['color'] = list(layer.color)
        fields['channels'] = {key: [getattr(layer, key + '_settings').blend, getattr(layer, 'lock_' + key)]
                              for key in paint_stack.CHANNELS}
        fields['sources'] = {}
        sources = [('coverage', layer.coverage), ('mask', layer.mask), ('pigment', layer.pigment)]
        sources.extend((item.name, item.image) for item in layer.canvases)
        for key, image in sources:
            if not image:
                continue
            tiles = {}
            for number in paint_stack.tile_numbers(stack):
                buf = paint_stack.tile_buffer(image, number)
                data = np.empty(len(buf.pixels), np.float32)
                buf.pixels.foreach_get(data)
                assert data.size and np.isfinite(data).all()
                tiles[str(number)] = digest(data)
            fields['sources'][key] = [image.name, image.colorspace_settings.name, image.alpha_mode, tiles]
        layers.append(fields)
    links = sorted([link.from_node.name, link.from_socket.identifier, link.to_node.name, link.to_socket.identifier]
                   for link in mat.node_tree.links if link.from_node.name.startswith("Artist"))
    return dict(layers=layers, links=links, active=stack.active_index, version=stack.version)


def render(folder):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 96
    scene.render.resolution_percentage = 100
    scene.render.filepath = str(folder / "reference.png")
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    image = bpy.data.images.load(scene.render.filepath)
    data = np.array(image.pixels[:], dtype=np.float32)
    assert np.ptp(data[::4]) > .05
    bpy.data.images.remove(image)
    return data


def maps(mat):
    for role in paint_stack.CHANNELS:
        values, alpha = material_eval.evaluate(mat.paint_stack, role, backend='CPU')
        yield role, np.concatenate((values, alpha), axis=-1)


def create(folder):
    folder.mkdir(parents=True, exist_ok=False)
    version_one.generate(folder / 'v1')
    v1 = {name: snapshot(bpy.data.materials[name]) for name in ('V1 Paint', 'V1 Relief')}
    (folder / 'v1.json').write_text(json.dumps(v1, indent=2))
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 64
    ops = bpy.ops.material
    assert ops.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    tree = mat.node_tree
    artist = tree.nodes.new("ShaderNodeValue")
    artist.name = 'Artist IOR'
    artist.outputs[0].default_value = 1.48
    tree.links.new(artist.outputs[0], paint_stack.principled(mat).inputs['IOR'])
    assert ops.paint_channel_select(role='roughness') == {'FINISHED'}
    assert ops.paint_layer_mask() == {'FINISHED'}
    rng = np.random.default_rng(128)
    for image in paint_stack.layer_images(mat.paint_stack.active):
        if image:
            image.pixels.foreach_set(rng.random(len(image.pixels), dtype=np.float32))
            image.update()
    assert ops.paint_layer_edit(action='COPY') == {'FINISHED'}
    mat.paint_stack.active.visible = False
    bpy.ops.ed.undo_push(message="Baseline")
    bpy.ops.object.mode_set(mode='SCULPT')
    assert bpy.ops.sculpt.layer_edit(action='ADD', name="Details") == {'FINISHED'}
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'mixed.blend')) == {'FINISHED'}
    (folder / 'mixed.json').write_text(json.dumps(snapshot(mat), indent=2))
    np.savez_compressed(folder / 'maps.npz', **dict(maps(mat)))
    render(folder)
    # Independent negative fixtures. Keep the original file unchanged.
    canvas = next(n for n in tree.nodes if n.get('paint_role') == 'canvas')
    canvas.interpolation = 'Closest'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'edited.blend')) == {'FINISHED'}
    tree.nodes.remove(canvas)
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'broken.blend')) == {'FINISHED'}
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 64
    mat.paint_stack.tile_list = '1001,1002'
    assert ops.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    image = mat.paint_stack.active.coverage
    image.tiles.remove(image.tiles[1])
    external = bpy.data.images.new("External", 64, 64)
    external.filepath_raw = str(folder / "external.png")
    external.save()
    mat.node_tree.nodes.new('ShaderNodeTexImage').image = external
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'dependencies.blend')) == {'FINISHED'}
    manifest = {str(f.relative_to(folder)): digest(f.read_bytes()) for f in folder.rglob('*') if f.is_file()}
    (folder / 'manifest.json').write_text(json.dumps(manifest, indent=2))


def verify(folder):
    for name, expected in json.loads((folder / 'manifest.json').read_text()).items():
        assert digest((folder / name).read_bytes()) == expected, name
    version_one.verify(folder / 'v1')
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'v1/v1.blend'), load_ui=False) == {'FINISHED'}
    for name, state in json.loads((folder / 'v1.json').read_text()).items():
        assert snapshot(bpy.data.materials[name]) == state, name
    for name in ('edited', 'broken', 'dependencies', 'mixed'):
        assert bpy.ops.wm.open_mainfile(filepath=str(folder / (name + '.blend')), load_ui=False) == {'FINISHED'}
        mat = bpy.context.object.active_material
        canvases = [n for n in mat.node_tree.nodes if n.get('paint_role') == 'canvas']
        if name == 'edited':
            assert any(n.interpolation == 'Closest' for n in canvases)
        elif name == 'broken':
            assert len(canvases) < len(mat.paint_stack.layers)
        elif name == 'dependencies':
            assert any('missing tile' in issue for issue in paint_stack.image_issues(mat.paint_stack))
            assert not bpy.data.images['External'].packed_file
    assert '_bp_sculpt_layers' in bpy.context.object.data
    assert snapshot(mat) == json.loads((folder / 'mixed.json').read_text())
    with np.load(folder / 'maps.npz', allow_pickle=False) as expected:
        for role, value in maps(mat):
            np.testing.assert_allclose(value, expected[role], rtol=0, atol=1e-5)
    with tempfile.TemporaryDirectory() as tmp:
        actual = render(Path(tmp))
        expected = bpy.data.images.load(str(folder / 'reference.png'))
        np.testing.assert_allclose(actual, expected.pixels[:], rtol=0, atol=1/255)
    print("PASS frozen paint corpus, artist link, source bytes, maps and Cycles reference")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--save', type=Path)
    group.add_argument('--verify', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    if args.save:
        create(args.save.resolve())
    verify((args.save or args.verify).resolve())
