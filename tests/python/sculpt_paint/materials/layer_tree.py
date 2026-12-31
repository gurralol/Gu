# SPDX-License-Identifier: GPL-2.0-or-later
"""Functional grouping, locking, selection and order invariants."""
from pathlib import Path
import sys
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_stack_v2 as v2, material_layers
sys.path.insert(0, str(Path(__file__).parent))
from steel_test import view, samples, activate, paint, pixels


def stack():
    return bpy.context.object.active_material.paint_stack


def check():
    stack().resolution = 64
    bpy.ops.ed.undo_push(message="Start")
    bpy.ops.material.paint_stack_setup(editable=True)
    ops = bpy.ops.material
    for name in "ABCD":
        if name != "A":
            ops.paint_layer_add()
        stack().active.name = name
    organize = ops.paint_organize
    stack().select_many = True
    stack().layers[0].marked = stack().layers[1].marked = True
    assert organize(action='FOLDER', name="Metal") == {'FINISHED'}
    stack().layers[0].marked = False
    assert organize(action='FOLDER', name="Tarnish", parent="Metal") == {'FINISHED'}
    assert [g.name for g in material_layers.ancestors(stack().layers[1])] == ['Tarnish', 'Metal']
    stack().layers[1].fill = True
    stack().groups['Metal'].opacity = .5
    stack().groups['Tarnish'].opacity = .7
    np.testing.assert_allclose(ev.evaluate(stack(), 'color')[1], .35)
    organize(action='SOLO')
    assert not ev.evaluate(stack(), 'color')[1].any()
    organize(action='SOLO')
    organize(action='SELECT', name='Metal')
    assert len(material_layers.chosen(stack())) == 2
    bpy.ops.ed.undo_push(message='Before group move')
    assert organize('EXEC_DEFAULT', True, action='UP') == {'FINISHED'}
    assert ''.join(l.name for l in stack().layers) == "CABD"
    bpy.ops.ed.undo()
    assert ''.join(l.name for l in stack().layers) == "ABCD"
    stack().active_index = 1
    assert ops.paint_reference(source=stack().layers[0].uid) == {'FINISHED'}
    assert organize(action='DUPLICATE') == {'FINISHED'}
    assert stack().layers[3].effects[0].anchor_uid == stack().layers[2].uid
    assert not list(v2.issues(stack()))
    stack().select_many = False
    stack().active_index = 2
    assert organize(action='UP') == {'CANCELLED'}
    stack().layers[1].clip = True
    stack().active_index = 0
    assert organize(action='UP') == {'CANCELLED'}
    print("PASS nested groups, selection, grouped undo, solo, duplicate and invalid moves")


def lock():
    bpy.ops.wm.read_factory_settings()
    stack().resolution = 256
    bpy.ops.material.paint_stack_setup(editable=True)
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    layer = stack().active
    bpy.ops.ed.undo_push(message='Lock')
    layer.locked = True
    with bpy.context.temp_override(**ctx):
        bpy.ops.paint.image_paint(stroke=events)
    assert not pixels(layer.coverage).any()
    layer.locked = False
    paint(ctx, events)
    assert pixels(layer.coverage).max() > .5
    print("PASS native brush lock and unlock")


if __name__ == '__main__':
    check()
    lock()
