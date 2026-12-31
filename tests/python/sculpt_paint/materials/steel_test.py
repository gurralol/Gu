# SPDX-License-Identifier: GPL-2.0-or-later
"""Project an actual stroke into the editable steel group. Undo and offline reload included."""
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from bl_operators import material_eval, material_anchors, material_stack_v2 as v2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stylized"))
from assets_test import activate
from strokes import paint, pixels, samples, set_view3d_context_override


def view():
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    return ctx


def stack():
    return bpy.context.object.active_material.paint_stack


def scratch():
    return pixels(stack().active.coverage)[3::4]


def check_rim():
    bpy.context.view_layer.update()
    material_anchors.flush()
    mat = stack().id_data
    edge = stack().layers[-1]
    result = material_eval.effective_mask(stack(), edge)
    texture = next(n for n in mat.node_tree.nodes if n.get("paint_uid") == edge.uid and
                   n.get("paint_role") == "effect_texture")
    np.testing.assert_allclose(pixels(texture.image)[3::4], result.ravel(), atol=1e-5)
    assert mat.node_tree.nodes.active.image == stack().active.coverage
    return result.ravel()


def test():
    stack().resolution = 256
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    assert stack().active.recipe_role == 'scratch' and not list(v2.issues(stack()))
    assert not bpy.ops.material.paint_stack_merge.poll()
    group = stack().groups[0]
    wear = stack().layers[2].effects[0]
    wear.threshold = .05
    group.color = (.7, .22, .1)
    group.dirt = .4
    assert abs(wear.threshold - .05) < 1e-6
    group.wear = .4
    group.visible = False
    assert not material_eval.evaluate(stack(), 'metallic')[1].any()
    group.visible = True
    assert not check_rim().any()
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    bpy.ops.ed.undo_push(message="Steel")
    before = material_eval.evaluate(stack(), 'roughness')[0].ravel()
    paint(ctx, events)
    painted = scratch()
    assert np.count_nonzero(painted) > 40
    edge = check_rim()
    assert edge.max() > .5
    after = material_eval.evaluate(stack(), 'roughness')[0].ravel()
    assert np.any(after[edge > .5] > before[edge > .5])
    metal = material_eval.evaluate(stack(), 'metallic')[0].ravel()
    assert np.all(metal >= painted - .0001)
    with bpy.context.temp_override(**ctx):
        assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
    erased = scratch()
    assert np.all(erased <= painted) and np.count_nonzero(erased < painted) > 40
    assert not np.array_equal(check_rim(), edge)
    bpy.ops.ed.undo()
    np.testing.assert_array_equal(painted, scratch())
    np.testing.assert_array_equal(edge, check_rim())
    bpy.ops.ed.undo()
    assert not scratch().any() and not check_rim().any()
    bpy.ops.ed.redo()
    np.testing.assert_array_equal(painted, scratch())
    bpy.ops.paint.texture_paint_toggle()
    assert bpy.ops.material.recipe_rebake() == {'FINISHED'}
    np.testing.assert_array_equal(painted, scratch())
    np.testing.assert_allclose(check_rim(), edge, atol=1e-5)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "steel.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    np.testing.assert_array_equal(painted, scratch())
    np.testing.assert_allclose(check_rim(), edge, atol=1e-5)
    stack().active_index = 1
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    assert stack().active_index == 2
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    assert stack().active_index == 3 and not list(v2.issues(stack()))
    print("PASS projected scratch, adjacent roughness, erase, undo, rebake, reload and insertion")


if __name__ == '__main__':
    test()
