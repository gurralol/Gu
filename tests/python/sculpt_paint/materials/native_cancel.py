# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground with --enable-event-simulate. Cancel a pending fill before release."""
import sys
import traceback

import bpy
import numpy as np


def exercise():
    ctx = bpy.context
    window = ctx.window
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    mat = ctx.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=128)
    assert bpy.ops.paint.native_layer() == {'FINISHED'}
    image = stack.entries[stack.active_uid].image
    ctx.preferences.experimental.use_3d_texture_paint = False
    if '--2d' in sys.argv:
        area.type = 'IMAGE_EDITOR'
        area.spaces.active.image = image
        area.spaces.active.mode = 'PAINT'
    else:
        bpy.ops.paint.texture_paint_toggle()
    yield .6
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.brush.asset_activate(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Fill'
        ) == {'FINISHED'}
        assert ctx.tool_settings.image_paint.brush.name == 'Fill'
        ctx.tool_settings.image_paint.unified_paint_settings.color = (.8, .3, .1)
        bpy.ops.ed.undo_push(message="Before fill")

    def send(kind, value):
        window.event_simulate(type=kind, value=value, x=region.x + region.width // 2,
                              y=region.y + region.height // 2)

    send('MOUSEMOVE', 'NOTHING')
    yield .4
    before = np.array(image.pixels[:])
    send('LEFTMOUSE', 'PRESS')
    yield .35
    assert any(op.bl_idname == 'PAINT_OT_image_paint' for op in window.modal_operators)
    send('ESC', 'PRESS')
    send('ESC', 'RELEASE')
    yield .3
    send('LEFTMOUSE', 'RELEASE')
    yield .4
    assert not any(op.bl_idname == 'PAINT_OT_image_paint' for op in window.modal_operators)
    np.testing.assert_array_equal(image.pixels[:], before)
    send('LEFTMOUSE', 'PRESS')
    yield .25
    send('LEFTMOUSE', 'RELEASE')
    yield .4
    assert np.any(image.pixels[:] != before)
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .3
    stack = ctx.object.active_material.native_paint
    np.testing.assert_array_equal(stack.entries[stack.active_uid].image.pixels[:], before)
    print("PASS cancelled fill, completed fill and undo", area.type, flush=True)


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
test = exercise()
bpy.app.timers.register(step, first_interval=1)
