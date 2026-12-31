# SPDX-License-Identifier: GPL-2.0-or-later
"""Material ownership, save/reload and paint stack regression checks."""
from pathlib import Path
import tempfile
import sys
import numpy as np

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from strokes import paint, pixels, samples, set_view3d_context_override
from assets_test import activate


def ownership():
    first = bpy.data.materials.new("First")
    first.use_fake_user = True
    second = bpy.data.materials.new("Second")
    second.use_fake_user = True
    stack = first.paint_stack
    assert stack.active is None
    item = stack.layers.add()
    item.uid = 'test'
    item.name = "Leather"
    item.roughness = .4
    item.coverage = bpy.data.images.new("Coverage", 64, 64)
    item.coverage.colorspace_settings.name = 'Non-Color'
    item.coverage.pixels[0] = 1.0
    item.coverage.update()
    item.coverage.pack()
    assert second.paint_stack.active is None
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "stack.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        loaded = bpy.data.materials["First"].paint_stack.active
        assert loaded.name == "Leather" and loaded.uid == "test"
        assert abs(loaded.roughness - .4) < 1e-6
        assert loaded.coverage.packed_file and loaded.coverage.size[:] == (64, 64)
        assert loaded.coverage.pixels[0] == 1
        assert bpy.data.materials["Second"].paint_stack.active is None


def setup():
    mat = bpy.context.object.active_material
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    normal = tree.nodes.new("ShaderNodeNormalMap")
    tree.links.new(normal.outputs[0], shader.inputs["Normal"])
    tex = tree.nodes.new("ShaderNodeRGB")
    tree.links.new(tex.outputs[0], shader.inputs["Base Color"])
    mat.paint_stack.resolution = 256
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    assert not bpy.ops.material.paint_stack_setup.poll()
    assert mat.paint_stack.active.coverage.packed_file
    assert tree.nodes.active.image == mat.paint_stack.active.coverage
    layer = mat.paint_stack.active
    assert max(layer.coverage.pixels[:][3::4]) == 0
    mixes = [shader.inputs[key].links[0].from_node for key in ("Base Color", "Roughness", "Metallic")]
    assert mixes[0].inputs[6].links[0].from_node == tex
    factor = mixes[0].inputs[0].links[0].from_node
    assert all(mix.inputs[0].links[0].from_node == factor for mix in mixes)
    fill = factor.inputs[0].links[0].from_node.inputs[0].links[0].from_node
    assert fill.inputs[0].links[0].from_socket == tree.nodes.active.outputs["Alpha"]
    from bl_operators.paint_stack import composite
    layer.fill = True
    assert fill.inputs[1].default_value == 1 and np.all(composite(mat.paint_stack, 'color')[1] == 1)
    layer.fill = False
    assert fill.inputs[1].default_value == 0 and not np.any(composite(mat.paint_stack, 'color')[1])
    for i, key in enumerate(("color", "roughness", "metallic")):
        setattr(layer, "lock_" + key, True)
        assert not mixes[i].inputs[0].is_linked and mixes[i].inputs[0].default_value == 0
        assert all(mix.inputs[0].is_linked for mix in mixes if mix != mixes[i])
        setattr(layer, "lock_" + key, False)
        assert mixes[i].inputs[0].links[0].from_node == factor
    bump = shader.inputs["Normal"].links[0].from_node
    assert bump.inputs["Normal"].links[0].from_node == normal
    height = bump.inputs["Height"].links[0].from_node
    for level in (-.5, 0, .5):
        layer.height = level
        assert height.inputs[2].default_value == 0 and height.inputs[3].default_value == level
    layer.lock_height = True
    assert height.inputs[0].default_value == 0 and not height.inputs[0].is_linked
    layer.lock_height = False
    assert height.inputs[0].links[0].from_node == factor
    layer.roughness = .25
    assert mixes[1].inputs[3].default_value == .25
    layer.opacity = .5
    assert factor.inputs[1].default_value == .5
    layer.visible = False
    assert factor.inputs[1].default_value == 0
    layer.visible = True
    layer.lock_height = True
    for preset in ('WOOD', 'LEATHER', 'BRASS', 'STEEL', 'CERAMIC', 'STONE'):
        assert bpy.ops.material.paint_stack_preset(preset=preset) == {'FINISHED'}
        assert layer.metallic == (preset in {'BRASS', 'STEEL'})
        assert layer.height == .5
    layer.lock_height = False
    output = tree.get_output_node('ALL')
    count = len(tree.nodes)
    for mode in ('coverage', 'color', 'metallic', 'roughness', 'normal', 'height'):
        mat.paint_stack.inspection = mode
        active = tree.get_output_node('ALL')
        assert active != output and active.inputs["Surface"].links[0].from_node.type == 'EMISSION'
        assert tree.nodes.active.image == layer.coverage
    mat.paint_stack.inspection = 'MATERIAL'
    assert tree.get_output_node('ALL') == output and len(tree.nodes) == count
    assert output.inputs["Surface"].links[0].from_node == shader
    tree.nodes.active = tex
    assert bpy.ops.material.paint_stack_select() == {'FINISHED'}
    assert tree.nodes.active.image == mat.paint_stack.active.coverage


