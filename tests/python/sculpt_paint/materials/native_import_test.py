# SPDX-License-Identifier: GPL-2.0-or-later
"""Run against the immutable backend_corpus.py fixture with -- DIR."""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_import
from backend_corpus import snapshot


def inspect(mat):
    return [(e.uid, e.parent_uid, e.kind, e.name, e.role, e.opacity, e.hidden, e.locked, e.blend,
             e.value[:], e.image.packed_file.data if e.image else None)
            for e in mat.native_paint.entries]


def check(mat):
    assert not list(native_import.issues(mat)), list(native_import.issues(mat))
    before = snapshot(mat)
    try:
        mat.native_paint.initialize(resolution=mat.paint_stack.resolution)
    except RuntimeError as error:
        assert "separate material" in str(error)
    else:
        raise AssertionError("Native setup accepted a material with a legacy stack")
    assert snapshot(mat) == before
    result = native_import.convert_copy(mat, detach=False)
    assert snapshot(mat) == before
    assert mat.native_paint.version == 0
    assert result.native_paint.is_valid and not result.paint_stack.layers
    obj = bpy.context.object
    original = obj.active_material
    obj.active_material = result
    assert not bpy.ops.material.paint_stack_setup.poll()
    obj.active_material = original
    layers = [entry for entry in result.native_paint.entries if entry.kind == 'LAYER']
    assert [entry.uid for entry in layers] == [layer.uid for layer in mat.paint_stack.layers]
    for layer, entry in zip(mat.paint_stack.layers, layers):
        assert entry.hidden != layer.visible
        target = result.native_paint.entries[native_import.key(layer.uid, 'target/color')]
        assert target.image != layer.coverage
        assert target.image.packed_file.data == layer.coverage.packed_file.data
    other = native_import.convert_copy(mat, detach=False)
    assert inspect(other) == inspect(result)
    assert list(native_import.issues(result)) == ["Already converted"]
    return result


def detached(mat):
    from backend_corpus import maps
    from native_eval import compare
    obj = bpy.context.object
    before = snapshot(mat)
    expected = dict(maps(mat))
    result = native_import.convert_copy(mat, detach=True)
    assert snapshot(mat) == before and obj.active_material == mat
    assert all(not n.get('paint_role') for n in result.node_tree.nodes)
    shader = native_import.paint_stack.principled(result)
    assert shader.inputs['IOR'].is_linked
    obj.active_material = result
    for role, value in expected.items():
        compare(role, value)
    assert bpy.ops.paint.native_publish() == {'FINISHED'}
    assert bpy.ops.paint.native_publish(disconnect=True) == {'FINISHED'}
    assert shader.inputs['IOR'].is_linked
    obj.active_material = mat
    assert snapshot(mat) == before
    copy = mat.copy()
    tree = copy.node_tree
    _, restore = native_import.original_inputs(copy)
    base = next(base for target, base in restore if target.name == 'Base Color')
    artist = tree.nodes.new('ShaderNodeRGB')
    artist.name = 'Original RGB'
    tree.links.new(artist.outputs[0], base)
    converted = native_import.convert_copy(copy)
    socket = native_import.paint_stack.principled(converted).inputs['Base Color']
    assert socket.links[0].from_node.name == artist.name
    assert base.links[0].from_node == artist
    bpy.data.materials.remove(copy)
    for mode in ('muted', 'rewired', 'extra', 'factor', 'alpha', 'operation', 'opacity',
                 'internal_mute', 'blend', 'pigment'):
        copy = mat.copy()
        tree = copy.node_tree
        shader = native_import.paint_stack.principled(copy)
        link = shader.inputs['Base Color'].links[0]
        if mode == 'muted':
            link.from_node.mute = True
        elif mode == 'rewired':
            tree.links.new(shader.inputs['Roughness'].links[0].from_socket, link.to_socket)
        elif mode == 'extra':
            tree.links.new(link.from_socket, shader.inputs['Emission Color'])
        else:
            uid = copy.paint_stack.layers[0].uid
            nodes = {n.get('paint_role'): n for n in tree.nodes if n.get('paint_uid') == uid}
            if mode == 'factor':
                tree.links.new(nodes['fill'].outputs[0], nodes['color'].inputs[0])
            elif mode == 'alpha':
                tree.links.new(nodes['canvas'].outputs['Color'], nodes['fill'].inputs[0])
            elif mode == 'operation':
                nodes['clip'].operation = 'ADD'
            elif mode == 'opacity':
                nodes['coverage'].inputs[1].default_value = .123
            elif mode == 'blend':
                nodes['color'].blend_type = 'SCREEN' if nodes['color'].blend_type == 'MIX' else 'MIX'
            elif mode == 'pigment':
                tree.links.new(nodes['canvas'].outputs['Alpha'], nodes['color'].inputs[7])
            elif mode == 'internal_mute':
                nodes['fill'].mute = True
        assert list(native_import.issues(copy)), mode
        count = len(bpy.data.materials), len(bpy.data.images)
        try:
            native_import.convert_copy(copy, detach=True)
        except ValueError:
            assert count == (len(bpy.data.materials), len(bpy.data.images))
        else:
            raise AssertionError(mode)
        bpy.data.materials.remove(copy)
    print("PASS detached migration, artist input, native maps, adapter and edited link refusals")


