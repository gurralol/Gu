# SPDX-License-Identifier: GPL-2.0-or-later
"""Convert a raster veil, straight channel planes and shared clipping shape."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_flatten as flatten, paint_stack

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from surface_tools_test import setup
from backend_corpus import maps
from native_eval import compare
import native_import


def raster():
    obj = setup()
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    layer = stack.active
    layer.fill = True
    layer.color = (.8, .4, .7)
    layer.height = -.2
    flatten.rasterize(stack, 'RASTER')
    layer = stack.active
    for role, im in flatten.stored(layer).items():
        values = np.array(im.pixels[:], dtype='f').reshape(-1, 4)
        values[:, 3] = .7 if role == 'signal' else .2
        im.pixels.foreach_set(values.ravel())
        im.update()
        im.pack()
    paint_stack.append_layer(mat, paint_stack.principled(mat))
    stack.active.clip = stack.active.fill = True
    stack.active.color = (0, 1, 0)
    stack.active.opacity = .65
    expected = dict(maps(mat))
    result = native_import.convert_copy(mat)
    assert obj.active_material == mat and not mat.native_paint.version
    sources = set(flatten.stored(layer).values())
    assert all(e.image not in sources for e in result.native_paint.entries)
    gate = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'weight_color')
    gate.operation = 'ADD'
    assert any('weight_color' in issue for issue in native_import.issues(mat))
    gate.operation = 'MULTIPLY'
    obj.active_material = result
    for role, values in expected.items():
        compare(role, values)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'raster.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, values in expected.items():
            compare(role, values)
    print("PASS independent raster channels, clipping, damaged weight refusal, source isolation and reload")


raster()


def stamp_outputs():
    from bl_operators import material_channels, material_eval, material_surface_mesh as surf
    from bl_operators import material_surface_source as source, material_surface_tools as tools
    from surface_tools_test import handle

    obj = setup()
    surface = surf.Surface(obj, obj.data)
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    opt = bpy.context.scene.material_surface
    opt.tool, opt.width = 'STAMP', .91
    point = dict(handle(surface, 24.5/16, 32.5/64), pressure=.375)
    layer = source.create(obj, surface, [point], source.settings(opt), 'STAMP')
    saved = layer['gu_surface_data']
    layer['gu_surface_data'] = '{}'
    assert any('valid stamp placement' in issue for issue in native_import.issues(mat))
    layer['gu_surface_data'] = saved
    layer.opacity = .7
    material_channels.add_output(layer, 'opacity').scalar = .25
    material_channels.add_output(layer, 'user', 'Snow').scalar = .75
    material_channels.add_output(layer, 'coat_tint').color = (.33, .77, .44)
    material_channels.add_output(layer, 'ior').scalar = 1.65
    emission = material_channels.add_output(layer, 'emission')
    emission.source, emission.energy = 'IMAGE', 3
    emission.image = bpy.data.images.new("Glow", 9, 7, alpha=True, float_buffer=True)
    emission.image.alpha_mode = 'CHANNEL_PACKED'
    emission.image.pixels.foreach_set(np.random.default_rng(815).random(9*7*4, dtype='f'))
    emission.image.update()
    assert any('packed independent' in issue for issue in native_import.issues(mat))
    emission.image.pack()
    fields = material_eval.evaluate_all(stack)
    material_channels.evaluate(stack, 1001, fields)
    expected = {role: np.concatenate((value, alpha), axis=-1) for role, (value, alpha) in fields.items()}
    assert 'normal' in expected and 'emission' in expected
    result = native_import.convert_copy(mat)
    obj.active_material = result
    for role, value in expected.items():
        compare(role, value)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'outputs.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, value in expected.items():
            compare(role, value)
    kind, handles, options = tools.mark_data(bpy.context.object.active_material.native_paint)
    assert kind == 'STAMP' and handles[0]['pressure'] == .375 and options['mark'] == 'BOLT'
    assert handles[0]['vertices'] == point['vertices']
    np.testing.assert_array_equal(handles[0]['weights'], point['weights'])
    np.testing.assert_allclose([options['width'], options['strength']], [.91, .7])
    print("PASS stamp normal, emission image, HDR scalar, tint, opacity and user output migration")


stamp_outputs()


def designer_material():
    from bl_operators import material_designer as md, material_graph_paint as gp

    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    tree = md.new("Bronze")
    child = md.new("Coating")
    md.output(child, md.add(child, 'NOISE', Scale=3), 0, 'roughness')
    md.output(tree, md.group(tree, child), 0, 'roughness')
    color = md.add(tree, 'COLOR', R=.2, G=.3, B=.4)
    key = md.expose(color, 'R', name="Red", minimum=0, maximum=1).uid
    md.output(tree, color, 0, 'color')
    md.output(tree, color, 0, 'emission')
    md.output(tree, md.add(tree, "COLOR", R=.5, G=.5, B=1.), 0, 'normal')
    output = md.output(tree, md.add(tree, "CONSTANT", Value=.6), 0, 'coat')
    layer = md.apply(ctx, tree, resolution=64, overrides={key: .75})
    mat = layer.id_data
    mat.use_fake_user = True
    expected = dict(maps(mat))
    output.channel = 'ao'
    assert any("original Designer outputs" in error for error in native_import.issues(mat))
    output.channel = 'coat'
    result = native_import.convert_copy(mat)
    ctx.object.active_material = result
    stack = result.native_paint
    instance = gp.native_instance(stack, gp.native_layer(stack))
    assert instance[key] == .75 and instance['graph_source'] != tree
    assert next(n.child for n in instance['graph_source'].nodes if hasattr(n, 'child')) != child
    for role, value in expected.items():
        compare(role, value)
    instance[key] = .125
    gp.regenerate_native(ctx, stack)
    compare('color', np.array((.125, .3, .4, 1)))
    compare('emission', np.array((.125, .3, .4, 1)))
    compare('coat', np.array((.6, .6, .6, 1)))
    compare('tangent_normal', np.array((.5, .5, 1., 1)))
    for role, value in maps(mat):
        np.testing.assert_array_equal(value, expected[role])
    print("PASS independent nested graph copies, local controls, regeneration and original pixels")


designer_material()


def designer_mask():
    from bl_operators import material_designer as md, material_graph_paint as gp

    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    tree = md.new("Bronze")
    md.output(tree, md.add(tree, 'COLOR', R=.8, G=.4, B=.2), 0, 'color')
    md.apply(ctx, tree, resolution=64)
    mask = md.new("Fade")
    value = md.add(mask, 'CONSTANT', Value=.6)
    key = md.expose(value, 'Value', name="Mix", minimum=0, maximum=1).uid
    md.output(mask, value, 0, 'mask')
    layer = md.apply(ctx, mask, kind='mask', overrides={key: .25})
    mat = layer.id_data
    expected = dict(maps(mat))
    result = native_import.convert_copy(mat)
    ctx.object.active_material = result
    stack = result.native_paint
    for role, value in expected.items():
        compare(role, value)
    effect = next(e for e in stack.entries if e.role == 'MASK.GRAPH')
    image = gp.native_instance(stack, gp.native_layer(stack), effect.uid)
    assert image[key] == .25 and image['graph_source'] != mask
    image[key] = .5
    gp.regenerate_native(ctx, stack, effect.uid)
    compare('color', np.array((.4, .2, .1, .5)))
    for role, value in maps(mat):
        np.testing.assert_array_equal(value, expected[role])
    print("PASS independent imported mask graph and controls on a generated material")


designer_mask()


def designer_filter():
    from bl_operators import material_designer as md, material_graph_paint as gp

    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    tree = md.new("Bronze")
    md.output(tree, md.add(tree, 'COLOR', R=.2, G=.4, B=.6), 0, 'color')
    base = md.apply(ctx, tree, resolution=64)
    base.opacity = .5
    effect = md.new("Exposure")
    node = md.add(effect, 'COLOR_ADJUST', Exposure=1)
    md.link(effect, md.add(effect, 'SOURCE'), 0, node, 0)
    md.output(effect, node, 0, 'color')
    layer = md.apply(ctx, effect, kind='filter')
    base_uid = layer.id_data.paint_stack.layers[0].uid
    mat = layer.id_data
    mat.use_fake_user = True
    expected = dict(maps(mat))
    ctx.object.active_material = native_import.convert_copy(mat)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'filter.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = ctx.object.active_material.native_paint
        for role, value in expected.items():
            compare(role, value)
        gp.regenerate_native(ctx, stack)
        compare('color', expected['color'])
        stack.entries[base_uid].opacity = .25
        gp.regenerate_native(ctx, stack)
        compare('color', np.array((.1375, .275, .4125, .4375)))
    print("PASS imported filter graph, serialized source binding and lower layer edits")


designer_filter()


def designer_inputs():
    from bl_operators import material_designer as md, material_graph_paint as gp, paint_maps
    from bl_operators.material_bake import map_key
    from native_eval import evaluate
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 64
    stack.tile_list = '1001,1003'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    tiles = {1001: .2, 1003: .8}
    for number, value in tiles.items():
        entry = stack.maps.add()
        entry.name = map_key('SCULPT_RELIEF', number)
        entry.stale = False
        entry.image = paint_maps.packed_map(entry.name, np.full((64, 64, 4), value, np.float32),
                                            channel_packed=True)
    tree = md.new("Height")
    md.output(tree, md.add(tree, "MESH_MAP", Role='SCULPT_RELIEF'), 'Value', 'height')
    layer = md.apply(ctx, tree)
    mat = layer.id_data
    entry = mat.paint_stack.maps['SCULPT_RELIEF.1003']
    entry.stale = True
    assert any("SCULPT_RELIEF on tile 1003" in error for error in native_import.issues(mat))
    entry.stale = False
    result = native_import.convert_copy(mat)
    ctx.object.active_material = result
    mat.paint_stack.maps.clear()
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'maps.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        gp.regenerate_native(ctx, ctx.object.active_material.native_paint)
        for number, value in tiles.items():
            np.testing.assert_allclose(evaluate('height', tile=number)[..., 0], value)
    print("PASS imported sculpt-driven Designer relief, sparse tiles, stale refusal and reload")


designer_inputs()


def imported_bundle():
    from bl_operators import material_designer as md, material_graph_paint as gp
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    child = md.new("Bronze")
    pack = md.add(child, 'BUNDLE')
    md.link(child, md.add(child, 'COLOR', R=.5, G=.75, B=.25), 0, pack, 'Color')
    md.link(child, md.add(child, 'CONSTANT', Value=.6), 0, pack, 'Roughness')
    md.link(child, md.add(child, 'CONSTANT', Value=.7), 0, pack, 'Opacity')
    md.output(child, pack, 0, 'surface')
    tree = md.new("Weathering")
    weather = md.add(tree, 'WEATHER', Roughness=.9)
    md.link(tree, md.group(tree, child), 0, weather, 'Material')
    md.output(tree, weather, 0, 'surface')
    key = md.expose(weather, 'Strength', name="Strength", minimum=0, maximum=1).uid
    layer = md.apply(ctx, tree, resolution=64)
    mat = layer.id_data
    duplicate = md.output(tree, md.add(tree, 'CONSTANT'), 0, 'opacity')
    assert any('Duplicate Designer' in error for error in native_import.issues(mat))
    tree.nodes.remove(duplicate)
    result = native_import.convert_copy(mat)
    ctx.object.active_material = result
    stack = result.native_paint
    owner = gp.native_instance(stack, gp.native_layer(stack))
    owner[key] = 1.
    gp.regenerate_native(ctx, stack)
    compare('roughness', np.array((.9, .9, .9, 1)))
    compare('opacity', np.array((.7, .7, .7, 1)))
    md.apply(ctx, tree, kind='fill', channel='roughness', overrides={key: 0.})
    compare('roughness', np.array((.6, .6, .6, 1)))
    print("PASS nested bundle migration, duplicate rejection, local weather and single-channel fill")


imported_bundle()


def painted_outputs():
    from bl_operators import material_channels, material_channel_paint, material_eval

    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    layer = stack.active
    layer.opacity = .73
    for role in ('ior', 'normal', 'emission'):
        output = material_channels.add_output(layer, role)
        output.amount, output.energy = .81, 4
        image = material_channel_paint.add_canvas(layer, role).image
        image.pixels[:8] = (.7, .3, .9, .45, .2, .5, .6, .9)
        image.update()
        image.pack()
    layer.paint_target = 'emission'
    fields = material_eval.evaluate_all(stack)
    material_channels.evaluate(stack, 1001, fields)
    expected = {role: np.concatenate((value, alpha), axis=-1) for role, (value, alpha) in fields.items()}
    node = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'channel_emission')
    node.image = layer.coverage
    assert any('replaced emission' in issue for issue in native_import.issues(mat))
    node.image = image
    result = native_import.convert_copy(mat)
    obj.active_material = result
    native = result.native_paint
    selected = next(i for i in native.entries if i.uid == native.active_uid)
    assert selected.image != image and selected.image.pixels[:8] == image.pixels[:8]
    for role, value in expected.items():
        compare(role, value)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'canvases.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, value in expected.items():
            compare(role, value)
    print("PASS painted optional output conversion, selection, shader tampering and reopen")


painted_outputs()


def live_outputs():
    from bl_operators import material_channels, material_channel_paint

    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    layer = stack.active
    shader = paint_stack.principled(mat)
    tree = mat.node_tree
    original = tree.nodes.new("ShaderNodeValue")
    original.name = 'Artist IOR'
    tree.links.new(original.outputs[0], shader.inputs['IOR'])
    shader.inputs['Thin Wall'].default_value = True
    shader.inputs['Subsurface Radius'].default_value = (.31, .45, .76)
    for role in ('ior', 'specular', 'coat_tint', 'emission', 'subsurface_radius', 'thin_wall', 'tangent'):
        assert bpy.ops.material.paint_output_add(role=role) == {'FINISHED'}
        image = layer.canvases[role].image
        image.pixels[:4] = (.8, .2, .4, .6)
        image.update()
        image.pack()
    layer.material_outputs['emission'].energy = 5
    opacity = material_channels.add_output(layer, 'opacity')
    opacity.live = True
    opacity.scalar = .5
    material_channel_paint.sync_outputs(mat)
    amount = next(n for n in tree.nodes if n.get('paint_role') == 'amount_ior')
    amount.inputs[1].default_value = .25
    assert any('edited amount_ior' in x for x in native_import.issues(mat))
    amount.inputs[1].default_value = 1
    thin = shader.inputs['Thin Wall'].links[0].from_node.inputs[2]
    thin.default_value = .25
    assert any('fractional default' in x for x in native_import.issues(mat))
    thin.default_value = 1
    result = native_import.convert_copy(mat)
    obj.active_material = result
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    shader = paint_stack.principled(result)
    for role, expected in (('ior', (2.4, 2.4, 2.4)), ('specular', (.8, .8, .8)),
                           ('thin_wall', (.8, .8, .8)), ('tangent', (.8, .2, .4)),
                           ('subsurface_radius', (.8, .2, .4)),
                           ('coat_tint', (.603827, .033105, .132868)),
                           ('emission', (3.019135, .165525, .66434))):
        mix = shader.inputs[material_channels.SOCKETS[role]].links[0].from_node
        image = mix.inputs[0].links[0].from_node.image
        scale = .6 if mix.data_type == 'RGBA' else 1
        np.testing.assert_allclose(image.pixels[:4], (*np.multiply(expected, scale), .6), atol=1e-5)
    assert bpy.ops.paint.native_publish(disconnect=True) == {'FINISHED'}
    assert shader.inputs['IOR'].links[0].from_node.name == 'Artist IOR'
    assert shader.inputs['Thin Wall'].default_value
    np.testing.assert_allclose(shader.inputs['Subsurface Radius'].default_value[:], (.31, .45, .76))
    assert paint_stack.principled(mat).inputs['IOR'].links[0].from_node.get('paint_role') == 'output_ior'
    print("PASS live optional shader chain migration, altered weight rejection and original links")


live_outputs()


def live_normals():
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.use_fake_user = True
    tree = mat.node_tree
    shader = paint_stack.principled(mat)
    original = tree.nodes.new("ShaderNodeNewGeometry")
    original.name = 'Artist Normal'
    tree.links.new(original.outputs['Normal'], shader.inputs['Normal'])
    stack = mat.paint_stack
    stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    for role in ('normal', 'coat_normal'):
        assert bpy.ops.material.paint_output_add(role=role) == {'FINISHED'}
        image = stack.active.canvases[role].image
        image.pixels[:4] = (.5, .8, .9, .6)
        image.update()
        image.pack()
    normal = next(n for n in tree.nodes if n.get('paint_role') == 'direction_normal')
    normal.inputs['Strength'].default_value = .25
    assert any('edited direction_normal' in issue for issue in native_import.issues(mat))
    normal.inputs['Strength'].default_value = 1
    result = native_import.convert_copy(mat)
    obj.active_material = result
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    from native_publish import outputs
    for key in (33, 34):
        assert abs(outputs()[key].pixels[3] - .6) < 1e-6
    assert bpy.ops.paint.native_publish(disconnect=True) == {'FINISHED'}
    shader = paint_stack.principled(result)
    assert shader.inputs['Normal'].links[0].from_node.name == 'Artist Normal'
    assert not shader.inputs['Coat Normal'].is_linked
    print("PASS live tangent and coat normal migration, altered strength refusal and original geometry")


live_normals()


def sparse_textures():
    from bl_operators import material_channels, material_eval
    from native_eval import evaluate
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.use_fake_user = True
    stack = mat.paint_stack
    stack.resolution = 64
    stack.tile_list = '1001,1003'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    item = material_channels.add_output(layer, 'emission')
    image = bpy.data.images.new("Sparse Glow", 11, 9, alpha=True, float_buffer=True, tiled=True)
    image.filepath_raw = "//Glow.<UDIM>.exr"
    image.alpha_mode = 'CHANNEL_PACKED'
    item.source, item.energy, item.image = 'IMAGE', 3., image
    image.tiles[0].pixels[:4] = (1, 0, 0, 1)
    image.update()
    image.pack()
    assert any('matching tiles' in issue for issue in native_import.issues(mat))
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1003, width=13, height=8, fill=True, alpha=True, float=True)
    for tile in image.tiles:
        tile.pixels.foreach_set(np.random.default_rng(tile.number).random(len(tile.pixels), dtype='f'))
    image.update()
    image.pack()
    expected = {}
    for number in (1001, 1003):
        fields = material_eval.evaluate_all(stack, tile=number)
        material_channels.evaluate(stack, number, fields)
        expected[number] = np.concatenate(fields['emission'], axis=-1)
    result = native_import.convert_copy(mat)
    obj.active_material = result
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'sparse-emission.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
        bpy.ops.wm.open_mainfile(filepath=path)
        for number, data in expected.items():
            np.testing.assert_allclose(evaluate('emission', tile=number), data, atol=1e-5, rtol=0)
    print("PASS independent sparse output texture dimensions, missing tile refusal and cold pixels")


sparse_textures()
