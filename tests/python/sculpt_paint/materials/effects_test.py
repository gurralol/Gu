# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in Blender with factory startup, in background or a foreground workspace."""
from pathlib import Path
import sys
import traceback
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_anchors, paint_stack, material_effects


def check():
    ctx, ops = bpy.context, bpy.ops.material
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 64
    assert ops.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    assert ops.paint_effect(kind='PAINT') == {'FINISHED'}
    effect = layer.effects[0]
    uid = effect.uid
    assert paint_stack.layer_canvas(layer) == effect.frozen
    image = effect.frozen
    pixels = np.zeros((64, 64, 4), np.float32)
    pixels[:32, :, 3] = 1
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    effect.mix = .5
    alpha = lambda: ev.evaluate(stack, 'color')[1].squeeze()
    np.testing.assert_allclose(alpha(), .5 + .5 * pixels[..., 3])
    effect.enabled = False
    np.testing.assert_allclose(alpha(), 1)
    edit = ops.paint_effect_edit
    assert edit(action='RESET', uid=uid) == {'FINISHED'}
    np.testing.assert_allclose(alpha(), pixels[..., 3])
    assert edit(action='UP', uid=uid) == {'CANCELLED'}
    assert edit(action='COPY', uid=uid) == {'FINISHED'}
    assert layer.effects[1].frozen != image
    assert edit(action='UP', uid=uid) == {'FINISHED'}
    assert layer.effects[1].uid == uid
    assert ops.paint_effect_remove(uid=layer.effects[0].uid) == {'FINISHED'}
    assert edit(action='PAINT', uid=uid) == {'FINISHED'}
    assert paint_stack.layer_canvas(layer) == layer.coverage
    material_anchors.flush()
    print("PASS ordered paint, opacity, bypass, independent copy, reset and target")
    return stack


def more(stack):
    pass


def live():
    try:
        stack = check()
        more(stack)
        bpy.context.preferences.view.ui_scale = 1.25
        bpy.app.timers.register(finish, first_interval=.65)
    except BaseException:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()


def finish():
    try:
        stack = bpy.context.object.active_material.paint_stack
        uid = stack.active.effects[0].uid
        bpy.ops.material.paint_effect_edit(uid=uid, action='PAINT')
        bpy.ops.paint.texture_paint_toggle()
        bpy.context.view_layer.update()
        bpy.ops.material.paint_stack_select()
        mat = stack.id_data
        assert mat.texture_paint_images[mat.paint_active_slot] == stack.active.effects[0].frozen
        print("PASS foreground brush slot selection")
    finally:
        bpy.ops.wm.quit_blender()


def open_workspace():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    bpy.app.timers.register(live, first_interval=.9)


if __name__ == "__main__":
    if bpy.app.background:
        more(check())
    else:
        bpy.app.timers.register(open_workspace, first_interval=.55)