def stroke():
    mat = bpy.context.object.active_material
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    brush = activate(ctx, 'Gouache')
    brush.use_alpha = True
    region = ctx['region']
    image = mat.paint_stack.active.coverage
    bpy.ops.ed.undo_push(message="Material")
    before = pixels(image)
    paint(ctx, samples(lambda x, y: (region.width*x, region.height*y), 'line', 96))
    after = pixels(image)
    assert np.count_nonzero(after[3::4]) > 10

    def snapshot():
        material = bpy.context.object.active_material
        active = material.paint_stack.active
        nodes = [node for node in material.node_tree.nodes if node.get("paint_uid") == active.uid]
        coverage = next(node for node in nodes if node.get("paint_role") == "coverage")
        fill = coverage.inputs[0].links[0].from_node.inputs[0].links[0].from_node
        assert fill.inputs[0].links[0].from_node.image == active.coverage
        mixes = [node for node in nodes if node.type == 'MIX']
        assert len(mixes) == 4 and all(node.inputs[0].links[0].from_node == coverage for node in mixes)
        return pixels(active.coverage)

    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(snapshot(), before)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    np.testing.assert_array_equal(snapshot(), after)


def painted_layers():
    from bl_operators import material_eval, paint_stack
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    stack.resolution = 256
    assert bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    assert stack.active.paint_rgb
    assert bpy.ops.material.paint_layer_add(kind='FILL') == {'FINISHED'}
    assert stack.active.fill and not stack.active.paint_rgb
    stack.active.color = (.15, .3, .7)
    rgb, alpha = material_eval.evaluate(stack, 'color')
    assert np.all(alpha == 1) and np.allclose(rgb, stack.active.color)
    stack.active.visible = False
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    assert bpy.ops.material.paint_layer_add(kind='PAINT') == {'FINISHED'}
    layer = stack.active
    assert layer.paint_rgb and not layer.fill
    image = layer.coverage
    assert image.colorspace_settings.name == 'sRGB' and not pixels(image).any()
    nodes = {n.get("paint_role"): n for n in mat.node_tree.nodes if n.get("paint_uid") == layer.uid}
    assert nodes["color"].inputs[7].links[0].from_socket == nodes["canvas"].outputs["Color"]
    assert nodes["fill"].inputs[0].links[0].from_socket == nodes["canvas"].outputs["Alpha"]
    assert layer.lock_roughness and layer.lock_metallic and layer.lock_height
    assert mat.texture_paint_images[mat.paint_active_slot] == image
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    brush = activate(ctx, 'Gouache')
    brush.use_alpha = True
    brush.use_unified_color = False
    region = ctx['region']
    for y, color in ((.42, (1, 0, 0)), (.58, (0, 0, 1))):
        brush.color = color
        paint(ctx, samples(lambda x, _: (region.width*x, region.height*y), 'line', 48))
    rgb, alpha = material_eval.evaluate(stack, 'color')
    assert np.any(rgb[..., 0] > .1) and np.any(rgb[..., 2] > .1)
    assert np.any(alpha == 0)
    np.testing.assert_allclose(paint_stack.composite(stack, 'color')[0], rgb)
    with bpy.context.temp_override(**ctx):
        events = samples(lambda x, _: (region.width*x, region.height*.58), 'line', 48)
        assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
    assert material_eval.evaluate(stack, 'color')[1].sum() < alpha.sum()
    bpy.ops.paint.texture_paint_toggle()
    image.pixels[:4] = (.5, 0, 0, .5)
    rgb, alpha = material_eval.evaluate(stack, 'color')
    np.testing.assert_allclose(rgb[0, 0], (.10835, 0, 0), atol=.001)
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    assert stack.active.paint_rgb and stack.active.coverage != image
    np.testing.assert_array_equal(pixels(stack.active.coverage), pixels(image))
    stack.layers[stack.active_index - 1].visible = False
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "painted.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = bpy.context.object.active_material.paint_stack
        assert stack.active.paint_rgb and stack.active.coverage.packed_file
        np.testing.assert_allclose(material_eval.evaluate(stack, 'color')[0][0, 0], (.10835, 0, 0), atol=.001)


def layers():
    bpy.ops.paint.texture_paint_toggle()
    mat = bpy.context.object.active_material
    bottom = mat.paint_stack.active
    bottom.coverage.pack()
    old = pixels(bottom.coverage)
    uid = bottom.uid
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    stack = mat.paint_stack
    assert stack.active_index == 1 and stack.active.uid != uid
    assert stack.active.coverage != stack.layers[0].coverage
    assert max(stack.active.coverage.pixels[:][3::4]) == 0
    assert mat.node_tree.nodes.active.image == stack.active.coverage
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "layers.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = bpy.context.object.active_material.paint_stack
        assert stack.layers[0].uid == uid and stack.active_index == 1
        np.testing.assert_array_equal(pixels(stack.layers[0].coverage), old)
        assert stack.active.coverage.packed_file


