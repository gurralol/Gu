# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional material outputs and normal-combination regressions. Run in factory Blender."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_channels, material_output, material_recipe, paint_export


def read(image):
    data = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(32, 32, 4)


def evaluated(stack):
    return material_output.evaluate_tile(stack, 1001, packed=True)


def test():
    mat = material_recipe.apply_base(bpy.context, resolution=32)
    stack = mat.paint_stack
    ops = bpy.ops.material
    assert set(evaluated(stack)) == {'color', 'metallic', 'roughness', 'height'}
    ops.paint_layer_add()
    layer = stack.active
    layer.fill = True
    layer.opacity = .5
    for role in ('opacity', 'emission', 'normal', 'ao', 'user'):
        assert ops.paint_output_add(role=role, label="Paint wear") == {'FINISHED'}
    assert ops.paint_output_add(role='user', label='Paint-wear') == {'CANCELLED'}
    assert ops.paint_output_add(role='user', label='../') == {'CANCELLED'}
    channels = layer.material_outputs
    channels['opacity'].scalar = .2
    channels['emission'].color = (.5, .25, 1.)
    channels['emission'].energy = 4
    channels['normal'].vector = (.6, .2, .8)
    channels['ao'].scalar = .5
    channels['user_paint_wear'].scalar = .3
    original = evaluated(stack)
    np.testing.assert_allclose(original['opacity'][0], .6)
    np.testing.assert_allclose(original['emission'][0][2, 4], (1., .5, 2.))
    np.testing.assert_allclose(original['user_paint_wear'][0], .15)
    np.testing.assert_allclose(original['ao'][0], .75)
    for _, alpha in original.values():
        np.testing.assert_array_equal(alpha, 1.)
    layer.visible = False
    np.testing.assert_array_equal(evaluated(stack)['opacity'][0], 1)
    layer.visible = True
    stack.normal_convention = 'DIRECTX'
    direct = evaluated(stack)['normal'][0]
    np.testing.assert_allclose(direct[..., 1], 1-original['normal'][0][..., 1], atol=1e-6)
    np.testing.assert_allclose(np.linalg.norm(direct*2-1, axis=2), 1., atol=1e-6)
    image = bpy.data.images.new("Authored", 32, 32, alpha=True, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(np.tile(np.array([.5, .2, .9, 1], np.float32), 32**2))
    image.update()
    image.pack()
    item = channels['normal']
    item.source = 'IMAGE'
    assert ops.paint_output_inspect(role='normal') == {'CANCELLED'}
    item.image = image
    item.convention = 'DIRECTX'
    layer.opacity = 1.
    np.testing.assert_allclose(evaluated(stack)['normal'][0][0, 0], (.5, .2, .9), atol=1e-6)
    assert ops.paint_output_inspect(role='user_paint_wear') == {'FINISHED'}
    assert ops.paint_proof(channel='CLOSE') == {'FINISHED'}
    group = material_output.show_preview(stack, 'MATERIAL')
    shader = mat.node_tree.get_output_node('ALL').inputs["Surface"].links[0].from_node
    assert shader.inputs['Alpha'].is_linked and shader.inputs['Emission Color'].is_linked
    assert shader.inputs['Normal'].links[0].from_node.type == 'NORMAL_MAP'
    stack.export_format = 'EXR'
    with tempfile.TemporaryDirectory() as parent:
        folder = paint_export.export_maps(mat, parent)
        for role in ('normal', 'emission', 'opacity', 'user_paint_wear'):
            actual = read(bpy.data.images.load(str(folder / (role+'.exr'))))
            np.testing.assert_allclose(actual, read(group.nodes[role].image), atol=1e-5)
        orm = read(bpy.data.images.load(str(folder / "orm.exr")))
        np.testing.assert_allclose(orm[..., 0], .5)
        assert not (folder / "ao.exr").exists()
        material_output.close_preview(mat)
        stack.export_format = 'PNG'
        stack.export_preset = 'SEPARATE'
        folder = paint_export.export_maps(mat, parent)
        assert (folder / 'ao.png').is_file() and (folder / 'normal.png').is_file()
        assert ops.paint_layer_edit(action='COPY') == {'FINISHED'}
        assert stack.active.material_outputs['normal'].image == image
        assert ops.paint_output_remove(role='emission') == {'FINISHED'}
        assert 'emission' in stack.layers[-2].material_outputs
        path = str(Path(parent) / 'outputs.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        reopened = bpy.context.object.active_material.paint_stack
        np.testing.assert_allclose(evaluated(reopened)['normal'][0][0, 0], (.5, .2, .9), atol=1e-5)
    print("PASS optional outputs, opacity, HDR emission, authored normal convention and offline exports")


def normals():
    height = np.arange(64, dtype=np.float32).reshape(8, 8, 1)*.025
    authored = np.zeros((8, 8, 3), np.float32)
    authored[..., 2] = 1
    for convention in ('OPENGL', 'DIRECTX'):
        combined = material_channels.combine_normal(authored, height, convention, 2.)
        np.testing.assert_allclose(combined, paint_export.tangent_normal(height, convention, 2.), atol=1e-6)
    authored[:] = (.6, 0, .8)
    combined = material_channels.combine_normal(authored, height, 'OPENGL', 2.)
    np.testing.assert_allclose(np.linalg.norm(combined*2-1, axis=2), 1., atol=1e-6)
    assert combined[0, 0, 0] > .6 and combined[0, 0, 1] < .5
    print("PASS unit length, signed height detail and normal handedness")


normals()
test()
