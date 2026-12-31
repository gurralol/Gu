# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure event injection through viewport drawing. Keep this separate from stroke operator timings."""
import json
from pathlib import Path
import sys
from time import perf_counter
import traceback

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from runtime_benchmark import setup, activate, view, pixels, device


size, channels, path = sys.argv[sys.argv.index("--")+1:]
clock = dict(pending=False)
samples = []
returned = []
frames = []


def drawn():
    if clock['pending'] and bpy.context.area == clock['area']:
        now = perf_counter()
        samples.append((now-clock['start'])*1000)
        frames.append(now)
        clock['pending'] = False


def step():
    try:
        if clock['pending']:
            if perf_counter() - clock['start'] > 5:
                raise TimeoutError(f"No matching viewport draw after {len(samples)} events")
            return .001
        event = bpy.context.window.event_simulate
        if samples:
            returned.append(1000*(perf_counter() - clock['start']))
        if not samples and not clock.get('handle'):
            event(type='LEFTMOUSE', value='PRESS', x=clock['x'], y=clock['y'])
            clock['handle'] = bpy.types.SpaceView3D.draw_handler_add(drawn, (), 'WINDOW', 'POST_PIXEL')
        elif len(samples) >= 104:
            event(type='LEFTMOUSE', value='RELEASE', x=clock['x'], y=clock['y'])
            bpy.types.SpaceView3D.draw_handler_remove(clock['handle'], 'WINDOW')
            bpy.app.timers.register(finish, first_interval=.4)
            return
        else:
            clock['x'] += 8 if len(samples)//26 % 2 == 0 else -8
            clock['y'] += 1
            event(type='MOUSEMOVE', value='NOTHING', x=clock['x'], y=clock['y'])
        clock['start'] = perf_counter()
        clock['pending'] = True
        clock['area'].tag_redraw()
        return .001
    except Exception:
        traceback.print_exc()
        if clock.get('handle'):
            bpy.types.SpaceView3D.draw_handler_remove(clock['handle'], 'WINDOW')
            bpy.context.window.event_simulate(type='LEFTMOUSE', value='RELEASE', x=clock['x'], y=clock['y'])
        bpy.app.timers.register(lambda: bpy.ops.wm.quit_blender() and None, first_interval=.2)


def finish():
    try:
        changed = np.count_nonzero(pixels(bpy.context.object.active_material.paint_stack.active.coverage)[3::4])
        assert changed > 500, changed
        intervals = 1000*np.diff(frames)
        records = []
        # First pass warms the brush, view and shader. Keep three 26-event passes.
        for first in (26, 52, 78):
            draw = samples[first:first+26]
            frame = intervals[first-1:first+25]
            records.append(dict(draw_ms=draw, interval_ms=frame.tolist(),
                                median_fps=1000/float(np.median(frame)), p95_ms=float(np.percentile(draw, 95))))
        result = dict(resolution=int(size), channels=int(channels), device=device(), painted=int(changed),
                      median_fps=1000/float(np.median(intervals[25:])),
                      p95_ms=float(np.percentile(samples[26:], 95)), passes=records,
                      p95_loop_ms=float(np.percentile(returned[26:], 95)), loop_ms=returned[26:])
        with Path(path).open("x") as file:
            json.dump(result, file, indent=2)
        print("PASS viewport event", size, channels, result['median_fps'], result['p95_ms'])
    finally:
        bpy.ops.wm.quit_blender()


def start():
    try:
        for value in ('PRESS', 'RELEASE'):
            bpy.context.window.event_simulate(type='ESC', value=value)
        stack = setup(int(size))
        if channels == '1':
            layer = stack.active
            layer.lock_height = layer.lock_roughness = layer.lock_metallic = True
        with bpy.context.temp_override(**view()):
            bpy.ops.view3d.view_axis(type='FRONT')
            bpy.ops.view3d.view_selected()
        bpy.ops.paint.texture_paint_toggle()
        bpy.ops.material.paint_stack_select()
        ctx = view()
        brush = activate(ctx, 'Gouache')
        brush.use_alpha = True
        settings = bpy.context.tool_settings.image_paint.unified_paint_settings if brush.use_unified_size else brush
        settings.size = 64
        region = ctx['region']
        clock.update(area=ctx['area'], x=region.x+region.width//2-100, y=region.y+region.height//2-52)
        bpy.context.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=clock['x'], y=clock['y'])
        bpy.app.timers.register(step, first_interval=1)
    except Exception:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()


bpy.app.timers.register(start, first_interval=2)