def compositing():
    from bl_operators.paint_stack import composite
    stack = bpy.context.object.active_material.paint_stack
    lower, upper = stack.layers
    for layer in stack.layers:
        data = pixels(layer.coverage)
        data[3::4] = 1
        layer.coverage.pixels.foreach_set(data)
        layer.opacity = .5
    lower.color = (1, 0, 0)
    upper.color = (0, 0, 1)
    lower.height = -.5
    upper.height = .25
    color, alpha = composite(stack, 'color')
    np.testing.assert_array_equal(color[0, 0], (.25, 0, .5))
    assert np.all(alpha == .75)
    assert np.all(composite(stack, 'height')[0] == 0)
    upper.lock_height = True
    assert np.all(composite(stack, 'height')[0] == -.25)
    upper.lock_height = False
    upper.visible = False
    color, alpha = composite(stack, 'color', (0, 1, 0))
    np.testing.assert_array_equal(color[0, 0], (.5, .5, 0))
    lower.saturation = 0
    lower.exposure = 1
    lower.roughness_offset = 1
    np.testing.assert_allclose(composite(stack, 'color')[0][0, 0], (.2126, .2126, .2126))
    assert composite(stack, 'roughness')[0][0, 0, 0] == .5
    assert lower.color[:] == (1, 0, 0)
    lower.saturation = 1
    lower.exposure = lower.roughness_offset = 0
    assert np.all(alpha == 1)
    upper.visible = True


def edit():
    from bl_operators.paint_stack import composite
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    first = stack.layers[0].uid
    stack.active_index = 0
    assert mat.node_tree.nodes.active.image == stack.active.coverage
    op = bpy.ops.material.paint_layer_edit
    assert op(action='UP') == {'FINISHED'}
    assert stack.layers[1].uid == first
    np.testing.assert_array_equal(composite(stack, 'color')[0][0, 0], (.5, 0, .25))
    assert op(action='DOWN') == {'FINISHED'}
    assert op(action='COPY') == {'FINISHED'}
    assert len(stack.layers) == 3 and stack.layers[0].coverage != stack.active.coverage
    np.testing.assert_array_equal(pixels(stack.layers[0].coverage)[3::4], pixels(stack.active.coverage)[3::4])
    assert op(action='REMOVE') == {'FINISHED'}
    assert len(stack.layers) == 2 and stack.layers[0].uid == first


def masks():
    from bl_operators.paint_stack import composite
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    layer = stack.active
    assert mat.node_tree.nodes.active.image == layer.mask
    assert np.all(composite(stack, 'color')[1] == .75)
    layer.mask.pixels[3] = 0
    layer.mask.update()
    alpha = composite(stack, 'color')[1]
    assert alpha[0, 0, 0] == .5 and alpha[0, 1, 0] == .75
    layer.invert_mask = True
    assert composite(stack, 'color')[1][0, 0, 0] == .75
    layer.use_mask = False
    assert np.all(composite(stack, 'color')[1] == .75)
    layer.edit_mask = False
    assert mat.node_tree.nodes.active.image == layer.coverage


def mask_controls():
    from bl_operators.paint_stack import composite

    mat = bpy.context.object.active_material
    tree, stack = mat.node_tree, mat.paint_stack
    source = stack.active_index
    # Exercise the controls on a copy so the rest of the suite retains the original mask.
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    layer = stack.active
    layer.edit_mask = layer.use_mask = True
    layer.invert_mask = False
    image = layer.mask
    original = pixels(image)
    # Do not silently detach a mask which also feeds a custom shader.
    extra = tree.nodes.new("ShaderNodeMath")
    tree.links.new(tree.nodes.active.outputs["Alpha"], extra.inputs[0])
    assert bpy.ops.material.paint_layer_mask_clear() == {'CANCELLED'}
    assert layer.mask == image and extra.inputs[0].is_linked
    tree.nodes.remove(extra)
    output = tree.get_output_node('ALL')
    stack.inspection = 'mask'
    preview = tree.get_output_node('ALL')
    emission = preview.inputs['Surface'].links[0].from_node
    mask = emission.inputs['Color'].links[0].from_node
    assert mask.get('paint_role') == 'invert' and mask.get('paint_uid') == layer.uid
    assert mask.inputs[0].links[0].from_node.image == image
    assert mask.inputs[1].default_value == 1
    layer.invert_mask = True
    assert mask.inputs[1].default_value == -1 and mask.inputs[2].default_value == 1
    assert tree.nodes.active.image == image
    stack.active_index = 0
    assert stack.inspection == 'MATERIAL' and tree.get_output_node('ALL') == output
    stack.active_index = len(stack.layers) - 1
    layer.use_mask = False
    expected = composite(stack, 'color')[1]
    layer.use_mask = True
    stack.inspection = 'mask'
    assert bpy.ops.material.paint_layer_mask_clear() == {'FINISHED'}
    assert stack.inspection == 'MATERIAL' and tree.get_output_node('ALL') == output
    assert not layer.mask and not layer.edit_mask and not layer.invert_mask
    assert tree.nodes.active.image == layer.coverage
    np.testing.assert_array_equal(pixels(image), original)
    np.testing.assert_array_equal(composite(stack, 'color')[1], expected)
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    assert bpy.ops.material.paint_layer_edit(action='REMOVE') == {'FINISHED'}
    stack.active_index = source


def grouping():
    from bl_operators.paint_stack import composite
    stack = bpy.context.object.active_material.paint_stack
    lower, upper = stack.layers
    lower.group = upper.group = "Fabric"
    assert len(stack.groups) == 1
    group = stack.groups["Fabric"]
    group.visible = False
    assert not np.any(composite(stack, 'color')[1])
    group.visible = True
    group.opacity = .5
    assert np.all(composite(stack, 'color')[1] == .4375)
    group.opacity = 1
    upper.clip = True
    assert np.all(composite(stack, 'color')[1] == .625)
    upper.clip = False


