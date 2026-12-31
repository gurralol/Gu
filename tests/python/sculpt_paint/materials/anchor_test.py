# SPDX-License-Identifier: GPL-2.0-or-later
"""Mask input ordering, blocked deletion, relink and freezing."""
import bpy
import numpy as np
from bl_operators import material_eval, material_anchors


def check(mode):
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = 32
    bpy.ops.material.paint_stack_setup(editable=True)
    lower = stack.active.uid
    bpy.ops.material.paint_layer_add()
    stack.active.fill = True
    stack.active.roughness = .7
    source = stack.active.uid
    bpy.ops.material.paint_layer_add()
    op = bpy.ops.material.paint_reference
    assert op(source=source, channel='roughness', name='Oxide') == {'FINISHED'}
    first = material_eval.effective_mask(stack, stack.active)
    assert np.min(first) == 1
    node = next(n for n in stack.id_data.node_tree.nodes if n.get("paint_role") == "effect_texture")
    effect = stack.active.effects[0]
    for invert in (True, False):
        effect.invert = invert
        material_anchors.flush()
        np.testing.assert_array_equal(np.array(node.image.pixels[:][3::4]).reshape(first.shape),
                                      1-first if invert else first)
    stack.layers[1].visible = False
    material_anchors.flush()
    assert not any(node.image.pixels[:][3::4])
    stack.layers[1].visible = True
    material_anchors.flush()
    assert min(node.image.pixels[:][3::4]) == 1
    try:
        material_anchors.check_source(stack, stack.active, stack.active.uid)
    except ValueError:
        pass
    else:
        raise AssertionError("Self reference accepted")
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    assert op(source=stack.layers[2].uid, channel='coverage') == {'FINISHED'}
    stack.active_index = 1
    edit = bpy.ops.material.paint_layer_edit
    assert edit(action='UP') == {'CANCELLED'}
    assert edit(action='REMOVE') == {'CANCELLED'}
    assert stack.active.uid == source
    assert edit(action='REMOVE', resolve=mode, replacement=lower) == {'FINISHED'}
    middle = stack.layers[1]
    result = material_eval.effective_mask(stack, middle)
    if mode == 'FREEZE':
        assert middle.effects[0].frozen.packed_file and not middle.effects[0].anchor_uid
        np.testing.assert_array_equal(result, first)
    else:
        assert middle.effects[0].anchor_uid == lower and not result.any()
    print("PASS", mode)


check('FREEZE')
check('RELINK')
