# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground input dispatch through POST_PIXEL. Run only on an isolated factory session."""
import os
import sys
import traceback
import time
import json
import resource
from pathlib import Path
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tests/python/sculpt_paint"))
from native_sculpt import activate, set_view3d_context_override

timestamps = []
clock = time.perf_counter
handler = None


def draw():
    if bpy.context.region == target:
        timestamps.append(clock())


def profile():
    global handler,target
    context = bpy.context.copy()
    set_view3d_context_override(context)
    target = context['region']
    window = context['window']
    area = context['area']
    override = dict(window=window, area=area, region=target)
    handler = bpy.types.SpaceView3D.draw_handler_add(draw, (), 'WINDOW','POST_PIXEL')

    def send(key, value, dx, dy=0):
        window.event_simulate(type=key, value=value,
                              x=target.x + target.width // 2 + dx, y=target.y + target.height // 2 + dy)

    matcap = os.getenv("BP_TEST_MATCAP")
    gu_clay = os.getenv("BP_TEST_GU_CLAY") and not matcap
    if matcap:
        shading = area.spaces.active.shading
        shading.light = 'MATCAP'
        shading.studio_light = matcap
        shading.color_type = 'SINGLE'
        shading.single_color = (1, 1, 1)
        if os.getenv("BP_TEST_ENHANCED"):
            shading.use_enhanced_matcap = True

    for size in map(int,sys.argv[sys.argv.index('--')+1:]):
        with bpy.context.temp_override(**override):
            if bpy.context.object and bpy.context.object.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            bpy.ops.object.select_all(action='SELECT')
            bpy.ops.object.delete()
            bpy.ops.mesh.primitive_grid_add(x_subdivisions=size-1,y_subdivisions=size-1,size=4)
            obj = bpy.context.object
            obj.rotation_mode='QUATERNION'
            obj.rotation_quaternion=area.spaces.active.region_3d.view_rotation
            obj.use_mesh_mirror_x=False
            bpy.ops.object.mode_set(mode='SCULPT')
            bpy.ops.ed.undo_push(message="Profile mesh")
            bpy.ops.view3d.view_selected()
        yield 1.
        send('ESC','PRESS',0)
        yield .3
        names = ['Clay'] * 3 if matcap else ['Clay','Soft Clay','Ribbon','Soft Tissue']
        if gu_clay:
            names = ['Clay', 'Clay Buildup'] * 3
        for name in names:
            with bpy.context.temp_override(**override):
                if gu_clay:
                    brush = activate(name)
                elif name == 'Clay':
                    bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                        relative_asset_identifier='brushes/essentials_brushes-mesh_sculpt.blend/Brush/Clay')
                    brush = bpy.context.tool_settings.sculpt.brush
                elif not hasattr(bpy.context.tool_settings.sculpt.brush,'sculpt_settings'):
                    continue
                else:
                    brush=activate(name)
                brush.use_unified_size=False
                brush.size=38
                if name == 'Ribbon':
                    brush.sculpt_settings.guide = 1.
            print("Starting",size,name,flush=True)
            with bpy.context.temp_override(**override):
                bpy.ops.ed.undo_push(message="Profile stroke")
            yield .3
            send('MOUSEMOVE','NOTHING',-60)
            yield .2
            before = np.empty(size*size*3,dtype=np.float32)
            bpy.context.object.data.vertices.foreach_get("co",before)
            timestamps.clear()
            start = clock()
            send('LEFTMOUSE','PRESS',-60)
            yield .3
            contact = {}
            if gu_clay:
                # Operator replay skips the modal rake check. Inspect geometry before the
                # first motion event so a strip that waits for a heading fails here.
                assert timestamps, 'No redraw after press'
                pressed = np.empty_like(before)
                bpy.context.object.data.vertices.foreach_get("co", pressed)
                assert np.any(pressed != before), f'{name} missed the initial dab'
                contact['press_ms'] = round(1000 * (timestamps[0] - start), 2)
                del pressed
            timings=[]
            for x in range(-56,61,4):
                timestamps.clear()
                start=clock()
                send('MOUSEMOVE','NOTHING',x)
                while not timestamps:
                    yield .001
                    assert clock()-start < 4, 'Draw timeout'
                timings.append(1000*(timestamps[0]-start))
            send('LEFTMOUSE','RELEASE',60)
            yield .4
            after = np.empty_like(before)
            bpy.context.object.data.vertices.foreach_get("co",after)
            assert np.any(after != before), 'Missed stroke'
            if gu_clay and os.getenv('BP_TEST_CLAY_REPEAT'):
                # Another pen-down on untouched geometry, before undo invalidates the
                # session caches. Cancel the dab and verify the first stroke survives.
                yield .4
                send('MOUSEMOVE', 'NOTHING', 0, 60)
                yield .2
                timestamps.clear()
                start = clock()
                send('LEFTMOUSE', 'PRESS', 0, 60)
                while not timestamps:
                    yield .001
                    assert clock() - start < 4, 'No redraw after second press'
                contact['repeat_press_ms'] = round(1000 * (timestamps[0] - start), 2)
                check = np.empty_like(after)
                bpy.context.object.data.vertices.foreach_get("co", check)
                assert np.any(check != after), 'Missed second press'
                send('ESC', 'PRESS', 0, 60)
                yield .15
                send('LEFTMOUSE', 'RELEASE', 0, 60)
                yield .25
                bpy.context.object.data.vertices.foreach_get("co", check)
                np.testing.assert_array_equal(check, after)
                del check
            costs=[]
            for op in (bpy.ops.ed.undo,bpy.ops.ed.redo):
                with bpy.context.temp_override(**override):
                    start=clock()
                    assert op() == {'FINISHED'}
                    costs.append(round(1000*(clock()-start),2))
                yield .3
            if gu_clay:
                # Reset the same flat surface between trials, including after redo.
                if 'repeat_press_ms' in contact:
                    restored = np.empty_like(after)
                    bpy.context.object.data.vertices.foreach_get("co", restored)
                    np.testing.assert_array_equal(restored, after)
                with bpy.context.temp_override(**override):
                    assert bpy.ops.ed.undo() == {'FINISHED'}
                yield .3
                restored = np.empty_like(before)
                bpy.context.object.data.vertices.foreach_get("co", restored)
                np.testing.assert_allclose(restored, before, atol=1e-6)
            print('VIEW',json.dumps(dict(brush='Gu ' + name if gu_clay else name,points=size**2,median_ms=round(float(np.median(timings)),2),
                  p95_ms=round(float(np.percentile(timings,95)),2),undo_redo_ms=costs,
                  rss_MiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024, **contact)),flush=True)
        if matcap:
            for repeat in range(3):
                for action in ('orbit', 'zoom'):
                    times = []
                    if action == 'orbit':
                        send('MOUSEMOVE', 'NOTHING', 0)
                        yield .1
                        send('MIDDLEMOUSE', 'PRESS', 0)
                        yield .15
                    for i in range(12):
                        timestamps.clear()
                        start = clock()
                        if action == 'orbit':
                            send('MOUSEMOVE', 'NOTHING', (i + 1 if i < 6 else 11 - i) * 6)
                        else:
                            send('WHEELUPMOUSE' if i < 6 else 'WHEELDOWNMOUSE', 'PRESS', 0)
                        while not timestamps:
                            yield .001
                            assert clock() - start < 4, 'Navigation redraw timeout'
                        times.append(1000 * (timestamps[0] - start))
                    if action == 'orbit':
                        send('MIDDLEMOUSE', 'RELEASE', 0)
                    yield .25
                    print('NAV', action, size, repeat, np.round(np.percentile(times, [50, 95]), 2),
                          flush=True)
    print("PASS viewport measurements",flush=True)


steps = profile()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    if handler:
        bpy.types.SpaceView3D.draw_handler_remove(handler,'WINDOW')
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1)