def cache():
    from bl_operators.paint_stack import CompositeCache, composite
    stack = bpy.context.object.active_material.paint_stack
    cache = CompositeCache()
    cache.update(stack, 'color')
    assert len(cache.dirty) == 4
    cache.update(stack, 'color')
    assert not cache.dirty
    image = stack.active.coverage
    image.pixels[3] = 0
    image.update()
    result = cache.update(stack, 'color')
    assert cache.dirty == {(0, 0)}
    for actual, expected in zip(result, composite(stack, 'color')):
        np.testing.assert_array_equal(actual, expected)
    stack.cache_mib = 0
    fresh = cache.update(stack, 'color')
    assert cache.values is None and not cache.tiles
    np.testing.assert_array_equal(fresh[0], composite(stack, 'color')[0])
    stack.cache_mib = 128
    cache.update(stack, 'color')
    stack.active.saturation = .5
    cache.update(stack, 'color')
    assert len(cache.dirty) == 4


def merge():
    from bl_operators.paint_stack import composite
    stack = bpy.context.object.active_material.paint_stack
    stack.active_index = 1
    for pair in (True, False):
        assert bpy.ops.material.paint_stack_merge(pair=pair) == {'FINISHED'}
        result = stack.results[-1]
        for key in ('color', 'metallic', 'roughness', 'height'):
            expected, alpha = composite(stack, key)
            image = getattr(result, key)
            assert image.packed_file
            data = pixels(image).reshape(*alpha.shape[:2], 4)
            np.testing.assert_allclose(data[:, :, :3], np.broadcast_to(expected, data[:, :, :3].shape))
            np.testing.assert_allclose(data[:, :, 3:], alpha)
    assert len(stack.layers) == 2 and len(stack.results) == 2


def recovery():
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    image = stack.active.coverage
    image.pixels[3] = .25
    image.update()
    expected = pixels(image)
    flat = pixels(stack.results[-1].height)
    mat.node_tree.nodes.remove(next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image == image))
    assert bpy.ops.material.paint_stack_pack() == {'FINISHED'}
    assert mat.node_tree.nodes.active.image == image
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "packed.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = bpy.context.object.active_material.paint_stack
        np.testing.assert_array_equal(pixels(stack.active.coverage), expected)
        np.testing.assert_allclose(pixels(stack.results[-1].height), flat, atol=.0005)
        assert stack.active.mask.packed_file


def maps():
    stack = bpy.context.object.active_material.paint_stack
    assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
    image = stack.maps["COVERAGE"].image
    coverage = pixels(image)[3::4]
    assert image.packed_file and .15 < coverage.mean() < .9
    for mode in ('CURVATURE', 'CAVITY'):
        stack.map_type = mode
        assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
        values = pixels(stack.maps[mode].image)[::4][coverage > 0]
        if mode == 'CURVATURE':
            assert np.all(values > .5)
        else:
            assert np.all(values == 0)
    for mode in ('POSITION', 'NORMAL', 'AO'):
        stack.map_type = mode
        assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
        values = pixels(stack.maps[mode].image).reshape(-1, 4)[coverage > 0, :3]
        if mode == 'NORMAL':
            np.testing.assert_allclose(np.linalg.norm(2*values-1, axis=1), 1, atol=1e-6)
        elif mode == 'POSITION':
            assert np.all(np.ptp(values, axis=0) > .99)
        else:
            assert np.all(values == 1)
    from bl_operators.paint_maps import vertex_curvature
    mesh = bpy.context.object.data.copy()
    mesh.flip_normals()
    mesh.update()
    assert np.all(vertex_curvature(mesh) < 0)
    bpy.data.meshes.remove(mesh)
    mesh = bpy.context.object.data
    original = mesh.uv_layers.active.uv[0].vector.copy()
    mesh.uv_layers.active.uv[0].vector.x += .02
    mesh.update()
    assert bpy.ops.material.paint_map_check() == {'FINISHED'}
    assert all(item.stale for item in stack.maps)
    mesh.uv_layers.active.uv[0].vector = original
    mesh.update()
    bpy.ops.material.paint_map_check()
    assert not any(item.stale for item in stack.maps)
    stack.map_type = 'LIGHT'
    stack.light_direction = (0, 0, 1)
    assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
    first = pixels(stack.maps["LIGHT"].image)[::4]
    stack.light_direction = (0, 0, -1)
    assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
    second = pixels(stack.maps["LIGHT"].image)[::4]
    assert np.max(first - second) > .7 and np.max(second - first) > .7
    stack.map_type = 'POSITION'
    assert bpy.ops.material.paint_map_mask() == {'FINISHED'}
    assert stack.active.fill and stack.active.edit_mask
    data = pixels(stack.active.mask)[3::4]
    assert data.max() == 1 and np.any((data > 0) & (data < 1))
    assert not data[coverage == 0].any()
    stack.map_inverse = True
    assert bpy.ops.material.paint_map_mask() == {'FINISHED'}
    np.testing.assert_allclose(data + pixels(stack.active.mask)[3::4], coverage, atol=1/255)


