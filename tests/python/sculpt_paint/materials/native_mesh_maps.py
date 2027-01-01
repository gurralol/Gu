# SPDX-License-Identifier: GPL-2.0-or-later
"""Native thresholded and direct map masks from independent packed mesh bakes."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_eval, material_stack_v2, paint_maps
from bl_operators.material_bake import map_key
from bl_operators.paint_stack import tile_buffer

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from native_eval import evaluate
import native_import


def test(tiles, folder):
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 64
    stack.tile_list = ','.join(map(str, tiles))
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.height = -.4
    layer.lock_height = False
    rng = np.random.default_rng(16)
    originals = {}
    for number in tiles:
        for role in ('AO', 'CURVATURE', 'CAVITY'):
            values = rng.random((64, 64, 4), dtype=np.float32)
            values[..., 0] = values[..., 0]*1.3 - .15
            values[:4, :, 3] = 0
            values[4:30, :, 3] = 1
            entry = stack.maps.add()
            entry.name = map_key(role, number)
            entry.image = paint_maps.packed_map(role, values, channel_packed=True)
            entry.stale = False
            originals[role, number] = values.ravel()
    add = material_stack_v2.add_effect
    add(layer, "Wear", map_role='CURVATURE', strength=.8, threshold=.65, width=.45,
        edge_width=3, noise=.71, seed=7, scale=9.6)
    add(layer, "Cavities", map_role='CAVITY', threshold=.35, width=0, invert=True, operation='ADD', mix=.63)
    add(layer, "AO", kind='MAP', map_role='AO', invert=True, mix=.8)
    add(layer, "AO twice", kind='MAP', map_role='AO', mix=.2, operation='MAX')
    entry.stale = True
    assert any("CAVITY" in msg for msg in native_import.issues(mat))
    entry.stale = False
    from bl_operators import material_channels
    output = material_channels.add_output(layer, 'ao')
    output.scalar, output.amount = .34, .55
    ao = stack.maps[map_key('AO', tiles[-1])]
    ao.stale = True
    assert any("AO" in msg for msg in native_import.issues(mat))
    ao.stale = False
    reference = {}
    for number in tiles:
        fields = material_eval.evaluate_all(stack, tile=number)
        material_channels.evaluate(stack, number, fields)
        reference['ao', number] = np.concatenate(fields['ao'], -1)
        for role in ('color', 'height'):
            values, alpha = material_eval.evaluate(stack, role, tile=number, backend='CPU')
            reference[role, number] = np.concatenate((values, alpha), -1)
            assert not np.any(alpha[:4]) and np.any(alpha[4:])
    copy = native_import.convert_copy(mat)
    bpy.context.object.active_material = copy
    saved = {}
    for (role, number), expected in reference.items():
        data = saved[role, number] = evaluate(role, 13, tile=number)
        np.testing.assert_array_equal(evaluate(role, tile=number), data)
        if role in {'height', 'ao'}:
            data = data[..., (0, 3)]
        np.testing.assert_allclose(data, expected, rtol=0, atol=1e-5)
    sources = {}
    for item in copy.native_paint.entries:
        if item.kind != 'TARGET' or not item.role:
            continue
        assert item.locked
        assert sources.setdefault(item.role, item.image) == item.image
        assert len(item.image.packed_files) == len(tiles)
        for number in tiles:
            assert item.image != stack.maps[map_key(item.role, number)].image
            np.testing.assert_array_equal(tile_buffer(item.image, number).pixels[:], originals[item.role, number])
    assert len(sources) == 3
    native = copy.native_paint
    mesh_ao = next(e for e in native.entries if e.role == 'AO' and
                   native.entries[e.parent_uid].role == 'GRAPH_MAPS')
    mesh_ao.hidden = True
    try:
        evaluate('ao')
    except RuntimeError as err:
        assert 'ambient occlusion' in str(err)
    else:
        raise AssertionError("Stale AO silently replaced")
    mesh_ao.hidden = False
    path = str(folder / "maps.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for (role, number), data in saved.items():
        np.testing.assert_array_equal(evaluate(role, tile=number), data)
    print("PASS packed maps, UV validity, levels, inversion, edge, stale rejection and reload", tiles)


def generators(folder, with_ao, world=False):
    from bl_operators import material_generators
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 64
    stack.tile_list = '1001,1011'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.lock_height = False
    layer.height = -.34
    rng = np.random.default_rng(413)
    for number in (1001, 1011):
        for role in ('CURVATURE', 'CAVITY', 'NORMAL', 'THICKNESS', 'MATERIAL_ID'):
            values = rng.random((64, 64, 4), dtype=np.float32)
            values[:4, :, 3] = 0
            values[4:29, :, 3] = 1
            if role == 'MATERIAL_ID':
                values[:, :, 0] = rng.integers(0, 5, size=(64, 64))
            if role in {'CURVATURE', 'CAVITY'}:
                values[4:10, :, 0] = .5 if role == 'CURVATURE' else 0
            item = stack.maps.add()
            item.name = map_key(role, number)
            item.signature = 'MB3/test'
            item.image = paint_maps.packed_map(role, values, channel_packed=True)
            item.stale = False
    for number in (1001, 1011):
        for role in (('POSITION', 'AO') if with_ao else ('POSITION',)):
            values = rng.random((64, 64, 4), dtype=np.float32)
            values[:4, :, 3] = 0
            values[30:34, :, 3] = 0
            item = stack.maps.add()
            item.name = map_key(role, number)
            item.signature = 'MB3/test'
            item.image = paint_maps.packed_map(role, values, channel_packed=True)
            item.stale = False
    direction = (.3, -.4, .8)
    keys = ('EDGE', 'WEAR', 'RECESS', 'DIRT', 'THICKNESS', 'EDGE_BREAK', 'CHIPS', 'EXPOSE',
            'OXIDE', 'SEAM', 'HIGHLIGHT', 'DUST', 'SNOW', 'MUD', 'MOSS', 'ELEVATION', 'STREAKS', 'RUNOFF',
            'SLOPE', 'DIRECTIONAL', 'MATERIAL_ID')
    for i, key in enumerate(keys):
        material_generators.attach(layer, key, selection=3, strength=.85, seed=10+i, scale=3.9,
                                   world=False, direction=direction, angle=-.32,
                                   invert=bool(i % 2), edge_width=2 if i == 2 else 0)
    # Collection growth can reallocate the legacy property array. Reacquire its entries.
    effects = layer.effects
    effects[0].use_baked_map = False
    assert any("radius" in msg for msg in native_import.issues(mat))
    effects[0].use_baked_map = True
    effects[-2].world = True
    assert any("world-space" in msg for msg in native_import.issues(mat))
    effects[-2].world = False
    effects[-2].direction = (0, 0, 0)
    assert any("nonzero" in msg for msg in native_import.issues(mat))
    effects[-2].direction = direction
    assert any("reference size" in msg for msg in native_import.issues(mat))
    obj = bpy.context.object
    for v in obj.data.vertices:
        v.co.y *= .6
    obj.data.update()
    if world:
        obj.scale = (-1.25, .78, 1.5)
        obj.rotation_euler = (.17, -.22, .45)
        for effect in effects:
            if effect.generator in native_import.DIRECTION_MASKS:
                effect.world = True
    bpy.context.view_layer.update()
    ref = max(obj.dimensions)
    bounds = tuple(abs(x-y) for x, y in zip(obj.bound_box[6], obj.bound_box[0]))
    assert any('bounds' in msg for msg in native_import.issues(mat, reference_size=ref))
    if with_ao:
        ao = stack.maps[map_key('AO', 1011)]
        ao.stale = True
        assert any('AO' in msg for msg in native_import.issues(mat, reference_size=ref, bounds=bounds))
        ao.stale = False
    matrix = obj.matrix_world.copy() if world else None
    if world:
        singular = matrix.copy()
        singular.col[0] *= 0
        assert any('invertible' in error for error in native_import.issues(
            mat, reference_size=ref, bounds=bounds, world_matrix=singular))
    copy = native_import.convert_copy(mat, reference_size=ref, bounds=bounds, world_matrix=matrix)
    bpy.context.object.active_material = copy
    native = copy.native_paint
    saved = {}
    for selected in effects:
        for item in effects:
            item.enabled = item == selected
            native.entries[item.uid].hidden = item != selected
        for number in (1001, 1011):
            values, alpha = material_eval.evaluate(stack, 'height', obj=bpy.context.object,
                                                    tile=number, backend='CPU')
            expected = np.concatenate((values, alpha), -1)
            assert np.any(alpha) and not np.any(alpha[:4]), selected.generator
            np.testing.assert_allclose(evaluate('height', 13, tile=number)[..., (0, 3)],
                                       expected, atol=1e-5, rtol=0, err_msg=selected.generator)
        if selected.generator in keys[5:-3]:
            saved[selected.uid] = evaluate('height', tile=1011)
    uid = effects[-2].uid
    axis = next(item for item in native.entries if item.parent_uid == uid and item.kind == 'TARGET')
    axis.value = (0, 0, 0, 0)
    native.entries[uid].hidden = False
    try:
        evaluate('height')
    except RuntimeError as err:
        assert 'nonzero' in str(err)
    else:
        raise AssertionError("Zero mask direction accepted")
    axis.value = (*direction, 0)
    if world:
        column = next(item for item in native.entries if item.parent_uid == uid and item.role == 'WORLD_X')
        old = column.value[:]
        column.value = (0, 0, 0, 0)
        try:
            evaluate('height')
        except RuntimeError as err:
            assert 'world transform' in str(err)
        else:
            raise AssertionError("Accepted a singular world transform")
        column.value = old
    native.entries[uid].hidden = True
    effect = effects[-1]
    target = next(item for item in native.entries if item.parent_uid == effect.uid and item.kind == 'TARGET')
    target.value[0] = 1
    effect.selection = 1
    effect.threshold = .45
    native.entries[effect.uid].value[0] = .45
    values, alpha = material_eval.evaluate(stack, 'height', obj=bpy.context.object, backend='CPU')
    expected = np.concatenate((values, alpha), -1)
    np.testing.assert_allclose(evaluate('height')[..., (0, 3)], expected, atol=1e-5, rtol=0)
    target.value[0] = 1.5
    try:
        evaluate('height')
    except RuntimeError as err:
        assert 'Material ID' in str(err)
    else:
        raise AssertionError("Fractional material ID accepted")
    target.value[0] = 1
    selection_uid = effect.uid
    path = str(folder / "generator.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_allclose(evaluate('height')[..., (0, 3)], expected, atol=1e-5, rtol=0)
    entries = bpy.context.object.active_material.native_paint.entries
    axis = next(item for item in entries if item.parent_uid == uid and item.kind == 'TARGET')
    np.testing.assert_allclose(axis.value[:3], direction)
    entries[selection_uid].hidden = True
    for uid, reference in saved.items():
        entries[uid].hidden = False
        np.testing.assert_array_equal(evaluate('height', tile=1011), reference)
        entries[uid].hidden = True
    print("PASS twenty-one editable baked generators, sparse UVs, local radius refusal and cold reload")


def uv_masks(folder):
    from bl_operators import material_generators
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 64
    stack.tile_list = '1001,1011'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.lock_height = False
    layer.height = -.34
    keys = ('NOISE', 'SCRATCH', 'SKIN', 'PORES', 'VEINS', 'RIDGES', 'WEAVE', 'WOOD')
    for index, key in enumerate(keys):
        material_generators.attach(layer, key, size=.125, scale=3.25, seed=13 + index,
                                   angle=-.67, strength=.85, invert=bool(index % 2), noise=.12)
    assert any("reference size" in msg for msg in native_import.issues(mat))
    copy = native_import.convert_copy(mat, reference_size=max(obj.dimensions))
    obj.active_material = copy
    native = copy.native_paint
    for selected in layer.effects:
        for item in layer.effects:
            item.enabled = item == selected
            native.entries[item.uid].hidden = item != selected
        for number in (1001, 1011):
            values, alpha = material_eval.evaluate(stack, 'height', obj=obj, tile=number, backend='CPU')
            expected = np.concatenate((values, alpha), -1)
            assert np.ptp(alpha) > .1, selected.generator
            np.testing.assert_allclose(evaluate('height', 13, tile=number)[..., (0, 3)],
                                       expected, atol=1e-5, rtol=0, err_msg=selected.generator)
    settings = native.entries[native_import.key(layer.effects[-1].uid, 'uv')]
    settings.value[1] = -1
    try:
        evaluate('height')
    except RuntimeError as err:
        assert 'seed' in str(err)
    else:
        raise AssertionError("Invalid generator seed accepted")
    settings.value = (7, 42, .3, 0)
    edited = evaluate('height', tile=1011)
    assert np.max(abs(edited[..., 3] - alpha[..., 0])) > .1
    path = str(folder / "uv.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('height', tile=1011), edited)
    print("PASS eight procedural masks, signed tile coordinates, invalid seed and edited reload")


with tempfile.TemporaryDirectory() as tmp:
    for tiles in ((1001,), (1001, 1011)):
        test(tiles, Path(tmp))
    for with_ao in (True, False):
        generators(Path(tmp), with_ao)
    generators(Path(tmp), True, world=True)
    print("PASS mirrored nonuniform world binding, singular refusal and cold reload")
    uv_masks(Path(tmp))


def steel():
    from bl_operators import material_recipe as recipe
    from backend_corpus import maps
    from native_eval import compare
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    obj = ctx.object
    settings = dict(color=(.21, .29, .12), wear=.6, dirt=.35, scale=8., seed=7)
    reference = recipe.apply_steel(ctx, resolution=64, **settings)
    expected = dict(maps(reference))
    mat = obj.active_material = bpy.data.materials.new("Steel")
    mat.node_tree.nodes.clear()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=64) == {'FINISHED'}
    stack = mat.native_paint
    original = stack.active_uid
    before = len(stack.entries), set(bpy.data.images)
    try:
        op(action='STEEL', uid=next(e.uid for e in stack.entries if e.kind == 'LAYER'))
    except RuntimeError as err:
        assert 'packed graph' in str(err)
    else:
        raise AssertionError("Missing bakes accepted")
    assert before == (len(stack.entries), set(bpy.data.images))
    assert stack.active_uid == original
    assert recipe.apply_steel(ctx, insert=True, **settings) == mat
    for role, value in expected.items():
        compare(role, value)
    group = next(e for e in stack.entries if e.role == 'STEEL')
    wear = next(e for e in stack.entries if e.role == 'wear')
    dirt = next(e for e in stack.entries if e.role == 'dirt')
    mask = next(e for e in stack.entries if e.parent_uid == wear.uid and e.role == 'MASK.LEVEL_MAP')
    noise = next(e for e in stack.entries if e.parent_uid == mask.uid and e.role == 'BREAKUP')
    mask.value[0] = .25
    noise.value[0] = 9
    dirt.locked = True
    edit = bpy.ops.material.native_steel_controls
    assert edit(uid=group.uid, wear=.2, dirt=.6) == {'CANCELLED'}
    assert mask.value[0] == .25 and group.value[1] < .4
    dirt.locked = False
    assert edit(uid=group.uid, dirt=.6, seed=103) == {'FINISHED'}
    assert noise.value[1] == 103 and noise.value[0] == 9 and mask.value[0] == .25
    assert edit(uid=group.uid, wear=.2) == {'FINISHED'}
    np.testing.assert_allclose((mask.value[0], mask.opacity), (.585, .4))
    np.testing.assert_allclose(group.value, (.2, .6, 8, 103))
    empty = evaluate('roughness')
    assert bpy.ops.paint.native_record(region_face=0) == {'FINISHED'}
    after = evaluate('roughness')
    assert np.any(after != empty)
    rim = next(e for e in stack.entries if e.role == 'rim')
    rim.hidden = True
    assert np.any(after != evaluate('roughness'))
    rim.hidden = False
    assert recipe.apply_wear_mask(ctx) == mat
    pixels = evaluate('roughness')
    uid = stack.active_uid
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder)/'steel.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = ctx.object.active_material.native_paint
        assert stack.active_uid == uid and stack.entries[uid].image['_gu_native_dabs']['count'] == 1
        np.testing.assert_array_equal(evaluate('roughness'), pixels)
    print("PASS native weathered steel, four reference channels, scratch anchor, wear and reload")


steel()


def imported_steel():
    from bl_operators import material_recipe as recipe
    from backend_corpus import maps
    from native_eval import compare
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    source = recipe.apply_steel(ctx, resolution=64)
    stack = source.paint_stack
    scratch = stack.active
    pixels = np.zeros((64, 64, 4), dtype=np.float32)
    pixels[20:40, 20:40, 3] = 1.
    scratch.coverage.pixels.foreach_set(pixels.ravel())
    scratch.coverage.update()
    scratch.coverage.pack()
    recipe.refresh(stack)
    expected = dict(maps(source))
    group_id = stack.groups[0].uid
    result = native_import.convert_copy(source)
    ctx.object.active_material = result
    for role, value in expected.items():
        compare(role, value)
    ctx.object.active_material = source
    stack.groups[0].wear = .9
    stack.groups[0].dirt = .7
    stack.groups[0].scale = 8
    stack.groups[0].seed = 19
    updated = dict(maps(source))
    ctx.object.active_material = result
    assert bpy.ops.material.native_steel_controls(uid=group_id, wear=.9, dirt=.7, scale=8, seed=19) == {'FINISHED'}
    assert np.any(updated['roughness'] != expected['roughness'])
    for role, value in updated.items():
        compare(role, value)
    print("PASS imported steel recipe, painted scratches and four-channel parity after editing controls")


imported_steel()


def shelf_masks():
    from bl_operators import material_generators as gen
    for kind in ('generator', 'mask'):
        for index in range(1, 7):
            bpy.ops.wm.read_factory_settings()
            ctx = bpy.context
            obj = ctx.object
            obj.rotation_euler = (.17, -.22, .45)
            obj.scale = (-1.25, .78, 1.5)
            legacy = obj.active_material
            legacy.paint_stack.resolution = 64
            assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
            legacy.paint_stack.active.fill = True
            key = f'offline-{kind}-{index:03d}'
            ref = gen.make(ctx, kind, key)
            _, alpha = material_eval.evaluate(ref.paint_stack, 'color', obj=obj, backend='CPU')
            mat = obj.active_material = bpy.data.materials.new("Native")
            mat.node_tree.nodes.clear()
            op = bpy.ops.paint.native_layer
            assert op(action='START', resolution=64) == {'FINISHED'}
            assert op(action='FILL', color=(1, 1, 1, 1)) == {'FINISHED'}
            uid = mat.native_paint.active_uid
            assert gen.make(ctx, kind, key) == mat
            assert mat.native_paint.active_uid == uid
            np.testing.assert_allclose(evaluate('color')[..., 3:], alpha, atol=1e-5, rtol=0, err_msg=key)
            assert not mat.node_tree.nodes
    print("PASS six generator and six mask shelf presets, transformed geometry and native selection")


shelf_masks()


def smart_presets():
    from bl_operators import material_generators as gen
    from backend_corpus import maps
    for preset, (name, rows) in gen.SMART.items():
        bpy.ops.wm.read_factory_settings()
        ctx = bpy.context
        obj = ctx.object
        obj.rotation_euler = (.17, -.22, .45)
        obj.scale = (-1.25, .78, 1.5)
        reference = gen.make(ctx, 'smart', preset, insert=False, resolution=64)
        expected = dict(maps(reference))
        legacy = reference.paint_stack
        legacy.layers[1].opacity = .43
        legacy.layers[0].roughness = .51
        edited = dict(maps(reference))
        converted = native_import.convert_copy(
            reference, reference_size=max(obj.dimensions), world_matrix=obj.matrix_world,
            bounds=tuple(abs(x-y) for x, y in zip(obj.bound_box[6], obj.bound_box[0])))
        obj.active_material = converted
        assert converted.native_paint.entries[legacy.layers[1].uid].opacity == legacy.layers[1].opacity
        assert converted.native_paint.entries[legacy.groups[0].uid].role == preset
        for role, data in edited.items():
            value = evaluate(role)
            if data.shape[-1] == 2:
                value = value[..., (0, 3)]
            np.testing.assert_allclose(value, data, atol=1e-5, rtol=0, err_msg="converted "+name+' '+role)
        mat = obj.active_material = bpy.data.materials.new("Native")
        mat.node_tree.nodes.clear()
        op = bpy.ops.paint.native_layer
        assert op(action='START', resolution=64) == {'FINISHED'}
        stack = mat.native_paint
        assert gen.make(ctx, 'smart', preset, insert=True) == mat
        group = next(e for e in stack.entries if e.role == preset)
        assert group.name == name
        members = [e for e in stack.entries if e.parent_uid == group.uid and e.kind == 'LAYER']
        assert [e.name for e in members] == [r[0] for r in rows]
        for role, data in expected.items():
            value = evaluate(role)
            if data.shape[-1] == 2:
                value = value[..., (0, 3)]
            np.testing.assert_allclose(value, data, atol=1e-5, rtol=0, err_msg=name+' '+role)
        members[0].opacity = .25
        assert np.any(evaluate('color') != expected['color'])
        assert not mat.node_tree.nodes
        print("PASS editable native", name)


smart_presets()
