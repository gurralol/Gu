# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Material Paint checks. Pass --enable-event-simulate -- DIR TOOL."""
from pathlib import Path
import sys
import traceback

import bpy
from bl_operators import material_surface_mesh as surf

folder, tool = sys.argv[-2:]
ctx = bpy.context


def target():
    return ctx.object.active_material.paint_stack.active


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(folder) / f"{tool}-{name}.png"))


def event(kind, x=0, y=0, **kw):
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    x += region.x + region.width//2
    y += region.y + region.height//2
    simulate = ctx.window.event_simulate
    simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
    for value in ('PRESS', 'RELEASE'):
        simulate(type=kind, value=value, x=x, y=y, **kw)


def begin():
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'UI')
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.material.surface_draw('INVOKE_DEFAULT', True) == {'RUNNING_MODAL'}


def run():
    event('ESC')
    yield .45
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    space = area.spaces.active
    space.show_region_ui = True
    space.shading.color_type = 'TEXTURE'
    ctx.object.active_material.paint_stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    opt = ctx.scene.material_surface
    opt.tool = tool
    opt.width = .26
    opt.spacing = .33
    if tool == 'TRAILS':
        opt.trail = 'DRIP'
        opt.travel = .44
    if tool == 'CLONE':
        target().fill = True
        target().name = "Source"
        opt.source_layer = "Source"
    if tool in {'DECAL', 'PROJECTION'}:
        opt.image = bpy.data.images.new("Registration", 12, 12, alpha=True)
        opt.image.generated_color = (.8, .25, .1, 1.)
        opt.image.pixels[3] = 1.
    yield .55
    next(r for r in area.regions if r.type == 'UI').active_panel_category = 'Tool'
    bpy.ops.ed.undo_push(message="Empty canvas")
    yield .4
    begin()
    yield .35
    shot('pick')
    saved = space.region_3d.view_distance
    if tool == 'PROJECTION':
        space.region_3d.view_distance = saved*.6
    event('ESC')
    yield .35
    assert surf.pixels(target().coverage, 1001).max() == 0.
    assert abs(space.region_3d.view_distance-saved) < .001
    ctx.preferences.view.ui_scale = 1.25
    yield .55
    begin()
    yield .25
    event('LEFTMOUSE', 5, 5)
    if tool != 'FILL':
        yield .2
        event('LEFTMOUSE', 42, -25)
        yield .2
        shot("handles")
        event('RET')
    yield .5
    shot('result')
    assert surf.pixels(target().coverage, 1001)[..., 3].max() > .5
    if tool == 'TRAILS':
        import numpy as np
        from bl_operators import material_surface_source as source
        before = surf.pixels(target().coverage, 1001)
        source.rebuild(ctx.object, target())
        np.testing.assert_array_equal(before, surf.pixels(target().coverage, 1001))
    bpy.ops.ed.undo()
    yield .55
    assert len(ctx.object.active_material.paint_stack.layers) == 1
    assert surf.pixels(target().coverage, 1001).max() == 0.
    print("PASS", tool, "viewport pick, cancel, larger UI, result and undo")


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(step, first_interval=.45)
