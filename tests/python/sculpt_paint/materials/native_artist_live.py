# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground artist workflow. Run with factory settings and --enable-event-simulate."""
import traceback

import bpy
import numpy as np
from bl_operators.material_workspace import area_of, current_target, active


def stroke(ctx, area):
    region = next(r for r in area.regions if r.type == 'WINDOW')
    x, y = region.x + region.width // 2, region.y + region.height // 2
    event = ctx.window.event_simulate
    event(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
    yield .2
    event(type='LEFTMOUSE', value='PRESS', x=x, y=y)
    yield .1
    for i in range(1, 8):
        event(type='MOUSEMOVE', value='NOTHING', x=x + i * 4, y=y + i)
        yield .04
    event(type='LEFTMOUSE', value='RELEASE', x=x + 28, y=y + 7)
    yield .5


def exercise():
    ctx = bpy.context
    assert not ctx.preferences.view.show_developer_ui
    obj = ctx.object
    obj.data.materials.clear()
    assert bpy.ops.material.new_paint_material() == {'FINISHED'}
    assert obj.active_material
    obj.data.uv_layers.remove(obj.data.uv_layers.active)
    assert bpy.ops.material.paint_unwrap() == {'FINISHED'}
    assert obj.data.uv_layers.active
    assert bpy.ops.material.native_start(resolution=256) == {'FINISHED'}
    yield 2
    assert active(ctx) and ctx.image_paint_object
    mat, canvas, _ = current_target(ctx)
    assert mat.get("_gu_native_live_v1") and canvas
    assert ctx.tool_settings.image_paint.brush
    image = area_of(ctx.screen, 'IMAGE_EDITOR')
    assert image.spaces.active.image == canvas
    view = area_of(ctx.screen, 'VIEW_3D')
    assert view.spaces.active.shading.type == 'MATERIAL'
    live = next(n.image for n in mat.node_tree.nodes if n.get('_gu_native_output_v1') == 1)
    for area in (view, image):
        before = np.array(canvas.pixels[:])
        yield from stroke(ctx, area)
        assert np.any(before != canvas.pixels[:]), area.type
        np.testing.assert_allclose(canvas.pixels[:][3::4], live.pixels[:][3::4], atol=1e-6)
        print("PASS first stroke and live preview", area.type, flush=True)
    stack = mat.native_paint
    original = stack.active_uid
    layer = stack.entries[stack.entries[original].parent_uid].parent_uid
    space = image.spaces.active
    space.use_image_pin = True
    assert bpy.ops.paint.native_layer(action='MASK', uid=layer) == {'FINISHED'}
    yield .3
    assert space.image == canvas
    mask = stack.active_uid
    space.use_image_pin = False
    assert bpy.ops.paint.native_layer(action='SELECT', uid=mask) == {'FINISHED'}
    yield .3
    assert current_target(ctx)[1] == space.image == stack.entries[mask].image
    assert current_target(ctx)[2].endswith("Mask")
    before = np.array(space.image.pixels[:])
    yield from stroke(ctx, image)
    assert np.any(before != space.image.pixels[:])
    assert bpy.ops.paint.native_layer(action='SELECT', uid=original) == {'FINISHED'}
    yield .3
    assert space.image == canvas
    print("PASS mask painting, pin and color reselection", flush=True)


def poll():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
test = exercise()
bpy.app.timers.register(poll, first_interval=1)
