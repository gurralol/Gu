# SPDX-License-Identifier: GPL-2.0-or-later
"""Native generator input, isolation and output checks in Blender."""
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_recipe as recipe, material_generators as gen
from bl_operators import material_stack_v2 as v2


def signal(stack):
    return ev.effective_mask(stack, stack.active)


def test_interface():
    recipe.apply_base(bpy.context, resolution=64)
    mat = gen.make(bpy.context, "generator", "offline-generator-001")
    stack = mat.paint_stack
    layer = stack.active
    assert gen.roles('generator', 'EDGE') == ('CURVATURE',)
    assert gen.GENERATORS['EDGE'].outputs == ('mask',)
    before = signal(stack)
    assert before.max() > .5 and before.min() == 0
    layer.effects[0].invert = True
    flipped = signal(stack)
    assert np.any(flipped != before)
    layer.effects[0].invert = False
    layer.fill = False
    layer.coverage.pixels[3] = 1
    assert np.array_equal(before, signal(stack)) and not ev.evaluate(stack, 'metallic')[1].any()
    stack.maps['CURVATURE'].stale = True
    assert 'rebake' in next(v2.issues(stack))
    gen.bind(bpy.context, stack, ('CURVATURE',))
    assert layer.coverage.pixels[3] == 1 and not list(v2.issues(stack))
    assert np.array_equal(before, signal(stack))
    print("PASS mask input binding, stale diagnostics and paint isolation")


if __name__ == '__main__':
    test_interface()


def test_primitives():
    from mathutils import Matrix
    from bl_operators.material_eval import _Inputs
    stack = bpy.context.object.active_material.paint_stack
    gen.bind(bpy.context, stack, ('NORMAL', 'POSITION', 'CAVITY'))
    layer = stack.active
    effect = layer.effects[0]
    samples = gen.Samples(_Inputs(stack, bpy.context.object, 1001), effect)
    for i in range(1, 7):
        name = f"offline-generator-{i:03d}"
        effect.generator = gen.PRESETS[name]
        ref = signal(stack)
        assert np.isfinite(ref).all() and ref.min() >= 0 and ref.max() <= 1
        np.testing.assert_array_equal(ref, signal(stack))
    normals = np.array([[[0., 0., 1.], [1., 0., 0.]]], np.float32)
    np.testing.assert_array_equal(gen.directional(normals, (0, 0, 1)), [[1, 0]])
    np.testing.assert_array_equal(gen.directional(normals, (1, 0, 0), Matrix.Diagonal((-2., 1., 4., 1.))), [[0, -1]])
    assert gen.slope(samples).max() == 1 and gen.elevation(samples).max() > .99
    samples.fields['MATERIAL_ID'] = np.array([[[4.], [5.]]], np.float32)
    effect.selection = 5
    np.testing.assert_array_equal(gen.selection(samples), [[0, 1]])
    samples.fields['THICKNESS'] = np.array([[[.1], [.2]]], np.float32)
    np.testing.assert_allclose(gen.GENERATORS['THICKNESS'].sample(samples), [[.1, .2]])
    print('PASS analytic slope, position, exact material ID, thickness and seeded primitives')


if __name__ == '__main__':
    test_primitives()
