# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground input review. Synthetic window events only. Pass --enable-event-simulate -- output_dir."""
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np
from bl_operators.material_workspace import area_of
from bl_operators.material_surface_mesh import pixels

ctx = bpy.context


def target():
    layer = ctx.object.active_material.paint_stack.active
    assert area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active.image == layer.coverage
    return pixels(layer.coverage, 1001)[..., 3]


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1])/f"review-{name}.png"))


def editor(kind):
    area = area_of(ctx.screen, kind)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def send(kind, key, *, uv=None, ctrl=False, dx=0, dy=0, move=False):
    _, region = editor(kind)
    x, y = region.view2d.view_to_region(*uv, clip=False) if uv else (region.width//2, region.height//2)
    x += region.x + dx
    y += region.y + dy
    send = ctx.window.event_simulate
    send(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
    if not move:
        for value in ('PRESS', 'RELEASE'):
            send(type=key, value=value, x=x, y=y, ctrl=ctrl)


def begin(kind):
    area, region = editor(kind)
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.material.surface_draw('INVOKE_DEFAULT', True) == {'RUNNING_MODAL'}


def run():
    view, image = 'VIEW_3D', 'IMAGE_EDITOR'
    send(view, 'ESC')
    yield .4
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 256
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.5
    assert ctx.image_paint_object
    opt = ctx.scene.material_surface
    obj = ctx.object
    brush = ctx.tool_settings.image_paint.brush
    assert brush
    active_tool = ctx.workspace.tools.from_space_view3d_mode('PAINT_TEXTURE').idname
    send(view, 'N')
    yield .5
    area, region = editor(view)
    area.spaces.active.show_region_ui = True
    yield .4
    next(r for r in area.regions if r.type == 'UI').active_panel_category = 'Tool'
    opt.mode = 'FACE'
    begin(view)
    send(view, 'LEFTMOUSE', dx=-40)
    yield .65
    before = target()
    assert before.max() > .5
    y, x = np.where(before > .5)
    uv = (x.mean()+.5)/256, (y.mean()+.5)/256
    shot('face')
    begin(image)
    send(image, 'LEFTMOUSE', uv=uv, ctrl=True)
    yield .65
    assert target().max() < .01
    opt.tool = 'STITCHES'
    opt.width = .3
    opt.spacing = .38
    begin(image)
    send(image, 'LEFTMOUSE', uv=(uv[0]-.08, uv[1]))
    send(image, 'LEFTMOUSE', uv=(uv[0]+.08, uv[1]))
    yield .4
    shot('uv')
    send(image, 'RET')
    yield .65
    assert target().max() > .5
    baseline = target()
    opt.tool = 'STAMP'
    begin(view)
    send(view, 'LEFTMOUSE', dx=-30)
    send(view, 'ESC')
    yield .45
    np.testing.assert_array_equal(target(), baseline)
    assert ctx.tool_settings.image_paint.brush == brush
    assert ctx.workspace.tools.from_space_view3d_mode('PAINT_TEXTURE').idname == active_tool
    # Return to the ordinary Draw shortcut, cancel the radius adjustment and make an ordinary stroke.
    send(view, 'N')
    yield .5
    send(view, 'F')
    yield .35
    shot('radius')
    send(view, 'ESC')
    yield .4
    send(view, 'LEFTMOUSE', dx=-65, dy=40)
    yield .7
    assert not np.array_equal(target(), baseline)
    shot('brush')
    ctx.preferences.view.ui_scale = 1.25
    send(view, 'N')
    yield .45
    opt.tool = 'FILL'
    begin(image)
    send(image, 'ESC')
    yield .4
    shot('toolbar')
    print("PASS synthetic 3D fill, 2D Ctrl erase, UV stitches, 3D stamp cancel, keyboard and native brush")


def step():
    try:
        return next(check)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


check = run()
bpy.app.timers.register(step, first_interval=.55)
