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


def override_test(folder):
    from bl_operators import material_delivery as delivery, material_delivery_batch as batch
    from bl_operators.material_channels import read_texture, normalize
    mat = bpy.context.object.active_material
    assert bpy.ops.paint.native_layer(action='START', resolution=32) == {'FINISHED'}
    settings = mat.paint_stack
    source = evaluate('color')
    images = {}
    for i, role in enumerate(('color', 'metallic', 'roughness', 'height', 'normal', 'opacity', 'ao', 'emission')):
        assert bpy.ops.material.set_override(role=role) == {'FINISHED'}
        entry = settings.delivery.overrides[-1]
        image = entry.image = bpy.data.images.new(role, 7, 5, alpha=True, float_buffer=role != 'metallic')
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        image.pixels[:] = np.random.default_rng(i).random(7*5*4, dtype=np.float32)
        image.update()
        images[role] = read_texture(image, 32, 1001)
    fields = {role: value[..., :3] for role, value in images.items()}
    fields['normal'] = normalize(fields['normal']*2-1)*.5+.5
    fields['coverage'] = images['color'][..., 3:]
    fields['alpha'] = fields['coverage']*fields['opacity'][..., :1]
    for name, routes in [('Color', ('color.r', 'color.g', 'color.b', 'alpha')),
                         ('Normal', ('normal.r', 'normal.g', 'normal.b', 'coverage')),
                         ('Scalar', ('metallic', 'roughness', 'height', 'ao')),
                         ('Emission', ('emission.r', 'emission.g', 'emission.b', 'opacity'))]:
        item = delivery.add(settings.template, name, routes, fmt='EXR')
        expected = delivery.routed(settings.template, item, fields)
        actual = batch.native_map(settings, 1001, item)
        np.testing.assert_allclose(actual, expected, atol=2e-6, err_msg=name)
    batch.publish(bpy.context, folder)
    np.testing.assert_array_equal(evaluate('color'), source)
    entry = settings.delivery.overrides[0]
    entry.image = bpy.data.images.new("Missing UV Tile", 32, 32, alpha=True, tiled=True)
    try:
        batch.native_map(settings, 1011, settings.template.maps[0])
    except RuntimeError as error:
        assert 'tile' in str(error), error
    else:
        raise AssertionError("Replaced a missing override tile with 1001")
    print("PASS eight native overrides, 7x5 linear sampling, missing tile and authored paint unchanged")


def bases_test(folder):
    from bl_operators import material_delivery as delivery, material_delivery_batch as batch
    from bl_operators.paint_stack import principled
    mat = bpy.context.object.active_material
    shader = principled(mat)
    shader.inputs['Base Color'].default_value = (.1, .2, .3, 1)
    shader.inputs['Metallic'].default_value = .7
    shader.inputs['Alpha'].default_value = .82
    shader.inputs['Emission Color'].default_value = (.1, .15, .2, 1)
    shader.inputs['Emission Strength'].default_value = 2
    tree = mat.node_tree
    rough = tree.nodes.new("ShaderNodeValue")
    rough.outputs[0].default_value = .23
    tree.links.new(rough.outputs[0], shader.inputs['Roughness'])
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    layer.opacity = .4
    for role, value in (('color', (.6, .3, .2, 1)), ('roughness', (.8,)*4), ('metallic', (.4,)*4)):
        entry = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        entry.value = value
    settings = mat.paint_stack
    template = settings.template
    template.source = 'MATERIAL'
    color = delivery.add(template, 'Base', fmt='EXR')
    packed = delivery.add(template, 'Packed', ('roughness', 'metallic', 'emission.b', 'coverage'), fmt='EXR')
    for connected in (False, True):
        if connected:
            assert bpy.ops.paint.native_publish() == {'FINISHED'}
        for item, expected in ((color, [.3, .24, .26, .82]), (packed, [.458, .58, .4, .4])):
            actual = batch.native_map(settings, 1001, item)
            np.testing.assert_allclose(actual, np.broadcast_to(expected, actual.shape), atol=1e-6)
        batch.publish(bpy.context, folder)
    assert bpy.ops.paint.native_publish(disconnect=True) == {'FINISHED'}
    noise = tree.nodes.new('ShaderNodeTexNoise')
    tree.links.new(noise.outputs['Fac'], shader.inputs['Roughness'])
    before = set(bpy.data.images)
    assert bpy.ops.material.export_template(directory=str(folder)) == {'CANCELLED'}
    assert set(bpy.data.images) == before and not list(folder.glob('.textures-*'))
    print("PASS native constant bases, opacity, emission, coverage and procedural link refusal")


def bake_test(folder):
    from bl_operators import material_delivery_batch as batch
    from bl_operators.material_graph import pixels
    obj = bpy.context.object
    mat = obj.active_material
    assert bpy.ops.paint.native_layer(action='START', resolution=32) == {'FINISHED'}
    canvas = mat.native_paint.entries[mat.native_paint.active_uid].image
    canvas.pixels[:] = (1., 0., 0., 1.) * 1024
    canvas.update()
    assert bpy.ops.material.export_preset(preset='UNLIT') == {'FINISHED'}
    template = mat.paint_stack.template
    template.source = 'BAKE'
    item = template.maps[0]
    item.format, item.encoding = 'EXR', 'LINEAR'
    for connected in (False, True):
        if connected:
            assert bpy.ops.paint.native_publish(live=False) == {'FINISHED'}
            canvas.pixels[:] = (0., 0., 1., 1.) * 1024
            canvas.update()
        db = (bpy.data.images, bpy.data.materials, bpy.data.meshes, bpy.data.scenes, bpy.data.worlds)
        before = [set(items) for items in db]
        graph = [(node.name, getattr(node, 'image', None)) for node in mat.node_tree.nodes]
        for mode in ('COMBINED', 'EMIT'):
            template.pass_type = mode
            path, _ = batch.publish(bpy.context, folder)
            image = bpy.data.images.load(str(next(path.glob("*.exr"))))
            color = pixels(image)[..., :3].mean((0, 1))
            bpy.data.images.remove(image)
            if mode == 'EMIT':
                np.testing.assert_allclose(color, 0, atol=1e-6)
            else:
                channel = 2 if connected else 0
                assert color[channel] > color[2-channel] + .02, color
            assert before == [set(items) for items in db]
            assert graph == [(node.name, getattr(node, 'image', None)) for node in mat.node_tree.nodes]
            assert obj.active_material == mat and canvas.is_dirty
    print("PASS isolated native Combined and Emit, current paint over stale published color and cleanup")


