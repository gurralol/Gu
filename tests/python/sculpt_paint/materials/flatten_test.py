# SPDX-License-Identifier: GPL-2.0-or-later
"""Reversible image operations and full-channel comparisons on a fresh factory scene."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_anchors, material_flatten, material_output, material_recipe, paint_stack


def pixels(stack):
    return [material_output.evaluate_tile(stack, tile, packed=orm)
            for tile in paint_stack.tile_numbers(stack) for orm in (False, True)]


def compare(stack, expected):
    for actual, stored in zip(pixels(stack), expected, strict=True):
        assert actual.keys() == stored.keys()
        for role, (values, alpha) in actual.items():
            for a, b in zip((values, alpha), stored[role]):
                np.testing.assert_allclose(a, b, atol=3e-5, rtol=0, err_msg=role)


def steel():
    bpy.ops.wm.read_factory_settings()
    mat = material_recipe.apply_steel(bpy.context, resolution=32)
    stack = mat.paint_stack
    layer = stack.active
    assert layer.recipe_role == 'scratch'
    data = np.zeros((32, 32, 4), np.float32)
    data[:, 3:10] = .7
    data[:10, 5:18] = 1.
    layer.coverage.pixels.foreach_set(data.ravel())
    layer.coverage.update()
    layer.opacity = .85
    for role in ('opacity', 'emission', 'normal', 'ao', 'user'):
        assert bpy.ops.material.paint_output_add(role=role, label="Wear") == {'FINISHED'}
    layer.material_outputs['opacity'].scalar = .1
    layer.material_outputs['emission'].energy = 3.
    layer.material_outputs['normal'].vector = (.4, .3, .9)
    layer.material_outputs['ao'].scalar = .5
    layer.material_outputs['user_wear'].scalar = .5
    material_anchors.flush()
    return stack


def convert(action):
    stack = steel()
    if action == 'APPLY':
        stack.active_index = 5
    if action == 'MERGE':
        stack.layers[3].visible = False
    expected = pixels(stack)
    refs = list(material_flatten.losses(stack, action))
    if action != 'RASTER':
        assert any("Scratch border" in label and "Scratches" in label for label in refs), refs
    assert bpy.ops.material.paint_flatten_copy(action=action) == {'FINISHED'}
    result = bpy.context.object.active_material.paint_stack
    assert result.original == stack.id_data and result.uid != stack.uid and len(stack.layers) == 6
    assert stack.layers[-1].effects and stack.layers[4].coverage != result.active.coverage
    compare(result, expected)
    if action == 'APPLY':
        assert result.active.edit_mask and result.active.mask.packed_file and not result.active.effects
    else:
        assert result.active.raster and all(im.packed_file for im in material_flatten.stored(result.active).values())
        if action == 'RASTER':
            assert result.active_index == 4 and result.layers[5].effects[0].anchor_uid == result.active.uid
        elif action == 'MERGE':
            assert len(result.layers) == 7 and all(not layer.visible for layer in result.layers[:-1])
        else:
            assert len(result.layers) == 1 and not result.groups
        with tempfile.TemporaryDirectory() as parent:
            path = str(Path(parent) / 'raster.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            reopened = bpy.context.object.active_material.paint_stack
            assert len(reopened.original.paint_stack.layers) == 6
            compare(reopened, expected)
            if action == 'FLATTEN':
                assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
                assert reopened.active.raster and reopened.active.coverage != reopened.layers[0].coverage
                compare(reopened, expected)
    print("PASS", action, "all channels, coverage and original")


def rollback():
    stack = steel()
    before = len(bpy.data.materials), len(bpy.data.images)
    assert bpy.ops.material.paint_flatten_copy(action='APPLY') == {'CANCELLED'}
    assert bpy.context.object.active_material == stack.id_data
    assert before == (len(bpy.data.materials), len(bpy.data.images))
    target = paint_stack.principled(stack.id_data).inputs['Metallic']
    tree = stack.id_data.node_tree
    tree.links.remove(target.links[0])
    assert bpy.ops.material.paint_flatten_copy(action='RASTER') == {'CANCELLED'}
    assert bpy.context.object.active_material == stack.id_data
    assert before == (len(bpy.data.materials), len(bpy.data.images))
    print("PASS no mask and damaged links roll back cleanly")


for action in material_flatten.ACTIONS:
    convert(action)
rollback()


def sparse_pattern():
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = 32
    stack.tile_list = '1001,1002,1011'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.opacity = .85
    layer.color_settings.pattern = 'STRIPES'
    layer.color_settings.scale = 3.25
    layer.color_settings.use_pattern_as_mask = True
    layer.roughness_settings.pattern = 'DOTS'
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    stack.active.clip = True
    stack.active.fill = True
    stack.active.opacity = .33
    stack.active.roughness_settings.blend = 'MULTIPLY'
    stack.active.metallic_settings.blend = 'ADD'
    stack.active.color = (.5, .15, .2)
    stack.active_index = 0
    before = pixels(stack)
    for action in ('RASTER', 'FLATTEN'):
        assert bpy.ops.material.paint_flatten_copy(action=action) == {'FINISHED'}
        compare(bpy.context.object.active_material.paint_stack, before)
    print("PASS sparse UDIM and pattern mask clipping")


sparse_pattern()
