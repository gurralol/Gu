# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory background tests for channel previews, mask alpha, target slots and lighting restoration."""
import bpy
import numpy as np
from bl_operators import material_channels, material_eval, material_recipe, material_view as view


def test():
    ctx = bpy.context
    obj = ctx.object
    assert view.target(obj) is None
    mat = material_recipe.apply_base(ctx, resolution=64)
    stack = mat.paint_stack
    assert view.target(obj)[-1] == 1001
    layer = stack.active
    assert not layer.mask
    try:
        view.preview(stack, 'MASK', 1001)
    except ValueError as ex:
        assert 'mask' in str(ex)
    else:
        raise AssertionError("A layer without a mask should not show a mask preview")
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    layer.opacity = .67
    values = np.ones((64, 64, 4), dtype=np.float32)
    values[32:, :, 3] = 0
    layer.mask.pixels.foreach_set(values.ravel())
    layer.mask.update()
    before = len(mat.node_tree.nodes), len(bpy.data.images)
    for channel, descriptor in view.v2.CHANNELS.items():
        rgb, alpha = material_eval.evaluate(stack, channel, obj=obj)
        result = view.preview(stack, channel, 1001)
        if descriptor.encoding == 'SIGNED_DATA':
            rgb = .5*(alpha+rgb)
        np.testing.assert_allclose(result[..., :3], np.broadcast_to(rgb, (64, 64, 3)), atol=1e-6)
        np.testing.assert_allclose(result[..., 3:], alpha, atol=1e-6)
    mask = view.preview(stack, 'MASK', 1001)
    np.testing.assert_array_equal(mask[:, :, 0], values[:, :, 3])
    overlay = view.preview(stack, 'OVERLAY', 1001)
    np.testing.assert_allclose(overlay[:, :, 3], (1-values[:, :, 3])*.72)
    layer.invert_mask = True
    np.testing.assert_array_equal(view.preview(stack, 'MASK', 1001)[:, :, 0], 1-mask[:, :, 0])
    normal = view.preview(stack, 'normal', 1001)
    np.testing.assert_allclose(np.linalg.norm(normal[..., :3]*2-1, axis=2), 1., atol=1e-6)
    for role in ('opacity', 'ao', 'normal', 'user'):
        material_channels.add_output(layer, role, 'Rust')
    layer.material_outputs['normal'].vector = (.28, .31, .87)
    layer.material_outputs['user_rust'].scalar = .62
    expected = material_channels.evaluate(stack, 1001, material_eval.evaluate_all(stack, obj=obj))
    for role in ('opacity', 'ao', 'normal', 'user_rust'):
        rgb = view.preview(stack, role, 1001)[..., :3]
        np.testing.assert_allclose(rgb, np.broadcast_to(expected[role][0], rgb.shape), atol=1e-6)
    material_channels.add_output(layer, 'emission').source = 'IMAGE'
    assert 'user_rust' in view.other_outputs(obj)
    assert np.max(view.preview(stack, 'user_rust', 1001)[..., 0]) > .01
    assert before == (len(mat.node_tree.nodes), len(bpy.data.images))
    obj.data.materials.append(bpy.data.materials.new("Other"))
    obj.data.polygons[0].material_index = 1
    geometry = view.geometry(obj.data, 1, stack.uv_map)
    assert geometry['pos'].shape == (6, 3) and geometry['uv'].shape == (6, 2)
    obj.active_material_index = 1
    assert not view.target(obj)
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    space = area.spaces.active
    for mode in ('MATERIAL', 'SOLID', 'WIREFRAME'):
        space.shading.type = 'MATERIAL'
        space.shading.studiolight_rotate_z = .63
        prior = {prop: getattr(space.shading, prop) for prop in view.LIGHT}
        space.shading.type = mode
        old = view.neutral(space.shading)
        assert space.shading.type == 'MATERIAL' and space.shading.studio_light == 'studio.exr'
        space.shading.studiolight_rotate_z = -1.
        view.restore(space.shading, old)
        assert space.shading.type == mode
        space.shading.type = 'MATERIAL'
        assert prior == {prop: getattr(space.shading, prop) for prop in view.LIGHT}
    print("PASS channel values, mask inversion, slot isolation and shading restoration")


test()