def stencil():
    settings = bpy.context.tool_settings.image_paint
    old = bpy.data.images.new("Old stencil", 32, 32)
    settings.stencil_image = old
    settings.use_stencil_layer = False
    settings.invert_stencil = False
    assert bpy.ops.material.paint_map_restrict() == {'FINISHED'}
    assert settings.use_stencil_layer and settings.invert_stencil
    image = settings.stencil_image
    assert image != old and np.ptp(pixels(image)[::4]) == 1
    assert bpy.ops.material.paint_map_restrict() == {'FINISHED'}
    assert settings.stencil_image == old and not settings.use_stencil_layer and not settings.invert_stencil


def style():
    stack = bpy.context.object.active_material.paint_stack
    before = pixels(stack.active.coverage)
    assert bpy.ops.material.paint_style(create=True) == {'FINISHED'}
    layer = stack.active
    assert layer.is_filter and layer.pigment.packed_file
    old = pixels(layer.pigment)
    layer.style.contrast = .5
    assert bpy.ops.material.paint_style() == {'FINISHED'}
    assert np.count_nonzero(old != pixels(layer.pigment)) > 100
    np.testing.assert_array_equal(before, pixels(stack.layers[-2].coverage))



    from bl_operators.paint_style import simplify
    ramp = np.repeat(np.linspace(0, 1, 64, dtype=np.float32)[None, :, None], 3, axis=2)
    bands = simplify(ramp, np.ones((1, 64, 1), np.float32), 5)
    assert len(np.unique(np.round(bands, 4))) == 5



    from bl_operators.paint_style import orientation
    stripe = np.zeros((32, 32, 3), np.float32)
    stripe[:, 16:] = 1
    opaque = np.ones((32, 32, 1), np.float32)
    angles = orientation(stripe, opaque, .4)
    assert abs(np.cos(angles[15, 16])) < 1e-5
    assert np.isclose(angles[3, 3], .4)



    from bl_operators.paint_style import brushwork
    marks = brushwork(stripe, opaque, angles, 5, 3)
    np.testing.assert_array_equal(marks, brushwork(stripe, opaque, angles, 5, 3))
    assert np.count_nonzero(marks != brushwork(stripe, opaque, angles, 5, 4)) > 100



    from bl_operators.paint_style import detail_mask
    protection = detail_mask(stripe, opaque)
    assert protection[10, 15, 0] == 1 and protection[10, 3, 0] == 0



    from bl_operators.paint_style import palette_map
    palette = np.eye(3, dtype=np.float32)
    values = np.repeat(np.array([0, .25, 1], dtype=np.float32)[None, :, None], 3, axis=2)
    np.testing.assert_allclose(palette_map(values, *palette)[0], palette, atol=1e-6)



    from bl_operators.paint_style import relief
    sample = np.ones((1, 3, 4), dtype=np.float32)
    sample[0, :, 0] = (0, .5, 1)
    shaded = relief(np.full((1, 3, 3), .5), sample, .5, .5)
    np.testing.assert_array_equal(shaded[0, :, 0], (.25, .5, .75))
    layer.style.edge = .3
    assert bpy.ops.material.paint_style() == {'FINISHED'}



    from bl_operators.paint_style import lit_color
    lit = lit_color(np.ones((1, 3, 3)), sample, (.25, .5, 1), 1)
    np.testing.assert_array_equal(lit[0, 0], (.25, .5, 1))
    np.testing.assert_array_equal(lit[0, 2], (1, 1, 1))
    layer.style.lighting = .7
    assert bpy.ops.material.paint_style() == {'FINISHED'}



    from bl_operators.paint_style import surface
    finish = surface(stripe, 73, .5, .5)
    assert np.ptp(finish[:, 18:]) > 0
    np.testing.assert_array_equal(finish, surface(stripe, 73, .5, .5))


    from bl_operators.paint_style import filter_steps
    previous = pixels(layer.pigment)
    assert bpy.ops.material.paint_style(preview=True) == {'FINISHED'}
    assert layer.preview.size[:] == (64, 64)
    steps = filter_steps(stripe, opaque, layer.style)
    next(steps)
    steps.close()
    np.testing.assert_array_equal(pixels(layer.pigment), previous)
    assert bpy.ops.material.paint_style() == {'FINISHED'}


    previews = set()
    for key in ("GOUACHE", "OIL", "CEL", "PASTEL", "INK", "PARCHMENT"):
        assert bpy.ops.material.paint_style_preset(preset=key) == {"FINISHED"}
        previews.add(pixels(layer.preview).tobytes())
    assert len(previews) == 6
    assert bpy.ops.material.paint_style_convert() == {'FINISHED'}
    assert not layer.is_filter and layer.edit_color
    assert bpy.context.object.active_material.node_tree.nodes.active.image == layer.pigment
    layer.edit_color = False
    assert bpy.context.object.active_material.node_tree.nodes.active.image == layer.coverage


