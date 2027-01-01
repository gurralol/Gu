# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground with --enable-event-simulate. Cancel a fill or a drawn stroke before release."""
import sys
import traceback

import bpy
import numpy as np


def exercise():
    draw = '--draw' in sys.argv
    brush = 'Paint Hard' if draw else 'Fill'
    ctx = bpy.context
    window = ctx.window
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    mat = ctx.object.active_material
    live = '--live' in sys.argv
    if not live:
        mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=128)
    assert bpy.ops.paint.native_layer() == {'FINISHED'}
    image = stack.entries[stack.active_uid].image
    if live:
        assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}

    def output():
        tree = ctx.object.active_material.node_tree
        return np.array(next(n.image for n in tree.nodes if n.type == 'TEX_IMAGE'
                             and n.get('_gu_native_output_v1') == 1).pixels[:])

    ctx.preferences.experimental.use_3d_texture_paint = False
    if '--2d' in sys.argv:
        area.type = 'IMAGE_EDITOR'
        area.spaces.active.image = image
        area.spaces.active.mode = 'PAINT'
    else:
        bpy.ops.paint.texture_paint_toggle()
        stack.select(stack.active_uid)
    yield .6
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.brush.asset_activate(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/' + brush
        ) == {'FINISHED'}
        assert ctx.tool_settings.image_paint.brush.name == brush
        ctx.tool_settings.image_paint.unified_paint_settings.color = (.8, .3, .1)
        bpy.ops.ed.undo_push(message="Before gesture")

    def send(kind, value, offset=0):
        window.event_simulate(type=kind, value=value, x=region.x + region.width // 2 + offset,
                              y=region.y + region.height // 2)

    send('MOUSEMOVE', 'NOTHING')
    yield .4
    before = np.array(image.pixels[:])
    if live:
        before_output = output()
    send('LEFTMOUSE', 'PRESS')
    yield .35
    assert any(op.bl_idname == 'PAINT_OT_image_paint' for op in window.modal_operators)
    if draw:
        for i in range(1, 6):
            send('MOUSEMOVE', 'NOTHING', i * 6)
        yield .35
        assert np.any(image.pixels[:] != before), "Drag never reached the image"
        if live:
            assert np.any(output() != before_output), "Live preview unchanged during drag"
            np.testing.assert_allclose(output()[3::4], np.array(image.pixels[:])[3::4], atol=1e-7, rtol=0)
    send('ESC', 'PRESS')
    send('ESC', 'RELEASE')
    yield .3
    send('LEFTMOUSE', 'RELEASE')
    yield .4
    assert not any(op.bl_idname == 'PAINT_OT_image_paint' for op in window.modal_operators)
    np.testing.assert_array_equal(image.pixels[:], before)
    if live:
        np.testing.assert_array_equal(output(), before_output)
    send('LEFTMOUSE', 'PRESS')
    if draw:
        for i in range(1, 6):
            send('MOUSEMOVE', 'NOTHING', i * 6)
    yield .25
    send('LEFTMOUSE', 'RELEASE')
    yield .4
    committed = np.array(image.pixels[:])
    assert np.any(committed != before)
    if live:
        committed_output = output()
        assert np.any(committed_output != before_output)
    uid = stack.active_uid
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .3
    stack = ctx.object.active_material.native_paint
    np.testing.assert_array_equal(stack.entries[stack.active_uid].image.pixels[:], before)
    assert stack.active_uid == uid
    if live:
        np.testing.assert_array_equal(output(), before_output)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .3
    stack = ctx.object.active_material.native_paint
    assert stack.active_uid == uid
    np.testing.assert_array_equal(stack.entries[uid].image.pixels[:], committed)
    if live:
        np.testing.assert_array_equal(output(), committed_output)
    print("PASS cancelled gesture, commit, undo and redo", brush, area.type, flush=True)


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
