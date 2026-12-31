# SPDX-License-Identifier: GPL-2.0-or-later
"""Save steel settings once and reuse them on two unrelated, independently edited meshes."""

from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_pack, material_recipe, material_shelf_io, paint_maps
from bl_operators import material_stack_v2 as v2

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scenes

SIZE = 128
SETTINGS = dict(color=(.12, .43, .23), wear=.65, dirt=.22, scale=12., seed=316)


def activate(obj):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.context.view_layer.update()


def scratch(stack):
    layer, = (layer for layer in stack.layers if layer.recipe_role == 'scratch')
    return layer


def controls(stack):
    return stack.groups[scratch(stack).group]


def check_settings(stack, expected):
    actual = material_recipe.read_steel(stack)
    for name, value in expected.items():
        np.testing.assert_allclose(actual[name], value, atol=1e-6, rtol=0, err_msg=name)


def alpha(stack):
    image = scratch(stack).coverage
    values = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(values)
    return values.reshape(SIZE, SIZE, 4)[:, :, 3]


def paint_mark(stack):
    """A deliberate image-space mark independent of viewport and tablet configuration."""
    image = scratch(stack).coverage
    pixels = np.zeros((SIZE, SIZE, 4), np.float32)
    pixels[20:100, 57:61] = 1
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    # Leave the edit dirty. Saving the project should preserve it without a manual Pack.
    assert image.is_dirty
    np.testing.assert_array_equal(alpha(stack), pixels[:, :, 3])


def author(parent):
    obj = bpy.context.object
    obj.name = 'Original Steel Source'
    obj.data.uv_layers.active.name = 'Author UV'
    mat = material_recipe.apply_steel(bpy.context, resolution=SIZE, **SETTINGS)
    stack = mat.paint_stack
    check_settings(stack, SETTINGS)
    paint_mark(stack)
    painted = alpha(stack)
    before = set(bpy.data.materials)
    path = material_shelf_io.save_recipe(bpy.context, parent)
    assert obj.active_material == mat and set(bpy.data.materials) == before
    np.testing.assert_array_equal(alpha(stack), painted)
    check_settings(stack, SETTINGS)
    # Inspect the actual library contents as well as the declared dependencies.
    item, = material_pack.validate_pack(path.parents[2])['items']
    assert item['kind'] == 'smart' and not item['images']
    assert set(item['required_maps']) == {'AO', 'CURVATURE', 'CAVITY'}
    with bpy.data.libraries.load(str(path)) as (src, dest):
        assert not (src.objects or src.meshes or src.images or src.libraries)
        assert src.materials == [item['title']]
        dest.materials = src.materials
    block, = dest.materials
    assert block.asset_data and not block.paint_stack.layers and not block.paint_stack.source_object
    # RNA returns the nearest float32, slightly below the decimal minimum in the manifest.
    controls(stack).scale = .01
    minimum = material_shelf_io.save_recipe(bpy.context, parent)
    item, = material_pack.validate_pack(minimum.parents[2])['items']
    assert item['inputs']['scale']['default'] == .01
    return path, paint_maps.map_values(stack, 'CURVATURE')


def apply(path, obj, *, insert=False):
    activate(obj)
    uv = obj.data.uv_layers.active
    uv.name = obj.name + " UV"
    original_uv = np.array([data.uv[:] for data in uv.data])
    if insert:
        underpaint = material_recipe.apply_base(bpy.context, resolution=SIZE)
        underpaint.paint_stack.active.name = "Keep this underpaint"
        underpaint.paint_stack.active.roughness = .75
    mat = material_shelf_io.apply_recipe(bpy.context, path, resolution=SIZE, insert=insert)
    assert mat == obj.active_material
    stack = mat.paint_stack
    if insert:
        assert stack.layers[0].name == "Keep this underpaint" and stack.layers[0].roughness == .75
        assert stack.layers[1].recipe_role == 'base'
    assert stack.active == scratch(stack)
    assert stack.source_object == obj and stack.uv_map == uv.name
    np.testing.assert_array_equal([data.uv[:] for data in uv.data], original_uv)
    check_settings(stack, SETTINGS)
    assert not alpha(stack).any()
    assert not v2.binding_error(stack, obj)
    for role in ('AO', 'CURVATURE', 'CAVITY'):
        entry = stack.maps[role]
        assert entry.image.packed_file and not entry.stale
    # Compare against a fresh bake of this target, including transparent UV space.
    curvature = paint_maps.map_values(stack, 'CURVATURE')
    expected = paint_maps.rasterize(obj.data, {obj.active_material_index}, SIZE, 'CURVATURE')
    np.testing.assert_allclose(curvature, expected, rtol=0, atol=1e-5)
    return stack, curvature


