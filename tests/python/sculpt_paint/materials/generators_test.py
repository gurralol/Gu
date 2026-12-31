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
