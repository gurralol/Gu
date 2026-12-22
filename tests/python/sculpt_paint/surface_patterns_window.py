# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground check. Run with --factory-startup --enable-event-simulate."""
import sys
import traceback
from time import perf_counter
import bpy


def step(callback, interval=.45):
    def go():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(go, first_interval=interval)


def dismiss():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    step(start)


def viewport():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return area, region


def start():
    area, region = viewport()
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=64, radius=1.5)
        bpy.ops.object.mode_set(mode='SCULPT')
        bpy.ops.sculpt.layer_edit('EXEC_DEFAULT', True, action='PATTERN', pattern_type=4, height_scale=.05)
        bpy.context.scene.surface_pattern.radius = .5
        bpy.ops.view3d.view_selected()
    step(paint, 1)


def paint():
    area, region = viewport()
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.paint.pattern_control('INVOKE_DEFAULT', control='FLOW') == {'RUNNING_MODAL'}
        window = bpy.context.window
        x, y = region.x + region.width // 2, region.y + region.height // 2
        window.event_simulate(type='LEFTMOUSE', value='PRESS', x=x-30, y=y)
        for dx in range(-30, 30, 5):
            window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x+dx, y=y)
        window.event_simulate(type='LEFTMOUSE', value='RELEASE', x=x+30, y=y)
    step(review)


def review():
    layer = bpy.context.object.data['_bp_sculpt_layers']['layer_1']
    assert max(map(abs, layer['flow'])) > .25
    area, region = viewport()
    with bpy.context.temp_override(area=area, region=region):
        start = perf_counter()
        assert bpy.ops.paint.pattern_browser('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        print("PASS foreground brush and picker", (perf_counter()-start)*1000, "ms", flush=True)
    step(finish, 1)


def finish():
    if '--' in sys.argv:
        bpy.ops.screen.screenshot(filepath=sys.argv[-1])
    bpy.ops.wm.quit_blender()


step(dismiss, 1)