def export():
    from bl_operators.paint_export import tangent_normal
    ramp = np.arange(64, dtype=np.float32).reshape(8, 8, 1)/64
    gl = tangent_normal(ramp, 'OPENGL', 2)
    dx = tangent_normal(ramp, 'DIRECTX', 2)
    assert np.all(gl[:, :, 1] < .5) and np.all(dx[:, :, 1] > .5)
    np.testing.assert_array_equal(gl[:, :, ::2], dx[:, :, ::2])
    np.testing.assert_allclose(np.linalg.norm(gl*2-1, axis=2), 1, atol=1e-6)
    from bl_operators.paint_stack import composite
    stack = bpy.context.object.active_material.paint_stack
    with tempfile.TemporaryDirectory() as folder:
        assert bpy.ops.material.paint_export(directory=folder) == {'FINISHED'}
        directory, = list(Path(folder).iterdir())
        assert (directory / "normal.exr").is_file()
        for key in ("color", "height", "metallic", "roughness"):
            image = bpy.data.images.load(str(directory / (key + ".exr")))
            assert image.file_format == "OPEN_EXR" and image.is_float
            values = pixels(image).reshape(stack.resolution, stack.resolution, 4)
            expected, alpha = composite(stack, key)
            np.testing.assert_allclose(values[:, :, 0], expected[:, :, 0], atol=.001)
            np.testing.assert_allclose(values[:, :, 3:], alpha, atol=.001)
            bpy.data.images.remove(image)


    from bl_operators.paint_export import export_maps
    with tempfile.TemporaryDirectory() as folder:
        stack.export_preset = 'ORM'
        path = export_maps(stack.id_data, folder)
        assert {file.stem for file in path.iterdir()} == {'color', 'normal', 'orm', 'height'}
        stack.export_preset = 'UNLIT'
        path = export_maps(stack.id_data, folder)
        assert {file.stem for file in path.iterdir()} == {'color'}


        stack.export_format = 'PNG'
        stack.export_preset = 'SEPARATE'
        path = export_maps(stack.id_data, folder)
        for key in ('color', 'height', 'roughness'):
            file = path / (key + ".png")
            assert file.read_bytes()[24] == 16
            image = bpy.data.images.load(str(file))
            if key != 'color':
                image.colorspace_settings.name = "Non-Color"
            values = pixels(image).reshape(stack.resolution, stack.resolution, 4)
            expected, alpha = composite(stack, key)
            if key == 'color':
                np.testing.assert_allclose(values[:, :, :3], expected, atol=.001)
            else:
                result = values[:, :, :1]
                if key == 'height':
                    result = 2*result - 1
                np.testing.assert_allclose(result*alpha, expected, atol=.001)
            bpy.data.images.remove(image)


def channel_controls():
    from bl_operators.paint_stack import CompositeCache
    obj = bpy.context.object
    obj.active_material = mat = bpy.data.materials.new("Channel Controls")
    stack = mat.paint_stack
    stack.resolution = 256
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.color = (.25, .75, .5)
    layer.height = -.25
    layer.roughness = .25
    layer.color_settings.blend = 'OVERLAY'
    layer.roughness_settings.blend = 'MULTIPLY'
    layer.height_settings.blend = 'ADD'
    nodes = {n.get("paint_role"): n for n in mat.node_tree.nodes if n.get("paint_uid") == layer.uid}
    assert nodes["color"].blend_type == 'OVERLAY'
    assert nodes["roughness"].blend_type == 'MULTIPLY'
    assert nodes["height"].inputs[7].links[0].from_socket.default_value == -.25
    cache = CompositeCache()
    rgb = cache.update(stack, 'color', base=(.25, .75, .5))[0]
    np.testing.assert_allclose(rgb[0, 0], (.125, .875, .5))
    assert np.all(cache.update(stack, 'roughness', base=.5)[0] == .125)
    for mode, expected in (('SCREEN', .625), ('SUBTRACT', .25), ('MIX', .25)):
        layer.roughness_settings.blend = mode
        assert np.all(cache.update(stack, 'roughness', base=.5)[0] == expected)
    assert nodes["roughness"].data_type == 'FLOAT'
    layer.height_settings.use_pattern_as_mask = True
    for kind in ('STRIPES', 'WEAVE', 'DOTS', 'CHECKER'):
        layer.height_settings.pattern = kind
        image = cache.update(stack, 'height', base=.5)[0]
        assert image.min() < .26 and image.max() > .49
    layer.height_settings.scale = 1
    layer.height_settings.strength = .5
    image = cache.update(stack, 'height', base=.5)[0]
    assert image[0, 0, 0] == .25 and image[0, 128, 0] == .375
    assert mat.node_tree.nodes.active.image == layer.coverage
    layer.lock_height = True
    assert not nodes['height'].inputs[0].is_linked
    layer.lock_height = False
    assert nodes['height'].inputs[0].links[0].from_node['paint_role'] == 'uv_height_weight'
    edit = bpy.ops.material.paint_layer_edit
    assert edit(action='COPY') == {'FINISHED'}
    assert stack.active.height_settings.pattern == 'CHECKER'
    assert stack.active.height_settings.blend == 'ADD'
    assert stack.active.height_settings.use_pattern_as_mask
    stack.active.height_settings.pattern = 'NONE'
    stack.active.height_settings.blend = 'MIX'
    assert edit(action='DOWN') == {'FINISHED'}
    assert stack.layers[1].height_settings.pattern == 'CHECKER'
    assert edit(action='REMOVE') == {'FINISHED'}
    stack.active.height_settings.pattern = 'NONE'
    assert nodes['height'].inputs[0].links[0].from_node == nodes['coverage']