def test(folder):
    for name in ('edited', 'broken', 'dependencies'):
        bpy.ops.wm.open_mainfile(filepath=str(folder / (name + '.blend')), load_ui=False)
        mat = bpy.context.object.active_material
        counts = len(bpy.data.materials), len(bpy.data.images)
        assert tuple(native_import.issues(mat)), name
        try:
            native_import.convert_copy(mat)
        except ValueError:
            pass
        else:
            raise AssertionError(name)
        assert counts == (len(bpy.data.materials), len(bpy.data.images))
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    check(mat)
    from bl_operators import material_channel_paint
    layer = mat.paint_stack.active
    material_channel_paint.add_canvas(layer, "height")
    layer.lock_height = False
    check(mat)
    signed = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'signed_paint')
    signed.inputs[2].default_value = 0
    assert any("signed_paint" in message for message in native_import.issues(mat))
    mat.paint_stack.version = 100
    assert list(native_import.issues(mat)) == ["Unknown paint version"]
    bpy.ops.wm.open_mainfile(filepath=str(folder / 'mixed.blend'), load_ui=False)
    mat = bpy.context.object.active_material
    result = check(mat)
    detached(mat)
    assert snapshot(result)['links'] == snapshot(mat)['links']
    from bl_operators import material_layers
    from backend_corpus import maps
    from native_eval import compare
    stack = mat.paint_stack
    material_layers.folder(stack, [layer.uid for layer in stack.layers], "Surface", "")
    group = stack.groups["Surface"]
    group.opacity = .35
    for isolated in (False, True):
        group.isolate = isolated
        expected_maps = dict(maps(mat))
        grouped = check(mat)
        assert grouped.native_paint.entries[group.uid].opacity == group.opacity
        bpy.context.object.active_material = grouped
        for role, expected_map in expected_maps.items():
            compare(role, expected_map)
        bpy.context.object.active_material = mat
    group.parent_uid = group.uid
    assert any("cyclic" in error for error in native_import.issues(mat))
    group.parent_uid = ""
    stack.delivery.overrides.add().enabled = False
    assert any("overrides" in error for error in native_import.issues(mat))
    override = stack.delivery.overrides[0]
    override.image = bpy.data.images.new("Stored Override", 7, 5, alpha=True, float_buffer=True)
    override.image.pixels[:] = (.45, .2, .4, 1.) * 35
    override.image.update()
    override.image.pack()
    stack.delivery.enabled = False
    stack.delivery.locked = True
    stack.normal_strength = 6.25
    assert bpy.ops.material.export_preset(preset='UNREAL') == {'FINISHED'}
    stack.template.padding = 5
    stack.template.pattern = "{object}_{map}_{udim}"
    saved = native_import.convert_copy(mat)
    assert all(item.locked for item in saved.native_paint.entries if item.kind == 'LAYER')
    assert saved.paint_stack.delivery.overrides[0].image != override.image
    stack.template.maps.clear()
    stack.template.padding = 1
    stack.delivery.enabled = True
    saved_name = saved.name
    name, expected = result.name, inspect(result)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'converted.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        assert inspect(bpy.data.materials[name]) == expected
        saved = bpy.data.materials[saved_name]
        settings = saved.paint_stack
        assert not settings.layers and not settings.delivery.enabled and settings.normal_strength == 6.25
        override = settings.delivery.overrides[0]
        assert not override.enabled and abs(override.image.pixels[0] - .45) < 1e-6
        assert settings.template.pattern == "{object}_{map}_{udim}" and settings.template.padding == 5
        assert settings.template.convention == 'DIRECTX'
        assert [r.source for r in settings.template.maps["ORM"].routes] == [
            "ao", "roughness", "metallic", "constant"]
        bpy.context.object.active_material = saved
        assert bpy.ops.material.export_template(directory=tmp) == {'FINISHED'}
        assert len(list((Path(tmp)/'Textures-v001').glob('*.png'))) == 3
    print("PASS independent migrated templates, set exclusion, locked layers and delivery after reopen")
    print("PASS isolated V1/V2 conversion, repeatability, artist links, rejection and reopen")


