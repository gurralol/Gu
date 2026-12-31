# SPDX-License-Identifier: GPL-2.0-or-later
import bpy
import numpy as np
from bl_operators import material_recipe as recipe, material_stack_v2 as v2, material_eval


def inputs():
    mat = recipe.apply_base(bpy.context, resolution=64)
    mat = recipe.apply_wear_mask(bpy.context)
    stack = mat.paint_stack
    layer = stack.active
    group = recipe.new_group(stack, "Wear")
    layer.group = group.name
    layer.effects[0].control = 'wear'
    group.recipe = "test"
    before = material_eval.effective_mask(stack, layer)
    assert np.max(before) > 0
    group.wear = 0
    assert np.max(material_eval.effective_mask(stack, layer)) == 0
    group.wear = .85
    group.seed = 152
    paint = np.ones(64*64*4, np.float32)
    paint[3::4] = np.arange(64*64) % 2
    layer.coverage.pixels.foreach_set(paint)
    layer.coverage.update()
    stack.maps['CURVATURE'].image = None
    assert 'rebake' in next(v2.issues(stack))
    assert bpy.ops.material.recipe_rebake() == {'FINISHED'}
    assert group.seed == 152 and not list(v2.issues(stack))
    np.testing.assert_array_equal(layer.coverage.pixels[:], paint)
    print("PASS unbound map diagnosis, recipe inputs, rebake preserving hand edits")


if __name__ == '__main__':
    inputs()