def channel_ranges():
    from bl_operators.paint_stack import CompositeCache
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    layer = stack.active
    cache = CompositeCache()
    nodes = {n.get("paint_role"): n for n in mat.node_tree.nodes if n.get("paint_uid") == layer.uid}
    for role in ('color', 'roughness', 'metallic', 'height'):
        settings = getattr(layer, role + "_settings")
        settings.blend = 'MIX'
        if role == 'height':
            settings.use_pattern_as_mask = False
        settings.pattern = 'CHECKER'
        assert not settings.use_pattern_as_mask
        settings.scale = 1
        settings.strength = 1
        low = (.25, 0, .5) if role == 'color' else -.25 if role == 'height' else .25
        high = (0, .75, .5) if role == 'color' else .75
        setattr(layer, 'low_' + role, low)
        setattr(layer, role, high)
        mix = nodes[role]
        assert mix.inputs[0].links[0].from_node == nodes['coverage']
        ramp = mix.inputs[7 if role == 'color' else 3].links[0].from_node
        assert ramp['paint_role'] == 'uv_' + role + '_range'
        values, alpha = cache.update(stack, role)
        assert np.all(alpha == 1)
        np.testing.assert_allclose(values[0, 0], high)
        np.testing.assert_allclose(values[0, 128], low)
        layer.opacity = .5
        assert np.all(cache.update(stack, role)[1] == .5)
        layer.opacity = 1
        settings.strength = .5
        values, alpha = cache.update(stack, role)
        assert np.all(alpha == 1)
        np.testing.assert_allclose(values[0, 128], (np.asarray(low) + high) / 2)
        settings.blend = 'ADD'
        assert mix.inputs[7].links[0].from_node == ramp
        settings.use_pattern_as_mask = True
        assert mix.inputs[0].links[0].from_node['paint_role'] == 'uv_' + role + '_weight'
        assert cache.update(stack, role)[1][0, 128, 0] == .5
        # Older files have the weight node but no stored mode.
        del settings["pattern_mask"]
        assert settings.use_pattern_as_mask
        settings.use_pattern_as_mask = False
        settings.blend = 'MIX'
        settings.pattern = 'NONE'
        assert not mix.inputs[7 if role == 'color' else 3].is_linked
        assert mix.inputs[0].links[0].from_node == nodes['coverage']
        settings.strength = 1


def channel_picker():
    from bl_operators import surface_patterns as sp
    layer = bpy.context.object.active_material.paint_stack.active
    source = bpy.context.scene.surface_pattern
    source.kind = 'GRAIN'
    choose = bpy.ops.paint.pattern_choose
    for key in sp.UV_KEYS | {'WOOD', 'PORES', 'NOISE'}:
        sp.catalog_icon(key)
        pixels = sp._previews[key].image_pixels_float[:][::4]
        assert max(pixels) > min(pixels)
        assert choose(channel='roughness', selection=key) == {'FINISHED'}
        assert layer.roughness_settings.pattern == key
        assert sp.channel_icon(layer.roughness_settings) == sp._previews[key].icon_id
        assert layer.height_settings.pattern == 'NONE'
        assert source.kind == 'GRAIN'
    assert choose(channel='height', selection='SKIN_IMG') == {'FINISHED'}
    assert layer.height_settings.image.packed_file and not source.image
    assert choose(channel='height', selection='NONE') == {'FINISHED'}
    assert layer.height_settings.pattern == 'NONE'
    assert choose(channel='roughness', selection='NONE') == {'FINISHED'}
    assert sp.channel_icon(layer.roughness_settings) == 0


def channel_surfaces():
    from bl_operators.paint_stack import composite, SURFACE_KINDS
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    layer = stack.active
    coverage = layer.coverage
    layer.fill = True
    rough = layer.roughness_settings
    height = layer.height_settings

    def group(role):
        return next(n.node_tree for n in mat.node_tree.nodes if n.get('paint_uid') == stack.active.uid
                    and n.get('paint_role') == 'uv_' + role + '_surface')

    for kind in sorted(SURFACE_KINDS):
        rough.pattern = kind
        assert group('roughness').nodes['Size']
    rough.pattern = 'NOISE'
    height.pattern = 'PORES'
    height.size = .25
    rough.seed = 49
    assert group('roughness').nodes['Seed'].outputs[0].default_value == 49
    assert group('height').nodes['Size'].outputs[0].default_value == .25
    assert group('height').nodes['Seed'].outputs[0].default_value == 7
    height.pattern = 'WOOD'
    height.mapping = 'TRIPLANAR'
    assert len([n for n in group('height').nodes if n.type == 'TEX_NOISE']) == 3
    rough.mapping = 'UV'
    rough.uv_map = bpy.context.object.data.uv_layers.active.name
    assert any(n.type == 'UVMAP' and n.uv_map == rough.uv_map for n in group('roughness').nodes)
    bake = bpy.ops.material.channel_pattern_bake
    assert bake(channel='roughness') == {'FINISHED'}
    assert rough.baked.packed_file and layer.coverage == coverage and not height.baked
    values, alpha = composite(stack, 'roughness')
    assert np.all(alpha == 1) and np.ptp(values) > .05
    rough.use_pattern_as_mask = True
    assert np.ptp(composite(stack, 'roughness')[1]) > .1
    rough.use_pattern_as_mask = False
    assert bake(channel='roughness', restore=True) == {'FINISHED'}
    assert not rough.baked and group('roughness').nodes['Seed'].outputs[0].default_value == 49
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    stack.active.height_settings.size = .75
    assert stack.layers[0].height_settings.size == .25
    assert group('height').nodes['Size'].outputs[0].default_value == .75
    assert stack.active.roughness_settings.pattern == 'NOISE'
    assert bake(channel='height') == {'FINISHED'}
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "channel_patterns.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        mat = bpy.context.object.active_material
        stack = mat.paint_stack
        assert stack.active.height_settings.baked.packed_file
        assert stack.active.height_settings.pattern == 'WOOD'
        assert not stack.active.height_settings.use_pattern_as_mask
        assert stack.active.low_height == -.25
        assert group('roughness').nodes['Seed'].outputs[0].default_value == 49
        stack.active.height_settings.pattern = 'PORES'
        assert not stack.active.height_settings.baked
        assert group('height').nodes['Size'].outputs[0].default_value == .75