def colors(stack):
    return v2.snapshot(v2.request(stack, 'color')).channels['color'][0]


def failed_insert(path, stack):
    """A failed geometry bake must roll back a local copy, including all its images."""
    obj = stack.source_object
    activate(obj)
    uv = obj.data.uv_layers.active
    previous_uv = [data.uv[:] for data in uv.data]
    original = obj.active_material
    selection = stack.active.uid
    pixels = alpha(stack)
    collections = (bpy.data.images, bpy.data.materials, bpy.data.node_groups)
    before = [set(collection) for collection in collections]
    try:
        for data in uv.data:
            data.uv = (0, 0)
        obj.data.update()
        bpy.context.view_layer.update()
        try:
            material_shelf_io.apply_recipe(bpy.context, path, insert=True, resolution=SIZE)
        except ValueError as ex:
            assert 'UV area' in str(ex), str(ex)
        else:
            raise AssertionError("Insertion unexpectedly succeeded on zero-area UVs")
    finally:
        for data, xy in zip(uv.data, previous_uv, strict=True):
            data.uv = xy
        obj.data.update()
        bpy.context.view_layer.update()
    assert obj.active_material == original and stack.active.uid == selection
    np.testing.assert_array_equal(alpha(stack), pixels)
    for collection, expected in zip(collections, before, strict=True):
        assert set(collection) == expected, [item.name for item in set(collection) - expected]


def check_reuse(parent):
    path, source_map = author(parent)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    box, box_map = apply(path, scenes.box())
    helmet, helmet_map = apply(path, scenes.helmet(), insert=True)
    assert box.uid != helmet.uid and scratch(box).uid != scratch(helmet).uid
    assert box.maps['CURVATURE'].image != helmet.maps['CURVATURE'].image
    for a, b in ((source_map, box_map), (source_map, helmet_map), (box_map, helmet_map)):
        assert np.any(np.abs(a - b) > .001)
    assert not bpy.data.objects.get('Original Steel Source')
    # Both targets remain loaded. An edit on the helmet must leave the box unchanged.
    old_box = colors(box)
    old_helmet = colors(helmet)
    controls(helmet).color = (.74, .03, .15)
    controls(helmet).seed = 717
    assert np.max(np.abs(old_helmet - colors(helmet))) > .01
    np.testing.assert_array_equal(old_box, colors(box))
    check_settings(box, SETTINGS)
    paint_mark(helmet)
    assert not alpha(box).any()
    unchanged = colors(helmet)
    activate(box.source_object)
    controls(box).wear = .18
    controls(box).dirt = .89
    controls(box).scale = 5.
    np.testing.assert_array_equal(unchanged, colors(helmet))
    failed_insert(path, helmet)
    check_settings(helmet, dict(SETTINGS, color=(.74, .03, .15), seed=717))
    check_settings(box, dict(SETTINGS, wear=.18, dirt=.89, scale=5.))
    return {stack.source_object.name: (colors(stack), alpha(stack), material_recipe.read_steel(stack))
            for stack in (box, helmet)}


def test():
    with tempfile.TemporaryDirectory() as library:
        expected = check_reuse(Path(library))
    assert not Path(library).exists()
    with tempfile.TemporaryDirectory() as folder:
        project = str(Path(folder) / 'independent.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=project) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=project, load_ui=False) == {'FINISHED'}
        for name, (rgb, coverage, settings) in expected.items():
            obj = bpy.data.objects[name]
            activate(obj)
            stack = obj.active_material.paint_stack
            assert stack.source_object == obj and stack.uv_map == obj.data.uv_layers.active.name
            check_settings(stack, settings)
            np.testing.assert_allclose(colors(stack), rgb, rtol=0, atol=1e-5)
            np.testing.assert_array_equal(alpha(stack), coverage)
    print("PASS independent steel recipe, target maps, local edits and offline reopen")


if __name__ == '__main__':
    test()