def frozen_style(folder):
    import numpy as np
    from native_eval import evaluate
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'v1.blend'), load_ui=False) == {'FINISHED'}
    mat = bpy.data.materials['V1 Paint']
    obj = next(o for o in bpy.context.scene.objects if o.active_material == mat)
    bpy.context.view_layer.objects.active = obj
    obj.active_material = native_import.convert_copy(mat, detach=True)
    obj.active_material.node_tree.nodes.clear()
    stack = obj.active_material.native_paint
    with np.load(folder / 'V1 Paint.npz') as fixture:
        for role in native_import.paint_stack.CHANNELS:
            result = evaluate(role)
            expected = fixture[role + '-1001']
            if expected.shape[-1] == 2:
                result = result[..., (0, 3)]
            np.testing.assert_allclose(result, expected, atol=1e-5, rtol=0, err_msg=role)
        pigment = next(e for e in stack.entries if e.kind == 'TARGET' and e.role == 'PIGMENT')
        np.testing.assert_array_equal(pigment.image.pixels[:], fixture['style'].ravel())
    print("PASS immutable V1 Paint reference, all channels and original style pixels")


def frozen_sculpt(folder):
    import numpy as np
    from native_eval import evaluate
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'v1.blend'), load_ui=False) == {'FINISHED'}
    mat = bpy.data.materials['V1 Relief']
    obj = bpy.context.object
    assert obj.active_material == mat
    converted = native_import.convert_copy(mat, detach=True)
    obj.active_material = converted
    converted.node_tree.nodes.clear()
    stack = converted.native_paint
    for entry in mat.paint_stack.sculpt_maps:
        item = next(e for e in stack.entries if e.name == entry.name)
        assert item.image != entry.image and item.locked
        assert item.hidden == entry.stale
        assert item.image['_gu_sculpt_signature'] == entry.signature
        assert item.image['_gu_sculpt_padding'] == mat.paint_stack.sculpt_padding
    with tempfile.TemporaryDirectory() as output:
        path = str(Path(output) / 'sculpt.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        directory = Path(output) / 'Export'
        assert bpy.ops.paint.native_export(directory=str(directory)) == {'FINISHED'}
        assert len(list(directory.glob('sculpt_*.exr'))) == 8
        from native_export import export
        local = bpy.context.object.active_material.native_paint
        signal = next(e for e in local.entries if e.role == 'sculpt_wear')
        signal.hidden = True
        export(Path(output) / 'Stale', success=False)
        assert not (Path(output) / 'Stale').exists()
        signal.hidden = False
        with np.load(folder / 'V1 Relief.npz') as fixture:
            for name in fixture.files:
                role, tile = name.split('-')
                channel = role.lower().replace(" ", "_")
                actual = evaluate(channel, tile=int(tile))
                expected = fixture[name]
                if role.startswith('Sculpt '):
                    np.testing.assert_array_equal(actual.ravel(), expected.ravel())
                    img = bpy.data.images.load(str(directory / f'{channel}.{tile}.exr'))
                    np.testing.assert_array_equal(img.pixels[:], expected.ravel())
                    bpy.data.images.remove(img)
                else:
                    if expected.shape[-1] == 2:
                        actual = actual[..., (0, 3)]
                    np.testing.assert_allclose(actual, expected, atol=1e-5, rtol=0, err_msg=name)
    print("PASS immutable V1 Relief, two tiles, eight sculpt EXRs and all paint maps")


if __name__ == '__main__':
    test(Path(sys.argv[-1]).resolve())
    frozen_style(Path(sys.argv[-1]).resolve() / 'v1')
    frozen_sculpt(Path(sys.argv[-1]).resolve() / 'v1')