def linked_channels():
    from bl_operators.paint_stack import composite, pattern_owner
    obj = bpy.context.object
    obj.active_material = mat = bpy.data.materials.new("Linked Channels")
    stack = mat.paint_stack
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.low_color, layer.color = (0, 0, 0), (1, 1, 1)
    layer.low_roughness, layer.roughness = .25, .75
    layer.low_height, layer.height = -.25, .25
    color, rough, height = layer.color_settings, layer.roughness_settings, layer.height_settings
    color.pattern = 'WOOD'
    rough.pattern = 'DOTS'
    rough.pattern_source = 'color'
    height.pattern_source = 'color'
    assert pattern_owner(layer, 'height') == 'color'

    def response(role):
        return next(n for n in mat.node_tree.nodes if n.get('paint_uid') == stack.active.uid
                    and n.get('paint_role') == 'uv_' + role + '_strength')

    def signal(role):
        return response(role).inputs[0].links[0].from_socket

    assert signal('color') == signal('roughness') == signal('height')
    color.mapping = 'TRIPLANAR'
    color.seed = 83
    assert signal('color') == signal('roughness') == signal('height')
    assert signal('height').node.node_tree.nodes['Seed'].outputs[0].default_value == 83
    rough.invert_pattern = True
    assert response('roughness').inputs[1].default_value == -1
    assert response('roughness').inputs[2].default_value == 1
    assert response('color').inputs[1].default_value == response('height').inputs[1].default_value == 1
    bake = bpy.ops.material.channel_pattern_bake
    assert bake(channel='color') == {'FINISHED'}
    assert signal('color') == signal('roughness') == signal('height')
    assert signal('height').node.image == color.baked
    grain = composite(stack, 'color')[0][:, :, :1]
    assert np.ptp(grain) > .1
    from bl_operators.paint_stack import CompositeCache
    cache = CompositeCache()
    np.testing.assert_allclose(cache.update(stack, 'roughness')[0], .75 - .5 * grain, atol=1e-6)
    rough.invert_pattern = False
    np.testing.assert_allclose(cache.update(stack, 'roughness')[0], .25 + .5 * grain, atol=1e-6)
    rough.invert_pattern = True
    rough.strength = .5
    np.testing.assert_allclose(cache.update(stack, 'roughness')[0], .75 - .25 * grain, atol=1e-6)
    rough.strength = 1
    np.testing.assert_array_equal(composite(stack, 'color')[0][:, :, :1], grain)
    np.testing.assert_allclose(composite(stack, 'height')[0], -.25 + .5 * grain, atol=1e-6)
    assert bake(channel='height', restore=True) == {'FINISHED'}
    assert not color.baked
    color.pattern = 'CHECKER'
    color.strength = 0
    layer.lock_color = True
    assert np.ptp(composite(stack, 'height')[0]) == .5
    rough.use_pattern_as_mask = True
    mask = composite(stack, 'roughness')[1]
    assert np.ptp(mask) == 1
    np.testing.assert_array_equal(mask, .5 - 2 * composite(stack, 'height')[0])
    assert np.all(composite(stack, 'height')[1] == 1)
    height.pattern_source = 'roughness'
    assert pattern_owner(layer, 'height') == 'color'
    try:
        color.pattern_source = 'height'
    except TypeError:
        pass
    assert color.pattern_source == 'NONE'
    rough.pattern_source = 'NONE'
    assert rough.pattern == 'DOTS' and signal('height') == signal('roughness') != signal('color')
    rough.pattern_source = 'color'
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    assert stack.active.height_settings.pattern_source == 'roughness'
    stack.active.color_settings.pattern = 'STRIPES'
    assert stack.layers[0].color_settings.pattern == 'CHECKER'
    assert signal('height') == signal('color')
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "links.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        mat = bpy.context.object.active_material
        stack = mat.paint_stack
        assert pattern_owner(stack.active, 'height') == 'color'
        assert stack.active.roughness_settings.invert_pattern
        assert not stack.active.height_settings.invert_pattern
        assert response('roughness').inputs[1].default_value == -1
        assert signal('height') == signal('color')
        stack.active.color_settings.pattern = 'NONE'
        assert not any(n.get('paint_role') == 'uv_height_strength' and n.get('paint_uid') == stack.active.uid
                       for n in mat.node_tree.nodes)
        stack.active.color_settings.pattern = 'WOOD'
        assert signal('height') == signal('color')


if __name__ == '__main__':
    ownership()
    setup()
    stroke()
    layers()
    compositing()
    edit()
    masks()
    mask_controls()
    grouping()
    cache()
    merge()
    recovery()
    maps()
    stencil()
    style()
    export()
    channel_controls()
    channel_ranges()
    channel_picker()
    channel_surfaces()
    linked_channels()
    painted_layers()
