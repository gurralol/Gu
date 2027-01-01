# SPDX-License-Identifier: GPL-2.0-or-later
"""Check stable native animation paths and evaluated output after layer edits."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate


def material():
    return bpy.context.object.active_material


def keyed_stack(folder):
    mat = material()
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    uid = 'ink "A" \\ edge'
    layer = stack.add('LAYER', name='Ink', uid=uid)
    layer.fill = True
    channel = stack.add('CHANNEL', role='color', parent_uid=uid)
    channel.value = (.25, 0, .75, 1)
    other = stack.add('LAYER', name='Ink')
    other.fill = True
    other_uid = other.uid
    other.opacity = .125
    for frame, amount in ((1, .25), (11, .75)):
        layer.opacity = amount
        channel.value[1] = amount
        assert layer.keyframe_insert(data_path='opacity', frame=frame)
        assert channel.keyframe_insert(data_path='value', index=1, frame=frame)
    assert mat.path_resolve(layer.path_from_id()) == layer

    def verify():
        for frame, amount in ((11, .75), (1, .25), (6, .5)):
            bpy.context.scene.frame_set(frame)
            entries = material().native_paint.entries
            assert entries[uid].opacity == amount, (frame, entries[uid].opacity)
            assert entries[other_uid].opacity == .125
            expected = np.array([.25, amount, .75, 1]) * amount
            np.testing.assert_allclose(evaluate('color')[0, 0], expected, atol=1e-6)

    verify()
    assert bpy.ops.paint.native_layer(action='UP', uid=uid) == {'FINISHED'}
    assert stack.entries[0] == other
    verify()
    path = str(folder / 'keyed.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    verify()
    print("PASS escaped animation paths, reordered opacity and color keys, subrange and reload")


def live_stack(folder):
    from native_publish import edit, publish, verify, render
    bpy.ops.wm.read_factory_settings()
    stack = material().native_paint
    stack.initialize(resolution=32)
    assert edit(action='FILL') == {'FINISHED'}
    channel = next(e for e in stack.entries if e.role == 'color')
    for frame, color in ((1, (1, .001, .001)), (3, (.001, .001, 1))):
        channel.value = (*color, 1)
        assert channel.keyframe_insert(data_path='value', frame=frame)
    assert publish(live=True) == {'FINISHED'}
    scene = bpy.context.scene
    for frame in (1, 3, 2):
        scene.frame_set(frame)
        verify()
    path = str(folder / 'live.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    scene = bpy.context.scene
    for engine in ['CYCLES'] + (['BLENDER_EEVEE'] if '--eevee' in sys.argv else []):
        for frame, index in ((1, 0), (3, 2)):
            scene.frame_set(frame)
            verify()
            rgb = render(folder, engine, f'{engine}-{frame}')
            assert rgb[index] > rgb[2-index] + .1, (engine, frame, rgb)
        # Exercise the renderer's own frame advancement without frame_set.
        scene.frame_start, scene.frame_end, scene.frame_step = 1, 3, 2
        scene.render.filepath = str(folder / (engine + '-sequence-####'))
        assert bpy.ops.render.render(animation=True) == {'FINISHED'}
        for frame, index in ((1, 0), (3, 2)):
            image = bpy.data.images.load(scene.render.frame_path(frame=frame))
            rgb = np.array(image.pixels[:]).reshape(96, 96, 4)[38:58, 38:58, :3].mean(axis=(0, 1))
            bpy.data.images.remove(image)
            assert rgb[index] > rgb[2-index] + .1, (engine, frame, rgb)
    print("PASS live animated keys, frame changes, background rendering and reload")


def migrate(folder, nla=False):
    from bl_operators import material_layers
    from bl_operators.material_stack_v2 import add_effect
    from bpy_extras.anim_utils import animdata_get_channelbag_for_assigned_slot
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
    import native_import
    from backend_corpus import maps
    bpy.ops.wm.read_factory_settings()
    mat = material()
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.paint_rgb = False
    layer.lock_height = layer.lock_roughness = layer.lock_metallic = False
    layer.color_settings.pattern = 'STRIPES'
    layer.height_settings.pattern_source = 'color'
    layer.height_settings.use_pattern_as_mask = False
    material_layers.folder(stack, [layer.uid], "Ink", "")
    group = stack.groups['Ink']
    effect = add_effect(layer, 'Amount', kind='FILL', value=.3)
    for frame, value in ((1, .2), (7, .8)):
        layer.opacity = value
        layer.color = (value, .5, 1-value)
        layer.height = -value
        layer.low_height = .5 * value
        layer.roughness = value
        layer.metallic = 1-value
        layer.color_settings.scale = 5.3 * value
        layer.height_settings.strength = 1-value
        layer.exposure = 0 if frame == 7 else .6
        layer.saturation = 1 if frame == 7 else .3
        layer.roughness_offset = 0 if frame == 7 else .12
        for prop in ('height', 'low_height', 'roughness', 'metallic', 'exposure', 'saturation', 'roughness_offset'):
            assert layer.keyframe_insert(data_path=prop, frame=frame)
        assert layer.color_settings.keyframe_insert(data_path='scale', frame=frame)
        assert layer.height_settings.keyframe_insert(data_path='strength', frame=frame)
        effect.mix = value
        group.opacity = 1-value
        assert group.keyframe_insert(data_path="opacity", frame=frame)
        for owner, prop in ((layer, 'color'), (layer, 'opacity'), (effect, 'mix')):
            assert owner.keyframe_insert(data_path=prop, frame=frame)
    uid = layer.uid
    original = mat.animation_data.action

    def paths(m):
        return [(f.data_path, f.array_index) for f in animdata_get_channelbag_for_assigned_slot(m.animation_data).fcurves]

    before = paths(mat)
    if nla:
        adt = mat.animation_data
        slot = adt.action_slot
        adt.action = None
        track = adt.nla_tracks.new()
        for start in (1, 15):
            strip = track.strips.new('Ink', start, original)
            strip.action_slot = slot
            strip.scale = 1.5
        converted = native_import.convert_copy(mat)
        clips = converted.animation_data.nla_tracks[0].strips
        assert clips[0].action == clips[1].action != original
        assert all(strip.action == original for strip in track.strips)
        assert all(f.data_path.startswith('native_paint.entries[')
                   for f in native_import.bound_curves(clips[0].action, clips[0].action_slot))
        assert before == [(f.data_path, f.array_index) for f in native_import.bound_curves(original, slot)]
        values = {}
        for frame in (1, 5, 10, 15, 20, 24):
            bpy.context.scene.frame_set(frame)
            values[frame] = layer.opacity
        assert values[1] < values[5] < values[10] and values[15] < values[20] < values[24]
        bpy.context.object.active_material = converted
        path = str(folder / 'converted-nla.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
        for frame in reversed(values):
            bpy.context.scene.frame_set(frame)
            assert material().native_paint.entries[uid].opacity == values[frame], frame
        print("PASS independent NLA strips, shared action, retiming and reload")
        return
    converted = native_import.convert_copy(mat)
    assert converted.animation_data.action != original and mat.animation_data.action == original
    assert len(before) == 15 and len(paths(converted)) == len(before)
    assert paths(mat) == before and all(p.startswith('native_paint.entries[') for p, _ in paths(converted))
    expected = {}
    for frame in (1, 3, 5, 7):
        bpy.context.scene.frame_set(frame)
        expected[frame] = dict(maps(mat))
    for role in expected[1]:
        assert np.any(expected[1][role] != expected[7][role]), role
    layer.keyframe_insert(data_path='visible', frame=1)
    assert any("Unsupported material animation path" in msg for msg in native_import.issues(mat))
    bpy.context.object.active_material = converted
    path = str(folder / 'converted.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for frame in (7, 3, 1, 5):
        bpy.context.scene.frame_set(frame)
        for role, reference in expected[frame].items():
            actual = evaluate(role)
            if reference.shape[-1] == 2:
                np.testing.assert_array_equal(actual[..., 0], actual[..., 1])
                np.testing.assert_array_equal(actual[..., 0], actual[..., 2])
                actual = actual[..., (0, 3)]
            np.testing.assert_allclose(actual, reference, atol=1e-5, rtol=0, err_msg=role)
    assert material().native_paint.entries[uid].opacity > .5
    print("PASS independent migrated action, interpolated keys, unsupported path refusal and reload")


with tempfile.TemporaryDirectory() as tmp:
    keyed_stack(Path(tmp))
    live_stack(Path(tmp))
    migrate(Path(tmp))
    migrate(Path(tmp), nla=True)


def optional(folder, constant=False):
    from bl_operators import material_channels, material_channel_paint, material_eval
    import native_import
    bpy.ops.wm.read_factory_settings()
    mat = material()
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    layer = stack.active
    layer.coverage.pixels[:4] = (.1, .2, .4, .7)
    layer.coverage.update()
    layer.coverage.pack()
    properties = [('ior', 'range_max'), ('emission', 'energy'), ('specular', 'scalar'),
                  ('coat_tint', 'color'), ('opacity', 'amount')]
    if constant:
        properties.extend([('normal', 'vector'), ('coat_normal', 'vector')])
    for role, prop in properties:
        output = material_channels.add_output(layer, role)
        if role == 'ior' or (role == 'emission' and not constant):
            image = material_channel_paint.add_canvas(layer, role).image
            image.pixels[:4] = (.5, .2, .4, .8)
            image.update()
            image.pack()
        if role == 'opacity':
            output.scalar = .3
        for frame, value in ((1, .2), (9, .9)):
            if prop == 'vector':
                output.vector = (value-.65, .25, 1-value)
                output.amount = .6
            else:
                setattr(output, prop, (value, .4, 1-value) if prop == 'color' else value)
            if constant and role == 'emission':
                output.color = (1-value, .5, value)
                output.energy = 0 if frame == 1 else 4
                assert output.keyframe_insert(data_path='color', frame=frame)
            assert output.keyframe_insert(data_path=prop, frame=frame)
    expected = {}
    for frame in (1, 6, 9):
        bpy.context.scene.frame_set(frame)
        fields = material_eval.evaluate_all(stack)
        material_channels.evaluate(stack, 1001, fields)
        for role, _ in properties:
            expected[frame, role] = np.concatenate(fields[role], axis=-1)
    result = native_import.convert_copy(mat)
    bpy.context.object.active_material = result
    path = str(folder / 'optional-animation.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for role, _ in properties:
        assert not np.array_equal(expected[1, role], expected[9, role]), role
        for frame in (9, 1, 6):
            bpy.context.scene.frame_set(frame)
            value = evaluate(role)
            if expected[frame, role].shape[-1] == 2:
                value = value[..., (0, 3)]
            np.testing.assert_allclose(value, expected[frame, role], atol=1e-6, rtol=0, err_msg=role)
    print("PASS animated optional channels, range, energy, scalar, tint, amount and cold frame order")


with tempfile.TemporaryDirectory() as tmp:
    optional(Path(tmp))
    optional(Path(tmp), constant=True)


def migrate_drivers(folder):
    import native_import
    bpy.ops.wm.read_factory_settings()
    mat = material()
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    uid = layer.uid
    layer.fill = True
    layer.roughness = .25
    driver = layer.driver_add('opacity').driver
    driver.expression = 'amount + frame * 0.01'
    variable = driver.variables.new()
    variable.name = 'amount'
    target = variable.targets[0]
    target.id_type = 'MATERIAL'
    target.id = mat
    target.data_path = layer.path_from_id('roughness')
    assert any("Unsupported material driver input" in msg for msg in native_import.issues(mat))
    mat["gain"] = .25
    target.data_path = '["gain"]'
    driver.use_self = True
    assert any("Unsupported material driver" in msg for msg in native_import.issues(mat))
    driver.use_self = False
    bpy.context.scene.frame_set(2)
    from bl_operators import paint_stack
    paint_stack.sync_layer(layer, None)
    result = native_import.convert_copy(mat)
    curve = result.animation_data.drivers[0]
    copied = curve.driver.variables[0].targets[0]
    assert copied.id == result and target.id == mat
    assert target.data_path == '["gain"]'
    assert result.path_resolve(copied.data_path) == .25
    mat["gain"] = .75
    bpy.context.object.active_material = result
    path = str(folder / 'converted-driver.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for frame in (10, 4, 17):
        bpy.context.scene.frame_set(frame)
        assert abs(material().native_paint.entries[uid].opacity - (.25 + frame * .01)) < 1e-6
    print("PASS driver destination and self-reference remapping, source isolation and reload")


with tempfile.TemporaryDirectory() as tmp:
    migrate_drivers(Path(tmp))