def delivery_test(folder):
    import json
    from bl_operators import material_delivery as delivery, material_delivery_batch as batch
    from bl_operators.material_delivery_presets import PRESETS

    obj = bpy.context.object
    mat = obj.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    assert bpy.ops.paint.native_layer(action='START', resolution=32) == {'FINISHED'}
    owner = stack.entries[stack.entries[stack.active_uid].parent_uid].parent_uid
    for role in ('color', 'height', 'roughness', 'metallic', 'opacity', 'user_wear'):
        if role != 'color':
            assert bpy.ops.paint.native_layer(action='CANVAS', uid=owner, channel=role) == {'FINISHED'}
        image = stack.entries[stack.active_uid].image
        data = np.random.default_rng(len(role)).random((32, 32, 4), dtype=np.float32)
        data[:8, :, 3] = 0
        if role == 'height':
            data[:, :, 0] -= .5
        image.pixels.foreach_set(data.ravel())
        image.update()
    settings = mat.paint_stack
    template = settings.template
    template.padding = 3
    fields = {}
    for role in ('color', 'height', 'roughness', 'metallic', 'opacity', 'user_wear'):
        rgba = evaluate(role)
        coverage = rgba[..., 3:]
        if role == 'color':
            fields['coverage'] = coverage
        fields[role] = np.divide(rgba[..., :3], coverage, out=np.zeros_like(rgba[..., :3]), where=coverage > 0)
    fields['alpha'] = fields['coverage'] * fields['opacity'][..., :1]
    fields['bias'] = fields['height']*.5+.5
    for preset, *_ in PRESETS:
        assert bpy.ops.material.export_preset(preset=preset) == {'FINISHED'}
        fields['normal'] = evaluate('normal_dx' if template.convention == 'DIRECTX' else 'normal')[..., :3]
        custom = delivery.add(template, 'Extra', ('bias', '!coverage', 'user', .3), fmt='TGA', alpha='PREMUL')
        custom.routes[2].custom = 'user_wear'
        before = set(bpy.data.images)
        path, _ = batch.publish(bpy.context, folder)
        assert before == set(bpy.data.images)
        manifest = json.loads((path/'manifest.json').read_text())
        assert len(manifest['files']) == len(template.maps)
        for record, item in zip(manifest['files'], template.maps):
            assert record['size'] == 32
            expected = delivery.routed(template, item, fields)
            actual = batch.native_map(settings, 1001, item)
            np.testing.assert_allclose(actual, expected, atol=1e-6, err_msg=item.name)
            assert batch.verify(path/record['file'], item, actual) == record['sha256']
    worker = batch.stage(bpy.context, batch.plan(bpy.context, folder))
    next(worker)
    worker.close()
    assert not list(folder.glob('.textures-*'))
    template.source = 'MATERIAL'
    assert batch.plan(bpy.context, folder).errors
    template.source = 'PAINT'
    assert not mat.node_tree.nodes
    print("PASS six native presets, custom routing, edge extension, cancellation and decoded hashes")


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
    from bl_operators import material_delivery_batch as batch
    assert bpy.ops.material.export_preset(preset='UNLIT') == {'FINISHED'}
    first = obj.active_material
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
    obj.data.materials.append(first)
    assert bpy.ops.material.export_preset(preset='UNLIT') == {'FINISHED'}
    path, _ = batch.publish(bpy.context, folder, scope='OBJECT')
    assert {p.name for p in path.glob('*.png')} == {
        f"{first.name}_BaseColor.1001.png", "Tiled_BaseColor.1001.png", "Tiled_BaseColor.1011.png"}
    assert obj.active_material == mat
    first.paint_stack.delivery.enabled = False
    assert len(batch.plan(bpy.context, folder, 'OBJECT').files) == 2
    image.tiles.new(1012)
    jobs = batch.plan(bpy.context, folder, 'OBJECT')
    try:
        list(batch.stage(bpy.context, jobs))
    except RuntimeError as error:
        assert 'tile' in str(error), error
    else:
        raise AssertionError("Published an incomplete native batch")
    assert not jobs.destination.exists() and not list(folder.glob('.textures-*'))
    print("PASS sparse native delivery, inactive material, set exclusion and late tile rollback")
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
        override_test(Path(tmp))
        bpy.ops.wm.read_factory_settings(use_empty=False)
        bases_test(Path(tmp))
        bpy.ops.wm.read_factory_settings(use_empty=False)
        bake_test(Path(tmp))
        bpy.ops.wm.read_factory_settings(use_empty=False)
        delivery_test(Path(tmp))
        bpy.ops.wm.read_factory_settings(use_empty=False)
        test(Path(tmp))
